"""Model output arrives wrapped in fences and prose; parsing must survive that."""
import pytest

from genesetaudit.llm import parse_json_block


def test_fenced_json_object():
    assert parse_json_block('```json\n{"genes": [{"gene": "FDX1"}]}\n```')["genes"][0]["gene"] == "FDX1"


def test_surrounding_prose():
    assert parse_json_block('Here you go: {"a": 1} hope that helps')["a"] == 1


def test_top_level_array():
    assert parse_json_block('[{"x": 2}]')[0]["x"] == 2


def test_plain_json():
    assert parse_json_block('{"label": "support"}')["label"] == "support"


def test_malformed_output_raises_rather_than_returning_empty():
    with pytest.raises(ValueError):
        parse_json_block("the model refused to answer")
