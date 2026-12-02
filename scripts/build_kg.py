#!/usr/bin/env python3
"""CLI entrypoint for the literature knowledge-graph Skill."""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from corpus import load_corpus  # noqa: E402
from kg import KnowledgeGraph  # noqa: E402


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build an evidence-bound literature knowledge graph.")
    ap.add_argument("--input", required=True, help="input directory containing case.json/task.md/materials")
    ap.add_argument("--output", default="output", help="output directory")
    ap.add_argument("--work", default=None, help="working directory (optional)")
    args = ap.parse_args()

    started = time.time()
    inp = Path(args.input)
    out = Path(args.output)
    work = Path(args.work) if args.work else out / "work"
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    units, sources, case, case_id = load_corpus(inp)
    write_json(work / "corpus.json", {"case_id": case_id, "units": [u.as_dict() for u in units], "sources": sources})
    kg = KnowledgeGraph(units, sources, case, case_id)
    result = kg.build()
    result["example_only"] = bool(case.get("example_only", False))
    result["_run"]["elapsed_seconds"] = round(time.time() - started, 3)
    result["_run"]["input"] = str(inp)
    result["_run"]["artifacts"] = {
        "result": "result.json", "graph": "graph.json", "jsonld": "graph.jsonld",
        "queries": "queries.json", "evidence": "evidence.jsonl", "notes": "notes.md",
    }
    if not units:
        result["status"] = "failed"
        result["uncertainty"] = [{"code": "NO_TEXT_UNITS", "severity": "high", "message": "No paragraph records were found in the input; check case.json/material files."}]
    elif len(sources) < 2:
        result["status"] = "partial"
        result["uncertainty"].append({"code": "SINGLE_SOURCE", "severity": "medium", "message": "Only one source was detected; cross-paper alignment and comparison are not available."})

    write_json(out / "result.json", result)
    write_json(out / "graph.json", {"case_id": case_id, "sources": sources, **result["graph"]})
    write_json(out / "graph.jsonld", result["jsonld"])
    write_json(out / "queries.json", {"case_id": case_id, "queries": result["queries"]})
    write_json(out / "corpus.json", {"case_id": case_id, "units": [u.as_dict() for u in units], "sources": sources})
    with (out / "evidence.jsonl").open("w", encoding="utf-8") as fh:
        for ev in result["evidence"]:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    (out / "notes.md").write_text(result["notes"], encoding="utf-8")
    (out / "kg.md").write_text(result["kg_markdown"], encoding="utf-8")
    with (out / "entities.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "label", "type", "scope", "source_id", "concept_id", "mentions"])
        for n in result["entities"]:
            w.writerow([n["id"], n["label"], n["type"], n["scope"], n.get("source_id"), n.get("concept_id"), len(n["mentions"])])
    with (out / "relations.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "subject", "predicate", "object", "source_id", "paragraph_id", "quote", "polarity"])
        for e in result["relations"]:
            w.writerow([e["id"], e["subject"], e["predicate"], e["object"], e["source_id"], e["paragraph_id"], e["quote"], e["polarity"]])
    (out / "run.log").write_text(
        "\n".join([
            f"case_id={case_id}", f"status={result['status']}", f"units={len(units)}", f"sources={len(sources)}",
            f"nodes={result['graph']['stats']['nodes']}", f"edges={result['graph']['stats']['edges']}",
            f"evidence_coverage={result['graph']['stats']['evidence_coverage']}",
            f"elapsed_seconds={result['_run']['elapsed_seconds']}",
        ]) + "\n", encoding="utf-8")

    print(json.dumps({
        "case_id": case_id, "status": result["status"], "units": len(units), "sources": len(sources),
        "nodes": result["graph"]["stats"]["nodes"], "edges": result["graph"]["stats"]["edges"],
        "queries": len(result["queries"]), "output": str(out),
    }, ensure_ascii=False))
    return 0 if result["status"] in {"success", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
