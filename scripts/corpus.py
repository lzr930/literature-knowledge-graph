"""Corpus loading for the literature knowledge-graph Skill.

The loader is intentionally structure-tolerant.  Official cases may provide JSON
paragraph records, a JATS XML file, or plain text/markdown.  It preserves the
supplied paragraph identifiers and never invents page numbers.
"""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable


TEXT_KEYS = ("text", "content", "paragraph", "sentence", "body", "paragraph_text", "sentence_text")
ID_KEYS = ("paragraph_id", "paragraphId", "para_id", "p_id", "pid", "id")
SECTION_ID_KEYS = ("section_id", "sectionId", "sec_id")
SECTION_TITLE_KEYS = ("section_title", "sectionTitle", "heading", "title")
SOURCE_KEYS = ("source_id", "sourceId", "paper_id", "paperId", "doc_id")
META_KEYS = {
    "doi", "title", "authors", "author", "year", "venue", "license", "source_id",
    "sourceId", "paper_id", "paperId", "doc_id", "abstract", "keywords",
}
MATERIAL_NAMES = {"case.json", "task.md", "corpus-manifest.json", "resources.yaml"}


@dataclass
class Unit:
    source_id: str
    paragraph_id: str
    text: str
    section_id: str | None = None
    section_title: str | None = None
    order: int = 0
    file: str = ""
    page: int | None = None
    page_kind: str = "jats_paragraph_id"
    meta: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "paragraph_id": self.paragraph_id,
            "section_id": self.section_id,
            "section_title": self.section_title,
            "text": self.text,
            "order": self.order,
            "file": self.file,
            "page": self.page,
            "page_kind": self.page_kind,
        }


def _norm_authors(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [x.strip() for x in re.split(r",|;|\band\b", value) if x.strip()]
    if isinstance(value, list):
        out: list[str] = []
        for x in value:
            if isinstance(x, str):
                out.append(x.strip())
            elif isinstance(x, dict):
                name = x.get("name") or " ".join(
                    str(x.get(k, "")).strip() for k in ("given", "given-names", "surname", "family")
                ).strip()
                if name:
                    out.append(name)
        return [x for x in out if x]
    if isinstance(value, dict):
        return _norm_authors(value.get("name") or value.get("authors") or [])
    return []


def _first(node: dict, keys: Iterable[str]) -> Any:
    for k in keys:
        if node.get(k) not in (None, ""):
            return node[k]
    return None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _manifest(input_dir: Path) -> tuple[dict[str, dict], list[dict]]:
    path = next((p for p in input_dir.rglob("*") if p.is_file() and "corpus-manifest" in p.name.lower()), None)
    if not path:
        return {}, []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}, []
    papers = data.get("papers") or data.get("documents") or data.get("sources") if isinstance(data, dict) else data
    if not isinstance(papers, list):
        papers = []
    by_key: dict[str, dict] = {}
    normalized: list[dict] = []
    for p in papers:
        if not isinstance(p, dict):
            continue
        item = dict(p)
        item["authors"] = _norm_authors(p.get("authors") or p.get("author"))
        item["file"] = p.get("file") or p.get("path") or ""
        normalized.append(item)
        for key in (p.get("source_id"), p.get("doi"), p.get("file"), p.get("path")):
            if key:
                by_key[str(key)] = item
    return by_key, normalized


def _find_source(node: dict, inherited: str | None, manifest: dict[str, dict], file: Path) -> str:
    raw = _first(node, SOURCE_KEYS)
    if raw:
        return str(raw)
    meta = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
    doi = node.get("doi") or node.get("DOI") or meta.get("doi") or meta.get("DOI")
    if doi and str(doi) in manifest:
        return str(manifest[str(doi)].get("source_id") or doi)
    if file.name in manifest:
        return str(manifest[file.name].get("source_id") or file.stem)
    return inherited or file.stem


