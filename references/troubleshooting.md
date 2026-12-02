# Troubleshooting

## `status: failed`, `NO_TEXT_UNITS`

The loader found no paragraph records with text. Check:

- `case.json` `corpus` paths point to real files;
- JSON records use `paragraph_id`/`text` or `content`;
- JATS uses `<p>` elements with text;
- PDFs have a text layer, or PyMuPDF is installed.

Do not fabricate paragraphs from a filename.

## `status: partial`

Common causes:

- only one source was detected;
- no relation cue was found;
- only author metadata was available;
- the PDF fallback produced no text.

The run still writes a valid result and identifies the limitation in
`uncertainty` and `qa.warnings`.

## Empty `graph.edges`

The extractor only emits an edge when a sentence contains both endpoints and an
explicit cue. Check `work/corpus.json` to confirm paragraph text, then search for
verbs such as `uses`, `evaluated on`, `achieves`, `outperforms`, `reports`.
A graph with entities but no edges is a valid partial result; do not invent
relations to fill it.

## Wrong or over-long entity label

Rule-based extraction is conservative but can over-capture a sentence fragment.
Inspect `mentions[].quote`; remove or rename the label only with a recorded
justification in `uncertainty` or `characterization`. Never silently rewrite the
paper quote.

## Same name, different paper

Read `alignment`. `merge_concept_only` means concept-level identity, not an
experimental merge. `keep_separate` is intentional for version suffixes and
different acronym expansions. Do not force every alias into one node.

## Page numbers

For JSON/JATS input, `page` is intentionally `null`; use `paragraph_id`. If a PDF
was actually parsed, `page_kind` is `pdf_page` and `page` is the PDF page. Never
label a JATS paragraph with a made-up page number.

## `result.json` is not valid JSON

Run with `--work` and `--output` on a writable path. The writer uses UTF-8 and
`json.dumps`; a disk/permission error usually surfaces in `run.log`. Re-run, do
not hand-edit the result to hide the error.

## Submission checks

- `GITHUB_URL.txt` first line is a public repository URL;
- the repository contains `SKILL.md`, `scripts/build_kg.py`, a `Dockerfile`,
  `requirements.txt`, an example input and an example output;
- example outputs say `example_only: true`;
- the bundle contains no official case answers or hidden test outputs.
