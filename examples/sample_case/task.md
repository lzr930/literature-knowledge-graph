# Task: literature knowledge graph

Build one evidence-bound graph over both supplied papers.

Requirements:

1. Extract real researchers, methods, materials, datasets, tasks, metrics and findings. Every label must occur in a paragraph or in the supplied paper metadata.
2. Create only relations supported by a sentence. Preserve relation direction, conditions, polarity and evidence strength.
3. Use the supplied `paragraph_id` and an exact quote for every node mention and every edge. Do not invent PDF page numbers.
4. Align aliases conservatively. Record merged concepts, rejected candidates, and same-name instances that must remain separate.
5. Execute at least three real queries and return their subgraphs plus evidence.
6. Mark unreported, uncertain and conflicting material explicitly.

This is a **demo example**, not a formal evaluation case.
