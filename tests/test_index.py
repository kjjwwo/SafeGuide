import json

from safeguide.index import HNSW_BATCHING, embedding, index_metadata, open_collections, search_metadata
from safeguide.metadata import save_metadata


def item(number, title):
    return {"techGdlnNm": title, "techGdlnNo": number, "techGdlnOfancYmd": "2024-01-01", "fileDownloadUrl": f"https://example.org/{number}.pdf"}


def test_metadata_index_is_separate_and_searchable(tmp_path):
    source = tmp_path / "metadata.json"
    db = tmp_path / "chroma"
    save_metadata(source, [item("A-1", "구리 작업환경측정"), item("B-2", "화재 예방")], source="test", total_count=2)
    assert index_metadata(source, db) == 2
    metadata, documents = open_collections(db)
    assert metadata.count() == 2
    assert documents.count() == 0
    result = search_metadata("구리 작업환경측정", chroma_dir=db, limit=1)
    assert result[0]["id"] == "A-1"
    assert result[0]["metadata"]["source_url"] == "https://example.org/A-1.pdf"
    assert index_metadata(source, db) == 2


def test_reindex_removes_stale_items(tmp_path):
    source = tmp_path / "metadata.json"
    db = tmp_path / "chroma"
    save_metadata(source, [item("A-1", "구리"), item("B-2", "화재")], source="test", total_count=2)
    index_metadata(source, db)
    save_metadata(source, [item("A-1", "구리")], source="test", total_count=1)
    assert index_metadata(source, db) == 1
    metadata, _ = open_collections(db)
    assert metadata.get()["ids"] == ["A-1"]


def test_embedding_is_deterministic_and_nonzero():
    assert embedding("구리 작업환경측정") == embedding("구리 작업환경측정")
    assert sum(value * value for value in embedding("구리 작업환경측정")) > 0.99



def test_reopening_collections_does_not_write_configuration(tmp_path, monkeypatch):
    import chromadb.api.models.Collection as collection_module

    db = tmp_path / "chroma"
    open_collections(db)
    calls = []
    original = collection_module.Collection.modify
    monkeypatch.setattr(collection_module.Collection, "modify", lambda self, **kwargs: calls.append(kwargs) or original(self, **kwargs))
    open_collections(db)
    assert calls == []


def test_older_collection_gets_hnsw_batching(tmp_path):
    import chromadb

    db = tmp_path / "chroma"
    client = chromadb.PersistentClient(path=str(db))
    client.get_or_create_collection("metadata", configuration={"hnsw": {"space": "cosine"}}, metadata={"hnsw:space": "cosine", "embedding_version": "char-ngrams-blake2b-384-v1"})
    open_collections(db)
    reopened = chromadb.PersistentClient(path=str(db)).get_collection("metadata")
    hnsw = reopened.schema.serialize_to_json()["keys"]["#embedding"]["float_list"]["vector_index"]["config"]["hnsw"]
    assert (hnsw["batch_size"], hnsw["sync_threshold"]) == (HNSW_BATCHING["batch_size"], HNSW_BATCHING["sync_threshold"])
