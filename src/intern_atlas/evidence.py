"""Evidence-pack and graph query helpers for the local API."""

from __future__ import annotations

from collections import deque
import math
from typing import Any

from .db import (
    chunked,
    edge_summary,
    has_fts_table,
    paper_summary,
    search_methods_fts,
    search_papers_fts,
)
from .util import LINEAGE_EDGE_TYPES, method_key, tokens


def fetch_edges(
    conn,
    *,
    paper_id: str | None = None,
    edge_type: str | None = None,
    method: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[dict[str, Any]]:
    clauses = ["fine_edge_type IS NOT NULL", "fine_edge_type != 'background'"]
    params: list[Any] = []
    cleaned_edge_type = (edge_type or "").strip()
    cleaned_method = (method or "").strip().lower()
    if year_from is not None and year_to is not None and year_from > year_to:
        year_from, year_to = year_to, year_from
    if paper_id:
        clauses.append("(source_id = ? OR target_id = ?)")
        params.extend([paper_id, paper_id])
    if cleaned_edge_type:
        clauses.append("fine_edge_type = ?")
        params.append(cleaned_edge_type)
    if cleaned_method:
        clauses.append(
            """
            (
              LOWER(source_method) LIKE ? OR LOWER(target_method) LIKE ?
              OR source_id IN (
                SELECT pm.paper_id
                FROM paper_methods pm
                JOIN methods m ON m.method_id = pm.method_id
                WHERE LOWER(m.canonical_name) LIKE ?
              )
              OR target_id IN (
                SELECT pm.paper_id
                FROM paper_methods pm
                JOIN methods m ON m.method_id = pm.method_id
                WHERE LOWER(m.canonical_name) LIKE ?
              )
            )
            """
        )
        method_like = f"%{cleaned_method}%"
        params.extend([method_like, method_like, method_like, method_like])
    if year_from is not None:
        clauses.append(
            """
            source_id IN (SELECT internal_id FROM papers WHERE year >= ?)
            AND target_id IN (SELECT internal_id FROM papers WHERE year >= ?)
            """
        )
        params.extend([year_from, year_from])
    if year_to is not None:
        clauses.append(
            """
            source_id IN (SELECT internal_id FROM papers WHERE year <= ?)
            AND target_id IN (SELECT internal_id FROM papers WHERE year <= ?)
            """
        )
        params.extend([year_to, year_to])
    where = " AND ".join(clauses)
    rows = conn.execute(
        f"""
        SELECT * FROM citations
        WHERE {where}
        ORDER BY COALESCE(fine_confidence, 0) DESC
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()
    return [edge_summary(row) for row in rows]


def fetch_methods(conn, *, q: str = "", offset: int = 0, limit: int = 50) -> list[dict[str, Any]]:
    query = q.strip()
    if query and has_fts_table(conn, "methods_fts"):
        fts_rows = search_methods_fts(conn, query, offset=offset, limit=limit)
        if fts_rows:
            return [dict(row) for row in fts_rows]
    params: list[Any] = []
    where = ""
    if query:
        norm_q = method_key(query)
        like_raw = f"%{query}%"
        like_norm = f"%{norm_q}%" if norm_q else like_raw
        where = """
        WHERE m.canonical_name LIKE ?
           OR m.description LIKE ?
           OR m.method_id IN (
             SELECT ma.method_id FROM method_aliases ma
             WHERE ma.alias_lower LIKE ? OR ma.alias_display LIKE ?
           )
        """
        params.extend([like_raw, like_raw, like_norm, like_raw])
    rows = conn.execute(
        f"""
        SELECT m.method_id, m.canonical_name, m.description, m.origin_paper_id
        FROM methods m
        {where}
        ORDER BY m.canonical_name
        LIMIT ? OFFSET ?
        """,
        params + [limit, offset],
    ).fetchall()
    return [dict(row) for row in rows]


def collect_relevant_paper_ids(
    conn,
    query: str,
    *,
    max_nodes: int,
    depth: int = 1,
    year_from: int | None = None,
    year_to: int | None = None,
) -> list[str]:
    seed_ids = search_relevant_paper_ids(conn, query, limit=max_nodes, year_from=year_from, year_to=year_to)
    return expand_from_seed_papers(
        conn,
        seed_ids,
        max_nodes=max_nodes,
        depth=depth,
        year_from=year_from,
        year_to=year_to,
    )


def search_relevant_paper_ids(
    conn,
    query: str,
    *,
    limit: int,
    year_from: int | None = None,
    year_to: int | None = None,
) -> list[str]:
    candidate_limit = max(limit * 6, 120)
    rows: list[Any] = []
    fts_ranks: dict[str, int] = {}
    cleaned_q = query.strip()
    if cleaned_q and has_fts_table(conn, "papers_fts"):
        rows = search_papers_fts(
            conn,
            cleaned_q,
            limit=candidate_limit,
            year_from=year_from,
            year_to=year_to,
        )
        fts_ranks = {row["internal_id"]: idx + 1 for idx, row in enumerate(rows)}

    # Bounded fallback when FTS5 is absent or returns 0 hits (e.g. infix substring like
    # 'LoRA' inside 'QLoRA', normalized method aliases, or short CJK spans).
    if not rows:
        clauses: list[str] = []
        params: list[Any] = []
        if year_from is not None:
            clauses.append("p.year >= ?")
            params.append(year_from)
        if year_to is not None:
            clauses.append("p.year <= ?")
            params.append(year_to)
        if cleaned_q:
            like_q = f"%{cleaned_q}%"
            norm_q = f"%{method_key(cleaned_q)}%" if method_key(cleaned_q) else like_q
            clauses.append(
                """
                (
                  p.title LIKE ? OR p.abstract LIKE ?
                  OR p.internal_id IN (
                    SELECT pm.paper_id
                    FROM paper_methods pm
                    LEFT JOIN methods m ON m.method_id = pm.method_id
                    LEFT JOIN method_aliases ma ON ma.method_id = pm.method_id
                    WHERE m.canonical_name LIKE ? OR ma.alias_lower LIKE ? OR ma.alias_display LIKE ?
                  )
                )
                """
            )
            params.extend([like_q, like_q, like_q, norm_q, like_q])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT p.* FROM papers p {where} ORDER BY p.year DESC, p.title LIMIT ?",
            params + [max(candidate_limit, 200)],
        ).fetchall()

        # If full phrase LIKE missed multi-word queries, scan bounded recent slice for token overlap
        if not rows and cleaned_q:
            y_clauses: list[str] = []
            y_params: list[Any] = []
            if year_from is not None:
                y_clauses.append("year >= ?")
                y_params.append(year_from)
            if year_to is not None:
                y_clauses.append("year <= ?")
                y_params.append(year_to)
            y_where = f"WHERE {' AND '.join(y_clauses)}" if y_clauses else ""
            rows = conn.execute(
                f"SELECT * FROM papers {y_where} ORDER BY year DESC, title LIMIT 2000",
                y_params,
            ).fetchall()

    if not rows:
        return []
    rows = [row for row in rows if paper_in_year_range(row, year_from=year_from, year_to=year_to)]
    paper_ids = [row["internal_id"] for row in rows]
    method_names = method_names_by_paper(conn, paper_ids)
    phrase = " ".join(cleaned_q.lower().split())
    query_terms = sorted(tokens(cleaned_q))

    scored: list[tuple[float, int, str, str]] = []
    for row in rows:
        paper_id = row["internal_id"]
        title = (row["title"] or "").lower()
        abstract = (row["abstract"] or "").lower()
        methods = " ".join(method_names.get(paper_id, [])).lower()
        score = 0.0
        if paper_id in fts_ranks:
            # Preserve FTS5 BM25 ranking signal via RRF-style boost
            score += 12.0 / (15.0 + fts_ranks[paper_id])
        if phrase:
            if phrase in title:
                score += 12
            if phrase in methods:
                score += 10
            if phrase in abstract:
                score += 6
        for term in query_terms:
            if term in title:
                score += 4
            if term in methods:
                score += 3
            if term in abstract:
                score += 1
        if score > 0 or paper_id in fts_ranks:
            scored.append((score if score > 0 else 0.5, row["year"] or 0, row["title"] or "", paper_id))

    scored.sort(key=lambda item: (-item[0], -item[1], item[2], item[3]))
    return [paper_id for _, _, _, paper_id in scored[:limit]]


def paper_in_year_range(row, *, year_from: int | None, year_to: int | None) -> bool:
    year = row["year"]
    if year is None:
        return year_from is None and year_to is None
    if year_from is not None and year < year_from:
        return False
    if year_to is not None and year > year_to:
        return False
    return True


def expand_from_seed_papers(
    conn,
    seed_ids: list[str],
    *,
    max_nodes: int,
    depth: int,
    year_from: int | None = None,
    year_to: int | None = None,
) -> list[str]:
    """Multi-source BFS that reserves slots for all seeds before expanding depth-1+ neighbors."""
    ordered: list[str] = []
    seen: set[str] = set()
    frontier: deque[tuple[str, int]] = deque()

    def add(paper_id: str, d: int) -> bool:
        if paper_id in seen or len(ordered) >= max_nodes:
            return False
        seen.add(paper_id)
        ordered.append(paper_id)
        if d < depth:
            frontier.append((paper_id, d))
        return True

    # Enqueue all seed papers first so high-degree seed #1 cannot starve seeds #2..K
    for seed_id in seed_ids:
        if len(ordered) >= max_nodes:
            break
        add(seed_id, 0)

    while frontier and len(ordered) < max_nodes:
        current, current_depth = frontier.popleft()
        if current_depth >= depth:
            continue
        rows = conn.execute(
            """
            SELECT c.source_id AS neighbor, COALESCE(c.fine_confidence, 0) AS confidence
            FROM citations c
            JOIN papers p ON p.internal_id = c.source_id
            WHERE c.target_id = ?
              AND c.fine_edge_type IS NOT NULL AND c.fine_edge_type != 'background'
              AND (? IS NULL OR p.year >= ?)
              AND (? IS NULL OR p.year <= ?)
            UNION ALL
            SELECT c.target_id AS neighbor, COALESCE(c.fine_confidence, 0) AS confidence
            FROM citations c
            JOIN papers p ON p.internal_id = c.target_id
            WHERE c.source_id = ?
              AND c.fine_edge_type IS NOT NULL AND c.fine_edge_type != 'background'
              AND (? IS NULL OR p.year >= ?)
              AND (? IS NULL OR p.year <= ?)
            ORDER BY confidence DESC
            """,
            (
                current,
                year_from,
                year_from,
                year_to,
                year_to,
                current,
                year_from,
                year_from,
                year_to,
                year_to,
            ),
        ).fetchall()
        for row in rows:
            neighbor = row["neighbor"]
            add(neighbor, current_depth + 1)
            if len(ordered) >= max_nodes:
                break
    return ordered


def build_evidence_pack(
    conn,
    query: str,
    *,
    max_papers: int,
    max_edges: int,
    mode: str = "balanced",
    depth: int | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    edge_type: str | None = None,
    method: str | None = None,
    include_prompt_context: bool,
) -> dict[str, Any]:
    params = normalize_evidence_params(
        mode=mode,
        max_papers=max_papers,
        max_edges=max_edges,
        depth=depth,
        year_from=year_from,
        year_to=year_to,
        edge_type=edge_type,
        method=method,
    )
    search_query = f"{query} {params['method']}".strip() if params["method"] else query
    seed_ids = search_relevant_paper_ids(
        conn,
        search_query,
        limit=params["seed_limit"],
        year_from=params["year_from"],
        year_to=params["year_to"],
    )
    paper_ids = expand_from_seed_papers(
        conn,
        seed_ids,
        max_nodes=params["max_papers"],
        depth=params["depth"],
        year_from=params["year_from"],
        year_to=params["year_to"],
    )
    sg = subgraph(conn, set(paper_ids))
    methods_by_paper = method_mentions_by_paper(conn, paper_ids)
    seed_set = set(seed_ids)

    papers: list[dict[str, Any]] = []
    for idx, paper_id in enumerate(paper_ids):
        paper = sg["papers"].get(paper_id)
        if not paper:
            continue
        item = dict(paper)
        item["relevance_rank"] = idx + 1
        item["evidence_role"] = "seed" if paper_id in seed_set else "neighbor"
        item["methods"] = methods_by_paper.get(paper_id, [])
        papers.append(item)

    papers_by_id = {paper["paper_id"]: paper for paper in papers}
    method_edges = filter_evidence_edges(
        sg["edges"],
        papers_by_id,
        edge_type=params["edge_type"],
        method=params["method"],
    )
    method_edges = enrich_edges(method_edges[: params["max_edges"]], papers_by_id)
    bottlenecks = extract_bottlenecks(method_edges)
    mechanisms = extract_mechanisms(method_edges)
    timeline = build_timeline(papers)
    suggested_prompt_context = (
        evidence_prompt_context(query, timeline, method_edges, bottlenecks, mechanisms)
        if include_prompt_context
        else ""
    )

    return {
        "query": query,
        "papers": papers,
        "method_edges": method_edges,
        "bottlenecks": bottlenecks,
        "mechanisms": mechanisms,
        "timeline": timeline,
        "suggested_prompt_context": suggested_prompt_context,
        "counts": {
            "papers": len(papers),
            "method_edges": len(method_edges),
            "bottlenecks": len(bottlenecks),
            "mechanisms": len(mechanisms),
        },
        "parameters": {
            "mode": params["mode"],
            "depth": params["depth"],
            "max_papers": params["max_papers"],
            "max_edges": params["max_edges"],
            "year_from": params["year_from"],
            "year_to": params["year_to"],
            "edge_type": params["edge_type"],
            "method": params["method"],
        },
    }


def normalize_evidence_params(
    *,
    mode: str,
    max_papers: int,
    max_edges: int,
    depth: int | None,
    year_from: int | None,
    year_to: int | None,
    edge_type: str | None,
    method: str | None,
) -> dict[str, Any]:
    mode = mode if mode in {"light", "balanced", "deep"} else "balanced"
    presets = {
        "light": {"max_papers": 12, "max_edges": 18, "default_depth": 0, "max_depth": 0, "seed_limit": 12},
        "balanced": {"max_papers": 24, "max_edges": 50, "default_depth": 1, "max_depth": 2, "seed_limit": 24},
        "deep": {"max_papers": 100, "max_edges": 300, "default_depth": 2, "max_depth": 4, "seed_limit": 60},
    }
    preset = presets[mode]
    effective_max_papers = min(max(1, max_papers), preset["max_papers"])
    effective_max_edges = min(max(0, max_edges), preset["max_edges"])
    effective_depth = preset["default_depth"] if depth is None else min(max(depth, 0), preset["max_depth"])
    if year_from is not None and year_to is not None and year_from > year_to:
        year_from, year_to = year_to, year_from
    cleaned_edge_type = (edge_type or "").strip() or None
    cleaned_method = (method or "").strip() or None
    return {
        "mode": mode,
        "max_papers": effective_max_papers,
        "max_edges": effective_max_edges,
        "depth": effective_depth,
        "seed_limit": min(preset["seed_limit"], effective_max_papers),
        "year_from": year_from,
        "year_to": year_to,
        "edge_type": cleaned_edge_type,
        "method": cleaned_method,
    }


def filter_evidence_edges(
    edges: list[dict[str, Any]],
    papers_by_id: dict[str, dict[str, Any]],
    *,
    edge_type: str | None,
    method: str | None,
) -> list[dict[str, Any]]:
    method_query = (method or "").strip().lower()
    filtered: list[dict[str, Any]] = []
    for edge in edges:
        if edge_type and edge.get("edge_type") != edge_type:
            continue
        if method_query and not edge_mentions_method(edge, papers_by_id, method_query):
            continue
        filtered.append(edge)
    return filtered


def edge_mentions_method(edge: dict[str, Any], papers_by_id: dict[str, dict[str, Any]], method_query: str) -> bool:
    values = [
        edge.get("source_method", ""),
        edge.get("target_method", ""),
    ]
    for paper_id in (edge.get("source_paper_id"), edge.get("target_paper_id")):
        paper = papers_by_id.get(paper_id or "", {})
        for item in paper.get("methods", []):
            values.append(item.get("canonical_name", ""))
    return any(method_query in str(value).lower() for value in values)


def method_names_by_paper(conn, paper_ids: list[str]) -> dict[str, list[str]]:
    methods = method_mentions_by_paper(conn, paper_ids)
    return {
        paper_id: [item["canonical_name"] for item in items]
        for paper_id, items in methods.items()
    }


def method_mentions_by_paper(conn, paper_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    if not paper_ids:
        return {}
    out: dict[str, list[dict[str, Any]]] = {paper_id: [] for paper_id in paper_ids}
    for batch in chunked(paper_ids, 400):
        placeholders = ",".join("?" for _ in batch)
        rows = conn.execute(
            f"""
            SELECT pm.paper_id, m.method_id, m.canonical_name, m.description,
                   pm.relationship, pm.confidence
            FROM paper_methods pm
            JOIN methods m ON m.method_id = pm.method_id
            WHERE pm.paper_id IN ({placeholders})
            ORDER BY pm.confidence DESC, m.canonical_name
            """,
            batch,
        ).fetchall()
        for row in rows:
            out.setdefault(row["paper_id"], []).append(
                {
                    "method_id": row["method_id"],
                    "canonical_name": row["canonical_name"],
                    "description": row["description"] or "",
                    "relationship": row["relationship"],
                    "confidence": row["confidence"],
                }
            )
    return out


def enrich_edges(edges: list[dict[str, Any]], papers_by_id: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for edge in edges:
        item = dict(edge)
        newer = papers_by_id.get(edge["source_paper_id"], {})
        older = papers_by_id.get(edge["target_paper_id"], {})
        item["newer_paper"] = {
            "paper_id": edge["source_paper_id"],
            "title": newer.get("title", ""),
            "year": newer.get("year"),
        }
        item["older_paper"] = {
            "paper_id": edge["target_paper_id"],
            "title": older.get("title", ""),
            "year": older.get("year"),
        }
        out.append(item)
    return out


def extract_bottlenecks(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for edge in edges:
        text = edge.get("bottleneck", "").strip()
        if not text:
            continue
        key = (edge["source_paper_id"], edge["target_paper_id"], text.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "older_paper_id": edge["target_paper_id"],
                "newer_paper_id": edge["source_paper_id"],
                "edge_type": edge["edge_type"],
                "dimension": edge.get("dimension", ""),
                "bottleneck": text,
                "confidence": edge.get("confidence", 0.0),
            }
        )
    return out


def extract_mechanisms(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for edge in edges:
        text = edge.get("mechanism", "").strip()
        if not text:
            continue
        key = (edge["source_paper_id"], edge["target_paper_id"], text.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "older_paper_id": edge["target_paper_id"],
                "newer_paper_id": edge["source_paper_id"],
                "edge_type": edge["edge_type"],
                "source_method": edge.get("source_method", ""),
                "target_method": edge.get("target_method", ""),
                "mechanism": text,
                "confidence": edge.get("confidence", 0.0),
            }
        )
    return out


def build_timeline(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for paper in papers:
        rows.append(
            {
                "year": paper.get("year"),
                "paper_id": paper["paper_id"],
                "title": paper["title"],
                "evidence_role": paper.get("evidence_role", "neighbor"),
                "methods": [method["canonical_name"] for method in paper.get("methods", [])[:6]],
            }
        )
    rows.sort(key=lambda item: (item["year"] is None, item["year"] or 9999, item["title"]))
    return rows


def evidence_prompt_context(
    query: str,
    timeline: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    bottlenecks: list[dict[str, Any]],
    mechanisms: list[dict[str, Any]],
) -> str:
    lines = [
        "Use this Intern Atlas evidence pack to support research idea generation.",
        "Ground claims in the listed paper IDs and avoid inventing papers or results.",
        f"Research query: {query}",
        "",
        "Timeline:",
    ]
    for item in timeline[:20]:
        year = item.get("year") or "unknown"
        methods = ", ".join(item.get("methods") or []) or "methods not extracted"
        lines.append(f"- [{year}] {item['title']} ({item['paper_id']}): {methods}")

    lines.extend(["", "Method-evolution edges:"])
    for edge in edges[:30]:
        newer = edge.get("newer_paper", {})
        older = edge.get("older_paper", {})
        newer_title = newer.get("title") or edge["source_paper_id"]
        older_title = older.get("title") or edge["target_paper_id"]
        tradeoff_part = f"; tradeoff={edge['tradeoff']}" if edge.get("tradeoff") else ""
        prov_part = f"; provenance={edge['provenance']}" if edge.get("provenance") else ""
        lines.append(
            f"- {older_title} -> {newer_title}: {edge['edge_type']}; "
            f"bottleneck={edge.get('bottleneck', '')}; mechanism={edge.get('mechanism', '')}"
            f"{tradeoff_part}{prov_part}"
        )

    lines.extend(["", "Bottlenecks to inspect:"])
    for item in bottlenecks[:12]:
        lines.append(f"- {item['dimension'] or 'unknown'}: {item['bottleneck']}")

    lines.extend(["", "Mechanisms to reuse or recombine:"])
    for item in mechanisms[:12]:
        lines.append(f"- {item['source_method'] or 'method'}: {item['mechanism']}")
    return "\n".join(lines)


def llm_tool_manifest() -> dict[str, Any]:
    return {
        "service": "Intern Atlas Local API",
        "purpose": "Provide evidence packs and graph lookups for LLM research agents.",
        "base_path": "/api/v1",
        "tools": [
            {
                "name": "intern_atlas_evidence_context",
                "method": "POST",
                "path": "/api/v1/evidence/context",
                "description": "Return papers, method-evolution edges, bottlenecks, mechanisms, and prompt context for a research query.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Research topic or idea seed."},
                        "max_papers": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
                        "max_edges": {"type": "integer", "minimum": 0, "maximum": 300, "default": 40},
                        "mode": {"type": "string", "enum": ["light", "balanced", "deep"], "default": "balanced"},
                        "depth": {"type": "integer", "minimum": 0, "maximum": 4},
                        "year_from": {"type": "integer", "minimum": 1900, "maximum": 2100},
                        "year_to": {"type": "integer", "minimum": 1900, "maximum": 2100},
                        "edge_type": {"type": "string"},
                        "method": {"type": "string"},
                        "include_prompt_context": {"type": "boolean", "default": True},
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            },
            {
                "name": "intern_atlas_hosted_evidence_context",
                "method": "POST",
                "path": "/api/v1/remote/evidence/context",
                "description": "Proxy the same evidence-pack request to a hosted Intern Atlas API through the local server.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Research topic or idea seed."},
                        "max_papers": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
                        "max_edges": {"type": "integer", "minimum": 0, "maximum": 300, "default": 40},
                        "mode": {"type": "string", "enum": ["light", "balanced", "deep"], "default": "balanced"},
                        "depth": {"type": "integer", "minimum": 0, "maximum": 4},
                        "year_from": {"type": "integer", "minimum": 1900, "maximum": 2100},
                        "year_to": {"type": "integer", "minimum": 1900, "maximum": 2100},
                        "edge_type": {"type": "string"},
                        "method": {"type": "string"},
                        "include_prompt_context": {"type": "boolean", "default": True},
                        "base_url": {"type": "string", "description": "Optional hosted API base URL."},
                        "api_key": {"type": "string", "description": "Optional hosted API bearer token."},
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            },
            {
                "name": "intern_atlas_hosted_query",
                "method": "POST",
                "path": "/api/v1/remote/query",
                "description": "Proxy a natural-language subgraph query to the hosted website graph API.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "max_nodes": {"type": "integer", "minimum": 1, "maximum": 300, "default": 30},
                        "base_url": {"type": "string", "description": "Optional website or API root URL."},
                        "api_key": {"type": "string", "description": "Optional hosted API bearer token."},
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            },
            {
                "name": "intern_atlas_hosted_evolution_chain",
                "method": "POST",
                "path": "/api/v1/remote/visualization/evolution-chain",
                "description": "Return hosted website evolution-chain visualization data for a domain.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "domain": {"type": "string"},
                        "max_chains": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
                        "max_depth": {"type": "integer", "minimum": 2, "maximum": 15, "default": 8},
                        "strategy": {"type": "string", "enum": ["mcts", "beam"], "default": "mcts"},
                        "base_url": {"type": "string", "description": "Optional website or API root URL."},
                        "api_key": {"type": "string", "description": "Optional hosted API bearer token."},
                    },
                    "required": ["domain"],
                    "additionalProperties": False,
                },
            },
            {
                "name": "intern_atlas_search_methods",
                "method": "GET",
                "path": "/api/v1/methods/search",
                "description": "Search extracted method entities by name or description.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "q": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
                    },
                    "required": ["q"],
                    "additionalProperties": False,
                },
            },
            {
                "name": "intern_atlas_evolution_edges",
                "method": "GET",
                "path": "/api/v1/evolution/edges",
                "description": "List method-evolution edges, optionally filtered by method, edge type, or paper id.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "paper_id": {"type": "string"},
                        "edge_type": {"type": "string"},
                        "method": {"type": "string"},
                        "year_from": {"type": "integer", "minimum": 1900, "maximum": 2100},
                        "year_to": {"type": "integer", "minimum": 1900, "maximum": 2100},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 100},
                    },
                    "additionalProperties": False,
                },
            },
            {
                "name": "intern_atlas_paper_neighborhood",
                "method": "GET",
                "path": "/api/v1/papers/{paper_id}/neighborhood",
                "description": "Return a bounded local subgraph around one paper.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "paper_id": {"type": "string"},
                        "depth": {"type": "integer", "minimum": 0, "maximum": 4, "default": 1},
                        "limit": {"type": "integer", "minimum": 10, "maximum": 300, "default": 100},
                    },
                    "required": ["paper_id"],
                    "additionalProperties": False,
                },
            },
            {
                "name": "intern_atlas_find_path",
                "method": "GET",
                "path": "/api/v1/path",
                "description": "Find a shortest bridge path (mode=bridge) or mechanism-covering lineage backbone (mode=lineage) connecting two papers.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "from_id": {"type": "string"},
                        "to_id": {"type": "string"},
                        "direction": {"type": "string", "enum": ["evolution", "ancestry", "both"], "default": "both"},
                        "mode": {"type": "string", "enum": ["bridge", "lineage"], "default": "bridge"},
                        "max_depth": {"type": "integer", "minimum": 1, "maximum": 12, "default": 8},
                    },
                    "required": ["from_id", "to_id"],
                    "additionalProperties": False,
                },
            },
            {
                "name": "intern_atlas_get_paper",
                "method": "GET",
                "path": "/api/papers/{paper_id}",
                "description": "Fetch full metadata, abstract, and extracted methods for a single paper ID.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "paper_id": {"type": "string"},
                    },
                    "required": ["paper_id"],
                    "additionalProperties": False,
                },
            },
        ],
    }


def bfs_papers(conn, start_id: str, *, depth: int, max_nodes: int) -> set[str]:
    exists = conn.execute("SELECT 1 FROM papers WHERE internal_id = ?", (start_id,)).fetchone()
    if not exists:
        return set()
    visited = {start_id}
    frontier = deque([(start_id, 0)])
    while frontier and len(visited) < max_nodes:
        current, d = frontier.popleft()
        if d >= depth:
            continue
        rows = conn.execute(
            """
            SELECT source_id AS neighbor
            FROM citations
            WHERE target_id = ?
              AND fine_edge_type IS NOT NULL AND fine_edge_type != 'background'
            UNION
            SELECT target_id AS neighbor
            FROM citations
            WHERE source_id = ?
              AND fine_edge_type IS NOT NULL AND fine_edge_type != 'background'
            """,
            (current, current),
        ).fetchall()
        for row in rows:
            nid = row["neighbor"]
            if nid not in visited:
                visited.add(nid)
                frontier.append((nid, d + 1))
                if len(visited) >= max_nodes:
                    break
    return visited


def directed_bfs_papers(
    conn,
    start_id: str,
    *,
    direction: str,
    depth: int,
    max_nodes: int,
) -> set[str]:
    exists = conn.execute("SELECT 1 FROM papers WHERE internal_id = ?", (start_id,)).fetchone()
    if not exists:
        return set()
    visited = {start_id}
    frontier = deque([(start_id, 0)])
    if direction == "ancestry":
        # Older papers that current cites (source_id -> target_id)
        sql = """
            SELECT target_id AS neighbor
            FROM citations
            WHERE source_id = ?
              AND fine_edge_type IS NOT NULL AND fine_edge_type != 'background'
            ORDER BY COALESCE(fine_confidence, 0) DESC
        """
    elif direction == "branch":
        # Newer papers that extend/build on current (source_id -> target_id = current)
        sql = """
            SELECT source_id AS neighbor
            FROM citations
            WHERE target_id = ?
              AND fine_edge_type IS NOT NULL AND fine_edge_type != 'background'
            ORDER BY COALESCE(fine_confidence, 0) DESC
        """
    else:
        return bfs_papers(conn, start_id, depth=depth, max_nodes=max_nodes)

    while frontier and len(visited) < max_nodes:
        current, d = frontier.popleft()
        if d >= depth:
            continue
        for row in conn.execute(sql, (current,)).fetchall():
            nid = row["neighbor"]
            if nid not in visited:
                visited.add(nid)
                frontier.append((nid, d + 1))
                if len(visited) >= max_nodes:
                    break
    return visited


def _lineage_edge_reward(edge: dict[str, Any], seen_transitions: set[str], *, years: dict[str, int | None]) -> tuple[float, str | None]:
    """Compute incremental mechanism-coverage score minus evidence risk and hop penalty.

    Implements F(P) = sum_{m in M(P)} w_m - alpha * sum r_e - beta * |P| so intermediate
    milestones that introduce distinct, high-confidence mechanisms beat shortcut edges.
    """
    etype = str(edge.get("edge_type") or "").lower()
    if etype not in LINEAGE_EDGE_TYPES:
        return -10.0, None
    conf = max(0.05, min(1.0, float(edge.get("confidence") or 0.5)))
    risk = -math.log(conf)

    mech = (edge.get("mechanism") or "").strip().lower()
    bneck = (edge.get("bottleneck") or "").strip().lower()
    trans_key = f"{etype}:{mech[:80] or bneck[:80]}" if (mech or bneck) else None

    type_w = 1.15 if etype in {"improves", "extends", "replaces", "adapts"} else 0.85
    gain = 0.0
    if trans_key and trans_key not in seen_transitions:
        gain = type_w
    elif not trans_key:
        gain = 0.25

    # Temporal consistency bonus when step progresses cleanly within typical research cycle
    y_old = years.get(edge["target_paper_id"])
    y_new = years.get(edge["source_paper_id"])
    temporal_bonus = 0.0
    if y_old is not None and y_new is not None:
        gap = y_new - y_old
        if 0 <= gap <= 4:
            temporal_bonus = 0.15
        elif gap < 0:
            temporal_bonus = -0.6

    alpha = 0.35
    beta = 0.25
    return gain + temporal_bonus - alpha * risk - beta, trans_key


def find_lineage_path(
    conn,
    from_id: str,
    to_id: str,
    *,
    direction: str = "evolution",
    max_depth: int = 8,
    beam_width: int = 24,
) -> list[dict[str, Any]]:
    """Recover the highest-explanatory-value lineage chain between two papers.

    Unlike shortest-hop bridge BFS, lineage mode excludes baseline `compares` edges and
    maximizes distinct (bottleneck -> mechanism) coverage minus evidence risk & length penalty.
    """
    if from_id == to_id:
        return []
    for pid in (from_id, to_id):
        if not conn.execute("SELECT 1 FROM papers WHERE internal_id = ?", (pid,)).fetchone():
            return []

    eff_dir = direction if direction in {"evolution", "ancestry"} else "evolution"
    # Preload years for temporal consistency scoring
    years = {
        row["internal_id"]: row["year"]
        for row in conn.execute("SELECT internal_id, year FROM papers").fetchall()
    }
    placeholders = ",".join("?" for _ in LINEAGE_EDGE_TYPES)
    lineage_types = tuple(sorted(LINEAGE_EDGE_TYPES))

    def outgoing(node_id: str) -> list[tuple[str, dict[str, Any]]]:
        out: list[tuple[str, dict[str, Any]]] = []
        if eff_dir == "evolution":
            rows = conn.execute(
                f"""
                SELECT * FROM citations
                WHERE target_id = ? AND fine_edge_type IN ({placeholders})
                ORDER BY COALESCE(fine_confidence, 0) DESC
                """,
                (node_id, *lineage_types),
            ).fetchall()
            for r in rows:
                out.append((r["source_id"], edge_summary(r)))
        else:
            rows = conn.execute(
                f"""
                SELECT * FROM citations
                WHERE source_id = ? AND fine_edge_type IN ({placeholders})
                ORDER BY COALESCE(fine_confidence, 0) DESC
                """,
                (node_id, *lineage_types),
            ).fetchall()
            for r in rows:
                out.append((r["target_id"], edge_summary(r)))
        return out

    # Beam state: (score, current_node, path_edges, visited_nodes, seen_transitions)
    beam: list[tuple[float, str, list[dict[str, Any]], frozenset[str], frozenset[str]]] = [
        (0.0, from_id, [], frozenset([from_id]), frozenset())
    ]
    completed: list[tuple[float, list[dict[str, Any]]]] = []

    for _step in range(max_depth):
        next_beam: list[tuple[float, str, list[dict[str, Any]], frozenset[str], frozenset[str]]] = []
        for score, curr, path, visited, seen_trans in beam:
            for nxt, edge in outgoing(curr):
                if nxt in visited:
                    continue
                delta, trans_key = _lineage_edge_reward(edge, set(seen_trans), years=years)
                new_score = score + delta
                new_path = path + [edge]
                new_trans = seen_trans | ({trans_key} if trans_key else set())
                if nxt == to_id:
                    completed.append((new_score, new_path))
                else:
                    next_beam.append((new_score, nxt, new_path, visited | {nxt}, new_trans))
        if not next_beam:
            break
        next_beam.sort(key=lambda item: (-item[0], len(item[2]), item[1]))
        beam = next_beam[:beam_width]

    if not completed:
        return []
    completed.sort(key=lambda item: (-item[0], -len(item[1])))
    return completed[0][1]


def find_evolution_path(
    conn,
    from_id: str,
    to_id: str,
    *,
    direction: str = "both",
    max_depth: int = 8,
    mode: str = "bridge",
) -> list[dict[str, Any]]:
    if mode == "lineage":
        if direction == "both":
            # Try forward evolution first, then ancestry
            fwd = find_lineage_path(conn, from_id, to_id, direction="evolution", max_depth=max_depth)
            if fwd:
                return fwd
            return find_lineage_path(conn, from_id, to_id, direction="ancestry", max_depth=max_depth)
        return find_lineage_path(conn, from_id, to_id, direction=direction, max_depth=max_depth)

    if from_id == to_id:
        return []
    for pid in (from_id, to_id):
        if not conn.execute("SELECT 1 FROM papers WHERE internal_id = ?", (pid,)).fetchone():
            return []
    # BFS over edges: in citations, source_id is newer paper and target_id is older paper.
    # direction='evolution': older -> newer (follow target_id -> source_id)
    # direction='ancestry': newer -> older (follow source_id -> target_id)
    # direction='both': either direction
    visited = {from_id}
    frontier: deque[tuple[str, list[dict[str, Any]]]] = deque([(from_id, [])])
    while frontier:
        current, path = frontier.popleft()
        if len(path) >= max_depth:
            continue
        neighbors: list[tuple[str, dict[str, Any]]] = []
        if direction in {"evolution", "both"}:
            for row in conn.execute(
                """
                SELECT * FROM citations
                WHERE target_id = ? AND fine_edge_type IS NOT NULL AND fine_edge_type != 'background'
                ORDER BY COALESCE(fine_confidence, 0) DESC
                """,
                (current,),
            ).fetchall():
                neighbors.append((row["source_id"], edge_summary(row)))
        if direction in {"ancestry", "both"}:
            for row in conn.execute(
                """
                SELECT * FROM citations
                WHERE source_id = ? AND fine_edge_type IS NOT NULL AND fine_edge_type != 'background'
                ORDER BY COALESCE(fine_confidence, 0) DESC
                """,
                (current,),
            ).fetchall():
                neighbors.append((row["target_id"], edge_summary(row)))
        for nxt, edge in neighbors:
            if nxt in visited:
                continue
            new_path = path + [edge]
            if nxt == to_id:
                return new_path
            visited.add(nxt)
            frontier.append((nxt, new_path))
    return []


def evaluate_lineage_benchmark(
    conn,
    reference_chains: list[dict[str, Any]],
    *,
    mode: str = "lineage",
    max_depth: int = 8,
) -> dict[str, Any]:
    """Compute Node Recall (NR), Edge Recall (ER), and Chain Alignment Score (CAS)."""
    per_chain: list[dict[str, Any]] = []
    for item in reference_chains:
        ref_nodes = list(item.get("nodes") or [])
        if len(ref_nodes) < 2:
            continue
        start_id, end_id = ref_nodes[0], ref_nodes[-1]
        direction = str(item.get("direction") or "evolution")
        hops = find_evolution_path(
            conn,
            start_id,
            end_id,
            direction=direction,
            max_depth=max_depth,
            mode=mode,
        )
        pred_nodes: list[str] = []
        pred_pairs: set[tuple[str, str]] = set()
        if hops:
            pred_nodes.append(start_id)
            curr = start_id
            for h in hops:
                nxt = h["source_paper_id"] if h["target_paper_id"] == curr else h["target_paper_id"]
                pred_pairs.add((curr, nxt))
                pred_nodes.append(nxt)
                curr = nxt

        ref_set = set(ref_nodes)
        pred_set = set(pred_nodes)
        nr = len(ref_set & pred_set) / len(ref_set)

        ref_pairs = {(ref_nodes[i], ref_nodes[i + 1]) for i in range(len(ref_nodes) - 1)}
        er = len(ref_pairs & pred_pairs) / len(ref_pairs) if ref_pairs else 0.0

        # LCS length over reference node order for Chain Alignment Score
        dp = [[0] * (len(pred_nodes) + 1) for _ in range(len(ref_nodes) + 1)]
        for i, rn in enumerate(ref_nodes, 1):
            for j, pn in enumerate(pred_nodes, 1):
                if rn == pn:
                    dp[i][j] = dp[i - 1][j - 1] + 1
                else:
                    dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
        cas = dp[len(ref_nodes)][len(pred_nodes)] / len(ref_nodes)
        per_chain.append(
            {
                "name": item.get("name") or f"{start_id}->{end_id}",
                "expected_nodes": ref_nodes,
                "predicted_nodes": pred_nodes,
                "node_recall": round(nr, 4),
                "edge_recall": round(er, 4),
                "chain_alignment": round(cas, 4),
            }
        )

    n = len(per_chain)
    return {
        "mode": mode,
        "chains_evaluated": n,
        "node_recall": round(sum(c["node_recall"] for c in per_chain) / n, 4) if n else 0.0,
        "edge_recall": round(sum(c["edge_recall"] for c in per_chain) / n, 4) if n else 0.0,
        "chain_alignment": round(sum(c["chain_alignment"] for c in per_chain) / n, 4) if n else 0.0,
        "results": per_chain,
    }


def subgraph(conn, paper_ids: set[str], *, center_id: str | None = None) -> dict[str, Any]:
    if not paper_ids:
        return {"papers": {}, "edges": [], "center_id": center_id}
    id_list = list(paper_ids)
    papers: dict[str, dict[str, Any]] = {}
    edge_map: dict[tuple[str, str], dict[str, Any]] = {}
    for batch in chunked(id_list, 400):
        placeholders = ",".join("?" for _ in batch)
        for row in conn.execute(f"SELECT * FROM papers WHERE internal_id IN ({placeholders})", batch):
            papers[row["internal_id"]] = paper_summary(row)
    # Filter BOTH endpoints inside SQL before applying LIMIT so external high-confidence
    # edges can never push valid internal edges out of the result.
    for src_batch in chunked(id_list, 300):
        src_ph = ",".join("?" for _ in src_batch)
        for tgt_batch in chunked(id_list, 300):
            tgt_ph = ",".join("?" for _ in tgt_batch)
            for row in conn.execute(
                f"""
                SELECT * FROM citations
                WHERE source_id IN ({src_ph}) AND target_id IN ({tgt_ph})
                  AND fine_edge_type IS NOT NULL AND fine_edge_type != 'background'
                ORDER BY COALESCE(fine_confidence, 0) DESC
                LIMIT 800
                """,
                src_batch + tgt_batch,
            ).fetchall():
                edge_map[(row["source_id"], row["target_id"])] = edge_summary(row)
    edges = sorted(edge_map.values(), key=lambda item: float(item.get("confidence") or 0.0), reverse=True)[:800]
    return {
        "papers": papers,
        "edges": edges,
        "center_id": center_id,
    }


def prompt_context(query: str, papers: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    lines = [f"Research query: {query}", "", "Relevant papers:"]
    for idx, paper in enumerate(papers, 1):
        lines.append(f"{idx}. [{paper.get('year')}] {paper.get('title')} ({paper.get('paper_id')})")
    lines.append("")
    lines.append("Method-evolution edges:")
    for idx, edge in enumerate(edges, 1):
        lines.append(
            f"{idx}. {edge['source_paper_id']} {edge['edge_type']} {edge['target_paper_id']}; "
            f"bottleneck={edge.get('bottleneck', '')}; mechanism={edge.get('mechanism', '')}"
        )
    return "\n".join(lines)
