"""F2004: search KOSHA API, select real candidates and cache their PDFs."""

from __future__ import annotations

import os
import re
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

import pymupdf
import requests

from .metadata import API_URL, ROOT, _session, normalize_items, parse_response
from .llm import chat_model

MAX_PDF_BYTES = 30 * 1024 * 1024


def pdf_directory() -> Path:
    return ROOT / os.getenv("SAFEGUIDE_PDF_DIR", "data/pdfs")


def search_guides(term: str, *, service_key: str | None = None, session: requests.Session | None = None, page_size: int = 100) -> list[dict[str, str]]:
    key = service_key or os.getenv("KOSHA_SERVICE_KEY", "")
    if not key or key.startswith("replace_"):
        raise ValueError("KOSHA_SERVICE_KEY is required")
    if not term.strip() or not 1 <= page_size <= 100:
        raise ValueError("A search term and valid page_size are required")
    client = session or _session()
    try:
        response = client.get(API_URL, params={"serviceKey": key, "callApiId": "1050", "techGdlnNm": term, "pageNo": 1, "numOfRows": page_size}, timeout=30)
        response.raise_for_status()
        payload = response.json()
        header = payload.get("response", {}).get("header", payload.get("header", {}))
        if str(header.get("resultCode")) != "00":
            raise ValueError("KOSHA API did not report success")
        records, _ = parse_response(payload)
        return records
    except (requests.RequestException, ValueError):
        raise RuntimeError("KOSHA API title search failed") from None


def select_candidates(question: str, candidates: list[dict[str, str]], *, model=None, limit: int = 3) -> list[dict[str, str]]:
    if not candidates:
        return []
    by_number: dict[str, dict[str, str]] = {}
    for candidate in candidates:
        for item in normalize_items([candidate]):
            by_number.setdefault(item["techGdlnNo"], item)
        if len(by_number) >= 20:
            break
    catalog = "\n".join(f"{number} | {item['techGdlnNm']} | {item['techGdlnOfancYmd']}" for number, item in by_number.items())
    llm = model or chat_model()
    try:
        response = llm.invoke([
            ("system", "Select relevant KOSHA GUIDE candidates only from the supplied catalog. Return JSON only: {\"guide_numbers\":[\"number\"]}. Choose at most 3. Do not invent numbers or sources."),
            ("human", f"질문: {question}\nAPI 후보:\n{catalog}"),
        ])
        data = json.loads(str(response.content).strip().removeprefix("```json").removesuffix("```").strip())
        numbers = data.get("guide_numbers")
        if not isinstance(numbers, list):
            raise ValueError("Invalid candidate response")
        selected = []
        for number in numbers:
            if number in by_number and by_number[number] not in selected:
                selected.append(by_number[number])
        return selected[:limit]
    except Exception:
        raise RuntimeError("LLM candidate selection failed") from None


def _trusted_kosha_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname is not None and (parsed.hostname == "kosha.or.kr" or parsed.hostname.endswith(".kosha.or.kr"))


def download_pdf(item: dict[str, str], *, directory: Path | None = None, session: requests.Session | None = None) -> Path:
    url = item["fileDownloadUrl"]
    if not _trusted_kosha_url(url):
        raise ValueError("PDF URL is not a KOSHA HTTPS address")
    guide_no = item["techGdlnNo"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", guide_no):
        raise ValueError("Invalid guide number for PDF filename")
    target_dir = directory or pdf_directory()
    url_digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    target = target_dir / f"{guide_no}-{url_digest}.pdf"
    if target.exists():
        with pymupdf.open(target) as existing:
            if existing.page_count > 0:
                return target
        raise ValueError("Cached PDF is invalid")
    client = session or _session()
    try:
        response = client.get(url, timeout=60, stream=True, headers={"User-Agent": "Mozilla/5.0 (compatible; SafeGuideAI/0.1)", "Accept": "application/pdf,*/*"})
        response.raise_for_status()
        if not _trusted_kosha_url(response.url):
            raise ValueError("PDF redirected outside KOSHA")
        content = bytearray()
        for chunk in response.iter_content(chunk_size=65536):
            content.extend(chunk)
            if len(content) > MAX_PDF_BYTES:
                raise ValueError("PDF exceeds size limit")
        if not content.startswith(b"%PDF"):
            raise ValueError("Downloaded file is not PDF")
        with pymupdf.open(stream=bytes(content), filetype="pdf") as pdf:
            if pdf.page_count == 0:
                raise ValueError("Downloaded PDF has no pages")
    except (requests.RequestException, ValueError, pymupdf.FileDataError):
        raise RuntimeError(f"KOSHA PDF download failed for {guide_no}") from None
    target_dir.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".pdf.tmp")
    temp.write_bytes(content)
    temp.replace(target)
    return target
