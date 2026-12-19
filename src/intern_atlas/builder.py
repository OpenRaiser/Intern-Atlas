"""Build a local method-evolution graph from paper records."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .db import export_json, write_graph
from .io import fetch_arxiv_records, load_predefined_edges, load_records
from .llm import LLMClient, llm_configured
from .models import MethodMention, PaperRecord, RelationEdge
from .util import (
    VALID_EDGE_TYPES,
    VALID_METHOD_RELATIONS,
    VALID_PAPER_METHOD_RELS,
    as_text_list,
    clean,
    method_key,
    to_float,
    tokens,
)

HEURISTIC_METHOD_STOPWORDS = {
    "ICLR", "NEURIPS", "NIPS", "ICML", "CVPR", "ICCV", "ECCV", "ACL", "EMNLP",
    "NAACL", "AAAI", "IJCAI", "KDD", "WWW", "SIGIR", "WACV", "COLM", "ARXIV",
    "IEEE", "ACM", "GPU", "GPUS", "CPU", "CPUS", "TPU", "TPUS", "HBM", "SRAM",
    "DRAM", "VRAM", "RAM", "ROM", "CUDA", "SIMD", "API", "APIS", "PDF", "URL",
    "HTTP", "HTTPS", "JSON", "JSONL", "CSV", "SQL", "HTML", "XML", "RGB", "FPS",
    "SOTA", "LLM", "LLMS", "VLM", "VLMS", "MLLM", "NLP", "ASR", "OCR", "TTS",
    "FP16", "FP32", "FP8", "BF16", "INT8", "INT4", "FLOP", "FLOPS", "MACS",
    "MIT", "CMU", "ETH", "USA", "DOI", "ISBN", "ISSN", "THE", "AND", "FOR",
    "WITH", "FROM", "THIS", "THAT", "OUR", "ITS", "NEW", "VIA", "ALL", "TWO",
    "ONE", "THREE", "FOUR", "FIVE", "LARGE", "DEEP", "FAST", "HIGH", "LOW",
    "BENCHMARK", "DATASET", "MODEL", "MODELS", "METHOD", "METHODS", "PAPER",
}

KNOWN_MIXED_CASE_METHODS = {
    "LoRA", "QLoRA", "DoRA", "ResNet", "DenseNet", "AlexNet", "ConvNeXt",
    "Transformer", "FlashAttention", "RingAttention", "DeepSeek", "InstructGPT",
    "ImageNet", "Word2Vec", "RoBERTa", "DeBERTa", "DistilBERT", "CodeLlama",
    "Mistral", "Mamba", "SwiGLU", "RoPE", "ALiBi", "PageAttention", "PagedAttention",
}


@dataclass
class BuildResult:
    db_path: str
    json_path: str | None
    papers: int
    methods: int
    edges: int
    llm_used: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "db": self.db_path,
            "json": self.json_path,
            "papers": self.papers,
            "methods": self.methods,
            "edges": self.edges,
            "llm_used": self.llm_used,
        }


def _cache_read(cache_dir: Path | None, namespace: str, key_material: str) -> dict[str, Any] | None:
    if cache_dir is None:
        return None
    digest = hashlib.sha1(key_material.encode("utf-8")).hexdigest()[:20]
    path = cache_dir / namespace / f"{digest}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _cache_write(cache_dir: Path | None, namespace: str, key_material: str, payload: dict[str, Any]) -> None:
    if cache_dir is None:
        return
    try:
        digest = hashlib.sha1(key_material.encode("utf-8")).hexdigest()[:20]
        path = cache_dir / namespace / f"{digest}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except Exception as exc:
        print(f"[warn] Cache write skipped ({namespace}): {exc}")


def _llm_cache_tag(llm: LLMClient) -> str:
    base = getattr(llm, "base_url", "")
    models = ",".join(getattr(llm, "models", []) or [])
    return f"v2|{base}|{models}"


def build_from_sources(
    *,
    inputs: list[str],
    pdf_dirs: list[str],
    out_db: str | Path,
    out_json: str | Path | None = None,
    use_llm: bool = True,
    max_papers: int = 0,
    max_pairs: int = 120,
    min_confidence: float = 0.35,
    max_pdf_pages: int = 8,
    max_text_chars: int = 12000,
    arxiv_ids: list[str] | None = None,
    concurrency: int = 4,
    cache_dir: str | Path | None = None,
) -> BuildResult:
    records = load_records(inputs, pdf_dirs, max_pdf_pages=max_pdf_pages)
    if arxiv_ids:
        records.extend(fetch_arxiv_records(arxiv_ids, start_order=len(records)))
    if max_papers:
        records = records[:max_papers]
    if not records:
        raise ValueError("No papers loaded. Provide --input, --pdf-dir, or --arxiv.")

    cache_path = Path(cache_dir) if cache_dir else None
    workers = max(1, int(concurrency or 1))
    llm = LLMClient() if use_llm and llm_configured() else None
    try:
        if llm is not None and workers > 1 and len(records) > 1:
            with ThreadPoolExecutor(max_workers=min(workers, len(records))) as pool:
                list(
                    pool.map(
                        lambda rec: enrich_paper(rec, llm=llm, max_chars=max_text_chars, cache_dir=cache_path),
                        records,
                    )
                )
        else:
            for rec in records:
                enrich_paper(rec, llm=llm, max_chars=max_text_chars, cache_dir=cache_path)

        predefined = load_predefined_edges(inputs, valid_paper_ids={rec.paper_id for rec in records})
        predefined_keys = {(e.source_id, e.target_id) for e in predefined}
        inferred = infer_relations(
            records,
            llm=llm,
            max_pairs=max_pairs,
            min_confidence=min_confidence,
            concurrency=workers,
            cache_dir=cache_path,
            skip_pairs=predefined_keys,
        )
        edges = predefined + inferred
    finally:
        if llm is not None:
            llm.close()

    stats = write_graph(out_db, records, edges)
    if out_json:
        export_json(out_db, out_json)
    return BuildResult(
        db_path=str(out_db),
        json_path=str(out_json) if out_json else None,
        papers=stats["papers"],
        methods=stats["methods"],
        edges=stats["edges"],
        llm_used=llm is not None,
    )


def enrich_paper(
    rec: PaperRecord,
    *,
    llm: LLMClient | None,
    max_chars: int,
    cache_dir: Path | None = None,
) -> None:
    if rec.methods and llm is None:
        return
    text = "\n".join(x for x in [rec.title, rec.abstract, rec.text] if x).strip()
    if llm is None:
        enrich_heuristic(rec, text)
        return
    cache_key = f"{_llm_cache_tag(llm)}|{rec.paper_id}|{rec.title}|{rec.year}|{text[:max_chars]}"
    payload = _cache_read(cache_dir, "papers", cache_key)
    if payload is None:
        try:
            payload = llm_extract_paper(llm, rec, text[:max_chars])
        except Exception as exc:
            print(f"[warn] LLM paper extraction failed for {rec.paper_id}: {exc}")
            enrich_heuristic(rec, text)
            return
        _cache_write(cache_dir, "papers", cache_key, payload)

    rec.title = clean(payload.get("title") or rec.title, 300) or rec.title
    rec.abstract = clean(payload.get("abstract") or rec.abstract, 2200)
    rec.contribution = clean(payload.get("main_contribution"), 1000)
    rec.bottlenecks = as_text_list(payload.get("bottlenecks"), 8, 240)
    for item in payload.get("methods") or []:
        if not isinstance(item, dict):
            continue
        name = clean(item.get("name") or item.get("method"), 120)
        if not name:
            continue
        rel = str(item.get("relationship") or item.get("rel") or "uses").lower()
        if rel not in VALID_PAPER_METHOD_RELS:
            rel = "uses"
        rec.methods.append(
            MethodMention(
                name=name,
                relationship=rel,
                description=clean(item.get("description"), 500),
                confidence=to_float(item.get("confidence"), 0.8),
            )
        )
    if not rec.methods:
        enrich_heuristic(rec, text)


def llm_extract_paper(llm: LLMClient, rec: PaperRecord, text: str) -> dict[str, Any]:
    prompt = {
        "paper_id": rec.paper_id,
        "known_title": rec.title,
        "known_abstract": rec.abstract,
        "text": text,
    }
    return llm.chat_json(
        [
            {
                "role": "system",
                "content": (
                    "Extract structured method-evolution metadata from a computer science paper. "
                    "Return one JSON object with title, abstract, main_contribution, bottlenecks, "
                    "and methods. Each method has name, relationship "
                    "(introduces|uses|extends|compares), description, confidence."
                ),
            },
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
        ],
        temperature=0.0,
        max_tokens=1200,
    )


def enrich_heuristic(rec: PaperRecord, text: str) -> None:
    candidates: set[str] = set()
    # Extract clean method names preceding a colon in the paper title (e.g. "FlashAttention: ...")
    title_prefix = re.match(r"^\s*([A-Za-z][A-Za-z0-9.+-]{1,28}(?:\s+[vV]?\d+(?:\.\d+)?)?)\s*:", rec.title or "")
    if title_prefix:
        cand = title_prefix.group(1).strip()
        if cand.upper() not in HEURISTIC_METHOD_STOPWORDS and len(cand) >= 2:
            candidates.add(cand)

    for match in re.findall(r"\b[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)?\b", text):
        if match.upper() in HEURISTIC_METHOD_STOPWORDS:
            continue
        if (3 <= len(match) <= 30 and match.upper() == match) or match in KNOWN_MIXED_CASE_METHODS:
            candidates.add(match)
    phrase_re = re.compile(
        r"\b([A-Z][A-Za-z0-9-]*(?:\s+[A-Z][A-Za-z0-9-]*){0,3}\s+"
        r"(?:Attention|Transformer|Network|Model|Algorithm|Optimizer|Adapter|Encoding|Policy|Diffusion))\b"
    )
    for m in phrase_re.finditer(text):
        phrase = m.group(1).strip()
        if phrase.upper() not in HEURISTIC_METHOD_STOPWORDS:
            candidates.add(phrase)
    for name in sorted(candidates, key=lambda x: (-len(x), x))[:12]:
        rel = "introduces" if name.lower() in rec.title.lower() else "uses"
        rec.methods.append(MethodMention(name=name, relationship=rel, confidence=0.45))
    if not rec.abstract and rec.text:
        rec.abstract = clean(rec.text, 1200)


def infer_relations(
    records: list[PaperRecord],
    *,
    llm: LLMClient | None,
    max_pairs: int,
    min_confidence: float,
    concurrency: int = 4,
    cache_dir: Path | None = None,
    skip_pairs: set[tuple[str, str]] | None = None,
) -> list[RelationEdge]:
    pairs = select_candidate_pairs(records, max_pairs=max_pairs, skip_pairs=skip_pairs)

    def classify(item: tuple[PaperRecord, PaperRecord, float]) -> RelationEdge | None:
        newer, older, score = item
        if llm is None:
            edge = heuristic_relation(newer, older, score)
        else:
            cache_key = json.dumps(
                {"tag": _llm_cache_tag(llm), "newer": paper_brief(newer), "older": paper_brief(older)},
                ensure_ascii=False,
                sort_keys=True,
            )
            cached = _cache_read(cache_dir, "relations", cache_key)
            if cached is not None:
                edge = _edge_from_llm_data(cached, newer, older)
            else:
                try:
                    data = llm_relation_raw(llm, newer, older)
                except Exception as exc:
                    print(f"[warn] LLM relation failed for {newer.paper_id}->{older.paper_id}: {exc}")
                    edge = heuristic_relation(newer, older, score)
                else:
                    _cache_write(cache_dir, "relations", cache_key, data)
                    edge = _edge_from_llm_data(data, newer, older)
        if not edge or edge.edge_type == "background" or edge.confidence < min_confidence:
            return None
        return edge

    workers = max(1, int(concurrency or 1))
    if llm is not None and workers > 1 and len(pairs) > 1:
        with ThreadPoolExecutor(max_workers=min(workers, len(pairs))) as pool:
            results = list(pool.map(classify, pairs))
    else:
        results = [classify(item) for item in pairs]
    return [edge for edge in results if edge is not None]


def select_candidate_pairs(
    records: list[PaperRecord],
    *,
    max_pairs: int,
    skip_pairs: set[tuple[str, str]] | None = None,
) -> list[tuple[PaperRecord, PaperRecord, float]]:
    if len(records) < 2 or max_pairs <= 0:
        return []
    # Precompute method keys and token sets once per paper (eliminates O(N^2) re-tokenization)
    precomputed = [
        (
            {method_key(m.name) for m in rec.methods},
            tokens(rec.title),
            tokens(rec.abstract),
        )
        for rec in records
    ]
    pairs: list[tuple[PaperRecord, PaperRecord, float]] = []
    total = len(records)
    for i in range(total):
        a = records[i]
        a_methods, a_title, a_abs = precomputed[i]
        for j in range(i + 1, total):
            b = records[j]
            if a.paper_id == b.paper_id:
                continue
            b_methods, b_title, b_abs = precomputed[j]
            shared = len(a_methods & b_methods)
            title_overlap = len(a_title & b_title)
            if not shared and title_overlap < 2:
                continue
            abstract_overlap = len(a_abs & b_abs)
            score = shared * 4 + title_overlap * 0.8 + min(abstract_overlap, 8) * 0.2
            if score > 0:
                newer, older = orient_pair(a, b)
                if skip_pairs and (newer.paper_id, older.paper_id) in skip_pairs:
                    continue
                pairs.append((newer, older, score))

    pairs.sort(key=lambda x: x[2], reverse=True)
    return pairs[:max_pairs]


def orient_pair(a: PaperRecord, b: PaperRecord) -> tuple[PaperRecord, PaperRecord]:
    ay = a.year or 0
    by = b.year or 0
    if ay != by:
        return (a, b) if ay > by else (b, a)
    return (a, b) if a.order > b.order else (b, a)


def pair_score(newer: PaperRecord, older: PaperRecord) -> float:
    new_methods = {method_key(m.name) for m in newer.methods}
    old_methods = {method_key(m.name) for m in older.methods}
    shared = len(new_methods & old_methods)
    title_overlap = len(tokens(newer.title) & tokens(older.title))
    abstract_overlap = len(tokens(newer.abstract) & tokens(older.abstract))
    if not shared and title_overlap < 2:
        # Avoid turning generic abstract overlap such as "efficient" or
        # "model" into a false methodology edge.
        return 0.0
    return shared * 4 + title_overlap * 0.8 + min(abstract_overlap, 8) * 0.2


def heuristic_relation(newer: PaperRecord, older: PaperRecord, score: float) -> RelationEdge | None:
    shared = sorted({method_key(m.name) for m in newer.methods} & {method_key(m.name) for m in older.methods})
    if not shared and score <= 0:
        return None
    return RelationEdge(
        source_id=newer.paper_id,
        target_id=older.paper_id,
        edge_type="extends" if shared else "uses_component",
        bottleneck="Potential methodological continuity inferred from shared terminology.",
        mechanism="Heuristic relation. Rebuild with an LLM for evidence-grounded bottlenecks and mechanisms.",
        dimension="method_continuity",
        confidence=min(0.65, 0.35 + score / 20),
        source_method=shared[0] if shared else "",
        target_method=shared[0] if shared else "",
    )


def llm_relation_raw(llm: LLMClient, newer: PaperRecord, older: PaperRecord) -> dict[str, Any]:
    payload = {
        "newer_paper": paper_brief(newer),
        "older_paper": paper_brief(older),
        "instruction": (
            "Decide whether the newer paper methodologically extends, improves, adapts, "
            "combines, replaces, compares with, or uses a component from the older paper. "
            "Return background if there is no concrete methodology relation."
        ),
    }
    return llm.chat_json(
        [
            {
                "role": "system",
                "content": (
                    "You classify methodology-evolution relations between two papers. "
                    "Return one JSON object: edge_type, confidence, bottleneck, mechanism, "
                    "dimension, method_relation, source_method, target_method. edge_type must "
                    "be extends|improves|replaces|adapts|combines|uses_component|compares|background. "
                    "method_relation, if present, must be variant_of|component_of|specializes|"
                    "combines|optimizes|inspired_by."
                ),
            },
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        temperature=0.0,
        max_tokens=800,
    )


def _edge_from_llm_data(data: dict[str, Any], newer: PaperRecord, older: PaperRecord) -> RelationEdge:
    edge_type = str(data.get("edge_type") or "background").lower()
    if edge_type not in VALID_EDGE_TYPES:
        edge_type = "background"
    method_relation = clean(data.get("method_relation"), 80).lower()
    if method_relation and method_relation not in VALID_METHOD_RELATIONS:
        method_relation = ""
    return RelationEdge(
        source_id=newer.paper_id,
        target_id=older.paper_id,
        edge_type=edge_type,
        bottleneck=clean(data.get("bottleneck"), 700),
        mechanism=clean(data.get("mechanism"), 700),
        dimension=clean(data.get("dimension"), 120),
        confidence=to_float(data.get("confidence"), 0.0),
        source_method=clean(data.get("source_method"), 160),
        target_method=clean(data.get("target_method"), 160),
        method_relation=method_relation,
    )


def llm_relation(llm: LLMClient, newer: PaperRecord, older: PaperRecord) -> RelationEdge | None:
    return _edge_from_llm_data(llm_relation_raw(llm, newer, older), newer, older)


def paper_brief(rec: PaperRecord) -> dict[str, Any]:
    return {
        "paper_id": rec.paper_id,
        "title": rec.title,
        "year": rec.year,
        "abstract": rec.abstract[:1800],
        "contribution": rec.contribution[:800],
        "bottlenecks": rec.bottlenecks[:6],
        "methods": [
            {"name": m.name, "relationship": m.relationship, "description": m.description}
            for m in rec.methods[:12]
        ],
    }
