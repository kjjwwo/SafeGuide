import json

import pytest

from safeguide import ingest
from safeguide.metadata import save_metadata


GUIDE = {"techGdlnNm": "구리 작업환경측정", "techGdlnNo": "A-1-2018", "techGdlnOfancYmd": "2018-11-27", "fileDownloadUrl": "https://portal.kosha.or.kr/file/1"}


def test_ingest_pipeline_uses_selected_metadata_and_real_candidate(tmp_path, monkeypatch):
    source = tmp_path / "metadata.json"
    save_metadata(source, [GUIDE], source="test", total_count=1)
    calls = []

    def terms(title, question):
        calls.append(("terms", title, question))
        return ["구리"]

    def search(term):
        calls.append(("api", term))
        return [GUIDE]

    def select(question, candidates):
        calls.append(("select", len(candidates)))
        return [candidates[0]]

    monkeypatch.setattr(ingest, "generate_search_terms", terms)
    monkeypatch.setattr(ingest, "search_guides", search)
    monkeypatch.setattr(ingest, "select_candidates", select)
    monkeypatch.setattr(ingest, "download_pdf", lambda item, directory: tmp_path / "guide.pdf")
    monkeypatch.setattr(ingest, "index_pdf", lambda item, path, **kwargs: 2)

    result = ingest.ingest_guide("A-1-2018", "측정 방법?", metadata_file=source, search_cache_path=tmp_path / "cache.json")
    assert [step[0] for step in calls] == ["terms", "api", "select"]
    assert result == [{"guide_no": "A-1-2018", "title": GUIDE["techGdlnNm"], "chunks_indexed": 2, "source_url": GUIDE["fileDownloadUrl"]}]


def test_unknown_guide_stops_before_external_calls(tmp_path):
    source = tmp_path / "metadata.json"
    save_metadata(source, [GUIDE], source="test", total_count=1)
    with pytest.raises(ValueError, match="not in local metadata"):
        ingest.ingest_guide("FAKE", "질문", metadata_file=source)


def test_one_failed_title_search_keeps_other_candidates(tmp_path, monkeypatch):
    source = tmp_path / "metadata.json"
    other = {**GUIDE, "techGdlnNo": "B-2-2020", "techGdlnNm": "다른 지침"}
    save_metadata(source, [GUIDE], source="test", total_count=1)
    monkeypatch.setattr(ingest, "generate_search_terms", lambda title, question: ["긴 제목", "짧은 검색어"])

    def search(term):
        if term == "긴 제목":
            raise RuntimeError("KOSHA API title search failed")
        return [other]

    monkeypatch.setattr(ingest, "search_guides", search)
    monkeypatch.setattr(ingest, "select_candidates", lambda question, candidates: [other])
    monkeypatch.setattr(ingest, "download_pdf", lambda item, directory: tmp_path / "guide.pdf")
    monkeypatch.setattr(ingest, "index_pdf", lambda item, path, **kwargs: 1)
    result = ingest.ingest_guide("A-1-2018", "질문", metadata_file=source, search_cache_path=None)
    assert [item["guide_no"] for item in result] == ["A-1-2018", "B-2-2020"]


def test_selected_guide_is_indexed_when_llm_omits_it_and_term_results_are_cached(tmp_path, monkeypatch):
    source, cache = tmp_path / "metadata.json", tmp_path / "cache.json"
    other = {**GUIDE, "techGdlnNo": "B-2-2020", "techGdlnNm": "다른 지침", "fileDownloadUrl": "https://portal.kosha.or.kr/file/2"}
    save_metadata(source, [GUIDE], source="test", total_count=1)
    calls, indexed = [], []
    monkeypatch.setattr(ingest, "generate_search_terms", lambda title, question: ["구리"])
    monkeypatch.setattr(ingest, "search_guides", lambda term: calls.append(term) or [other])
    monkeypatch.setattr(ingest, "select_candidates", lambda question, candidates: [other])
    monkeypatch.setattr(ingest, "download_pdf", lambda item, directory: tmp_path / f"{item['techGdlnNo']}.pdf")
    monkeypatch.setattr(ingest, "index_pdf", lambda item, path, **kwargs: indexed.append(item["techGdlnNo"]) or 1)
    first = ingest.ingest_guide("A-1-2018", "측정 방법?", metadata_file=source, search_cache_path=cache)
    second = ingest.ingest_guide("A-1-2018", "측정 방법?", metadata_file=source, search_cache_path=cache)
    assert [item["guide_no"] for item in first] == ["A-1-2018", "B-2-2020"]
    assert [item["guide_no"] for item in second] == ["A-1-2018", "B-2-2020"]
    assert calls == ["구리"]
    assert indexed == ["A-1-2018", "B-2-2020", "A-1-2018", "B-2-2020"]
    stored = json.loads(cache.read_text(encoding="utf-8"))
    assert all(set(entry) == {"items"} for entry in stored["terms"].values())
