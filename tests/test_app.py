from pathlib import Path

from streamlit.testing.v1 import AppTest


APP = Path(__file__).resolve().parents[1] / "app.py"


def test_app_loads_guide_chat_explorer_and_disclaimer():
    app = AppTest.from_file(str(APP)).run(timeout=20)
    assert len(app.exception) == 0
    assert app.title[0].value == "SafeGuide AI"
    assert len(app.selectbox) == 1
    assert len(app.radio) == 1
    assert app.radio(key="active_section").value == "지침 질의응답"
    assert len(app.warning) == 1


def test_explorer_shows_only_matching_metadata():
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.radio(key="active_section").set_value("문서 찾기").run(timeout=20)
    app.text_input(key="explore_condition").set_value("2018년 구리")
    app.button(key="explore_button").click().run(timeout=20)
    assert len(app.exception) == 0
    matches = [item.value for item in app.markdown if "A-1-2018" in item.value]
    assert matches
    assert not any("A-4-2018" in item.value for item in app.markdown)


def test_chat_errors_hide_internal_details(monkeypatch):
    import safeguide.service as service

    def fail(item, on_progress=None):
        raise RuntimeError("private-request-detail")

    monkeypatch.setattr(service, "prepare_guide", fail)
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.chat_input[0].set_value("구리 측정 방법?").run(timeout=20)
    assert len(app.exception) == 0
    assert len(app.session_state["messages"]) == 2
    assert app.session_state["messages"][-1]["status"] == "error"
    assert "private-request-detail" not in app.session_state["messages"][-1]["content"]


def test_chat_history_is_restored_when_guide_is_reselected(monkeypatch):
    import importlib

    service = importlib.import_module("safeguide.service")
    answer = importlib.import_module("safeguide.answer")
    monkeypatch.setattr(service, "prepare_guide", lambda item, on_progress=None: (1, True))
    monkeypatch.setattr(answer, "answer_question", lambda question, guide_no, top_k, retrieval_query: {"answer": "검증 답변 [1]", "citations": [], "status": "answered"})
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.chat_input[0].set_value("구리 측정 방법?").run(timeout=20)
    assert len(app.session_state["messages"]) == 2
    app.selectbox[0].set_value("A-10-2018").run(timeout=20)
    assert len(app.exception) == 0
    assert app.session_state["selected_guide_no"] == "A-10-2018"
    assert app.session_state["messages"] == []
    app.selectbox[0].set_value("A-1-2018").run(timeout=20)
    assert len(app.exception) == 0
    assert len(app.session_state["messages"]) == 2


def test_all_guides_chat_uses_an_isolated_history(monkeypatch):
    import importlib

    answer = importlib.import_module("safeguide.answer")
    monkeypatch.setattr(answer, "answer_all_guides", lambda question, top_k: {
        "answer": "검증 답변 [1]", "citations": [], "claims": [], "status": "answered", "retrieved_count": 4, "usable_pdf_count": 2,
    })
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.radio(key="active_section").set_value("전체 지침에 질문하기").run(timeout=20)
    app.chat_input[0].set_value("구리 측정 방법?").run(timeout=20)
    assert len(app.exception) == 0
    assert len(app.session_state["all_guides_messages"]) == 2
    assert app.session_state["messages"] == []


def test_all_guides_view_discloses_partial_semantic_coverage(monkeypatch):
    import safeguide.semantic_index as semantic_index

    monkeypatch.setattr(semantic_index, "semantic_index_coverage", lambda: (1, 10))
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.radio(key="active_section").set_value("전체 지침에 질문하기").run(timeout=20)
    assert len(app.exception) == 0
    assert any("1/10" in item.value for item in app.caption)
    assert any("일부만 완료" in item.value for item in app.warning)


def test_checklist_is_offered_only_as_a_source_checked_draft():
    app = AppTest.from_file(str(APP)).run(timeout=20)
    assert len(app.exception) == 0
    assert app.button(key="make_checklist").label == "선택 지침으로 점검 초안 만들기"


