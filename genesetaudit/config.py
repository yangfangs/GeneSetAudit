"""Loading, defaulting and validation of the two YAML files the tool reads.

A topic config describes *what* to curate (queries, seed genes, thresholds);
an LLM config describes *how* to call the model. Keeping them apart means a new
biological topic never requires touching the model settings, and vice versa.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import yaml

TOPIC_DEFAULTS: dict[str, Any] = {
    "topic": {"name": "", "description": "", "aliases": []},
    "pubmed": {
        "queries": [],
        "retmax": 100,
        "mindate": "2000",
        "maxdate": "2100",
        "email_env": "ENTREZ_EMAIL",
    },
    "seed_genes": [],
    "reference": {"libraries": [], "keywords": []},
    "decision": {"min_confidence": 0.5, "require_evidence": True},
    "verify": {
        "context": "",
        "n_assertions": "4-6",
        "topk": 6,
        "retmax_per_gene": 20,
        "extra_terms": [],
    },
    "output": {
        "dir": "results",
        "geneset_tsv": "geneset.tsv",
        "curation_report": "curation_report.csv",
        "metrics": "metrics.json",
    },
    "seed": 42,
}

LLM_DEFAULTS: dict[str, Any] = {
    "api_key_env": "OPENAI_API_KEY",
    "base_url_env": "OPENAI_BASE_URL",
    "base_url": "https://api.openai.com/v1",
    "model": "gpt-4o-mini",
    "temperature": 0.0,
    "max_tokens": 1200,
    "seed": 42,
    "rate_limit_sleep": 0.4,
    "cache_dir": ".gsaudit_cache",
}


class ConfigError(ValueError):
    """Raised when a config file is missing something the run cannot proceed without."""


def deep_merge(base: dict, override: dict) -> dict:
    """Merge `override` into a copy of `base`, recursing into nested dicts."""
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _read_yaml(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"config file not found: {p}")
    data = yaml.safe_load(p.read_text()) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"config file must contain a mapping at the top level: {p}")
    return data


def load_topic_config(path: str | Path) -> dict:
    """Load a topic config, fill in defaults, and check it is runnable."""
    cfg = deep_merge(TOPIC_DEFAULTS, _read_yaml(path))
    validate_topic_config(cfg)
    return cfg


def validate_topic_config(cfg: dict) -> dict:
    """Fail loudly on the mistakes that would otherwise surface as an empty gene set."""
    name = str(cfg.get("topic", {}).get("name", "")).strip()
    if not name:
        raise ConfigError("topic.name is required (e.g. 'cuproptosis')")
    if not cfg.get("topic", {}).get("description", "").strip():
        raise ConfigError("topic.description is required; it is injected into the prompts")
    if not cfg["pubmed"]["queries"] and not cfg["seed_genes"]:
        raise ConfigError("give at least one pubmed.query or one seed gene, otherwise there is nothing to curate")
    conf = float(cfg["decision"]["min_confidence"])
    if not 0.0 <= conf <= 1.0:
        raise ConfigError(f"decision.min_confidence must be in [0, 1], got {conf}")
    cfg["seed_genes"] = [str(g).strip().upper() for g in cfg["seed_genes"] if str(g).strip()]
    return cfg


def load_llm_config(path: str | Path | None) -> dict:
    """Load LLM settings; an absent file is fine and means 'all defaults'."""
    if path is None or not Path(path).exists():
        return copy.deepcopy(LLM_DEFAULTS)
    return deep_merge(LLM_DEFAULTS, _read_yaml(path))


def load_dotenv(root: str | Path = ".") -> dict[str, str]:
    """Read KEY=VALUE lines from ./.env. Values already in the environment win."""
    env: dict[str, str] = {}
    p = Path(root) / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def env_value(name: str, root: str | Path = ".", default: str = "") -> str:
    """Look a variable up in the real environment first, then in ./.env."""
    return os.environ.get(name) or load_dotenv(root).get(name, default)
