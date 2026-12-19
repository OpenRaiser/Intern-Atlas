import io
import json
from pathlib import Path

from fastapi.testclient import TestClient

from intern_atlas.builder import build_from_sources, enrich_heuristic
from intern_atlas.db import connect, write_graph
from intern_atlas.evidence import build_evidence_pack, find_evolution_path, search_relevant_paper_ids
from intern_atlas.io import parse_arxiv_atom, read_bibtex_records
from intern_atlas.mcp import InternAtlasMCPServer
from intern_atlas.models import MethodMention, PaperRecord, RelationEdge
from intern_atlas.server import create_app


CURATED_PATH = Path(__file__).resolve().parents[1] / "examples" / "curated_lineage.json"


def test_curated_lineage_build_and_local_endpoints(tmp_path):
    db_path = tmp_path / "curated.db"
    result = build_from_sources(
        inputs=[str(CURATED_PATH)],
        pdf_dirs=[],
        out_db=db_path,
        use_llm=False,
        max_pairs=0,
    )
    assert result.papers == 23
    assert result.edges == 26

    with TestClient(create_app(db_path)) as client:
        # /api/v1/health alias & FTS5 enabled
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json()["database"]["fts5"] is True

        # Cached detailed stats include year & edge-type distributions
        stats = client.get("/api/stats").json()
        assert stats["papers"] == 23
        assert stats["edges"] == 26
        assert "2023" in stats["year_distribution"]
        assert "improves" in stats["edge_type_distribution"]

        # GZip compression active for UI HTML
        res_html = client.get("/", headers={"Accept-Encoding": "gzip"})
        assert res_html.status_code == 200
        assert res_html.headers.get("content-encoding") == "gzip"
        assert 'id="downloadBibtexBtn"' in res_html.text
        assert 'id="openAncestryBtn"' in res_html.text
        assert 'id="openBranchBtn"' in res_html.text

        # Multi-hop ancestry from ConvNeXt V2 back to VGG
        ancestry = client.get("/api/v1/papers/woo_2023_convnextv2/ancestry", params={"depth": 4})
        assert ancestry.status_code == 200
        ancestry_ids = set(ancestry.json()["papers"].keys())
        assert "liu_2022_convnext" in ancestry_ids
        assert "he_2016_resnet" in ancestry_ids
        assert "simonyan_2014_vgg" in ancestry_ids

        # Descendant branch from Transformer reaches FlashAttention & MLA
        branch = client.get("/api/v1/papers/vaswani_2017_transformer/branch", params={"depth": 3})
        assert branch.status_code == 200
        branch_ids = set(branch.json()["papers"].keys())
        assert "dao_2022_flashattention" in branch_ids
        assert "deepseek_2024_mla" in branch_ids

        # Shortest evolution path VGG -> ConvNeXt V2
        path = client.get(
            "/api/v1/path",
            params={"from_id": "simonyan_2014_vgg", "to_id": "woo_2023_convnextv2", "direction": "evolution"},
        )
        assert path.status_code == 200
        hops = path.json()
        assert len(hops) == 3
        assert hops[0]["target_paper_id"] == "simonyan_2014_vgg"
        assert hops[-1]["source_paper_id"] == "woo_2023_convnextv2"


def test_large_graph_fts5_avoids_sqlite_variable_limit(tmp_path):
    db_path = tmp_path / "large.db"
    records = []
    for i in range(1200):
        records.append(
            PaperRecord(
                paper_id=f"p_{i:04d}",
                title=f"Attention Scaling Study {i}" if i % 10 == 0 else f"Vision Paper {i}",
                abstract="IO-aware exact attention tiling in SRAM" if i % 10 == 0 else "General image study",
                year=2018 + (i % 7),
                methods=[MethodMention(name="FlashAttention" if i % 10 == 0 else "ResNet", relationship="uses")],
                order=i,
            )
        )
    edges = [
        RelationEdge("p_0010", "p_0000", "improves", "HBM bottleneck", "SRAM tiling", "memory", 0.9, "FlashAttention", "FlashAttention")
    ]
    write_graph(db_path, records, edges)
    conn = connect(db_path, readonly=True)
    try:
        ids = search_relevant_paper_ids(conn, "IO-aware exact attention", limit=15)
        assert len(ids) == 15
        assert all(pid.endswith("0") for pid in ids)
        pack = build_evidence_pack(
            conn,
            "IO-aware exact attention",
            max_papers=15,
            max_edges=20,
            mode="balanced",
            include_prompt_context=True,
        )
        assert pack["counts"]["papers"] == 15
    finally:
        conn.close()