def test_chat_search_uses_selected_title_and_explains_top_k(monkeypatch):
    import importlib

    service = importlib.import_module("safeguide.service")
    answer = importlib.import_module("safeguide.answer")
    queries = []
    monkeypatch.setattr(service, "prepare_guide", lambda item, on_progress=None: (1, True))

    def respond(question, guide_no, top_k, retrieval_query):
        queries.append((question, guide_no, top_k, retrieval_query))
        return {"answer": "검증 답변 [1]", "citations": [], "status": "answered", "retrieved_count": 5, "usable_pdf_count": 2}

    monkeypatch.setattr(answer, "answer_question", respond)
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.chat_input[0].set_value("구리 사용 가이드라인").run(timeout=20)
    assert len(app.exception) == 0
    assert queries[0][3].startswith("구리에 대한 작업환경측정,분석 기술지침")
    assert queries[0][3].endswith("구리 사용 가이드라인")
    assert any("검색 후보 5건" in item.value and "PDF 발췌 2건" in item.value for item in app.caption)


def test_formula_question_uses_verified_table_path(monkeypatch):
    import importlib

    service = importlib.import_module("safeguide.service")
    table_qa = importlib.import_module("safeguide.table_qa")
    monkeypatch.setattr(service, "prepare_guide", lambda item, on_progress=None: (1, True))
    monkeypatch.setattr(table_qa, "answer_formula_question", lambda question, item: {
        "answer": "분자식은 Cu입니다 [1].", "citations": [], "status": "answered",
        "retrieved_count": 1, "usable_pdf_count": 1,
    })
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.chat_input[0].set_value("구리의 분자식과 화학식은?").run(timeout=20)
    assert len(app.exception) == 0
    assert "Cu" in app.session_state["messages"][-1]["content"]


def test_explorer_previews_selected_local_pdf(monkeypatch):
    import importlib
    from io import BytesIO

    from PIL import Image

    preview = importlib.import_module("safeguide.pdf_preview")
    buffer = BytesIO()
    Image.new("RGB", (2, 2), "white").save(buffer, format="PNG")
    monkeypatch.setattr(preview, "load_pdf_preview", lambda item, page_number=1: (buffer.getvalue(), b"%PDF-test", 2))
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.radio(key="active_section").set_value("문서 찾기").run(timeout=20)
    app.text_input(key="recommend_query").set_value("알루미늄 용접 작업")
    app.button(key="recommend_button").click().run(timeout=20)
    app.button(key="recommend_pdf_A-10-2018").click().run(timeout=20)
    assert len(app.exception) == 0
    assert len(app.image) == 1
    assert app.session_state["preview"] == {"slot": "finder_A-10-2018", "guide_no": "A-10-2018", "page": 1}
    assert app.button(key="recommend_pdf_A-10-2018").label == "미리보기 닫기"
    assert app.button(key="preview_finder_A-10-2018_prev").disabled
    app.button(key="preview_finder_A-10-2018_next").click().run(timeout=20)
    assert len(app.exception) == 0
    assert app.session_state["preview"]["page"] == 2
    assert app.button(key="preview_finder_A-10-2018_next").disabled
    app.button(key="preview_finder_A-10-2018_prev").click().run(timeout=20)
    assert app.session_state["preview"]["page"] == 1


def test_recommendation_hands_guide_to_existing_chat():
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.radio(key="active_section").set_value("문서 찾기").run(timeout=20)
    app.text_input(key="recommend_query").set_value("알루미늄 용접 작업")
    app.button(key="recommend_button").click().run(timeout=20)
    app.button(key="recommend_ask_A-10-2018").click().run(timeout=20)
    assert len(app.exception) == 0
    assert app.radio(key="active_section").value == "지침 질의응답"
    assert app.selectbox(key="guide_select").value == "A-10-2018"
    assert app.session_state["messages"] == []
    assert len(app.chat_input) == 1


def test_selected_pdf_preview_can_be_closed():
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.button(key="preview_selected").click().run(timeout=20)
    assert len(app.image) == 1
    app.button(key="preview_selected").click().run(timeout=20)
    assert len(app.exception) == 0
    assert len(app.image) == 0


