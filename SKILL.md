---
name: literature-knowledge-graph
description: Build an evidence-bound literature knowledge graph from a case folder containing one or more papers. Use when asked to extract entities and relations, align aliases across papers, bind every node and edge to a paragraph_id and exact quote, export JSON/JSON-LD/JSONL, and answer real graph queries. Also use for incremental corpus updates and cross-paper comparison.
---

# Literature knowledge graph

Build a small, inspectable graph over a batch of papers. The Skill is designed for
the “文献知识图谱构建” reading task, where the important properties are precision,
evidence traceability and conservative cross-paper alignment — not graph size.

## When to use

Use this Skill when the task asks for any of:

- entities and relations extracted from papers;
- alias/acronym normalization or cross-paper entity alignment;
- evidence-bound nodes/edges with paragraph and quote positions;
- graph export plus at least three executable queries;
- adding a new paper without renumbering or merging prior nodes;
- detecting conflicting, non-comparable or unreported results.

Do not use it to invent a literature review or to fill missing numerical results.

## Inputs

The evaluator supplies a case folder. Read the actual files; do not infer content
from the filenames.

```text
/input/
  case.json                 # case_id, task, optional queries
  task.md                   # human-readable task
  corpus-manifest.json      # DOIs, authors, licenses, file mapping
  primary-material.json     # first paper (JSON or JATS-derived records)
  secondary-material.json   # additional paper
  secondary-publisher.xml   # optional original JATS
```

The loader accepts:

- JSON/JSONL paragraph records (`paragraph_id`, `text`, `source_id`, section fields);
- JATS/XML (`<p id="...">`, article DOI/title/contrib metadata);
- plain text or Markdown (paragraph ids generated from the filename);
- PDF fallback when PyMuPDF is installed (marked `page_kind: pdf_page`).

A root-level DOI/title/authors belongs only to the first/primary source. A second
paper’s metadata is never copied from it.

## Run

```bash
python scripts/build_kg.py --input /input --work /app/work --output /app/output
```

Outputs:

```text
/app/output/result.json       # canonical result and contract fields
/app/output/graph.json        # nodes + edges
/app/output/graph.jsonld      # JSON-LD export
/app/output/queries.json      # executed queries and subgraphs
/app/output/evidence.jsonl    # one edge evidence record per line
/app/output/entities.csv      # review table
/app/output/relations.csv     # review table
/app/output/notes.md          # human-readable notes and limits
/app/output/kg.md             # readable graph summary
```

The entrypoint is deterministic and does not require network access. The optional
`src/run_skill.py` wrapper is for harnesses that expect a stable module entrypoint.

## Method in one page

1. **Load** every text unit, preserving `source_id`, `paragraph_id`, section and
   the original `text`. Do not replace paragraph ids with page numbers.
2. **Extract** candidate entities only when a surface string occurs in the
   paragraph or in supplied metadata. Types: `RESEARCHER`, `METHOD`, `MODEL`,
   `MATERIAL`, `DATASET`, `TASK`, `METRIC`, `VALUE`, `BASELINE`, `FINDING`,
   `PAPER`, `CONCEPT`.
3. **Create edges** only inside a sentence with both endpoints and an explicit
   cue. Store predicate, direction, conditions, polarity, evidence strength,
   `paragraph_id`, character offsets and an exact quote.
4. **Align conservatively**:
   - explicit acronym/definition → same concept, high confidence;
   - identical label across papers → concept-level link only; experimental
     occurrences remain separate;
   - same acronym with different expansions → conflict, never merged;
   - version/ablation suffixes (`-A`, `-B`) → separate instances;
   - same generic material/method term → candidate, not an instance merge.
5. **Query** the graph. Defaults cover method/dataset use, metric results,
   alias/merge decisions, and conflicts/non-comparability. Use `case.json`
   queries when supplied and always return at least three executed queries.
6. **Report boundaries**: missing metadata, unparsed files, absent relations,
   low-confidence alignment and non-comparable results stay explicit.

## Evidence policy

- `paragraph_id` is the organization-provided JATS/JSON paragraph id.
- Do not claim a PDF page for a JATS paragraph. `page` is `null` unless the input
  really was a PDF; `page_kind` says which case applies.
- Every occurrence node has at least one mention with `source_id`,
  `paragraph_id` and `quote`.
- Every relation edge has an exact sentence quote. Derived concept links are not
  emitted as evidence edges; they live in `alignment` and `concept_id`.
- Metadata-authored edges use `paragraph_id: metadata:source` and
  `evidence_strength: metadata`.

## Query examples

```text
Which methods are used, and on which datasets are they evaluated?
What metrics and results are reported for the main method?
Which aliases were merged across papers, and which same-name candidates were deliberately not merged?
Are there conflicting or non-comparable results across the two papers?
```

Each result contains `answer`, `subgraph`, `evidence` and `unresolved`.

## Limits and failure handling

- Rule-based extraction favours precision over recall; implicit claims are not
  guessed.
- If the input has no paragraph text, the Skill returns `status: failed` with
  `NO_TEXT_UNITS`; it does not fabricate a graph.
- If only one source is present, cross-paper alignment is marked partial.
- If a PDF is supplied without a text layer and OCR is unavailable, report the
  limitation rather than inventing paragraphs.
- This Skill does not provide a pre-built answer for the three official cases.
  The example files are demos and are marked `example_only: true`.
