# Output contract

The harness reads `/app/output/result.json`. The Skill writes it atomically
enough for inspection after each run and never claims a score.

## Required result fields

```json
{
  "case_id": "string",
  "status": "success|partial|failed",
  "task": "string",
  "paper": {"title": "...", "authors": [], "year": null, "doi": null},
  "sources": [],
  "graph": {"nodes": [], "edges": [], "stats": {}},
  "entities": [],
  "relations": [],
  "alignment": [],
  "queries": [],
  "evidence": [],
  "conflicts": [],
  "qa": {},
  "uncertainty": [],
  "relation_vocabulary": {},
  "kg_markdown": "string",
  "notes": "string",
  "jsonld": {},
  "_contract_resolution": {},
  "_run": {}
}
```

`entities` is an alias of `graph.nodes`; `relations` is an alias of
`graph.edges`. `paper` is the first/primary source only; use `sources` for the
complete list.

## Status semantics

- `success`: at least one text unit, two sources and at least one evidence edge.
- `partial`: readable text but missing a source, edges or one required input.
- `failed`: no usable paragraph text.

A partial or failed result must not pretend to be complete. Include a reason in
`uncertainty` and `qa.warnings`.

## Per-node minimum

```text
id, label, type, scope, source_id, canonical_label, concept_id,
aliases, mentions, confidence, flags
```

## Per-edge minimum

```text
id, subject, predicate, object, source_id, paragraph_id, quote,
char_start, char_end, conditions, polarity, direction,
evidence_strength, confidence, flags
```

Every edge quote must be a substring of the paragraph at the supplied offsets.
Every occurrence node must have at least one mention with a source and a quote.
Metadata-authored nodes/edges use `paragraph_id: metadata:source`.

## Query minimum

```text
query_id, question, answer, executed, subgraph, evidence, unresolved
```

At least three queries are returned. `executed` must be true only if the graph
was actually traversed.

## Artifacts

The following are written beside `result.json`:

- `graph.json`: nodes/edges/stats;
- `graph.jsonld`: JSON-LD `@graph`;
- `queries.json`: query results;
- `evidence.jsonl`: one evidence object per line;
- `entities.csv`, `relations.csv`: review tables;
- `notes.md`, `kg.md`: human-readable summaries;
- `run.log`: status and counts.

## Contract resolution

`_contract_resolution` records how the input fields were found:

- `case_id`: from `case.json` or inferred from the folder;
- `records`: recursive JSON/JATS/text loader;
- `paragraph_id`: preserved, never replaced with a PDF page;
- `output`: the exported file set.

A missing field is reported, not filled from another paper or from world
knowledge.
