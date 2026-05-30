"""
Semantic runbook search using ChromaDB + sentence-transformers.

Embeds all .md files in data/runbooks/ at first call and searches by
cosine similarity — so "slow database timeout" correctly matches
"db-pool-exhaustion.md" even without exact keyword overlap.
"""
from pathlib import Path

import chromadb
from sentence_transformers import SentenceTransformer

_RUNBOOK_DIR = Path(__file__).parent.parent / "data" / "runbooks"
_MODEL_NAME = "all-MiniLM-L6-v2"   # 80 MB, runs locally, no API key needed

_client = chromadb.Client()
_collection = None
_model = None


def _init():
    global _collection, _model
    if _collection is not None:
        return

    _model = SentenceTransformer(_MODEL_NAME)
    _collection = _client.get_or_create_collection(
        "runbooks",
        metadata={"hnsw:space": "cosine"},
    )

    docs, ids, metas = [], [], []
    for f in sorted(_RUNBOOK_DIR.glob("*.md")):
        text = f.read_text(encoding="utf-8")
        docs.append(text)
        ids.append(f.stem)
        metas.append({"slug": f.stem, "filename": f.name})

    if docs:
        embeddings = _model.encode(docs, show_progress_bar=False).tolist()
        _collection.upsert(documents=docs, ids=ids, metadatas=metas,
                           embeddings=embeddings)


def search(query: str, n_results: int = 3) -> list[dict]:
    """Return the top-N most semantically similar runbooks for a query."""
    _init()
    if _collection.count() == 0:
        return []

    n_results = min(n_results, _collection.count())
    embedding = _model.encode([query], show_progress_bar=False).tolist()
    results = _collection.query(query_embeddings=embedding, n_results=n_results)

    return [
        {
            "slug": mid,
            "summary": doc[:300].strip(),
            "score": round(1 - dist, 3),   # cosine similarity (higher = more relevant)
        }
        for mid, doc, dist in zip(
            results["ids"][0],
            results["documents"][0],
            results["distances"][0],
        )
    ]
