"""Print prompt 1 terms beside prompt 2 decisions for one real ingest run."""

from __future__ import annotations

import argparse
from pathlib import Path

from dotenv import load_dotenv

from safeguide.documents import download_pdf, select_candidates
from safeguide.ingest import _load_search_cache, _search_cached
from safeguide.metadata import load_metadata, metadata_path, normalize_items
from safeguide.pdf_index import index_pdf
from safeguide.search_terms import generate_search_terms


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guide-no", default="A-1-2018")
    parser.add_argument("--question", required=True)
    parser.add_argument("--output", type=Path, help="Save the same result shown in the terminal")
    args = parser.parse_args()
    load_dotenv()

    lines: list[str] = []

    def emit(line: str = "") -> None:
        print(line)
        lines.append(line)

    records, _, _ = load_metadata(metadata_path())
    selected = next((item for item in records if item["techGdlnNo"] == args.guide_no), None)
    if selected is None:
        parser.error("guide number is not in local metadata")

    terms = generate_search_terms(selected["techGdlnNm"], args.question)
    cache_path = Path("data/ingest_search_cache.json")
    cache = _load_search_cache(cache_path)
    candidates = [selected]
    failed_terms: list[str] = []
    successful_searches = 0
    for term in terms:
        try:
            candidates.extend(_search_cached(term, cache=cache, cache_path=cache_path))
        except RuntimeError:
            failed_terms.append(term)
            continue
        successful_searches += 1
    if successful_searches == 0:
        raise RuntimeError("KOSHA API title search failed for every term")

    # Prompt 2 considers the first 20 distinct valid guide numbers.
    considered: dict[str, dict[str, str]] = {}
    for candidate in candidates:
        for item in normalize_items([candidate]):
            considered.setdefault(item["techGdlnNo"], item)
        if len(considered) >= 20:
            break
    chosen_by_prompt = select_candidates(args.question, candidates)
    prompt_numbers = {item["techGdlnNo"] for item in chosen_by_prompt}
    # The user-selected guide is always retained by the production ingest path.
    to_index = [selected] + [
        item for item in chosen_by_prompt if item["techGdlnNo"] != selected["techGdlnNo"]
    ]

    emit(f"질문: {args.question}")
    emit(f"선택 지침: {selected['techGdlnNo']} | {selected['techGdlnNm']}")
    emit(f"프롬프트 1 검색어: {', '.join(terms)}")
    if failed_terms:
        emit(f"KOSHA 검색 실패 검색어: {', '.join(failed_terms)}")
    emit(f"프롬프트 2 검토 후보: {len(considered)}건")
    emit(f"프롬프트 2 선별: {len(prompt_numbers)}건")
    emit("\n색인 실행 결과")
    indexed_counts: dict[str, int] = {}
    for item in to_index:
        pdf = download_pdf(item)
        indexed_counts[item["techGdlnNo"]] = index_pdf(item, pdf)

    emit("| 검색어 목록 | 후보 번호 | 후보 제목 | 선별 결과 | 이번 실행 색인 청크 |")
    emit("| --- | --- | --- | --- | ---: |")
    for index, (number, item) in enumerate(considered.items()):
        if number in prompt_numbers:
            decision = "프롬프트 2 선별"
        elif number == selected["techGdlnNo"]:
            decision = "사용자 선택 지침 유지"
        else:
            decision = "선별 제외"
        term = ", ".join(terms) if index == 0 else ""
        title = item["techGdlnNm"].replace("|", "/")
        emit(f"| {term} | {number} | {title} | {decision} | {indexed_counts.get(number, 0)} |")
    emit("\n주의: '선별 제외'는 이번 실행에서 색인하지 않았다는 뜻입니다. 기존 색인이 삭제됐다는 뜻은 아닙니다.")
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
