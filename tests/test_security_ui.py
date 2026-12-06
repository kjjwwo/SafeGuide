"""Inject private error details and inspect Streamlit's rendered element tree."""
import importlib
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"
PRIVATE = "audit-private-key-marker | PROMPT_FULL_TEXT_MARKER | Traceback (most recent call last)"
RECORD = {"techGdlnNo": "A-1-2018", "techGdlnNm": "구리 기술지침", "techGdlnOfancYmd": "2018-01-01", "fileDownloadUrl": "https://portal.kosha.or.kr/file/1"}


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("GMS_KEY", "audit-dummy-credential")
    monkeypatch.setenv("SAFEGUIDE_CHROMA_DIR", str(tmp_path / "chroma"))
    metadata = importlib.import_module("safeguide.metadata")
    index = importlib.import_module("safeguide.index")
    service = importlib.import_module("safeguide.service")
    semantic = importlib.import_module("safeguide.semantic_index")
    monkeypatch.setattr(metadata, "collect", lambda *a, **k: ([RECORD], 1, "audit-fixture"))
    collection = type("Collection", (), {"count": lambda self: 1})()
    monkeypatch.setattr(index, "open_collections", lambda *a, **k: (collection, collection))
    monkeypatch.setattr(service, "prepare_guide", lambda *a, **k: (1, True))
    monkeypatch.setattr(semantic, "semantic_index_coverage", lambda: (1, 1))
    # Prevent cached metadata from an earlier AppTest hiding a startup failure.
    import streamlit as st
    st.cache_data.clear()
    return monkeypatch


@pytest.mark.parametrize("scenario", ["metadata", "prepare", "answer", "all_guides", "checklist", "preview", "recommend", "explore"])
@pytest.mark.parametrize("error_type", [ValueError, RuntimeError])
def test_error_screen_hides_private_details(isolated, scenario, error_type):
    targets = {
        "metadata": ("metadata", "collect"), "prepare": ("service", "prepare_guide"),
        "answer": ("answer", "answer_question"), "all_guides": ("answer", "answer_all_guides"),
        "checklist": ("checklist", "draft_checklist"), "preview": ("pdf_preview", "load_pdf_preview"),
        "recommend": ("recommend", "recommend_guides"), "explore": ("explore", "explore_guides"),
    }
    module, function = targets[scenario]
    def injected_failure(*args, **kwargs):
        raise error_type(PRIVATE)

    isolated.setattr(importlib.import_module("safeguide." + module), function, injected_failure)
    app = AppTest.from_file(str(APP)).run(timeout=30)
    if scenario in {"prepare", "answer"}:
        app.chat_input[0].set_value("구리 작업 시 주의사항?").run(timeout=30)
    elif scenario == "all_guides":
        app.radio(key="active_section").set_value("전체 지침에 질문하기").run(timeout=30)
        app.chat_input[0].set_value("구리 작업 시 주의사항?").run(timeout=30)
    elif scenario == "checklist":
        app.button(key="make_checklist").click().run(timeout=30)
    elif scenario == "preview":
        app.button(key="preview_selected").click().run(timeout=30)
    elif scenario in {"recommend", "explore"}:
        app.radio(key="active_section").set_value("문서 찾기").run(timeout=30)
        key = "recommend_query" if scenario == "recommend" else "explore_condition"
        button = "recommend_button" if scenario == "recommend" else "explore_button"
        app.text_input(key=key).set_value("구리")
        app.button(key=button).click().run(timeout=30)
    assert len(app.exception) == 0
    # Includes status containers, markdown, captions and other rendered elements.
    rendered = str(app)
    for marker in ("audit-private-key-marker", "PROMPT_FULL_TEXT_MARKER", "Traceback (most recent call last)", "audit-dummy-credential"):
        assert marker not in rendered
    notices = [element.value for kind in ("error", "info", "markdown") for element in app.get(kind)]
    assert any(any(word in str(value) for word in ("오류", "못", "실패", "보류")) for value in notices)
