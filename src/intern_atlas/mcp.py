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

PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "intern_atlas_evidence_context",
        "description": (
            "Retrieve a structured methodology-evolution evidence pack (papers, "
            "bottlenecks, mechanisms, timeline, and prompt-ready context) for a research query."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Research topic, method, or bottleneck."},
                "mode": {"type": "string", "enum": ["light", "balanced", "deep"], "default": "balanced"},
                "max_papers": {"type": "integer", "minimum": 1, "maximum": 100, "default": 16},
                "max_edges": {"type": "integer", "minimum": 0, "maximum": 300, "default": 32},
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
        "description": "Search papers in the methodology graph using FTS5 full-text search.",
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
        "name": "intern_atlas_search_methods",
        "description": "Search canonical methods extracted across papers.",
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
        "description": "Find a shortest methodology-evolution path connecting two papers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "from_id": {"type": "string"},
                "to_id": {"type": "string"},
                "direction": {"type": "string", "enum": ["evolution", "ancestry", "both"], "default": "both"},
                "max_depth": {"type": "integer", "minimum": 1, "maximum": 12, "default": 8},
            },
            "required": ["from_id", "to_id"],
        },
    },
]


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

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
        if self._client is not None:
            self._client.close()

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> Any:
        args = arguments or {}
        if self.remote:
            return self._call_remote_tool(name, args)
        return self._call_local_tool(name, args)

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
            return build_evidence_pack(
                conn,
                str(args["query"]),
                max_papers=self._clamp(args.get("max_papers"), 1, 100, 16),
                max_edges=self._clamp(args.get("max_edges"), 0, 300, 32),
                mode=str(args.get("mode", "balanced")),
                depth=self._clamp(args["depth"], 0, 4, 1) if args.get("depth") is not None else None,
                year_from=args.get("year_from"),
                year_to=args.get("year_to"),
                edge_type=args.get("edge_type"),
                method=args.get("method"),
                include_prompt_context=True,
            )
        if name == "intern_atlas_search_papers":
            q = str(args["query"]).strip()
            limit = self._clamp(args.get("limit"), 1, 50, 15)
            if not q:
                return []
            if has_fts_table(conn, "papers_fts"):
                rows = search_papers_fts(conn, q, limit=limit)
                return [paper_summary(r) for r in rows]
            rows = conn.execute(
                "SELECT * FROM papers WHERE title LIKE ? OR abstract LIKE ? ORDER BY year DESC, title LIMIT ?",
                (f"%{q}%", f"%{q}%", limit),
            ).fetchall()
            return [paper_summary(r) for r in rows]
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
                max_depth=self._clamp(args.get("max_depth"), 1, 12, 8),
            )
        raise KeyError(f"Unknown tool: {name}")

    def _call_remote_tool(self, name: str, args: dict[str, Any]) -> Any:
        assert self._client is not None
        client = self._client
        if name == "intern_atlas_evidence_context":
            return client.evidence_context(
                str(args["query"]),
                max_papers=self._clamp(args.get("max_papers"), 1, 100, 16),
                max_edges=self._clamp(args.get("max_edges"), 0, 300, 32),
                mode=str(args.get("mode", "balanced")),
                depth=self._clamp(args["depth"], 0, 4, 1) if args.get("depth") is not None else None,
                year_from=args.get("year_from"),
                year_to=args.get("year_to"),
                edge_type=args.get("edge_type"),
                method=args.get("method"),
                include_prompt_context=True,
            )
        if name == "intern_atlas_search_papers":
            return client.search_papers(str(args["query"]), limit=self._clamp(args.get("limit"), 1, 50, 15))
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
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "intern-atlas", "version": "0.1.0"},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": MCP_TOOLS}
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
