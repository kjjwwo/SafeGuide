import pytest

from safeguide.explore import explore_guides, parse_conditions


ITEMS = [
    {"techGdlnNm": "구리 작업환경측정", "techGdlnNo": "A-1-2018", "techGdlnOfancYmd": "2018-11-27", "fileDownloadUrl": "https://portal.kosha.or.kr/1"},
    {"techGdlnNm": "구리 작업환경측정", "techGdlnNo": "A-2-2021", "techGdlnOfancYmd": "2021-01-10", "fileDownloadUrl": "https://portal.kosha.or.kr/2"},
    {"techGdlnNm": "화재 예방", "techGdlnNo": "B-1-2022", "techGdlnOfancYmd": "2022-05-01", "fileDownloadUrl": "https://portal.kosha.or.kr/3"},
]


def test_natural_language_filters_title_year_and_category():
    result = explore_guides("2020년 이후 A계열 구리 관련 지침", ITEMS)
    assert [item["techGdlnNo"] for item in result] == ["A-2-2021"]
    assert [item["techGdlnNo"] for item in explore_guides("2018년 이전 화재", ITEMS)] == []


def test_unrecognized_condition_does_not_return_all_items():
    with pytest.raises(ValueError):
        parse_conditions("관련 지침 보여줘")
    assert explore_guides("마그네슘 지침", ITEMS) == []


def test_exact_year_and_korean_particle():
    result = explore_guides("2018년 구리에 대한 지침", ITEMS)
    assert [item["techGdlnNo"] for item in result] == ["A-1-2018"]
