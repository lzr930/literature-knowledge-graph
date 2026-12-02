import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from corpus import load_corpus, _split_text  # noqa: E402
from kg import KnowledgeGraph  # noqa: E402


class KnowledgeGraphTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.units, cls.sources, cls.case, cls.case_id = load_corpus(ROOT / "examples" / "sample_case")
        cls.result = KnowledgeGraph(cls.units, cls.sources, cls.case, cls.case_id).build()
        cls.units_by_key = {(u.source_id, u.paragraph_id): u for u in cls.units}
        cls.nodes = {n["id"]: n for n in cls.result["entities"]}
        cls.labels = {n["id"]: n["label"] for n in cls.result["entities"]}

    def test_two_real_sources_and_paragraph_ids(self):
        self.assertEqual(self.result["status"], "success")
        self.assertEqual(len(self.sources), 2)
        self.assertGreaterEqual(len(self.units), 8)
        self.assertEqual(self.sources[0]["doi"], "10.5555/kg.demo.a")
        self.assertEqual(self.sources[1]["doi"], "10.5555/kg.demo.b")
        self.assertTrue(all(u.paragraph_id for u in self.units))
        self.assertTrue(all(u.page is None for u in self.units))

    def test_entities_are_real_surfaces(self):
        expected = {"GraphAlign", "MatKG-Bench", "BatteryKG", "Hits@1", "LiB-21700", "GraphAlign-B"}
        labels = {n["label"] for n in self.result["entities"] if n["scope"] == "occurrence"}
        for label in expected:
            self.assertIn(label, labels)
        for n in self.result["entities"]:
            if n["scope"] != "occurrence":
                continue
            for m in n["mentions"]:
                if m["evidence_type"] == "metadata" or m["paragraph_id"] == "metadata:source":
                    continue
                unit = self.units_by_key[(m["source_id"], m["paragraph_id"])]
                self.assertIn(m["quote"], unit.text, f"{n['label']} quote not in {unit.paragraph_id}")

    def test_edges_have_exact_quotes_and_paragraph_ids(self):
        self.assertGreaterEqual(len(self.result["relations"]), 10)
        for e in self.result["relations"]:
            if e["evidence_strength"] == "metadata" or e["paragraph_id"] == "metadata:source":
                continue
            unit = self.units_by_key[(e["source_id"], e["paragraph_id"])]
            self.assertIn(e["quote"], unit.text, e["id"])
            self.assertEqual(e["quote"], unit.text[e["char_start"]:e["char_end"]])

    def test_expected_relations(self):
        triples = {(self.labels[e["subject"]], e["predicate"], self.labels[e["object"]]) for e in self.result["relations"]}
        self.assertIn(("GraphAlign", "USES", "graph attention network"), triples)
        self.assertIn(("GraphAlign-A", "ACHIEVES", "Hits@1"), triples)
        self.assertIn(("GraphAlign", "EVALUATED_ON", "BatteryKG"), triples)
        negatives = [e for e in self.result["relations"] if e["predicate"] == "OUTPERFORMS" and e["polarity"] == "negative"]
        self.assertTrue(negatives)
        self.assertTrue(any(self.labels[e["subject"]] == "GraphAlign-B" for e in negatives))

    def test_cross_paper_alignment_is_conservative(self):
        decisions = {(a["decision"], a["type"], tuple(a["labels"])) for a in self.result["alignment"]}
        self.assertIn(("merge_concept_only", "METHOD", ("GraphAlign",)), decisions)
        self.assertTrue(any(d[0] == "keep_separate" and d[1] == "METHOD" and "GraphAlign-B" in d[2] for d in decisions))
        self.assertTrue(any(d[0] == "keep_separate" and "GraphAlign-A" in d[2] for d in decisions))
        # GraphAlign and GraphAlign-B are never one merged occurrence.
        graph_instances = [n for n in self.result["entities"] if n["scope"] == "occurrence" and n["label"] in {"GraphAlign", "GraphAlign-B"}]
        self.assertGreaterEqual(len(graph_instances), 2)

    def test_queries(self):
        self.assertGreaterEqual(len(self.result["queries"]), 3)
        for q in self.result["queries"]:
            self.assertTrue(q["executed"])
            self.assertIn("subgraph", q)
            self.assertIn("evidence", q)
            self.assertIn("unresolved", q)

    def test_jsonld(self):
        self.assertIn("@context", self.result["jsonld"])
        self.assertGreaterEqual(len(self.result["jsonld"]["@graph"]), len(self.result["entities"]))

    def test_plain_text_fallback(self):
        parts = _split_text("# Results\n\nA method uses a dataset on a benchmark.\n\nA second paragraph reports a value of 0.5.")
        self.assertGreaterEqual(len(parts), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
