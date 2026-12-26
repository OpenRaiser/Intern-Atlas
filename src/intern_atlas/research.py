"""Unified Research Decision Engine for Intern Atlas.

Powers CLI, FastAPI, MCP composite tools, and the interactive Web Canvas through one
shared `ResearchCase` abstraction:
  1. `prior_art_radar`: 5-slot idea decomposition, 3-tier collision detection (never
     splicing two unrelated papers into a fake collision), and Reviewer-2 must-cite
     baseline set-cover.
  2. `frontier_gaps`: Technical-debt ledger over edge trade-offs + veto-first cross-branch
     mechanism recombination with minimal falsification experiments.
  3. `export_paper_pack`: Contribution-edge comparison matrix (Markdown/CSV/LaTeX booktabs),
     bottleneck-structured Related Work skeleton, clean deduplicated BibTeX, and Mermaid DAG.
  4. `atlas_landscape`: School grouping, foundational vs frontier works, and 5-paper reading path.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Any

from .db import edge_summary, paper_summary
from .evidence import method_mentions_by_paper
from .util import LINEAGE_EDGE_TYPES, clean, method_key, tokens


_DOMAIN_CUES = {
    "video", "image", "vision", "protein", "molecule", "graph", "audio", "speech",
    "code", "coding", "agent", "agentic", "llm", "language", "multimodal", "diffusion",
    "reasoning", "serving", "inference", "training", "finetuning", "fine-tuning",
    "long-context", "retrieval", "rag", "robotics", "world", "3d", "medical",
}
_OBJECT_CUES = {
    "attention", "kv", "cache", "kv-cache", "kvcache", "token", "tokens", "weights",
    "gradient", "gradients", "adapter", "adapters", "lora", "convolution", "conv",
    "embedding", "rope", "reward", "policy", "advantage", "clip", "sampling", "router",
    "moe", "expert", "patch", "patches", "sequence", "context", "trajectory", "memory",
}
_BOTTLENECK_CUES = {
    "memory", "hbm", "bandwidth", "latency", "speed", "throughput", "flops", "cost",
    "quadratic", "o(n^2)", "collapse", "degradation", "fragmentation", "variance",
    "bias", "overfitting", "hallucination", "stability", "scaling", "quality", "accuracy",
    "compute", "budget", "entropy", "length", "显存", "带宽", "延迟", "吞吐", "坍缩", "方差",
}
_CONSTRAINT_CUES = {
    "zero-shot", "training-free", "without retraining", "exact", "lossless", "online",
    "real-time", "single-gpu", "4-bit", "8-bit", "fp8", "int4", "quantized", "frozen",
    "parameter-efficient", "fixed budget", "equal memory", "免训练", "无损", "等显存", "固定预算",
}


def load_graph_snapshot(
    conn: sqlite3.Connection | None = None,
    *,
    papers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
    edges: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Normalize either a SQLite connection or an in-memory Hosted subgraph into (papers_map, edges_list)."""
    if papers is not None and edges is not None:
        if isinstance(papers, list):
            pmap = {str(p["paper_id"]): dict(p, paper_id=str(p["paper_id"])) for p in papers if isinstance(p, dict) and p.get("paper_id")}
        else:
            pmap = {str(k): dict(v, paper_id=str(v.get("paper_id") or k)) for k, v in papers.items() if isinstance(v, dict)}
        elist = []
        for e in edges:
            if isinstance(e, dict) and e.get("source_paper_id") and e.get("target_paper_id"):
                ec = dict(e)
                ec["source_paper_id"] = str(ec["source_paper_id"])
                ec["target_paper_id"] = str(ec["target_paper_id"])
                elist.append(ec)
        return pmap, elist

    assert conn is not None, "Provide either SQLite conn or (papers, edges)."
    rows = conn.execute("SELECT * FROM papers").fetchall()
    pmap = {row["internal_id"]: paper_summary(row) for row in rows}
    mm = method_mentions_by_paper(conn, list(pmap.keys()))
    for pid, p in pmap.items():
        p["methods"] = mm.get(pid, [])
    edge_rows = conn.execute(
        "SELECT * FROM citations WHERE fine_edge_type IS NOT NULL AND fine_edge_type != 'background'"
    ).fetchall()
    elist = [edge_summary(r) for r in edge_rows]
    return pmap, elist


