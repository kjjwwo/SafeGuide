import json

from safeguide.index import embedding, open_collections
from safeguide.semantic_index import EMBEDDING_VERSION, MAX_EMBEDDING_TOKENS, embed_texts, embedding_input, index_semantic_chunks, open_semantic_collection, recover_semantic_index, semantic_index_coverage


def seed_documents(db):
    _, documents = open_collections(db)
    documents.upsert(
        ids=["A-1:p1:c1", "B-2:p2:c1"],
        documents=["구리 노출을 측정한다", "화재를 예방한다"],
        embeddings=[embedding("구리 노출을 측정한다"), embedding("화재를 예방한다")],
        metadatas=[
            {"guide_no": "A-1", "title": "구리 지침", "source_url": "https://kosha.or.kr/a", "source_type": "document", "page": 1},
            {"guide_no": "B-2", "title": "화재 지침", "source_url": "https://kosha.or.kr/b", "source_type": "document", "page": 2},
        ],
    )


def test_semantic_index_resumes_and_keeps_source_provenance(tmp_path):
    db, progress = tmp_path / "chroma", tmp_path / "progress.json"
    seed_documents(db)
    calls = []

    def fake_embed(texts):
        calls.append(texts)
        return [[float(index + 1)] * 3 for index, _ in enumerate(texts)]

    result = index_semantic_chunks(chroma_dir=db, progress_path=progress, batch_size=2, embedder=fake_embed)
    assert result["indexed_now"] == 2 and result["failed"] == 0
    stored = open_semantic_collection(db).get(ids=[f"sem:{EMBEDDING_VERSION}:A-1:p1:c1"], include=["metadatas"])
    assert stored["metadatas"][0]["source_chunk_id"] == "A-1:p1:c1"
    assert stored["metadatas"][0]["page"] == 1
    again = index_semantic_chunks(chroma_dir=db, progress_path=progress, batch_size=2, embedder=fake_embed)
    assert again["indexed_now"] == 0 and again["reused"] == 2 and len(calls) == 1


def test_semantic_failure_records_no_source_text_or_key(tmp_path):
    db, progress = tmp_path / "chroma", tmp_path / "progress.json"
    seed_documents(db)
    result = index_semantic_chunks(chroma_dir=db, progress_path=progress, embedder=lambda texts: (_ for _ in ()).throw(RuntimeError("secret request body")))
    assert result["failed"] == 2
    saved = json.loads(progress.read_text(encoding="utf-8"))
    assert saved["chunks"]["A-1:p1:c1"]["status"] == "failed"
    assert "secret" not in progress.read_text(encoding="utf-8")


def test_semantic_limit_bounds_a_pilot(tmp_path):
    db = tmp_path / "chroma"
    seed_documents(db)
    result = index_semantic_chunks(chroma_dir=db, progress_path=tmp_path / "progress.json", limit=1, embedder=lambda texts: [[1.0, 2.0] for _ in texts])
    assert result["indexed_now"] == 1
    assert semantic_index_coverage(db) == (1, 2)


def test_resumed_work_is_grouped_into_the_requested_batch_size(tmp_path):
    db, progress = tmp_path / "chroma", tmp_path / "progress.json"
    seed_documents(db)
    _, documents = open_collections(db)
    documents.upsert(
        ids=["C-3:p1:c1"], documents=["추가 청크"], embeddings=[embedding("추가 청크")],
        metadatas=[{"guide_no": "C-3", "title": "추가", "source_url": "https://kosha.or.kr/c", "source_type": "document", "page": 1}],
    )
    calls = []

    def fake_embed(texts):
        calls.append(texts)
        return [[1.0, 2.0] for _ in texts]

    index_semantic_chunks(chroma_dir=db, progress_path=progress, limit=1, embedder=fake_embed)
    index_semantic_chunks(chroma_dir=db, progress_path=progress, batch_size=2, limit=2, embedder=fake_embed)
    assert [len(batch) for batch in calls] == [1, 2]


def test_embedding_request_retries_a_transient_status_without_logging_content(monkeypatch):
    import requests
    import safeguide.semantic_index as semantic_index

    settings = {"GMS_KEY": "unit-test-placeholder", "GMS_BASE_URL": "https://gms.example.invalid/v1/"}
    monkeypatch.setattr(semantic_index.os, "getenv", lambda name, default="": settings.get(name, default))
    monkeypatch.setattr(semantic_index.time, "sleep", lambda delay: None)

    class Response:
        def __init__(self, status_code):
            self.status_code = status_code

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError("transient status")

        def json(self):
            return {"data": [{"index": 0, "embedding": [1.0, 2.0]}]}

    class Session:
        def __init__(self):
            self.calls = 0

        def post(self, *args, **kwargs):
            self.calls += 1
            return Response(429 if self.calls == 1 else 200)

    session = Session()
    assert embed_texts(["PDF excerpt"], session=session) == [[1.0, 2.0]]
    assert session.calls == 2


def test_recovery_retries_only_failed_chunks_and_prunes_deleted_sources(tmp_path):
    db, progress = tmp_path / "chroma", tmp_path / "progress.json"
    seed_documents(db)
    index_semantic_chunks(chroma_dir=db, progress_path=progress, limit=1, embedder=lambda texts: (_ for _ in ()).throw(RuntimeError("provider detail")))
    recovered = recover_semantic_index(chroma_dir=db, progress_path=progress, embedder=lambda texts: [[1.0, 2.0] for _ in texts])
    assert recovered["indexed_now"] == 1
    assert recovered["semantic_chunks"] == 1
    _, documents = open_collections(db)
    documents.delete(ids=["A-1:p1:c1"])
    pruned = recover_semantic_index(chroma_dir=db, progress_path=progress, embedder=lambda texts: [[1.0, 2.0] for _ in texts])
    assert pruned["deleted_source_vectors_removed"] == 1
    assert pruned["indexed_now"] == 0


def test_embedding_input_cuts_only_chunks_over_the_token_limit():
    import tiktoken

    encoding = tiktoken.get_encoding("cl100k_base")
    short = "안전밸브 설정압력 허용차"
    assert embedding_input(short) == short
    long = "안전밸브 설정압력 허용차 " * 3000
    cut = embedding_input(long)
    assert long.startswith(cut[:100])
    assert len(encoding.encode(cut)) <= MAX_EMBEDDING_TOKENS
