"""GeneSetAudit — auditable, hallucination-quantified gene-set curation with LLMs.

Three stages, each of which leaves a record:
  curate  : PubMed abstracts -> LLM extraction -> symbol grounding -> keep/abstain/flag
  verify  : LLM assertions about a gene -> retrieval-augmented fact-check -> support/contradict/no-evidence

Every gene that survives carries its provenance (PMIDs, evidence sentences), and
every gene that does not is reported with the reason it was dropped.
"""

__version__ = "0.1.0"

from .config import load_llm_config, load_topic_config
from .decide import classify_candidate, summarize_curation

__all__ = [
    "__version__",
    "load_topic_config",
    "load_llm_config",
    "classify_candidate",
    "summarize_curation",
]
