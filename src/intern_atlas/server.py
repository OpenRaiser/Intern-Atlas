"""FastAPI app for querying a local Intern Atlas SQLite graph."""

from collections import OrderedDict
from contextlib import asynccontextmanager
import hashlib
import html as html_lib
import ipaddress
import json
import mimetypes
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import threading
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from .db import connect, graph_stats_detailed, has_fts_table, paper_summary, search_papers_fts
from .evidence import (
    bfs_papers,
    build_evidence_pack,
    collect_relevant_paper_ids,
    directed_bfs_papers,
    fetch_edges,
    fetch_methods,
    find_evolution_path,
    llm_tool_manifest,
    subgraph,
)
from .remote import DEFAULT_HOSTED_BASE_URL, InternAtlasClient, normalize_hosted_base_url
from .research import atlas_landscape, export_paper_pack, frontier_gaps, prior_art_radar
from .ui import INDEX_HTML

_REAL_REMOTE_CLIENT_CLS = InternAtlasClient
_PREWARM_QUERIES = (
    ("efficient attention", "balanced", 24, 50, 1),
    ("FlashAttention", "balanced", 24, 50, 1),
    ("ConvNeXt ResNet VGG", "balanced", 24, 50, 1),
    ("LoRA QLoRA DoRA Adapter", "balanced", 24, 50, 1),
    ("RLHF DPO GRPO", "balanced", 24, 50, 1),
    ("Transformer VGG Adapter RLHF", "deep", 60, 150, 2),
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSET_CDN_FALLBACK = "https://cdn.jsdelivr.net/gh/OpenRaiser/Intern-Atlas@0483068e/assets"


def _github_heading_slug(text: str) -> str:
    plain = re.sub(r"<[^>]+>", "", text)
    plain = html_lib.unescape(plain).strip().lower()
    # Keep ASCII word chars, CJK, spaces and hyphens (matching GitHub's anchor rules)
    cleaned = re.sub(r"[^\w\u4e00-\u9fff\s-]", "", plain)
    return re.sub(r"\s+", "-", cleaned).strip("-")


def _add_heading_anchors(rendered_html: str) -> str:
    seen: dict[str, int] = {}

    def repl(match: re.Match[str]) -> str:
        tag = match.group(1)
        inner = match.group(2)
        base = _github_heading_slug(inner) or "section"
        count = seen.get(base, 0)
        seen[base] = count + 1
        slug = base if count == 0 else f"{base}-{count}"
        return f'<{tag} id="{html_lib.escape(slug)}">{inner}</{tag}>'

    return re.sub(r"<(h[1-4])>([\s\S]*?)</\1>", repl, rendered_html)


def _render_markdown_body(md_text: str) -> str:
    try:
        from markdown_it import MarkdownIt

        md = MarkdownIt("commonmark", {"html": True, "linkify": True, "typographer": False}).enable("table").enable("strikethrough")
        return _add_heading_anchors(md.render(md_text))
    except Exception:
        pass
    try:
        import markdown as py_markdown

        return _add_heading_anchors(py_markdown.markdown(md_text, extensions=["tables", "fenced_code"]))
    except Exception:
        return f"<pre>{html_lib.escape(md_text)}</pre>"


def _rewrite_readme_links(rendered_html: str) -> str:
    out = re.sub(r'(src|srcset|href)="(assets/[^"]+)"', r'\1="/\2"', rendered_html)
    out = re.sub(r'href="(docs/[^"]+)"', r'href="/\1"', out)
    out = re.sub(r'href="(examples/[^"]+)"', r'href="/\1"', out)
    out = out.replace('href="LICENSE"', 'href="/LICENSE"')
    out = out.replace('href="README.md"', 'href="/readme?lang=en"')
    out = out.replace('href="README.zh-CN.md"', 'href="/readme?lang=zh"')
    out = out.replace('href="http://127.0.0.1:8000/"', 'href="/"')
    out = out.replace('href="http://127.0.0.1:8000/api/', 'href="/api/')
    return out


def _wrap_doc_page(title: str, body_html: str, *, active: str) -> str:
    other_lang_href = "/readme?lang=en" if active == "zh" else "/readme?lang=zh"
    other_lang_label = "English" if active == "zh" else "简体中文"
    doc_links = [
        ("api", "API Usage", "/docs/API_USAGE.md"),
        ("llm", "Agent Guide", "/docs/LLM_TOOL_INTEGRATION.md"),
        ("builder", "Builder Guide", "/docs/LOCAL_GRAPH_BUILDER.md"),
    ]
    nav_html = "".join(
        f'<a class="nav-link {"is-active" if key == active else ""}" href="{href}">{label}</a>'
        for key, label, href in doc_links
    )
    return f"""<!doctype html>
<html lang="{"zh-CN" if active == "zh" else "en"}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html_lib.escape(title)} · Intern Atlas</title>
  <style>
    :root {{
      --canvas: #ffffff;
      --surface: #f6f7f9;
      --ink: #19212a;
      --ink-secondary: #485361;
      --ink-muted: #5b6574;
      --hairline: #e1e5eb;
      --accent: #2455b8;
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0;
      background: var(--canvas);
      color: var(--ink);
      font-size: 16px;
      line-height: 1.7;
      -webkit-font-smoothing: antialiased;
    }}
    .topbar {{
      position: sticky;
      top: 0;
      z-index: 10;
      height: 52px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 0 24px;
      background: rgba(255, 255, 255, 0.96);
      border-bottom: 1px solid var(--hairline);
    }}
    .topbar-left, .topbar-right {{
      display: flex;
      align-items: center;
      gap: 16px;
      min-width: 0;
    }}
    .wordmark {{
      font-size: 14px;
      font-weight: 600;
      color: var(--ink);
      text-decoration: none;
      white-space: nowrap;
    }}
    .nav-link {{
      font-size: 13px;
      font-weight: 500;
      color: var(--ink-secondary);
      text-decoration: none;
      white-space: nowrap;
    }}
    .nav-link:hover, .nav-link.is-active {{ color: var(--accent); }}
    .workspace-link {{
      font-size: 13px;
      font-weight: 500;
      color: var(--accent);
      text-decoration: none;
      white-space: nowrap;
    }}
    .workspace-link:hover {{ text-decoration: underline; }}
    .doc-shell {{
      max-width: 820px;
      margin: 0 auto;
      padding: 40px 24px 80px;
    }}
    .doc-shell h1, .doc-shell h2, .doc-shell h3, .doc-shell h4 {{
      color: var(--ink);
      font-weight: 600;
      line-height: 1.3;
      scroll-margin-top: 72px;
    }}
    .doc-shell h1 {{ font-size: 32px; margin: 0 0 16px; }}
    .doc-shell h2 {{
      font-size: 22px;
      margin: 40px 0 14px;
      padding-bottom: 8px;
      border-bottom: 1px solid var(--hairline);
    }}
    .doc-shell h3 {{ font-size: 17px; margin: 28px 0 10px; }}
    .doc-shell p {{ margin: 0 0 16px; color: var(--ink); }}
    .doc-shell a {{ color: var(--accent); text-decoration: underline; text-underline-offset: 2px; text-decoration-color: rgba(36, 85, 184, 0.35); }}
    .doc-shell a:hover {{ text-decoration-color: var(--accent); }}
    .doc-shell img {{ max-width: 100%; height: auto; }}
    .doc-shell hr {{ border: none; border-top: 1px solid var(--hairline); margin: 32px 0; }}
    .doc-shell pre {{
      margin: 16px 0;
      padding: 14px 16px;
      background: var(--surface);
      border: 1px solid var(--hairline);
      border-radius: 6px;
      overflow-x: auto;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 13px;
      line-height: 1.6;
      color: var(--ink);
    }}
    .doc-shell code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 13.5px;
      background: var(--surface);
      padding: 2px 5px;
      border-radius: 4px;
    }}
    .doc-shell pre code {{ background: transparent; padding: 0; font-size: 13px; }}
    .doc-shell table {{
      width: 100%;
      border-collapse: collapse;
      margin: 20px 0;
      font-size: 14px;
      line-height: 1.55;
    }}
    .doc-shell th, .doc-shell td {{
      padding: 10px 12px;
      text-align: left;
      vertical-align: top;
      border-bottom: 1px solid var(--hairline);
    }}
    .doc-shell th {{ font-weight: 600; color: var(--ink-secondary); border-bottom-width: 1.5px; }}
    .doc-shell td > a > img {{
      display: block;
      border: 1px solid var(--hairline);
      border-radius: 6px;
    }}
    .doc-shell td > p {{ margin: 8px 0 4px; line-height: 1.5; }}
    .doc-shell sub {{ font-size: 12.5px; color: var(--ink-secondary); }}
    .doc-shell blockquote {{
      margin: 18px 0;
      padding: 2px 0 2px 16px;
      border-left: 3px solid var(--hairline);
      color: var(--ink-secondary);
    }}
    .doc-shell details {{
      margin: 16px 0;
      padding: 10px 0;
      border-top: 1px solid var(--hairline);
      border-bottom: 1px solid var(--hairline);
    }}
    .doc-shell summary {{
      cursor: pointer;
      font-weight: 500;
      color: var(--ink);
    }}
    .doc-shell ul, .doc-shell ol {{ padding-left: 22px; margin: 0 0 16px; }}
    .doc-shell li {{ margin: 6px 0; }}
    .topbar-docs {{
      display: inline-flex;
      gap: 14px;
    }}
    @media (max-width: 720px) {{
      .topbar {{ padding: 0 14px; gap: 10px; }}
      .topbar-docs {{ display: none; }}
      .doc-shell {{ padding: 24px 16px 56px; }}
      .doc-shell table {{ display: block; overflow-x: auto; }}
    }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-left">
      <a class="wordmark" href="/">Intern Atlas</a>
      <a class="workspace-link" href="/">← Workspace</a>
      <span class="topbar-docs">{nav_html}</span>
    </div>
    <div class="topbar-right">
      <a class="nav-link" href="{other_lang_href}">{other_lang_label}</a>
      <a class="nav-link" href="/api/docs">API</a>
    </div>
  </header>
  <article class="doc-shell">{body_html}</article>
</body>
</html>"""


def create_app(db_path: str | Path):
    from fastapi import FastAPI, HTTPException, Query, Request
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.middleware.gzip import GZipMiddleware
    from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, Response
    from pydantic import BaseModel, Field

    # Per-thread read-only SQLite connections prevent concurrent request cursor collisions.
    local_state = threading.local()
    conn_lock = threading.Lock()
    opened_conns: list[sqlite3.Connection] = []

    # Bounded LRU hosted HTTP keep-alive client pool + L1 memory LRU + L2 SQLite TTL cache
    remote_pool_lock = threading.Lock()
    remote_clients: OrderedDict[tuple[str, str], Any] = OrderedDict()
    MAX_REMOTE_CLIENTS = 16
    remote_mem_lock = threading.Lock()
    remote_mem_cache: OrderedDict[str, tuple[float, Any]] = OrderedDict()
    remote_inflight_lock = threading.Lock()
    remote_inflight: dict[str, threading.Event] = {}
    prewarm_started: set[str] = set()
    remote_disk_lock = threading.Lock()
    remote_cache_db_path = Path(db_path).resolve().parent / ".hosted_remote_cache.sqlite"
    remote_disk_conn: sqlite3.Connection | None = None

    def _get_remote_disk_conn() -> sqlite3.Connection | None:
        nonlocal remote_disk_conn
        if remote_disk_conn is not None:
            return remote_disk_conn
        try:
            c = sqlite3.connect(str(remote_cache_db_path), check_same_thread=False, timeout=5.0)
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute(
                "CREATE TABLE IF NOT EXISTS remote_cache ("
                "cache_key TEXT PRIMARY KEY, expires_at REAL NOT NULL, payload_json TEXT NOT NULL)"
            )
            remote_disk_conn = c
            return c
        except Exception:
            return None

    def _remote_cache_get(cache_key: str) -> tuple[bool, Any]:
        now = time.time()
        with remote_mem_lock:
            entry = remote_mem_cache.get(cache_key)
            if entry is not None:
                exp, val = entry
                if exp > now:
                    remote_mem_cache.move_to_end(cache_key)
                    return True, json.loads(val) if isinstance(val, str) else val
                remote_mem_cache.pop(cache_key, None)
        with remote_disk_lock:
            dc = _get_remote_disk_conn()
            if dc is not None:
                try:
                    row = dc.execute(
                        "SELECT expires_at, payload_json FROM remote_cache WHERE cache_key = ?",
                        (cache_key,),
                    ).fetchone()
                    if row is not None:
                        if float(row[0]) > now:
                            raw_json = str(row[1])
                            data = json.loads(raw_json)
                            with remote_mem_lock:
                                remote_mem_cache[cache_key] = (min(float(row[0]), now + 1800.0), raw_json)
                                while len(remote_mem_cache) > 256:
                                    remote_mem_cache.popitem(last=False)
                            return True, data
                        dc.execute("DELETE FROM remote_cache WHERE cache_key = ?", (cache_key,))
                        dc.commit()
                except Exception:
                    pass
        return False, None

    def _remote_cache_set(cache_key: str, value: Any, *, mem_ttl: float = 1800.0, disk_ttl: float = 86400.0) -> None:
        now = time.time()
        try:
            serialized = json.dumps(value, ensure_ascii=False)
        except Exception:
            return
        with remote_mem_lock:
            remote_mem_cache[cache_key] = (now + mem_ttl, serialized)
            remote_mem_cache.move_to_end(cache_key)
            while len(remote_mem_cache) > 256:
                remote_mem_cache.popitem(last=False)
        if disk_ttl > 0:
            with remote_disk_lock:
                dc = _get_remote_disk_conn()
                if dc is not None:
                    try:
                        dc.execute(
                            "INSERT OR REPLACE INTO remote_cache (cache_key, expires_at, payload_json) VALUES (?, ?, ?)",
                            (cache_key, now + disk_ttl, serialized),
                        )
                        dc.commit()
                    except Exception:
                        pass

    def get_conn() -> sqlite3.Connection:
        c: sqlite3.Connection | None = getattr(local_state, "conn", None)
        if c is None:
            c = connect(db_path, readonly=True)
            local_state.conn = c
            with conn_lock:
                opened_conns.append(c)
        return c

    def get_cached_stats() -> dict[str, Any]:
        # SQLite PRAGMA data_version is only comparable within the SAME connection,
        # so cache per-connection on thread-local state rather than comparing across threads.
        c = get_conn()
        version = c.execute("PRAGMA data_version").fetchone()[0]
        if getattr(local_state, "stats_version", None) == version and getattr(local_state, "stats_data", None) is not None:
            return dict(local_state.stats_data)
        fresh = graph_stats_detailed(c)
        local_state.stats_version = version
        local_state.stats_data = fresh
        return dict(fresh)

    # Validate database eagerly on app creation
    get_cached_stats()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if not os.getenv("PYTEST_CURRENT_TEST") and InternAtlasClient is _REAL_REMOTE_CLIENT_CLS:
            _schedule_prewarm(RemoteConfigRequest(), extra_queries=[])
        try:
            yield
        finally:
            with conn_lock:
                for c in opened_conns:
                    try:
                        c.close()
                    except Exception:
                        pass
                opened_conns.clear()
            with remote_pool_lock:
                for rc in remote_clients.values():
                    try:
                        rc.close()
                    except Exception:
                        pass
                remote_clients.clear()
            with remote_disk_lock:
                if remote_disk_conn is not None:
                    try:
                        remote_disk_conn.close()
                    except Exception:
                        pass

    app = FastAPI(
        title="Intern Atlas Local API",
        version="0.1.0",
        description="Read API for a local methodology-evolution graph.",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.add_middleware(GZipMiddleware, minimum_size=500)
    extra_origins = [
        origin.strip()
        for origin in os.getenv("INTERN_ATLAS_CORS_ORIGINS", "").split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=extra_origins,
        allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    class QueryRequest(BaseModel):
        query: str = Field(..., min_length=1, max_length=500)
        max_nodes: int = Field(60, ge=1, le=300)

    class EvidenceRequest(BaseModel):
        query: str = Field(..., min_length=1, max_length=500)
        max_papers: int = Field(20, ge=1, le=100)
        max_edges: int = Field(40, ge=0, le=300)
        mode: str = Field("balanced", pattern="^(light|balanced|deep)$")
        depth: int | None = Field(None, ge=0, le=4)
        year_from: int | None = Field(None, ge=1900, le=2100)
        year_to: int | None = Field(None, ge=1900, le=2100)
        edge_type: str | None = Field(None, max_length=80)
        method: str | None = Field(None, max_length=200)
        include_prompt_context: bool = True

    class RemoteConfigRequest(BaseModel):
        base_url: str | None = Field(None, max_length=500)
        api_key: str | None = Field(None, max_length=500)

    class RemoteEvidenceRequest(EvidenceRequest):
        base_url: str | None = Field(None, max_length=500)
        api_key: str | None = Field(None, max_length=500)

    class RemoteNeighborhoodRequest(RemoteConfigRequest):
        paper_id: str = Field(..., min_length=1, max_length=200)
        depth: int = Field(1, ge=0, le=4)
        limit: int = Field(100, ge=10, le=300)

    class RemotePaperListRequest(RemoteConfigRequest):
        status: str | None = Field(None, max_length=20)
        tier: str | None = Field(None, max_length=20)
        paper_type: str | None = Field(None, max_length=50)
        offset: int = Field(0, ge=0)
        limit: int = Field(50, ge=1, le=200)

    class RemotePaperDetailRequest(RemoteConfigRequest):
        paper_id: str = Field(..., min_length=1, max_length=200)

    class RemoteSearchRequest(RemoteConfigRequest):
        query: str = Field(..., min_length=1, max_length=500)
        search_type: str = Field("auto", pattern="^(auto|keyword|title|direction|paper_id)$")
        limit: int = Field(20, ge=1, le=100)
        include_subgraph: bool = False

    class RemoteQueryRequest(RemoteConfigRequest):
        query: str = Field(..., min_length=1, max_length=500)
        max_nodes: int = Field(30, ge=1, le=300)

    class RemotePathRequest(RemoteConfigRequest):
        from_id: str = Field(..., min_length=1, max_length=200)
        to_id: str = Field(..., min_length=1, max_length=200)
        direction: str = Field("evolution", pattern="^(evolution|ancestry|both)$")
        max_depth: int = Field(10, ge=1, le=12)

    class RemoteChainRequest(RemoteConfigRequest):
        domain: str = Field(..., min_length=1, max_length=200)
        max_chains: int = Field(5, ge=1, le=10)
        max_depth: int = Field(8, ge=2, le=15)
        beam_width: int = Field(3, ge=1, le=8)
        strategy: str = Field("mcts", pattern="^(mcts|beam)$")

    class RemoteAssistRequest(RemoteConfigRequest):
        query: str = Field(..., min_length=1, max_length=500)
        budget: str = Field("balanced", pattern="^(light|balanced|deep)$")
        use_mcts: bool = True
        token_budget: int = Field(6000, ge=1000, le=30000)

    class RemoteIdeaRequest(RemoteConfigRequest):
        query: str = Field(..., min_length=1, max_length=500)
        use_llm: bool = False
        evidence_budget: str = Field("balanced", pattern="^(light|balanced|deep)$")

    class RemoteEvalRequest(RemoteConfigRequest):
        idea: str = Field(..., min_length=1, max_length=4000)
        use_llm: bool = False

    class RemotePrewarmRequest(RemoteConfigRequest):
        queries: list[str] = Field(default_factory=list, max_length=10)

    class RadarRequest(BaseModel):
        idea: str = Field(..., min_length=1, max_length=4000)
        top_k: int = Field(8, ge=1, le=20)
        slots: dict[str, list[str]] | None = None
        papers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None
        edges: list[dict[str, Any]] | None = None

    class GapsRequest(BaseModel):
        max_gaps: int = Field(8, ge=1, le=20)
        papers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None
        edges: list[dict[str, Any]] | None = None

    class PackRequest(BaseModel):
        topic: str = Field("", max_length=300)
        paper_ids: list[str] | None = None
        papers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None
        edges: list[dict[str, Any]] | None = None

    class LandscapeRequest(BaseModel):
        topic: str = Field("", max_length=300)
        papers: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None
        edges: list[dict[str, Any]] | None = None

    def _same_origin(url_a: str, url_b: str) -> bool:
        pa, pb = urlparse(url_a), urlparse(url_b)
        return pa.scheme == pb.scheme and pa.netloc.lower() == pb.netloc.lower()

    def _validate_remote_target(norm_target: str) -> None:
        parsed = urlparse(norm_target)
        host = (parsed.hostname or "").lower()
        if not host:
            raise HTTPException(status_code=400, detail="invalid remote base_url host")
        allowed_env = os.getenv("INTERN_ATLAS_ALLOWED_REMOTE_HOSTS", "").strip()
        if allowed_env:
            allowed = {h.strip().lower() for h in allowed_env.split(",") if h.strip()}
            if host not in allowed:
                raise HTTPException(status_code=403, detail=f"remote host {host!r} is not in INTERN_ATLAS_ALLOWED_REMOTE_HOSTS")
        if os.getenv("INTERN_ATLAS_PUBLIC_MODE", "").strip().lower() in {"1", "true", "yes"}:
            if parsed.scheme != "https":
                raise HTTPException(status_code=403, detail="INTERN_ATLAS_PUBLIC_MODE requires https:// remote targets")
            try:
                infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
                for info in infos:
                    ip = ipaddress.ip_address(info[4][0])
                    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                        raise HTTPException(status_code=403, detail="private or loopback remote hosts are blocked in public mode")
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(status_code=400, detail=f"unable to resolve remote host {host!r}")

    def _resolve_remote_credentials(req: RemoteConfigRequest) -> tuple[str | None, str | None, str]:
        base_url = (req.base_url or "").strip() or None
        api_key = (req.api_key or "").strip() or None
        if base_url and not base_url.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="base_url must start with http:// or https://")
        configured_default = normalize_hosted_base_url(
            os.getenv("INTERN_ATLAS_REMOTE_BASE_URL") or DEFAULT_HOSTED_BASE_URL
        )
        if base_url and api_key is None and not _same_origin(base_url, configured_default):
            api_key = ""
        norm_target = normalize_hosted_base_url(base_url) if base_url else configured_default
        _validate_remote_target(norm_target)
        return base_url, api_key, norm_target

    def call_remote(
        req: RemoteConfigRequest,
        fn,
        *,
        cache_op: str | None = None,
        cache_params: dict[str, Any] | None = None,
        mem_ttl: float = 1800.0,
        disk_ttl: float = 86400.0,
    ) -> Any:
        base_url, api_key, norm_target = _resolve_remote_credentials(req)

        # If a test monkeypatched InternAtlasClient, bypass pool & cache so mock assertions run directly
        if InternAtlasClient is not _REAL_REMOTE_CLIENT_CLS:
            client = InternAtlasClient(base_url, api_key=api_key)
            try:
                return fn(client)
            except httpx.HTTPStatusError as exc:
                detail = exc.response.text[:500] or exc.response.reason_phrase
                raise HTTPException(status_code=exc.response.status_code, detail=detail) from exc
            except httpx.RequestError as exc:
                raise HTTPException(status_code=502, detail=f"hosted API unavailable: {exc}") from exc
            finally:
                client.close()

        cache_key: str | None = None
        if cache_op is not None:
            key_hash = hashlib.sha256((api_key or "").encode("utf-8")).hexdigest()[:12]
            raw_key = json.dumps([norm_target, key_hash, cache_op, cache_params or {}], sort_keys=True, ensure_ascii=False)
            cache_key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
            hit, cached_val = _remote_cache_get(cache_key)
            if hit:
                return cached_val

        # Singleflight deduplication for concurrent identical requests (e.g. hover prefetch + click)
        wait_evt: threading.Event | None = None
        own_evt: threading.Event | None = None
        if cache_key is not None:
            with remote_inflight_lock:
                existing_evt = remote_inflight.get(cache_key)
                if existing_evt is not None:
                    wait_evt = existing_evt
                else:
                    own_evt = threading.Event()
                    remote_inflight[cache_key] = own_evt

        if wait_evt is not None:
            wait_evt.wait(timeout=15.0)
            if cache_key is not None:
                hit, cached_val = _remote_cache_get(cache_key)
                if hit:
                    return cached_val

        key_fp = hashlib.sha256((api_key or "").encode("utf-8")).hexdigest()[:16]
        pool_key = (norm_target, key_fp)
        evicted_client = None
        with remote_pool_lock:
            client = remote_clients.get(pool_key)
            if client is not None:
                remote_clients.move_to_end(pool_key)
            else:
                client = InternAtlasClient(base_url, api_key=api_key)
                remote_clients[pool_key] = client
                if len(remote_clients) > MAX_REMOTE_CLIENTS:
                    _, evicted_client = remote_clients.popitem(last=False)
        if evicted_client is not None:
            try:
                evicted_client.close()
            except Exception:
                pass

        try:
            result = fn(client)
            is_partial = isinstance(result, dict) and result.get("status") == "partial"
            if cache_key is not None and not is_partial:
                _remote_cache_set(cache_key, result, mem_ttl=mem_ttl, disk_ttl=disk_ttl)
            return result
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:500] or exc.response.reason_phrase
            raise HTTPException(status_code=exc.response.status_code, detail=detail) from exc
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail=f"hosted API unavailable: {exc}") from exc
        finally:
            if own_evt is not None and cache_key is not None:
                with remote_inflight_lock:
                    remote_inflight.pop(cache_key, None)
                own_evt.set()

    def _schedule_prewarm(req: RemoteConfigRequest, *, extra_queries: list[str]) -> bool:
        if InternAtlasClient is not _REAL_REMOTE_CLIENT_CLS:
            return False
        try:
            _, _, norm_target = _resolve_remote_credentials(req)
        except HTTPException:
            return False
        todo: list[tuple[str, str, int, int, int]] = []
        for q in extra_queries[:4]:
            q_clean = q.strip()
            if q_clean:
                todo.append((q_clean, "balanced", 24, 50, 1))
        if norm_target not in prewarm_started:
            prewarm_started.add(norm_target)
            todo.extend(_PREWARM_QUERIES)
        if not todo:
            return False

        def _worker():
            try:
                call_remote(req, lambda c: c.health(), cache_op="health", mem_ttl=60.0, disk_ttl=0.0)
            except Exception:
                return
            for q_text, mode, mp, me, dp in todo:
                try:
                    params = {
                        "query": q_text,
                        "max_papers": mp,
                        "max_edges": me,
                        "mode": mode,
                        "depth": dp,
                        "year_from": None,
                        "year_to": None,
                        "edge_type": None,
                        "method": None,
                        "include_prompt_context": True,
                    }
                    call_remote(
                        req,
                        lambda c, p=params: c.evidence_context(**p),
                        cache_op="evidence_context",
                        cache_params=params,
                    )
                except Exception:
                    continue

        threading.Thread(target=_worker, name="intern-atlas-hosted-prewarm", daemon=True).start()
        return True

    def mark_remote(data: Any) -> Any:
        if isinstance(data, dict):
            data.setdefault("source", "hosted")
        return data

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index() -> HTMLResponse:
        return HTMLResponse(
            content=INDEX_HTML,
            headers={"Cache-Control": "public, max-age=60"},
        )

    @app.get("/readme", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/README.md", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/README.zh-CN.md", response_class=HTMLResponse, include_in_schema=False)
    def preview_readme(request: Request, lang: str | None = Query(None, pattern="^(zh|en)$")) -> HTMLResponse:
        effective_lang = lang or ("en" if request.url.path == "/README.md" else "zh")
        filename = "README.md" if effective_lang == "en" else "README.zh-CN.md"
        path = REPO_ROOT / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"{filename} not found")
        rendered = _rewrite_readme_links(_render_markdown_body(path.read_text(encoding="utf-8")))
        return HTMLResponse(content=_wrap_doc_page(filename, rendered, active=effective_lang))

    @app.get("/LICENSE", include_in_schema=False)
    def preview_license():
        path = REPO_ROOT / "LICENSE"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="LICENSE not found")
        return PlainTextResponse(path.read_text(encoding="utf-8"))

    @app.get("/docs/{doc_name:path}", response_class=HTMLResponse, include_in_schema=False)
    def preview_doc(doc_name: str) -> HTMLResponse:
        docs_root = (REPO_ROOT / "docs").resolve()
        target = (docs_root / doc_name).resolve()
        if docs_root not in target.parents or not target.is_file() or target.suffix.lower() != ".md":
            raise HTTPException(status_code=404, detail="doc not found")
        key_map = {
            "API_USAGE.md": "api",
            "LLM_TOOL_INTEGRATION.md": "llm",
            "LOCAL_GRAPH_BUILDER.md": "builder",
        }
        rendered = _rewrite_readme_links(_render_markdown_body(target.read_text(encoding="utf-8")))
        return HTMLResponse(content=_wrap_doc_page(target.name, rendered, active=key_map.get(target.name, "")))

    @app.get("/examples/{example_name:path}", include_in_schema=False)
    def preview_example(example_name: str):
        ex_root = (REPO_ROOT / "examples").resolve()
        target = (ex_root / example_name).resolve()
        if ex_root not in target.parents or not target.is_file():
            raise HTTPException(status_code=404, detail="example not found")
        return PlainTextResponse(target.read_text(encoding="utf-8"))

    git_asset_cache: dict[str, bytes | None] = {}

    def _read_git_head_asset(rel_path: str) -> bytes | None:
        if rel_path in git_asset_cache:
            return git_asset_cache[rel_path]
        try:
            chk = subprocess.run(
                ["git", "cat-file", "--batch-check=%(objectsize:disk)"],
                input=f"HEAD:assets/{rel_path}\n".encode("utf-8"),
                cwd=REPO_ROOT,
                capture_output=True,
                timeout=1.5,
                check=False,
            )
            disk_sz = chk.stdout.decode("utf-8", errors="replace").strip()
            if chk.returncode != 0 or not disk_sz.isdigit() or int(disk_sz) <= 0:
                git_asset_cache[rel_path] = None
                return None
            blob = subprocess.run(
                ["git", "cat-file", "blob", f"HEAD:assets/{rel_path}"],
                cwd=REPO_ROOT,
                capture_output=True,
                timeout=2.0,
                check=False,
            )
            data = blob.stdout if blob.returncode == 0 else None
        except Exception:
            data = None
        if data is not None and len(data) <= 2_000_000 and len(git_asset_cache) < 64:
            git_asset_cache[rel_path] = data
        return data

    @app.get("/assets/{asset_path:path}", include_in_schema=False)
    def preview_asset(asset_path: str):
        if ".." in asset_path or asset_path.startswith("/"):
            raise HTTPException(status_code=400, detail="invalid asset path")
        assets_root = (REPO_ROOT / "assets").resolve()
        target = (assets_root / asset_path).resolve()
        if assets_root in target.parents and target.is_file():
            return FileResponse(target, headers={"Cache-Control": "public, max-age=86400"})
        blob_bytes = _read_git_head_asset(asset_path)
        if blob_bytes is not None:
            media_type = mimetypes.guess_type(asset_path)[0] or "application/octet-stream"
            return Response(
                content=blob_bytes,
                media_type=media_type,
                headers={"Cache-Control": "public, max-age=86400"},
            )
        return RedirectResponse(url=f"{ASSET_CDN_FALLBACK}/{asset_path}", status_code=302)

    @app.get("/api/health")
    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        c = get_conn()
        c.execute("SELECT 1").fetchone()
        return {
            "status": "ok",
            "database": {
                "file": Path(db_path).name,
                "connected": True,
                "fts5": has_fts_table(c, "papers_fts"),
            },
        }

    @app.get("/api/stats")
    def stats() -> dict[str, Any]:
        return get_cached_stats()

    @app.get("/api/manifest")
    def manifest() -> dict[str, Any]:
        return {
            "name": "Intern Atlas Local API",
            "version": "0.1.0",
            "database": Path(db_path).name,
            "docs": "/api/docs",
            "endpoints": [
                "GET /api/health",
                "GET /api/v1/health",
                "GET /api/stats",
                "GET /api/papers/search?q=...",
                "GET /api/papers/{paper_id}",
                "GET /api/edges",
                "POST /api/v1/evidence/context",
                "GET /api/v1/methods/search?q=...",
                "GET /api/v1/evolution/edges",
                "GET /api/v1/papers/{paper_id}/neighborhood",
                "GET /api/v1/papers/{paper_id}/ancestry",
                "GET /api/v1/papers/{paper_id}/branch",
                "GET /api/v1/path",
                "POST /api/v1/remote/health",
                "POST /api/v1/remote/search",
                "POST /api/v1/remote/query",
                "POST /api/v1/remote/evidence/context",
                "POST /api/v1/remote/papers",
                "POST /api/v1/remote/papers/detail",
                "POST /api/v1/remote/papers/neighborhood",
                "POST /api/v1/remote/path",
                "POST /api/v1/remote/visualization/evolution-chain",
                "POST /api/query",
                "POST /api/assist/context",
            ],
        }

    @app.get("/api/papers")
    def list_papers(
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=200),
    ) -> list[dict[str, Any]]:
        rows = get_conn().execute(
            "SELECT * FROM papers ORDER BY year DESC, title LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [paper_summary(row) for row in rows]

    @app.get("/api/papers/search")
    def search_papers(
        q: str = Query("", max_length=200),
        limit: int = Query(20, ge=1, le=50),
    ) -> list[dict[str, Any]]:
        query_text = q.strip()
        if not query_text:
            return []
        c = get_conn()
        if has_fts_table(c, "papers_fts"):
            fts_rows = search_papers_fts(c, query_text, limit=limit)
            return [paper_summary(row) for row in fts_rows]
        rows = c.execute(
            """
            SELECT * FROM papers
            WHERE title LIKE ? OR abstract LIKE ?
            ORDER BY year DESC, title
            LIMIT ?
            """,
            (f"%{query_text}%", f"%{query_text}%", limit),
        ).fetchall()
        return [paper_summary(row) for row in rows]

    @app.get("/api/papers/{paper_id}")
    def get_paper(paper_id: str) -> dict[str, Any]:
        c = get_conn()
        row = c.execute("SELECT * FROM papers WHERE internal_id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="paper not found")
        paper = paper_summary(row)
        paper["methods"] = [
            dict(r)
            for r in c.execute(
                """
                SELECT m.method_id, m.canonical_name, pm.relationship, pm.confidence
                FROM paper_methods pm
                JOIN methods m ON m.method_id = pm.method_id
                WHERE pm.paper_id = ?
                ORDER BY pm.confidence DESC
                """,
                (paper_id,),
            )
        ]
        return paper

    @app.get("/api/edges")
    def list_edges(
        paper_id: str | None = None,
        edge_type: str | None = None,
        method: str | None = Query(None, max_length=200),
        year_from: int | None = Query(None, ge=1900, le=2100),
        year_to: int | None = Query(None, ge=1900, le=2100),
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=1000),
    ) -> list[dict[str, Any]]:
        return fetch_edges(
            get_conn(),
            paper_id=paper_id,
            edge_type=edge_type,
            method=method,
            year_from=year_from,
            year_to=year_to,
            offset=offset,
            limit=limit,
        )

    @app.get("/api/methods")
    def list_methods(
        q: str = Query("", max_length=200),
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=200),
    ) -> list[dict[str, Any]]:
        return fetch_methods(get_conn(), q=q, offset=offset, limit=limit)

    @app.get("/api/papers/{paper_id}/neighborhood")
    def neighborhood(
        paper_id: str,
        depth: int = Query(1, ge=0, le=4),
        limit: int = Query(100, ge=10, le=300),
    ) -> dict[str, Any]:
        c = get_conn()
        ids = bfs_papers(c, paper_id, depth=depth, max_nodes=limit)
        if not ids:
            raise HTTPException(status_code=404, detail="paper not found")
        return subgraph(c, ids, center_id=paper_id)

    @app.post("/api/query")
    def query(req: QueryRequest) -> dict[str, Any]:
        c = get_conn()
        ids = collect_relevant_paper_ids(c, req.query, max_nodes=req.max_nodes, depth=1)
        return subgraph(c, set(ids))

    @app.post("/api/v1/query")
    def v1_query(req: QueryRequest) -> dict[str, Any]:
        return query(req)

    @app.post("/api/v1/evidence/context")
    def v1_evidence_context(req: EvidenceRequest) -> dict[str, Any]:
        return build_evidence_pack(
            get_conn(),
            req.query,
            max_papers=req.max_papers,
            max_edges=req.max_edges,
            mode=req.mode,
            depth=req.depth,
            year_from=req.year_from,
            year_to=req.year_to,
            edge_type=req.edge_type,
            method=req.method,
            include_prompt_context=req.include_prompt_context,
        )

    @app.post("/api/assist/context")
    def assist_context(req: QueryRequest) -> dict[str, Any]:
        pack = build_evidence_pack(
            get_conn(),
            req.query,
            max_papers=min(req.max_nodes, 20),
            max_edges=40,
            mode="balanced",
            depth=1,
            year_from=None,
            year_to=None,
            edge_type=None,
            method=None,
            include_prompt_context=True,
        )
        return {
            "query": req.query,
            "papers": pack["papers"][:12],
            "evolution_edges": pack["method_edges"][:20],
            "suggested_prompt_context": pack["suggested_prompt_context"],
            "evidence_pack": pack,
        }

    @app.post("/api/v1/assist/context")
    def v1_assist_context(req: QueryRequest) -> dict[str, Any]:
        return assist_context(req)

    @app.get("/api/v1/manifest")
    def v1_manifest() -> dict[str, Any]:
        data = manifest()
        data["api_version"] = "v1"
        data["llm_tool_endpoint"] = "/api/v1/llm/tools"
        return data

    @app.get("/api/v1/methods/search")
    def v1_search_methods(
        q: str = Query("", max_length=200),
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=200),
    ) -> list[dict[str, Any]]:
        return fetch_methods(get_conn(), q=q, offset=offset, limit=limit)

    @app.get("/api/v1/evolution/edges")
    def v1_evolution_edges(
        paper_id: str | None = None,
        edge_type: str | None = None,
        method: str | None = Query(None, max_length=200),
        year_from: int | None = Query(None, ge=1900, le=2100),
        year_to: int | None = Query(None, ge=1900, le=2100),
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=1000),
    ) -> list[dict[str, Any]]:
        return fetch_edges(
            get_conn(),
            paper_id=paper_id,
            edge_type=edge_type,
            method=method,
            year_from=year_from,
            year_to=year_to,
            offset=offset,
            limit=limit,
        )

    @app.get("/api/v1/papers/{paper_id}/neighborhood")
    def v1_neighborhood(
        paper_id: str,
        depth: int = Query(1, ge=0, le=4),
        limit: int = Query(100, ge=10, le=300),
    ) -> dict[str, Any]:
        return neighborhood(paper_id, depth=depth, limit=limit)

    @app.get("/api/v1/papers/{paper_id}/ancestry")
    def v1_ancestry(
        paper_id: str,
        depth: int = Query(2, ge=0, le=4),
        limit: int = Query(100, ge=10, le=300),
    ) -> dict[str, Any]:
        c = get_conn()
        ids = directed_bfs_papers(c, paper_id, direction="ancestry", depth=depth, max_nodes=limit)
        if not ids:
            raise HTTPException(status_code=404, detail="paper not found")
        return subgraph(c, ids, center_id=paper_id)

    @app.get("/api/v1/papers/{paper_id}/branch")
    def v1_branch(
        paper_id: str,
        depth: int = Query(2, ge=0, le=4),
        limit: int = Query(100, ge=10, le=300),
    ) -> dict[str, Any]:
        c = get_conn()
        ids = directed_bfs_papers(c, paper_id, direction="branch", depth=depth, max_nodes=limit)
        if not ids:
            raise HTTPException(status_code=404, detail="paper not found")
        return subgraph(c, ids, center_id=paper_id)

    @app.get("/api/v1/path")
    def v1_path(
        from_id: str = Query(..., min_length=1, max_length=200),
        to_id: str = Query(..., min_length=1, max_length=200),
        direction: str = Query("both", pattern="^(evolution|ancestry|both)$"),
        mode: str = Query("bridge", pattern="^(bridge|lineage)$"),
        max_depth: int = Query(8, ge=1, le=12),
    ) -> list[dict[str, Any]]:
        return find_evolution_path(get_conn(), from_id, to_id, direction=direction, max_depth=max_depth, mode=mode)

    @app.get("/api/v1/papers/search")
    def v1_search_papers(
        q: str = Query("", max_length=200),
        limit: int = Query(20, ge=1, le=50),
    ) -> list[dict[str, Any]]:
        return search_papers(q=q, limit=limit)

    @app.get("/api/v1/llm/tools")
    def llm_tools() -> dict[str, Any]:
        return llm_tool_manifest()

    @app.post("/api/v1/research/radar")
    def research_radar(req: RadarRequest) -> dict[str, Any]:
        return prior_art_radar(
            None if req.papers is not None else get_conn(),
            idea=req.idea,
            papers=req.papers,
            edges=req.edges,
            slots_override=req.slots,
            top_k=req.top_k,
        )

    @app.post("/api/v1/research/gaps")
    def research_gaps(req: GapsRequest) -> dict[str, Any]:
        return frontier_gaps(
            None if req.papers is not None else get_conn(),
            papers=req.papers,
            edges=req.edges,
            max_gaps=req.max_gaps,
        )

    @app.post("/api/v1/research/pack")
    def research_pack(req: PackRequest) -> dict[str, Any]:
        return export_paper_pack(
            None if req.papers is not None else get_conn(),
            topic=req.topic,
            paper_ids=req.paper_ids,
            papers=req.papers,
            edges=req.edges,
        )

    @app.post("/api/v1/research/landscape")
    def research_landscape(req: LandscapeRequest) -> dict[str, Any]:
        return atlas_landscape(
            None if req.papers is not None else get_conn(),
            topic=req.topic,
            papers=req.papers,
            edges=req.edges,
        )

    @app.get("/api/v1/atlases")
    def list_frontier_atlases() -> list[dict[str, Any]]:
        atlases_dir = REPO_ROOT / "examples" / "atlases"
        out: list[dict[str, Any]] = []
        if atlases_dir.is_dir():
            for fp in sorted(atlases_dir.glob("*.json")):
                try:
                    data = json.loads(fp.read_text(encoding="utf-8"))
                    out.append(
                        {
                            "atlas_id": data.get("atlas_id") or fp.stem,
                            "file": fp.stem,
                            "title": data.get("title") or fp.stem,
                            "question": data.get("question") or "",
                            "papers": len(data.get("papers") or []),
                            "edges": len(data.get("edges") or []),
                            "snapshot_date": (data.get("recipe") or {}).get("snapshot_date", ""),
                        }
                    )
                except Exception:
                    continue
        return out

    @app.get("/api/v1/atlases/{atlas_id}")
    def get_frontier_atlas(atlas_id: str) -> dict[str, Any]:
        atlases_dir = (REPO_ROOT / "examples" / "atlases").resolve()
        safe = re.sub(r"[^a-zA-Z0-9_-]+", "", atlas_id)
        for fp in sorted(atlases_dir.glob("*.json")):
            data = json.loads(fp.read_text(encoding="utf-8"))
            if fp.stem == safe or data.get("atlas_id") == safe:
                papers_out = []
                for idx, p in enumerate(data.get("papers") or []):
                    pc = dict(p)
                    pc.setdefault("evidence_role", "seed" if idx < 3 else "neighbor")
                    pc["methods"] = [
                        {
                            "canonical_name": m["name"] if isinstance(m, dict) else str(m),
                            "relationship": (m.get("relationship") if isinstance(m, dict) else "introduces") or "uses",
                            "description": (m.get("description") if isinstance(m, dict) else "") or "",
                        }
                        for m in (p.get("methods") or [])
                    ]
                    papers_out.append(pc)
                edges_out = [
                    {
                        "source_paper_id": e["source_id"],
                        "target_paper_id": e["target_id"],
                        "edge_type": e.get("edge_type", "extends"),
                        "bottleneck": e.get("bottleneck", ""),
                        "mechanism": e.get("mechanism", ""),
                        "tradeoff": e.get("tradeoff", ""),
                        "dimension": e.get("dimension", ""),
                        "confidence": e.get("confidence", 0.9),
                        "provenance": e.get("provenance", "curated"),
                    }
                    for e in (data.get("edges") or [])
                ]
                return {
                    "atlas_id": data.get("atlas_id") or fp.stem,
                    "title": data.get("title") or fp.stem,
                    "question": data.get("question") or "",
                    "query": data.get("title") or fp.stem,
                    "source": "atlas",
                    "papers": papers_out,
                    "method_edges": edges_out,
                    "counts": {"papers": len(papers_out), "method_edges": len(edges_out)},
                    "parameters": {"mode": "curated_atlas"},
                }
        raise HTTPException(status_code=404, detail="atlas not found")

    @app.post("/api/v1/remote/health")
    def remote_health(req: RemoteConfigRequest) -> dict[str, Any]:
        return mark_remote(call_remote(req, lambda client: client.health(), cache_op="health", mem_ttl=45.0, disk_ttl=0.0))

    @app.post("/api/v1/remote/prewarm")
    def remote_prewarm(req: RemotePrewarmRequest) -> dict[str, Any]:
        scheduled = _schedule_prewarm(req, extra_queries=req.queries)
        return {"status": "ok", "scheduled": scheduled, "source": "hosted"}

    @app.post("/api/v1/remote/stats")
    def remote_stats(req: RemoteConfigRequest) -> dict[str, Any]:
        return mark_remote(call_remote(req, lambda client: client.stats(), cache_op="stats", mem_ttl=600.0, disk_ttl=3600.0))

    @app.post("/api/v1/remote/papers")
    def remote_list_papers(req: RemotePaperListRequest) -> list[dict[str, Any]]:
        return call_remote(
            req,
            lambda client: client.list_papers(
                status=req.status,
                tier=req.tier,
                paper_type=req.paper_type,
                offset=req.offset,
                limit=req.limit,
            ),
        )

    @app.post("/api/v1/remote/papers/search")
    def remote_search_papers(req: RemoteSearchRequest) -> list[dict[str, Any]]:
        return call_remote(req, lambda client: client.search_papers(req.query, limit=req.limit))

    @app.post("/api/v1/remote/papers/detail")
    def remote_paper_detail(req: RemotePaperDetailRequest) -> dict[str, Any]:
        return mark_remote(call_remote(req, lambda client: client.get_paper(req.paper_id)))

    @app.post("/api/v1/remote/search")
    def remote_search(req: RemoteSearchRequest) -> dict[str, Any]:
        return mark_remote(
            call_remote(
                req,
                lambda client: client.unified_search(
                    req.query,
                    search_type=req.search_type,
                    limit=req.limit,
                    include_subgraph=req.include_subgraph,
                ),
            )
        )

    @app.post("/api/v1/remote/query")
    def remote_query(req: RemoteQueryRequest) -> dict[str, Any]:
        return mark_remote(
            call_remote(
                req,
                lambda client: client.query_subgraph(req.query, max_nodes=req.max_nodes),
                cache_op="query",
                cache_params={"query": req.query, "max_nodes": req.max_nodes},
            )
        )

    @app.post("/api/v1/remote/evidence/context")
    def remote_evidence_context(req: RemoteEvidenceRequest) -> dict[str, Any]:
        params = {
            "query": req.query,
            "max_papers": req.max_papers,
            "max_edges": req.max_edges,
            "mode": req.mode,
            "depth": req.depth,
            "year_from": req.year_from,
            "year_to": req.year_to,
            "edge_type": req.edge_type,
            "method": req.method,
            "include_prompt_context": req.include_prompt_context,
        }
        return mark_remote(
            call_remote(
                req,
                lambda client: client.evidence_context(**params),
                cache_op="evidence_context",
                cache_params=params,
            )
        )

    @app.post("/api/v1/remote/papers/neighborhood")
    def remote_paper_neighborhood(req: RemoteNeighborhoodRequest) -> dict[str, Any]:
        return mark_remote(
            call_remote(
                req,
                lambda client: client.paper_neighborhood(req.paper_id, depth=req.depth, limit=req.limit),
                cache_op="neighborhood",
                cache_params={"paper_id": req.paper_id, "depth": req.depth, "limit": req.limit},
            )
        )

    @app.post("/api/v1/remote/papers/branch")
    def remote_paper_branch(req: RemoteNeighborhoodRequest) -> dict[str, Any]:
        return mark_remote(
            call_remote(
                req,
                lambda client: client.paper_branch(req.paper_id, depth=req.depth, limit=req.limit),
                cache_op="branch",
                cache_params={"paper_id": req.paper_id, "depth": req.depth, "limit": req.limit},
            )
        )

    @app.post("/api/v1/remote/papers/ancestry")
    def remote_paper_ancestry(req: RemoteNeighborhoodRequest) -> dict[str, Any]:
        return mark_remote(
            call_remote(
                req,
                lambda client: client.paper_ancestry(req.paper_id, depth=req.depth, limit=req.limit),
                cache_op="ancestry",
                cache_params={"paper_id": req.paper_id, "depth": req.depth, "limit": req.limit},
            )
        )

    @app.post("/api/v1/remote/path")
    def remote_path(req: RemotePathRequest) -> list[dict[str, Any]]:
        return call_remote(
            req,
            lambda client: client.find_path(
                req.from_id,
                req.to_id,
                direction=req.direction,
                max_depth=req.max_depth,
            ),
            cache_op="path",
            cache_params={
                "from_id": req.from_id,
                "to_id": req.to_id,
                "direction": req.direction,
                "max_depth": req.max_depth,
            },
        )

    @app.post("/api/v1/remote/visualization/evolution-chain")
    def remote_evolution_chain(req: RemoteChainRequest) -> dict[str, Any]:
        return mark_remote(
            call_remote(
                req,
                lambda client: client.evolution_chain(
                    req.domain,
                    max_chains=req.max_chains,
                    max_depth=req.max_depth,
                    beam_width=req.beam_width,
                    strategy=req.strategy,
                ),
            )
        )

    @app.post("/api/v1/remote/assist/context")
    def remote_assist_context(req: RemoteAssistRequest) -> dict[str, Any]:
        return mark_remote(
            call_remote(
                req,
                lambda client: client.assist_context(
                    req.query,
                    budget=req.budget,
                    use_mcts=req.use_mcts,
                    token_budget=req.token_budget,
                ),
            )
        )

    @app.post("/api/v1/remote/ideas")
    def remote_ideas(req: RemoteIdeaRequest) -> dict[str, Any]:
        return mark_remote(
            call_remote(
                req,
                lambda client: client.generate_ideas(
                    req.query,
                    use_llm=req.use_llm,
                    evidence_budget=req.evidence_budget,
                ),
            )
        )

    @app.post("/api/v1/remote/eval")
    def remote_eval(req: RemoteEvalRequest) -> dict[str, Any]:
        return mark_remote(
            call_remote(
                req,
                lambda client: client.evaluate_idea(req.idea, use_llm=req.use_llm),
            )
        )

    return app
