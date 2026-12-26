"""Command line interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .remote import DEFAULT_HOSTED_BASE_URL


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="intern-atlas")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Build a local method-evolution graph.")
    p_build.add_argument("--input", action="append", default=[], help="TXT/JSON/JSONL/CSV/BIB file or directory.")
    p_build.add_argument("--pdf-dir", action="append", default=[], help="Directory containing PDF files.")
    p_build.add_argument("--arxiv", action="append", default=[], help="arXiv ID or URL to fetch and include.")
    p_build.add_argument("--out", type=Path, default=Path("outputs/local_method_graph.db"))
    p_build.add_argument("--json", type=Path, default=None, help="Optional JSON export path.")
    p_build.add_argument("--no-llm", action="store_true", help="Use heuristic extraction only.")
    p_build.add_argument("--max-papers", type=int, default=0)
    p_build.add_argument("--max-pairs", type=int, default=120)
    p_build.add_argument("--min-confidence", type=float, default=0.35)
    p_build.add_argument("--max-pdf-pages", type=int, default=8)
    p_build.add_argument("--max-text-chars", type=int, default=12000)
    p_build.add_argument("--concurrency", type=int, default=4, help="Max concurrent LLM requests.")
    p_build.add_argument("--cache-dir", type=Path, default=None, help="Optional disk cache directory for resumable LLM builds.")
    p_build.add_argument("--append", action="store_true", help="Append/upsert into an existing DB instead of replacing it cleanly.")

    p_serve = sub.add_parser("serve", help="Serve a local graph with FastAPI (requires intern-atlas[server]).")
    p_serve.add_argument("--db", type=Path, required=True)
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)

    p_mcp = sub.add_parser("mcp", help="Run a stdio MCP server for Claude Code, Codex, or Cursor.")
    p_mcp.add_argument("--db", type=Path, default=None, help="Local SQLite graph database path.")
    p_mcp.add_argument("--remote", action="store_true", help="Proxy tools to the hosted Intern Atlas API.")
    p_mcp.add_argument("--base-url", default=None, help="Hosted API base URL when --remote is set.")
    p_mcp.add_argument("--api-key", default=None, help="Optional hosted API bearer token.")

    p_stats = sub.add_parser("stats", help="Print local graph stats.")
    p_stats.add_argument("--db", type=Path, required=True)

    p_patch = sub.add_parser("patch", help="Apply a versioned JSONL community correction patch to a local graph DB.")
    p_patch.add_argument("--db", type=Path, required=True)
    p_patch.add_argument("--patch", type=Path, required=True, help="JSONL patch file.")

    p_eval = sub.add_parser("eval-lineage", help="Evaluate NR/ER/CAS lineage recovery against a reference benchmark JSON.")
    p_eval.add_argument("--db", type=Path, required=True)
    p_eval.add_argument("--benchmark", type=Path, required=True)
    p_eval.add_argument("--mode", choices=["bridge", "lineage", "both"], default="both")
    p_eval.add_argument("--max-depth", type=int, default=8)

    p_grow = sub.add_parser("grow", help="Grow a live methodology-evolution graph from a seed paper or topic (OpenAlex + arXiv).")
    p_grow.add_argument("--topic", default=None, help="Emerging research topic (e.g. 'test-time scaling').")
    p_grow.add_argument("--seed", default=None, help="Seed paper arXiv ID, DOI, URL, or title.")
    p_grow.add_argument("--out", type=Path, default=Path("outputs/grown_atlas.db"))
    p_grow.add_argument("--json", type=Path, default=None)
    p_grow.add_argument("--target-papers", type=int, default=40)
    p_grow.add_argument("--max-candidates", type=int, default=240)
    p_grow.add_argument("--no-llm", action="store_true", help="Zero-cost structural milestone selection without LLM calls.")
    p_grow.add_argument("--cache-dir", type=Path, default=None)

    p_hf = sub.add_parser("pull-hf", help="Slice a topic subgraph from HuggingFace OpenRaiser/Intern-Atlas into local SQLite.")
    p_hf.add_argument("--query", required=True, help="Topic, method, or keyword slice query.")
    p_hf.add_argument("--out", type=Path, default=Path("outputs/hf_slice.db"))
    p_hf.add_argument("--dataset", default="OpenRaiser/Intern-Atlas")
    p_hf.add_argument("--max-papers", type=int, default=80)
    p_hf.add_argument("--local-source", type=Path, default=None, help="Optional local JSON/JSONL mirror for offline slicing.")

    p_radar = sub.add_parser("radar", help="Run Prior-Art & Reviewer-2 Baseline Radar on a research idea or abstract.")
    p_radar.add_argument("--db", type=Path, required=True)
    p_radar.add_argument("--idea", required=True)
    p_radar.add_argument("--top-k", type=int, default=8)

    p_gaps = sub.add_parser("gaps", help="Find unresolved frontier bottlenecks & cross-branch mechanism transfer candidates.")
    p_gaps.add_argument("--db", type=Path, required=True)
    p_gaps.add_argument("--max-gaps", type=int, default=8)

    p_pack = sub.add_parser("pack", help="Export Related Work pack (Markdown/LaTeX matrix, Related Work skeleton, BibTeX, Mermaid).")
    p_pack.add_argument("--db", type=Path, required=True)
    p_pack.add_argument("--topic", default="")
    p_pack.add_argument("--out-dir", type=Path, default=None, help="If set, write matrix.md, table.tex, related_work.tex, refs.bib, lineage.mmd.")

    p_setup = sub.add_parser("setup", help="Install the native Intern Atlas Agent Skill for Claude Code, Codex, or Antigravity.")
    p_setup.add_argument("--agent", choices=["claude-code", "codex", "antigravity", "all"], default="all")
    p_setup.add_argument("--target-dir", type=Path, default=None, help="Optional custom skills directory.")

    p_remote = sub.add_parser("remote", help="Call the hosted Intern Atlas API.")
    remote_sub = p_remote.add_subparsers(dest="remote_command", required=True)

    def add_remote_common(r: argparse.ArgumentParser) -> None:
        r.add_argument(
            "--base-url",
            default=None,
            help=f"Hosted API base URL. Defaults to INTERN_ATLAS_REMOTE_BASE_URL or {DEFAULT_HOSTED_BASE_URL}.",
        )
        r.add_argument("--api-key", default=None, help="Bearer token. Defaults to INTERN_ATLAS_API_KEY if set.")

    r_health = remote_sub.add_parser("health")
    add_remote_common(r_health)

    r_stats = remote_sub.add_parser("stats")
    add_remote_common(r_stats)

    r_search = remote_sub.add_parser("search")
    r_search.add_argument("text")
    r_search.add_argument("--type", choices=["auto", "keyword", "title", "direction", "paper_id"], default="auto")
    r_search.add_argument("--limit", type=int, default=20)
    r_search.add_argument("--include-subgraph", action="store_true")
    add_remote_common(r_search)

    r_query = remote_sub.add_parser("query")
    r_query.add_argument("text")
    r_query.add_argument("--max-nodes", type=int, default=30)
    add_remote_common(r_query)

    r_context = remote_sub.add_parser("context")
    r_context.add_argument("text")
    add_remote_common(r_context)

    r_evidence = remote_sub.add_parser("evidence")
    r_evidence.add_argument("text")
    r_evidence.add_argument("--max-papers", type=int, default=None)
    r_evidence.add_argument("--max-edges", type=int, default=None)
    r_evidence.add_argument("--mode", choices=["light", "balanced", "deep"], default="balanced")
    r_evidence.add_argument("--engine", choices=["auto", "fast", "native"], default="auto")
    r_evidence.add_argument("--depth", type=int, default=None)
    r_evidence.add_argument("--year-from", type=int, default=None)
    r_evidence.add_argument("--year-to", type=int, default=None)
    r_evidence.add_argument("--edge-type", default=None)
    r_evidence.add_argument("--method", default=None)
    add_remote_common(r_evidence)

    r_methods = remote_sub.add_parser("methods")
    r_methods.add_argument("text")
    r_methods.add_argument("--limit", type=int, default=50)
    add_remote_common(r_methods)

    r_edges = remote_sub.add_parser("edges")
    r_edges.add_argument("--paper-id", default=None)
    r_edges.add_argument("--edge-type", default=None)
    r_edges.add_argument("--method", default=None)
    r_edges.add_argument("--year-from", type=int, default=None)
    r_edges.add_argument("--year-to", type=int, default=None)
    r_edges.add_argument("--limit", type=int, default=100)
    add_remote_common(r_edges)

    r_paper = remote_sub.add_parser("paper")
    r_paper.add_argument("paper_id")
    r_paper.add_argument("--depth", type=int, default=1)
    r_paper.add_argument("--limit", type=int, default=100)
    add_remote_common(r_paper)

    r_detail = remote_sub.add_parser("paper-detail")
    r_detail.add_argument("paper_id")
    add_remote_common(r_detail)

    for name in ("neighborhood", "branch", "ancestry"):
        r = remote_sub.add_parser(name)
        r.add_argument("paper_id")
        r.add_argument("--depth", type=int, default=1 if name == "neighborhood" else 2)
        r.add_argument("--limit", type=int, default=100)
        add_remote_common(r)

    r_path = remote_sub.add_parser("path")
    r_path.add_argument("from_id")
    r_path.add_argument("to_id")
    r_path.add_argument("--direction", choices=["evolution", "ancestry", "both"], default="evolution")
    r_path.add_argument("--max-depth", type=int, default=10)
    add_remote_common(r_path)

    r_chain = remote_sub.add_parser("chain")
    r_chain.add_argument("domain")
    r_chain.add_argument("--max-chains", type=int, default=5)
    r_chain.add_argument("--max-depth", type=int, default=8)
    r_chain.add_argument("--beam-width", type=int, default=3)
    r_chain.add_argument("--strategy", choices=["mcts", "beam"], default="mcts")
    add_remote_common(r_chain)

    for name in ("ideas", "eval"):
        r = remote_sub.add_parser(name)
        r.add_argument("text")
        add_remote_common(r)
        r.add_argument("--use-llm", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "build":
        from .builder import build_from_sources

        result = build_from_sources(
            inputs=args.input,
            pdf_dirs=args.pdf_dir,
            out_db=args.out,
            out_json=args.json,
            use_llm=not args.no_llm,
            max_papers=args.max_papers,
            max_pairs=args.max_pairs,
            min_confidence=args.min_confidence,
            max_pdf_pages=args.max_pdf_pages,
            max_text_chars=args.max_text_chars,
            arxiv_ids=args.arxiv,
            concurrency=args.concurrency,
            cache_dir=args.cache_dir,
            replace_db=not args.append,
        )
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "serve":
        try:
            import uvicorn
            from .server import create_app
        except ImportError as exc:
            print(
                f'Missing optional server dependency ({exc.name}). Install with: pip install "intern-atlas[server]"',
                file=sys.stderr,
            )
            return 1

        uvicorn.run(create_app(args.db), host=args.host, port=args.port)
        return 0

    if args.command == "mcp":
        from .mcp import InternAtlasMCPServer

        server = InternAtlasMCPServer(
            db_path=args.db,
            remote=args.remote,
            base_url=args.base_url,
            api_key=args.api_key,
        )
        return server.serve_stdio()

    if args.command == "stats":
        from .db import connect, graph_stats

        conn = connect(args.db, readonly=True)
        try:
            print(json.dumps(graph_stats(conn), indent=2))
        finally:
            conn.close()
        return 0

    if args.command == "patch":
        from .db import apply_patch_jsonl

        res = apply_patch_jsonl(args.db, args.patch)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "eval-lineage":
        from .db import connect
        from .evidence import evaluate_lineage_benchmark

        raw = json.loads(args.benchmark.read_text(encoding="utf-8"))
        chains = raw.get("chains") if isinstance(raw, dict) else raw
        conn = connect(args.db, readonly=True)
        try:
            if args.mode == "both":
                out = {
                    "bridge": evaluate_lineage_benchmark(conn, chains, mode="bridge", max_depth=args.max_depth),
                    "lineage": evaluate_lineage_benchmark(conn, chains, mode="lineage", max_depth=args.max_depth),
                }
            else:
                out = evaluate_lineage_benchmark(conn, chains, mode=args.mode, max_depth=args.max_depth)
            print(json.dumps(out, ensure_ascii=False, indent=2))
        finally:
            conn.close()
        return 0

    if args.command == "grow":
        from .grow import grow_atlas

        res = grow_atlas(
            topic=args.topic,
            seed=args.seed,
            out_db=args.out,
            out_json=args.json,
            target_papers=args.target_papers,
            use_llm=not args.no_llm,
            max_candidates=args.max_candidates,
            cache_dir=args.cache_dir,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "pull-hf":
        from .grow import pull_hf_subset

        res = pull_hf_subset(
            query=args.query,
            out_db=args.out,
            dataset=args.dataset,
            max_papers=args.max_papers,
            local_source=args.local_source,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "radar":
        from .db import connect
        from .research import prior_art_radar

        conn = connect(args.db, readonly=True)
        try:
            print(json.dumps(prior_art_radar(conn, idea=args.idea, top_k=args.top_k), ensure_ascii=False, indent=2))
        finally:
            conn.close()
        return 0

    if args.command == "gaps":
        from .db import connect
        from .research import frontier_gaps

        conn = connect(args.db, readonly=True)
        try:
            print(json.dumps(frontier_gaps(conn, max_gaps=args.max_gaps), ensure_ascii=False, indent=2))
        finally:
            conn.close()
        return 0

    if args.command == "pack":
        from .db import connect
        from .research import export_paper_pack

        conn = connect(args.db, readonly=True)
        try:
            pack = export_paper_pack(conn, topic=args.topic)
        finally:
            conn.close()
        if args.out_dir:
            args.out_dir.mkdir(parents=True, exist_ok=True)
            (args.out_dir / "matrix.md").write_text(pack["matrix_markdown"] + "\n", encoding="utf-8")
            (args.out_dir / "table.tex").write_text(pack["latex_table"] + "\n", encoding="utf-8")
            (args.out_dir / "related_work.tex").write_text(pack["related_work_tex"] + "\n", encoding="utf-8")
            (args.out_dir / "refs.bib").write_text(pack["bibtex"], encoding="utf-8")
            (args.out_dir / "lineage.mmd").write_text(pack["mermaid"] + "\n", encoding="utf-8")
            print(json.dumps({"out_dir": str(args.out_dir), "counts": pack["counts"]}, ensure_ascii=False, indent=2))
        else:
            print(json.dumps(pack, ensure_ascii=False, indent=2))
        return 0

    if args.command == "setup":
        from importlib import resources as importlib_resources

        skill_content: str | None = None
        try:
            bundled = importlib_resources.files("intern_atlas").joinpath("data/SKILL.md")
            if bundled.is_file():
                skill_content = bundled.read_text(encoding="utf-8")
        except Exception:
            skill_content = None
        if skill_content is None:
            fallback_src = Path(__file__).resolve().parents[2] / "skills" / "intern-atlas" / "SKILL.md"
            if fallback_src.is_file():
                skill_content = fallback_src.read_text(encoding="utf-8")
        if skill_content is None:
            print("Bundled SKILL.md not found in package data or repository checkout.", file=sys.stderr)
            return 1
        home = Path.home()
        targets: list[Path] = []
        if args.target_dir:
            targets.append(args.target_dir / "intern-atlas" / "SKILL.md")
        else:
            if args.agent in {"claude-code", "all"}:
                targets.append(home / ".claude" / "skills" / "intern-atlas" / "SKILL.md")
            if args.agent in {"codex", "all"}:
                targets.append(home / ".codex" / "skills" / "intern-atlas" / "SKILL.md")
            if args.agent in {"antigravity", "all"}:
                targets.append(home / ".agents" / "skills" / "intern-atlas" / "SKILL.md")
        installed: list[str] = []
        for dest in targets:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(skill_content, encoding="utf-8")
            installed.append(str(dest))
        print(
            json.dumps(
                {
                    "installed_skills": installed,
                    "mcp_config": {
                        "mcpServers": {
                            "intern-atlas": {"command": "intern-atlas", "args": ["mcp", "--remote"]}
                        }
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "remote":
        import httpx
        from .remote import InternAtlasClient

        client = InternAtlasClient(args.base_url, api_key=args.api_key)
        try:
            try:
                if args.remote_command == "health":
                    data = client.health()
                elif args.remote_command == "stats":
                    data = client.stats()
                elif args.remote_command == "search":
                    data = client.unified_search(
                        args.text,
                        search_type=args.type,
                        limit=args.limit,
                        include_subgraph=args.include_subgraph,
                    )
                elif args.remote_command == "query":
                    data = client.query_subgraph(args.text, max_nodes=args.max_nodes)
                elif args.remote_command == "context":
                    data = client.assist_context(args.text)
                elif args.remote_command == "evidence":
                    data = client.evidence_context(
                        args.text,
                        max_papers=args.max_papers,
                        max_edges=args.max_edges,
                        mode=args.mode,
                        engine=args.engine,
                        depth=args.depth,
                        year_from=args.year_from,
                        year_to=args.year_to,
                        edge_type=args.edge_type,
                        method=args.method,
                    )
                elif args.remote_command == "methods":
                    data = client.search_methods(args.text, limit=args.limit)
                elif args.remote_command == "edges":
                    data = client.evolution_edges(
                        paper_id=args.paper_id,
                        edge_type=args.edge_type,
                        method=args.method,
                        year_from=args.year_from,
                        year_to=args.year_to,
                        limit=args.limit,
                    )
                elif args.remote_command == "paper":
                    data = client.paper_neighborhood(args.paper_id, depth=args.depth, limit=args.limit)
                elif args.remote_command == "paper-detail":
                    data = client.get_paper(args.paper_id)
                elif args.remote_command == "neighborhood":
                    data = client.paper_neighborhood(args.paper_id, depth=args.depth, limit=args.limit)
                elif args.remote_command == "branch":
                    data = client.paper_branch(args.paper_id, depth=args.depth, limit=args.limit)
                elif args.remote_command == "ancestry":
                    data = client.paper_ancestry(args.paper_id, depth=args.depth, limit=args.limit)
                elif args.remote_command == "path":
                    data = client.find_path(
                        args.from_id,
                        args.to_id,
                        direction=args.direction,
                        max_depth=args.max_depth,
                    )
                elif args.remote_command == "chain":
                    data = client.evolution_chain(
                        args.domain,
                        max_chains=args.max_chains,
                        max_depth=args.max_depth,
                        beam_width=args.beam_width,
                        strategy=args.strategy,
                    )
                elif args.remote_command == "ideas":
                    data = client.generate_ideas(args.text, use_llm=args.use_llm)
                elif args.remote_command == "eval":
                    data = client.evaluate_idea(args.text, use_llm=args.use_llm)
                else:
                    raise AssertionError(args.remote_command)
            except httpx.HTTPStatusError as exc:
                print(
                    json.dumps(
                        {
                            "error": "hosted_api_http_error",
                            "status_code": exc.response.status_code,
                            "url": str(exc.request.url),
                            "detail": exc.response.text[:500],
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    file=sys.stderr,
                )
                return 1
            except httpx.RequestError as exc:
                print(
                    json.dumps(
                        {
                            "error": "hosted_api_unavailable",
                            "url": str(exc.request.url) if exc.request else None,
                            "detail": str(exc),
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    file=sys.stderr,
                )
                return 1
            print(json.dumps(data, ensure_ascii=False, indent=2))
        finally:
            client.close()
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
