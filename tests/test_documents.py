import json

import pymupdf
import pytest

from safeguide.documents import download_pdf, search_guides, select_candidates


GUIDE = {"techGdlnNm": "구리 작업환경측정", "techGdlnNo": "A-1-2018", "techGdlnOfancYmd": "2018-11-27", "fileDownloadUrl": "https://portal.kosha.or.kr/file/1"}


class ApiResponse:
    def raise_for_status(self):
        pass

    def json(self):
        return {"response": {"header": {"resultCode": "00"}, "body": {"totalCount": 1, "items": {"item": [GUIDE]}}}}


class ApiSession:
    def get(self, url, params, timeout):
        assert params["callApiId"] == "1050"
        assert params["techGdlnNm"] == "구리"
        return ApiResponse()


def test_api_title_search_uses_confirmed_fields():
    assert search_guides("구리", service_key="fake-test-key", session=ApiSession()) == [GUIDE]


def test_candidate_selection_rejects_invented_number():
    class Model:
        def invoke(self, messages):
            return type("Response", (), {"content": json.dumps({"guide_numbers": ["FAKE", "A-1-2018"]})})()

    assert select_candidates("구리 측정", [GUIDE], model=Model()) == [GUIDE]


def test_pdf_download_and_cache(tmp_path):
    pdf = pymupdf.open()
    pdf.new_page().insert_text((50, 50), "sample")
    data = pdf.tobytes()
    pdf.close()

    class Response:
        url = GUIDE["fileDownloadUrl"]

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield data

    class Session:
        calls = 0

        def get(self, url, timeout, stream, headers):
            self.calls += 1
            assert headers["Accept"].startswith("application/pdf")
            return Response()

    session = Session()
    path = download_pdf(GUIDE, directory=tmp_path, session=session)
    assert path.exists()
    assert download_pdf(GUIDE, directory=tmp_path, session=session) == path
    assert session.calls == 1


def test_pdf_rejects_non_kosha_url(tmp_path):
    with pytest.raises(ValueError):
        download_pdf({**GUIDE, "fileDownloadUrl": "https://example.org/test.pdf"}, directory=tmp_path)


def test_pdf_rejects_html_response(tmp_path):
    class Response:
        url = GUIDE["fileDownloadUrl"]

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b"<html>not a PDF</html>"

    class Session:
        def get(self, url, timeout, stream, headers):
            return Response()

    with pytest.raises(RuntimeError, match="download failed"):
        download_pdf(GUIDE, directory=tmp_path, session=Session())
    assert list(tmp_path.iterdir()) == []
