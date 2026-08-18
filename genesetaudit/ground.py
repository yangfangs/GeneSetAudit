"""Symbol grounding: does this string name a real human gene?

The LLM is treated as an untrusted reader. Every symbol it emits is checked
against mygene.info before it can enter a gene set; anything that fails is what
the hallucination rate counts.
"""
from __future__ import annotations

import re

SYMBOL_PATTERN = re.compile(r"[A-Z0-9\-]{2,15}")
STRICT_SYMBOL_PATTERN = re.compile(r"[A-Z][A-Z0-9\-]{1,14}")


def looks_like_symbol(text: str) -> bool:
    """Cheap shape check applied before anything is sent for grounding."""
    return bool(SYMBOL_PATTERN.fullmatch((text or "").strip().upper()))


def ground_symbols(symbols: list[str], species: str = "human") -> dict[str, dict]:
    """Resolve symbols and aliases to official gene records.

    Returns {queried_symbol: {valid, official, entrez}}. If mygene is unreachable
    the check degrades to the shape test and says so, rather than silently
    passing everything.
    """
    out = {s: {"valid": False, "official": s, "entrez": None, "backend": "mygene"} for s in symbols}
    if not symbols:
        return out
    try:
        import mygene

        client = mygene.MyGeneInfo()
        hits = client.querymany(symbols, scopes="symbol,alias", fields="symbol,entrezgene",
                                species=species, verbose=False)
        for hit in hits:
            query = str(hit.get("query", "")).upper()
            if query in out and not hit.get("notfound"):
                out[query] = {"valid": True, "official": hit.get("symbol", query),
                              "entrez": hit.get("entrezgene"), "backend": "mygene"}
    except Exception as exc:
        print(f"  [warn] mygene unavailable ({exc}) -> falling back to symbol-shape check; "
              f"the hallucination rate will be an underestimate")
        for s in symbols:
            out[s] = {"valid": bool(STRICT_SYMBOL_PATTERN.fullmatch(s)),
                      "official": s, "entrez": None, "backend": "regex"}
    return out


def gene_summary(gene: str) -> str:
    """Authoritative descriptive text for a gene (NCBI summary via mygene)."""
    parts = []
    try:
        import mygene

        client = mygene.MyGeneInfo()
        result = client.query(gene, scopes="symbol", fields="summary,name,entrezgene",
                              species="human", size=1, verbose=False)
        hits = result.get("hits", [])
        if hits:
            if hits[0].get("name"):
                parts.append(f"Gene name: {hits[0]['name']}.")
            if hits[0].get("summary"):
                parts.append(f"NCBI summary: {hits[0]['summary']}")
    except Exception as exc:
        parts.append(f"[NCBI summary unavailable: {exc}]")
    return "\n".join(parts)


def reference_gene_set(libraries: list[str], keywords: list[str]) -> set[str]:
    """Union of genes from reference libraries whose term names match a keyword.

    Used to cross-check LLM output against curated resources (GO biological
    process via Enrichr/MSigDB by default). Offline this returns an empty set and
    curation falls back to seed genes plus literature evidence.
    """
    genes: set[str] = set()
    if not libraries or not keywords:
        return genes
    try:
        import gseapy

        lowered = [k.lower() for k in keywords]
        for library in libraries:
            terms = gseapy.get_library(name=library, organism="Human")
            for term, members in terms.items():
                if any(k in term.lower() for k in lowered):
                    genes.update(m.upper() for m in members)
    except Exception as exc:
        print(f"  [warn] reference library unavailable ({exc}) -> seed genes only")
    return genes
