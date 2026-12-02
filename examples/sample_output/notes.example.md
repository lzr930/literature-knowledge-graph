# EXAMPLE ONLY — synthetic two-paper demo, not an official case

# Notes — kg-demo-002

## What was built
30 paper-specific entities and 26 evidence-bound edges over 2 papers.

## Conservative choices
- Cross-paper identical labels create concept-level links only; experimental instances remain separate.
- A relation is emitted only when a sentence contains both endpoints and an explicit cue.
- paragraph_id is preserved; page is null for JATS/JSON text and marked pdf_page only for a real PDF fallback.

## Limits
- Rule-based extraction favors precision over recall; implicit relations are marked absent rather than guessed.
- Unreported quantities and source conflicts are kept in uncertainty/conflicts, not synthesized.
