"""Official DART original document extraction (bounded, no archive extraction to disk)."""
from io import BytesIO
from zipfile import ZipFile, BadZipFile
from defusedxml import ElementTree as ET
import requests
import re
import re
from pipeline.analysis.source_status import failure_code


def extract_document(data, limit=1600):
    try:
        with ZipFile(BytesIO(data)) as archive:
            files=[i for i in archive.infolist() if i.filename.lower().endswith('.xml') and not i.is_dir()]
            if not files or len(files)>30 or sum(i.file_size for i in files)>12_000_000:return ''
            # Largest XML is usually main filing; reject metadata-only/error XML.
            for info in sorted(files,key=lambda i:i.file_size,reverse=True):
                root=ET.fromstring(archive.read(info))
                if root.tag.lower().split('}')[-1] not in ('document','report'):continue
                pieces=[]
                for node in root.iter():
                    tag=node.tag.lower().split('}')[-1]
                    if tag in ('p','td','th','title','tu','te'):
                        t=re.sub(r'\s+',' ',' '.join(node.itertext())).strip()
                        if t:pieces.append(t)
                text=' | '.join(dict.fromkeys(pieces))
                if len(text)>=80:return text[:limit]
    except (BadZipFile,ValueError,OSError,ET.ParseError):pass
    except Exception:pass
    return ''


def fetch_original(receipt, key, limit=1600, diagnostics=None):
    def result(code, excerpt=''):
        if diagnostics is not None:
            diagnostics['status'] = code
        return excerpt

    if not key:
        return result('not_configured')
    if not re.fullmatch(r'\d{14}',receipt):
        return result('invalid_receipt')
    try:
        with requests.get('https://opendart.fss.or.kr/api/document.xml',params={'crtfc_key':key,'rcept_no':receipt},timeout=(5,12),stream=True,allow_redirects=False) as res:
            res.raise_for_status()
            if res.status_code!=200:
                return result(f'HTTP_{res.status_code}')
            data=bytearray()
            for chunk in res.iter_content(32768):
                if len(data)+len(chunk)>5_000_000:
                    return result('size_limit')
                data.extend(chunk)
        if not data.startswith(b'PK'):
            try:
                code = ET.fromstring(data).findtext('.//status','')
                if re.fullmatch(r'[0-9]{3}',code):
                    return result('DART_'+code)
            except (ET.ParseError, ValueError):
                pass
            return result('unexpected_format')
        excerpt=extract_document(bytes(data),limit)
        return result('verified' if excerpt else 'zip_no_readable_document',excerpt)
    except requests.RequestException as exc:
        return result(failure_code(exc))
