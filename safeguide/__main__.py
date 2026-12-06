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
    else:
        print(json.dumps(answer_question(args.question, guide_no=args.guide_no, top_k=args.top_k), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
