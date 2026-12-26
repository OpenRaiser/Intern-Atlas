"""Build a local method-evolution graph from paper records."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import hashlib
import json
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

from .db import export_json, write_graph
from .io import extract_venue_from_text, extract_year_from_text, fetch_arxiv_records, load_predefined_edges, load_records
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
    to_int,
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
    heuristic_fallbacks: int = 0
    provenance_counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "db": self.db_path,
            "json": self.json_path,
            "papers": self.papers,
            "methods": self.methods,
            "edges": self.edges,
            "llm_used": self.llm_used,
            "heuristic_fallbacks": self.heuristic_fallbacks,
            "provenance_counts": self.provenance_counts,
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
    return f"v3|{base}|{models}"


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
    replace_db: bool = True,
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
    telemetry_lock = threading.Lock()
    telemetry = {"heuristic_fallbacks": 0}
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
        # Skip undirected pairs so inferred reverse edges cannot create 2-cycles with predefined edges
        predefined_keys = {frozenset((e.source_id, e.target_id)) for e in predefined}
        inferred = infer_relations(
            records,
            llm=llm,
            max_pairs=max_pairs,
            min_confidence=min_confidence,
            concurrency=workers,
            cache_dir=cache_path,
            skip_pairs=predefined_keys,
            telemetry=telemetry,
            telemetry_lock=telemetry_lock,
        )
        edges = predefined + inferred
    finally:
        if llm is not None:
            llm.close()

    provenance_counts: dict[str, int] = {}
    for edge in edges:
        prov = edge.provenance or "unknown"
        provenance_counts[prov] = provenance_counts.get(prov, 0) + 1

    stats = write_graph(out_db, records, edges, replace=replace_db)
    if out_json:
        export_json(out_db, out_json)
    return BuildResult(
        db_path=str(out_db),
        json_path=str(out_json) if out_json else None,
        papers=stats["papers"],
        methods=stats["methods"],
        edges=stats["edges"],
        llm_used=llm is not None,
        heuristic_fallbacks=telemetry["heuristic_fallbacks"],
        provenance_counts=provenance_counts,
    )


def enrich_paper(
    rec: PaperRecord,
    *,
    llm: LLMClient | None,
    max_chars: int,
    cache_dir: Path | None = None,
) -> None:
    if rec.methods and llm is None:
        if rec.year is None and rec.text:
            rec.year = extract_year_from_text(rec.text)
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
    if rec.year is None:
        rec.year = to_int(payload.get("year")) or extract_year_from_text(text)
    if not rec.venue:
        rec.venue = clean(payload.get("venue"), 120) or extract_venue_from_text(text)
    if not rec.authors and payload.get("authors"):
        rec.authors = as_text_list(payload.get("authors"), 20, 120)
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
        "known_year": rec.year,
        "known_abstract": rec.abstract,
        "text": text,
    }
    return llm.chat_json(
        [
            {
                "role": "system",
                "content": (
                    "Extract structured method-evolution metadata from a scientific paper. "
                    "Return one JSON object with title, year (integer or null), venue, authors (list of strings), "
                    "abstract, main_contribution, bottlenecks, and methods. Each method has name, relationship "
                    "(introduces|uses|extends|compares), description, confidence."
                ),
            },
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
        ],
        temperature=0.0,
        max_tokens=1200,
    )


def enrich_heuristic(rec: PaperRecord, text: str) -> None:
    if rec.year is None:
        rec.year = extract_year_from_text(text)
    if not rec.venue:
        rec.venue = extract_venue_from_text(text)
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


def _doi_in_text(doi: str, text_lower: str) -> bool:
    clean_doi = (doi or "").strip().lower()
    if not clean_doi:
        return False
    return bool(re.search(rf"(?<![a-z0-9._/-]){re.escape(clean_doi)}(?![a-z0-9._/-])", text_lower))


def _arxiv_in_text(arxiv_id: str, text_lower: str) -> bool:
    clean_aid = re.sub(r"v\d+$", "", (arxiv_id or "").strip().lower())
    if not clean_aid:
        return False
    return bool(re.search(rf"(?<![0-9]){re.escape(clean_aid)}(?:v\d+)?(?![0-9])", text_lower))


def extract_citation_contexts(citing: PaperRecord, cited: PaperRecord) -> list[dict[str, Any]]:
    """Locate verifiable citation mentions of `cited` inside `citing`'s full text/references."""
    body = citing.text or ""
    refs = citing.references_text or ""
    if not body and not refs:
        return []

    cited_title_norm = re.sub(r"\s+", " ", (cited.title or "").strip().lower())
    cited_short = cited_title_norm.split(":", 1)[0].strip() if ":" in cited_title_norm else cited_title_norm
    cited_arxiv = (cited.external_ids or {}).get("arxiv", "")
    cited_doi = (cited.external_ids or {}).get("doi", "")

    ref_num: str | None = None
    ref_matched = False
    if refs:
        for line in refs.splitlines():
            low = re.sub(r"\s+", " ", line.lower())
            hit = (
                (len(cited_title_norm) >= 16 and cited_title_norm[:48] in low)
                or _arxiv_in_text(cited_arxiv, low)
                or _doi_in_text(cited_doi, low)
            )
            if hit:
                ref_matched = True
                m_num = re.match(r"^\s*\[(\d{1,3})\]", line)
                if m_num:
                    ref_num = m_num.group(1)
                break

    contexts: list[dict[str, Any]] = []
    if body:
        patterns: list[tuple[str, re.Pattern[str]]] = []
        if ref_num:
            patterns.append(("ref_number", re.compile(rf"\[(?:[^\]]*,\s*)?{re.escape(ref_num)}(?:\s*,[^\]]*)?\]")))
        if cited.authors and cited.year:
            surname = cited.authors[0].split()[-1]
            if len(surname) >= 3:
                patterns.append(
                    ("author_year", re.compile(rf"\b{re.escape(surname)}\s+et\s+al\.?\s*\(?{cited.year}\)?", re.IGNORECASE))
                )
        if len(cited_short) >= 4 and len(cited_short) <= 32 and " " not in cited_short:
            patterns.append(("method_mention", re.compile(rf"(?<![A-Za-z0-9]){re.escape(cited_short)}(?![A-Za-z0-9])", re.IGNORECASE)))

        # Split pages if page markers exist
        page_splits = re.split(r"\[Page\s+(\d+)\]\n", body)
        page_entries: list[tuple[int | None, str]] = []
        if len(page_splits) >= 3:
            for idx in range(1, len(page_splits), 2):
                page_entries.append((int(page_splits[idx]), page_splits[idx + 1]))
        else:
            page_entries.append((None, body))

        for match_type, pat in patterns:
            for page_no, ptext in page_entries:
                for m in pat.finditer(ptext):
                    start = max(0, m.start() - 180)
                    end = min(len(ptext), m.end() + 220)
                    snippet = clean(ptext[start:end], 420)
                    if snippet:
                        contexts.append(
                            {
                                "page": page_no,
                                "start": start,
                                "end": end,
                                "quote": snippet,
                                "match_type": match_type,
                                "ref_verified": ref_matched,
                            }
                        )
                    if len(contexts) >= 3:
                        return contexts
    if not contexts and ref_matched:
        contexts.append({"page": None, "quote": f"Matched in References: {cited.title[:160]}", "match_type": "references_entry", "ref_verified": True})
    return contexts


