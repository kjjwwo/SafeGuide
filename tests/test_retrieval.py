import pytest

from safeguide.index import embedding, open_collections
from safeguide.retrieval import retrieve_evidence


def seed(db):
    metadata, documents = open_collections(db)
    title = "구리 작업환경측정 지침"
    metadata.upsert(ids=["A-1"], documents=[title], embeddings=[embedding(title)], metadatas=[{"guide_no": "A-1", "source_type": "metadata", "title": title, "source_url": "https://portal.kosha.or.kr/guide"}])
    texts = ["구리 노출 측정 방법", "구리 노출 측정 방법", "화재 예방 방법"]
    documents.upsert(
        ids=["A-1:p1:c1", "A-1:p2:c1", "B-2:p1:c1"],
        documents=texts,
        embeddings=[embedding(text) for text in texts],
        metadatas=[
            {"guide_no": "A-1", "source_type": "document", "title": title, "source_url": "https://portal.kosha.or.kr/guide", "page": 1},
            {"guide_no": "A-1", "source_type": "document", "title": title, "source_url": "https://portal.kosha.or.kr/guide", "page": 2},
            {"guide_no": "B-2", "source_type": "document", "title": "화재 지침", "source_url": "https://portal.kosha.or.kr/fire", "page": 1},
        ],
    )


def test_dual_search_deduplicates_and_filters_guide(tmp_path):
    db = tmp_path / "chroma"
    seed(db)
    hits = retrieve_evidence("구리 노출 측정", top_k=3, guide_no="A-1", chroma_dir=db)
    assert {hit["metadata"]["source_type"] for hit in hits} == {"metadata", "document"}
    assert len([hit for hit in hits if hit["metadata"]["source_type"] == "document"]) == 1
    assert all(hit["metadata"]["guide_no"] == "A-1" for hit in hits)


def test_top_k_and_empty_index(tmp_path):
    db = tmp_path / "chroma"
    assert retrieve_evidence("구리", chroma_dir=db) == []
    seed(db)
    hits = retrieve_evidence("구리", top_k=1, chroma_dir=db)
    assert len([hit for hit in hits if hit["metadata"]["source_type"] == "document"]) == 1
    assert len([hit for hit in hits if hit["metadata"]["source_type"] == "metadata"]) == 1
    with pytest.raises(ValueError):
        retrieve_evidence("구리", top_k=0, chroma_dir=db)
