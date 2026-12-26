"""Zero-dependency JSON-RPC 2.0 stdio MCP server for Intern Atlas.

Run locally against a SQLite graph:
    intern-atlas mcp --db outputs/curated.db

Or against the hosted Intern Atlas API:
    intern-atlas mcp --remote
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, TextIO

from .db import connect, has_fts_table, paper_summary, search_papers_fts
from .evidence import (
    bfs_papers,
    build_evidence_pack,
    directed_bfs_papers,
    fetch_edges,
    fetch_methods,
    find_evolution_path,
    subgraph,
)
from .remote import InternAtlasClient
from .research import (
    ResearchCaseStore,
    atlas_landscape,
    export_paper_pack,
    frontier_gaps,
    prior_art_radar,
)

PROTOCOL_VERSION = "2024-11-05"

_MCP_MODE_DEFAULTS = {
    "light": (12, 18),
    "balanced": (20, 40),
    "deep": (60, 150),
}

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "intern_atlas_evidence_context",
        "description": (
            "Retrieve a structured methodology-evolution evidence pack (papers, "
            "bottlenecks, mechanisms, tradeoffs, provenance, and timeline) for a research query. "
            "Defaults to format='compact' to conserve agent context tokens; use format='full' for abstracts "
            "or call intern_atlas_get_paper for individual paper abstracts."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Research topic, method, or bottleneck."},
                "mode": {"type": "string", "enum": ["light", "balanced", "deep"], "default": "balanced"},
                "format": {
                    "type": "string",
                    "enum": ["compact", "full", "prompt"],
                    "default": "compact",
                    "description": "compact omits full abstracts and duplicate prompt text; prompt returns only ready-to-paste context; full returns complete payload.",
                },
                "max_papers": {"type": "integer", "minimum": 1, "maximum": 100},
                "max_edges": {"type": "integer", "minimum": 0, "maximum": 300},
                "depth": {"type": "integer", "minimum": 0, "maximum": 4},
                "year_from": {"type": "integer"},
                "year_to": {"type": "integer"},
                "edge_type": {"type": "string"},
                "method": {"type": "string"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "intern_atlas_search_papers",
        "description": "Search papers in the methodology graph using FTS5 full-text search with substring fallback.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 15},
            },
            "required": ["query"],
        },
    },
    {
        "name": "intern_atlas_get_paper",
        "description": "Fetch full metadata, abstract, and extracted methods for a single paper ID (use after compact search).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paper_id": {"type": "string"},
            },
            "required": ["paper_id"],
        },
    },
    {
        "name": "intern_atlas_search_methods",
        "description": "Search canonical methods and aliases extracted across papers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
            "required": ["query"],
        },
    },
    {
        "name": "intern_atlas_evolution_edges",
        "description": "Filter methodology-evolution edges by paper ID, method, edge type, or year range.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paper_id": {"type": "string"},
                "method": {"type": "string"},
                "edge_type": {"type": "string"},
                "year_from": {"type": "integer"},
                "year_to": {"type": "integer"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 40},
            },
        },
    },
    {
        "name": "intern_atlas_paper_neighborhood",
        "description": "Inspect a paper's local neighborhood, ancestry (older predecessors), or descendant branch.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paper_id": {"type": "string"},
                "direction": {"type": "string", "enum": ["both", "ancestry", "branch"], "default": "both"},
                "depth": {"type": "integer", "minimum": 1, "maximum": 4, "default": 2},
                "limit": {"type": "integer", "minimum": 5, "maximum": 200, "default": 60},
            },
            "required": ["paper_id"],
        },
    },
    {
        "name": "intern_atlas_find_path",
        "description": (
            "Find a connecting path between two papers. mode='bridge' returns the shortest hop connection; "
            "mode='lineage' recovers the highest-explanatory-value evolutionary backbone (excluding pure 'compares')."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "from_id": {"type": "string"},
                "to_id": {"type": "string"},
                "direction": {"type": "string", "enum": ["evolution", "ancestry", "both"], "default": "both"},
                "mode": {"type": "string", "enum": ["bridge", "lineage"], "default": "bridge"},
                "max_depth": {"type": "integer", "minimum": 1, "maximum": 12, "default": 8},
            },
            "required": ["from_id", "to_id"],
        },
    },
    {
        "name": "intern_atlas_evolution_chain",
        "description": "Retrieve hosted SGT-MCTS or beam-search method evolution chains for a research domain (requires --remote).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {"type": "string"},
                "max_chains": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
                "max_depth": {"type": "integer", "minimum": 2, "maximum": 15, "default": 8},
                "strategy": {"type": "string", "enum": ["mcts", "beam"], "default": "mcts"},
            },
            "required": ["domain"],
        },
    },
    {
        "name": "atlas_landscape",
        "description": (
            "High-level composite tool: map a research topic into distinct technical branches, "
            "foundational works, latest challengers, and a 5-paper minimal reading path. Saves a reusable ResearchCase."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Research topic or method family to map."},
                "case_id": {"type": "string", "description": "Optional existing ResearchCase ID to update."},
                "max_papers": {"type": "integer", "minimum": 5, "maximum": 80, "default": 30},
            },
            "required": ["topic"],
        },
    },
    {
        "name": "atlas_idea_radar",
        "description": (
            "High-level composite tool: decompose a research idea or abstract into 5 structured claim slots, "
            "detect 3-tier prior-art collisions (never splicing unrelated papers), list Reviewer-2 must-cite baselines, "
            "and save a reusable ResearchCase."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "idea": {"type": "string", "description": "Research idea, hypothesis, or draft abstract."},
                "topic": {"type": "string", "description": "Optional topic query to scope hosted retrieval."},
                "case_id": {"type": "string", "description": "Optional existing ResearchCase ID."},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8},
            },
            "required": ["idea"],
        },
    },
    {
        "name": "atlas_frontier",
        "description": (
            "High-level composite tool: build a Technical-Debt Ledger over unresolved frontier trade-offs "
            "and recommend cross-branch mechanism transfers with minimal falsification experiments."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Topic query (optional if case_id is given or using local DB)."},
                "case_id": {"type": "string", "description": "Optional existing ResearchCase ID."},
                "max_gaps": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8},
            },
        },
    },
    {
        "name": "atlas_related_work",
        "description": (
            "High-level composite tool: generate a publication-ready Related Work pack (contribution-edge Markdown & "
            "LaTeX booktabs comparison matrix, bottleneck-structured Related Work skeleton, clean BibTeX, and Mermaid DAG)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Topic heading for the Related Work pack."},
                "case_id": {"type": "string", "description": "Optional ResearchCase ID from atlas_idea_radar or atlas_landscape."},
                "paper_ids": {"type": "array", "items": {"type": "string"}, "description": "Optional explicit paper IDs to include."},
            },
        },
    },
]

MCP_PROMPTS: list[dict[str, Any]] = [
    {
        "name": "proposal",
        "description": "End-to-end topic onboarding + idea stress-test + Reviewer-2 baseline checklist.",
        "arguments": [
            {"name": "topic", "description": "Research direction or method family", "required": True},
            {"name": "idea", "description": "Proposed research idea or abstract", "required": True},
        ],
    },
    {
        "name": "challenge_idea",
        "description": "Ruthlessly stress-test a research idea for prior-art collisions and missing baselines.",
        "arguments": [
            {"name": "idea", "description": "Draft research idea or abstract", "required": True},
        ],
    },
    {
        "name": "write_related_work",
        "description": "Compile a grounded Related Work section, LaTeX comparison table, and BibTeX from a ResearchCase.",
        "arguments": [
            {"name": "topic", "description": "Topic or section title", "required": True},
            {"name": "case_id", "description": "Optional ResearchCase ID", "required": False},
        ],
    },
]


def _format_evidence_output(pack: dict[str, Any], fmt: str) -> dict[str, Any]:
    if fmt == "full":
        return pack
    if fmt == "prompt":
        return {
            "query": pack.get("query", ""),
            "source": pack.get("source", "local"),
            "status": pack.get("status", "ok"),
            "counts": pack.get("counts", {}),
            "parameters": pack.get("parameters", {}),
            "suggested_prompt_context": pack.get("suggested_prompt_context", ""),
        }
    # Default 'compact': drop long abstracts & duplicate prompt text to save agent context budget
    slim_papers = [
        {
            "paper_id": p.get("paper_id"),
            "title": p.get("title"),
            "year": p.get("year"),
            "venue": p.get("venue") or "",
            "evidence_role": p.get("evidence_role") or "",
            "methods": [
                m.get("canonical_name") if isinstance(m, dict) else str(m)
                for m in (p.get("methods") or [])[:6]
            ],
        }
        for p in (pack.get("papers") or [])
    ]
    slim_edges = [
        {
            "source_paper_id": e.get("source_paper_id"),
            "target_paper_id": e.get("target_paper_id"),
            "edge_type": e.get("edge_type"),
            "confidence": e.get("confidence"),
            "bottleneck": e.get("bottleneck") or "",
            "mechanism": e.get("mechanism") or "",
            **({"tradeoff": e["tradeoff"]} if e.get("tradeoff") else {}),
            **({"provenance": e["provenance"]} if e.get("provenance") else {}),
            **({"contexts": e["contexts"]} if e.get("contexts") else {}),
        }
        for e in (pack.get("method_edges") or [])
    ]
    out: dict[str, Any] = {
        "query": pack.get("query", ""),
        "source": pack.get("source", "local"),
        "status": pack.get("status", "ok"),
        "format": "compact",
        "counts": pack.get("counts", {}),
        "parameters": pack.get("parameters", {}),
        "papers": slim_papers,
        "method_edges": slim_edges,
    }
    if pack.get("warnings"):
        out["warnings"] = pack["warnings"]
    return out


class InternAtlasMCPServer:
    """Minimal stdio MCP server backed by a local SQLite graph or hosted API."""

    def __init__(
        self,
        *,
        db_path: str | Path | None = None,
        remote: bool = False,
        base_url: str | None = None,
        api_key: str | None = None,
    ) -> None:
        if not remote and not db_path:
            raise ValueError("Provide db_path or set remote=True.")
        self.remote = remote
        self._conn = connect(db_path, readonly=True) if db_path and not remote else None
        self._client = InternAtlasClient(base_url, api_key=api_key) if remote else None
        self._cases = ResearchCaseStore()

    def _load_composite_scope(self, args: dict[str, Any], *, fallback_query: str = "") -> tuple[Any, dict[str, Any] | None, list[dict[str, Any]] | None]:
        case_id = str(args.get("case_id") or "").strip()
        if case_id:
            saved = self._cases.load(case_id)
            if saved and saved.get("papers") is not None and saved.get("edges") is not None:
                return None, saved["papers"], saved["edges"]
        if not self.remote:
            return self._conn, None, None
        assert self._client is not None
        q = str(args.get("topic") or fallback_query or "").strip()
        if not q:
            raise ValueError("Provide 'topic' or an existing 'case_id' in --remote mode.")
        pack = self._client.evidence_context(
            q,
            mode="deep",
            max_papers=self._clamp(args.get("max_papers"), 10, 80, 36),
            max_edges=120,
            include_prompt_context=False,
        )
        pmap = {p["paper_id"]: p for p in (pack.get("papers") or []) if p.get("paper_id")}
        return None, pmap, list(pack.get("method_edges") or [])

    def _call_composite_tool(self, name: str, args: dict[str, Any]) -> Any:
        case_id = str(args.get("case_id") or "").strip() or None
        if name == "atlas_landscape":
            topic = str(args["topic"])
            conn, pmap, elist = self._load_composite_scope(args, fallback_query=topic)
            res = atlas_landscape(conn, topic=topic, papers=pmap, edges=elist)
            saved = self._cases.save(
                case_id=case_id,
                payload={"topic": topic, "landscape": res, **({"papers": pmap, "edges": elist} if pmap is not None else {})},
            )
            return {**res, "case_id": f"{saved['case_id']}@{saved['revision']}"}
        if name == "atlas_idea_radar":
            idea = str(args["idea"])
            topic = str(args.get("topic") or idea[:120])
            conn, pmap, elist = self._load_composite_scope(args, fallback_query=topic)
            res = prior_art_radar(
                conn,
                idea=idea,
                papers=pmap,
                edges=elist,
                top_k=self._clamp(args.get("top_k"), 1, 20, 8),
            )
            saved = self._cases.save(
                case_id=case_id,
                payload={"topic": topic, "idea": idea, "radar": res, **({"papers": pmap, "edges": elist} if pmap is not None else {})},
            )
            return {**res, "case_id": f"{saved['case_id']}@{saved['revision']}"}
        if name == "atlas_frontier":
            topic = str(args.get("topic") or "")
            conn, pmap, elist = self._load_composite_scope(args, fallback_query=topic)
            res = frontier_gaps(
                conn,
                papers=pmap,
                edges=elist,
                max_gaps=self._clamp(args.get("max_gaps"), 1, 20, 8),
            )
            saved = self._cases.save(
                case_id=case_id,
                payload={"topic": topic, "frontier": res, **({"papers": pmap, "edges": elist} if pmap is not None else {})},
            )
            return {**res, "case_id": f"{saved['case_id']}@{saved['revision']}"}
        if name == "atlas_related_work":
            topic = str(args.get("topic") or "")
            conn, pmap, elist = self._load_composite_scope(args, fallback_query=topic)
            paper_ids = args.get("paper_ids") if isinstance(args.get("paper_ids"), list) else None
            res = export_paper_pack(conn, topic=topic, paper_ids=paper_ids, papers=pmap, edges=elist)
            saved = self._cases.save(case_id=case_id, payload={"topic": topic, "paper_pack_counts": res["counts"]})
            return {**res, "case_id": f"{saved['case_id']}@{saved['revision']}"}
        raise KeyError(f"Unknown composite tool: {name}")

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> Any:
        args = arguments or {}
        if name in {"atlas_landscape", "atlas_idea_radar", "atlas_frontier", "atlas_related_work"}:
            return self._call_composite_tool(name, args)
        if self.remote:
            return self._call_remote_tool(name, args)
        return self._call_local_tool(name, args)

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
        if self._client is not None:
            self._client.close()

    @staticmethod
    def _clamp(value: Any, lo: int, hi: int, default: int) -> int:
        try:
            n = int(value)
        except (TypeError, ValueError):
            n = default
        return max(lo, min(hi, n))

    def _call_local_tool(self, name: str, args: dict[str, Any]) -> Any:
        assert self._conn is not None
        conn = self._conn
        if name == "intern_atlas_evidence_context":
            mode = str(args.get("mode", "balanced"))
            fmt = str(args.get("format", "compact"))
            if fmt not in {"compact", "full", "prompt"}:
                fmt = "compact"
            def_papers, def_edges = _MCP_MODE_DEFAULTS.get(mode, _MCP_MODE_DEFAULTS["balanced"])
            pack = build_evidence_pack(
                conn,
                str(args["query"]),
                max_papers=self._clamp(args.get("max_papers"), 1, 100, def_papers),
                max_edges=self._clamp(args.get("max_edges"), 0, 300, def_edges),
                mode=mode,
                depth=self._clamp(args["depth"], 0, 4, 1) if args.get("depth") is not None else None,
                year_from=args.get("year_from"),
                year_to=args.get("year_to"),
                edge_type=args.get("edge_type"),
                method=args.get("method"),
                include_prompt_context=(fmt in {"full", "prompt"}),
            )
            return _format_evidence_output(pack, fmt)
        if name == "intern_atlas_search_papers":
            q = str(args["query"]).strip()
            limit = self._clamp(args.get("limit"), 1, 50, 15)
            if not q:
                return []
            if has_fts_table(conn, "papers_fts"):
                rows = search_papers_fts(conn, q, limit=limit)
                if rows:
                    return [paper_summary(r) for r in rows]
            rows = conn.execute(
                "SELECT * FROM papers WHERE title LIKE ? OR abstract LIKE ? ORDER BY year DESC, title LIMIT ?",
                (f"%{q}%", f"%{q}%", limit),
            ).fetchall()
            return [paper_summary(r) for r in rows]
        if name == "intern_atlas_get_paper":
            pid = str(args["paper_id"])
            row = conn.execute("SELECT * FROM papers WHERE internal_id = ?", (pid,)).fetchone()
            if not row:
                raise ValueError(f"Paper not found: {pid}")
            paper = paper_summary(row)
            paper["methods"] = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT m.method_id, m.canonical_name, pm.relationship, pm.confidence
                    FROM paper_methods pm
                    JOIN methods m ON m.method_id = pm.method_id
                    WHERE pm.paper_id = ?
                    ORDER BY pm.confidence DESC
                    """,
                    (pid,),
                ).fetchall()
            ]
            return paper
        if name == "intern_atlas_search_methods":
            return fetch_methods(conn, q=str(args["query"]), limit=self._clamp(args.get("limit"), 1, 100, 20))
        if name == "intern_atlas_evolution_edges":
            return fetch_edges(
                conn,
                paper_id=args.get("paper_id"),
                edge_type=args.get("edge_type"),
                method=args.get("method"),
                year_from=args.get("year_from"),
                year_to=args.get("year_to"),
                limit=self._clamp(args.get("limit"), 1, 200, 40),
            )
        if name == "intern_atlas_paper_neighborhood":
            paper_id = str(args["paper_id"])
            direction = str(args.get("direction", "both"))
            depth = self._clamp(args.get("depth"), 1, 4, 2)
            limit = self._clamp(args.get("limit"), 5, 200, 60)
            ids = (
                bfs_papers(conn, paper_id, depth=depth, max_nodes=limit)
                if direction == "both"
                else directed_bfs_papers(conn, paper_id, direction=direction, depth=depth, max_nodes=limit)
            )
            return subgraph(conn, ids, center_id=paper_id)
        if name == "intern_atlas_find_path":
            return find_evolution_path(
                conn,
                str(args["from_id"]),
                str(args["to_id"]),
                direction=str(args.get("direction", "both")),
                mode=str(args.get("mode", "bridge")),
                max_depth=self._clamp(args.get("max_depth"), 1, 12, 8),
            )
        if name == "intern_atlas_evolution_chain":
            raise ValueError("intern_atlas_evolution_chain requires --remote mode (hosted SGT-MCTS service).")
        raise KeyError(f"Unknown tool: {name}")

    def _call_remote_tool(self, name: str, args: dict[str, Any]) -> Any:
        assert self._client is not None
        client = self._client
        if name == "intern_atlas_evidence_context":
            mode = str(args.get("mode", "balanced"))
            fmt = str(args.get("format", "compact"))
            if fmt not in {"compact", "full", "prompt"}:
                fmt = "compact"
            def_papers, def_edges = _MCP_MODE_DEFAULTS.get(mode, _MCP_MODE_DEFAULTS["balanced"])
            pack = client.evidence_context(
                str(args["query"]),
                max_papers=self._clamp(args.get("max_papers"), 1, 100, def_papers),
                max_edges=self._clamp(args.get("max_edges"), 0, 300, def_edges),
                mode=mode,
                depth=self._clamp(args["depth"], 0, 4, 1) if args.get("depth") is not None else None,
                year_from=args.get("year_from"),
                year_to=args.get("year_to"),
                edge_type=args.get("edge_type"),
                method=args.get("method"),
                include_prompt_context=(fmt in {"full", "prompt"}),
            )
            return _format_evidence_output(pack, fmt)
        if name == "intern_atlas_search_papers":
            return client.search_papers(str(args["query"]), limit=self._clamp(args.get("limit"), 1, 50, 15))
        if name == "intern_atlas_get_paper":
            return client.get_paper(str(args["paper_id"]))
        if name == "intern_atlas_paper_neighborhood":
            pid = str(args["paper_id"])
            direction = str(args.get("direction", "both"))
            depth = self._clamp(args.get("depth"), 1, 4, 2)
            limit = self._clamp(args.get("limit"), 5, 200, 60)
            if direction == "ancestry":
                return client.paper_ancestry(pid, depth=depth, limit=limit)
            if direction == "branch":
                return client.paper_branch(pid, depth=depth, limit=limit)
            return client.paper_neighborhood(pid, depth=depth, limit=limit)
        if name == "intern_atlas_find_path":
            return client.find_path(
                str(args["from_id"]),
                str(args["to_id"]),
                direction=str(args.get("direction", "both")),
                max_depth=self._clamp(args.get("max_depth"), 1, 12, 8),
            )
        if name == "intern_atlas_evolution_chain":
            return client.evolution_chain(
                str(args["domain"]),
                max_chains=self._clamp(args.get("max_chains"), 1, 10, 5),
                max_depth=self._clamp(args.get("max_depth"), 2, 15, 8),
                strategy=str(args.get("strategy", "mcts")),
            )
        if name == "intern_atlas_search_methods":
            return client.search_methods(str(args["query"]), limit=self._clamp(args.get("limit"), 1, 100, 20))
        if name == "intern_atlas_evolution_edges":
            return client.evolution_edges(
                paper_id=args.get("paper_id"),
                edge_type=args.get("edge_type"),
                method=args.get("method"),
                year_from=args.get("year_from"),
                year_to=args.get("year_to"),
                limit=self._clamp(args.get("limit"), 1, 200, 40),
            )
        raise KeyError(f"Unknown tool: {name}")

    def handle_message(self, msg: Any) -> dict[str, Any] | None:
        if not isinstance(msg, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: expected JSON object"},
            }
        has_id = "id" in msg
        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if not isinstance(method, str):
            return {
                "jsonrpc": "2.0",
                "id": req_id if has_id else None,
                "error": {"code": -32600, "message": "Invalid Request: missing method"},
            }

        # JSON-RPC 2.0 notifications have no id member and expect no response
        if not has_id:
            return None

        try:
            if method == "initialize":
                result: Any = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}, "prompts": {}},
                    "serverInfo": {"name": "intern-atlas", "version": "0.2.0"},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": MCP_TOOLS}
            elif method == "prompts/list":
                result = {"prompts": MCP_PROMPTS}
            elif method == "prompts/get":
                pname = str(params.get("name") or "")
                pargs = params.get("arguments") or {}
                if pname == "proposal":
                    text = (
                        f"Use Intern Atlas to run a rigorous proposal review for topic '{pargs.get('topic', '')}' "
                        f"and idea: {pargs.get('idea', '')}. First call atlas_idea_radar, challenge any 'first' claim "
                        "using returned paper_ids, list Reviewer-2 must-cite baselines, then call atlas_frontier "
                        "and atlas_related_work using the returned case_id."
                    )
                elif pname == "challenge_idea":
                    text = (
                        f"Call atlas_idea_radar on: {pargs.get('idea', '')}. Lead with direct collisions and "
                        "must-cite baselines, clearly separating covered claims from differentiable experiments."
                    )
                elif pname == "write_related_work":
                    text = (
                        f"Call atlas_related_work for topic '{pargs.get('topic', '')}' "
                        + (f"using case_id='{pargs['case_id']}' " if pargs.get("case_id") else "")
                        + "and produce a bottleneck-structured Related Work with LaTeX booktabs table and BibTeX."
                    )
                else:
                    raise KeyError(f"Unknown prompt: {pname}")
                result = {
                    "description": pname,
                    "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
                }
            elif method == "tools/call":
                tool_name = str(params.get("name") or "")
                tool_args = params.get("arguments") or {}
                output = self.call_tool(tool_name, tool_args)
                result = {
                    "content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False)}],
                    "isError": False,
                }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": str(exc)},
            }
        except Exception as exc:
            if method == "tools/call":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": str(exc)},
            }

    def serve_stdio(self, stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
        in_stream = stdin or sys.stdin
        out_stream = stdout or sys.stdout
        try:
            for line in in_stream:
                text = line.strip()
                if not text:
                    continue
                try:
                    msg = json.loads(text)
                except json.JSONDecodeError as exc:
                    resp: dict[str, Any] | None = {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": f"Parse error: {exc}"},
                    }
                else:
                    resp = self.handle_message(msg)
                if resp is not None:
                    out_stream.write(json.dumps(resp, ensure_ascii=False) + "\n")
                    out_stream.flush()
        finally:
            self.close()
        return 0
