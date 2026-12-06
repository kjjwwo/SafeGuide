"""F2011: conservative natural-language filtering of known guide metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass

STOPWORDS = {
    "관련", "지침", "기술지침", "가이드", "검색", "찾아줘", "보여줘", "알려줘",
    "해줘", "대한", "있는", "중에서", "목록", "모두", "정리", "제시", "해당",
}
YEAR_PATTERN = re.compile(r"(?P<year>(?:19|20)\d{2})\s*년?\s*(?P<relation>이후|부터|이상|이전|까지|이하)?")
CATEGORY_PATTERN = re.compile(r"\b(?P<category>[A-Z])\s*(?:-|계열|분야|분류)")


@dataclass(frozen=True)
class Conditions:
    keywords: tuple[str, ...]
    min_date: str | None = None
    max_date: str | None = None
    category: str | None = None


def parse_conditions(query: str) -> Conditions:
    remaining = query.strip()
    if not remaining:
        raise ValueError("탐색 조건을 입력해 주세요.")
    minimum = maximum = None
    year_match = YEAR_PATTERN.search(remaining)
    if year_match:
        year = year_match.group("year")
        relation = year_match.group("relation")
        if relation in {"이후", "부터", "이상"}:
            minimum = f"{year}-01-01"
        elif relation in {"이전", "까지", "이하"}:
            maximum = f"{year}-12-31"
        else:
            minimum, maximum = f"{year}-01-01", f"{year}-12-31"
        remaining = remaining[: year_match.start()] + " " + remaining[year_match.end() :]
    category_match = CATEGORY_PATTERN.search(remaining)
    category = category_match.group("category") if category_match else None
    if category_match:
        remaining = remaining[: category_match.start()] + " " + remaining[category_match.end() :]
    words = []
    for raw in re.findall(r"[가-힣A-Za-z0-9]+", remaining):
        word = raw.strip()
        if word in STOPWORDS:
            continue
        if len(word) > 2 and word[-1] in "은는이가을를에와과":
            word = word[:-1]
        if word and word not in STOPWORDS and len(word) >= 2 and word not in words:
            words.append(word)
    if not words and not minimum and not maximum and not category:
        raise ValueError("제목 키워드, 연도 또는 지침 계열을 입력해 주세요.")
    return Conditions(tuple(words), minimum, maximum, category)


def explore_guides(query: str, records: list[dict[str, str]], *, limit: int = 20) -> list[dict[str, str]]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    conditions = parse_conditions(query)
    result = []
    for item in records:
        title = re.sub(r"\s+", "", item["techGdlnNm"].casefold())
        date = item.get("techGdlnOfancYmd", "")
        number = item["techGdlnNo"]
        if any(re.sub(r"\s+", "", keyword.casefold()) not in title for keyword in conditions.keywords):
            continue
        if conditions.min_date and (not date or date < conditions.min_date):
            continue
        if conditions.max_date and (not date or date > conditions.max_date):
            continue
        if conditions.category and not number.startswith(conditions.category + "-"):
            continue
        result.append(item)
    return sorted(result, key=lambda item: (item.get("techGdlnOfancYmd", ""), item["techGdlnNo"]), reverse=True)[:limit]
