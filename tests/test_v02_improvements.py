"""Regression and feature tests for v0.2 correctness, reliability, and UX upgrades."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from intern_atlas.builder import (
    build_from_sources,
    extract_citation_contexts,
    orient_pair_checked,
    select_candidate_pairs,
)
from intern_atlas.db import SCHEMA_VERSION, apply_patch_jsonl, connect, write_graph
from intern_atlas.evidence import (
    evaluate_lineage_benchmark,
    expand_from_seed_papers,
    fetch_methods,
    find_evolution_path,
    search_relevant_paper_ids,
)
from intern_atlas.io import extract_year_from_text, read_pdf_with_metadata
from intern_atlas.llm import LLMClient
from intern_atlas.mcp import InternAtlasMCPServer
from intern_atlas.models import MethodMention, PaperRecord, RelationEdge
from intern_atlas.remote import InternAtlasClient, hydrate_hosted_subgraph
import intern_atlas.server as server_mod
from intern_atlas.util import method_key, tokens


REPO_ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_PATH = REPO_ROOT / "examples" / "benchmark_lineages.json"
CURATED_PATH = REPO_ROOT / "examples" / "curated_lineage.json"
SAMPLE_PATCH_PATH = REPO_ROOT / "examples" / "sample_patch.jsonl"


def test_pdf_metadata_year_and_references_extraction(tmp_path):
    import fitz  # PyMuPDF

    pdf_path = tmp_path / "flash_paper.pdf"
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "FlashAttention-2: Faster Attention with Better Parallelism\n"
        "Published at ICLR 2024\n"
        "arXiv:2307.08691v1\n"
        "Abstract: Building on FlashAttention [1], we improve warp partitioning.",
    )
    for idx in range(2, 11):
        pg = doc.new_page()
        if idx == 10:
            pg.insert_text(
                (72, 72),
                "References\n[1] Tri Dao et al. FlashAttention: Fast and Memory-Efficient Exact Attention. NeurIPS 2022.\n",
            )
        else:
            pg.insert_text((72, 72), f"Body page {idx} discussing tiled attention.")
    doc.save(pdf_path)
    doc.close()

    meta = read_pdf_with_metadata(pdf_path, max_pages=4)
    assert meta["year"] == 2023  # from arXiv:2307 stamp
    assert meta["external_ids"]["arxiv"] == "2307.08691v1"
    assert "FlashAttention: Fast and Memory-Efficient" in meta["references_text"]

    # Citation context matching verifies [1] against tail References even when PDF > max_pages
    newer = PaperRecord("fa2", meta["title"], year=meta["year"], text=meta["text"], references_text=meta["references_text"])
    older = PaperRecord("fa1", "FlashAttention: Fast and Memory-Efficient Exact Attention", year=2022, authors=["Tri Dao"])
    ctxs = extract_citation_contexts(newer, older)
    assert ctxs
    assert any(c.get("ref_verified") for c in ctxs)
    assert any(c.get("page") == 1 for c in ctxs)


def test_orient_pair_does_not_treat_missing_year_as_zero():
    dated = PaperRecord("p_dated", "Attention Is All You Need", year=2017, order=0)
    undated = PaperRecord("p_new_pdf", "New 2026 Attention Variant", year=None, order=1)
    newer, older, known = orient_pair_checked(dated, undated)
    assert known is False
    assert newer.paper_id == "p_new_pdf"
    assert older.paper_id == "p_dated"

    assert extract_year_from_text("Published as a conference paper at ICLR 2024") == 2024
    assert extract_year_from_text("arXiv:2205.14135v2 [cs.LG]") == 2022


def test_round_robin_candidate_pairs_prevents_star_hub_collapse_and_2cycles():
    # 50 papers all sharing 'Transformer': previously all top 20 pairs hung on paper 0
    recs = [
        PaperRecord(
            paper_id=f"p_{i:02d}",
            title=f"Unique Study {i}",
            abstract=f"Topic {i}",
            year=2018 + (i % 6),
            methods=[MethodMention(name="Transformer", relationship="uses")],
            order=i,
        )
        for i in range(50)
    ]
    pairs = select_candidate_pairs(recs, max_pairs=25)
    assert len(pairs) == 25
    touched = {p[0].paper_id for p in pairs} | {p[1].paper_id for p in pairs}
    # Round-robin fairness covers far more than a single star hub (26 nodes vs 40+ diverse nodes)
    assert len(touched) >= 35

    # Undirected skip_pairs must block reverse edges from forming 2-cycles
    p_a = PaperRecord("pa", "Method Alpha", year=2022, methods=[MethodMention("Transformer")], order=0)
    p_b = PaperRecord("pb", "Method Beta", year=2022, methods=[MethodMention("Transformer")], order=1)
    # Predefined edge pa -> pb must block inferred pb -> pa
    skipped = select_candidate_pairs([p_a, p_b], max_pairs=10, skip_pairs={frozenset(("pa", "pb"))})
    assert skipped == []


def test_cjk_short_tokens_fts_fallback_and_seed_fairness(tmp_path):
    assert "rl" in tokens("RL alignment for QA")
    assert "qa" in tokens("RL alignment for QA")
    assert "注意" in tokens("高效注意力机制优化")
    assert method_key("FlashAttention-2") == method_key("FlashAttention 2")
    assert method_key("FlashAttention-2") != method_key("FlashAttention-3")

    db_path = tmp_path / "search.db"
    recs = [
        PaperRecord(
            "p_qlora",
            "QLoRA: Quantized Low-Rank Adaptation",
            abstract="Quantized 4-bit fine-tuning with QLoRA.",
            year=2023,
            methods=[MethodMention("QLoRA", "introduces"), MethodMention("FlashAttention-2", "uses")],
        ),
        PaperRecord(
            "p_zh",
            "基于稀疏注意力的长文本建模",
            abstract="提出一种高效稀疏注意力架构。",
            year=2024,
            methods=[MethodMention("稀疏注意力", "introduces")],
        ),
    ]
    # Test method UPSERT: 'uses' paper inserted BEFORE 'introduces' paper must still set origin_paper_id & description
    recs.append(
        PaperRecord(
            "p_fa2_origin",
            "FlashAttention-2: Faster Attention",
            abstract="Warp partitioning.",
            year=2024,
            methods=[MethodMention("FlashAttention 2", "introduces", description="Sequence-parallel tiled attention.")],
        )
    )
    write_graph(db_path, recs, [])
    conn = connect(db_path, readonly=True)
    try:
        # Substring fallback rescues 'LoRA' inside 'QLoRA' even when FTS5 prefix '"lora"*' misses
        hits = search_relevant_paper_ids(conn, "LoRA", limit=5)
        assert "p_qlora" in hits

        # Chinese query finds Chinese paper
        zh_hits = search_relevant_paper_ids(conn, "稀疏注意力", limit=5)
        assert "p_zh" in zh_hits

        # Method UPSERT unified 'FlashAttention-2' & 'FlashAttention 2' and populated origin_paper_id + description
        m_hits = fetch_methods(conn, q="FlashAttention-2")
        assert len(m_hits) == 1
        assert m_hits[0]["origin_paper_id"] == "p_fa2_origin"
        assert "Sequence-parallel" in m_hits[0]["description"]
    finally:
        conn.close()

    # Seed fairness: seed #1 with 10 neighbors must NOT starve seed #2 when max_nodes=4
    star_db = tmp_path / "star.db"
    star_recs = [PaperRecord("seed1", "Seed One", year=2020), PaperRecord("seed2", "Seed Two", year=2020)]
    star_edges = []
    for k in range(10):
        nid = f"nbr_{k}"
        star_recs.append(PaperRecord(nid, f"Neighbor {k}", year=2021))
        star_edges.append(RelationEdge(nid, "seed1", "improves", confidence=0.95))
    write_graph(star_db, star_recs, star_edges)
    conn2 = connect(star_db, readonly=True)
    try:
        expanded = expand_from_seed_papers(conn2, ["seed1", "seed2"], max_nodes=4, depth=1)
        assert "seed1" in expanded and "seed2" in expanded
    finally:
        conn2.close()


def test_schema_version_migration_clean_rebuild_and_jsonl_patch(tmp_path):
    db_path = tmp_path / "legacy.db"
    # Create a v0 legacy database without fine_tradeoff / provenance / external_ids_json
    raw_conn = sqlite3.connect(str(db_path))
    raw_conn.executescript(
        """
        CREATE TABLE papers (internal_id TEXT PRIMARY KEY, title TEXT, abstract TEXT, year INTEGER, authors_json TEXT, venue TEXT, status TEXT, paper_type TEXT);
        CREATE TABLE methods (method_id TEXT PRIMARY KEY, canonical_name TEXT, description TEXT, origin_paper_id TEXT);
        CREATE TABLE method_aliases (alias_lower TEXT, method_id TEXT, alias_display TEXT, PRIMARY KEY (alias_lower, method_id));
        CREATE TABLE paper_methods (paper_id TEXT, method_id TEXT, relationship TEXT, confidence REAL, source TEXT, PRIMARY KEY (paper_id, method_id));
        CREATE TABLE citations (source_id TEXT, target_id TEXT, fine_edge_type TEXT, fine_bottleneck TEXT, fine_mechanism TEXT, fine_bottleneck_dimension TEXT, fine_confidence REAL, fine_status TEXT, source_method TEXT, target_method TEXT, method_relation TEXT, contexts_json TEXT, PRIMARY KEY (source_id, target_id));
        INSERT INTO papers VALUES ('old_zombie', 'Old Zombie', '', 2010, '[]', '', 'full', 'research');
        """
    )
    raw_conn.commit()
    raw_conn.close()

    # Rebuilding on top of legacy DB migrates schema to SCHEMA_VERSION and removes zombie rows
    build_from_sources(inputs=[str(CURATED_PATH)], pdf_dirs=[], out_db=db_path, use_llm=False, max_pairs=0)
    conn = connect(db_path, readonly=True)
    try:
        uv = conn.execute("PRAGMA user_version").fetchone()[0]
        assert uv == SCHEMA_VERSION
        assert conn.execute("SELECT 1 FROM papers WHERE internal_id = 'old_zombie'").fetchone() is None
    finally:
        conn.close()

    # Apply community JSONL patch and verify provenance='patch', tradeoff, and contexts
    patch_res = apply_patch_jsonl(db_path, SAMPLE_PATCH_PATH)
    assert patch_res["applied"] == 1
    conn = connect(db_path, readonly=True)
    try:
        row = conn.execute(
            "SELECT fine_tradeoff, provenance, contexts_json FROM citations WHERE source_id='dao_2022_flashattention' AND target_id='vaswani_2017_transformer'"
        ).fetchone()
        assert row["provenance"] == "patch"
        assert "O(N^2) FLOPs" in row["fine_tradeoff"]
        assert "SRAM" in row["contexts_json"]
    finally:
        conn.close()


def test_bridge_vs_lineage_dual_mode_benchmark(tmp_path):
    db_path = tmp_path / "bench.db"
    build_from_sources(inputs=[str(BENCHMARK_PATH)], pdf_dirs=[], out_db=db_path, use_llm=False, max_pairs=0)
    bench = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    conn = connect(db_path, readonly=True)
    try:
        bridge_hops = find_evolution_path(conn, "simonyan_2014_vgg", "woo_2023_convnextv2", direction="evolution", mode="bridge")
        lineage_hops = find_evolution_path(conn, "simonyan_2014_vgg", "woo_2023_convnextv2", direction="evolution", mode="lineage")
        # Bridge takes 3-hop shortcut skipping ResNeXt; Lineage recovers 4-hop chain through ResNeXt!
        assert len(bridge_hops) == 3
        assert len(lineage_hops) == 4
        assert any(h["source_paper_id"] == "xie_2017_resnext" for h in lineage_hops)

        ev_bridge = evaluate_lineage_benchmark(conn, bench["chains"], mode="bridge")
        ev_lineage = evaluate_lineage_benchmark(conn, bench["chains"], mode="lineage")
        assert ev_lineage["edge_recall"] == 1.0
        assert ev_lineage["edge_recall"] > ev_bridge["edge_recall"]
    finally:
        conn.close()


def test_remote_bugs_compares_dedup_max_edges_zero_and_all_shard_failure():
    # 1. Earlier 'compares' edge must NOT shadow 'improves' edge between the same pair
    raw = {
        "papers": {
            "p_new": {"paper_id": "p_new", "title": "FlashAttention-2", "year": 2024},
            "p_old": {"paper_id": "p_old", "title": "FlashAttention", "year": 2022},
        },
        "edges": [
            {"source_paper_id": "p_new", "target_paper_id": "p_old", "edge_type": "compares", "confidence": 0.99},
            {"source_paper_id": "p_new", "target_paper_id": "p_old", "edge_type": "improves", "confidence": 0.88, "bottleneck": "warp idle"},
        ],
    }
    hyd = hydrate_hosted_subgraph(raw)
    assert len(hyd["edges"]) == 1
    assert hyd["edges"][0]["edge_type"] == "improves"

    # 2. Confidence 0.0 must stay 0.0 (not rewritten to 0.75 by truthy 'or')
    raw_zero = {
        "papers": raw["papers"],
        "edges": [{"source_paper_id": "p_new", "target_paper_id": "p_old", "edge_type": "extends", "confidence": 0.0}],
    }
    assert hydrate_hosted_subgraph(raw_zero)["edges"][0]["confidence"] == 0.0

    # 3. max_edges=0 must stay 0 (not become 50)
    cl = InternAtlasClient("https://example.test/api")
    try:
        cl._fast_sharded_subgraph = lambda *_a, **_kw: hyd  # type: ignore[method-assign]
        pack = cl.evidence_context("FlashAttention", max_edges=0, mode="balanced")
        assert pack["counts"]["method_edges"] == 0
        assert pack["parameters"]["max_edges"] == 0
    finally:
        cl.close()

    # 4. Total multi-shard outage must raise instead of returning a silent empty 200 pack
    cl2 = InternAtlasClient("https://example.test/api")
    try:
        def boom(*_a, **_kw):
            raise httpx.ConnectError("upstream down")
        cl2._resolve_single_shard_subgraph = boom  # type: ignore[method-assign]
        with pytest.raises(httpx.ConnectError):
            cl2._fast_sharded_subgraph("ConvNeXt ResNet VGG", target_nodes=24)
    finally:
        cl2.close()


def test_llm_client_retries_429_without_stripping_json_format(monkeypatch):
    calls: list[dict] = []

    class FakeResp:
        def __init__(self, code: int, body: dict, headers: dict | None = None):
            self.status_code = code
            self._body = body
            self.headers = headers or {}
            self.text = json.dumps(body)

        def json(self):
            return self._body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=httpx.Request("POST", "https://api.test/v1/chat/completions"), response=self)

    def fake_post(url, headers=None, json=None):
        calls.append(dict(json))
        if len(calls) == 1:
            return FakeResp(429, {"error": "rate limit"}, headers={"Retry-After": "0"})
        return FakeResp(200, {"choices": [{"message": {"content": '{"ok": true}'}}]})

    client = LLMClient(base_url="https://api.test/v1", api_key="k", models=["m1"], max_retries=2, base_backoff_seconds=0.0)
    monkeypatch.setattr(client._client, "post", fake_post)
    try:
        data = client.chat_json([{"role": "user", "content": "hi"}])
        assert data == {"ok": True}
        assert len(calls) == 2
        # Both attempts preserved response_format (did NOT strip on 429)
        assert "response_format" in calls[0] and "response_format" in calls[1]
        assert client.stats["retries"] == 1
    finally:
        client.close()


def test_mcp_compact_full_prompt_and_deep_preset_and_ssrf_allowlist(tmp_path, monkeypatch):
    db_path = tmp_path / "curated.db"
    build_from_sources(inputs=[str(CURATED_PATH)], pdf_dirs=[], out_db=db_path, use_llm=False, max_pairs=0)

    mcp = InternAtlasMCPServer(db_path=db_path)
    try:
        compact = mcp.call_tool("intern_atlas_evidence_context", {"query": "FlashAttention", "mode": "deep"})
        assert compact["format"] == "compact"
        assert compact["parameters"]["max_papers"] == 60  # deep preset not shadowed by 16
        assert "abstract" not in compact["papers"][0]
        assert "suggested_prompt_context" not in compact

        full = mcp.call_tool("intern_atlas_evidence_context", {"query": "FlashAttention", "format": "full"})
        assert "abstract" in full["papers"][0]
        assert full["suggested_prompt_context"]

        prompt_only = mcp.call_tool("intern_atlas_evidence_context", {"query": "FlashAttention", "format": "prompt"})
        assert "papers" not in prompt_only
        assert prompt_only["suggested_prompt_context"]

        paper = mcp.call_tool("intern_atlas_get_paper", {"paper_id": "dao_2022_flashattention"})
        assert "tiling" in paper["abstract"].lower()
    finally:
        mcp.close()

    # SSRF allowlist guard blocks unauthorized hosts when INTERN_ATLAS_ALLOWED_REMOTE_HOSTS is set
    monkeypatch.setenv("INTERN_ATLAS_ALLOWED_REMOTE_HOSTS", "intern-atlas.opendatalab.org.cn")
    with TestClient(server_mod.create_app(db_path)) as client:
        blocked = client.post("/api/v1/remote/health", json={"base_url": "http://169.254.169.254/latest"})
        assert blocked.status_code == 403


def test_build_pages_copies_subdirectory_icons_and_respects_strict_presets(tmp_path):
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import build_pages as bp

    out_dir = tmp_path / "dist"
    summary = bp.build_pages(out_dir, offline=True)
    assert summary["assets"] >= 20
    for icon in (
        "claudecode-color.svg",
        "codex-color.svg",
        "deepseek-color.svg",
        "antigravity-color.svg",
        "workbuddy-color.svg",
    ):
        assert (out_dir / "assets" / "icons" / icon).is_file()

    # strict_presets=True refuses to publish empty presets.json when offline with no fallback
    with pytest.raises(RuntimeError):
        bp.build_pages(tmp_path / "dist_strict", offline=True, strict_presets=True)
