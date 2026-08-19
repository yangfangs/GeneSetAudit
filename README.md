# GeneSetAudit

**Build a gene set from the literature with an LLM — and report what the LLM got wrong.**

Gene sets are usually assembled by hand or lifted from a database, and when a
language model is used instead, its output is typically taken at face value.
GeneSetAudit treats the model as a fallible reader: every symbol it proposes is
grounded against a gene database before it can enter the set, every claim it
makes is checked against retrieved evidence, and the errors are counted and
reported alongside the result.

The output is not just a gene list. It is a gene list plus the record of
everything that was dropped, and why.

```
PubMed abstracts ──▶ LLM extraction ──▶ symbol grounding ──▶ selected / abstain / hallucination
   (evidence)         (gene + sentence     (mygene.info)         + provenance for every gene kept
                       + PMID + role)

curated gene ──▶ LLM assertions ──▶ retrieval over evidence ──▶ support / contradict / no_evidence
                 (atomic claims)     (PubMed + gene summary)     contradicted = measured hallucination
                                                                 no evidence  = abstained, never used
```

## What it reports

| Metric | Meaning |
|---|---|
| `hallucination_rate` (curation) | fraction of model-proposed symbols that did not ground to a real human gene |
| `abstention_rate` (curation) | fraction of real genes whose evidence was too thin to commit to |
| `hallucination_rate` (verification) | fraction of assertions the retrieved evidence contradicts |
| `abstention_rate` (verification) | fraction of assertions the evidence is silent on — withheld from any conclusion |

Both rates are computed over model output only. Seed genes you supply are
curator input, are excluded from the denominators, and can never be counted as
hallucinations — so padding the seed list cannot flatter the numbers.

## The audit rule

Whether a candidate is kept is a pure function of a few recorded facts, in
[`genesetaudit/decide.py`](genesetaudit/decide.py). It makes no network or model
calls, so you can read it, test it, and disagree with it:

| Outcome | Condition |
|---|---|
| `hallucination` | the symbol does not ground to a human gene, and it was not a seed |
| `abstain` | real gene, but no PMID and no reference support, or confidence below threshold |
| `rejected` | real gene that fails an explicit gate (e.g. `require_evidence`) |
| `selected` | real gene with provenance: a seed, in the reference set, or ≥1 PMID at sufficient confidence |

## Install

```bash
pip install -e .                        # core
pip install -e ".[reference,retrieval]" # + GO/MSigDB cross-check and TF-IDF retrieval
pip install -e ".[retrieval-dense]"     # + sentence-transformers/FAISS retrieval
```

Then copy `.env.example` to `.env` and fill in an OpenAI-compatible endpoint and
an NCBI contact e-mail:

```bash
OPENAI_API_KEY=...
OPENAI_BASE_URL=https://api.openai.com/v1   # or a local vLLM / Ollama server
ENTREZ_EMAIL=you@example.org
```

Any OpenAI-compatible endpoint works, including a local model. An
instruction-tuned model in the 14B class is the practical floor: smaller models
tend to drift out of the requested JSON schema on long abstracts.

## Quickstart

```bash
# 1. curate a gene set for a topic (--limit caps LLM calls while you try it out)
gsaudit curate -c examples/cuproptosis.yaml --limit 40

# 2. fact-check what the model says about the genes it produced
gsaudit verify -c examples/cuproptosis.yaml --genes FDX1,DLAT,LIAS
```

To curate a different topic, copy [`examples/template.yaml`](examples/template.yaml)
and edit it. No code changes are needed — the topic name, description, queries,
seed genes and thresholds are all configuration, and they are injected into the
prompts in [`genesetaudit/prompts.py`](genesetaudit/prompts.py).

```bash
gsaudit curate -c examples/cuproptosis.yaml --offline   # no LLM, no PubMed: ground seeds only
```

## Outputs

Written to `output.dir` from the config:

| File | Contents |
|---|---|
| `geneset.tsv` | the selected genes, each with PMIDs, evidence sentences, role and confidence |
| `curation_report.csv` | **every** candidate including hallucinated and abstained ones, with the reason |
| `metrics.json` | the audit metrics above, plus model, seed and corpus sizes |
| `verification_report.json` | per-gene assertions, verdicts and the evidence count behind each |
| `verification_assertions.csv` | the same as a flat table, suitable as a supplementary file |
| `verified_assertions.md` | only the supported claims — the ones safe to write down |

The tool emits data only. It draws no figures and performs no downstream
statistics; what you do with the gene set is your own analysis.

## Design notes

- **Reproducibility.** Temperature 0, a fixed request seed, and an on-disk cache
  keyed by (model, prompt, system, temperature, seed). Re-running a finished
  config costs nothing and returns the same text.
- **The fact-checker cannot cheat.** It is a separate call that receives only the
  retrieved evidence and is instructed not to use outside knowledge, so it cannot
  confirm a claim from the same parametric memory that produced it.
- **Uncertainty resolves to abstention.** Unparseable verdicts, silent evidence
  and thin support all become `no_evidence` / `abstain` rather than a guess.
- **Degradation is visible, not silent.** Retrieval falls back
  FAISS → TF-IDF → keyword, and grounding falls back to a symbol-shape check if
  mygene.info is unreachable — but the active backend is recorded in the output,
  and a regex fallback warns that the hallucination rate is then an underestimate.

## Limitations

The hallucination and abstention rates describe one model, one prompt and one
evidence corpus; they will move if you change any of the three, and they are not
a general benchmark of the model. Grounding checks that a symbol names a real
human gene, not that the gene truly belongs to the topic — the reference set and
PMID evidence carry that burden. Verification is bounded by retrieval: an
assertion can be labelled `no_evidence` because the corpus is thin rather than
because the claim is wrong. Abstracts, not full texts, are the default corpus.

## Citation

If this framework is useful in your work, please cite the accompanying paper
(in preparation) and this repository; see [`CITATION.cff`](CITATION.cff).

## License

MIT — see [`LICENSE`](LICENSE).
