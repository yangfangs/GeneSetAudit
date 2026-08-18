"""Stage 1 — build a gene set from the literature and audit what the model produced.

PubMed abstracts -> per-abstract LLM extraction -> union with seed and reference
genes -> symbol grounding -> keep / abstain / flag. Writes three artefacts: the
gene set with provenance, the full candidate report including everything that was
dropped and why, and the metrics.
"""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path

from . import prompts
from .config import env_value
from .decide import Candidate, classify_candidate, summarize_curation
from .ground import ground_symbols, looks_like_symbol, reference_gene_set
from .llm import LLMClient, parse_json_block
from .pubmed import fetch_abstracts, search

REPORT_COLUMNS = [
    "gene", "query_symbol", "entrez", "is_seed", "in_reference", "n_pmid", "n_mentions",
    "max_confidence", "role", "valid_human_gene", "status", "reason", "selected",
    "pmids", "evidence",
]


def extract_from_abstract(llm: LLMClient, pmid: str, article: dict, topic: dict,
                          roles: list[str]) -> list[dict]:
    """Ask the model for genes in one abstract. A failed abstract is skipped, not fatal."""
    system = prompts.EXTRACT_SYSTEM.format(topic=topic["name"],
                                           topic_description=topic["description"])
    user = prompts.EXTRACT_USER.format(
        pmid=pmid, topic=topic["name"], roles=", ".join(roles),
        title=article["title"][:500], abstract=article["abstract"][:3500],
    )
    try:
        payload = parse_json_block(llm.chat(user, system=system, json_mode=True))
        genes = payload.get("genes", []) if isinstance(payload, dict) else []
    except Exception as exc:
        print(f"  [warn] extraction failed for PMID {pmid}: {exc}")
        return []

    out = []
    for item in genes:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("gene", "")).strip().upper()
        if not looks_like_symbol(symbol):
            continue
        out.append({
            "gene": symbol,
            "evidence": str(item.get("evidence", ""))[:250],
            "role": str(item.get("role", "other")),
            "confidence": float(item.get("confidence", 0.5) or 0.5),
            "pmid": pmid,
        })
    return out


def collect_abstracts(cfg: dict, root: Path, limit: int = 0) -> dict[str, dict]:
    """Run every configured query and return deduplicated abstracts."""
    email = env_value(cfg["pubmed"]["email_env"], root)
    if not email:
        raise RuntimeError(
            f"NCBI requires a contact e-mail. Set {cfg['pubmed']['email_env']} "
            f"in the environment or ./.env."
        )
    api_key = env_value("NCBI_API_KEY", root)
    pmids: list[str] = []
    for query in cfg["pubmed"]["queries"]:
        found = search(query, email, retmax=cfg["pubmed"]["retmax"],
                       mindate=str(cfg["pubmed"]["mindate"]),
                       maxdate=str(cfg["pubmed"]["maxdate"]), api_key=api_key)
        print(f"  PubMed '{query}': {len(found)} hits")
        pmids.extend(found)
    unique = list(dict.fromkeys(pmids))
    if limit > 0:
        unique = unique[:limit]
    print(f"  unique PMIDs: {len(unique)}")
    articles = fetch_abstracts(unique, email, api_key)
    print(f"  with abstract: {len(articles)}")
    return articles


def aggregate(extracted: list[dict], seed_genes: list[str]) -> dict[str, Candidate]:
    """Fold per-abstract mentions into one candidate per symbol, then add seeds."""
    agg: dict[str, Candidate] = {}
    for item in extracted:
        c = agg.setdefault(item["gene"], Candidate(gene=item["gene"]))
        c.pmids.add(item["pmid"])
        c.n_mentions += 1
        c.max_confidence = max(c.max_confidence, item["confidence"])
        if item["evidence"]:
            c.evidences.append(f'{item["evidence"]} (PMID:{item["pmid"]})')
        c.roles[item["role"]] = c.roles.get(item["role"], 0) + 1
    for gene in seed_genes:
        agg.setdefault(gene, Candidate(gene=gene)).is_seed = True
    return agg