def _walk_json(
    node: Any,
    file: Path,
    inherited_source: str | None,
    inherited_section: tuple[str | None, str | None],
    manifest: dict[str, dict],
    out: list[Unit],
    order_start: int = 0,
) -> int:
    order = order_start
    if isinstance(node, list):
        for item in node:
            order = _walk_json(item, file, inherited_source, inherited_section, manifest, out, order)
        return order
    if not isinstance(node, dict):
        return order

    source = _find_source(node, inherited_source, manifest, file)
    sec_id = _first(node, SECTION_ID_KEYS)
    sec_title = _first(node, SECTION_TITLE_KEYS)
    section = (
        str(sec_id) if sec_id else inherited_section[0],
        str(sec_title) if sec_title and not isinstance(sec_title, (dict, list)) else inherited_section[1],
    )

    text = _first(node, TEXT_KEYS)
    pid = _first(node, ID_KEYS)
    if isinstance(text, str) and len(text.strip()) >= 20 and not pid and not any(isinstance(node.get(k), (list, dict)) for k in ("sections", "paragraphs", "blocks")):
        pid = f"{file.stem}-p{order + 1:03d}"
    if isinstance(text, str) and len(text.strip()) >= 20 and pid:
        # Do not treat a whole section container as a paragraph.
        if not any(isinstance(node.get(k), (list, dict)) for k in ("sections", "paragraphs", "blocks")):
            out.append(Unit(
                source_id=source,
                paragraph_id=str(pid),
                text=re.sub(r"\s+", " ", text).strip(),
                section_id=section[0],
                section_title=section[1],
                order=order,
                file=file.name,
                meta={k: node.get(k) for k in ("doi", "title", "authors", "year") if node.get(k) is not None},
            ))
            order += 1

    for key, value in node.items():
        if key in TEXT_KEYS or key in {"sections", "paragraphs", "blocks", "body"}:
            if key == "body" and isinstance(value, str) and not pid:
                # A body string without an id: split it as paragraphs.
                for i, part in enumerate(_split_text(value), 1):
                    out.append(Unit(source, f"{file.stem}-p{i:03d}", part, section[0], section[1], order, file.name))
                    order += 1
                continue
        if isinstance(value, (dict, list)):
            order = _walk_json(value, file, source, section, manifest, out, order)
    return order


def _split_text(text: str) -> list[str]:
    parts = [re.sub(r"\s+", " ", x).strip() for x in re.split(r"\n\s*\n", text)]
    return [x for x in parts if len(x) >= 20 and not re.fullmatch(r"#{1,6}\s+.*", x)]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _xml_text(el: ET.Element) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def _load_xml(path: Path, manifest: dict[str, dict], out: list[Unit], start: int = 0) -> int:
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return start
    doi = ""
    title = ""
    authors: list[str] = []
    for el in root.iter():
        tag = _local(el.tag)
        if tag == "article-id" and (el.attrib.get("pub-id-type") or "").lower() == "doi" and not doi:
            doi = _xml_text(el)
        elif tag == "article-title" and not title:
            title = _xml_text(el)
        elif tag == "contrib":
            surname = given = ""
            for child in el.iter():
                if _local(child.tag) == "surname":
                    surname = _xml_text(child)
                elif _local(child.tag) in ("given-names", "given"):
                    given = _xml_text(child)
            name = (given + " " + surname).strip()
            if name:
                authors.append(name)
    source = next((str(v.get("source_id")) for k, v in manifest.items() if doi and k == doi), path.stem)
    order = start
    for p in root.iter():
        if _local(p.tag) not in ("p", "para", "paragraph"):
            continue
        text = _xml_text(p)
        if len(text) < 20:
            continue
        pid = p.attrib.get("id") or p.attrib.get("pid") or f"{path.stem}-p{order + 1:03d}"
        sec_title = ""
        parent = None
        for cand in root.iter():
            if p in list(cand):
                parent = cand
                break
        if parent is not None:
            for child in list(parent):
                if _local(child.tag) == "title":
                    sec_title = _xml_text(child)
        out.append(Unit(source, pid, text, None, sec_title or None, order, path.name, meta={"doi": doi, "title": title, "authors": authors}))
        order += 1
    return order


def _load_pdf(path: Path, out: list[Unit], start: int = 0) -> int:
    try:
        import fitz  # type: ignore
    except Exception:
        return start
    try:
        doc = fitz.open(path)
    except Exception:
        return start
    order = start
    for pno, page in enumerate(doc, 1):
        blocks = page.get_text("blocks") or []
        for bno, block in enumerate(blocks, 1):
            text = re.sub(r"\s+", " ", str(block[4] if len(block) > 4 else "")).strip()
            if len(text) < 20:
                continue
            out.append(Unit(
                path.stem, f"{path.stem}-p{pno:03d}-b{bno:03d}", text,
                order=order, file=path.name, page=pno, page_kind="pdf_page",
            ))
            order += 1
    return order


