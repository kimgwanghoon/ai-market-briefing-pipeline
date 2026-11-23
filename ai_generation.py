import json
import os
import re
from decimal import Decimal, InvalidOperation
from typing import Any


TEXT_MODEL = os.getenv("OPENAI_TEXT_MODEL", "gpt-4o-mini-2024-07-18").strip() or "gpt-4o-mini-2024-07-18"


DAILY_BRIEFING_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"$ref": "#/$defs/claim"},
        "korea_points": {
            "type": "array",
            "items": {"$ref": "#/$defs/claim"},
            "minItems": 3,
            "maxItems": 3,
        },
        "us_points": {
            "type": "array",
            "items": {"$ref": "#/$defs/claim"},
            "minItems": 2,
            "maxItems": 2,
        },
        "watchpoint": {"$ref": "#/$defs/claim"},
    },
    "required": ["headline", "korea_points", "us_points", "watchpoint"],
    "additionalProperties": False,
    "$defs": {
        "claim": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "minLength": 1, "maxLength": 260},
                "claim_type": {"type": "string", "enum": ["observation", "conditional_interpretation"]},
                "evidence_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                },
            },
            "required": ["text", "claim_type", "evidence_ids"],
            "additionalProperties": False,
        }
    },
}


INTRADAY_BRIEFING_SCHEMA = {
    "type": "object",
    "properties": {
        "points": {
            "type": "array",
            "items": {"$ref": "#/$defs/claim"},
            "minItems": 3,
            "maxItems": 3,
        },
        "watchpoint": {"$ref": "#/$defs/claim"},
    },
    "required": ["points", "watchpoint"],
    "additionalProperties": False,
    "$defs": DAILY_BRIEFING_SCHEMA["$defs"],
}


def create_structured_completion(
    client: Any,
    *,
    schema_name: str,
    schema: dict,
    system_prompt: str,
    user_prompt: str,
    usage_metadata: dict | None = None,
) -> dict:
    response = client.chat.completions.create(
        model=TEXT_MODEL,
        temperature=0.2,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": schema_name,
                "strict": True,
                "schema": schema,
            },
        },
    )
    if usage_metadata is not None:
        usage = getattr(response, "usage", None)
        for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
            count = getattr(usage, name, None)
            if isinstance(count,int): usage_metadata[name] = usage_metadata.get(name,0)+count
        usage_metadata["requests"] = usage_metadata.get("requests",0)+1
    message = response.choices[0].message
    refusal = getattr(message, "refusal", None)
    if refusal:
        raise ValueError(f"Model refused structured response: {refusal}")
    if not message.content:
        raise ValueError("Model returned an empty structured response")
    parsed = json.loads(message.content)
    if not isinstance(parsed, dict):
        raise ValueError("Structured response must be a JSON object")
    return parsed


def _numeric_tokens(value: Any) -> set[str]:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    normalized = set()
    for token in re.findall(r"(?<![A-Za-z0-9])[-+]?\d[\d,]*(?:\.\d+)?", text):
        try:
            normalized.add(str(Decimal(token.replace(",", "")).normalize()))
        except InvalidOperation:
            continue
    return normalized


def has_only_grounded_numbers(texts: list[str], evidence: Any) -> bool:
    allowed = _numeric_tokens(evidence)
    claimed = _numeric_tokens("\n".join(texts))
    return claimed.issubset(allowed)


def grounded_claim_error(claim: dict, evidence: dict[str, Any], aliases: dict[str, str]) -> str:
    directional_terms = ("상승", "하락", "반등", "강세", "약세", "확대", "축소")
    prohibited_terms = ("반드시", "무조건", "목표가", "폭등", "폭락")
    for claim in [claim]:
        text = str(claim.get("text", "")).strip()
        evidence_ids = claim.get("evidence_ids", [])
        if not text or not evidence_ids or any(evidence_id not in evidence for evidence_id in evidence_ids):
            return '내용 또는 유효한 근거 ID가 없습니다'
        # Quoted news titles may legitimately contain words such as 목표가.
        # Keep the restriction on the editor's own advice, not the source title.
        editorial = text
        for evidence_id in evidence_ids:
            title = evidence[evidence_id].get('title', '') if isinstance(evidence[evidence_id], dict) else ''
            if title:
                editorial = editorial.replace(title, '')
        if any(term in editorial for term in prohibited_terms) or re.search(r'(매수|매도)(하세요|하라|해야|하십시오|를 추천)|(?:상승|하락|수익).{0,5}확정', editorial):
            return '단정 또는 투자 지시 표현을 제거하세요'
        cited = {evidence_id: evidence[evidence_id] for evidence_id in evidence_ids}
        domestic = [evidence.get(k, {}) for k in ('idx-kospi', 'idx-kosdaq')]
        if '낙폭' in text and all(re.search(r'\(\+\d+(?:\.\d+)?%\)', q.get('change', '')) for q in domestic):
            return '국내 지수가 동반 상승 중입니다. 현재 낙폭을 전제하지 말고 상승세 유지 여부를 확인하세요'
        for key in ('idx-kospi', 'idx-kosdaq'):
            quote = cited.get(key, {})
            if isinstance(quote, dict) and ('개장 전' in quote.get('market_status', '') or quote.get('market_status') == '장전'):
                if ('개장 전' not in text and '전일 종가' not in text) or re.search(r'보합세|영향.{0,12}못|상승에도.{0,12}변동', text):
                    return '국내 지수는 개장 전 참고값입니다. 당일 보합·반응 부재로 해석하지 말고 전일 종가와 개장 후 확인 조건만 쓰세요'
        # S&P 500 and 미 10년물 contain names, not newly asserted data values.
        numeric_text = text
        for alias in sorted(aliases, key=len, reverse=True):
            numeric_text = re.sub(re.escape(alias), '', numeric_text, flags=re.IGNORECASE)
        if not has_only_grounded_numbers([numeric_text], cited):
            return '인용한 근거에 없는 숫자가 있습니다. 숫자·부호를 그대로 사용하세요'
        linked_to_evidence = False
        for alias, required_id in aliases.items():
            if alias.lower() in text.lower() and required_id not in evidence_ids:
                return f'{alias}의 근거 ID {required_id}가 빠졌습니다'
            if alias.lower() in text.lower() and required_id in evidence_ids:
                linked_to_evidence = True
        for item in cited.values():
            if isinstance(item, dict) and item.get("price") == "N/A":
                if any(term in text for term in directional_terms):
                    return '결측 지표의 방향을 해석할 수 없습니다'
        for evidence_id, item in cited.items():
            if not evidence_id.startswith(("news-", "dart-")) or not isinstance(item, dict):
                continue
            title = f"{item.get('corp_name', '')} {item.get('title', '')}".strip()
            if title and title not in text:
                return '인용한 뉴스의 제목을 정확히 포함하세요'
            if title and title in text:
                linked_to_evidence = True
        if not linked_to_evidence:
            return '근거의 지표명 또는 뉴스 제목이 없습니다'
    return ''