def test_heuristic_filters_venue_and_hardware_noise():
    rec = PaperRecord(
        paper_id="p1",
        title="FlashAttention: Fast Exact Attention for ICLR GPU Benchmarks",
        abstract="Published at ICLR and NeurIPS using HBM and SRAM on GPU to beat SOTA LLM baselines.",
    )
    enrich_heuristic(rec, f"{rec.title}\n{rec.abstract}")
    names = {m.name for m in rec.methods}
    assert "FlashAttention" in names
    for noise in ("ICLR", "NeurIPS", "GPU", "HBM", "SRAM", "SOTA", "LLM"):
        assert noise not in names


def test_bibtex_and_arxiv_parsers(tmp_path):
    bib = tmp_path / "refs.bib"
    bib.write_text(
        """
@inproceedings{dao2022flash,
  title = {FlashAttention: Fast and Memory-Efficient Exact Attention},
  author = {Tri Dao and Daniel Y. Fu and Christopher Re},
  booktitle = {NeurIPS},
  year = {2022},
  abstract = {IO-aware exact attention with tiling.}
}
""",
        encoding="utf-8",
    )
    bib_records = read_bibtex_records(bib)
    assert len(bib_records) == 1
    assert bib_records[0].paper_id == "dao2022flash"
    assert bib_records[0].year == 2022
    assert bib_records[0].venue == "NeurIPS"
    assert len(bib_records[0].authors) == 3

    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2205.14135v2</id>
    <published>2022-05-27T17:59:00Z</published>
    <title>FlashAttention: Fast and Memory-Efficient Exact Attention</title>
    <summary>We propose FlashAttention for exact IO-aware attention.</summary>
    <author><name>Tri Dao</name></author>
  </entry>