def infer_relations(
    records: list[PaperRecord],
    *,
    llm: LLMClient | None,
    max_pairs: int,
    min_confidence: float,
    concurrency: int = 4,
    cache_dir: Path | None = None,
    skip_pairs: set[frozenset[str]] | set[tuple[str, str]] | None = None,
    telemetry: dict[str, int] | None = None,
    telemetry_lock: threading.Lock | None = None,
) -> list[RelationEdge]:
    pairs = select_candidate_pairs(records, max_pairs=max_pairs, skip_pairs=skip_pairs)

    def _inc_fallback() -> None:
        if telemetry is None:
            return
        if telemetry_lock is not None:
            with telemetry_lock:
                telemetry["heuristic_fallbacks"] = telemetry.get("heuristic_fallbacks", 0) + 1
        else:
            telemetry["heuristic_fallbacks"] = telemetry.get("heuristic_fallbacks", 0) + 1

    def classify(item: tuple[PaperRecord, PaperRecord, float, list[dict[str, Any]], bool]) -> RelationEdge | None:
        newer, older, score, contexts, direction_known = item
        if llm is None:
            edge = heuristic_relation(newer, older, score, contexts=contexts)
        else:
            cache_key = json.dumps(
                {
                    "tag": _llm_cache_tag(llm),
                    "newer": paper_brief(newer),
                    "older": paper_brief(older),
                    "contexts": contexts,
                    "direction_known": direction_known,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            cached = _cache_read(cache_dir, "relations", cache_key)
            if cached is not None:
                edge = _edge_from_llm_data(cached, newer, older, contexts=contexts, direction_known=direction_known)
            else:
                try:
                    data = llm_relation_raw(llm, newer, older, contexts=contexts, direction_known=direction_known)
                except Exception as exc:
                    print(f"[warn] LLM relation failed for {newer.paper_id}->{older.paper_id}: {exc}")
                    _inc_fallback()
                    edge = heuristic_relation(newer, older, score, contexts=contexts)
                else:
                    _cache_write(cache_dir, "relations", cache_key, data)
                    edge = _edge_from_llm_data(data, newer, older, contexts=contexts, direction_known=direction_known)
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
    skip_pairs: set[frozenset[str]] | set[tuple[str, str]] | None = None,
) -> list[tuple[PaperRecord, PaperRecord, float, list[dict[str, Any]], bool]]:
    """Select candidate paper pairs with citation priority and per-paper round-robin fairness."""
    if len(records) < 2 or max_pairs <= 0:
        return []
    skip_undirected: set[frozenset[str]] = set()
    for item in skip_pairs or set():
        if isinstance(item, frozenset):
            skip_undirected.add(item)
        elif isinstance(item, tuple) and len(item) == 2:
            skip_undirected.add(frozenset(item))

    precomputed = [
        (
            {method_key(m.name) for m in rec.methods if method_key(m.name)},
            tokens(rec.title),
            tokens(rec.abstract),
            re.sub(r"\s+", " ", (rec.references_text or "").lower()),
            re.sub(r"\s+", " ", (rec.title or "").strip().lower()),
            (rec.external_ids or {}).get("arxiv", ""),
            (rec.external_ids or {}).get("doi", ""),
        )
        for rec in records
    ]

    def _quick_ref_hit(citing_refs_low: str, cited_title_low: str, cited_arxiv: str, cited_doi: str) -> bool:
        if not citing_refs_low:
            return False
        return (
            (len(cited_title_low) >= 16 and cited_title_low[:48] in citing_refs_low)
            or _arxiv_in_text(cited_arxiv, citing_refs_low)
            or _doi_in_text(cited_doi, citing_refs_low)
        )

    # Collect per-paper candidate lists so a single high-frequency shared method cannot starve
    # later papers via stable-sort head collapse when max_pairs truncates the candidate pool.
    per_paper: dict[str, list[tuple[PaperRecord, PaperRecord, float, list[dict[str, Any]], bool]]] = {
        rec.paper_id: [] for rec in records
    }
    total = len(records)
    for i in range(total):
        a = records[i]
        a_methods, a_title, a_abs, a_refs_low, a_title_low, a_arxiv, a_doi = precomputed[i]
        for j in range(i + 1, total):
            b = records[j]
            if a.paper_id == b.paper_id:
                continue
            if frozenset((a.paper_id, b.paper_id)) in skip_undirected:
                continue
            b_methods, b_title, b_abs, b_refs_low, b_title_low, b_arxiv, b_doi = precomputed[j]
            shared = len(a_methods & b_methods)
            title_overlap = len(a_title & b_title)

            # Cheap O(1) reference pre-check BEFORE scanning full PDF body text
            quick_ab = _quick_ref_hit(a_refs_low, b_title_low, b_arxiv, b_doi)
            quick_ba = _quick_ref_hit(b_refs_low, a_title_low, a_arxiv, a_doi)

            if not shared and title_overlap < 2 and not quick_ab and not quick_ba:
                continue

            ctx_ab = extract_citation_contexts(a, b) if (quick_ab or (a.text and not quick_ba)) else []
            ctx_ba = extract_citation_contexts(b, a) if (quick_ba or (b.text and not quick_ab)) else []
            has_ref_ab = quick_ab or any(c.get("ref_verified") for c in ctx_ab)
            has_ref_ba = quick_ba or any(c.get("ref_verified") for c in ctx_ba)
            abstract_overlap = len(a_abs & b_abs)
            score = shared * 4 + title_overlap * 0.8 + min(abstract_overlap, 8) * 0.2
            if has_ref_ab or has_ref_ba:
                score += 10.0

            if has_ref_ab and not has_ref_ba:
                newer, older, contexts, dir_known = a, b, ctx_ab, True
            elif has_ref_ba and not has_ref_ab:
                newer, older, contexts, dir_known = b, a, ctx_ba, True
            else:
                newer, older, dir_known = orient_pair_checked(a, b)
                contexts = ctx_ab if newer.paper_id == a.paper_id else ctx_ba

            if score > 0:
                entry = (newer, older, score, contexts, dir_known)
                per_paper[newer.paper_id].append(entry)
                per_paper[older.paper_id].append(entry)

    for plist in per_paper.values():
        plist.sort(key=lambda x: (-x[2], x[0].paper_id, x[1].paper_id))

    # Round-robin selection across papers with degree-balanced partner preference
    # so tied shared-method pools cover all papers rather than collapsing into a star hub.
    selected: list[tuple[PaperRecord, PaperRecord, float, list[dict[str, Any]], bool]] = []
    seen_undirected: set[frozenset[str]] = set()
    selected_deg: dict[str, int] = {pid: 0 for pid in per_paper}
    paper_order = sorted(
        per_paper.keys(),
        key=lambda pid: (-(per_paper[pid][0][2] if per_paper[pid] else -1.0), pid),
    )

    round_quota = 0
    while len(selected) < max_pairs:
        progressed = False
        for pid in paper_order:
            if selected_deg[pid] > round_quota:
                continue
            plist = per_paper[pid]
            if not plist:
                continue
            # Scan top-scoring tied band for the least-represented partner first
            best_idx = -1
            best_key: tuple[float, int, str, str] | None = None
            top_band_score: float | None = None
            for idx, cand in enumerate(plist):
                pair_key = frozenset((cand[0].paper_id, cand[1].paper_id))
                if pair_key in seen_undirected:
                    continue
                if top_band_score is None:
                    top_band_score = cand[2]
                elif cand[2] < top_band_score - 1e-6:
                    break
                other = cand[1].paper_id if cand[0].paper_id == pid else cand[0].paper_id
                rank_key = (-cand[2], selected_deg[other], cand[0].paper_id, cand[1].paper_id)
                if best_key is None or rank_key < best_key:
                    best_key = rank_key
                    best_idx = idx
                    if selected_deg[other] == 0:
                        break
            if best_idx >= 0:
                cand = plist[best_idx]
                seen_undirected.add(frozenset((cand[0].paper_id, cand[1].paper_id)))
                selected.append(cand)
                selected_deg[cand[0].paper_id] += 1
                selected_deg[cand[1].paper_id] += 1
                progressed = True
                if len(selected) >= max_pairs:
                    break
        if not progressed:
            if round_quota < max_pairs and any(selected_deg[pid] > round_quota for pid in paper_order):
                round_quota += 1
                continue
            break
        round_quota += 1

    selected.sort(key=lambda x: (-x[2], x[0].paper_id, x[1].paper_id))
    return selected[:max_pairs]


def orient_pair_checked(a: PaperRecord, b: PaperRecord) -> tuple[PaperRecord, PaperRecord, bool]:
    """Orient two papers (newer, older, direction_known) without treating missing years as year 0."""
    if a.year is not None and b.year is not None and a.year != b.year:
        return (a, b, True) if a.year > b.year else (b, a, True)
    # Year missing on either side or equal: direction is NOT guaranteed by timestamp
    ordered = (a, b) if a.order > b.order else (b, a)
    return ordered[0], ordered[1], False


def orient_pair(a: PaperRecord, b: PaperRecord) -> tuple[PaperRecord, PaperRecord]:
    newer, older, _ = orient_pair_checked(a, b)
    return newer, older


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


def heuristic_relation(
    newer: PaperRecord,
    older: PaperRecord,
    score: float,
    *,
    contexts: list[dict[str, Any]] | None = None,
) -> RelationEdge | None:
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
        provenance="heuristic",
        contexts=contexts or [],
    )