def validate_grounded_claims(claims: list[dict], evidence: dict[str, Any], aliases: dict[str, str]) -> bool:
    return all(not grounded_claim_error(claim, evidence, aliases) for claim in claims)


def bind_observed_metrics(claim: dict, evidence: dict[str, Any], aliases: dict[str, str]) -> dict:
    """Resolve explicit metric names to server IDs, without repairing their values.

    An LLM may cite only one ID for a sentence mentioning two indexes. Names
    are deterministic identifiers; numerical claims still have to match each
    named metric before we add any missing reference. News IDs are never added.
    """
    text = str(claim.get('text', ''))
    ids = list(claim.get('evidence_ids', []))
    if not ids or any(key not in evidence for key in ids) or not aliases:
        return claim
    pattern = '|'.join(re.escape(alias) for alias in sorted(aliases, key=len, reverse=True))
    matches = list(re.finditer(pattern, text, re.IGNORECASE))
    lookup = {alias.lower(): key for alias, key in aliases.items()}
    referenced = [lookup[match.group().lower()] for match in matches]
    if not any(key not in ids for key in referenced):
        return claim
    # A leading number cannot be safely assigned to a following metric.
    if matches and _numeric_tokens(text[:matches[0].start()]):
        return claim
    for index, match in enumerate(matches):
        key = referenced[index]
        item = evidence.get(key)
        if not key.startswith('idx-') or not isinstance(item, dict) or item.get('price') in (None, 'N/A'):
            return claim
        span = text[match.end():matches[index+1].start() if index+1<len(matches) else len(text)]
        if not has_only_grounded_numbers([span], {field:item.get(field) for field in ('price','change')}):
            return claim
        if key not in ids:
            ids.append(key)
    candidate = {**claim, 'evidence_ids': ids}
    return candidate if not grounded_claim_error(candidate, evidence, aliases) else claim


def render_grounded_claim(
    claim: dict,
    evidence: dict[str, Any],
    labels: dict[str, str],
    *,
    use_model_text: bool = False,
) -> str:
    if use_model_text:
        # The caller enables this only after validate_grounded_claims has checked
        # every cited metric, number and event title against server-side evidence.
        return re.sub(r"\s+", " ", str(claim.get("text", "")).strip())

    observations = []
    events = []
    for evidence_id in claim["evidence_ids"]:
        item = evidence[evidence_id]
        if evidence_id.startswith(("news-", "dart-")):
            title = f"{item.get('corp_name', '')} {item.get('title', '')}".strip()
            if title:
                events.append(title)
            continue
        if evidence_id == "sentiment":
            observations.append(f"**센티먼트** {item.get('score', 50)}점 ({item.get('label', '중립')})")
            continue
        label = labels.get(evidence_id, evidence_id)
        observations.append(
            f"**{label}** {item.get('price', 'N/A')} ({item.get('change', '-')})"
        )

    parts = []
    if observations:
        observed = ", ".join(observations)
        if claim.get("claim_type") == "conditional_interpretation":
            parts.append(f"{observed}의 추가 변화가 나타나면 관련 지표와 함께 재확인하세요.")
        else:
            parts.append(f"{observed}로 관측됐습니다.")
    if events:
        parts.append("새 이벤트: " + ", ".join(f"**{title}**" for title in events))
    return " ".join(parts)


def render_focus_headline(claim: dict, labels: dict[str, str]) -> str:
    names = [labels[evidence_id] for evidence_id in claim["evidence_ids"] if evidence_id in labels]
    if not names:
        return "핵심 시장 지표 점검"
    return f"{'·'.join(names[:2])} 흐름 점검"
