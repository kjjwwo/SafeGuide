import json

import pytest
import requests

from safeguide.metadata import collect, collect_api, load_metadata, parse_response


def item(number, title="작업환경측정", date="2024-01-01"):
    return {"techGdlnNm": title, "techGdlnNo": number, "techGdlnOfancYmd": date, "fileDownloadUrl": f"https://example.org/{number}.pdf"}


def payload(items, total):
    return {"response": {"header": {"resultCode": "00"}, "body": {"totalCount": total, "items": {"item": items}}}}


class Response:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class Session:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append((url, params, timeout))
        return Response(self.pages[params["pageNo"] - 1])


def test_api_pages_and_deduplication():
    session = Session([payload([item("A-1"), item("A-2", date="2020-01-01")], 3), payload([item("A-2", date="2024-01-01")], 3)])
    records, total = collect_api("fake-test-key", page_size=2, session=session)
    assert total == 3
    assert len(records) == 2
    assert records[1]["techGdlnOfancYmd"] == "2024-01-01"
    assert [call[1]["pageNo"] for call in session.calls] == [1, 2]
    assert all(call[1]["callApiId"] == "1050" for call in session.calls)


def test_error_code_and_incomplete_page():
    with pytest.raises(ValueError):
        parse_response({"response": {"header": {"resultCode": "99"}, "body": {}}})
    with pytest.raises(RuntimeError, match="page 1"):
        collect_api("fake-test-key", session=Session([{"body": {"totalCount": 1, "items": {"item": [item("A-1")]}}}]))
    with pytest.raises(RuntimeError, match="empty page"):
        collect_api("fake-test-key", page_size=2, session=Session([payload([], 3)]))


def test_request_error_does_not_expose_key():
    class FailedSession:
        def get(self, url, params, timeout):
            raise requests.HTTPError(f"failed: {params['serviceKey']}")

    with pytest.raises(RuntimeError) as error:
        collect_api("private-test-key", session=FailedSession())
    assert "private-test-key" not in str(error.value)


def test_existing_metadata_has_priority(tmp_path):
    existing = tmp_path / "metadata.json"
    existing.write_text(json.dumps({"items": [item("A-1", "기존 지침")], "totalCount": 1}), encoding="utf-8")
    sample = tmp_path / "sample.json"
    sample.write_text(json.dumps(payload([item("A-2")], 1)), encoding="utf-8")
    records, _, _ = collect(path=existing, sample_path=sample)
    assert [record["techGdlnNo"] for record in records] == ["A-1"]


def test_sample_is_saved_without_credentials(tmp_path):
    target = tmp_path / "metadata.json"
    sample = tmp_path / "sample.json"
    sample.write_text(json.dumps(payload([item("A-1")], 1039)), encoding="utf-8")
    records, total, source = collect(path=target, sample_path=sample)
    assert (len(records), total, source) == (1, 1039, "sample")
    assert load_metadata(target)[0] == records
    assert "serviceKey" not in target.read_text(encoding="utf-8")

