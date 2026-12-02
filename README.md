# Literature Knowledge Graph Skill

An evidence-bound, deterministic workflow for turning a small batch of papers
into a queryable knowledge graph. It was built for the Bohrium “阅读15｜文献知识图谱构建”
challenge, but the interface is generic.

## What it does

- loads JSON, JATS/XML, text/Markdown and PDF (optional PyMuPDF) paper records;
- extracts researchers, methods, materials, datasets, tasks, metrics, values,
  baselines, findings and paper records;
- emits only sentence-supported relations, with `source_id`, `paragraph_id`,
  character offsets and an exact quote;
- aligns acronyms and cross-paper labels conservatively, preserving separate
  experimental instances and conflicts;
- exports `result.json`, `graph.json`, `graph.jsonld`, `queries.json`,
  `evidence.jsonl`, CSV review tables and Markdown notes;
- executes at least three real queries from `case.json` or built-in templates.

## Install

```bash
python -m pip install -r requirements.txt
```

`pymupdf` is only needed for the PDF fallback. `pdfplumber`/`pypdf` are used by
the bundled `scripts/pdfdoc` fallback parser.

## Run

```bash
python scripts/build_kg.py \
  --input examples/sample_case \
  --work examples/_work \
  --output examples/_out

cat examples/_out/result.json
```

The official harness installs the Skill under `/skills/weekly-skill` and calls:

```bash
python scripts/build_kg.py --input /input --work /app/work --output /app/output
```

`src/run_skill.py` is a thin wrapper that imports the same entrypoint.

## Output contract

`result.json` always contains:

```text
case_id, status, task, paper, sources, graph{nodes,edges,stats},
entities, relations, alignment, queries, evidence, conflicts,
qa, uncertainty, relation_vocabulary, kg_markdown, notes, jsonld,
_contract_resolution, _run
```

Each occurrence node carries `id`, `label`, `type`, `source_id`, `concept_id`,
`aliases`, `mentions[]{source_id,paragraph_id,quote,char_start,char_end}` and
`confidence`. Each relation carries subject, predicate, object, source,
paragraph, exact quote, conditions, polarity, evidence strength and confidence.

`page` is `null` for JATS/JSON paragraph records. `page_kind` distinguishes
`jats_paragraph_id` from a real `pdf_page` fallback. No PDF page is invented.

## Example

`examples/sample_case` is a **synthetic two-paper demo** with DOIs
`10.5555/kg.demo.a` and `10.5555/kg.demo.b`. It is not an official case.

`examples/sample_output` contains illustrative outputs. Every example result has
`example_only: true`; it must not be submitted as a formal case answer.

## Design choices

- **Precision over recall.** A missing edge is preferable to a relation inferred
  from co-occurrence or world knowledge.
- **Concept vs instance.** A cross-paper same-name term links concepts, but the
  paper-specific nodes remain separate because samples, datasets, metrics and
  implementations may differ.
- **Evidence first.** `alignment` records merge/keep-separate decisions; `qa`
  reports coverage; `uncertainty` reports missing or ambiguous inputs.
- **No hidden answers.** The repository contains no official case outputs or
  whiteboard answers.

## Tests

```bash
python tests/test_kg.py -v
```

The test suite checks exact-quote fidelity, paragraph ids, relation direction,
negative polarity, conservative alignment, query execution and the JSON-LD
export. It uses the demo corpus only.

## License

MIT. See `LICENSE`.
