"""Stage 2 — make the model state checkable claims, then check them against evidence.

For each gene the generator LLM writes atomic mechanistic assertions. A second
call, given only retrieved evidence sentences and explicitly forbidden from using
its own knowledge, labels each assertion support / contradict / no_evidence.
Contradicted claims are the measured hallucinations; no-evidence claims are
abstained on and never reach a conclusion.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from . import prompts
from .config import env_value
from .ground import gene_summary
from .llm import LLMClient, parse_json_block
from .pubmed import fetch_gene_evidence, split_sentences
from .retrieve import EvidenceRetriever

LABELS = ("support", "contradict", "no_evidence")


def load_geneset(path: Path) -> dict[str, dict]:
    """Read a curated gene set TSV keyed by symbol."""
    out: dict[str, dict] = {}
    if path.exists():
        with open(path) as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                out[row["gene"].upper()] = row
    return out


def build_corpus(gene: str, curated: dict, summary_text: str, email: str,
                 terms: list[str], retmax: int) -> list[dict]:
    """Evidence pool for one gene: authoritative summary + curated sentences + PubMed."""
    docs = [{"text": s, "source": "gene_summary", "gene": gene}
            for s in split_sentences(summary_text)]
    row = curated.get(gene.upper(), {})
    for chunk in (row.get("evidence") or "").split(" | "):
        chunk = chunk.strip()
        if chunk:
            docs.append({"text": chunk, "source": "curated", "gene": gene})
    if email:
        docs.extend(fetch_gene_evidence(gene, email, terms, retmax=retmax))
    return docs


def generate_assertions(llm: LLMClient, gene: str, topic: dict, context: str,
                        n_assertions: str) -> list[str]:
    clause = prompts.context_clause(context)
    system = prompts.ASSERT_SYSTEM.format(topic=topic["name"], context_clause=clause)
    user = prompts.ASSERT_USER.format(gene=gene, topic=topic["name"],
                                      context_clause=clause, n_assertions=n_assertions)
    try:
        payload = parse_json_block(llm.chat(user, system=system, json_mode=True))
        return [a for a in payload.get("assertions", []) if isinstance(a, str) and a.strip()]
    except Exception as exc:
        print(f"  [warn] assertion generation failed for {gene}: {exc}")
        return []


def judge(llm: LLMClient, claim: str, evidence: str) -> tuple[str, str]:
    """Label one claim against one evidence block. Parse failures abstain, not guess."""
    try:
        payload = parse_json_block(llm.chat(
            prompts.VERIFY_USER.format(claim=claim, evidence=evidence[:4000]),
            system=prompts.VERIFY_SYSTEM, json_mode=True))
        label = str(payload.get("label", "no_evidence")).lower()
        if label not in LABELS:
            label = "no_evidence"
        return label, str(payload.get("reason", ""))[:150]
    except Exception:
        return "no_evidence", "verifier response could not be parsed"


def run_verification(cfg: dict, llm_cfg: dict, root: Path, genes: list[str],
                     use_rag: bool = True) -> dict:
    """Verify assertions for the given genes and write the audit report."""
    topic = cfg["topic"]
    vcfg = cfg["verify"]
    out_dir = root / cfg["output"]["dir"]
    out_dir.mkdir(parents=True, exist_ok=True)

    curated = load_geneset(out_dir / cfg["output"]["geneset_tsv"])
    if not genes:
        genes = [g for g in curated]
    if not genes:
        raise RuntimeError("no genes to verify: pass --genes or run `gsaudit curate` first")

    email = env_value(cfg["pubmed"]["email_env"], root)
    terms = vcfg["extra_terms"] or ([topic["name"]] + list(topic.get("aliases") or []))
    llm = LLMClient(llm_cfg, root)

    report = {"topic": topic["name"], "context": vcfg["context"], "rag": use_rag,
              "model": llm_cfg["model"], "genes": {}, "summary": {}}
    counts = {label: 0 for label in LABELS}
    total = 0
    accepted_lines = [
        f"# Verified assertions for {topic['name']}",
        "",
        "Only assertions labelled `support` appear below. Contradicted and "
        "no-evidence assertions are in the JSON report and were not used.",
        "",
    ]

    for gene in genes:
        summary_text = gene_summary(gene)
        retriever, corpus = None, []
        if use_rag:
            corpus = build_corpus(gene, curated, summary_text, email, terms,
                                  int(vcfg["retmax_per_gene"]))
            if corpus:
                retriever = EvidenceRetriever(corpus)
            print(f"  {gene}: {len(corpus)} evidence sentences "
                  f"(backend={getattr(retriever, 'backend', 'none')})")

        checked = []
        for claim in generate_assertions(llm, gene, topic, vcfg["context"],
                                         str(vcfg["n_assertions"])):
            if retriever is not None:
                hits = retriever.search(f"{gene} {claim}", k=int(vcfg["topk"]))
                evidence = "\n".join(
                    f"- {h['text']} (PMID:{h.get('pmid', 'NA')})" for h in hits) or summary_text
            else:
                evidence = summary_text
            label, reason = judge(llm, claim, evidence)
            checked.append({"assertion": claim, "label": label, "reason": reason,
                            "n_evidence_used": len(hits) if retriever is not None else 0})
            counts[label] += 1
            total += 1

        report["genes"][gene] = {"n_evidence_docs": len(corpus), "assertions": checked}
        supported = [c["assertion"] for c in checked if c["label"] == "support"]
        if supported:
            accepted_lines.append(f"## {gene}")
            accepted_lines.extend(f"- {s}" for s in supported)
            withheld = len(checked) - len(supported)
            if withheld:
                accepted_lines.append(f"  ({withheld} assertion(s) withheld — see JSON report)")
            accepted_lines.append("")

    denom = max(1, total)
    report["summary"] = {
        "n_genes": len(genes),
        "n_assertions": total,
        "n_support": counts["support"],
        "n_contradict": counts["contradict"],
        "n_no_evidence": counts["no_evidence"],
        "hallucination_rate": round(counts["contradict"] / denom, 4),
        "abstention_rate": round(counts["no_evidence"] / denom, 4),
        "support_rate": round(counts["support"] / denom, 4),
        "llm_calls": llm.n_calls,
        "cache_hits": llm.n_cache_hits,
    }

    (out_dir / "verification_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False))
    (out_dir / "verified_assertions.md").write_text("\n".join(accepted_lines))
    _write_assertion_table(out_dir / "verification_assertions.csv", report)

    print("\n" + json.dumps(report["summary"], indent=2, ensure_ascii=False))
    return report["summary"]


def _write_assertion_table(path: Path, report: dict) -> None:
    """Flat table of every assertion and its verdict, for inclusion as a supplement."""
    with open(path, "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["gene", "assertion", "label", "reason", "n_evidence_used"])
        for gene, block in report["genes"].items():
            for item in block["assertions"]:
                writer.writerow([gene, item["assertion"], item["label"],
                                 item["reason"], item["n_evidence_used"]])