def parse_idea_claims(idea_text: str) -> dict[str, list[str]]:
    """Decompose natural-language idea or draft abstract into 5 structured searchable slots."""
    raw = (idea_text or "").strip()
    toks = tokens(raw)
    low = raw.lower()

    # Extract explicit capitalized/technical method names (e.g., LoRA, MLA, FlashAttention, GRPO)
    explicit_methods: list[str] = []
    for m in re.findall(r"\b(?:[A-Z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+|[A-Z]{2,}[a-z0-9]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*)\b", raw):
        if m.lower() not in {"we", "the", "our", "for", "with", "this", "that"} and m not in explicit_methods:
            explicit_methods.append(m)

    scenarios = sorted(t for t in toks if t in _DOMAIN_CUES)
    objects = sorted(t for t in toks if t in _OBJECT_CUES)
    bottlenecks = sorted(t for t in toks if t in _BOTTLENECK_CUES)
    constraints = sorted(c for c in _CONSTRAINT_CUES if c in low)

    used = set(scenarios) | set(objects) | set(bottlenecks)
    mechanisms = list(explicit_methods)
    for t in sorted(toks - used):
        if len(t) >= 4 and t not in {"propose", "method", "approach", "using", "based", "paper", "improve", "better", "novel", "first"}:
            mechanisms.append(t)
        if len(mechanisms) >= 10:
            break

    return {
        "scenario": scenarios[:6],
        "target_object": objects[:6],
        "mechanism": mechanisms[:8],
        "bottleneck": bottlenecks[:6],
        "constraints": constraints[:6],
    }


def _alpha_suffix(n: int) -> str:
    """Bijective base-26 suffix: 0->'a', 25->'z', 26->'aa', 27->'ab', ..."""
    chars: list[str] = []
    num = n
    while True:
        chars.append(chr(ord("a") + (num % 26)))
        num = num // 26 - 1
        if num < 0:
            break
    return "".join(reversed(chars))


def make_cite_key(paper: dict[str, Any], used_keys: set[str] | None = None) -> str:
    authors = paper.get("authors") or []
    first_surname = "paper"
    if authors:
        parts = re.findall(r"[A-Za-z]+", str(authors[0]))
        if parts:
            first_surname = parts[-1].lower()
    year = paper.get("year") or "nd"
    title_words = [
        w.lower()
        for w in re.findall(r"[A-Za-z0-9]+", str(paper.get("title") or ""))
        if w.lower() not in {"a", "an", "the", "of", "for", "on", "in", "with", "to", "towards", "via"}
    ]
    short_word = title_words[0] if title_words else "work"
    base = f"{first_surname}{year}{short_word}"
    if used_keys is None:
        return base
    key = base
    idx = 0
    while key in used_keys:
        key = f"{base}{_alpha_suffix(idx)}"
        idx += 1
    used_keys.add(key)
    return key


_CONSTRAINT_OPPOSITES: dict[str, tuple[str, ...]] = {
    "training-free": ("retraining", "fine-tuning", "finetuning", "rl training", "trained with"),
    "without retraining": ("retraining", "fine-tuning", "finetuning", "rl training"),
    "zero-shot": ("fine-tuning", "finetuning", "supervised training", "retraining"),
    "lossless": ("lossy", "approximate", "eviction", "pruning", "quantized"),
    "exact": ("approximate", "approximation", "lossy"),
    "免训练": ("微调", "重训", "retraining", "fine-tuning"),
    "无损": ("有损", "近似", "lossy", "approximate"),
}


def _term_matches(term: str, hay_tokens: set[str], hay_text: str) -> bool:
    tl = term.lower().strip()
    if not tl:
        return False
    if tl in hay_tokens:
        return True
    # Use word boundaries for ASCII terms so short acronyms like "rag" never match "storage"
    if re.fullmatch(r"[a-z0-9][a-z0-9._+-]*", tl):
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(tl)}(?![a-z0-9])", hay_text))
    return tl in hay_text


