"""Scan workspace and ZIP contents without printing secret values (stdlib only)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", ".venv311", "__pycache__", ".pytest_cache"}
PATTERNS = {
    "provider_key": re.compile(rb"\b(?:sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{30,}|gh[pousr]_[A-Za-z0-9]{30,})\b"),
    "private_key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "literal_key_assignment": re.compile(rb'''(?i)(?:GMS_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|KOSHA_SERVICE_KEY|api_key)\s*[=:]\s*["'][A-Za-z0-9_/%+=.-]{20,}["']'''),
}


def audit() -> dict:
    # Read the local keys only for exact comparisons; never return their values.
    secrets = []
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            value = value.strip().strip("\"'")
            if sep and name.strip() in {"GMS_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "KOSHA_SERVICE_KEY"} and len(value) >= 12 and not value.startswith("replace_"):
                secrets.append(value.encode())
    findings = []
    counts = {"files": 0, "zip_members": 0}
    excluded_env = []

    def check(label: str, data: bytes) -> None:
        kinds = [name for name, pattern in PATTERNS.items() if pattern.search(data)]
        if any(secret in data for secret in secrets):
            kinds.append("local_env_key_copy")
        if kinds:
            findings.append({"path": label, "kinds": kinds})

    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = [name for name in dirs if name not in SKIP]
        for name in files:
            path = Path(folder) / name
            label = path.relative_to(ROOT).as_posix()
            if name == ".env" or name.startswith(".env."):
                excluded_env.append(label)
                continue
            counts["files"] += 1
            check(label, path.read_bytes())
            if path.suffix.lower() == ".zip":
                with ZipFile(path) as archive:
                    for member in archive.infolist():
                        if member.is_dir():
                            continue
                        counts["zip_members"] += 1
                        member_label = label + "!" + member.filename
                        if any(part == ".env" or part.startswith(".env.") for part in Path(member.filename).parts):
                            findings.append({"path": member_label, "kinds": ["packaged_env"]})
                        check(member_label, archive.read(member))
    return {"counts": counts, "excluded_env": excluded_env, "exact_key_comparisons": len(secrets), "excluded_directories": sorted(SKIP), "findings": findings}


if __name__ == "__main__":
    result = audit()
    print(json.dumps(result, ensure_ascii=True, indent=2))
    raise SystemExit(bool(result["findings"]))
