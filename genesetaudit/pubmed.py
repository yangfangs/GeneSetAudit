"""PubMed access through Biopython's Entrez wrapper.

Only two things are needed from PubMed: a set of abstracts for a topic (the
corpus the LLM reads during curation) and per-gene abstracts (the evidence pool
the fact-checker retrieves from).
"""
from __future__ import annotations

import re
import time

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
NCBI_SLEEP = 0.34  # without an API key NCBI allows 3 requests/s


def split_sentences(text: str, min_chars: int = 25) -> list[str]:
    """Split an abstract into sentence-level evidence units."""
    return [s.strip() for s in SENTENCE_SPLIT.split(text or "") if len(s.strip()) >= min_chars]


def _entrez(email: str, api_key: str = ""):
    from Bio import Entrez

    Entrez.email = email
    if api_key:
        Entrez.api_key = api_key
    return Entrez


def search(query: str, email: str, retmax: int = 100, mindate: str = "2000",
           maxdate: str = "2100", api_key: str = "") -> list[str]:
    """Return PMIDs for one query, most relevant first."""
    Entrez = _entrez(email, api_key)
    handle = Entrez.esearch(db="pubmed", term=query, retmax=retmax,
                            mindate=mindate, maxdate=maxdate, sort="relevance")
    record = Entrez.read(handle)
    handle.close()
    time.sleep(NCBI_SLEEP)
    return list(record.get("IdList", []))


def fetch_abstracts(pmids: list[str], email: str, api_key: str = "",
                    batch_size: int = 100) -> dict[str, dict]:
    """Fetch title + abstract for each PMID. Records without an abstract are dropped."""
    Entrez = _entrez(email, api_key)
    out: dict[str, dict] = {}
    for i in range(0, len(pmids), batch_size):
        handle = Entrez.efetch(db="pubmed", id=",".join(pmids[i:i + batch_size]),
                               rettype="abstract", retmode="xml")
        record = Entrez.read(handle)
        handle.close()
        for article in record.get("PubmedArticle", []):
            try:
                citation = article["MedlineCitation"]
                pmid = str(citation["PMID"])
                meta = citation["Article"]
                raw = meta.get("Abstract", {}).get("AbstractText", [])
                abstract = " ".join(str(x) for x in raw) if isinstance(raw, list) else str(raw)
                if abstract.strip():
                    out[pmid] = {"title": str(meta.get("ArticleTitle", "")), "abstract": abstract}
            except (KeyError, TypeError):
                continue
        time.sleep(NCBI_SLEEP)
    return out


def fetch_gene_evidence(gene: str, email: str, terms: list[str], retmax: int = 20,
                        api_key: str = "") -> list[dict]:
    """Retrieve abstracts mentioning a gene in the topic's context, split into sentences."""
    scope = " OR ".join(f'"{t}"' if " " in t else t for t in terms) if terms else ""
    query = f"{gene}[tiab] AND ({scope})" if scope else f"{gene}[tiab]"
    try:
        pmids = search(query, email, retmax=retmax, api_key=api_key)
        if not pmids:
            return []
        docs = []
        for pmid, article in fetch_abstracts(pmids, email, api_key).items():
            for sentence in split_sentences(article["abstract"]):
                docs.append({"text": sentence, "source": "pubmed", "pmid": pmid, "gene": gene})
        return docs
    except Exception as exc:  # offline or rate-limited: verification degrades, it does not crash
        print(f"  [warn] PubMed lookup failed for {gene}: {exc}")
        return []