def prior_art_radar(
    conn: sqlite3.Connection | None = None,
    *,
    idea: str,
    papers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
    edges: list[dict[str, Any]] | None = None,
    slots_override: dict[str, list[str]] | None = None,
    top_k: int = 8,
) -> dict[str, Any]:
    """Map an idea or draft abstract onto the evolution graph for collision & Reviewer-2 baseline checks."""
    eff_top_k = max(1, int(top_k or 1))
    pmap, elist = load_graph_snapshot(conn, papers=papers, edges=edges)
    slots = slots_override if slots_override else parse_idea_claims(idea)

    # Compute IDF weights over graph documents so generic terms don't trigger false collisions
    doc_tokens: dict[str, set[str]] = {}
    df: Counter[str] = Counter()
    for pid, p in pmap.items():
        m_str = " ".join(
            (m.get("canonical_name", "") if isinstance(m, dict) else str(m))
            for m in (p.get("methods") or [])
        )
        dt = tokens(f"{p.get('title', '')} {p.get('abstract', '')} {m_str}")
        doc_tokens[pid] = dt
        for t in dt:
            df[t] += 1
    n_docs = max(2, len(pmap))

    def _slot_cov(slot_terms: list[str], hay_tokens: set[str], hay_text: str) -> tuple[float, list[str]]:
        if not slot_terms:
            return 0.0, []
        total_w = 0.0
        hit_w = 0.0
        hits: list[str] = []
        for term in slot_terms:
            tl = term.lower()
            w = math.log((n_docs + 1.0) / (df.get(tl, 0) + 1.0)) + 0.5
            total_w += w
            if _term_matches(term, hay_tokens, hay_text):
                hit_w += w
                hits.append(term)
        return (hit_w / total_w if total_w > 0 else 0.0), hits

    slot_weights = {"mechanism": 0.35, "target_object": 0.25, "scenario": 0.25, "bottleneck": 0.15}
    active_w_sum = sum(w for k, w in slot_weights.items() if slots.get(k))
    if active_w_sum <= 0:
        active_w_sum = 1.0

    # Attach incident edge evidence to each paper so combined/adapted edges strengthen joint-claim detection
    edges_by_src: dict[str, list[dict[str, Any]]] = defaultdict(list)
    edges_by_tgt: dict[str, list[dict[str, Any]]] = defaultdict(list)
    compares_count: Counter[str] = Counter()
    for e in elist:
        edges_by_src[e["source_paper_id"]].append(e)
        edges_by_tgt[e["target_paper_id"]].append(e)
        if e.get("edge_type") == "compares":
            compares_count[e["target_paper_id"]] += 1

    idea_constraints = [c.lower() for c in (slots.get("constraints") or [])]

    scored_papers: list[dict[str, Any]] = []
    for pid, p in pmap.items():
        edge_text = " ".join(
            f"{e.get('bottleneck', '')} {e.get('mechanism', '')} {e.get('tradeoff', '')}"
            for e in edges_by_src.get(pid, [])
        )
        m_str = " ".join(
            (m.get("canonical_name", "") if isinstance(m, dict) else str(m))
            for m in (p.get("methods") or [])
        )
        hay_text = f"{p.get('title', '')} {p.get('abstract', '')} {m_str} {edge_text}".lower()
        hay_toks = doc_tokens[pid] | tokens(edge_text)

        cov = 0.0
        matched_by_slot: dict[str, list[str]] = {}
        missing_by_slot: dict[str, list[str]] = {}
        for sk, sw in slot_weights.items():
            terms = slots.get(sk) or []
            if not terms:
                continue
            sc, hits = _slot_cov(terms, hay_toks, hay_text)
            cov += (sw / active_w_sum) * sc
            matched_by_slot[sk] = hits
            miss = [t for t in terms if t not in hits]
            if miss:
                missing_by_slot[sk] = miss

        # Evaluate explicit constraints (differentiators or contradictions)
        constraint_conflict = False
        if idea_constraints:
            c_hits = [c for c in idea_constraints if _term_matches(c, hay_toks, hay_text)]
            c_miss = [c for c in idea_constraints if c not in c_hits]
            if c_hits:
                matched_by_slot["constraints"] = c_hits
            if c_miss:
                missing_by_slot["constraints"] = c_miss
            for c in c_miss:
                opposites = _CONSTRAINT_OPPOSITES.get(c, ())
                if any(_term_matches(opp, hay_toks, hay_text) for opp in opposites):
                    constraint_conflict = True
                    break

        if cov < 0.12:
            continue

        # Joint-claim rule: direct collision STRICTLY requires non-empty matched mechanism AND
        # (matched object or matched scenario) inside ONE paper, with no hard constraint contradiction.
        has_mech = bool(matched_by_slot.get("mechanism"))
        has_ctx = (
            bool(matched_by_slot.get("target_object"))
            or bool(matched_by_slot.get("scenario"))
            or (
                not slots.get("target_object")
                and not slots.get("scenario")
                and len(matched_by_slot.get("mechanism") or []) >= 2
            )
        )
        if cov >= 0.72 and has_mech and has_ctx and not constraint_conflict:
            tier = "direct_collision"
        elif cov >= 0.42:
            tier = "close_competitor"
        else:
            tier = "component_precedent"

        scored_papers.append(
            {
                "paper_id": pid,
                "title": p.get("title") or pid,
                "year": p.get("year"),
                "venue": p.get("venue") or "",
                "tier": tier,
                "coverage_score": round(cov, 3),
                "matched_claims": matched_by_slot,
                "still_differentiable": missing_by_slot,
                "constraint_conflict": constraint_conflict,
                "evidence_snippet": clean(
                    (edges_by_src[pid][0].get("mechanism") if edges_by_src.get(pid) else "") or p.get("abstract", ""),
                    220,
                ),
            }
        )

    scored_papers.sort(key=lambda x: (-x["coverage_score"], -(x["year"] or 0), x["paper_id"]))
    all_direct_hits = [m for m in scored_papers if m["tier"] == "direct_collision"]
    all_close_hits = [m for m in scored_papers if m["tier"] == "close_competitor"]
    all_comp_hits = [m for m in scored_papers if m["tier"] == "component_precedent"]
    top_matches = scored_papers[:eff_top_k]

    # Build Reviewer-2 Must-Cite Baselines from 3 topological directions (lineage edges only!):
    # (1) direct collisions / top competitors, (2) foundational lineage ancestors, (3) high-compares baselines
    baseline_reasons: dict[str, list[str]] = defaultdict(list)
    for item in top_matches[:4]:
        pid = item["paper_id"]
        if item["tier"] == "direct_collision":
            baseline_reasons[pid].append("Direct prior-art overlap on core claim")
        elif item["tier"] == "close_competitor":
            baseline_reasons[pid].append("Closest parallel competitor in same technical branch")
        # Walk 1-hop upstream lineage ancestors (exclude 'compares')
        for e in edges_by_src.get(pid, []):
            if e.get("edge_type") not in LINEAGE_EDGE_TYPES:
                continue
            anc = e["target_paper_id"]
            if anc in pmap:
                baseline_reasons[anc].append(f"Foundational predecessor of {pmap[pid].get('title', pid)[:40]} ({e.get('edge_type')})")
            for sib_e in edges_by_tgt.get(anc, []):
                if sib_e.get("edge_type") not in LINEAGE_EDGE_TYPES:
                    continue
                sib = sib_e["source_paper_id"]
                if sib != pid and sib in pmap:
                    baseline_reasons[sib].append(f"Sibling branch extending {pmap.get(anc, {}).get('title', anc)[:36]}")

    for pid, cnt in compares_count.most_common(4):
        if pid in pmap:
            baseline_reasons[pid].append(f"Standard benchmark baseline (compared {cnt}x in graph)")

    must_cite: list[dict[str, Any]] = []
    for pid, reasons in sorted(
        baseline_reasons.items(),
        key=lambda kv: (
            1 if any("Direct prior-art" in r for r in kv[1]) else 0,
            len(kv[1]),
            compares_count.get(kv[0], 0),
            pmap[kv[0]].get("year") or 0,
        ),
        reverse=True,
    )[:8]:
        p = pmap[pid]
        must_cite.append(
            {
                "paper_id": pid,
                "title": p.get("title") or pid,
                "year": p.get("year"),
                "venue": p.get("venue") or "",
                "reasons": list(dict.fromkeys(reasons))[:3],
            }
        )

    if all_direct_hits:
        top = all_direct_hits[0]
        diff_terms = [t for vals in top["still_differentiable"].values() for t in vals]
        verdict = (
            f"High overlap with [{top['title']}] ({top['year'] or 'n.d.'}, coverage={top['coverage_score']:.2f}). "
            "Avoid claiming 'first'; narrow novelty to explicit trade-offs or head-to-head gains"
            + (f" on: {', '.join(diff_terms[:4])}." if diff_terms else " under controlled compute/memory budgets.")
        )
    elif top_matches:
        top = top_matches[0]
        verdict = (
            f"No exact single-paper collision found in current graph; closest neighbor is [{top['title']}] "
            f"(coverage={top['coverage_score']:.2f}). Position explicitly against the must-cite baselines below."
        )
    else:
        verdict = "No overlapping papers matched inside the current graph scope (does not certify global novelty; expand via `intern-atlas grow`)."

    return {
        "idea": idea,
        "parsed_slots": slots,
        "verdict": verdict,
        "counts": {
            "total_matches": len(scored_papers),
            "direct_collisions": len(all_direct_hits),
            "close_competitors": len(all_close_hits),
            "component_precedents": len(all_comp_hits),
            "must_cite_baselines": len(must_cite),
        },
        "matches": top_matches,
        "must_cite_baselines": must_cite,
    }