def test_citation_preview_opens_the_cited_pdf_page(monkeypatch):
    import importlib
    from io import BytesIO

    from PIL import Image

    service = importlib.import_module("safeguide.service")
    answer = importlib.import_module("safeguide.answer")
    preview = importlib.import_module("safeguide.pdf_preview")
    buffer = BytesIO()
    Image.new("RGB", (2, 2), "white").save(buffer, format="PNG")
    monkeypatch.setattr(service, "prepare_guide", lambda item, on_progress=None: (1, True))
    monkeypatch.setattr(
        answer,
        "answer_question",
        lambda question, guide_no, top_k, retrieval_query: {
            "answer": "검증 답변 [1]",
            "citations": [{
                "number": 1,
                "guide_no": "A-10-2018",
                "title": "알루미늄 용접 관련 지침",
                "page": 2,
                "url": "https://example.test/A-10-2018.pdf",
            }],
            "status": "answered",
        },
    )
    monkeypatch.setattr(
        preview,
        "load_pdf_preview",
        lambda item, page_number=1: (buffer.getvalue(), b"%PDF-test", 2),
    )

    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.chat_input[0].set_value("알루미늄 용접 작업은?").run(timeout=20)
    app.button(key="chat_1_1").click().run(timeout=20)

    assert len(app.exception) == 0
    assert len(app.image) == 1
    assert app.session_state["preview"] == {"slot": "chat_1_1", "guide_no": "A-10-2018", "page": 2}

    # Opening another preview closes the first one: only one is ever shown.
    app.button(key="preview_selected").click().run(timeout=20)
    assert len(app.image) == 1
    assert app.session_state["preview"]["page"] == 1
    assert app.button(key="chat_1_1").label == "이 페이지 미리보기"
    app.button(key="preview_selected").click().run(timeout=20)
    assert app.session_state["preview"] is None
    assert len(app.image) == 0


def test_all_guides_citation_preview_opens_in_place(monkeypatch):
    import importlib
    from io import BytesIO

    from PIL import Image

    answer = importlib.import_module("safeguide.answer")
    preview = importlib.import_module("safeguide.pdf_preview")
    buffer = BytesIO()
    Image.new("RGB", (2, 2), "white").save(buffer, format="PNG")
    citations = [
        {"number": 1, "guide_no": "A-10-2018", "title": "알루미늄 지침", "page": 2, "url": "https://example.test/1.pdf"},
        {"number": 2, "guide_no": "A-1-2018", "title": "구리 지침", "page": 9, "url": "https://example.test/2.pdf"},
    ]
    monkeypatch.setattr(answer, "answer_all_guides", lambda question, top_k: {"answer": "검증 답변 [1][2]", "citations": citations, "claims": [], "status": "answered", "retrieved_count": 2, "usable_pdf_count": 2})
    monkeypatch.setattr(preview, "load_pdf_preview", lambda item, page_number=1: (buffer.getvalue(), b"%PDF-test", 12))

    app = AppTest.from_file(str(APP)).run(timeout=20)
    selected = app.selectbox(key="guide_select").value
    app.radio(key="active_section").set_value("전체 지침에 질문하기").run(timeout=20)
    app.chat_input[0].set_value("질문").run(timeout=20)
    app.button(key="all_chat_1_1").click().run(timeout=20)
    assert len(app.exception) == 0
    assert len(app.image) == 1
    assert app.session_state["preview"] == {"slot": "all_chat_1_1", "guide_no": "A-10-2018", "page": 2}
    app.button(key="all_chat_1_2").click().run(timeout=20)
    assert len(app.image) == 1
    assert app.session_state["preview"] == {"slot": "all_chat_1_2", "guide_no": "A-1-2018", "page": 9}
    # Previewing a citation does not change the guide chosen in the sidebar.
    assert app.selectbox(key="guide_select").value == selected
    assert app.radio(key="active_section").value == "전체 지침에 질문하기"


def test_withheld_answer_shows_plain_language_reason(monkeypatch):
    import importlib

    service = importlib.import_module("safeguide.service")
    answer = importlib.import_module("safeguide.answer")
    monkeypatch.setattr(service, "prepare_guide", lambda item, on_progress=None: (1, True))
    monkeypatch.setattr(answer, "answer_question", lambda question, guide_no, top_k, retrieval_query: {
        "answer": answer.INSUFFICIENT, "citations": [], "status": "insufficient_evidence", "withhold_reason": "number_not_in_quote",
        "retrieved_count": 3, "usable_pdf_count": 1,
    })
    app = AppTest.from_file(str(APP)).run(timeout=20)
    app.chat_input[0].set_value("구리 측정 유량은?").run(timeout=20)
    assert len(app.exception) == 0
    assert any("보류 사유: 인용 문구에 없는 숫자" in item.value for item in app.caption)