def load_corpus(input_dir: str | Path) -> tuple[list[Unit], list[dict], dict, str]:
    root = Path(input_dir)
    manifest, manifest_papers = _manifest(root)
    case_path = next((p for p in root.rglob("case.json") if p.is_file()), None)
    case: dict[str, Any] = {}
    if case_path:
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
        except Exception:
            case = {}
    case_id = str(case.get("case_id") or case.get("id") or root.name)

    units: list[Unit] = []
    order = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name in MATERIAL_NAMES:
            continue
        low = path.name.lower()
        if low.endswith((".json", ".jsonl")):
            try:
                if low.endswith(".jsonl"):
                    records = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
                else:
                    records = [json.loads(path.read_text(encoding="utf-8"))]
            except Exception:
                continue
            for rec in records:
                order = _walk_json(rec, path, None, (None, None), manifest, units, order)
        elif low.endswith((".xml", ".jats")):
            order = _load_xml(path, manifest, units, order)
        elif low.endswith((".txt", ".md")):
            for i, part in enumerate(_split_text(path.read_text(encoding="utf-8", errors="replace")), 1):
                section = None
                lines = part.splitlines()
                if lines and lines[0].startswith("#"):
                    section = lines[0].lstrip("# ").strip()
                units.append(Unit(path.stem, f"{path.stem}-p{i:03d}", part, None, section, order, path.name))
                order += 1
        elif low.endswith(".pdf"):
            order = _load_pdf(path, units, order)

    # Deduplicate by source + paragraph id, keeping the longest text.
    dedup: dict[tuple[str, str], Unit] = {}
    for u in units:
        key = (u.source_id, u.paragraph_id)
        if key not in dedup or len(u.text) > len(dedup[key].text):
            dedup[key] = u
    units = list(dedup.values())
    units.sort(key=lambda u: (u.source_id, u.order, u.paragraph_id))

    # Collect source metadata.  Root case metadata belongs only to the first
    # (primary) source; it must never be copied onto the second paper.
    sources: dict[str, dict] = {}
    for p in manifest_papers:
        sid = str(p.get("source_id") or p.get("doi") or p.get("file") or "")
        if sid:
            sources[sid] = {
                "source_id": sid,
                "doi": p.get("doi"),
                "title": p.get("title"),
                "authors": p.get("authors") or [],
                "year": p.get("year"),
                "license": p.get("license"),
                "file": p.get("file"),
                "sha256": _sha256(root / str(p.get("file"))) if p.get("file") else "",
            }
    for u in units:
        s = sources.setdefault(u.source_id, {"source_id": u.source_id, "authors": []})
        s.setdefault("file", u.file)
        if u.meta.get("doi") and not s.get("doi"):
            s["doi"] = u.meta["doi"]
        if u.meta.get("title") and not s.get("title"):
            s["title"] = u.meta["title"]
        if u.meta.get("authors") and not s.get("authors"):
            s["authors"] = _norm_authors(u.meta["authors"])
        if u.page_kind == "pdf_page":
            s["page_kind"] = "pdf_page"
    # Fill source metadata from each JSON paper root.  This is deliberately
    # per-file: a root DOI/title in one file never describes another paper.
    for path in sorted(root.rglob("*.json")):
        if path.name in MATERIAL_NAMES:
            continue
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(rec, dict):
            continue
        meta = rec.get("metadata") if isinstance(rec.get("metadata"), dict) else {}
        sid = rec.get("source_id") or rec.get("sourceId") or (manifest.get(path.name) or {}).get("source_id") or path.stem
        src = sources.setdefault(str(sid), {"source_id": str(sid), "authors": []})
        for key in ("doi", "DOI"):
            if (rec.get(key) or meta.get(key)) and not src.get("doi"):
                src["doi"] = rec.get(key) or meta.get(key)
        if (rec.get("title") or meta.get("title")) and not src.get("title"):
            src["title"] = rec.get("title") or meta.get("title")
        if (rec.get("authors") or rec.get("author") or meta.get("authors") or meta.get("author")) and not src.get("authors"):
            src["authors"] = _norm_authors(rec.get("authors") or rec.get("author") or meta.get("authors") or meta.get("author"))
        if (rec.get("year") or meta.get("year")) and not src.get("year"):
            src["year"] = rec.get("year") or meta.get("year")
    if units:
        s = sources.setdefault(units[0].source_id, {"source_id": units[0].source_id})
        root_paper = case.get("paper") if isinstance(case.get("paper"), dict) else case
        if root_paper.get("doi") and not s.get("doi"):
            s["doi"] = root_paper.get("doi")
        if root_paper.get("title") and not s.get("title"):
            s["title"] = root_paper.get("title")
        if (root_paper.get("authors") or root_paper.get("author")) and not s.get("authors"):
            s["authors"] = _norm_authors(root_paper.get("authors") or root_paper.get("author"))
    return units, list(sources.values()), case, case_id
