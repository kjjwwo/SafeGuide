"""Hermetic test environment: no real keys, no real index.

Set before any test module (or the Streamlit app under AppTest) imports
anything.  ``load_dotenv()`` never overrides a variable that already exists,
even an empty one, so the local ``.env`` cannot inject real credentials into
the test process.  A test that accidentally reaches a provider fails with an
authentication error instead of spending tokens.
"""

from __future__ import annotations

import os
import shutil
import tempfile

TEST_ENV = {
    "LLM_PROVIDER": "gms",
    "LLM_MODEL": "",
    "GMS_KEY": "test-dummy-gms-key",
    # Reserved test domain: a request that escapes the test doubles cannot resolve.
    "GMS_BASE_URL": "https://gms.example.invalid/v1/",
    "OPENAI_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "EMBEDDING_PROVIDER": "gms",
    "KOSHA_SERVICE_KEY": "",
}

_chroma_dir: str | None = None


def pytest_configure(config) -> None:
    global _chroma_dir
    os.environ.update(TEST_ENV)
    # Never read or write the real Chroma index from tests.
    _chroma_dir = tempfile.mkdtemp(prefix="safeguide-test-chroma-")
    os.environ["SAFEGUIDE_CHROMA_DIR"] = _chroma_dir


def pytest_unconfigure(config) -> None:
    if _chroma_dir:
        # Chroma may still hold SQLite handles on Windows; leftovers are in TEMP.
        shutil.rmtree(_chroma_dir, ignore_errors=True)
