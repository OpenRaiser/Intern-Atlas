"""Live Atlas Growth Engine (`intern-atlas grow`) & HuggingFace subset slicer (`intern-atlas pull-hf`).

Turns a single seed paper (arXiv ID, DOI, title) or emerging research topic into a
high-signal methodology-evolution graph via:
  1. Multi-source open academic recall (OpenAlex + Semantic Scholar + arXiv).
  2. Zero-LLM 1000 -> 40 Milestone Core Selection (seed-gravity removal, IDF-weighted
     bibliographic coupling / co-citation, community partitioning, momentum & salience
     scoring, competitive seat allocation + MMR deduplication).
  3. Minimal 5-paper "Method Git Log" reading path.
  4. Optional LLM mechanism/bottleneck/trade-off enrichment on the selected core only.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote

import httpx

from .builder import (
    _edge_from_llm_data,
    build_from_sources,
    enrich_heuristic,
    enrich_paper,
    infer_relations,
    llm_relation_raw,
)
from .db import export_json, write_graph
from .io import fetch_arxiv_records, normalize_arxiv_id, parse_arxiv_atom
from .llm import LLMClient, llm_configured
from .models import MethodMention, PaperRecord, RelationEdge
from .util import clean, method_key, paper_id_for, to_int, tokens

OPENALEX_API = "https://api.openalex.org"
S2_API = "https://api.semanticscholar.org/graph/v1"
HF_DATASETS_SERVER = "https://datasets-server.huggingface.co"

_SURVEY_TITLE_RE = re.compile(r"\b(survey|review|overview|taxonomy|tutorial|literature\s+review)\b", re.IGNORECASE)
_PROPOSE_RE = re.compile(
    r"\b(?:we\s+(?:propose|introduce|present|develop)|introducing)\s+([A-Z][A-Za-z0-9.+-]{1,28}(?:\s+[A-Z][A-Za-z0-9.+-]{1,20})?)",
)


@dataclass
class CandidatePaper:
    paper_id: str
    title: str
    abstract: str = ""
    year: int | None = None
    authors: list[str] = field(default_factory=list)
    venue: str = ""
    citation_count: int = 0
    influential_citations: int = 0
    recent_citations: int = 0
    prior_citations: int = 0
    references: list[str] = field(default_factory=list)
    external_ids: dict[str, str] = field(default_factory=dict)
    is_seed: bool = False
    source: str = "openalex"
    cluster_id: int = 0
    milestone_score: float = 0.0
    seat_role: str = ""
    selection_reason: str = ""


def reconstruct_openalex_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not isinstance(inv_index, dict) or not inv_index:
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inv_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int):
                pos_map[pos] = str(word)
    if not pos_map:
        return ""
    return " ".join(pos_map[idx] for idx in sorted(pos_map))


def _norm_title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (title or "").lower())


def _openalex_short_id(raw_id: str) -> str:
    if not raw_id:
        return ""
    return raw_id.rstrip("/").rsplit("/", 1)[-1]


def _candidate_from_openalex(work: dict[str, Any], *, is_seed: bool = False) -> CandidatePaper | None:
    title = clean(work.get("display_name") or work.get("title"), 300)
    if not title:
        return None
    oa_id = _openalex_short_id(str(work.get("id") or ""))
    ids = work.get("ids") or {}
    ext: dict[str, str] = {}
    if oa_id:
        ext["openalex"] = oa_id
    doi = str(work.get("doi") or ids.get("doi") or "").replace("https://doi.org/", "").strip()
    if doi:
        ext["doi"] = doi
    raw_arxiv = ""
    for loc in (work.get("locations") or []):
        if isinstance(loc, dict):
            url = str(loc.get("landing_page_url") or loc.get("pdf_url") or "")
            if "arxiv.org" in url.lower():
                raw_arxiv = normalize_arxiv_id(url)
                if raw_arxiv:
                    ext["arxiv"] = raw_arxiv
                    break

    authors = []
    for auth in (work.get("authorships") or [])[:12]:
        if isinstance(auth, dict):
            nm = clean(((auth.get("author") or {}).get("display_name")), 100)
            if nm:
                authors.append(nm)

    primary_loc = work.get("primary_location") or {}
    source_obj = primary_loc.get("source") or {}
    venue = clean(source_obj.get("display_name"), 120)
    year = to_int(work.get("publication_year"))
    abstract = clean(reconstruct_openalex_abstract(work.get("abstract_inverted_index")), 2200)

    # Compute citation momentum from counts_by_year (latest 1-2 years vs preceding 1-2 years)
    cby = {
        int(item["year"]): int(item.get("cited_by_count") or 0)
        for item in (work.get("counts_by_year") or [])
        if isinstance(item, dict) and item.get("year")
    }
    recent_c = 0
    prior_c = 0
    if cby:
        max_y = max(cby.keys())
        recent_c = cby.get(max_y, 0) + cby.get(max_y - 1, 0)
        prior_c = cby.get(max_y - 2, 0) + cby.get(max_y - 3, 0)

    refs = [_openalex_short_id(r) for r in (work.get("referenced_works") or []) if isinstance(r, str)]
    pid = f"arxiv_{raw_arxiv.replace('/', '_')}" if raw_arxiv else (f"oa_{oa_id}" if oa_id else paper_id_for(title))
    return CandidatePaper(
        paper_id=pid,
        title=title,
        abstract=abstract,
        year=year,
        authors=authors,
        venue=venue,
        citation_count=int(work.get("cited_by_count") or 0),
        recent_citations=recent_c,
        prior_citations=prior_c,
        references=[r for r in refs if r],
        external_ids=ext,
        is_seed=is_seed,
        source="openalex",
    )


def deduplicate_candidates(candidates: list[CandidatePaper]) -> tuple[list[CandidatePaper], dict[str, str]]:
    """Merge preprint + published editions by DOI, arXiv ID, OpenAlex ID, or normalized title."""
    groups: dict[str, CandidatePaper] = {}
    id_remap: dict[str, str] = {}

    def _quality(c: CandidatePaper) -> tuple[int, int, int, int]:
        has_pub = 1 if (c.venue and "arxiv" not in c.venue.lower()) else 0
        has_abs = 1 if len(c.abstract) >= 60 else 0
        return (1 if c.is_seed else 0, has_pub, has_abs, c.citation_count)

    ordered = sorted(candidates, key=_quality, reverse=True)
    alias_to_canon: dict[str, str] = {}

    for c in ordered:
        keys: list[str] = []
        if c.external_ids.get("doi"):
            keys.append("doi:" + c.external_ids["doi"].lower())
        if c.external_ids.get("arxiv"):
            base_aid = re.sub(r"v\d+$", "", c.external_ids["arxiv"].lower())
            keys.append("arxiv:" + base_aid)
        if c.external_ids.get("openalex"):
            keys.append("oa:" + c.external_ids["openalex"].lower())
        tnorm = _norm_title_key(c.title)
        if len(tnorm) >= 18:
            keys.append("title:" + tnorm)

        canon_id: str | None = None
        for k in keys:
            if k in alias_to_canon:
                canon_id = alias_to_canon[k]
                break

        if canon_id is None:
            canon_id = c.paper_id
            groups[canon_id] = c
            for k in keys:
                alias_to_canon[k] = canon_id
            id_remap[c.paper_id] = canon_id
            if c.external_ids.get("openalex"):
                id_remap[c.external_ids["openalex"]] = canon_id
        else:
            existing = groups[canon_id]
            existing.is_seed = existing.is_seed or c.is_seed
            if not existing.abstract and c.abstract:
                existing.abstract = c.abstract
            if existing.year is None and c.year is not None:
                existing.year = c.year
            if not existing.authors and c.authors:
                existing.authors = c.authors
            existing.citation_count = max(existing.citation_count, c.citation_count)
            existing.influential_citations = max(existing.influential_citations, c.influential_citations)
            existing.recent_citations = max(existing.recent_citations, c.recent_citations)
            existing.prior_citations = max(existing.prior_citations, c.prior_citations)
            if c.references:
                seen_r = set(existing.references)
                existing.references.extend(r for r in c.references if r not in seen_r)
            existing.external_ids.update({k: v for k, v in c.external_ids.items() if k not in existing.external_ids})
            id_remap[c.paper_id] = canon_id
            if c.external_ids.get("openalex"):
                id_remap[c.external_ids["openalex"]] = canon_id
            for k in keys:
                alias_to_canon.setdefault(k, canon_id)

    return list(groups.values()), id_remap


def _method_salience_score(c: CandidatePaper, all_texts_lower: list[str]) -> float:
    score = 0.0
    title = c.title or ""
    if _SURVEY_TITLE_RE.search(title):
        return 0.05
    m_colon = re.match(r"^\s*([A-Za-z][A-Za-z0-9.+-]{1,24})\s*:", title)
    method_name = ""
    if m_colon:
        score += 0.45
        method_name = m_colon.group(1).strip()
    m_prop = _PROPOSE_RE.search(c.abstract or "")
    if m_prop:
        score += 0.30
        if not method_name:
            method_name = m_prop.group(1).strip()
    if method_name and len(method_name) >= 3:
        mn_low = method_name.lower()
        reuse = sum(1 for txt in all_texts_lower if mn_low in txt)
        if reuse >= 2:
            score += min(0.35, 0.12 * math.log1p(reuse))
    return min(1.0, max(0.1, score))


def select_milestone_core(
    candidates: list[CandidatePaper],
    *,
    target_papers: int = 40,
    seed_ids: set[str] | None = None,
) -> tuple[list[CandidatePaper], list[tuple[str, str]], dict[str, Any]]:
    """Zero-LLM 1000 -> 40 Milestone Core Selection algorithm.

    1. Deduplicates editions and resolves in-pool directed citation edges.
    2. Computes IDF-weighted bibliographic coupling + co-citation similarity AFTER
       removing shared seed nodes (eliminates mega-paper seed gravity).
    3. Partitions into method schools via mutual-kNN label propagation.
    4. Scores S = 0.30*G + 0.25*I + 0.20*A + 0.25*M and allocates competitive seats
       (backbone, school reps, cross-school bridges, low-citation frontier works)
       with MMR redundancy penalty.
    """
    deduped, id_remap = deduplicate_candidates(candidates)
    if not deduped:
        return [], [], {"clusters": {}, "reading_path": []}

    by_id = {c.paper_id: c for c in deduped}
    seeds = set(seed_ids or set()) | {c.paper_id for c in deduped if c.is_seed}

    # Build directed citation edges inside candidate pool (citing -> cited)
    in_pool_edges: set[tuple[str, str]] = set()
    ref_sets: dict[str, set[str]] = {}
    cited_by: dict[str, set[str]] = defaultdict(set)
    ref_df: Counter[str] = Counter()

    for c in deduped:
        rset: set[str] = set()
        for raw_ref in c.references:
            mapped = id_remap.get(raw_ref, raw_ref)
            if mapped == c.paper_id:
                continue
            rset.add(mapped)
            if mapped in by_id:
                in_pool_edges.add((c.paper_id, mapped))
                cited_by[mapped].add(c.paper_id)
        ref_sets[c.paper_id] = rset
        for r in rset:
            if r not in seeds:
                ref_df[r] += 1

    n_total = max(2, len(deduped))
    # Seed-gravity-free IDF bibliographic coupling + co-citation similarity
    non_seed_refs: dict[str, set[str]] = {
        pid: {r for r in rset if r not in seeds}
        for pid, rset in ref_sets.items()
    }
    tok_sets: dict[str, set[str]] = {
        c.paper_id: tokens(f"{c.title} {c.abstract[:600]}") for c in deduped
    }
    ref_idf: dict[str, float] = {
        r: math.log((n_total + 1.0) / (df_val + 1.0))
        for r, df_val in ref_df.items()
    }
    ref_norms: dict[str, float] = {
        pid: math.sqrt(sum(ref_idf.get(r, 0.0) ** 2 for r in rset))
        for pid, rset in non_seed_refs.items()
    }
    sim_cache: dict[tuple[str, str], float] = {}

    def _pair_sim(a: str, b: str) -> float:
        if a == b:
            return 1.0
        key = (a, b) if a < b else (b, a)
        cached = sim_cache.get(key)
        if cached is not None:
            return cached
        ra, rb = non_seed_refs.get(a, set()), non_seed_refs.get(b, set())
        bc = 0.0
        if ra and rb:
            inter = ra & rb
            if inter:
                # True cosine similarity over IDF-weighted reference vectors (strictly in [0, 1])
                num = sum(ref_idf.get(r, 0.0) ** 2 for r in inter)
                da = ref_norms.get(a, 0.0)
                db = ref_norms.get(b, 0.0)
                bc = min(1.0, num / (da * db)) if da > 0 and db > 0 else 0.0
        ca, cb = cited_by.get(a, set()) - seeds, cited_by.get(b, set()) - seeds
        cc = (len(ca & cb) / math.sqrt(len(ca) * len(cb))) if (ca and cb and (ca & cb)) else 0.0
        ta, tb = tok_sets[a], tok_sets[b]
        lex = (len(ta & tb) / max(1, len(ta | tb))) if (ta and tb) else 0.0
        val = 0.50 * bc + 0.30 * cc + 0.20 * lex
        sim_cache[key] = val
        return val

    # Mutual Top-8 neighbor graph via inverted-index candidate pruning (avoids blind O(N^2) on 1000+ pools)
    pids = [c.paper_id for c in deduped]
    neighbors: dict[str, list[tuple[str, float]]] = {pid: [] for pid in pids}
    candidate_pairs: set[tuple[str, str]] = set()
    if len(pids) <= 180:
        for i, a in enumerate(pids):
            for j in range(i + 1, len(pids)):
                candidate_pairs.add((a, pids[j]))
    else:
        inv_refs: dict[str, list[str]] = defaultdict(list)
        inv_cites: dict[str, list[str]] = defaultdict(list)
        inv_toks: dict[str, list[str]] = defaultdict(list)
        for pid in pids:
            for r in non_seed_refs.get(pid, ()):
                inv_refs[r].append(pid)
            for cp in (cited_by.get(pid, set()) - seeds):
                inv_cites[cp].append(pid)
            for t in tok_sets.get(pid, ()):
                inv_toks[t].append(pid)
        max_bucket = max(40, int(len(pids) * 0.25))
        for posting in (*inv_refs.values(), *inv_cites.values(), *inv_toks.values()):
            if 2 <= len(posting) <= max_bucket:
                for i in range(len(posting)):
                    a = posting[i]
                    for j in range(i + 1, len(posting)):
                        b = posting[j]
                        candidate_pairs.add((a, b) if a < b else (b, a))

    for a, b in candidate_pairs:
        sim = _pair_sim(a, b)
        if sim > 0.04:
            neighbors[a].append((b, sim))
            neighbors[b].append((a, sim))
    top_k_map: dict[str, dict[str, float]] = {}
    for pid, nlist in neighbors.items():
        nlist.sort(key=lambda x: (-x[1], x[0]))
        top_k_map[pid] = dict(nlist[:8])

    # Label propagation on mutual-kNN graph (deterministic, zero extra deps)
    labels = {pid: idx for idx, pid in enumerate(pids)}
    for _ in range(8):
        changed = False
        for pid in pids:
            scores_by_lbl: dict[int, float] = defaultdict(float)
            for nb, w in top_k_map[pid].items():
                if pid in top_k_map.get(nb, {}):
                    scores_by_lbl[labels[nb]] += w
            if scores_by_lbl:
                best_lbl = max(scores_by_lbl.items(), key=lambda kv: (kv[1], -kv[0]))[0]
                if best_lbl != labels[pid]:
                    labels[pid] = best_lbl
                    changed = True
        if not changed:
            break

    # Renumber clusters densely (0, 1, 2, ...)
    cluster_remap: dict[int, int] = {}
    for c in deduped:
        raw_l = labels[c.paper_id]
        if raw_l not in cluster_remap:
            cluster_remap[raw_l] = len(cluster_remap)
        c.cluster_id = cluster_remap[raw_l]

    # Compute 4 normalized milestone components: G, I, A, M
    all_texts_lower = [f"{c.title} {c.abstract}".lower() for c in deduped]
    max_deg = max(1.0, max(sum(top_k_map[p].values()) for p in pids))
    max_imp = max(
        1.0,
        max(
            (c.influential_citations * 2.0 + len(cited_by[c.paper_id]) * 3.0 + math.log1p(c.citation_count))
            for c in deduped
        ),
    )
    max_mom = max(
        1.0,
        max(math.log((c.recent_citations + 1.0) / (c.prior_citations + 1.0) + 1.0) for c in deduped),
    )
    years_present = [c.year for c in deduped if c.year is not None]
    latest_year = max(years_present) if years_present else 2026

    bridge_cross_count: dict[str, int] = {}
    bridge_score: dict[str, float] = {}
    for c in deduped:
        pid = c.paper_id
        g_val = sum(top_k_map[pid].values()) / max_deg
        imp_raw = c.influential_citations * 2.0 + len(cited_by[pid]) * 3.0 + math.log1p(c.citation_count)
        i_val = imp_raw / max_imp
        mom_raw = math.log((c.recent_citations + 1.0) / (c.prior_citations + 1.0) + 1.0)
        a_val = max(0.0, mom_raw / max_mom)
        m_val = _method_salience_score(c, all_texts_lower)

        # Penalize pure surveys so methodology milestones win seats
        survey_penalty = 0.45 if _SURVEY_TITLE_RE.search(c.title) else 1.0
        c.milestone_score = round((0.30 * g_val + 0.25 * i_val + 0.20 * a_val + 0.25 * m_val) * survey_penalty, 4)

        # Cross-cluster bridge strength: connects distinct clusters
        nb_clusters = {by_id[nb].cluster_id for nb in top_k_map[pid] if nb in by_id}
        nb_clusters.discard(c.cluster_id)
        bridge_cross_count[pid] = len(nb_clusters)
        bridge_score[pid] = min(1.0, len(nb_clusters) / 3.0) + 0.2 * c.milestone_score

    if len(deduped) <= target_papers:
        selected = sorted(deduped, key=lambda x: (-x.milestone_score, x.paper_id))
        for c in selected:
            c.seat_role = "seed" if c.paper_id in seeds else "milestone"
            c.selection_reason = f"Selected in full pool (score={c.milestone_score:.2f})"
    else:
        # Competitive seat allocation (ratios: 20% backbone/seeds, 50% school reps, 15% bridges, 15% fresh frontier)
        seat_backbone = max(2, round(target_papers * 0.20))
        seat_schools = max(4, round(target_papers * 0.50))
        seat_bridges = max(2, round(target_papers * 0.15))
        seat_frontier = max(2, target_papers - seat_backbone - seat_schools - seat_bridges)

        selected_map: dict[str, CandidatePaper] = {}

        def _mmr_pick(
            pool: list[CandidatePaper],
            limit: int,
            role: str,
            reason_fn,
            *,
            score_fn=None,
        ) -> None:
            picked = 0
            rem = [c for c in pool if c.paper_id not in selected_map]
            eff_score = score_fn or (lambda c: c.milestone_score)
            while rem and picked < limit and len(selected_map) < target_papers:
                best_c = None
                best_val = -1e9
                for cand in rem:
                    max_sim = max((_pair_sim(cand.paper_id, s) for s in selected_map), default=0.0)
                    val = eff_score(cand) - 0.35 * max_sim
                    if val > best_val:
                        best_val = val
                        best_c = cand
                if best_c is None:
                    break
                best_c.seat_role = role
                best_c.selection_reason = reason_fn(best_c)
                selected_map[best_c.paper_id] = best_c
                rem = [x for x in rem if x.paper_id != best_c.paper_id]
                picked += 1

        # 1. Guarantee explicit seeds first, then fill foundational backbone
        seed_pool = sorted(
            [c for c in deduped if c.paper_id in seeds],
            key=lambda c: (-len(cited_by[c.paper_id]), -c.milestone_score, c.paper_id),
        )
        for sc in seed_pool[:seat_backbone]:
            if len(selected_map) >= target_papers:
                break
            sc.seat_role = "seed"
            sc.selection_reason = "Explicit seed anchor"
            selected_map[sc.paper_id] = sc

        rem_backbone = max(0, seat_backbone - len(selected_map))
        if rem_backbone > 0:
            backbone_pool = sorted(
                deduped,
                key=lambda c: (len(cited_by[c.paper_id]), c.milestone_score),
                reverse=True,
            )
            _mmr_pick(
                backbone_pool,
                rem_backbone,
                "backbone",
                lambda c: "Foundational backbone",
                score_fn=lambda c: 0.6 * c.milestone_score + 0.4 * (len(cited_by[c.paper_id]) / max(1, len(deduped))),
            )

        # 2. One guaranteed representative per cluster, then MMR across school leaders
        by_cluster: dict[int, list[CandidatePaper]] = defaultdict(list)
        for c in deduped:
            by_cluster[c.cluster_id].append(c)
        for clist in by_cluster.values():
            clist.sort(key=lambda c: (-c.milestone_score, c.paper_id))
        cluster_heads = [clist[0] for _, clist in sorted(by_cluster.items(), key=lambda kv: -len(kv[1]))]
        _mmr_pick(cluster_heads, min(seat_schools, len(cluster_heads)), "school_rep", lambda c: f"Representative of school #{c.cluster_id}")
        school_rem = sorted(deduped, key=lambda c: (-c.milestone_score, c.paper_id))
        _mmr_pick(school_rem, max(0, seat_schools - len([x for x in selected_map.values() if x.seat_role == "school_rep"])), "school_rep", lambda c: f"High-impact milestone in school #{c.cluster_id}")

        # 3. Genuine cross-cluster bridges only (bridge_cross_count >= 1)
        bridge_pool = sorted(
            [c for c in deduped if bridge_cross_count.get(c.paper_id, 0) >= 1],
            key=lambda c: (-bridge_score[c.paper_id], -c.milestone_score, c.paper_id),
        )
        _mmr_pick(
            bridge_pool,
            seat_bridges,
            "bridge",
            lambda c: f"Cross-branch bridge connecting {bridge_cross_count.get(c.paper_id, 0) + 1} schools",
            score_fn=lambda c: bridge_score[c.paper_id],
        )

        # 4. Recent frontier works (eligible even with 0 citations!)
        frontier_pool = sorted(
            [c for c in deduped if (c.year or 0) >= latest_year - 1],
            key=lambda c: (-c.milestone_score, -(c.year or 0), c.paper_id),
        )
        _mmr_pick(frontier_pool, seat_frontier, "frontier", lambda c: f"Recent {c.year or ''} frontier work")

        # Fill any leftover slots by top milestone score
        if len(selected_map) < target_papers:
            _mmr_pick(school_rem, target_papers - len(selected_map), "milestone", lambda c: "Top milestone fill")
        selected = list(selected_map.values())

    selected_ids = {c.paper_id for c in selected}
    kept_edges = sorted(e for e in in_pool_edges if e[0] in selected_ids and e[1] in selected_ids)

    # Build minimal 5-paper "Read Only 5 Papers" curated path
    reading_path = compute_reading_path(selected, kept_edges, seeds=seeds)
    clusters_summary: dict[str, list[str]] = defaultdict(list)
    for c in selected:
        clusters_summary[f"school_{c.cluster_id}"].append(c.paper_id)

    return selected, kept_edges, {
        "total_candidates": len(deduped),
        "selected_count": len(selected),
        "citation_edges": len(kept_edges),
        "clusters": dict(clusters_summary),
        "reading_path": reading_path,
    }


def compute_reading_path(
    selected: list[CandidatePaper],
    citation_edges: list[tuple[str, str]],
    *,
    seeds: set[str] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Select an ordered 5-paper minimal reading path spanning origin -> forks -> frontier."""
    if not selected:
        return []
    seeds = seeds or set()
    in_deg = Counter(tgt for _, tgt in citation_edges)
    picked: list[CandidatePaper] = []
    picked_ids: set[str] = set()

    def _take(pool: list[CandidatePaper], role: str) -> None:
        for c in pool:
            if c.paper_id not in picked_ids and len(picked) < limit:
                picked_ids.add(c.paper_id)
                picked.append(c)
                c.selection_reason = c.selection_reason or role
                return

    # 1. Earliest foundational anchor
    _take(sorted(selected, key=lambda c: (c.year or 9999, -in_deg[c.paper_id], -c.milestone_score)), "Foundational origin")
    # 2. Seed or highest in-pool citation hub
    _take(sorted(selected, key=lambda c: (1 if c.paper_id in seeds else 0, in_deg[c.paper_id], c.milestone_score), reverse=True), "Core hub / seed")
    # 3. Cross-branch bridge
    _take([c for c in selected if c.seat_role == "bridge"] + sorted(selected, key=lambda c: -c.milestone_score), "Cross-branch fork")
    # 4. High-momentum challenger
    _take(sorted(selected, key=lambda c: (c.recent_citations, c.milestone_score), reverse=True), "High-momentum challenger")
    # 5. Latest frontier paper
    _take(sorted(selected, key=lambda c: (c.year or 0, c.milestone_score), reverse=True), "Latest frontier")

    picked.sort(key=lambda c: (c.year or 9999, -c.milestone_score))
    return [
        {
            "step": idx + 1,
            "paper_id": c.paper_id,
            "title": c.title,
            "year": c.year,
            "venue": c.venue,
            "role": c.seat_role or "milestone",
            "why": c.selection_reason,
        }
        for idx, c in enumerate(picked)
    ]


