from safeguide.recommend import recommend_guides


RECORDS = [
    {"techGdlnNo": "A-1-2018", "techGdlnNm": "구리에 대한 작업환경측정,분석 기술지침", "fileDownloadUrl": "https://portal.kosha.or.kr/copper", "techGdlnOfancYmd": "2018-11-27"},
    {"techGdlnNo": "A-10-2018", "techGdlnNm": "알루미늄에 대한 작업환경측정,분석 기술지침", "fileDownloadUrl": "https://portal.kosha.or.kr/aluminium", "techGdlnOfancYmd": "2018-11-27"},
]


def test_situation_recommends_only_matching_real_metadata():
    results = recommend_guides("알루미늄 용접 작업장에서 무엇을 확인해야 하나요?", RECORDS)
    assert [result["item"]["techGdlnNo"] for result in results] == ["A-10-2018"]
    assert results[0]["item"]["fileDownloadUrl"] == RECORDS[1]["fileDownloadUrl"]
    assert "알루미늄" in results[0]["reason"]


def test_no_specific_title_match_returns_no_recommendation():
    assert recommend_guides("밀폐공간 질식 예방 지침을 찾고 싶어요", RECORDS) == []
    assert recommend_guides("작업환경 측정", RECORDS) == []
