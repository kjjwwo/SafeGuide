import sys

from safeguide import __main__ as cli


def test_failed_only_respects_limit_without_pruning(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(cli, "cleanup_deleted_source_vectors", lambda: calls.append("prune"), raising=False)
    monkeypatch.setattr(cli, "index_semantic_chunks", lambda **kwargs: calls.append(kwargs) or {"indexed_now": 1})
    monkeypatch.setattr(sys, "argv", ["safeguide", "index-semantic", "--failed-only", "--limit", "1"])

    cli.main()

    assert len(calls) == 1
    assert calls[0]["failed_only"] is True
    assert calls[0]["limit"] == 1
    assert calls[0]["progress_path"] == cli.Path("data/semantic_index_v2_progress.json")
    assert '"indexed_now": 1' in capsys.readouterr().out


def test_prune_only_does_not_request_embeddings(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(cli, "cleanup_deleted_source_vectors", lambda: calls.append("prune") or 2, raising=False)
    monkeypatch.setattr(cli, "index_semantic_chunks", lambda **kwargs: calls.append("embed"))
    monkeypatch.setattr(sys, "argv", ["safeguide", "index-semantic", "--prune-deleted-sources"])

    cli.main()

    assert calls == ["prune"]
    assert '"deleted_source_vectors_removed": 2' in capsys.readouterr().out
