from safeguide import service
from safeguide.pdf_text import TEXT_EXTRACTOR
from safeguide.index import embedding, open_collections


GUIDE = {"techGdlnNm": "구리 지침", "techGdlnNo": "A-1", "techGdlnOfancYmd": "2024-01-01", "fileDownloadUrl": "https://portal.kosha.or.kr/file/1"}


def test_switch_guide_preserves_separate_history_for_each_guide():
    state = {}
    service.switch_guide(state, "A-1")
    state["messages"].append({"role": "user", "content": "질문"})
    service.switch_guide(state, "A-1")
    assert len(state["messages"]) == 1
    service.switch_guide(state, "B-2")
    assert state["messages"] == []
    assert state["checklist"] is None
    state["messages"].append({"role": "user", "content": "B question"})
    service.switch_guide(state, "A-1")
    assert len(state["messages"]) == 1
    service.switch_guide(state, "B-2")
    assert state["messages"] == [{"role": "user", "content": "B question"}]


def test_prepare_reuses_same_source_or_indexes_when_missing(tmp_path, monkeypatch):
    db = tmp_path / "chroma"
    calls = []
    monkeypatch.setattr(service, "download_pdf", lambda item, directory: calls.append("download") or tmp_path / "guide.pdf")
    monkeypatch.setattr(service, "index_pdf", lambda item, path, chroma_dir: calls.append("index") or 2)
    assert service.prepare_guide(GUIDE, chroma_dir=db) == (2, False)
    assert calls == ["download", "index"]
    _, docs = open_collections(db)
    docs.upsert(ids=["A-1:p1:c1"], documents=["구리 측정 방법"], embeddings=[embedding("구리 측정 방법")], metadatas=[{"guide_no": "A-1", "source_url": GUIDE["fileDownloadUrl"], "text_extractor": TEXT_EXTRACTOR}])
    assert service.prepare_guide(GUIDE, chroma_dir=db) == (1, True)
    assert calls == ["download", "index"]


def test_prepare_rechunks_when_extractor_version_changes(tmp_path, monkeypatch):
    db = tmp_path / "chroma"
    calls = []
    monkeypatch.setattr(service, "download_pdf", lambda item, directory: calls.append("download") or tmp_path / "guide.pdf")
    monkeypatch.setattr(service, "index_pdf", lambda item, path, chroma_dir: calls.append("index") or 3)
    _, docs = open_collections(db)
    docs.upsert(ids=["A-1:p1:c1"], documents=["구리 측정 방법"], embeddings=[embedding("구리 측정 방법")], metadatas=[{"guide_no": "A-1", "source_url": GUIDE["fileDownloadUrl"]}])
    assert service.prepare_guide(GUIDE, chroma_dir=db) == (3, False)
    assert calls == ["download", "index"]


ITEM = {"techGdlnNo": "G-1-2020", "techGdlnNm": "안전대 사용지침", "fileDownloadUrl": "https://portal.kosha.or.kr/x"}


def _route(monkeypatch, question, *, review=False, table_reason="no_matching_cell"):
    import safeguide.answer as answer
    import safeguide.service as service
    import safeguide.table_qa as table_qa

    calls = []
    monkeypatch.setattr(table_qa, "has_table_review", lambda item, review_dir=None: review)
    monkeypatch.setattr(table_qa, "answer_table_question", lambda question, item: calls.append("table") or {"status": "needs_manual_review", "citations": [], "table_review_reason": table_reason})
    monkeypatch.setattr(table_qa, "answer_formula_question", lambda question, item: calls.append("formula") or {"status": "answered", "citations": []})
    monkeypatch.setattr(answer, "answer_question", lambda question, guide_no, top_k, retrieval_query: calls.append("text") or {"status": "answered", "citations": []})
    service.answer_for_guide(ITEM, question)
    return calls


def test_value_word_without_table_review_uses_text_route(monkeypatch):
    assert _route(monkeypatch, "안전대 사용 기준은?") == ["text"]


def test_question_not_naming_a_reviewed_cell_falls_back_to_text_route(monkeypatch):
    assert _route(monkeypatch, "안전대 사용 기준은?", review=True) == ["table", "text"]


def test_ambiguous_reviewed_cell_stays_withheld(monkeypatch):
    assert _route(monkeypatch, "표 1의 농도 값은?", review=True, table_reason="ambiguous_row_or_column") == ["table"]


def test_formula_question_uses_formula_route(monkeypatch):
    assert _route(monkeypatch, "구리의 분자식은?") == ["formula"]


def test_table_hint_ignores_words_that_merely_contain_pyo():
    from safeguide.table_qa import is_table_question

    assert not is_table_question("대표적인 보호구와 표시 사항은?")
    assert is_table_question("표 2를 보여줘")
    assert is_table_question("노출 기준은?")
