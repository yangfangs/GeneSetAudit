# Contributing

Bug reports and topic configs are welcome.

```bash
pip install -e ".[dev,reference,retrieval]"
pytest -q          # the suite is offline: no API key, no network
ruff check .
```

Two conventions worth keeping:

- **The audit rule stays pure.** `genesetaudit/decide.py` must not make network
  or model calls. It is the part of the method a reader should be able to check
  by reading it, and the tests in `tests/test_decide.py` exercise it directly.
- **Uncertainty resolves to abstention.** When evidence is missing, a response
  cannot be parsed, or a backend is unavailable, the outcome is `abstain` /
  `no_evidence` and the degradation is recorded in the output — never a guess.
