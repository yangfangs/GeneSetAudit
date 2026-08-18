"""Retrieval must return something sensible even with no ML dependencies installed."""
from genesetaudit.retrieve import EvidenceRetriever

DOCS = [
    {"text": "FDX1 is required for protein lipoylation and copper-induced cell death.",
     "source": "pubmed", "pmid": "1"},
    {"text": "The kinase phosphorylates a nuclear substrate during mitosis.",
     "source": "pubmed", "pmid": "2"},
    {"text": "Copper ionophores trigger aggregation of lipoylated TCA enzymes.",
     "source": "pubmed", "pmid": "3"},
]


def test_empty_corpus_returns_nothing():
    r = EvidenceRetriever([])
    assert r.search("anything") == []


def test_retrieval_ranks_the_relevant_sentence_first():
    r = EvidenceRetriever(DOCS)
    hits = r.search("FDX1 lipoylation copper", k=2)
    assert hits, "a non-empty corpus must return hits"
    assert "FDX1" in hits[0]["text"] or "lipoylated" in hits[0]["text"]


def test_k_is_respected():
    assert len(EvidenceRetriever(DOCS).search("copper", k=2)) <= 2


def test_backend_is_reported():
    assert EvidenceRetriever(DOCS).backend in {"faiss", "tfidf", "keyword"}
