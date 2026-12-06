"""F2001: collect and validate KOSHA GUIDE metadata."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API_URL = "https://apis.data.go.kr/B552468/koshaguide/getKoshaGuide"
ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("techGdlnNm", "techGdlnNo", "techGdlnOfancYmd", "fileDownloadUrl")


def metadata_path() -> Path:
    return ROOT / os.getenv("SAFEGUIDE_METADATA_JSON", "data/metadata.json")


def normalize_items(items: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Keep only source fields and one item per actual guide number."""
    result: dict[str, dict[str, str]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        record = {field: str(item.get(field) or "").strip() for field in FIELDS}
        if not record["techGdlnNo"] or not record["techGdlnNm"]:
            continue
        number = record["techGdlnNo"]
        previous = result.get(number)
        if previous is None or record["techGdlnOfancYmd"] > previous["techGdlnOfancYmd"]:
            result[number] = record
    return sorted(result.values(), key=lambda x: x["techGdlnNo"])


def parse_response(payload: dict[str, Any]) -> tuple[list[dict[str, str]], int]:
    header = payload.get("response", {}).get("header", payload.get("header", {}))
    if header and str(header.get("resultCode")) != "00":
        raise ValueError(f"KOSHA API resultCode: {header.get('resultCode')}")
    body = payload.get("response", {}).get("body", payload.get("body"))
    if not isinstance(body, dict):
        raise ValueError("KOSHA API response has no body")
    raw = body.get("items", {}).get("item", [])
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        raise ValueError("KOSHA API items.item is invalid")
    return normalize_items(raw), int(body.get("totalCount", len(raw)))


def _session() -> requests.Session:
    session = requests.Session()
    retry = Retry(total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def collect_api(service_key: str, *, page_size: int = 100, session: requests.Session | None = None) -> tuple[list[dict[str, str]], int]:
    if not service_key or service_key.startswith("replace_"):
        raise ValueError("KOSHA_SERVICE_KEY is required")
    if not 1 <= page_size <= 1000:
        raise ValueError("page_size must be 1..1000")
    client = session or _session()
    records: list[dict[str, str]] = []
    total = None
    page = 1
    while total is None or (page - 1) * page_size < total:
        try:
            response = client.get(API_URL, params={"serviceKey": service_key, "callApiId": "1050", "pageNo": page, "numOfRows": page_size}, timeout=30)
            response.raise_for_status()
            payload = response.json()
            header = payload.get("response", {}).get("header", payload.get("header", {}))
            if str(header.get("resultCode")) != "00":
                raise ValueError("Missing or failed KOSHA API success code")
            batch, reported_total = parse_response(payload)
        except (requests.RequestException, ValueError):
            # HTTP error text may contain the URL and its serviceKey: do not expose it.
            raise RuntimeError(f"KOSHA API request failed on page {page}") from None
        if total is None:
            total = reported_total
        if not batch and (page - 1) * page_size < total:
            raise RuntimeError(f"KOSHA API returned an empty page before totalCount on page {page}")
        records.extend(batch)
        page += 1
    return normalize_items(records), total or 0


def save_metadata(path: Path, records: list[dict[str, str]], *, source: str, total_count: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"source": source, "totalCount": total_count, "collectedAt": datetime.now(timezone.utc).isoformat(), "items": normalize_items(records)}
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def load_metadata(path: Path) -> tuple[list[dict[str, str]], int, str]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(payload, list):
        items = payload
        total = len(items)
        source = "existing metadata.json"
    elif isinstance(payload, dict) and "items" in payload and isinstance(payload["items"], list):
        items = payload["items"]
        total = int(payload.get("totalCount", len(items)))
        source = str(payload.get("source", "existing metadata.json"))
    else:
        items, total = parse_response(payload)
        source = "existing API response"
    records = normalize_items(items)
    if not records:
        raise ValueError(f"No valid metadata items in {path}")
    return records, total, source


def collect(source: str = "auto", *, path: Path | None = None, sample_path: Path | None = None, service_key: str | None = None) -> tuple[list[dict[str, str]], int, str]:
    target = path or metadata_path()
    sample = sample_path or ROOT / "test.json"
    if source not in {"auto", "api", "sample"}:
        raise ValueError("source must be auto, api or sample")
    if source == "auto" and target.exists():
        return load_metadata(target)
    if source in {"auto", "sample"} and sample.exists():
        records, total, _ = load_metadata(sample)
        save_metadata(target, records, source="sample", total_count=total)
        return records, total, "sample"
    if source == "sample":
        raise FileNotFoundError(sample)
    records, total = collect_api(service_key or os.getenv("KOSHA_SERVICE_KEY", ""))
    save_metadata(target, records, source="api", total_count=total)
    return records, total, "api"
