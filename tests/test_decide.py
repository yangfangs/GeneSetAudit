"""The audit rule is the claim of the method, so it is tested directly and offline."""
import pytest

from genesetaudit.decide import Candidate, classify_candidate, summarize_curation


def test_seed_gene_is_selected_without_literature():
    status, _ = classify_candidate(Candidate("MTF1", is_seed=True, valid_human_gene=True))
    assert status == "selected"


def test_seed_gene_is_never_a_hallucination():
    """Seed genes are curator input; counting them as model error would be dishonest."""
    status, _ = classify_candidate(Candidate("TIM-4", is_seed=True, valid_human_gene=False))
    assert status != "hallucination"


def test_unknown_symbol_from_the_model_is_a_hallucination():
    status, reason = classify_candidate(Candidate("PROGRN", valid_human_gene=False, n_pmid=3,
                                                  max_confidence=0.95))
    assert status == "hallucination"
    assert "ground" in reason


def test_real_gene_with_evidence_is_selected():
    status, _ = classify_candidate(Candidate("FDX1", valid_human_gene=True, n_pmid=2,
                                             max_confidence=0.8))
    assert status == "selected"


def test_real_gene_with_low_confidence_and_no_support_abstains():
    status, _ = classify_candidate(Candidate("ABCA1", valid_human_gene=True, n_pmid=1,
                                             max_confidence=0.2))
    assert status == "abstain"


def test_reference_membership_rescues_a_low_confidence_gene():
    status, _ = classify_candidate(Candidate("ABCA1", valid_human_gene=True, n_pmid=1,
                                             max_confidence=0.2, in_reference=True))
    assert status == "selected"


def test_require_evidence_rejects_a_gene_with_no_provenance():
    c = Candidate("SOMEGENE", valid_human_gene=True, n_pmid=0, max_confidence=0.9)
    assert classify_candidate(c, require_evidence=True)[0] == "abstain"


def test_threshold_is_honoured():
    c = Candidate("GLS", valid_human_gene=True, n_pmid=1, max_confidence=0.55)
    assert classify_candidate(c, min_confidence=0.5)[0] == "selected"
    assert classify_candidate(c, min_confidence=0.9)[0] == "abstain"


@pytest.fixture
def rows():
    return [
        {"is_seed": 1, "status": "selected"},
        {"is_seed": 0, "status": "selected"},
        {"is_seed": 0, "status": "hallucination"},
        {"is_seed": 0, "status": "abstain"},
        {"is_seed": 0, "status": "rejected"},
    ]


def test_rates_exclude_seed_genes(rows):
    """Padding the seed list must not be able to lower the reported hallucination rate."""
    m = summarize_curation(rows)
    assert m["n_candidates_llm_proposed"] == 4
    assert m["hallucination_rate"] == 0.25
    assert m["abstention_rate"] == 0.25
    assert m["n_selected"] == 2


def test_rates_are_defined_when_nothing_was_proposed():
    m = summarize_curation([{"is_seed": 1, "status": "selected"}])
    assert m["hallucination_rate"] == 0.0