</feed>"""
    arxiv_records = parse_arxiv_atom(atom_xml)
    assert len(arxiv_records) == 1
    assert arxiv_records[0].paper_id == "arxiv_2205.14135v2"
    assert arxiv_records[0].year == 2022
    assert arxiv_records[0].authors == ["Tri Dao"]


def test_concurrent_llm_build_and_disk_cache(tmp_path, monkeypatch):
    import intern_atlas.builder as builder_mod

    calls = {"paper": 0, "relation": 0}

    class FakeLLM:
        def close(self):
            pass

        def chat_json(self, messages, **_kwargs):
            user_text = messages[-1]["content"]
            if "newer_paper" in user_text:
                calls["relation"] += 1
                return {
                    "edge_type": "improves",
                    "confidence": 0.9,
                    "bottleneck": "Quadratic HBM IO",
                    "mechanism": "SRAM tiling",
                    "dimension": "memory",
                    "method_relation": "optimizes",
                    "source_method": "FlashAttention",
                    "target_method": "Transformer",
                }
            calls["paper"] += 1
            return {
                "title": "",
                "abstract": "",
                "main_contribution": "Efficient attention",
                "bottlenecks": ["HBM bandwidth"],
                "methods": [{"name": "Transformer", "relationship": "extends", "confidence": 0.9}],
            }

    monkeypatch.setattr(builder_mod, "llm_configured", lambda: True)
    monkeypatch.setattr(builder_mod, "LLMClient", FakeLLM)

    inp = tmp_path / "p.txt"
    inp.write_text(
        "Title: Attention Is All You Need\nYear: 2017\nAbstract: Transformer attention.\n\n"
        "Title: FlashAttention\nYear: 2022\nAbstract: Faster Transformer attention.\n",
        encoding="utf-8",
    )
    cache_dir = tmp_path / "cache"
    db_path = tmp_path / "out.db"

    res1 = build_from_sources(
        inputs=[str(inp)], pdf_dirs=[], out_db=db_path, use_llm=True, concurrency=4, cache_dir=cache_dir
    )
    assert res1.llm_used is True
    assert res1.edges == 1
    assert calls["paper"] == 2
    assert calls["relation"] == 1

    # Second run with same cache_dir must hit disk cache and issue 0 new LLM calls
    res2 = build_from_sources(
        inputs=[str(inp)], pdf_dirs=[], out_db=db_path, use_llm=True, concurrency=4, cache_dir=cache_dir
    )
    assert res2.edges == 1
    assert calls["paper"] == 2
    assert calls["relation"] == 1


def test_mcp_stdio_server(tmp_path):
    db_path = tmp_path / "curated.db"
    build_from_sources(inputs=[str(CURATED_PATH)], pdf_dirs=[], out_db=db_path, use_llm=False, max_pairs=0)

    requests = "\n".join(
        json.dumps(req)
        for req in [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "intern_atlas_evidence_context", "arguments": {"query": "FlashAttention", "mode": "balanced"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "intern_atlas_find_path",
                    "arguments": {"from_id": "simonyan_2014_vgg", "to_id": "woo_2023_convnextv2", "direction": "evolution"},
                },
            },
        ]
    ) + "\n"

    out_buf = io.StringIO()
    server = InternAtlasMCPServer(db_path=db_path)
    assert server.serve_stdio(stdin=io.StringIO(requests), stdout=out_buf) == 0

    responses = [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]
    assert [r["id"] for r in responses] == [1, 2, 3, 4]
    assert responses[0]["result"]["serverInfo"]["name"] == "intern-atlas"
    tool_names = {t["name"] for t in responses[1]["result"]["tools"]}
    assert "intern_atlas_evidence_context" in tool_names
    assert "intern_atlas_find_path" in tool_names

    ev_payload = json.loads(responses[2]["result"]["content"][0]["text"])
    assert ev_payload["counts"]["papers"] >= 3
    path_payload = json.loads(responses[3]["result"]["content"][0]["text"])
    assert len(path_payload) == 3

    # Non-object JSON-RPC message returns -32600 instead of crashing
    bad_out = io.StringIO()
    assert server.serve_stdio(stdin=io.StringIO("[]\n"), stdout=bad_out) == 0
    bad_resp = json.loads(bad_out.getvalue().strip())
    assert bad_resp["error"]["code"] == -32600


def test_p1_p2_regression_fixes(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    import intern_atlas.server as server_mod
    from intern_atlas.evidence import subgraph
    from intern_atlas.io import read_metadata_file

    # 1. CSV scalar methods must split on ';' / ',' rather than iterating characters
    csv_path = tmp_path / "papers.csv"
    csv_path.write_text(
        "paper_id,title,abstract,year,methods\n"
        'p1,"FlashAttention","IO-aware attention",2022,"FlashAttention; Transformer"\n',
        encoding="utf-8",
    )
    csv_recs = read_metadata_file(csv_path)
    assert [m.name for m in csv_recs[0].methods] == ["FlashAttention", "Transformer"]

    # 2. arXiv Atom Error entry must be rejected
    err_atom = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/api/errors#incorrect_id_format_for_bad</id>
    <title>Error</title>
    <summary>incorrect id format for bad</summary>
  </entry>
</feed>"""
    assert parse_arxiv_atom(err_atom) == []

    # 3. FTS5 BM25 weights must rank title match above abstract-only match,
    #    and subgraph() must keep internal edges even with >800 external citations
    db_path = tmp_path / "weights_and_sub.db"
    recs = [
        PaperRecord("seed_a", "FlashAttention Fast Kernel", "General systems study.", 2022, order=0),
        PaperRecord("seed_b", "Systems Study on Caching", "Mentions FlashAttention in passing.", 2023, order=1),
    ]
    for i in range(850):
        recs.append(PaperRecord(f"ext_{i:04d}", f"External Paper {i}", "Unrelated.", 2020, order=i + 2))
    edges = [
        RelationEdge("seed_a", f"ext_{i:04d}", "compares", "", "", "", 0.95, "", "")
        for i in range(850)
    ]
    edges.append(RelationEdge("seed_b", "seed_a", "improves", "bottleneck", "mechanism", "speed", 0.5, "", ""))
    write_graph(db_path, recs, edges)

    conn = connect(db_path, readonly=True)
    try:
        ranked = search_relevant_paper_ids(conn, "FlashAttention", limit=2)
        assert ranked[0] == "seed_a"

        sub = subgraph(conn, ["seed_a", "seed_b"])
        assert len(sub["edges"]) == 1
        assert sub["edges"][0]["source_paper_id"] == "seed_b"
        assert sub["edges"][0]["target_paper_id"] == "seed_a"
    finally:
        conn.close()

    # 4. Concurrent HTTP reads + /readme anchors + /LICENSE + proxy API key isolation
    monkeypatch.setenv("INTERN_ATLAS_API_KEY", "secret-default-token")
    captured_keys = []

    class DummyRemote:
        def __init__(self, base_url=None, api_key=None, **_kwargs):
            captured_keys.append((base_url, api_key))

        def close(self):
            pass

        def health(self):
            return {"status": "ok"}

    monkeypatch.setattr(server_mod, "InternAtlasClient", DummyRemote)

    with TestClient(create_app(db_path)) as client:
        def hit_search(_idx):
            r = client.get("/api/papers/search", params={"q": "FlashAttention"})
            assert r.status_code == 200
            return len(r.json())

        with ThreadPoolExecutor(max_workers=8) as pool:
            counts = list(pool.map(hit_search, range(24)))
        assert all(c == 2 for c in counts)

        # Readme heading anchors and /LICENSE route
        readme_en = client.get("/readme?lang=en")
        assert readme_en.status_code == 200
        assert 'id="quick-start"' in readme_en.text
        readme_zh = client.get("/readme?lang=zh")
        assert readme_zh.status_code == 200
        assert 'id="快速开始"' in readme_zh.text
        lic = client.get("/LICENSE")
        assert lic.status_code == 200
        assert "MIT" in lic.text

        # Non-default origin must NOT receive env INTERN_ATLAS_API_KEY
        h = client.post("/api/v1/remote/health", json={"base_url": "https://other.example.com"})
        assert h.status_code == 200
        assert captured_keys[-1] == ("https://other.example.com", "")

    # 5. Remote MCP search_methods and evolution_edges must call dedicated client methods
    calls = []

    class FakeRemoteClient:
        def close(self):
            pass

        def search_methods(self, q, limit=20):
            calls.append(("search_methods", q, limit))
            return {"items": [{"name": q}]}

        def evolution_edges(self, **kwargs):
            calls.append(("evolution_edges", kwargs))
            return {"items": []}

    mcp_remote = InternAtlasMCPServer(remote=True)
    mcp_remote._client = FakeRemoteClient()
    mcp_remote.call_tool("intern_atlas_search_methods", {"query": "Transformer", "limit": 999})
    mcp_remote.call_tool("intern_atlas_evolution_edges", {"method": "Transformer", "limit": 999})
    assert calls[0] == ("search_methods", "Transformer", 100)
    assert calls[1][0] == "evolution_edges"
    assert calls[1][1]["limit"] == 200


