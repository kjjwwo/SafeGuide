"""Small command-line entry point for the first implementation stage."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from .index import index_metadata, search_metadata
from .ingest import ingest_guide
from .metadata import collect
from .answer import answer_question
from .catalogue import index_catalogue
from .documents import download_pdf
from .metadata import load_metadata, metadata_path
from .table_pipeline import extract_table_candidates, render_table_review_images, save_review_markdown, save_table_review_json
from .semantic_index import cleanup_deleted_source_vectors, index_semantic_chunks
from .evaluation import aggregate_runs, evaluate_cases, format_repeated_markdown, format_report_markdown, load_evaluation_cases


def evaluation_config(cases_path: Path, *, top_k: int) -> dict:
    """Settings that must match for two evaluation summaries to be comparable."""
    import hashlib
    import os
    import subprocess
    from datetime import datetime

    from .index import open_collections
    from .llm import DEFAULT_MODELS, chat_provider
    from .semantic_index import open_semantic_collection

    def git(*args: str) -> str:
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return "unknown"

    provider = chat_provider()
    _, documents = open_collections()
    return {
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "commit": git("rev-parse", "--short", "HEAD") + (" (uncommitted changes)" if git("status", "--porcelain", "--untracked-files=no") else ""),
        "provider": provider,
        "model": os.getenv("LLM_MODEL", "").strip() or DEFAULT_MODELS[provider],
        "top_k": top_k,
        "cases_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest()[:12],
        "document_chunks": documents.count(),
        "semantic_chunks": open_semantic_collection().count(),
    }


def run_evaluation(cases_path: Path, *, top_k: int, only: list[str] | None = None) -> dict:
    """Run evaluation cases against the real pipeline (prepares PDFs as needed)."""
    from .answer import _record, answer_all_guides
    from .llm import chat_key_name, has_chat_key
    from .service import answer_for_guide, prepare_guide

    if not has_chat_key():
        raise SystemExit(f"{chat_key_name()} is required to run the evaluation")
    cases = load_evaluation_cases(cases_path)
    if only:
        cases = [case for case in cases if case["id"] in only]
    records, _, _ = load_metadata(metadata_path())
    by_number = {item["techGdlnNo"]: item for item in records}

    def answerer(case: dict) -> dict:
        print(f"[{case['id']}] {case['question']}", flush=True)
        _record({"step": "case", "id": case["id"]})
        if case["guide_no"] is None:
            return answer_all_guides(case["question"], top_k=max(4, top_k))
        item = by_number.get(case["guide_no"])
        if item is None:
            raise ValueError("guide number is not in local metadata")
        prepare_guide(item)
        return answer_for_guide(item, case["question"], top_k=top_k)

    return evaluate_cases(cases, answerer)


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(prog="python -m safeguide")
    commands = parser.add_subparsers(dest="command", required=True)
    collect_command = commands.add_parser("collect")
    collect_command.add_argument("--source", choices=["auto", "sample", "api"], default="auto")
    commands.add_parser("index")
    search_command = commands.add_parser("search")
    search_command.add_argument("query")
    search_command.add_argument("--limit", type=int, default=5)
    ingest_command = commands.add_parser("ingest")
    ingest_command.add_argument("--guide-no", required=True)
    ingest_command.add_argument("--question", required=True)
    ingest_command.add_argument("--chunk-size", type=int, default=1200)
    ingest_command.add_argument("--overlap", type=int, default=200)
    ask_command = commands.add_parser("ask")
    ask_command.add_argument("question")
    ask_command.add_argument("--guide-no")
    ask_command.add_argument("--top-k", type=int, default=5)
    table_command = commands.add_parser("table-review")
    table_command.add_argument("--guide-no", required=True)
    table_command.add_argument("--output-dir", type=Path, default=Path("data/table_reviews"))
    catalogue_command = commands.add_parser("index-catalogue")
    catalogue_command.add_argument("--all", action="store_true", help="Download and process every local metadata PDF")
    catalogue_command.add_argument("--limit", type=int, help="Process at most this many pending PDFs")
    catalogue_command.add_argument("--progress", type=Path, default=Path("data/catalogue_progress.json"))
    catalogue_command.add_argument("--table-output-dir", type=Path, default=Path("data/table_reviews"))
    semantic_command = commands.add_parser("index-semantic", help="Embed existing local PDF chunks; no KOSHA download")
    semantic_command.add_argument("--batch-size", type=int, default=1, help="Choose only after an authorized GMS pilot")
    semantic_command.add_argument("--limit", type=int, help="Bound a pilot to this many pending PDF chunks")
    semantic_command.add_argument("--progress", type=Path, default=Path("data/semantic_index_v2_progress.json"))
    semantic_command.add_argument("--failed-only", action="store_true", help="Retry only chunks recorded as failed")
    semantic_command.add_argument("--prune-deleted-sources", action="store_true", help="Remove semantic vectors whose source PDF chunk was deleted")
    evaluate_command = commands.add_parser("evaluate", help="Score answers against data/evaluation_cases.json")
    evaluate_command.add_argument("--cases", type=Path, default=Path("data/evaluation_cases.json"))
    evaluate_command.add_argument("--top-k", type=int, default=5)
    evaluate_command.add_argument("--only", nargs="+", help="Run only these case ids")
    evaluate_command.add_argument("--output", type=Path, default=Path("data/eval_report"), help="Single run: writes <output>.json and <output>.md")
    evaluate_command.add_argument("--repeat", type=int, default=1, help="Run every case N times and report mean, spread and per-case stability")
    evaluate_command.add_argument("--label", help="With --repeat: writes data/eval/<label>/ (runs, summary, git-ignored diagnostics)")
    args = parser.parse_args()
    if args.command == "collect":
        records, total, source = collect(args.source)
        print(f"Collected {len(records)} unique guides from {source}; API reported total: {total}")
    elif args.command == "index":
        print(f"Indexed {index_metadata()} metadata records")
    elif args.command == "search":
        print(json.dumps(search_metadata(args.query, limit=args.limit), ensure_ascii=False, indent=2))
    elif args.command == "ingest":
        print(json.dumps(ingest_guide(args.guide_no, args.question, chunk_size=args.chunk_size, overlap=args.overlap), ensure_ascii=False, indent=2))
    elif args.command == "table-review":
        records, _, _ = load_metadata(metadata_path())
        item = next((record for record in records if record["techGdlnNo"] == args.guide_no), None)
        if item is None:
            parser.error("guide number is not in local metadata")
        pdf_path = download_pdf(item)
        candidates = extract_table_candidates(item, pdf_path)
        output_dir = args.output_dir
        render_table_review_images(pdf_path, candidates, output_dir / "images")
        json_path = output_dir / f"{item['techGdlnNo']}.tables.json"
        markdown_path = output_dir / f"{item['techGdlnNo']}.tables.md"
        save_table_review_json(json_path, candidates)
        save_review_markdown(markdown_path, candidates)
        print(f"Wrote {len(candidates)} unverified table candidates to {json_path} and {markdown_path}")
    elif args.command == "index-catalogue":
        if not args.all and args.limit is None:
            parser.error("Pass --all for the full local catalogue, or --limit for a bounded run")
        records, _, _ = load_metadata(metadata_path())
        result = index_catalogue(
            records,
            progress_path=args.progress,
            table_review_dir=args.table_output_dir,
            limit=args.limit,
            on_progress=print,
        )
        print(json.dumps(result, ensure_ascii=False))
    elif args.command == "index-semantic":
        removed = cleanup_deleted_source_vectors() if args.prune_deleted_sources else None
        result = (
            index_semantic_chunks(
                progress_path=args.progress,
                batch_size=args.batch_size,
                limit=args.limit,
                failed_only=args.failed_only,
                on_progress=print,
            )
            if not args.prune_deleted_sources or args.failed_only
            else {}
        )
        if removed is not None:
            result["deleted_source_vectors_removed"] = removed
        print(json.dumps(result, ensure_ascii=False))
    elif args.command == "evaluate" and args.repeat > 1:
        from .answer import collect_diagnostics

        if not args.label:
            parser.error("--repeat needs --label")
        output_dir = Path("data/eval") / args.label
        (output_dir / "diagnostics").mkdir(parents=True, exist_ok=True)
        config = evaluation_config(args.cases, top_k=args.top_k)
        reports = []
        for run in range(1, args.repeat + 1):
            print(f"=== run {run}/{args.repeat} ===", flush=True)
            with collect_diagnostics() as records:
                report = run_evaluation(args.cases, top_k=args.top_k, only=args.only)
            reports.append(report)
            (output_dir / f"run{run}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            lines = [json.dumps(record, ensure_ascii=False) for record in records]
            (output_dir / "diagnostics" / f"run{run}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        summary = aggregate_runs(reports, config=config)
        (output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        markdown = format_repeated_markdown(summary)
        (output_dir / "summary.md").write_text(markdown, encoding="utf-8")
        print(markdown)
    elif args.command == "evaluate":
        report = run_evaluation(args.cases, top_k=args.top_k, only=args.only)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        markdown = format_report_markdown(report)
        args.output.with_suffix(".md").write_text(markdown, encoding="utf-8")
        print(markdown)
    else:
        print(json.dumps(answer_question(args.question, guide_no=args.guide_no, top_k=args.top_k), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
