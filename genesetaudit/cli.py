"""Command line entry point: `gsaudit curate` and `gsaudit verify`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import ConfigError, load_llm_config, load_topic_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gsaudit",
        description="Auditable, hallucination-quantified gene-set curation with LLMs.")
    parser.add_argument("--version", action="version", version=f"GeneSetAudit {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-c", "--config", required=True, help="topic config YAML")
    common.add_argument("--llm-config", default="configs/llm.yaml", help="LLM config YAML")
    common.add_argument("--root", default=".", help="working directory for .env, cache and outputs")

    curate = sub.add_parser("curate", parents=[common],
                            help="build a gene set from PubMed and audit the model output")
    curate.add_argument("--limit", type=int, default=0,
                        help="cap the number of abstracts sent to the LLM (cost control)")
    curate.add_argument("--offline", action="store_true",
                        help="skip PubMed and the LLM; ground seed and reference genes only")

    verify = sub.add_parser("verify", parents=[common],
                            help="fact-check generated assertions against retrieved evidence")
    verify.add_argument("--genes", default="",
                        help="comma-separated symbols; defaults to the curated gene set")
    verify.add_argument("--no-rag", dest="rag", action="store_false", default=True,
                        help="judge against the gene summary alone, without retrieval")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve()
    try:
        cfg = load_topic_config(args.config)
        llm_cfg = load_llm_config(args.llm_config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    if args.command == "curate":
        from .curate import run_curation

        run_curation(cfg, llm_cfg, root, offline=args.offline, limit=args.limit)
    elif args.command == "verify":
        from .verify import run_verification

        genes = [g.strip().upper() for g in args.genes.split(",") if g.strip()]
        run_verification(cfg, llm_cfg, root, genes, use_rag=args.rag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
