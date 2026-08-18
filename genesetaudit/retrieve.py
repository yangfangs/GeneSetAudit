"""Retrieval over an evidence corpus, with graceful degradation.

The fact-checker is only allowed to see retrieved sentences, so retrieval quality
sets the ceiling on how many assertions can be judged instead of abstained on.
Three backends are tried in order — sentence-transformers + FAISS, TF-IDF, then
plain keyword overlap — so the pipeline runs on a laptop with no GPU and no
model download, just less well. The active backend is reported in the output.
"""
from __future__ import annotations


class EvidenceRetriever:
    def __init__(self, docs: list[dict], embed_model: str = "all-MiniLM-L6-v2"):
        """docs: [{'text': ..., 'source': ..., 'pmid': ...}, ...]"""
        self.docs = docs or []
        self.backend = "keyword"
        self._index = None
        if not self.docs:
            return
        texts = [d["text"] for d in self.docs]
        try:
            import faiss
            import numpy as np
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(embed_model)
            embeddings = self._model.encode(texts, normalize_embeddings=True)
            index = faiss.IndexFlatIP(embeddings.shape[1])
            index.add(np.asarray(embeddings, dtype="float32"))
            self._index = index
            self.backend = "faiss"
        except Exception:
            try:
                from sklearn.feature_extraction.text import TfidfVectorizer

                self._vectorizer = TfidfVectorizer(stop_words="english",
                                                   ngram_range=(1, 2), min_df=1)
                self._matrix = self._vectorizer.fit_transform(texts)
                self.backend = "tfidf"
            except Exception:
                pass

    def search(self, query: str, k: int = 5) -> list[dict]:
        if not self.docs:
            return []
        if self.backend == "faiss":
            import numpy as np

            vector = self._model.encode([query], normalize_embeddings=True)
            scores, idx = self._index.search(np.asarray(vector, dtype="float32"), k)
            return [{**self.docs[i], "score": float(s)}
                    for s, i in zip(scores[0], idx[0]) if 0 <= i < len(self.docs)]
        if self.backend == "tfidf":
            from sklearn.metrics.pairwise import cosine_similarity

            sims = cosine_similarity(self._vectorizer.transform([query]), self._matrix)[0]
            order = sims.argsort()[::-1][:k]
            return [{**self.docs[i], "score": float(sims[i])} for i in order if sims[i] > 0]
        tokens = set(query.lower().split())
        scored = sorted(self.docs, key=lambda d: -len(tokens & set(d["text"].lower().split())))
        return scored[:k]