def llm_relation_raw(
    llm: LLMClient,
    newer: PaperRecord,
    older: PaperRecord,
    *,
    contexts: list[dict[str, Any]] | None = None,
    direction_known: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "newer_paper": paper_brief(newer),
        "older_paper": paper_brief(older),
        "direction_known": direction_known,
        "instruction": (
            "Decide whether the newer paper methodologically extends, improves, adapts, "
            "combines, replaces, compares with, or uses a component from the older paper. "
            "Return background if there is no concrete methodology relation. "
            "If direction_known is false and the older_paper actually builds on newer_paper, "
            "set direction='reverse'; if unclear, set direction='uncertain'."
        ),
    }
    if contexts:
        payload["citation_contexts"] = [c.get("quote", "") for c in contexts[:3] if c.get("quote")]
    return llm.chat_json(
        [
            {
                "role": "system",
                "content": (
                    "You classify methodology-evolution relations between two papers. "
                    "Return one JSON object: edge_type, confidence, bottleneck, mechanism, tradeoff, "
                    "dimension, method_relation, source_method, target_method, direction (forward|reverse|uncertain). "
                    "edge_type must be extends|improves|replaces|adapts|combines|uses_component|compares|background. "
                    "tradeoff is the new cost, constraint, or limitation introduced by the newer mechanism (empty string if none stated). "
                    "method_relation, if present, must be variant_of|component_of|specializes|"
                    "combines|optimizes|inspired_by."
                ),
            },
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        temperature=0.0,
        max_tokens=900,
    )


def _edge_from_llm_data(
    data: dict[str, Any],
    newer: PaperRecord,
    older: PaperRecord,
    *,
    contexts: list[dict[str, Any]] | None = None,
    direction_known: bool = True,
) -> RelationEdge:
    edge_type = str(data.get("edge_type") or "background").lower()
    if edge_type not in VALID_EDGE_TYPES:
        edge_type = "background"
    direction = str(data.get("direction") or ("forward" if direction_known else "uncertain")).lower()
    src_id, tgt_id = newer.paper_id, older.paper_id
    eff_contexts = list(contexts or [])
    if not direction_known:
        if direction == "reverse":
            src_id, tgt_id = older.paper_id, newer.paper_id
            # Re-fetch contexts for the reversed direction (older citing newer) rather than keeping forward contexts
            eff_contexts = extract_citation_contexts(older, newer) if (older.text or older.references_text) else []
        elif direction != "forward":
            edge_type = "background"
    method_relation = clean(data.get("method_relation"), 80).lower()
    if method_relation and method_relation not in VALID_METHOD_RELATIONS:
        method_relation = ""
    # Only tag llm_grounded when a real in-text citation quote (not synthetic "Matched in References:" or unverified mention) exists
    has_grounding = bool(
        eff_contexts
        and any(
            c.get("quote")
            and c.get("match_type") != "references_entry"
            and (c.get("ref_verified") or c.get("match_type") in {"ref_number", "author_year"})
            for c in eff_contexts
        )
    )
    return RelationEdge(
        source_id=src_id,
        target_id=tgt_id,
        edge_type=edge_type,
        bottleneck=clean(data.get("bottleneck"), 700),
        mechanism=clean(data.get("mechanism"), 700),
        tradeoff=clean(data.get("tradeoff"), 500),
        dimension=clean(data.get("dimension"), 120),
        confidence=to_float(data.get("confidence"), 0.0),
        source_method=clean(data.get("source_method"), 160),
        target_method=clean(data.get("target_method"), 160),
        method_relation=method_relation,
        provenance="llm_grounded" if has_grounding else "llm_abstract_only",
        contexts=eff_contexts,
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
