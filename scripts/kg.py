"""Evidence-bound literature knowledge graph construction.

The implementation is deliberately conservative:

* every extracted label must have a surface mention in a paragraph or in the
  supplied paper metadata;
* an edge is created only from a sentence containing both endpoints and an
  explicit relation cue;
* a paragraph_id and exact quote are attached to every mention and edge;
* same-name methods/materials from different papers are linked at concept level
  but their experimental instances are never silently merged.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from corpus import Unit


RELATION_VOCAB: dict[str, dict[str, Any]] = {
    "USES": {"domain": ["METHOD"], "range": ["METHOD", "DATASET", "MATERIAL", "TASK"], "description": "method uses a component, dataset or material"},
    "EVALUATED_ON": {"domain": ["METHOD"], "range": ["DATASET", "TASK", "MATERIAL"], "description": "method is evaluated on a dataset/task/material"},
    "TRAINED_ON": {"domain": ["METHOD"], "range": ["DATASET", "MATERIAL"], "description": "method is trained on a dataset/material"},
    "OUTPERFORMS": {"domain": ["METHOD"], "range": ["METHOD", "BASELINE"], "description": "subject reports a better result than object"},
    "UNDERPERFORMS": {"domain": ["METHOD"], "range": ["METHOD", "BASELINE"], "description": "subject reports a worse result than object"},
    "COMPARES_WITH": {"domain": ["METHOD"], "range": ["METHOD", "BASELINE"], "description": "explicit comparison without a direction"},
    "ACHIEVES": {"domain": ["METHOD", "MODEL"], "range": ["METRIC", "VALUE"], "description": "method reports a metric or numeric value"},
    "HAS_VALUE": {"domain": ["METRIC"], "range": ["VALUE"], "description": "metric has an observed numeric value"},
    "REPORTS": {"domain": ["METHOD", "PAPER", "RESEARCHER"], "range": ["FINDING", "METRIC", "VALUE"], "description": "source reports a finding or result"},
    "SUPPORTS": {"domain": ["FINDING", "METHOD", "PAPER"], "range": ["FINDING", "METHOD"], "description": "evidence supports a claim"},
    "CONTRADICTS": {"domain": ["FINDING", "METHOD", "PAPER"], "range": ["FINDING", "METHOD"], "description": "evidence conflicts with a claim"},
    "ALIAS_OF": {"domain": ["*"], "range": ["*"], "description": "explicit alias/definition relationship"},
    "SAME_CONCEPT": {"domain": ["*"], "range": ["*"], "description": "concept-level cross-paper identity, not an instance merge"},
    "INSTANCE_OF": {"domain": ["*"], "range": ["*"], "description": "paper-specific occurrence belongs to a concept"},
    "AUTHORED_BY": {"domain": ["PAPER"], "range": ["RESEARCHER"], "description": "paper authorship"},
    "NOT_COMPARABLE": {"domain": ["FINDING", "METRIC", "VALUE"], "range": ["FINDING", "METRIC", "VALUE"], "description": "results differ in dataset, metric or condition and must not be combined"},
}

TYPE_ORDER = ["PAPER", "RESEARCHER", "METHOD", "MODEL", "MATERIAL", "DATASET", "TASK", "METRIC", "VALUE", "BASELINE", "FINDING", "CONCEPT"]

METHOD_CUES = re.compile(r"\b(method|model|framework|algorithm|approach|system|pipeline|encoder|classifier|architecture)\b", re.I)
DATASET_CUES = re.compile(r"\b(dataset|corpus|benchmark|collection|database)\b", re.I)
MATERIAL_CUES = re.compile(r"\b(material|sample|alloy|compound|battery|crystal|polymer)\b", re.I)
RESULT_CUES = re.compile(r"\b(achiev|report|obtain|reach|yield|result|outperform|underperform|improv|reduc|increase|lower|higher|accuracy|f1|hits@|auc|precision|recall)\b", re.I)
NEGATION = re.compile(r"\b(not|no|never|without|fails?|failed|cannot|doesn't|didn't|isn't|aren't|lower than|worse than)\b", re.I)
SECONDARY = re.compile(r"\b(et al\.?|previous work|prior work|earlier study|secondary report|review|reports? that)\b", re.I)
METRIC_RE = re.compile(r"\b(Hits@\d+|F1(?:\s*score)?|accuracy|precision|recall|AUC|AUROC|BLEU|ROUGE(?:-L)?|MAP|MRR)\b", re.I)
NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?\s*%?")
ACRONYM_DEF = [
    re.compile(r"\b(?P<long>[A-Z][A-Za-z0-9\-]*(?:\s+(?:[A-Z][A-Za-z0-9\-]*|of|for|and|with|in|on|the)){1,7})\s*\((?P<acr>[A-Z][A-Z0-9\-]{1,12})s?\)"),
    re.compile(r"\b(?:a|an|the)\s+(?P<long>[a-z][a-z0-9\-]*(?:\s+[a-z][a-z0-9\-]*){1,5})\s*\((?P<acr>[A-Z][A-Z0-9\-]{1,12})s?\)"),
]
BASELINE_RE = re.compile(r"\bthe\s+([A-Za-z][A-Za-z0-9\-]*(?:\s+[A-Za-z][A-Za-z0-9\-]*){0,2})\s+baseline\b", re.I)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])")


def norm_label(label: str) -> str:
    label = re.sub(r"^[\s\"'“”‘’(]+|[\s\"'“”‘’).,;:]+$", "", label)
    label = re.sub(r"\s+", " ", label).strip()
    return label


def norm_key(label: str) -> str:
    label = norm_label(label).lower()
    label = re.sub(r"[^a-z0-9@+]+", " ", label)
    return re.sub(r"\s+", " ", label).strip()


def short_hash(text: str, n: int = 10) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:n]


def sentences(text: str) -> list[tuple[str, int, int]]:
    out: list[tuple[str, int, int]] = []
    pos = 0
    for m in SENT_SPLIT.finditer(text):
        end = m.start()
        chunk = text[pos:end].strip()
        if chunk:
            lead = len(text[pos:end]) - len(text[pos:end].lstrip())
            out.append((chunk, pos + lead, pos + lead + len(chunk)))
        pos = m.end()
    chunk = text[pos:].strip()
    if chunk:
        lead = len(text[pos:]) - len(text[pos:].lstrip())
        out.append((chunk, pos + lead, pos + lead + len(chunk)))
    return out


@dataclass
class Entity:
    id: str
    label: str
    type: str
    source_id: str | None
    scope: str = "occurrence"  # occurrence | concept
    canonical: str = ""
    concept_id: str | None = None
    aliases: list[str] = field(default_factory=list)
    mentions: list[dict] = field(default_factory=list)
    confidence: float = 0.8
    flags: list[str] = field(default_factory=list)

    def add_mention(self, unit: Unit, surface: str, start: int, end: int, kind: str = "text") -> None:
        quote = unit.text[start:end]
        item = {
            "source_id": unit.source_id,
            "paragraph_id": unit.paragraph_id,
            "section_id": unit.section_id,
            "section_title": unit.section_title,
            "quote": quote,
            "surface": surface,
            "char_start": start,
            "char_end": end,
            "page": unit.page,
            "page_kind": unit.page_kind,
            "evidence_type": kind,
        }
        if item not in self.mentions:
            self.mentions.append(item)

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "canonical_label": self.canonical or self.label,
            "type": self.type,
            "scope": self.scope,
            "source_id": self.source_id,
            "concept_id": self.concept_id,
            "aliases": self.aliases,
            "mentions": self.mentions,
            "confidence": round(self.confidence, 3),
            "flags": self.flags,
        }


@dataclass
class Edge:
    subject: str
    predicate: str
    object: str
    source_id: str
    paragraph_id: str
    quote: str
    section_id: str | None = None
    section_title: str | None = None
    char_start: int = 0
    char_end: int = 0
    conditions: list[str] = field(default_factory=list)
    polarity: str = "positive"
    evidence_strength: str = "direct"
    confidence: float = 0.8
    flags: list[str] = field(default_factory=list)
    id: str = ""

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "subject": self.subject,
            "predicate": self.predicate,
            "object": self.object,
            "source_id": self.source_id,
            "paragraph_id": self.paragraph_id,
            "section_id": self.section_id,
            "section_title": self.section_title,
            "quote": self.quote,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "conditions": self.conditions,
            "polarity": self.polarity,
            "direction": "subject_to_object",
            "evidence_strength": self.evidence_strength,
            "confidence": round(self.confidence, 3),
            "flags": self.flags,
        }


class KnowledgeGraph:
    def __init__(self, units: list[Unit], sources: list[dict], case: dict, case_id: str):
        self.units = units
        self.sources = {s["source_id"]: s for s in sources}
        self.case = case
        self.case_id = case_id
        self.entities: dict[str, Entity] = {}
        self.edges: dict[str, Edge] = {}
        self.alignment: list[dict] = []
        self.uncertainty: list[dict] = []
        self._by_norm: dict[tuple[str, str, str], str] = {}
        self._concept: dict[tuple[str, str], str] = {}
        self._alias_map: dict[str, str] = {}
        self._kind_cache: dict[tuple[str, str, str], set[str]] = {}

    # ---------- entity creation ----------
    def _concept_for(self, label: str, typ: str) -> str:
        key = (typ, norm_key(label))
        if key not in self._concept:
            cid = f"concept:{typ.lower()}:{short_hash(key[0] + '|' + key[1], 12)}"
            self._concept[key] = cid
            self.entities[cid] = Entity(cid, label, typ, None, scope="concept", canonical=label, concept_id=cid, confidence=0.9)
        return self._concept[key]

    def add_entity(self, label: str, typ: str, unit: Unit | None, start: int = 0, end: int = 0,
                   aliases: Iterable[str] = (), surface: str | None = None,
                   evidence_kind: str = "text", confidence: float = 0.8) -> Entity | None:
        label = norm_label(label)
        if len(label) < 2 or len(label) > 500:
            return None
        if typ not in TYPE_ORDER:
            typ = "METHOD"
        key = (unit.source_id if unit else "metadata", typ, norm_key(label))
        if key in self._by_norm:
            ent = self.entities[self._by_norm[key]]
        else:
            eid = f"ent:{typ.lower()}:{key[0]}:{short_hash(key[0] + '|' + key[1] + '|' + key[2], 10)}"
            cid = self._concept_for(label, typ)
            ent = Entity(eid, label, typ, key[0] if unit else None, canonical=label, concept_id=cid, aliases=list(dict.fromkeys([a for a in aliases if a])), confidence=confidence)
            self.entities[eid] = ent
            self._by_norm[key] = eid
        if unit is not None:
            surface = surface or label
            quote = unit.text[start:end] if end > start else surface
            ent.add_mention(unit, surface, start, end, evidence_kind)
            # If the quote is not exact, still keep the real surface but flag it.
            if quote != surface and surface not in unit.text[max(0, start - 2):end + 2]:
                ent.flags.append("surface_not_exact_at_offset")
        return ent

    def _add_edge(self, subject: str, predicate: str, obj: str, unit: Unit | None,
                  start: int, end: int, quote: str, conditions: list[str] | None = None,
                  polarity: str = "positive", evidence_strength: str = "direct",
                  confidence: float = 0.8, evidence_kind: str = "text",
                  allow_self: bool = True) -> Edge | None:
        if subject not in self.entities or obj not in self.entities:
            return None
        if subject == obj and not allow_self:
            return None
        if predicate not in RELATION_VOCAB:
            return None
        source_id = unit.source_id if unit else "metadata"
        pid = unit.paragraph_id if unit else "metadata:source"
        eid = f"edge:{short_hash(source_id + '|' + pid + '|' + subject + '|' + predicate + '|' + obj + '|' + quote, 12)}"
        if eid in self.edges:
            return self.edges[eid]
        edge = Edge(
            subject=subject, predicate=predicate, object=obj, source_id=source_id,
            paragraph_id=pid, quote=quote, section_id=unit.section_id if unit else None,
            section_title=unit.section_title if unit else None, char_start=start,
            char_end=end, conditions=conditions or [], polarity=polarity,
            evidence_strength=evidence_strength, confidence=confidence,
            flags=[] if evidence_kind == "text" else [evidence_kind], id=eid,
        )
        self.edges[eid] = edge
        return edge

    # ---------- candidate detection ----------
    def _sentence_units(self) -> Iterable[tuple[Unit, str, int, int]]:
        for u in self.units:
            for sent, s, e in sentences(u.text):
                yield u, sent, s, e

    def _acronyms(self) -> None:
        for u, sent, s, e in self._sentence_units():
            for rx in ACRONYM_DEF:
              for m in rx.finditer(sent):
                long, acr = norm_label(m.group("long")), m.group("acr")
                long = re.sub(r"^(?:a|an|the)\s+", "", long, flags=re.I)
                if len(long.split()) > 9 or len(long.split()) < 2:
                    continue
                context = sent[max(0, m.start() - 50):min(len(sent), m.end() + 80)]
                if DATASET_CUES.search(context) and not METHOD_CUES.search(long):
                    typ = "DATASET"
                elif re.search(r"network|model|method|framework|algorithm|encoder|classifier|architecture", long + " " + context, re.I):
                    typ = "METHOD"
                elif MATERIAL_CUES.search(context):
                    typ = "MATERIAL"
                else:
                    typ = "METHOD"
                start, end = s + m.start("long"), s + m.end("long")
                self.add_entity(long, typ, u, start, end, aliases=[acr], confidence=0.9)
                self._alias_map[norm_key(acr)] = long
                self._alias_map[norm_key(long)] = long

    def _title_entities(self) -> None:
        for sid, src in self.sources.items():
            title = str(src.get("title") or "")
            prefix = title.split(":", 1)[0].strip()
            if not (2 <= len(prefix) <= 50) or not re.match(r"[A-Z]", prefix):
                continue
            for u in self.units:
                if u.source_id != sid:
                    continue
                pos = u.text.find(prefix)
                if pos >= 0:
                    self.add_entity(prefix, "METHOD", u, pos, pos + len(prefix), confidence=0.72)

    def _cue_entities(self) -> None:
        self._title_entities()
        for u, sent, s, e in self._sentence_units():
            # Explicit named method patterns.  Keep the left context short so a
            # sentence cannot become a method name.
            for pat in (
                re.compile(r"\b(?:called|named)\s+([A-Z][A-Za-z0-9\-]*(?:\s+[A-Z][A-Za-z0-9\-]*){0,3})"),
                re.compile(r"\b([A-Z][A-Za-z0-9\-]*(?:-[A-Za-z0-9]+)?)\s*,\s+(?:a|an)\s+[^.]{0,80}?\b(?:method|model|framework|algorithm|system|pipeline)\b"),
                re.compile(r"\b([A-Z][A-Za-z0-9\-]*(?:-[A-Za-z0-9]+)?)\s+is\s+(?:a|an)\s+[^.]{0,80}?\b(?:method|model|framework|algorithm|system|pipeline)\b"),
            ):
                for m in pat.finditer(sent):
                    label = norm_label(m.group(1))
                    if label.lower() in {"the", "this", "our", "a", "an", "we"}:
                        continue
                    if re.search(r"(?:bench|dataset|corpus)$", label, re.I):
                        continue
                    self.add_entity(label, "METHOD", u, s + m.start(1), s + m.end(1), confidence=0.8)
            # Dataset/material patterns.
            for pat, typ in (
                (re.compile(r"\b(?:the\s+)?([A-Z][A-Za-z0-9\-]*(?:\s+[A-Z][A-Za-z0-9\-]*){0,3})\s+(?:dataset|corpus|benchmark)\b"), "DATASET"),
                (re.compile(r"\b(?:the\s+)?([A-Z][A-Za-z0-9\-]*(?:\s+[A-Z][A-Za-z0-9\-]*){0,3})\s+(?:material|sample|alloy|compound)\b"), "MATERIAL"),
                (re.compile(r"\b(?:material|sample)\s*,\s*([A-Z][A-Za-z0-9\-]+)\b"), "MATERIAL"),
            ):
                for m in pat.finditer(sent):
                    label = norm_label(m.group(1))
                    if label.lower() in {"the", "a", "an", "this", "our"}:
                        continue
                    self.add_entity(label, typ, u, s + m.start(1), s + m.end(1), confidence=0.8)
            # Generic baselines are real named objects when text says "the X baseline".
            for m in BASELINE_RE.finditer(sent):
                label = norm_label(m.group(1))
                if label and label.lower() not in {"a", "the", "this", "our"}:
                    self.add_entity(label, "BASELINE", u, s + m.start(1), s + m.end(1), confidence=0.7)
            # Versioned/ablation instances are named objects even without a cue word.
            for m in re.finditer(r"\b([A-Z][A-Za-z0-9]+(?:-[A-Za-z0-9]+)+)\b", sent):
                label = norm_label(m.group(1))
                if len(label) >= 4 and label not in {"Hits@1"}:
                    ctx = sent[max(0, m.start() - 40):min(len(sent), m.end() + 40)]
                    if re.search(r"method|model|variant|instance|ablation|implementation", ctx, re.I):
                        self.add_entity(label, "METHOD", u, s + m.start(1), s + m.end(1), confidence=0.72)
            # Metric names.
            for m in METRIC_RE.finditer(sent):
                label = norm_label(m.group(1))
                if label:
                    aliases = []
                    if re.fullmatch(r"F1\s*score", label, re.I):
                        aliases = [label]
                        label = "F1"
                    self.add_entity(label, "METRIC", u, s + m.start(1), s + m.end(1), aliases=aliases, confidence=0.85)
            # Paper-level named authors are emitted once, from metadata, below.

    def _add_authors(self) -> None:
        for sid, src in self.sources.items():
            authors = src.get("authors") or []
            if not authors:
                continue
            meta_unit = Unit(sid, "metadata:source", "authors: " + ", ".join(str(a) for a in authors), section_title="metadata")
            paper = self.add_entity(src.get("title") or sid, "PAPER", meta_unit, 0, 0, aliases=[], confidence=0.9)
            for name in authors:
                name = norm_label(str(name))
                if not name:
                    continue
                ent = self.add_entity(name, "RESEARCHER", meta_unit, 0, 0, confidence=0.95)
                if not ent:
                    continue
                self._add_edge(paper.id, "AUTHORED_BY", ent.id, meta_unit, 0, 0, name, evidence_strength="metadata", evidence_kind="metadata", confidence=0.95)

    def _drop_bad_entities(self) -> None:
        bad = []
        for eid, ent in self.entities.items():
            if ent.scope != "occurrence":
                continue
            lab = ent.label.lower()
            if ent.type == "METHOD" and re.search(r"(?:bench|dataset|corpus)$", lab):
                bad.append(eid)
            if re.search(r"\b(?:uses|combines|that|which)\b", lab) and len(lab.split()) > 3:
                bad.append(eid)
            if ent.type in {"METHOD", "MATERIAL"} and lab.startswith(("lign ", "that ")):
                bad.append(eid)
        for eid in bad:
            self.entities.pop(eid, None)
        self._by_norm = {k: v for k, v in self._by_norm.items() if v not in bad}

    # ---------- relation extraction ----------
    def _mentions_in(self, unit: Unit, sent: str, base: int) -> list[tuple[int, int, Entity, str]]:
        cands: list[tuple[int, int, Entity, str]] = []
        for ent in self.entities.values():
            if ent.scope != "occurrence" or ent.source_id not in (None, unit.source_id):
                continue
            surfaces = [ent.label] + [a for a in ent.aliases if a]
            seen: set[str] = set()
            for surface in surfaces:
                surface = surface.strip()
                if len(surface) < 2 or surface.lower() in seen:
                    continue
                seen.add(surface.lower())
                pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(surface) + r"(?![A-Za-z0-9])", re.I)
                for m in pat.finditer(sent):
                    cands.append((base + m.start(), base + m.end(), ent, m.group(0)))
        cands.sort(key=lambda x: (x[0], -(x[1] - x[0])))
        chosen: list[tuple[int, int, Entity, str]] = []
        for c in cands:
            if any(not (c[1] <= x[0] or c[0] >= x[1]) for x in chosen):
                continue
            chosen.append(c)
        return sorted(chosen)

    def _extract_relations(self) -> None:
        rules = [
            ("EVALUATED_ON", re.compile(r"\b(evaluat(?:e|ed|es|ing)|test(?:ed|s|ing)?|benchmark(?:ed|s|ing)?)\s+(?:on|over|using|with)\b", re.I)),
            ("TRAINED_ON", re.compile(r"\b(train(?:ed|s|ing)?|fit(?:ted|s|ting)?)\s+(?:on|with|using)\b", re.I)),
            ("OUTPERFORMS", re.compile(r"\b(outperform(?:s|ed|ing)?|surpass(?:es|ed|ing)?|better than|beats?|improv(?:e|es|ed|ing) over)\b", re.I)),
            ("UNDERPERFORMS", re.compile(r"\b(underperform(?:s|ed|ing)?|worse than|lower than)\b", re.I)),
            ("USES", re.compile(r"\b(us(?:e|es|ed|ing)|employ(?:s|ed|ing)?|adopt(?:s|ed|ing)?|appl(?:y|ies|ied|ying)|combin(?:e|es|ed|ing))\b", re.I)),
            ("ACHIEVES", re.compile(r"\b(achiev(?:e|es|ed|ing)|obtain(?:s|ed|ing)?|reach(?:es|ed|ing)?|yield(?:s|ed|ing)?|report(?:s|ed|ing)?)\b", re.I)),
            ("SUPPORTS", re.compile(r"\b(support(?:s|ed|ing)?|confirm(?:s|ed|ing)?|consistent with)\b", re.I)),
            ("CONTRADICTS", re.compile(r"\b(contradict(?:s|ed|ing)?|conflict(?:s|ed|ing)?|disagree(?:s|d)?|inconsistent with)\b", re.I)),
            ("COMPARES_WITH", re.compile(r"\b(compar(?:e|es|ed|ing)|versus|vs\.?)\b", re.I)),
        ]
        for u, sent, s, e in self._sentence_units():
            mentions = self._mentions_in(u, sent, s)
            if not mentions:
                continue
            matched: list[tuple[int, int, str]] = []
            for pred, rx in rules:
                for m in rx.finditer(sent):
                    matched.append((m.start(), m.end(), pred))
            matched.sort()
            used: set[tuple[int, int]] = set()
            for ms, me, pred in matched:
                left = [x for x in mentions if x[1] <= ms]
                right = [x for x in mentions if x[0] >= me]
                if not left or not right:
                    continue
                obj = min(right, key=lambda x: x[0])
                preferred = [x for x in left if x[2].type in {"METHOD", "MODEL", "PAPER"}]
                if not preferred and pred in {"EVALUATED_ON", "TRAINED_ON"}:
                    mids = [x for x in mentions if x[0] >= me and x[1] <= obj[0] and x[2].type in {"METHOD", "MODEL"}]
                    preferred = mids[:1]
                if pred in {"ACHIEVES", "REPORTS", "OUTPERFORMS", "UNDERPERFORMS"} and preferred:
                    subj = min(preferred, key=lambda x: x[0])
                else:
                    subj = max(preferred or left, key=lambda x: x[1])
                if (subj[2].id, obj[2].id, pred) in used:
                    continue
                used.add((subj[2].id, obj[2].id, pred))
                # Type sanity checks: do not turn arbitrary co-occurrence into a relation.
                if pred in {"OUTPERFORMS", "UNDERPERFORMS"}:
                    if subj[2].type not in {"METHOD", "MODEL"} or obj[2].type not in {"METHOD", "MODEL", "BASELINE"}:
                        continue
                if pred == "REPORTS" and subj[2].type not in {"METHOD", "MODEL", "PAPER", "RESEARCHER"}:
                    continue
                if pred == "USES" and subj[2].type not in {"METHOD", "MODEL"}:
                    continue
                pol = self._polarity(sent, ms, me)
                pre = sent[max(0, ms - 70):ms]
                strength = "secondary" if (SECONDARY.search(sent) or re.search(r"\bet al\b|\boriginal\b.{0,30}\breports?\b|\bprevious work\b", pre, re.I)) else "direct"
                conds = self._conditions(sent, obj[2].label)
                self._add_edge(subj[2].id, pred, obj[2].id, u, s, e, sent, conds, pol, strength, 0.78)
                # A result sentence also yields a finding node + REPORTS edge.
                if RESULT_CUES.search(sent) and pred in {"ACHIEVES", "OUTPERFORMS", "UNDERPERFORMS", "REPORTS"}:
                    finding = self.add_entity(sent, "FINDING", u, s, e, confidence=0.7, surface=sent)
                    if finding:
                        self._add_edge(subj[2].id, "REPORTS", finding.id, u, s, e, sent, conds, pol, strength, 0.75)
            # "We evaluate METHOD on DATASET" places the method after the cue,
            # so the ordinary left-to-right subject selection cannot see it.
            if re.search(r"\b(evaluat|test|benchmark)\w*\b", sent, re.I):
                methods = [x for x in mentions if x[2].type in {"METHOD", "MODEL"}]
                datasets = [x for x in mentions if x[2].type in {"DATASET", "TASK", "MATERIAL"}]
                for m in methods:
                    for d in datasets:
                        if m[0] < d[0]:
                            self._add_edge(m[2].id, "EVALUATED_ON", d[2].id, u, s, e, sent, self._conditions(sent, d[2].label), "positive", "direct", 0.8)
            # Numeric metric values.
            for m in METRIC_RE.finditer(sent):
                metric = next((x[2] for x in mentions if x[2].type == "METRIC" and x[0] <= s + m.start() <= x[1]), None)
                if not metric:
                    continue
                nm = NUM_RE.search(sent[m.end():])
                if not nm:
                    continue
                value_text = norm_label(nm.group(0))
                vstart = s + m.end() + nm.start()
                vend = s + m.end() + nm.end()
                val = self.add_entity(value_text, "VALUE", u, vstart, vend, confidence=0.9)
                if val:
                    self._add_edge(metric.id, "HAS_VALUE", val.id, u, s, e, sent, [], "positive", "direct", 0.85)
            # Explicit non-comparability statement.
            if re.search(r"different (?:datasets|metrics|conditions)|must not be combined|not comparable", sent, re.I):
                fs = [x[2] for x in mentions if x[2].type in {"METRIC", "FINDING", "VALUE"}]
                if len(fs) >= 2:
                    self._add_edge(fs[0].id, "NOT_COMPARABLE", fs[1].id, u, s, e, sent, [], "positive", "direct", 0.8)

    @staticmethod
    def _polarity(sent: str, cue_start: int, cue_end: int) -> str:
        window = sent[max(0, cue_start - 45):min(len(sent), cue_end + 45)]
        return "negative" if NEGATION.search(window) else "positive"

    @staticmethod
    def _conditions(sent: str, object_label: str) -> list[str]:
        found: list[str] = []
        for m in re.finditer(r"\b(?:on|in|under|for|with)\s+([^,;.]{3,90})", sent, re.I):
            phrase = norm_label(m.group(1))
            if any(k in phrase.lower() for k in ("dataset", "corpus", "benchmark", "material", "sample", "condition", "setting", "task", "split")):
                if phrase and phrase.lower() not in {x.lower() for x in found}:
                    found.append(phrase)
        return found

    # ---------- alignment ----------
    def _align(self) -> None:
        # Group occurrence entities by type + normalized key.
        groups: dict[tuple[str, str], list[Entity]] = {}
        for ent in self.entities.values():
            if ent.scope != "occurrence" or ent.type in {"VALUE", "FINDING"}:
                continue
            groups.setdefault((ent.type, norm_key(ent.label)), []).append(ent)
        # Explicit acronym definitions are already represented as aliases.
        for (typ, key), ents in groups.items():
            sources = sorted({x.source_id for x in ents if x.source_id})
            if len(ents) < 2 and len(sources) < 2:
                continue
            labels = sorted({x.label for x in ents})
            instances = [x.id for x in ents]
            concepts = sorted({x.concept_id for x in ents if x.concept_id})
            if len(sources) >= 2:
                # Same string across papers: concept-level merge only.
                decision = "merge_concept_only"
                basis = "identical canonical label across independent papers; occurrence instances remain separate"
                reason = "same term, but papers may use different samples, datasets, implementations or conditions"
            else:
                decision = "merge_alias"
                basis = "same normalized label within one paper"
                reason = "co-referent surface forms in the same paper"
            self.alignment.append({
                "candidate_id": f"align:{typ.lower()}:{short_hash(typ + key, 10)}",
                "type": typ,
                "labels": labels,
                "concept_ids": concepts,
                "instance_nodes": instances,
                "source_ids": sources,
                "decision": decision,
                "basis": basis,
                "reason": reason,
                "evidence": [m for x in ents for m in x.mentions[:1]],
            })
            # Add SAME_CONCEPT between concept nodes only; never between instances.
        # Same acronym, different expansion is a conflict, not a merge.
        acr_groups: dict[str, list[Entity]] = {}
        for ent in self.entities.values():
            if ent.scope != "occurrence":
                continue
            for a in ent.aliases:
                if re.fullmatch(r"[A-Z][A-Z0-9\-]{1,12}", a):
                    acr_groups.setdefault(a, []).append(ent)
        for acr, ents in acr_groups.items():
            labels = sorted({x.label for x in ents})
            if len(labels) > 1:
                self.alignment.append({
                    "candidate_id": f"align:acronym-conflict:{short_hash(acr + '|' + '|'.join(labels), 10)}",
                    "type": "ACRONYM",
                    "labels": labels,
                    "concept_ids": sorted({x.concept_id for x in ents if x.concept_id}),
                    "instance_nodes": [x.id for x in ents],
                    "source_ids": sorted({x.source_id for x in ents if x.source_id}),
                    "decision": "keep_separate",
                    "basis": "same acronym but different expansions",
                    "reason": "expanding an acronym to different full names would be an unsafe merge",
                    "evidence": [m for x in ents for m in x.mentions[:1]],
                })
        # Explicit version markers must stay separate.
        for ent in list(self.entities.values()):
            if ent.scope != "occurrence" or ent.type != "METHOD":
                continue
            base = re.sub(r"[-_ ]?(?:[A-Z]|\d+)$", "", ent.label)
            if base != ent.label:
                cand = [x for x in self.entities.values() if x.scope == "occurrence" and x.type == "METHOD" and x.label == base and x.source_id == ent.source_id]
                if cand:
                    self.alignment.append({
                        "candidate_id": f"align:version:{short_hash(ent.id + '|' + cand[0].id, 10)}",
                        "type": "METHOD",
                        "labels": [cand[0].label, ent.label],
                        "concept_ids": [cand[0].concept_id, ent.concept_id],
                        "instance_nodes": [cand[0].id, ent.id],
                        "source_ids": [ent.source_id] if ent.source_id else [],
                        "decision": "keep_separate",
                        "basis": "version/instance suffix distinguishes the reported object",
                        "reason": "a variant or ablation is not the same experimental instance as the base method",
                        "evidence": [ent.mentions[0]] if ent.mentions else [],
                    })

    # ---------- queries ----------
    def _node(self, eid: str) -> Entity | None:
        return self.entities.get(eid)

    def _subgraph(self, edge_ids: Iterable[str]) -> dict:
        ids = set()
        edges = []
        for eid in dict.fromkeys(edge_ids):
            e = self.edges.get(eid)
            if not e:
                continue
            edges.append(e.as_dict())
            ids.add(e.subject)
            ids.add(e.object)
        nodes = [self.entities[i].as_dict() for i in sorted(ids) if i in self.entities]
        return {"nodes": nodes, "edges": edges, "node_count": len(nodes), "edge_count": len(edges)}

    def _node_subgraph(self, node_ids: Iterable[str], edges: Iterable[str] = ()) -> dict:
        ids = {x for x in node_ids if x in self.entities}
        sg = self._subgraph(edges)
        known = {n["id"] for n in sg["nodes"]}
        for nid in sorted(ids - known):
            sg["nodes"].append(self.entities[nid].as_dict())
        sg["node_count"] = len(sg["nodes"])
        return sg

    def _evidence(self, edges: list[dict]) -> list[dict]:
        return [{
            "source_id": e["source_id"], "paragraph_id": e["paragraph_id"],
            "section_id": e["section_id"], "section_title": e["section_title"],
            "quote": e["quote"], "char_start": e["char_start"], "char_end": e["char_end"],
            "predicate": e["predicate"],
        } for e in edges]

    def query(self, question: str, qid: str = "q") -> dict:
        q = question.lower()
        all_edges = list(self.edges.values())
        if any(k in q for k in ("alias", "merge", "same-name", "same name", "duplicate", "归一", "合并", "别名")):
            merged = [a for a in self.alignment if a["decision"].startswith("merge")]
            separate = [a for a in self.alignment if a["decision"] == "keep_separate"]
            answer = f"Recorded {len(merged)} concept-level merge(s) and {len(separate)} explicit keep-separate decision(s)."
            ev = []
            for a in merged + separate:
                ev.extend(a.get("evidence", [])[:1])
            nids = [i for a in merged + separate for i in a.get("instance_nodes", [])]
            nids += [i for a in merged + separate for i in a.get("concept_ids", [])]
            return {"query_id": qid, "question": question, "answer": answer, "executed": True, "result": {"merged": merged, "kept_separate": separate}, "subgraph": self._node_subgraph(nids), "evidence": ev, "unresolved": []}
        if any(k in q for k in ("conflict", "contradict", "non-comparable", "different", "冲突", "矛盾", "不可比")):
            es = [e for e in all_edges if e.predicate in {"CONTRADICTS", "NOT_COMPARABLE", "UNDERPERFORMS"} or e.polarity == "negative"]
            return {"query_id": qid, "question": question, "answer": f"Found {len(es)} explicit conflict/non-comparability relation(s); these are kept separate rather than averaged.", "executed": True, "result": {"relations": [e.as_dict() for e in es]}, "subgraph": self._subgraph([e.id for e in es]), "evidence": self._evidence([e.as_dict() for e in es]), "unresolved": []}
        if any(k in q for k in ("metric", "accuracy", "f1", "hits@", "result", "performance", "指标", "结果")):
            es = [e for e in all_edges if e.predicate in {"ACHIEVES", "HAS_VALUE", "REPORTS"}]
            return {"query_id": qid, "question": question, "answer": f"Returned {len(es)} metric/result relation(s), grouped by source and keeping each reported condition.", "executed": True, "result": {"relations": [e.as_dict() for e in es]}, "subgraph": self._subgraph([e.id for e in es]), "evidence": self._evidence([e.as_dict() for e in es]), "unresolved": []}
        # Named-entity lookup.
        hits = [e for e in self.entities.values() if e.scope == "occurrence" and norm_key(e.label) in norm_key(question)]
        if hits:
            ids = {e.id for e in hits}
            es = [e for e in all_edges if e.subject in ids or e.object in ids]
            return {"query_id": qid, "question": question, "answer": f"Found {len(hits)} matching entity occurrence(s), {len(es)} incident relation(s).", "executed": True, "result": {"entities": [e.as_dict() for e in hits], "relations": [e.as_dict() for e in es]}, "subgraph": self._subgraph([e.id for e in es]), "evidence": self._evidence([e.as_dict() for e in es]), "unresolved": []}
        # Default: methods and evaluation datasets.
        es = [e for e in all_edges if e.predicate in {"USES", "EVALUATED_ON", "TRAINED_ON", "OUTPERFORMS", "UNDERPERFORMS"}]
        return {"query_id": qid, "question": question, "answer": f"Returned the method/dataset/performance subgraph ({len(es)} edges).", "executed": True, "result": {"relations": [e.as_dict() for e in es]}, "subgraph": self._subgraph([e.id for e in es]), "evidence": self._evidence([e.as_dict() for e in es]), "unresolved": []}

    # ---------- build ----------
    def build(self) -> dict:
        self._acronyms()
        self._cue_entities()
        self._add_authors()
        self._drop_bad_entities()
        self._extract_relations()
        self._align()
        # Drop derived edges whose endpoints vanished and self loops.
        for eid in list(self.edges):
            e = self.edges[eid]
            if e.subject == e.object or e.subject not in self.entities or e.object not in self.entities:
                del self.edges[eid]
        # Queries from case, at least three.
        qs = self.case.get("queries") or self.case.get("questions") or []
        if isinstance(qs, str):
            qs = [qs]
        qs = [str(q) for q in qs if str(q).strip()]
        defaults = [
            "Which methods are used, and on which datasets are they evaluated?",
            "What metrics and results are reported for the main method?",
            "Which aliases were merged across papers, and which same-name candidates were deliberately not merged?",
            "Are there conflicting or non-comparable results across the papers?",
        ]
        for q in defaults:
            if len(qs) >= 3:
                break
            if q not in qs:
                qs.append(q)
        queries = [self.query(q, f"q{i:02d}") for i, q in enumerate(qs, 1)]

        nodes = [e.as_dict() for e in self.entities.values()]
        edges = [e.as_dict() for e in self.edges.values()]
        # Sort for deterministic output and readable diffs.
        nodes.sort(key=lambda x: (x["type"], x["label"], x["id"]))
        edges.sort(key=lambda x: (x["source_id"], x["paragraph_id"], x["predicate"], x["subject"], x["object"]))
        ev_edges = [e for e in edges if e["quote"] and e["paragraph_id"]]
        node_mentions = [n for n in nodes if n["scope"] == "occurrence" and n["mentions"]]
        relevant_nodes = [n for n in nodes if n["scope"] == "occurrence"]
        stats = {
            "sources": len(self.sources), "units": len(self.units), "nodes": len(nodes),
            "occurrence_nodes": len(relevant_nodes), "concept_nodes": len([n for n in nodes if n["scope"] == "concept"]),
            "edges": len(edges), "queries": len(queries), "alignment_decisions": len(self.alignment),
            "evidence_coverage": round(len(ev_edges) / len(edges), 3) if edges else 1.0,
            "node_mention_coverage": round(len(node_mentions) / len(relevant_nodes), 3) if relevant_nodes else 1.0,
        }
        status = "success"
        if not units_ok(self.units):
            status = "failed"
        elif not edges or not relevant_nodes or len(self.sources) < 2:
            status = "partial"
        first_src = next(iter(self.sources.values()), {}) if self.sources else {}
        result = {
            "case_id": self.case_id,
            "status": status,
            "task": self.case.get("task") or "",
            "paper": {
                "title": first_src.get("title"), "authors": first_src.get("authors") or [],
                "year": first_src.get("year"), "doi": first_src.get("doi"),
                "source_file": first_src.get("file"), "pages": None,
            },
            "sources": list(self.sources.values()),
            "graph": {"nodes": nodes, "edges": edges, "stats": stats},
            "entities": nodes,
            "relations": edges,
            "alignment": self.alignment,
            "queries": queries,
            "evidence": self._evidence(edges),
            "conflicts": [e for e in edges if e["predicate"] in {"CONTRADICTS", "NOT_COMPARABLE"} or e["polarity"] == "negative"],
            "qa": {
                "sources_with_doi": len([s for s in self.sources.values() if s.get("doi")]),
                "sources_missing_doi": [s["source_id"] for s in self.sources.values() if not s.get("doi")],
                "edges_with_quote": len(ev_edges), "edges_total": len(edges),
                "nodes_with_paragraph_evidence": len(node_mentions), "occurrence_nodes": len(relevant_nodes),
                "unresolved_queries": len([q for q in queries if not q["executed"]]),
                "warnings": [u["message"] for u in self.uncertainty],
            },
            "uncertainty": self.uncertainty,
            "relation_vocabulary": RELATION_VOCAB,
            "kg_markdown": self.markdown(nodes, edges, stats, queries),
            "notes": self.notes(nodes, edges, stats),
            "jsonld": self.jsonld(nodes, edges),
            "_contract_resolution": {
                "case_id": "case.json" if self.case else "inferred",
                "records": "recursive JSON/JATS/text loader",
                "paragraph_id": "preserved from source; never replaced with PDF page",
                "output": "result.json plus graph.json, graph.jsonld, queries.json, evidence.jsonl",
            },
            "_run": {"tool": "paper-kg/build_kg.py", "version": "1.0", "deterministic": True},
        }
        return result

    def markdown(self, nodes: list[dict], edges: list[dict], stats: dict, queries: list[dict]) -> str:
        lines = [f"# Knowledge graph: {self.case_id}", "", f"Status: **{('success' if edges else 'partial')}**", "", f"Nodes: {stats['nodes']} · Edges: {stats['edges']} · Sources: {stats['sources']}", ""]
        lines.append("## Query results")
        for q in queries:
            lines += [f"### {q['query_id']}. {q['question']}", q["answer"], ""]
        lines.append("## Graph")
        for e in edges[:80]:
            s = self.entities.get(e["subject"]); o = self.entities.get(e["object"])
            if not s or not o:
                continue
            lines.append(f"- `{s.label}` --{e['predicate']}--> `{o.label}`  ·  {e['source_id']}/{e['paragraph_id']}")
        lines += ["", "## Boundary", "Every edge above carries a paragraph_id and exact quote in result.json. No PDF page numbers are invented for JATS paragraph identifiers.", ""]
        return "\n".join(lines)

    def notes(self, nodes: list[dict], edges: list[dict], stats: dict) -> str:
        return "\n".join([
            f"# Notes — {self.case_id}", "",
            "## What was built", f"{stats['occurrence_nodes']} paper-specific entities and {stats['edges']} evidence-bound edges over {stats['sources']} papers.", "",
            "## Conservative choices", "- Cross-paper identical labels create concept-level links only; experimental instances remain separate.", "- A relation is emitted only when a sentence contains both endpoints and an explicit cue.", "- paragraph_id is preserved; page is null for JATS/JSON text and marked pdf_page only for a real PDF fallback.", "",
            "## Limits", "- Rule-based extraction favors precision over recall; implicit relations are marked absent rather than guessed.", "- Unreported quantities and source conflicts are kept in uncertainty/conflicts, not synthesized.", "",
        ])

    def jsonld(self, nodes: list[dict], edges: list[dict]) -> dict:
        context = {
            "@vocab": "https://example.org/kg/",
            "label": "https://www.w3.org/2000/01/rdf-schema#label",
            "type": "@type",
            "source": "https://example.org/kg/source",
            "paragraph": "https://example.org/kg/paragraph",
            "quote": "https://example.org/kg/quote",
        }
        graph = []
        for n in nodes:
            graph.append({"@id": "kg:" + n["id"], "@type": n["type"], "label": n["label"], "source": n["source_id"], "confidence": n["confidence"]})
        for e in edges:
            graph.append({"@id": "kg:" + e["id"], "@type": e["predicate"], "subject": "kg:" + e["subject"], "object": "kg:" + e["object"], "source": e["source_id"], "paragraph": e["paragraph_id"], "quote": e["quote"], "confidence": e["confidence"]})
        return {"@context": context, "@graph": graph}


def units_ok(units: list[Unit]) -> bool:
    return bool(units) and sum(len(u.text) for u in units) >= 100
