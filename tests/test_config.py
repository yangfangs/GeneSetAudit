"""Config mistakes should fail at startup, not as a mysteriously empty gene set."""
import pytest
import yaml

from genesetaudit.config import ConfigError, deep_merge, load_topic_config

MINIMAL = {
    "topic": {"name": "cuproptosis", "description": "copper-dependent cell death"},
    "pubmed": {"queries": ["cuproptosis"]},
}


def write(tmp_path, data, name="topic.yaml"):
    p = tmp_path / name
    p.write_text(yaml.safe_dump(data))
    return p


def test_defaults_are_filled_in(tmp_path):
    cfg = load_topic_config(write(tmp_path, MINIMAL))
    assert cfg["decision"]["min_confidence"] == 0.5
    assert cfg["output"]["geneset_tsv"] == "geneset.tsv"
    assert cfg["pubmed"]["retmax"] == 100
    assert cfg["pubmed"]["queries"] == ["cuproptosis"]   # override survives the merge


def test_seed_genes_are_normalised(tmp_path):
    cfg = load_topic_config(write(tmp_path, {**MINIMAL, "seed_genes": [" fdx1 ", "Lias", ""]}))
    assert cfg["seed_genes"] == ["FDX1", "LIAS"]


def test_missing_topic_name_is_rejected(tmp_path):
    bad = {"topic": {"name": "", "description": "x"}, "pubmed": {"queries": ["y"]}}
    with pytest.raises(ConfigError, match="topic.name"):
        load_topic_config(write(tmp_path, bad))


def test_nothing_to_curate_is_rejected(tmp_path):
    bad = {"topic": {"name": "x", "description": "y"}}
    with pytest.raises(ConfigError, match="at least one"):
        load_topic_config(write(tmp_path, bad))


def test_out_of_range_threshold_is_rejected(tmp_path):
    bad = {**MINIMAL, "decision": {"min_confidence": 1.7}}
    with pytest.raises(ConfigError, match="min_confidence"):
        load_topic_config(write(tmp_path, bad))


def test_missing_file_is_reported_clearly(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_topic_config(tmp_path / "absent.yaml")


def test_deep_merge_does_not_mutate_the_base():
    base = {"a": {"b": 1, "c": 2}}
    merged = deep_merge(base, {"a": {"b": 9}})
    assert merged == {"a": {"b": 9, "c": 2}}
    assert base == {"a": {"b": 1, "c": 2}}
