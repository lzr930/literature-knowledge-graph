# Graph schema

## Node

| field | meaning |
|---|---|
| `id` | stable occurrence or concept id |
| `label` | exact surface/canonical label |
| `canonical_label` | normalized display label |
| `type` | `PAPER`, `RESEARCHER`, `METHOD`, `MODEL`, `MATERIAL`, `DATASET`, `TASK`, `METRIC`, `VALUE`, `BASELINE`, `FINDING`, `CONCEPT` |
| `scope` | `occurrence` (paper-specific) or `concept` (cross-paper identity) |
| `source_id` | source for an occurrence; null for a concept |
| `concept_id` | concept node shared by occurrences |
| `aliases` | explicit acronyms/alternate surfaces |
| `mentions` | evidence list, see below |
| `confidence` | 0–1 heuristic confidence |
| `flags` | review flags |

### Mention

```json
{
  "source_id": "src-a",
  "paragraph_id": "A-p01",
  "section_id": "A-abs",
  "section_title": "Abstract",
  "quote": "GraphAlign uses a graph attention network (GAT)",
  "surface": "GraphAlign",
  "char_start": 10,
  "char_end": 20,
  "page": null,
  "page_kind": "jats_paragraph_id",
  "evidence_type": "text"
}
```

`quote` must be a substring of the paragraph text at `char_start:char_end`.
Metadata edges use `paragraph_id: "metadata:source"` and
`evidence_strength: "metadata"`.

## Edge

| field | meaning |
|---|---|
| `subject`, `object` | node ids |
| `predicate` | one of `relation_vocabulary` |
| `source_id`, `paragraph_id` | provenance |
| `quote` | exact sentence containing both endpoints and the cue |
| `char_start`, `char_end` | offsets in the paragraph |
| `conditions` | dataset/material/task/condition phrases |
| `polarity` | `positive` / `negative` |
| `direction` | `subject_to_object` |
| `evidence_strength` | `direct`, `secondary`, `metadata` |
| `confidence` | 0–1 heuristic confidence |

## Relation vocabulary

`USES`, `EVALUATED_ON`, `TRAINED_ON`, `OUTPERFORMS`, `UNDERPERFORMS`,
`COMPARES_WITH`, `ACHIEVES`, `HAS_VALUE`, `REPORTS`, `SUPPORTS`, `CONTRADICTS`,
`ALIAS_OF`, `SAME_CONCEPT`, `INSTANCE_OF`, `AUTHORED_BY`, `NOT_COMPARABLE`.

Only `USES`, `EVALUATED_ON`, `TRAINED_ON`, `OUTPERFORMS`, `UNDERPERFORMS`,
`ACHIEVES`, `HAS_VALUE`, `REPORTS`, `SUPPORTS`, `CONTRADICTS`, `NOT_COMPARABLE`
and `AUTHORED_BY` are emitted as evidence edges in the current implementation.
`SAME_CONCEPT` and `INSTANCE_OF` are represented by `concept_id` and
`alignment`, avoiding false evidence claims.

## Alignment decision

```json
{
  "candidate_id": "align:method:...",
  "type": "METHOD",
  "labels": ["GraphAlign", "GraphAlign"],
  "concept_ids": ["concept:method:..."],
  "instance_nodes": ["ent:method:src-a:...", "ent:method:src-b:..."],
  "source_ids": ["src-a", "src-b"],
  "decision": "merge_concept_only",
  "basis": "identical canonical label across independent papers; occurrence instances remain separate",
  "reason": "same term, but papers may use different samples, datasets, implementations or conditions",
  "evidence": []
}
```

`decision` is one of `merge_alias`, `merge_concept_only`, `keep_separate`.