def frontier_gaps(
    conn: sqlite3.Connection | None = None,
    *,
    papers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
    edges: list[dict[str, Any]] | None = None,
    max_gaps: int = 8,
    max_transfers_per_gap: int = 3,
) -> dict[str, Any]:
    """Build a Technical-Debt Ledger and discover cross-branch mechanism recombination candidates."""
    pmap, elist = load_graph_snapshot(conn, papers=papers, edges=edges)
    lineage_edges = [e for e in elist if e.get("edge_type") in LINEAGE_EDGE_TYPES]

    children_of: dict[str, list[dict[str, Any]]] = defaultdict(list)
    parents_of: dict[str, list[dict[str, Any]]] = defaultdict(list)
    adj_undirected: dict[str, set[str]] = defaultdict(set)
    for e in lineage_edges:
        children_of[e["target_paper_id"]].append(e)
        parents_of[e["source_paper_id"]].append(e)
        adj_undirected[e["source_paper_id"]].add(e["target_paper_id"])
        adj_undirected[e["target_paper_id"]].add(e["source_paper_id"])

    # Assign weakly-connected component (branch ID) so we prefer genuine cross-branch transfers
    branch_of: dict[str, int] = {}
    branch_counter = 0
    for pid in pmap:
        if pid in branch_of:
            continue
        stack = [pid]
        while stack:
            curr = stack.pop()
            if curr in branch_of:
                continue
            branch_of[curr] = branch_counter
            stack.extend(adj_undirected.get(curr, ()))
        branch_counter += 1

    # 1. Technical-Debt Ledger: inspect frontier edges (either explicit tradeoff or leaf bottleneck)
    open_debts: list[dict[str, Any]] = []
    seen_debt: set[tuple[str, str]] = set()
    dim_report_counts: Counter[str] = Counter()

    for e in lineage_edges:
        src = e["source_paper_id"]
        if src not in pmap:
            continue
        debt_text = (e.get("tradeoff") or "").strip()
        dim = (e.get("dimension") or "").strip().lower()
        # Check if any downstream descendant explicitly resolved the SAME dimension / debt tokens
        downstream = children_of.get(src, [])
        debt_toks = tokens(debt_text or e.get("bottleneck", ""))

        if debt_text:
            resolved = False
            for d_edge in downstream:
                d_dim = (d_edge.get("dimension") or "").strip().lower()
                d_toks = tokens(f"{d_edge.get('bottleneck', '')} {d_edge.get('mechanism', '')}")
                if (dim and dim != "general" and d_dim == dim) or len(debt_toks & d_toks) >= 2:
                    resolved = True
                    break
            if not resolved and (src, debt_text.lower()[:60]) not in seen_debt:
                seen_debt.add((src, debt_text.lower()[:60]))
                dim_key = dim or "general"
                dim_report_counts[dim_key] += 1
                raw_conf = e.get("confidence")
                open_debts.append(
                    {
                        "paper_id": src,
                        "paper_title": pmap[src].get("title") or src,
                        "year": pmap[src].get("year"),
                        "branch_id": branch_of.get(src, -1),
                        "dimension": dim_key,
                        "open_bottleneck": debt_text,
                        "is_frontier_leaf": len(downstream) == 0,
                        "source_edge": f"{e['target_paper_id']} -> {src}",
                        "confidence": 0.7 if raw_conf is None else float(raw_conf),
                    }
                )
        elif len(downstream) == 0 and (e.get("bottleneck") or "").strip():
            # Leaf paper without explicit tradeoff: surface its targeted dimension as frontier watch item
            btxt = e["bottleneck"].strip()
            dim_key = dim or "general"
            if (src, btxt.lower()[:60]) not in seen_debt:
                seen_debt.add((src, btxt.lower()[:60]))
                dim_report_counts[dim_key] += 1
                raw_conf = e.get("confidence")
                open_debts.append(
                    {
                        "paper_id": src,
                        "paper_title": pmap[src].get("title") or src,
                        "year": pmap[src].get("year"),
                        "branch_id": branch_of.get(src, -1),
                        "dimension": dim_key,
                        "open_bottleneck": f"Frontier paper addressing {dim_key} with no recorded follow-up yet (prior bottleneck: {btxt[:160]})",
                        "is_frontier_leaf": True,
                        "source_edge": f"{e['target_paper_id']} -> {src}",
                        "confidence": 0.7 if raw_conf is None else float(raw_conf),
                    }
                )

    # 2. Cross-branch mechanism donors (veto-first + geometric mean scoring)
    donor_pool = [
        e for e in lineage_edges
        if (e.get("mechanism") or "").strip() and e["source_paper_id"] in pmap
    ]
    # Only veto pairs already linked by a substantive lineage edge (a 'compares' link does not block mechanism transfer)
    existing_lineage_pairs = {frozenset((e["source_paper_id"], e["target_paper_id"])) for e in lineage_edges}

    gaps_out: list[dict[str, Any]] = []
    for debt in open_debts:
        rec_pid = debt["paper_id"]
        rec_branch = debt["branch_id"]
        debt_toks = tokens(f"{debt['dimension']} {debt['open_bottleneck']}")
        u_score = min(1.0, max(0.35, dim_report_counts[debt["dimension"]] / 3.0))

        transfers: list[dict[str, Any]] = []
        seen_donors: set[str] = set()
        for d_edge in donor_pool:
            donor_pid = d_edge["source_paper_id"]
            if donor_pid == rec_pid or donor_pid in seen_donors:
                continue
            # Hard veto: already directly linked by a lineage edge in graph
            if frozenset((donor_pid, rec_pid)) in existing_lineage_pairs:
                continue
            donor_branch = branch_of.get(donor_pid, -2)
            # Match donor's solved bottleneck/dimension against recipient's open bottleneck
            donor_dim = (d_edge.get("dimension") or "").strip().lower()
            donor_toks = tokens(f"{donor_dim} {d_edge.get('bottleneck', '')} {d_edge.get('mechanism', '')}")
            overlap = debt_toks & donor_toks
            same_dim = bool(debt["dimension"] != "general" and donor_dim == debt["dimension"])
            if not same_dim and len(overlap) < 2:
                continue

            m_score = min(1.0, (0.55 if same_dim else 0.0) + 0.18 * len(overlap))
            d_raw_conf = d_edge.get("confidence")
            d_conf = 0.7 if d_raw_conf is None else float(d_raw_conf)
            f_score = min(1.0, 0.5 + 0.5 * d_conf)
            isolation = 1.0 if donor_branch != rec_branch else 0.25
            geo = (u_score * m_score * f_score) ** (1.0 / 3.0)
            score = round(100.0 * geo * (0.85 + 0.15 * isolation), 1)
            seen_donors.add(donor_pid)

            donor_title = pmap[donor_pid].get("title") or donor_pid
            transfers.append(
                {
                    "donor_paper_id": donor_pid,
                    "donor_title": donor_title,
                    "donor_year": pmap[donor_pid].get("year"),
                    "cross_branch": donor_branch != rec_branch,
                    "score": score,
                    "donor_mechanism": d_edge.get("mechanism", ""),
                    "donor_tradeoff_risk": d_edge.get("tradeoff") or "Verify compatibility with recipient architecture and training regime.",
                    "matched_signals": sorted(overlap)[:5],
                    "falsification_experiment": (
                        f"Hold {debt['paper_title'][:45]}'s task, dataset, and compute budget fixed; "
                        f"ablate integrating [{donor_title[:40]}]'s mechanism against the unmodified frontier baseline. "
                        f"Reject hypothesis if target metric ({debt['dimension']}) fails to improve without regressing core accuracy."
                    ),
                }
            )

        transfers.sort(key=lambda t: (-t["score"], t["donor_paper_id"]))
        gaps_out.append(
            {
                **debt,
                "transfer_candidates": transfers[:max_transfers_per_gap],
            }
        )

    gaps_out.sort(
        key=lambda g: (
            1 if g["transfer_candidates"] else 0,
            g["transfer_candidates"][0]["score"] if g["transfer_candidates"] else 0.0,
            g["year"] or 0,
        ),
        reverse=True,
    )
    return {
        "counts": {
            "open_bottlenecks": len(gaps_out),
            "with_cross_branch_candidates": sum(1 for g in gaps_out if any(t["cross_branch"] for t in g["transfer_candidates"])),
        },
        "gaps": gaps_out[:max_gaps],
    }


