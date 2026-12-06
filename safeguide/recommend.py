"""Conservative, title-grounded guide suggestions for a user's situation."""

from __future__ import annotations

import re

GENERIC_WORDS = {
    "작업", "작업장", "작업환경", "측정", "분석", "안전", "보건", "지침", "기술지침",
    "가이드", "문서", "관련", "필요", "방법", "궁금", "어떤", "알려줘", "찾아줘",
    "상황", "확인", "위험", "관리", "예방", "사용", "취급", "대한", "에서",
}


def _normalized(text: str) -> str:
    return re.sub(r"\s+", "", text.casefold())


def _keywords(query: str) -> list[str]:
    words: list[str] = []
    for raw in re.findall(r"[가-힣A-Za-z0-9]+", query.casefold()):
        word = raw
        if len(word) > 2 and word[-1] in "은는이가을를에와과":
            word = word[:-1]
        if len(word) >= 2 and word not in GENERIC_WORDS and word not in words:
            words.append(word)
    return words


def recommend_guides(situation: str, records: list[dict[str, str]], *, limit: int = 5) -> list[dict]:
    if not situation.strip():
        raise ValueError("작업 상황이나 물질명을 입력해 주세요.")
    if not 1 <= limit <= 20:
        raise ValueError("limit must be between 1 and 20")
    query = _normalized(situation)
    keywords = _keywords(situation)
    ranked: list[tuple[int, dict]] = []
    for item in records:
        title = item["techGdlnNm"]
        title_normalized = _normalized(title)
        subject = title.split("에 대한", 1)[0].strip()
        subject_match = len(subject) >= 2 and _normalized(subject) in query
        matched = [word for word in keywords if _normalized(word) in title_normalized]
        if not subject_match and not matched:
            continue
        term = subject if subject_match else matched[0]
        score = (10 if subject_match else 0) + 3 * len(matched) + len(_normalized(term))
        ranked.append((score, {"item": item, "reason": f"지침 제목에 '{term}'이(가) 포함됩니다."}))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["item"]["techGdlnNo"]))
    return [value for _, value in ranked[:limit]]
