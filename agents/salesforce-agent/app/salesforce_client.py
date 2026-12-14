"""A narrow Salesforce REST client for Files. No credentials enter tool arguments."""

import io
import re
import zipfile
from urllib.parse import urlsplit

import requests
from docx import Document
from pypdf import PdfReader

_TIMEOUT_SECONDS = 10
_MAX_BYTES = 5 * 1024 * 1024
_MAX_TEXT = 120_000
_FIELDS = "Id, Title, FileExtension, ContentDocumentId"
_DOCUMENT_ID = re.compile(r"(?<![a-z0-9])([a-z]{2,12}-[0-9]{1,10})(?![a-z0-9])", re.I)
_HOST = re.compile(r"(?:[a-z0-9][a-z0-9-]*\.)+my\.salesforce\.com")
_RECORD = re.compile(r"[a-zA-Z0-9]{15}(?:[a-zA-Z0-9]{3})?")


class SalesforceError(RuntimeError):
    def __init__(self, status: int):
        super().__init__(f"Salesforce request failed ({status})")
        self.status = status


def _raise_for_status(response) -> None:
    if not 200 <= response.status_code < 300:
        # Error responses and URLs can contain identifiers, queries or OAuth details.
        raise SalesforceError(response.status_code)


def instance_origin(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or not _HOST.fullmatch(parts.netloc) or parts.path not in ("", "/"):
        raise ValueError("Expected a Salesforce My Domain origin")
    return f"https://{parts.netloc}"


def record_id(value: str) -> str:
    if not _RECORD.fullmatch(value):
        raise ValueError("Invalid Salesforce record identifier")
    return value


def escape_sosl(query: str) -> str:
    return "".join(
        "\\" + c if c in r"""?&|!{}[]()^~*:\"'+-""" else c for c in " ".join(query.split())[:200]
    )


def extract_text(data: bytes, extension: str) -> str:
    if len(data) > _MAX_BYTES:
        raise ValueError("Document exceeds the download limit")
    extension = extension.lower().lstrip(".")
    if extension == "docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > 4 * _MAX_BYTES:
                raise ValueError("Document exceeds the decompression limit")
        doc = Document(io.BytesIO(data))
        paragraphs = [p.text for p in doc.paragraphs]
        paragraphs.extend(
            cell.text for table in doc.tables for row in table.rows for cell in row.cells
        )
        text = "\n".join(paragraphs)
    elif extension == "pdf":
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages[:20])
    elif extension in {"txt", "md", "csv"}:
        text = data.decode("utf-8-sig", errors="replace")
    else:
        return ""
    return text[:_MAX_TEXT].strip()


def snippet(text: str, query: str, limit: int = 1500) -> str:
    text = " ".join(text.split())
    terms = [query.strip(), *sorted(re.findall(r"[\w-]{4,}", query), key=len, reverse=True)]
    lowered = text.casefold()
    hit = next((lowered.find(t.casefold()) for t in terms if t and t.casefold() in lowered), 0)
    start = min(max(0, hit - limit // 4), max(0, len(text) - limit))
    return text[start : start + limit]


class SalesforceClient:
    def __init__(
        self, domain: str, client_id: str, client_secret: str, api_version: str | None = None
    ):
        self.domain = domain.strip().lower()
        if not _HOST.fullmatch(self.domain):
            raise ValueError("Use the My Domain hostname without a URL scheme")
        self.api_version = api_version or "v62.0"
        if not re.fullmatch(r"v\d{2,3}\.\d", self.api_version):
            raise ValueError("Invalid REST API version")
        self._client_id = client_id
        self._client_secret = client_secret

    def authenticate(self) -> tuple[str, str]:
        response = requests.post(
            f"https://{self.domain}/services/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            },
            timeout=_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        _raise_for_status(response)
        payload = response.json()
        return payload["access_token"], instance_origin(payload["instance_url"])

    def _query(self, token: str, instance: str, endpoint: str, query: str) -> dict:
        response = requests.get(
            f"{instance_origin(instance)}/services/data/{self.api_version}/{endpoint}",
            headers={"Authorization": f"Bearer {token}"},
            params={"q": query},
            timeout=_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        _raise_for_status(response)
        return response.json()

    def search_files(self, access_token: str, instance_url: str, query: str) -> list[dict]:
        escaped = escape_sosl(query)
        if not escaped:
            return []
        sosl = f"FIND {{{escaped}}} IN ALL FIELDS RETURNING ContentVersion({_FIELDS} WHERE IsLatest = true LIMIT 25)"
        hits = self._query(access_token, instance_url, "search", sosl).get("searchRecords", [])
        match = _DOCUMENT_ID.search(query)
        if hits or not match:
            return hits
        # A newly uploaded version can be readable before SOSL indexes its contents.
        # Only a validated document ID enters SOQL. Never interpolate the question.
        doc_id = match[1].upper()
        soql = (
            f"SELECT {_FIELDS} FROM ContentVersion WHERE IsLatest = true "
            f"AND Title LIKE '{doc_id}%' LIMIT 25"
        )
        rows = self._query(access_token, instance_url, "query", soql).get("records", [])
        return [
            row for row in rows if re.match(re.escape(doc_id) + r"(?![A-Z0-9])", row["Title"], re.I)
        ]

    def download_version_text(
        self, access_token: str, instance_url: str, version_id: str, extension: str
    ) -> str:
        base = f"{instance_origin(instance_url)}/services/data/{self.api_version}"
        with requests.get(
            f"{base}/sobjects/ContentVersion/{record_id(version_id)}/VersionData",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
            stream=True,
            allow_redirects=False,
        ) as response:
            _raise_for_status(response)
            content = bytearray()
            for block in response.iter_content(64 * 1024):
                content.extend(block)
                if len(content) > _MAX_BYTES:
                    raise ValueError("Document exceeds the download limit")
        return extract_text(bytes(content), extension)