def run_curation(cfg: dict, llm_cfg: dict, root: Path, offline: bool = False,
                 limit: int = 0) -> dict:
    """Execute the curation stage end to end and write its artefacts."""
    random.seed(int(cfg["seed"]))
    topic = cfg["topic"]
    out_dir = root / cfg["output"]["dir"]
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"topic: {topic['name']}")
    print(f"seed genes: {len(cfg['seed_genes'])}")

    reference = reference_gene_set(cfg["reference"]["libraries"], cfg["reference"]["keywords"])
    if reference:
        print(f"  reference gene set: {len(reference)} genes")

    extracted: list[dict] = []
    articles: dict[str, dict] = {}
    if not offline:
        articles = collect_abstracts(cfg, root, limit)
        llm = LLMClient(llm_cfg, root)
        roles = cfg.get("roles") or prompts.DEFAULT_ROLES
        for i, (pmid, article) in enumerate(articles.items(), 1):
            extracted.extend(extract_from_abstract(llm, pmid, article, topic, roles))
            if i % 10 == 0:
                print(f"  extracted {i}/{len(articles)} abstracts, {len(extracted)} mentions")
        print(f"  LLM calls: {llm.n_calls}, cache hits: {llm.n_cache_hits}")

    candidates = aggregate(extracted, cfg["seed_genes"])
    grounded = ground_symbols(sorted(candidates))

    rows = []
    for symbol in sorted(candidates):
        c = candidates[symbol]
        g = grounded[symbol]
        c.valid_human_gene = g["valid"]
        c.official_symbol = g["official"] or symbol
        c.entrez = g["entrez"]
        c.in_reference = symbol in reference or c.official_symbol in reference
        c.n_pmid = len(c.pmids)
        status, reason = classify_candidate(
            c, min_confidence=float(cfg["decision"]["min_confidence"]),
            require_evidence=bool(cfg["decision"]["require_evidence"]),
        )
        top_role = max(c.roles.items(), key=lambda kv: kv[1])[0] if c.roles else (
            "seed" if c.is_seed else "NA")
        rows.append({
            "gene": c.official_symbol, "query_symbol": symbol, "entrez": c.entrez,
            "is_seed": int(c.is_seed), "in_reference": int(c.in_reference),
            "n_pmid": c.n_pmid, "n_mentions": c.n_mentions,
            "max_confidence": round(c.max_confidence, 3), "role": top_role,
            "valid_human_gene": int(c.valid_human_gene), "status": status, "reason": reason,
            "selected": int(status == "selected"),
            "pmids": ";".join(sorted(c.pmids)), "evidence": " | ".join(c.evidences[:3]),
        })

    selected = _dedupe_by_symbol([r for r in rows if r["selected"]])
    _write_tsv(out_dir / cfg["output"]["geneset_tsv"], selected)
    _write_csv(out_dir / cfg["output"]["curation_report"],
               sorted(rows, key=lambda r: (r["status"], -r["max_confidence"])))

    metrics = summarize_curation(rows, extra={
        "topic": topic["name"],
        "n_abstracts_with_text": len(articles),
        "n_gene_mentions": len(extracted),
        "n_reference_genes": len(reference),
        "n_selected": len(selected),
        "grounding_backend": next(iter(grounded.values()))["backend"] if grounded else "none",
        "seed": int(cfg["seed"]),
        "model": llm_cfg["model"],
    })
    (out_dir / cfg["output"]["metrics"]).write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False))

    print(f"\nselected {len(selected)} genes -> {out_dir / cfg['output']['geneset_tsv']}")
    print(f"hallucination rate {metrics['hallucination_rate']} | "
          f"abstention rate {metrics['abstention_rate']}")
    return metrics


def _dedupe_by_symbol(rows: list[dict]) -> list[dict]:
    """Aliases can ground to the same official symbol; keep the best-supported row."""
    rows = sorted(rows, key=lambda r: (-r["max_confidence"], r["gene"]))
    seen, out = set(), []
    for r in rows:
        if r["gene"] not in seen:
            seen.add(r["gene"])
            out.append(r)
    return out


def _write_tsv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=REPORT_COLUMNS, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def _write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=REPORT_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
