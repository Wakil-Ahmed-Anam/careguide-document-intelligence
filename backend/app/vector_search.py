"""Lightweight FAISS-backed semantic search optimized for 8GB RAM laptops.

Default backend: scikit-learn TF-IDF (word + bigram) L2-normalized vectors indexed in FAISS IndexFlatIP.
Optional upgrade: sentence-transformers (e.g., all-MiniLM-L6-v2) when EMBEDDING_PROVIDER=sentence_transformers.
Zero paid API keys and zero multi-GB PyTorch downloads required by default.
"""

import json
import os
import threading
from pathlib import Path

import numpy as np

from .db import Document, STORE

_LOCK = threading.Lock()
_INDEX_PATH = STORE / "faiss.index"
_META_PATH = STORE / "faiss_meta.json"


def _doc_to_corpus_text(doc: Document) -> str:
    parts = [doc.filename or ""]
    try:
        data = json.loads(doc.data_json or "{}")
        for k in ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency"):
            if data.get(k):
                parts.append(str(data[k]))
        for item in data.get("line_items") or []:
            if isinstance(item, dict) and item.get("description"):
                parts.append(str(item["description"]))
    except Exception:
        pass
    parts.append((doc.extracted_text or "")[:8000])
    return " ".join(parts).strip()


def _snippet(text: str, query: str, max_len: int = 180) -> str:
    if not text:
        return ""
    flat = " ".join(text.split())
    low = flat.lower()
    for term in query.lower().split():
        idx = low.find(term)
        if idx >= 0:
            start = max(0, idx - 50)
            end = min(len(flat), start + max_len)
            prefix = "..." if start > 0 else ""
            suffix = "..." if end < len(flat) else ""
            return prefix + flat[start:end] + suffix
    return flat[:max_len] + ("..." if len(flat) > max_len else "")


class SemanticIndex:
    def __init__(self):
        self.provider = os.getenv("EMBEDDING_PROVIDER", "tfidf_faiss").lower()
        self.index = None
        self.doc_ids: list[str] = []
        self.vectorizer = None
        self._st_model = None
        self._dim = 0
        self._dirty = True

    def status(self) -> dict:
        faiss_ok = False
        try:
            import faiss  # noqa: F401
            faiss_ok = True
        except ImportError:
            pass
        return {
            "provider": self.provider,
            "faiss_available": faiss_ok,
            "indexed_documents": len(self.doc_ids),
            "dimension": self._dim,
            "index_file_exists": _INDEX_PATH.exists(),
        }

    def mark_dirty(self):
        with _LOCK:
            self._dirty = True

    def _get_st_model(self):
        if self._st_model is None:
            from sentence_transformers import SentenceTransformer

            model_name = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
            self._st_model = SentenceTransformer(model_name)
        return self._st_model

    def rebuild(self, db):
        """Rebuild the FAISS vector index from all searchable documents in SQLite."""
        import faiss

        docs = (
            db.query(Document)
            .filter(Document.extracted_text != "", Document.extracted_text.isnot(None))
            .order_by(Document.created_at.desc())
            .limit(2000)
            .all()
        )
        with _LOCK:
            if not docs:
                self.index = None
                self.doc_ids = []
                self.vectorizer = None
                self._dim = 0
                self._dirty = False
                return

            corpus = [_doc_to_corpus_text(d) for d in docs]
            self.doc_ids = [d.id for d in docs]

            if self.provider == "sentence_transformers":
                model = self._get_st_model()
                vecs = np.asarray(
                    model.encode(corpus, normalize_embeddings=True),
                    dtype="float32",
                )
            else:
                from sklearn.feature_extraction.text import TfidfVectorizer

                self.vectorizer = TfidfVectorizer(
                    ngram_range=(1, 2),
                    max_features=512,
                    sublinear_tf=True,
                    strip_accents="unicode",
                    token_pattern=r"(?u)\b[A-Za-z0-9][A-Za-z0-9_-]*\b",
                )
                matrix = self.vectorizer.fit_transform(corpus).toarray().astype("float32")
                norms = np.linalg.norm(matrix, axis=1, keepdims=True)
                norms[norms == 0] = 1.0
                vecs = matrix / norms

            self._dim = int(vecs.shape[1])
            index = faiss.IndexFlatIP(self._dim)
            index.add(vecs)
            self.index = index
            self._dirty = False

            try:
                faiss.write_index(index, str(_INDEX_PATH))
                _META_PATH.write_text(
                    json.dumps({"provider": self.provider, "doc_ids": self.doc_ids, "dim": self._dim}),
                    encoding="utf-8",
                )
            except Exception:
                pass

    def search(self, db, query: str, limit: int = 10) -> dict:
        if not query or not query.strip():
            return {"engine": self.provider, "results": []}

        if self._dirty or self.index is None:
            self.rebuild(db)

        with _LOCK:
            if self.index is None or not self.doc_ids:
                return {"engine": self.provider, "results": []}

            if self.provider == "sentence_transformers":
                model = self._get_st_model()
                q_vec = np.asarray(
                    model.encode([query], normalize_embeddings=True),
                    dtype="float32",
                )
            else:
                if self.vectorizer is None:
                    return {"engine": self.provider, "results": []}
                q_mat = self.vectorizer.transform([query]).toarray().astype("float32")
                norm = np.linalg.norm(q_mat, axis=1, keepdims=True)
                if norm[0, 0] > 0:
                    q_mat = q_mat / norm
                q_vec = q_mat

            k = min(max(limit, 1), len(self.doc_ids), 50)
            scores, indices = self.index.search(q_vec, k)
            ranked = [
                (self.doc_ids[int(idx)], float(score))
                for score, idx in zip(scores[0], indices[0])
                if int(idx) >= 0 and float(score) > 0.0
            ]

        if not ranked:
            return {"engine": f"{self.provider} (FAISS IndexFlatIP)", "results": []}

        doc_map = {
            d.id: d
            for d in db.query(Document).filter(Document.id.in_([r[0] for r in ranked])).all()
        }
        results = []
        for doc_id, score in ranked:
            doc = doc_map.get(doc_id)
            if not doc:
                continue
            try:
                data = json.loads(doc.data_json or "{}")
            except Exception:
                data = {}
            results.append({
                "id": doc.id,
                "filename": doc.filename,
                "file_type": doc.file_type,
                "status": doc.status,
                "score": round(score, 4),
                "invoice_number": data.get("invoice_number"),
                "supplier_name": data.get("supplier_name"),
                "total": data.get("total"),
                "currency": data.get("currency"),
                "snippet": _snippet(doc.extracted_text or "", query),
            })

        return {
            "engine": f"{self.provider} (FAISS IndexFlatIP)",
            "indexed_documents": len(self.doc_ids),
            "results": results,
        }


semantic_index = SemanticIndex()
