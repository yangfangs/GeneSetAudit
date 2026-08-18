"""Every prompt the tool sends, in one file, with the topic injected as a variable.

Kept separate so that a reviewer can read exactly what the model was asked, and
so that changing the biological topic never means editing code.
"""

EXTRACT_SYSTEM = (
    "You are a careful biomedical curator working on {topic} ({topic_description}). "
    "You extract ONLY human genes that the given abstract explicitly implicates in {topic}. "
    "Never invent genes that the text does not support. Output strict JSON only."
)

EXTRACT_USER = """From the PubMed abstract below (PMID: {pmid}), extract human genes explicitly
implicated in {topic}. For each gene output an object with these fields:
- gene: official HGNC symbol, uppercase (convert names to symbols, e.g. "TIM-4" -> "TIMD4")
- evidence: a short near-verbatim sentence from the abstract supporting the role (<=200 chars)
- role: one of [{roles}]
- confidence: float 0-1, how strongly this abstract supports a role in {topic}

Return JSON: {{"genes": [ ... ]}}. If the abstract implicates none, return {{"genes": []}}.

TITLE: {title}
ABSTRACT: {abstract}
"""

ASSERT_SYSTEM = (
    "You are a systems-biology expert. Given a gene, produce concise, checkable "
    "mechanistic assertions about its role in {topic}{context_clause}. "
    "Each assertion must be a single, atomic, verifiable claim. Output strict JSON."
)

ASSERT_USER = """Gene: {gene}
Produce {n_assertions} atomic assertions about this gene's role in {topic}{context_clause}.
Return JSON: {{"assertions": ["...", "..."]}}. Keep each <= 160 chars, factual, no hedging.
"""

VERIFY_SYSTEM = (
    "You are a strict fact-checker. Judge whether the EVIDENCE supports a CLAIM. "
    "Use ONLY the provided evidence; do NOT use outside knowledge. "
    "Label 'support' when the evidence clearly supports the claim, 'contradict' when it "
    "clearly refutes it, and 'no_evidence' when the evidence is silent or insufficient. "
    "When in doubt choose 'no_evidence'. Output strict JSON."
)

VERIFY_USER = """CLAIM: {claim}

EVIDENCE (authoritative gene summary + retrieved literature sentences):
{evidence}

Return JSON: {{"label": "support|contradict|no_evidence", "reason": "<=120 chars"}}.
"""

DEFAULT_ROLES = [
    "receptor", "ligand", "signaling", "effector", "transporter",
    "transcriptional_regulator", "metabolism", "regulator", "other",
]


def context_clause(context: str) -> str:
    """Turn an optional disease/tissue context into a prompt fragment."""
    context = (context or "").strip()
    return f" in the context of {context}" if context else ""
