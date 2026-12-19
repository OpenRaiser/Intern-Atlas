"""Load papers from PDF, TXT, JSON, JSONL, CSV, BibTeX, or arXiv inputs."""

from __future__ import annotations

import csv
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import httpx

from .models import MethodMention, PaperRecord, RelationEdge
from .util import (
    VALID_EDGE_TYPES,
    VALID_METHOD_RELATIONS,
    VALID_PAPER_METHOD_RELS,
    clean,
    paper_id_for,
    to_float,
    to_int,
)


def load_records(
    inputs: list[str],
    pdf_dirs: list[str],
    *,
    max_pdf_pages: int = 8,
) -> list[PaperRecord]:
    records: list[PaperRecord] = []

    for raw in inputs:
        path = Path(raw)
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.suffix.lower() in {".txt", ".json", ".jsonl", ".csv", ".bib"}:
                    records.extend(read_metadata_file(child, start_order=len(records)))
        else:
            records.extend(read_metadata_file(path, start_order=len(records)))

    for raw in pdf_dirs:
        for pdf in sorted(Path(raw).rglob("*.pdf")):
            text, title = read_pdf(pdf, max_pages=max_pdf_pages)
            records.append(
                PaperRecord(
                    paper_id=paper_id_for(title or pdf.stem),
                    title=title or title_from_filename(pdf),
                    text=text,
                    source_path=str(pdf),
                    order=len(records),
                )
            )

    dedup: dict[str, PaperRecord] = {}
    for rec in records:
        if not rec.paper_id:
            rec.paper_id = paper_id_for(rec.title or rec.source_path or f"paper-{rec.order}")
        if rec.paper_id in dedup:
            rec.paper_id = f"{rec.paper_id}_{rec.order}"
        dedup[rec.paper_id] = rec
    return list(dedup.values())


def read_metadata_file(path: Path, *, start_order: int = 0) -> list[PaperRecord]:
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        out: list[PaperRecord] = []
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
            if line.strip():
                out.append(record_from_mapping(json.loads(line), order=start_order + i, source=path))
        return out
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("papers") or data.get("records") or [data]
        return [
            record_from_mapping(item, order=start_order + i, source=path)
            for i, item in enumerate(data or [])
            if isinstance(item, dict)
        ]
    if suffix == ".csv":
        with path.open("r", encoding="utf-8", newline="") as fh:
            return [
                record_from_mapping(row, order=start_order + i, source=path)
                for i, row in enumerate(csv.DictReader(fh))
            ]
    if suffix == ".txt":
        return read_txt_records(path, start_order=start_order)
    if suffix == ".bib":
        return read_bibtex_records(path, start_order=start_order)
    raise ValueError(f"Unsupported input file: {path}")


