from safeguide.index import embedding, open_collections
from safeguide.answer import _source_records, answer_all_guides
from safeguide.retrieval import retrieve_all_guides_evidence
from safeguide.semantic_index import EMBEDDING_VERSION, open_semantic_collection


def seed(db):
    _, documents = open_collections(db)
    rows = [
        ("A-1:p1:c1", "구리 노출 측정 방법", "A-1", 1),
        ("A-1:p2:c1", "구리 시료 채취 방법", "A-1", 2),
        ("B-2:p1:c1", "화재 예방 방법", "B-2", 1),
    ]
    documents.upsert(
        ids=[row[0] for row in rows], documents=[row[1] for row in rows], embeddings=[embedding(row[1]) for row in rows],
        metadatas=[{"guide_no": row[2], "title": row[2], "source_url": f"https://kosha.or.kr/{row[2]}", "source_type": "document", "page": row[3]} for row in rows],
    )
    semantic = open_semantic_collection(db)
    semantic.upsert(
        ids=[f"sem:{EMBEDDING_VERSION}:{row[0]}" for row in rows], documents=[row[1] for row in rows], embeddings=[[1.0, 0.0], [0.9, 0.1], [0.0, 1.0]],
        metadatas=[{"guide_no": row[2], "title": row[2], "source_url": f"https://kosha.or.kr/{row[2]}", "source_type": "document", "page": row[3], "source_chunk_id": row[0], "embedding_version": EMBEDDING_VERSION} for row in rows],
    )


def test_all_guide_search_fuses_by_source_chunk_and_caps_each_guide(tmp_path):
    db = tmp_path / "chroma"
    seed(db)
    hits = retrieve_all_guides_evidence("구리 측정", top_k=3, chroma_dir=db, semantic_embedder=lambda values: [[1.0, 0.0]])
    assert len(hits) == 3
    assert all(not hit["id"].startswith("sem:") for hit in hits)
    assert sum(hit["metadata"]["guide_no"] == "A-1" for hit in hits) <= 2
    assert {"character", "semantic"}.issubset(set(hits[0]["search_sources"]))


def test_all_guide_answer_withholds_when_semantic_index_is_absent(tmp_path):
    result = answer_all_guides("구리 측정 방법", chroma_dir=tmp_path / "empty")
    assert result["status"] == "semantic_index_unavailable"
    assert result["citations"] == []


def test_fused_evidence_is_not_filtered_by_character_distance():
    evidence = {
        "id": "A-1:p1:c1",
        "text": "verified PDF paragraph " * 8,
        "distance": 1.2,
        "rrf_score": 0.03,
        "retrieval_mode": "rank_fusion",
        "search_sources": ["character", "semantic"],
        "metadata": {
            "source_type": "document",
            "guide_no": "A-1",
            "title": "Source title",
            "source_url": "https://www.kosha.or.kr/kosha/data/guidance.do",
            "page": 1,
        },
    }
    assert len(_source_records([evidence])) == 1
    assert _source_records([{key: value for key, value in evidence.items() if key not in {"rrf_score", "retrieval_mode", "search_sources"}}]) == []


def test_all_guide_search_excludes_semantic_records_without_current_source(tmp_path):
    db = tmp_path / "chroma"
    seed(db)
    _, documents = open_collections(db)
    documents.delete(ids=["A-1:p1:c1"])
    documents.upsert(
        ids=["A-1:p2:c1"], documents=["updated source paragraph"], embeddings=[embedding("updated source paragraph")],
        metadatas=[{"guide_no": "A-1", "title": "A-1", "source_url": "https://kosha.or.kr/A-1", "source_type": "document", "page": 2}],
    )

    hits = retrieve_all_guides_evidence("copper sampling", top_k=3, chroma_dir=db, semantic_embedder=lambda values: [[1.0, 0.0]])

    assert all(hit["id"] != "A-1:p1:c1" for hit in hits)
    assert all("semantic" not in hit["search_sources"] for hit in hits if hit["id"] == "A-1:p2:c1")


def test_selected_guide_search_fuses_semantic_hits_within_the_guide(tmp_path):
    from safeguide.retrieval import retrieve_evidence

    db = tmp_path / "chroma"
    seed(db)
    # The semantic vector favours page 2; only A-1 chunks may be returned.
    hits = retrieve_evidence("시료", top_k=2, guide_no="A-1", chroma_dir=db, semantic_embedder=lambda values: [[0.9, 0.1]])
    documents = [hit for hit in hits if hit["metadata"]["source_type"] == "document"]
    assert {hit["metadata"]["guide_no"] for hit in documents} == {"A-1"}
    assert all(hit["retrieval_mode"] == "rank_fusion" for hit in documents)
    assert any("semantic" in hit["search_sources"] for hit in documents)
    assert len(_source_records(documents)) == 0 or all(record["guide_no"] == "A-1" for record in _source_records(documents))


def test_selected_guide_search_falls_back_to_character_search_when_embedding_fails(tmp_path):
    from safeguide.retrieval import retrieve_evidence

    db = tmp_path / "chroma"
    seed(db)

    def unavailable(values):
        raise ValueError("embedding key is required")

    hits = retrieve_evidence("구리 측정", top_k=2, guide_no="A-1", chroma_dir=db, semantic_embedder=unavailable)
    assert hits and all("retrieval_mode" not in hit for hit in hits)
    assert {hit["metadata"]["guide_no"] for hit in hits} == {"A-1"}


def test_selected_guide_without_semantic_vectors_makes_no_embedding_call(tmp_path):
    from safeguide.retrieval import retrieve_evidence

    db = tmp_path / "chroma"
    seed(db)
    _, documents = open_collections(db)
    documents.upsert(ids=["C-3:p1:c1"], documents=["구리 보관 방법"], embeddings=[embedding("구리 보관 방법")],
                     metadatas=[{"guide_no": "C-3", "title": "C-3", "source_url": "https://kosha.or.kr/C-3", "source_type": "document", "page": 1}])

    def must_not_call(values):
        raise AssertionError("no semantic vectors for this guide: no API call")

    assert retrieve_evidence("구리", top_k=1, guide_no="C-3", chroma_dir=db, semantic_embedder=must_not_call)