def fetch_live_candidates(
    *,
    topic: str | None = None,
    seed: str | None = None,
    max_candidates: int = 240,
    timeout_seconds: float = 20.0,
) -> tuple[list[CandidatePaper], set[str]]:
    """Fetch real papers + citation links from OpenAlex and arXiv (free, no key needed)."""
    headers = {"User-Agent": "Intern-Atlas/0.2 (https://github.com/OpenRaiser/Intern-Atlas)"}
    candidates: list[CandidatePaper] = []
    seed_ids: set[str] = set()

    with httpx.Client(timeout=timeout_seconds, headers=headers, follow_redirects=True) as client:
        seed_oa_ids: list[str] = []

        # 1. Resolve explicit seed (arXiv ID, DOI, or title)
        if seed:
            seed_clean = seed.strip()
            aid = normalize_arxiv_id(seed_clean)
            if re.match(r"^\d{4}\.\d{4,5}", aid):
                try:
                    recs = fetch_arxiv_records([aid], timeout_seconds=timeout_seconds)
                    if recs:
                        r0 = recs[0]
                        cand = CandidatePaper(
                            paper_id=r0.paper_id,
                            title=r0.title,
                            abstract=r0.abstract,
                            year=r0.year,
                            authors=r0.authors,
                            venue="arXiv",
                            external_ids={"arxiv": aid},
                            is_seed=True,
                            source="arxiv",
                        )
                        candidates.append(cand)
                        seed_ids.add(cand.paper_id)
                        seed_clean = r0.title
                except Exception:
                    pass
            try:
                doi_match = re.match(r"^(?:https?://doi\.org/|doi:)?(10\.\d{4,9}/\S+)$", seed_clean, re.IGNORECASE)
                if doi_match:
                    doi_val = doi_match.group(1)
                    res = client.get(f"{OPENALEX_API}/works/https://doi.org/{quote(doi_val, safe='/')}")
                    works_hit = [res.json()] if res.status_code == 200 and isinstance(res.json(), dict) else []
                else:
                    res = client.get(
                        f"{OPENALEX_API}/works",
                        params={"search": seed_clean, "per-page": "3"},
                    )
                    works_hit = (res.json().get("results") or [])[:1] if res.status_code == 200 else []
                for w in works_hit:
                    c = _candidate_from_openalex(w, is_seed=True)
                    if c:
                        candidates.append(c)
                        seed_ids.add(c.paper_id)
                        if c.external_ids.get("openalex"):
                            seed_oa_ids.append(c.external_ids["openalex"])
            except Exception:
                pass

        # 2. Topic search on OpenAlex (top relevant + high-impact anchors)
        if topic:
            try:
                per_page = min(100, max(30, max_candidates // 2))
                res = client.get(
                    f"{OPENALEX_API}/works",
                    params={"search": topic.strip(), "per-page": str(per_page)},
                )
                if res.status_code == 200:
                    works = res.json().get("results") or []
                    for idx, w in enumerate(works):
                        c = _candidate_from_openalex(w, is_seed=(idx < 3 and not seed))
                        if c:
                            candidates.append(c)
                            if idx < 3 and not seed and c.external_ids.get("openalex"):
                                seed_ids.add(c.paper_id)
                                seed_oa_ids.append(c.external_ids["openalex"])
            except Exception:
                pass

            # Complement with latest arXiv preprints for fresh 2025-2026 coverage
            try:
                ax_res = client.get(
                    "https://export.arxiv.org/api/query",
                    params={
                        "search_query": f'all:"{topic.strip()}"',
                        "sortBy": "submittedDate",
                        "sortOrder": "descending",
                        "max_results": "20",
                    },
                )
                if ax_res.status_code == 200:
                    for r in parse_arxiv_atom(ax_res.text):
                        candidates.append(
                            CandidatePaper(
                                paper_id=r.paper_id,
                                title=r.title,
                                abstract=r.abstract,
                                year=r.year,
                                authors=r.authors,
                                venue="arXiv",
                                external_ids={"arxiv": r.paper_id.replace("arxiv_", "")},
                                source="arxiv",
                            )
                        )
            except Exception:
                pass

        # 3. Expand citing works (descendants) and referenced works (ancestors) for seed OpenAlex IDs
        for oa_id in seed_oa_ids[:3]:
            try:
                cit_res = client.get(
                    f"{OPENALEX_API}/works",
                    params={
                        "filter": f"cites:{oa_id}",
                        "sort": "cited_by_count:desc",
                        "per-page": str(min(60, max(20, max_candidates // 3))),
                    },
                )
                if cit_res.status_code == 200:
                    for w in cit_res.json().get("results") or []:
                        c = _candidate_from_openalex(w)
                        if c:
                            candidates.append(c)
            except Exception:
                pass

            # Also pull recent citing works (velocity / frontier!)
            try:
                rec_res = client.get(
                    f"{OPENALEX_API}/works",
                    params={
                        "filter": f"cites:{oa_id}",
                        "sort": "publication_date:desc",
                        "per-page": "25",
                    },
                )
                if rec_res.status_code == 200:
                    for w in rec_res.json().get("results") or []:
                        c = _candidate_from_openalex(w)
                        if c:
                            candidates.append(c)
            except Exception:
                pass

        # 4. Expand upstream ancestors (referenced_works of seeds) via OpenAlex batch filter
        seed_ref_ids: list[str] = []
        seen_seed_refs: set[str] = set()
        for cand in candidates:
            if cand.is_seed and cand.references:
                for ref_oa in cand.references[:25]:
                    if ref_oa.startswith("W") and ref_oa not in seen_seed_refs:
                        seen_seed_refs.add(ref_oa)
                        seed_ref_ids.append(ref_oa)
                    if len(seed_ref_ids) >= 40:
                        break
        if seed_ref_ids:
            try:
                anc_res = client.get(
                    f"{OPENALEX_API}/works",
                    params={
                        "filter": "openalex:" + "|".join(seed_ref_ids[:40]),
                        "per-page": "40",
                    },
                )
                if anc_res.status_code == 200:
                    for w in anc_res.json().get("results") or []:
                        c = _candidate_from_openalex(w)
                        if c:
                            candidates.append(c)
            except Exception:
                pass

        # 5. Best-effort Semantic Scholar batch enrichment for influentialCitationCount (non-fatal)
        s2_targets: list[tuple[str, CandidatePaper]] = []
        for c in candidates[:60]:
            if c.external_ids.get("arxiv"):
                s2_targets.append((f"ARXIV:{re.sub(r'v\\d+$', '', c.external_ids['arxiv'])}", c))
            elif c.external_ids.get("doi"):
                s2_targets.append((f"DOI:{c.external_ids['doi']}", c))
        if s2_targets:
            try:
                s2_res = client.post(
                    f"{S2_API}/paper/batch",
                    params={"fields": "influentialCitationCount,citationCount"},
                    json={"ids": [sid for sid, _ in s2_targets]},
                    timeout=min(timeout_seconds, 8.0),
                )
                if s2_res.status_code == 200 and isinstance(s2_res.json(), list):
                    for (_, cand), item in zip(s2_targets, s2_res.json()):
                        if isinstance(item, dict):
                            cand.influential_citations = max(
                                cand.influential_citations,
                                int(item.get("influentialCitationCount") or 0),
                            )
                            cand.citation_count = max(
                                cand.citation_count,
                                int(item.get("citationCount") or 0),
                            )
            except Exception:
                pass

    return candidates, seed_ids


def grow_atlas(
    *,
    topic: str | None = None,
    seed: str | None = None,
    out_db: str | Path,
    out_json: str | Path | None = None,
    target_papers: int = 40,
    use_llm: bool = True,
    max_candidates: int = 240,
    cache_dir: str | Path | None = None,
    candidates_override: list[CandidatePaper] | None = None,
    seed_ids_override: set[str] | None = None,
) -> dict[str, Any]:
    """Grow a live methodology-evolution SQLite graph from a seed paper or topic."""
    if not topic and not seed and candidates_override is None:
        raise ValueError("Provide --topic, --seed, or candidates_override.")

    if candidates_override is not None:
        raw_cands = candidates_override
        seed_ids = set(seed_ids_override or set())
    else:
        raw_cands, seed_ids = fetch_live_candidates(
            topic=topic,
            seed=seed,
            max_candidates=max_candidates,
        )

    if not raw_cands:
        raise RuntimeError("No candidate papers returned from open academic APIs.")

    selected, citation_edges, meta = select_milestone_core(
        raw_cands,
        target_papers=target_papers,
        seed_ids=seed_ids,
    )

    records: list[PaperRecord] = []
    for idx, c in enumerate(selected):
        rec = PaperRecord(
            paper_id=c.paper_id,
            title=c.title,
            abstract=c.abstract,
            year=c.year,
            authors=c.authors,
            venue=c.venue,
            external_ids=c.external_ids,
            order=idx,
        )
        records.append(rec)

    cache_path = Path(cache_dir) if cache_dir else None
    llm = LLMClient() if use_llm and llm_configured() else None
    try:
        for rec in records:
            enrich_paper(rec, llm=llm, max_chars=8000, cache_dir=cache_path)

        # Turn real bibliographic citation edges into typed evolution edges.
        # When an LLM is configured, classify the real citation edges FIRST so they receive
        # real bottleneck/mechanism/tradeoff extraction instead of static template strings!
        rec_by_id = {r.paper_id: r for r in records}
        edges: list[RelationEdge] = []
        seen_pairs: set[frozenset[str]] = set()
        for src_id, tgt_id in citation_edges:
            if src_id not in rec_by_id or tgt_id not in rec_by_id:
                continue
            pair_key = frozenset((src_id, tgt_id))
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)
            src_r, tgt_r = rec_by_id[src_id], rec_by_id[tgt_id]
            shared = sorted(
                {method_key(m.name) for m in src_r.methods} & {method_key(m.name) for m in tgt_r.methods}
            )
            if llm is not None:
                try:
                    data = llm_relation_raw(llm, src_r, tgt_r, direction_known=True)
                    edge = _edge_from_llm_data(data, src_r, tgt_r, direction_known=True)
                    if edge and edge.edge_type != "background" and edge.confidence >= 0.35:
                        edge.provenance = "citation_llm"
                        edges.append(edge)
                        continue
                except Exception:
                    pass
            edges.append(
                RelationEdge(
                    source_id=src_id,
                    target_id=tgt_id,
                    edge_type="extends" if shared else "uses_component",
                    bottleneck=f"Cited predecessor ({tgt_r.title[:100]}) in live citation graph.",
                    mechanism=f"{src_r.title[:120]} builds on or references this work"
                    + (f" via shared method '{shared[0]}'." if shared else "."),
                    dimension="citation_lineage",
                    confidence=0.78 if shared else 0.62,
                    source_method=shared[0] if shared else "",
                    target_method=shared[0] if shared else "",
                    provenance="citation_structural",
                )
            )

        # If citation edges are sparse (e.g. brand-new arXiv preprints not yet indexed in OpenAlex),
        # supplement via infer_relations (LLM or heuristic)
        if llm is not None or len(edges) < max(3, len(records) // 4):
            inferred = infer_relations(
                records,
                llm=llm,
                max_pairs=min(80, max(20, len(records) * 2)),
                min_confidence=0.35,
                cache_dir=cache_path,
                skip_pairs=seen_pairs,
            )
            edges.extend(inferred)
    finally:
        if llm is not None:
            llm.close()

    if not records:
        raise ValueError(
            f"No papers matched query {query!r} in {local_source or dataset}; existing database was not modified."
        )

    stats = write_graph(out_db, records, edges, replace=True)
    if out_json:
        export_json(out_db, out_json)

    return {
        "db": str(out_db),
        "json": str(out_json) if out_json else None,
        "topic": topic,
        "seed": seed,
        "llm_used": llm is not None,
        **stats,
        **meta,
    }


def pull_hf_subset(
    *,
    query: str,
    out_db: str | Path,
    dataset: str = "OpenRaiser/Intern-Atlas",
    max_papers: int = 100,
    local_source: str | Path | None = None,
    timeout_seconds: float = 25.0,
) -> dict[str, Any]:
    """Slice a topic-focused local SQLite subgraph from HuggingFace OpenRaiser/Intern-Atlas (or local JSON/JSONL mirror)."""
    q_terms = tokens(query)
    q_low = (query or "").strip().lower()
    records: list[PaperRecord] = []
    edges: list[RelationEdge] = []

    if local_source is not None:
        src_path = Path(local_source)
        raw_text = src_path.read_text(encoding="utf-8")
        if src_path.suffix.lower() == ".jsonl":
            rows = [json.loads(line) for line in raw_text.splitlines() if line.strip()]
            raw_edges = []
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get("edges"), list):
                    raw_edges.extend(row["edges"])
        else:
            parsed = json.loads(raw_text)
            rows = parsed.get("papers") if isinstance(parsed, dict) else parsed
            raw_edges = parsed.get("edges", []) if isinstance(parsed, dict) else []
    else:
        # Query HuggingFace Datasets Server /search endpoint (zero full-dataset download!)
        with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
            res = client.get(
                f"{HF_DATASETS_SERVER}/search",
                params={
                    "dataset": dataset,
                    "config": "default",
                    "split": "train",
                    "query": query,
                    "length": str(min(100, max_papers)),
                },
            )
            res.raise_for_status()
            payload = res.json()
            rows = [item.get("row") for item in (payload.get("rows") or []) if isinstance(item, dict) and isinstance(item.get("row"), dict)]
            raw_edges = []

    matched_ids: set[str] = set()
    for idx, row in enumerate(rows or []):
        if not isinstance(row, dict):
            continue
        title = clean(row.get("title") or row.get("paper_title"), 300)
        abstract = clean(row.get("abstract") or row.get("summary"), 2200)
        hay = f"{title} {abstract}".lower()
        if local_source is not None and q_low:
            if q_low not in hay and not (q_terms and (q_terms & tokens(hay))):
                continue
        pid = str(row.get("paper_id") or row.get("internal_id") or row.get("id") or paper_id_for(title or f"hf_{idx}"))
        rec = PaperRecord(
            paper_id=pid,
            title=title or pid,
            abstract=abstract,
            year=to_int(row.get("year")),
            authors=list(row.get("authors") or []) if isinstance(row.get("authors"), list) else [],
            venue=clean(row.get("venue"), 120),
            order=idx,
        )
        for m in (row.get("methods") or []):
            if isinstance(m, str) and m.strip():
                rec.methods.append(MethodMention(name=clean(m, 120), relationship="uses"))
            elif isinstance(m, dict) and m.get("name"):
                rec.methods.append(
                    MethodMention(
                        name=clean(m["name"], 120),
                        relationship=str(m.get("relationship") or "uses"),
                        description=clean(m.get("description"), 400),
                    )
                )
        if not rec.methods:
            enrich_heuristic(rec, f"{rec.title}\n{rec.abstract}")
        records.append(rec)
        matched_ids.add(pid)
        if len(records) >= max_papers:
            break

    for e in raw_edges:
        if not isinstance(e, dict):
            continue
        src = str(e.get("source_id") or e.get("source_paper_id") or "")
        tgt = str(e.get("target_id") or e.get("target_paper_id") or "")
        if src in matched_ids and tgt in matched_ids and src != tgt:
            edges.append(
                RelationEdge(
                    source_id=src,
                    target_id=tgt,
                    edge_type=str(e.get("edge_type") or "extends"),
                    bottleneck=clean(e.get("bottleneck"), 700),
                    mechanism=clean(e.get("mechanism"), 700),
                    tradeoff=clean(e.get("tradeoff"), 500),
                    dimension=clean(e.get("dimension"), 120),
                    confidence=float(e.get("confidence") or 0.8),
                    provenance=str(e.get("provenance") or "hf_dataset"),
                )
            )

    if not records:
        raise ValueError(
            f"No papers matched query {query!r} in {local_source or dataset}; existing database was not modified."
        )

    stats = write_graph(out_db, records, edges, replace=True)
    return {"db": str(out_db), "dataset": dataset, "query": query, **stats}
