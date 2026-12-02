# Query cookbook

Every query returns `answer`, `subgraph`, `evidence`, `unresolved` and
`executed: true`. At least three queries are always returned.

## 1. Method use and evaluation

```text
Which methods are used, and on which datasets are they evaluated?
```

Returns `USES`, `EVALUATED_ON`, `TRAINED_ON`, `OUTPERFORMS` and
`UNDERPERFORMS` edges plus incident nodes.

## 2. Metric results

```text
What metrics and results are reported for <method>?
```

Returns `ACHIEVES`, `HAS_VALUE` and `REPORTS` edges. Values remain attached to
the metric and paper that reported them; they are never averaged across papers.

## 3. Alias and merge decisions

```text
Which aliases were merged across papers, and which same-name candidates were deliberately not merged?
```

Returns `alignment.merged` and `alignment.kept_separate`, including the basis
and source-specific instance nodes.

## 4. Conflicts and non-comparability

```text
Are there conflicting or non-comparable results across the two papers?
```

Returns negative-polarity `OUTPERFORMS`/`UNDERPERFORMS`, `CONTRADICTS` and
`NOT_COMPARABLE` edges. A lower F1 on a different dataset is not treated as a
contradiction; it is marked non-comparable.

## 5. Named entity lookup

```text
What do you know about <entity label>?
```

If the normalized question contains an occurrence label, returns the entity’s
mentions and incident edges.

## 6. Incremental update check

After adding a paper:

1. keep prior `concept_id` values;
2. create new occurrence ids with the new `source_id`;
3. inspect `alignment` for `keep_separate` decisions before merging;
4. check `qa.sources_missing_doi` and `uncertainty` for incomplete metadata.

## Query failure

If no relation matches, return `executed: true` with an empty subgraph and an
`unresolved` item naming the missing relation type. Do not invent a result.
