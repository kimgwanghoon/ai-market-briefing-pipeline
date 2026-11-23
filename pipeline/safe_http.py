"""Bounded, HTTPS-only publisher fetches with an allowlist at every hop."""
from urllib.parse import urljoin, urlsplit
import requests


def read_html(url, allowed_hosts, getter=requests.get, max_bytes=2_000_000):
    for _ in range(4):
        try:
            parsed = urlsplit(url)
            if (parsed.scheme != 'https' or parsed.hostname not in allowed_hosts or parsed.username
                    or parsed.password or parsed.port not in (None,443)):
                return None
            with getter(url, headers={'User-Agent':'Mozilla/5.0'}, timeout=(5,8),
                        stream=True, allow_redirects=False) as response:
                if response.status_code in (301,302,303,307,308):
                    if not response.headers.get('Location'):
                        return None
                    url = urljoin(url, response.headers['Location'])
                    continue
                response.raise_for_status()
                mime = response.headers.get('Content-Type','').lower()
                if mime and not ('html' in mime or 'xhtml' in mime):
                    return None
                chunks = bytearray()
                for chunk in response.iter_content(chunk_size=16384):
                    if len(chunks)+len(chunk)>max_bytes:
                        return None
                    chunks.extend(chunk)
                return bytes(chunks)
        except (requests.RequestException, ValueError):
            return None
    return None
