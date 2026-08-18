"""The audit rule: given what is known about a candidate, decide its fate.

This module is deliberately free of network and LLM calls. Whether a gene is
kept, abstained on, or flagged as a hallucination is a pure function of a few
recorded facts, so the rule can be read, unit-tested, and argued with — which is
the whole point of calling the pipeline auditable.

Four outcomes:
  selected      real human gene with provenance (seed, reference set, or literature)
  hallucination the model proposed a symbol that is not a real human gene
  abstain       a real gene, but the evidence is too thin to commit to
  rejected      a real gene that fails an explicit gate (e.g. require_evidence)
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Candidate:
    """Everything the audit rule is allowed to look at."""

    gene: str
    is_seed: bool = False
    in_reference: bool = False       # present in the reference gene set (e.g. GO/MSigDB)
    valid_human_gene: bool = False   # confirmed by symbol grounding
    n_pmid: int = 0                  # distinct PMIDs supporting the gene
    max_confidence: float = 0.0      # highest per-abstract LLM confidence
    n_mentions: int = 0
    pmids: set[str] = field(default_factory=set)
    evidences: list[str] = field(default_factory=list)
    roles: dict[str, int] = field(default_factory=dict)
    official_symbol: str = ""
    entrez: str | None = None


def classify_candidate(c: Candidate, min_confidence: float = 0.5,
                       require_evidence: bool = True) -> tuple[str, str]:
    """Return (status, reason).

    Seed genes are curator input, not model output, so they are never counted as
    hallucinations — the hallucination rate must describe what the LLM produced.
    """
    kb_support = c.is_seed or c.in_reference

    if not c.valid_human_gene and not c.is_seed:
        return "hallucination", "symbol did not ground to a human gene"

    thin = (c.n_pmid == 0 and not kb_support) or (c.max_confidence < min_confidence and not kb_support)
    if thin and not c.is_seed:
        return "abstain", "real gene but evidence below threshold"

    if require_evidence and not kb_support and c.n_pmid == 0:
        return "rejected", "no PMID and no reference-set support"

    if c.is_seed or kb_support or (c.n_pmid >= 1 and c.max_confidence >= min_confidence):
        return "selected", "grounded with provenance"

    return "rejected", "did not meet any selection route"


def summarize_curation(rows: list[dict], extra: dict | None = None) -> dict:
    """Compute the headline audit metrics over classified candidates.

    Rates are taken over LLM-proposed candidates only (seed genes excluded), so
    padding the seed list cannot flatter the hallucination rate.
    """
    proposed = [r for r in rows if not r.get("is_seed")]
    denom = max(1, len(proposed))
    n_hallucination = sum(r["status"] == "hallucination" for r in proposed)
    n_abstain = sum(r["status"] == "abstain" for r in proposed)
    metrics = {
        "n_candidates_total": len(rows),
        "n_candidates_llm_proposed": len(proposed),
        "n_selected": sum(r["status"] == "selected" for r in rows),
        "n_hallucination": n_hallucination,
        "n_abstain": n_abstain,
        "n_rejected": sum(r["status"] == "rejected" for r in proposed),
        "hallucination_rate": round(n_hallucination / denom, 4),
        "abstention_rate": round(n_abstain / denom, 4),
    }
    metrics.update(extra or {})
    return metrics
