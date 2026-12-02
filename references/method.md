# Method and design notes

## Pipeline

1. **Input discovery.** Recursively read all JSON/JSONL/XML/TXT/MD/PDF files
   except `case.json`, `task.md` and `corpus-manifest.json`. The manifest supplies
   DOI, authors, title, license and file mapping.
2. **Paragraph recovery.** Recursively walk dictionaries, carrying `source_id`
   and section context. A text node is accepted when it has a text field and a
   paragraph id (or a generated id in plain text/PDF fallback). Preserve the
   organization-provided id.
3. **Entity detection.** Acronym definitions, explicit named-method patterns,
   dataset/material patterns, baselines, metrics and supplied author metadata.
   A label must be an exact surface in the paragraph or metadata.
4. **Relation extraction.** Sentence-level cue patterns. The subject is chosen
   from the clause before the cue and the object after it; result predicates
   prefer the first method in the clause to avoid grabbing a method mentioned
   later in the same sentence.
5. **Evidence binding.** For every occurrence and edge, store source, paragraph,
   section, character offsets and the exact sentence/surface. Reject an edge if
   its endpoints or quote are missing.
6. **Alignment.** Explicit acronym/definition pairs are aliases. Identical
   labels across sources share a concept but keep separate occurrence nodes.
   Version/ablation suffixes and different acronym expansions are explicitly
   kept separate.
7. **Queries.** Parse the query intent and run it against the graph. Defaults
   cover usage/dataset, metrics, alignment and conflicts. Return a subgraph,
   evidence and unresolved items.
8. **QA.** Report source metadata completeness, quote coverage, occurrence
   coverage, query count, warnings and status.

## Why precision over recall

A literature graph that invents an edge is worse than one that omits it. The
extractor does not use a language model at runtime and does not infer from
co-occurrence. If no explicit cue and no two endpoints are present, no edge is
emitted. This makes the result auditable and repeatable.

## Cross-paper rule

The dangerous case is not “different spellings of one concept” but “same
spelling, different experiment”. Therefore:

- concept nodes can be shared across papers;
- occurrence nodes are always source-specific;
- `merge_concept_only` records the shared concept;
- `keep_separate` records versioned instances, different acronym expansions,
  and terms whose samples/conditions cannot be shown identical.

## Incremental update

A new paper can be added by placing it in the input folder and re-running. The
current implementation is deterministic but rebuilds ids from source + label.
For a stable production index, retain the previous result and use the
`concept_id` values to merge; do not reuse an occurrence id for a new paper.

## Evidence limits

- JATS/JSON paragraph ids are not PDF pages. `page` stays null.
- A PDF fallback uses real PDF page numbers and marks `page_kind: pdf_page`.
- A claim attributed to prior work is marked `secondary`; it is not treated as a
  direct experimental result of the current paper.
- Missing numerical values, missing source metadata and contradictory results
  remain in `uncertainty`, `conflicts` or `qa.warnings`.
