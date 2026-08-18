"""Prompts are part of the method, so their formatting is checked like code."""
from genesetaudit import prompts


def test_topic_is_injected_everywhere():
    system = prompts.EXTRACT_SYSTEM.format(topic="cuproptosis", topic_description="copper death")
    assert "cuproptosis" in system and "{" not in system


def test_extract_user_formats_completely():
    text = prompts.EXTRACT_USER.format(pmid="1", topic="cuproptosis",
                                       roles="receptor, other", title="t", abstract="a")
    assert '{"genes"' in text          # the JSON example survives .format()
    assert "{pmid}" not in text


def test_context_clause_is_optional():
    assert prompts.context_clause("") == ""
    assert prompts.context_clause("colorectal cancer") == " in the context of colorectal cancer"


def test_verify_prompt_forbids_outside_knowledge():
    assert "do NOT use outside knowledge" in prompts.VERIFY_SYSTEM