def test_hosted_query_sharding_and_subgraph_hydration():
    from intern_atlas.remote import (
        InternAtlasClient,
        _should_bypass_env_proxy,
        hydrate_hosted_subgraph,
        plan_hosted_query_shards,
    )

    assert _should_bypass_env_proxy("https://intern-atlas.opendatalab.org.cn/api") is True
    assert _should_bypass_env_proxy("https://api.example.com/v1") is False

    assert plan_hosted_query_shards("FlashAttention") == ["FlashAttention"]
    assert plan_hosted_query_shards("efficient attention") == ["efficient attention"]
    assert plan_hosted_query_shards("ConvNeXt V2") == ["ConvNeXt V2"]
    assert plan_hosted_query_shards("ConvNeXt ResNet VGG") == ["ConvNeXt", "ResNet", "VGG"]
    assert plan_hosted_query_shards("LoRA QLoRA DoRA Adapter") == ["LoRA", "QLoRA", "DoRA", "Adapter"]
    assert "long-context" in plan_hosted_query_shards("efficient long context attention")

    raw = {
        "papers": {
            "p_new": {
                "paper_id": "p_new",
                "title": "FlashAttention-2",
                "year": 2024,
                "venue": "Conference ICLR 2024",
                "method_ids": ["flash_attention"],
            },
            "p_old": {
                "paper_id": "p_old",
                "title": "Attention Is All You Need",
                "year": 2017,
                "venue": "Conference NeurIPS 2017",
                "method_ids": ["transformer"],
            },
        },
        "methods": {
            "flash_attention": {"method_id": "flash_attention", "canonical_name": "FlashAttention", "origin_paper_id": "p_new"},
            "transformer": {"method_id": "transformer", "canonical_name": "Transformer", "origin_paper_id": "p_old"},
        },
        "edges": [
            {
                "source_paper_id": "p_new",
                "target_paper_id": "p_old",
                "edge_type": "improves",
                "dimensions": ["memory_efficiency"],
                "bottleneck": "Quadratic HBM IO",
                "mechanism": "SRAM tiling and warp partitioning",
                "confidence": 0.96,
            }
        ],
    }
    hydrated = hydrate_hosted_subgraph(raw)
    assert hydrated["papers"]["p_new"]["venue"] == "ICLR"
    assert hydrated["papers"]["p_new"]["methods"][0]["canonical_name"] == "FlashAttention"
    assert hydrated["edges"][0]["dimension"] == "memory_efficiency"

    cl = InternAtlasClient()
    try:
        pack = cl._pack_from_hosted_subgraph(
            query="FlashAttention",
            sg=hydrated,
            mode="balanced",
            depth=1,
            max_papers=10,
            max_edges=10,
            year_from=None,
            year_to=None,
            edge_type=None,
            method=None,
            include_prompt_context=True,
        )
        assert pack["counts"]["papers"] == 2
        assert pack["counts"]["method_edges"] == 1
        assert "FlashAttention" in pack["suggested_prompt_context"]
    finally:
        cl.close()

    # Malformed PDF figure/table stubs must be stripped while real external paper stubs are kept
    from intern_atlas.remote import is_malformed_hosted_stub

    assert is_malformed_hosted_stub(
        "stub:1", {"status": "stub", "title": "Figure 16: The model architecture of PiFold"}
    ) is True
    assert is_malformed_hosted_stub(
        "stub:2", {"status": "stub", "title": "PiFold (Gao et al., 2022) 51.66 – †Bridge-IF (Zhu et al., 2024) 58.59 –"}
    ) is True
    assert is_malformed_hosted_stub(
        "stub:3",
        {"status": "stub", "title": "4 shows the confidence distributions of positive and negative residues generated by PiFold"},
    ) is True
    assert is_malformed_hosted_stub(
        "stub:real",
        {"status": "stub", "title": "Alphadesign: A graph protein design method and benchmark on alphafolddb"},
    ) is False

    anchor = InternAtlasClient._pick_anchor_paper_id(
        "pifold",
        [
            {"paper_id": "stub:2", "status": "stub", "title": "Figure 16: The model architecture of PiFold"},
            {"paper_id": "conf_ICLR_2023_490", "status": "full", "title": "PiFold: Toward effective and efficient protein inverse folding"},
        ],
    )
    assert anchor == "conf_ICLR_2023_490"
