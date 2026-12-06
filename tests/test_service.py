from safeguide import service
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
    docs.upsert(ids=["A-1:p1:c1"], documents=["구리 측정 방법"], embeddings=[embedding("구리 측정 방법")], metadatas=[{"guide_no": "A-1", "source_url": GUIDE["fileDownloadUrl"]}])
    assert service.prepare_guide(GUIDE, chroma_dir=db) == (1, True)
    assert calls == ["download", "index"]
