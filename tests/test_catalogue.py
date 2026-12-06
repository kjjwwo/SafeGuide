import json

from safeguide import catalogue


RECORDS = [
    {"techGdlnNo": "A-1", "techGdlnNm": "구리", "techGdlnOfancYmd": "2024-01-01", "fileDownloadUrl": "https://kosha.or.kr/a"},
    {"techGdlnNo": "A-2", "techGdlnNm": "납", "techGdlnOfancYmd": "2024-01-01", "fileDownloadUrl": "https://kosha.or.kr/b"},
]


def test_catalogue_is_resumable_and_keeps_table_outputs_out_of_index(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(catalogue, "download_pdf", lambda item: tmp_path / f"{item['techGdlnNo']}.pdf")
    monkeypatch.setattr(catalogue, "index_pdf", lambda item, path: calls.append(("index", item["techGdlnNo"])) or 3)
    monkeypatch.setattr(catalogue, "extract_table_candidates", lambda item, path: [{"guide_no": item["techGdlnNo"]}])
    monkeypatch.setattr(catalogue, "render_table_review_images", lambda path, tables, output_dir: calls.append(("images", output_dir.name)))
    monkeypatch.setattr(catalogue, "save_table_review_json", lambda path, tables: calls.append(("json", path.name)))
    monkeypatch.setattr(catalogue, "save_review_markdown", lambda path, tables: calls.append(("md", path.name)))
    progress = tmp_path / "progress.json"
    result = catalogue.index_catalogue(RECORDS, progress_path=progress, table_review_dir=tmp_path / "tables", limit=1)
    assert result == {"completed_now": 1, "failed_now": 0, "already_completed": 0, "total": 2}
    assert json.loads(progress.read_text(encoding="utf-8"))["guides"]["A-1"]["status"] == "completed"
    again = catalogue.index_catalogue(RECORDS, progress_path=progress, table_review_dir=tmp_path / "tables")
    assert again["already_completed"] == 1 and again["completed_now"] == 1
    assert calls.count(("index", "A-1")) == 1


def test_catalogue_records_a_failure_and_retries_it(tmp_path, monkeypatch):
    attempts = []
    monkeypatch.setattr(catalogue, "download_pdf", lambda item: attempts.append(item["techGdlnNo"]) or (_ for _ in ()).throw(RuntimeError("network detail")))
    progress = tmp_path / "progress.json"
    result = catalogue.index_catalogue(RECORDS[:1], progress_path=progress, table_review_dir=tmp_path / "tables")
    assert result["failed_now"] == 1
    assert json.loads(progress.read_text(encoding="utf-8"))["guides"]["A-1"]["status"] == "failed"
    assert attempts == ["A-1"]