def load_predefined_edges(
    inputs: list[str],
    *,
    valid_paper_ids: set[str],
) -> list[RelationEdge]:
    edges: list[RelationEdge] = []
    seen: set[tuple[str, str]] = set()
    for raw in inputs:
        path = Path(raw)
        files = [child for child in sorted(path.rglob("*.json"))] if path.is_dir() else ([path] if path.suffix.lower() == ".json" else [])
        for file_path in files:
            try:
                data = json.loads(file_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(data, dict) or not isinstance(data.get("edges"), list):
                continue
            for item in data["edges"]:
                if not isinstance(item, dict):
                    continue
                src = str(item.get("source_id") or item.get("source_paper_id") or "").strip()
                tgt = str(item.get("target_id") or item.get("target_paper_id") or "").strip()
                if not src or not tgt or src == tgt or src not in valid_paper_ids or tgt not in valid_paper_ids:
                    continue
                if (src, tgt) in seen:
                    continue
                edge_type = str(item.get("edge_type") or "extends").lower()
                if edge_type not in VALID_EDGE_TYPES or edge_type == "background":
                    continue
                method_rel = clean(item.get("method_relation"), 80).lower()
                if method_rel and method_rel not in VALID_METHOD_RELATIONS:
                    method_rel = ""
                seen.add((src, tgt))
                edges.append(
                    RelationEdge(
                        source_id=src,
                        target_id=tgt,
                        edge_type=edge_type,
                        bottleneck=clean(item.get("bottleneck"), 700),
                        mechanism=clean(item.get("mechanism"), 700),
                        dimension=clean(item.get("dimension"), 120),
                        confidence=to_float(item.get("confidence"), 0.85),
                        source_method=clean(item.get("source_method"), 160),
                        target_method=clean(item.get("target_method"), 160),
                        method_relation=method_rel,
                    )
                )
    return edges


def record_from_mapping(data: dict[str, Any], *, order: int, source: Path) -> PaperRecord:
    title = str(data.get("title") or data.get("paper_title") or "").strip()
    abstract = str(data.get("abstract") or data.get("summary") or "").strip()
    paper_id = str(data.get("paper_id") or data.get("id") or "").strip()
    authors = data.get("authors") or []
    if isinstance(authors, str):
        authors = [a.strip() for a in re.split(r";|,", authors) if a.strip()]
    methods: list[MethodMention] = []
    raw_methods = data.get("methods") or []
    if isinstance(raw_methods, str):
        raw_methods = [m.strip() for m in re.split(r";|,", raw_methods) if m.strip()]
    for item in raw_methods:
        if isinstance(item, str) and item.strip():
            methods.append(MethodMention(name=clean(item, 120), relationship="introduces", confidence=0.85))
        elif isinstance(item, dict):
            name = clean(item.get("name") or item.get("canonical_name") or item.get("method"), 120)
            if not name:
                continue
            rel = str(item.get("relationship") or item.get("rel") or "uses").lower()
            if rel not in VALID_PAPER_METHOD_RELS:
                rel = "uses"
            methods.append(
                MethodMention(
                    name=name,
                    relationship=rel,
                    description=clean(item.get("description"), 500),
                    confidence=to_float(item.get("confidence"), 0.85),
                )
            )
    return PaperRecord(
        paper_id=paper_id or paper_id_for(title or f"{source}-{order}"),
        title=title or paper_id or f"paper-{order}",
        abstract=abstract,
        year=to_int(data.get("year")),
        authors=list(authors) if isinstance(authors, list) else [],
        venue=str(data.get("venue") or data.get("conference") or data.get("journal") or "").strip(),
        text=str(data.get("text") or data.get("full_text") or "").strip(),
        source_path=str(source),
        order=order,
        methods=methods,
    )


def read_txt_records(path: Path, *, start_order: int) -> list[PaperRecord]:
    raw = path.read_text(encoding="utf-8")
    blocks = [b.strip() for b in re.split(r"\n\s*\n\s*\n+", raw) if b.strip()]
    if len(blocks) == 1 and raw.lower().count("title:") > 1:
        blocks = [b.strip() for b in re.split(r"(?im)^\s*title\s*:", raw) if b.strip()]
        blocks = ["Title: " + b for b in blocks]
    out: list[PaperRecord] = []
    for i, block in enumerate(blocks):
        title, abstract, year = parse_txt_block(block)
        out.append(
            PaperRecord(
                paper_id=paper_id_for(title or f"{path.stem}-{i}"),
                title=title or f"{path.stem} #{i + 1}",
                abstract=abstract,
                year=year,
                text=block,
                source_path=str(path),
                order=start_order + i,
            )
        )
    return out


def parse_txt_block(block: str) -> tuple[str, str, int | None]:
    fields: dict[str, list[str]] = {}
    current = "body"
    for line in block.splitlines():
        match = re.match(r"^\s*(title|abstract|year|authors|venue)\s*:\s*(.*)$", line, re.I)
        if match:
            current = match.group(1).lower()
            fields.setdefault(current, []).append(match.group(2).strip())
        else:
            fields.setdefault(current, []).append(line.strip())
    title = " ".join(fields.get("title") or []).strip()
    abstract = " ".join(fields.get("abstract") or []).strip()
    year = to_int(" ".join(fields.get("year") or []))
    if not title:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        title = lines[0] if lines else ""
        if not abstract:
            abstract = " ".join(lines[1:])
    return title, abstract, year


def read_pdf(path: Path, *, max_pages: int) -> tuple[str, str]:
    try:
        import fitz  # type: ignore
    except Exception as exc:  # pragma: no cover - depends on optional wheel import
        raise RuntimeError("PyMuPDF is required for PDF input.") from exc
    doc = fitz.open(path)
    title = (doc.metadata or {}).get("title") or ""
    pages = []
    for idx, page in enumerate(doc):
        if idx >= max_pages:
            break
        pages.append(page.get_text("text"))
    doc.close()
    return "\n".join(pages), (title.strip() if title and len(title.strip()) > 4 else "")


def title_from_filename(path: Path) -> str:
    return re.sub(r"[_-]+", " ", path.stem).strip().title()


def _strip_bib_braces(value: str) -> str:
    text = value.strip().rstrip(",").strip()
    if (text.startswith("{") and text.endswith("}")) or (text.startswith('"') and text.endswith('"')):
        text = text[1:-1]
    text = text.replace("{", "").replace("}", "")
    return " ".join(text.split())


def read_bibtex_records(path: Path, *, start_order: int = 0) -> list[PaperRecord]:
    raw = path.read_text(encoding="utf-8")
    out: list[PaperRecord] = []
    # Match @type{citekey, ...} entries cleanly using brace depth
    pattern = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,", re.I)
    for idx, match in enumerate(pattern.finditer(raw)):
        cite_key = match.group(1).strip()
        pos = match.end()
        depth = 1
        end = pos
        while end < len(raw) and depth > 0:
            ch = raw[end]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            end += 1
        body = raw[pos : end - 1]
        fields: dict[str, str] = {}
        i = 0
        while i < len(body):
            m = re.match(r"\s*([a-zA-Z0-9_-]+)\s*=\s*", body[i:])
            if not m:
                i += 1
                continue
            fname = m.group(1).lower()
            i += m.end()
            if i >= len(body):
                break
            if body[i] == "{":
                start = i
                d = 1
                i += 1
                while i < len(body) and d > 0:
                    if body[i] == "{":
                        d += 1
                    elif body[i] == "}":
                        d -= 1
                    i += 1
                fields[fname] = _strip_bib_braces(body[start:i])
            elif body[i] == '"':
                start = i
                i += 1
                while i < len(body) and body[i] != '"':
                    if body[i] == "\\":
                        i += 1
                    i += 1
                i += 1
                fields[fname] = _strip_bib_braces(body[start:i])
            else:
                start = i
                while i < len(body) and body[i] not in ",\n":
                    i += 1
                fields[fname] = _strip_bib_braces(body[start:i])
            while i < len(body) and body[i] in ", \t\r\n":
                i += 1

        title = fields.get("title", "")
        if not title:
            continue
        raw_authors = fields.get("author", "")
        authors = [a.strip() for a in re.split(r"\s+and\s+", raw_authors) if a.strip()]
        venue = fields.get("booktitle") or fields.get("journal") or fields.get("venue") or ""
        out.append(
            PaperRecord(
                paper_id=cite_key or paper_id_for(title),
                title=title,
                abstract=fields.get("abstract", ""),
                year=to_int(fields.get("year")),
                authors=authors,
                venue=venue,
                text="",
                source_path=str(path),
                order=start_order + idx,
            )
        )
    return out


def normalize_arxiv_id(raw: str) -> str:
    text = (raw or "").strip()
    m = re.search(r"(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+/\d{7}(?:v\d+)?)", text, re.I)
    return m.group(1) if m else text


def fetch_arxiv_records(
    arxiv_ids: list[str],
    *,
    start_order: int = 0,
    timeout_seconds: float = 20.0,
) -> list[PaperRecord]:
    cleaned = [normalize_arxiv_id(item) for item in arxiv_ids if (item or "").strip()]
    if not cleaned:
        return []
    url = "https://export.arxiv.org/api/query"
    res = httpx.get(
        url,
        params={"id_list": ",".join(cleaned), "max_results": str(len(cleaned))},
        timeout=timeout_seconds,
        headers={"User-Agent": "intern-atlas/0.1"},
    )
    res.raise_for_status()
    return parse_arxiv_atom(res.text, start_order=start_order)


def parse_arxiv_atom(xml_text: str, *, start_order: int = 0) -> list[PaperRecord]:
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(xml_text)
    out: list[PaperRecord] = []
    for idx, entry in enumerate(root.findall("atom:entry", ns)):
        raw_id = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
        title = " ".join((entry.findtext("atom:title", default="", namespaces=ns) or "").split())
        abstract = " ".join((entry.findtext("atom:summary", default="", namespaces=ns) or "").split())
        published = (entry.findtext("atom:published", default="", namespaces=ns) or "").strip()
        authors = [
            " ".join((a.findtext("atom:name", default="", namespaces=ns) or "").split())
            for a in entry.findall("atom:author", ns)
        ]
        # Reject documented arXiv Atom API error entries
        if not title or title.lower() == "error" or "api/errors" in raw_id.lower():
            continue
        aid = normalize_arxiv_id(raw_id)
        out.append(
            PaperRecord(
                paper_id=f"arxiv_{aid.replace('/', '_')}" if aid else paper_id_for(title),
                title=title,
                abstract=abstract,
                year=to_int(published),
                authors=[a for a in authors if a],
                venue="arXiv",
                source_path=raw_id or "arxiv",
                order=start_order + idx,
            )
        )
    return out

