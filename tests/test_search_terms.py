import pytest

from safeguide.search_terms import generate_search_terms, parse_search_terms


class FakeModel:
    def invoke(self, messages):
        assert "구리" in messages[1][1]
        return type("Response", (), {"content": '{"queries":["구리 작업환경측정", "구리", "구리 작업환경측정"]}'})()


def test_search_terms_from_model():
    assert generate_search_terms("구리 작업환경측정", "측정 방법?", model=FakeModel()) == ["구리 작업환경측정", "구리"]


def test_search_term_parser_rejects_invalid_output():
    with pytest.raises(ValueError):
        parse_search_terms('{"queries": []}')


def test_model_error_is_sanitized():
    class FailedModel:
        def invoke(self, messages):
            raise RuntimeError("secret-key")

    with pytest.raises(RuntimeError) as error:
        generate_search_terms("구리 지침", "질문", model=FailedModel())
    assert "secret-key" not in str(error.value)


def test_selected_title_is_kept_when_gms_omits_it():
    class Model:
        def invoke(self, messages):
            return type("Response", (), {"content": '{"queries":["구리 노출","시료 채취","분석"]}'})()

    terms = generate_search_terms("구리에 대한 작업환경측정 기술지침", "측정 방법?", model=Model())
    assert terms == ["구리에 대한 작업환경측정 기술지침", "구리 노출", "시료 채취"]


def test_selected_title_is_deduplicated_when_gms_includes_it():
    class Model:
        def invoke(self, messages):
            return type("Response", (), {"content": '{"queries":["구리에 대한 작업환경측정 기술지침","구리 노출"]}'})()

    terms = generate_search_terms("구리에 대한 작업환경측정 기술지침", "측정 방법?", model=Model())
    assert terms == ["구리에 대한 작업환경측정 기술지침", "구리 노출"]
