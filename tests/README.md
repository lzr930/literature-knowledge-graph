# Tests

```bash
python tests/test_kg.py -v
```

The suite uses `examples/sample_case` only. It checks:

- two independent sources and preserved paragraph ids;
- every occurrence quote exists in the referenced paragraph;
- every edge quote exactly matches the paragraph slice;
- expected `USES`, `EVALUATED_ON`, `ACHIEVES` and negative `OUTPERFORMS` edges;
- conservative cross-paper alignment and version separation;
- at least three executed queries with subgraphs and evidence;
- JSON-LD export;
- plain-text fallback splitting.

The demo result is marked `example_only: true`. Tests do not call the platform or
use hidden cases.