def export_paper_pack(
    conn: sqlite3.Connection | None = None,
    *,
    topic: str = "",
    paper_ids: list[str] | None = None,
    papers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
    edges: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Export a publication-ready Related Work pack: Matrix (MD/CSV/LaTeX), Related Work skeleton, BibTeX, Mermaid."""
    pmap, elist = load_graph_snapshot(conn, papers=papers, edges=edges)
    if paper_ids:
        keep = set(paper_ids)
        pmap = {pid: p for pid, p in pmap.items() if pid in keep}
        elist = [e for e in elist if e["source_paper_id"] in keep and e["target_paper_id"] in keep]

    sorted_papers = sorted(pmap.values(), key=lambda p: (p.get("year") or 9999, str(p.get("title") or "")))
    used_keys: set[str] = set()
    cite_keys: dict[str, str] = {p["paper_id"]: make_cite_key(p, used_keys) for p in sorted_papers}

    # Contribution-edge matrix rows (older -> newer)
    matrix_rows: list[dict[str, Any]] = []
    for e in sorted(
        elist,
        key=lambda x: (
            pmap.get(x["source_paper_id"], {}).get("year") or 9999,
            -(float(x.get("confidence") or 0.0)),
        ),
    ):
        older = pmap.get(e["target_paper_id"], {})
        newer = pmap.get(e["source_paper_id"], {})
        matrix_rows.append(
            {
                "method_paper": newer.get("title") or e["source_paper_id"],
                "year": newer.get("year") or "",
                "predecessor": older.get("title") or e["target_paper_id"],
                "relation": e.get("edge_type") or "extends",
                "dimension": (e.get("dimension") or "").strip() or "methodological_evolution",
                "prior_bottleneck": e.get("bottleneck") or "",
                "core_mechanism": e.get("mechanism") or "",
                "new_tradeoff": e.get("tradeoff") or "",
                "cite_key": cite_keys.get(e["source_paper_id"], e["source_paper_id"]),
                "predecessor_cite_key": cite_keys.get(e["target_paper_id"], e["target_paper_id"]),
                "provenance": e.get("provenance") or "",
            }
        )

    # 1. Markdown Matrix
    md_lines = [
        "| Method / Paper | Year | Builds On | Rel | Prior Bottleneck | Core Mechanism | New Trade-off | CiteKey |",
        "| --- | ---: | --- | --- | --- | --- | --- | --- |",
    ]
    for r in matrix_rows:
        def _esc_md(s: Any) -> str:
            return str(s or "—").replace("|", "\\|").replace("\n", " ")[:120]
        md_lines.append(
            f"| {_esc_md(r['method_paper'])} | {r['year'] or '—'} | {_esc_md(r['predecessor'])} | "
            f"`{r['relation']}` | {_esc_md(r['prior_bottleneck'])} | {_esc_md(r['core_mechanism'])} | "
            f"{_esc_md(r['new_tradeoff'])} | `{r['cite_key']}` |"
        )
    matrix_md = "\n".join(md_lines)

    # 2. LaTeX booktabs Table
    def _esc_tex(s: Any) -> str:
        text = str(s or "—")
        for ch, repl in (("\\", "\\textbackslash{}"), ("&", "\\&"), ("%", "\\%"), ("_", "\\_"), ("#", "\\#"), ("$", "\\$")):
            text = text.replace(ch, repl)
        return text[:130]

    tex_lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\small",
        r"\begin{tabular}{p{3.0cm} c p{3.6cm} p{3.8cm} p{3.2cm}}",
        r"\toprule",
        r"\textbf{Method} & \textbf{Year} & \textbf{Prior Bottleneck} & \textbf{Core Mechanism} & \textbf{New Trade-off} \\",
        r"\midrule",
    ]
    for r in matrix_rows[:25]:
        short_m = _esc_tex(str(r["method_paper"]).split(":", 1)[0])
        tex_lines.append(
            f"{short_m}~\\cite{{{r['cite_key']}}} & {r['year'] or '--'} & "
            f"{_esc_tex(r['prior_bottleneck'])} & {_esc_tex(r['core_mechanism'])} & {_esc_tex(r['new_tradeoff'])} \\\\"
        )
    tex_lines.extend(
        [
            r"\bottomrule",
            r"\end{tabular}",
            f"\\caption{{Methodological evolution comparison for {_esc_tex(topic or 'selected lineage')}.}}",
            r"\label{tab:method_evolution}",
            r"\end{table*}",
        ]
    )
    latex_table = "\n".join(tex_lines)

    # 3. Bottleneck-organized Related Work skeleton (group directly by row['dimension'], never misaligned zip)
    by_dim: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in matrix_rows:
        by_dim[r.get("dimension") or "methodological_evolution"].append(r)

    rw_lines = [f"\\subsection{{Related Work{': ' + _esc_tex(topic) if topic else ''}}}", ""]
    for dim, group in by_dim.items():
        heading = dim.replace("_", " ").title()
        rw_lines.append(f"\\paragraph{{{_esc_tex(heading)}.}}")
        for r in group[:8]:
            m_name = _esc_tex(str(r["method_paper"]).split(":", 1)[0])
            p_name = _esc_tex(str(r["predecessor"]).split(":", 1)[0])
            sent = (
                f"To address the limitation of {p_name}~\\cite{{{r['predecessor_cite_key']}}} "
                f"({_esc_tex(r['prior_bottleneck'])}), {m_name}~\\cite{{{r['cite_key']}}} "
                f"introduces {_esc_tex(r['core_mechanism'])}."
            )
            if r["new_tradeoff"]:
                sent += f" However, this introduces a new trade-off: {_esc_tex(r['new_tradeoff'])}."
            rw_lines.append(sent)
        rw_lines.append("")
    related_work_tex = "\n".join(rw_lines).strip()

    # 4. Clean BibTeX
    bib_entries: list[str] = []
    for p in sorted_papers:
        ck = cite_keys[p["paper_id"]]
        venue = str(p.get("venue") or "").strip()
        is_preprint = not venue or venue.lower() == "arxiv"
        etype = "article" if is_preprint else "inproceedings"
        vfield = "journal" if is_preprint else "booktitle"
        lines = [f"@{etype}{{{ck},", f"  title = {{{clean(p.get('title'), 300)}}},"]
        if p.get("authors"):
            lines.append(f"  author = {{{' and '.join(str(a) for a in p['authors'])}}},")
        if p.get("year"):
            lines.append(f"  year = {{{p['year']}}},")
        if venue:
            lines.append(f"  {vfield} = {{{clean(venue, 120)}}},")
        lines.append("}")
        bib_entries.append("\n".join(lines))
    bibtex = "\n\n".join(bib_entries) + ("\n" if bib_entries else "")

    # 5. Mermaid Evolution DAG
    mmd_lines = ["flowchart LR"]
    node_alias: dict[str, str] = {}
    for idx, p in enumerate(sorted_papers):
        nid = f"P{idx}"
        node_alias[p["paper_id"]] = nid
        short_lbl = str(p.get("title") or p["paper_id"]).split(":", 1)[0][:36].replace('"', "'")
        yr = p.get("year") or ""
        mmd_lines.append(f'  {nid}["{short_lbl} ({yr})"]')
    for e in elist:
        a = node_alias.get(e["target_paper_id"])
        b = node_alias.get(e["source_paper_id"])
        if not a or not b:
            continue
        et = e.get("edge_type") or "extends"
        arrow = "-.->|" if et == "compares" else "-->|"
        mmd_lines.append(f"  {a} {arrow}{et}| {b}")
    mermaid = "\n".join(mmd_lines)

    return {
        "topic": topic,
        "counts": {"papers": len(sorted_papers), "matrix_rows": len(matrix_rows)},
        "cite_keys": cite_keys,
        "matrix": matrix_rows,
        "matrix_markdown": matrix_md,
        "latex_table": latex_table,
        "related_work_tex": related_work_tex,
        "bibtex": bibtex,
        "mermaid": mermaid,
    }


def atlas_landscape(
    conn: sqlite3.Connection | None = None,
    *,
    topic: str = "",
    papers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
    edges: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Summarize a methodology graph into branches, foundational origins, frontier challengers, and a 5-paper reading path."""
    pmap, elist = load_graph_snapshot(conn, papers=papers, edges=edges)
    lineage_edges = [e for e in elist if e.get("edge_type") in LINEAGE_EDGE_TYPES]

    in_deg = Counter(e["target_paper_id"] for e in lineage_edges)
    out_deg = Counter(e["source_paper_id"] for e in lineage_edges)
    adj: dict[str, set[str]] = defaultdict(set)
    for e in lineage_edges:
        adj[e["source_paper_id"]].add(e["target_paper_id"])
        adj[e["target_paper_id"]].add(e["source_paper_id"])

    # Weakly-connected components as technical branches
    visited: set[str] = set()
    branches: list[dict[str, Any]] = []
    for pid in sorted(pmap.keys()):
        if pid in visited:
            continue
        comp: list[str] = []
        stack = [pid]
        while stack:
            cur = stack.pop()
            if cur in visited or cur not in pmap:
                continue
            visited.add(cur)
            comp.append(cur)
            stack.extend(adj.get(cur, ()))
        comp.sort(key=lambda x: (pmap[x].get("year") or 9999, -in_deg[x]))
        origin = pmap[comp[0]]
        frontier = pmap[comp[-1]]
        branches.append(
            {
                "branch_id": f"branch_{len(branches) + 1}",
                "size": len(comp),
                "origin": {"paper_id": origin["paper_id"], "title": origin.get("title"), "year": origin.get("year")},
                "frontier": {"paper_id": frontier["paper_id"], "title": frontier.get("title"), "year": frontier.get("year")},
                "paper_ids": comp,
            }
        )
    branches.sort(key=lambda b: -b["size"])

    foundational = [
        {"paper_id": pid, "title": pmap[pid].get("title"), "year": pmap[pid].get("year"), "descendants": cnt}
        for pid, cnt in in_deg.most_common(5)
        if pid in pmap
    ]
    challengers = [
        {"paper_id": p["paper_id"], "title": p.get("title"), "year": p.get("year"), "builds_on": out_deg[p["paper_id"]]}
        for p in sorted(pmap.values(), key=lambda x: (x.get("year") or 0, out_deg[x["paper_id"]]), reverse=True)[:5]
    ]

    # Build 5-paper minimal reading path
    reading_ids: list[str] = []
    for item in (foundational[:2] + challengers[:3]):
        pid = item["paper_id"]
        if pid not in reading_ids:
            reading_ids.append(pid)
    reading_path = [
        {
            "step": idx + 1,
            "paper_id": pid,
            "title": pmap[pid].get("title"),
            "year": pmap[pid].get("year"),
            "venue": pmap[pid].get("venue") or "",
        }
        for idx, pid in enumerate(sorted(reading_ids[:5], key=lambda x: (pmap[x].get("year") or 9999, x)))
    ]

    return {
        "topic": topic,
        "counts": {"papers": len(pmap), "edges": len(elist), "branches": len(branches)},
        "branches": branches[:8],
        "foundational_works": foundational,
        "latest_challengers": challengers,
        "reading_path_5": reading_path,
    }


class ResearchCaseStore:
    """Lightweight persistent store for `ResearchCase` (`case_id@revision`) shared by CLI, MCP, and Web."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root else Path.home() / ".intern_atlas" / "cases"

    def save(self, *, case_id: str | None = None, payload: dict[str, Any]) -> dict[str, Any]:
        self.root.mkdir(parents=True, exist_ok=True)
        cid = case_id or ("C" + hashlib.sha1(f"{time.time()}-{json.dumps(payload, sort_keys=True)[:120]}".encode("utf-8")).hexdigest()[:6].upper())
        path = self.root / f"{cid}.json"
        rev = 1
        existing: dict[str, Any] = {}
        if path.is_file():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
                rev = int(existing.get("revision") or 0) + 1
            except Exception:
                existing = {}
        merged = {**existing, **payload, "case_id": cid, "revision": rev, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        return merged

    def load(self, case_id: str) -> dict[str, Any] | None:
        clean_id = case_id.split("@", 1)[0].strip()
        path = self.root / f"{clean_id}.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
