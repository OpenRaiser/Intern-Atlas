"""Comprehensive tests for Intern Atlas product-leap features:
- Live Atlas Growth (`1000 -> 40` milestone core selection, seed-gravity removal, 5-paper reading path)
- HuggingFace local/remote subset slicing (`pull_hf_subset`)
- Research Decision Engine (`prior_art_radar`, `frontier_gaps`, `export_paper_pack`, `atlas_landscape`, `ResearchCaseStore`)
- Composite MCP tools & MCP Prompts (`atlas_landscape`, `atlas_idea_radar`, `atlas_frontier`, `atlas_related_work`)
- FastAPI Research Endpoints & 2025-2026 Frontier Atlases
- CLI `setup`, `radar`, `gaps`, `pack` commands
"""

from __future__ import annotations

import io
import json
from pathlib import Path

from fastapi.testclient import TestClient

from intern_atlas.builder import build_from_sources
from intern_atlas.cli import main as cli_main
from intern_atlas.db import connect
from intern_atlas.grow import CandidatePaper, grow_atlas, pull_hf_subset, select_milestone_core
from intern_atlas.mcp import InternAtlasMCPServer
from intern_atlas.research import (
    ResearchCaseStore,
    atlas_landscape,
    export_paper_pack,
    frontier_gaps,
    parse_idea_claims,
    prior_art_radar,
)
from intern_atlas.server import create_app


REPO_ROOT = Path(__file__).resolve().parents[1]
ATLASES_DIR = REPO_ROOT / "examples" / "atlases"
REASONING_ATLAS = ATLASES_DIR / "reasoning_rl.json"


def test_milestone_core_100_to_15_removes_seed_gravity_and_penalizes_surveys(tmp_path):
    # Construct 80 synthetic candidates citing a mega-seed paper across 3 distinct method schools
    # plus surveys and fresh 2026 frontier works
    cands = [
        CandidatePaper(
            paper_id="seed_r1",
            title="DeepSeek-R1: Incentivizing Reasoning via RL",
            abstract="We propose GRPO outcome RL for reasoning.",
            year=2025,
            citation_count=5000,
            recent_citations=4500,
            is_seed=True,
        ),
        CandidatePaper(
            paper_id="survey_01",
            title="A Comprehensive Survey on Reasoning LLMs",
            abstract="This survey reviews reasoning methods.",
            year=2025,
            citation_count=800,
            references=["seed_r1"],
        ),
    ]
    for school in range(3):
        anchor_ref = f"school_anchor_{school}"
        for k in range(25):
            pid = f"s{school}_p{k:02d}"
            cands.append(
                CandidatePaper(
                    paper_id=pid,
                    title=f"School{school}Method{k}: Improving Reasoning Branch {school}",
                    abstract=f"We propose School{school}Method{k} to optimize branch{school} stability.",
                    year=2025 if k < 20 else 2026,
                    citation_count=300 - k * 10 if k < 20 else 0,
                    influential_citations=20 if k == 0 else 1,
                    recent_citations=250 - k * 8 if k < 20 else 5,
                    prior_citations=10,
                    references=["seed_r1", anchor_ref] + ([f"s{school}_p00"] if k > 0 else []),
                )
            )
    # Cross-school bridge citing anchors from school 0 and school 1
    cands.append(
        CandidatePaper(
            paper_id="bridge_01",
            title="HybridBridge: Unifying School0 and School1 RL",
            abstract="We propose HybridBridge combining branch0 and branch1.",
            year=2026,
            citation_count=40,
            references=["seed_r1", "school_anchor_0", "school_anchor_1", "s0_p00", "s1_p00"],
        )
    )

    selected, cit_edges, meta = select_milestone_core(cands, target_papers=15, seed_ids={"seed_r1"})
    sel_ids = {c.paper_id for c in selected}
    assert len(selected) == 15
    assert "seed_r1" in sel_ids
    assert "survey_01" not in sel_ids  # pure survey penalized out
    assert len(meta["reading_path"]) == 5
    assert len(cit_edges) >= 10

    # End-to-end offline grow_atlas writing SQLite
    db_path = tmp_path / "grown.db"
    res = grow_atlas(
        topic="Reasoning RL",
        out_db=db_path,
        target_papers=15,
        use_llm=False,
        candidates_override=cands,
        seed_ids_override={"seed_r1"},
    )
    assert res["papers"] == 15
    assert res["edges"] >= 10


def test_pull_hf_subset_from_local_mirror(tmp_path):
    db_path = tmp_path / "hf_slice.db"
    res = pull_hf_subset(
        query="GRPO",
        out_db=db_path,
        local_source=REASONING_ATLAS,
        max_papers=10,
    )
    assert res["papers"] >= 4
    assert res["edges"] >= 2


def test_prior_art_radar_frontier_gaps_and_paper_pack_on_2026_reasoning_atlas(tmp_path):
    db_path = tmp_path / "reasoning.db"
    build_from_sources(inputs=[str(REASONING_ATLAS)], pdf_dirs=[], out_db=db_path, use_llm=False, max_pairs=0)

    conn = connect(db_path, readonly=True)
    try:
        slots = parse_idea_claims(
            "Use sequence-level importance ratios in GRPO to stabilize MoE RL training under fixed compute budget"
        )
        assert slots["mechanism"]
        assert slots["bottleneck"] or slots["target_object"]

        # Direct collision check against GSPO
        radar = prior_art_radar(
            conn,
            idea="Replace token-level clipping in GRPO with sequence-level importance ratios to fix MoE routing instability",
        )
        assert radar["matches"]
        assert radar["matches"][0]["paper_id"] == "zheng_2025_gspo"
        assert radar["matches"][0]["tier"] in {"direct_collision", "close_competitor"}
        assert radar["must_cite_baselines"]
        assert any(b["paper_id"] == "shao_2024_grpo" for b in radar["must_cite_baselines"])

        # Technical-debt Frontier Gaps
        gaps = frontier_gaps(conn, max_gaps=6)
        assert gaps["counts"]["open_bottlenecks"] >= 3
        assert any(g["transfer_candidates"] for g in gaps["gaps"])
        first_with_transfer = next(g for g in gaps["gaps"] if g["transfer_candidates"])
        assert "falsification_experiment" in first_with_transfer["transfer_candidates"][0]

        # Publication-ready Paper Pack
        pack = export_paper_pack(conn, topic="Reasoning RL")
        assert r"\begin{table*}" in pack["latex_table"]
        assert r"\subsection{Related Work: Reasoning RL}" in pack["related_work_tex"]
        assert "@article{" in pack["bibtex"] or "@inproceedings{" in pack["bibtex"]
        assert pack["mermaid"].startswith("flowchart LR")

        # Landscape + 5-paper reading path
        land = atlas_landscape(conn, topic="Reasoning RL")
        assert land["counts"]["papers"] == 9
        assert len(land["reading_path_5"]) == 5
    finally:
        conn.close()


def test_composite_mcp_tools_prompts_and_research_case_reuse(tmp_path):
    db_path = tmp_path / "reasoning.db"
    build_from_sources(inputs=[str(REASONING_ATLAS)], pdf_dirs=[], out_db=db_path, use_llm=False, max_pairs=0)

    mcp = InternAtlasMCPServer(db_path=db_path)
    mcp._cases = ResearchCaseStore(tmp_path / "cases")
    try:
        # 1. Verify prompts/list and prompts/get
        reqs = "\n".join(
            json.dumps(m)
            for m in [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "prompts/list", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "prompts/get", "params": {"name": "challenge_idea", "arguments": {"idea": "GRPO for MoE"}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "atlas_idea_radar", "arguments": {"idea": "Remove GRPO length bias to reduce token bloat"}}},
            ]
        ) + "\n"
        out = io.StringIO()
        assert mcp.serve_stdio(stdin=io.StringIO(reqs), stdout=out) == 0
        resps = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        assert "prompts" in resps[0]["result"]["capabilities"]
        assert len(resps[1]["result"]["prompts"]) == 3
        assert "atlas_idea_radar" in resps[2]["result"]["messages"][0]["content"]["text"]
        radar_out = json.loads(resps[3]["result"]["content"][0]["text"])
        assert radar_out["case_id"].startswith("C")
        assert radar_out["matches"][0]["paper_id"] == "liu_2025_drgrpo"
    finally:
        mcp.close()


def test_fastapi_research_endpoints_frontier_atlases_and_cli_setup(tmp_path):
    db_path = tmp_path / "reasoning.db"
    build_from_sources(inputs=[str(REASONING_ATLAS)], pdf_dirs=[], out_db=db_path, use_llm=False, max_pairs=0)

    with TestClient(create_app(db_path)) as client:
        # 1. All 3 curated 2025-2026 frontier atlases load cleanly
        atlases = client.get("/api/v1/atlases").json()
        atlas_files = {a["file"] for a in atlases}
        assert {"reasoning_rl", "agentic_coding", "world_models"} <= atlas_files

        wm = client.get("/api/v1/atlases/world_models")
        assert wm.status_code == 200
        assert wm.json()["counts"]["papers"] >= 6

        # 2. Research endpoints work on local DB AND posted Hosted subgraphs
        radar = client.post("/api/v1/research/radar", json={"idea": "Prevent entropy collapse in GRPO with Clip-Higher"})
        assert radar.status_code == 200
        assert radar.json()["matches"][0]["paper_id"] == "yu_2025_dapo"

        gaps = client.post("/api/v1/research/gaps", json={"max_gaps": 5})
        assert gaps.status_code == 200
        assert gaps.json()["gaps"]

        pack = client.post("/api/v1/research/pack", json={"topic": "Reasoning RL"})
        assert pack.status_code == 200
        assert "flowchart LR" in pack.json()["mermaid"]

        # 3. UI exposes new interactive Research Canvas controls
        html = client.get("/").text
        for marker in (
            'data-frontier-atlas="reasoning_rl"',
            'id="mergeUpBtn"',
            'id="mergeDownBtn"',
            'id="toggleComparesBtn"',
            'id="toggleGapsBtn"',
            'id="toggleRadarBtn"',
            'id="downloadLatexBtn"',
            'id="downloadHtmlReportBtn"',
        ):
            assert marker in html

    # 4. CLI `pack` & `setup --target-dir`
    pack_dir = tmp_path / "out_pack"
    assert cli_main(["pack", "--db", str(db_path), "--topic", "Reasoning RL", "--out-dir", str(pack_dir)]) == 0
    for fname in ("matrix.md", "table.tex", "related_work.tex", "refs.bib", "lineage.mmd"):
        assert (pack_dir / fname).is_file()

    skills_dir = tmp_path / "skills_home"
    assert cli_main(["setup", "--target-dir", str(skills_dir)]) == 0
    assert (skills_dir / "intern-atlas" / "SKILL.md").is_file()


def test_redteam_db_nondestructive_write_migration_fts_and_atomic_patch(tmp_path):
    import sqlite3
    from intern_atlas.db import apply_patch_jsonl, search_methods_fts, write_graph
    from intern_atlas.models import MethodMention, PaperRecord, RelationEdge

    # 1. Default write_graph(replace=False) must NOT wipe existing papers
    db_path = tmp_path / "incremental.db"
    p1 = PaperRecord(paper_id="p1", title="First Paper", abstract="Alpha method.", year=2023)
    p2 = PaperRecord(paper_id="p2", title="Second Paper", abstract="Beta method.", year=2024)
    write_graph(db_path, [p1], [])
    stats = write_graph(db_path, [p2], [])
    assert stats["papers"] == 2

    # 2. Legacy v1 DB migration must rebuild methods_fts immediately without write_graph
    v1_db = tmp_path / "legacy_v1.db"
    raw_conn = sqlite3.connect(str(v1_db))
    raw_conn.executescript(
        """
        CREATE TABLE papers (internal_id TEXT PRIMARY KEY, title TEXT, abstract TEXT, year INTEGER, authors_json TEXT, venue TEXT, status TEXT, paper_type TEXT);
        CREATE TABLE methods (method_id TEXT PRIMARY KEY, canonical_name TEXT NOT NULL, description TEXT DEFAULT '', origin_paper_id TEXT);
        CREATE TABLE method_aliases (alias_lower TEXT NOT NULL, method_id TEXT NOT NULL, alias_display TEXT DEFAULT '', PRIMARY KEY (alias_lower, method_id));
        CREATE TABLE paper_methods (paper_id TEXT NOT NULL, method_id TEXT NOT NULL, relationship TEXT DEFAULT 'uses', confidence REAL DEFAULT 1.0, source TEXT DEFAULT 'local', PRIMARY KEY (paper_id, method_id));
        CREATE TABLE citations (source_id TEXT NOT NULL, target_id TEXT NOT NULL, fine_edge_type TEXT, fine_bottleneck TEXT, fine_mechanism TEXT, fine_bottleneck_dimension TEXT, fine_confidence REAL, fine_status TEXT, source_method TEXT, target_method TEXT, method_relation TEXT, contexts_json TEXT DEFAULT '[]', PRIMARY KEY (source_id, target_id));
        CREATE VIRTUAL TABLE methods_fts USING fts5(method_id UNINDEXED, canonical_name, description);
        INSERT INTO papers VALUES ('p1', 'LoRA Paper', 'Low rank adaptation', 2022, '[]', 'ICLR', 'full', 'research');
        INSERT INTO methods VALUES ('m_lora', 'LoRA', 'Low-Rank Adaptation', 'p1');
        INSERT INTO method_aliases VALUES ('lowrankadapt', 'm_lora', 'LowRankAdapt');
        INSERT INTO citations (source_id, target_id, fine_edge_type, fine_bottleneck, fine_mechanism, fine_confidence) VALUES ('p2', 'p1', 'extends', 'old b', 'old m', 0.8);
        PRAGMA user_version = 1;
        """
    )
    raw_conn.commit()
    raw_conn.close()

    migrated = connect(v1_db)
    try:
        hits = search_methods_fts(migrated, "LowRankAdapt")
        assert hits and hits[0]["method_id"] == "m_lora"
    finally:
        migrated.close()

    # 3. Atomic patch rollback when line 2 fails hash check
    patch_file = tmp_path / "bad_patch.jsonl"
    patch_file.write_text(
        json.dumps({"op": "update_edge", "source_id": "p2", "target_id": "p1", "fields": {"bottleneck": "changed"}})
        + "\n"
        + json.dumps({"op": "update_edge", "source_id": "p2", "target_id": "p1", "expected_old_hash": "deadbeef00000000", "fields": {"bottleneck": "never"}})
        + "\n",
        encoding="utf-8",
    )
    try:
        apply_patch_jsonl(v1_db, patch_file)
        assert False, "Expected ValueError on hash mismatch"
    except ValueError:
        pass
    check_conn = connect(v1_db, readonly=True)
    try:
        row = check_conn.execute("SELECT fine_bottleneck FROM citations WHERE source_id='p2' AND target_id='p1'").fetchone()
        assert row["fine_bottleneck"] == "old b"
    finally:
        check_conn.close()


def test_redteam_grow_llm_classifies_real_citations_and_pull_hf_zero_hit_protects_db(tmp_path, monkeypatch):
    import intern_atlas.grow as grow_mod

    class FakeLLM:
        base_url = "http://fake"
        models = ["fake-model"]

        def chat_json(self, messages, **kwargs):
            sys_msg = messages[0]["content"]
            if "classify methodology-evolution" in sys_msg:
                return {
                    "edge_type": "improves",
                    "confidence": 0.92,
                    "bottleneck": "Length bias in GRPO causes verbose wrong chains.",
                    "mechanism": "Removes length normalization term from advantage.",
                    "tradeoff": "Retains token-level ratio variance on MoE.",
                    "dimension": "token_efficiency",
                    "direction": "forward",
                }
            return {
                "abstract": "Fake abstract",
                "contribution": "Fake contrib",
                "bottlenecks": ["Length bias"],
                "methods": [{"name": "DrGRPO", "relationship": "introduces", "description": "Unbiased GRPO"}],
            }

        def close(self):
            pass

    monkeypatch.setattr(grow_mod, "llm_configured", lambda: True)
    monkeypatch.setattr(grow_mod, "LLMClient", FakeLLM)

    cands = [
        CandidatePaper(paper_id="p_old", title="GRPO Base", abstract="Group relative RL.", year=2024, is_seed=True),
        CandidatePaper(paper_id="p_new", title="DrGRPO Fix", abstract="Removes GRPO bias.", year=2025, references=["p_old"]),
    ]
    db_path = tmp_path / "llm_grow.db"
    res = grow_atlas(topic="GRPO", out_db=db_path, target_papers=10, use_llm=True, candidates_override=cands, seed_ids_override={"p_old"})
    assert res["llm_used"] is True
    conn = connect(db_path, readonly=True)
    try:
        row = conn.execute("SELECT fine_edge_type, fine_bottleneck, fine_tradeoff, provenance FROM citations WHERE source_id='p_new' AND target_id='p_old'").fetchone()
        assert row is not None
        assert row["provenance"] == "citation_llm"
        assert "Length bias" in row["fine_bottleneck"]
        assert "MoE" in row["fine_tradeoff"]
    finally:
        conn.close()

    # pull_hf_subset with 0 matched papers must NOT wipe existing db_path!
    try:
        pull_hf_subset(query="zzz_nonexistent_quantum_banana_999", out_db=db_path, local_source=REASONING_ATLAS)
        assert False, "Expected ValueError on 0 matched papers"
    except ValueError:
        pass
    conn2 = connect(db_path, readonly=True)
    try:
        assert conn2.execute("SELECT COUNT(*) FROM papers").fetchone()[0] == 2
    finally:
        conn2.close()


def test_redteam_radar_precision_and_paper_pack_alignment_and_cite_keys():
    from intern_atlas.research import make_cite_key

    papers = [
        {
            "paper_id": "p_storage",
            "title": "FlashStorage: Fast Disk Storage Latency Optimization via Retraining",
            "year": 2024,
            "authors": ["Alice Smith"],
            "abstract": "Improves storage latency by full model retraining and fine-tuning.",
        },
        {
            "paper_id": "p_newer",
            "title": "Newer Method",
            "year": 2025,
            "authors": ["Bob Lee"],
            "abstract": "Addresses memory bandwidth.",
        },
        {
            "paper_id": "p_older",
            "title": "Older Method",
            "year": 2022,
            "authors": ["Carol Wu"],
            "abstract": "Baseline.",
        },
    ]
    # Unsorted edges with distinct dimensions to verify matrix_rows <-> dimension alignment!
    edges = [
        {
            "source_paper_id": "p_newer",
            "target_paper_id": "p_older",
            "edge_type": "improves",
            "bottleneck": "High memory cost",
            "mechanism": "Compressed KV cache",
            "tradeoff": "Small accuracy drop",
            "dimension": "memory_efficiency",
            "confidence": 0.9,
        },
        {
            "source_paper_id": "p_storage",
            "target_paper_id": "p_older",
            "edge_type": "extends",
            "bottleneck": "Disk IO",
            "mechanism": "Async prefetch",
            "tradeoff": "Needs retraining",
            "dimension": "storage_latency",
            "confidence": 0.85,
        },
    ]

    # 1. Word boundary: "rag" must NOT match "storage"
    r_rag = prior_art_radar(idea="rag", papers=papers, edges=edges, slots_override={"mechanism": ["rag"], "scenario": [], "target_object": [], "bottleneck": [], "constraints": []})
    assert not r_rag["matches"]

    # 2. Empty mechanism must NEVER produce direct_collision (even with bottleneck match + conflicting constraint)
    r_empty_mech = prior_art_radar(
        idea="training-free latency",
        papers=papers,
        edges=edges,
        slots_override={"mechanism": [], "scenario": [], "target_object": [], "bottleneck": ["latency"], "constraints": ["training-free"]},
        top_k=0,
    )
    assert r_empty_mech["counts"]["direct_collisions"] == 0
    assert all(m["tier"] != "direct_collision" for m in r_empty_mech["matches"])

    # 3. export_paper_pack must keep each edge's own dimension (no misaligned zip!)
    pack = export_paper_pack(papers=papers, edges=edges, topic="Alignment Test")
    rw = pack["related_work_tex"]
    # p_storage (year 2024) sorts before p_newer (year 2025), while raw edges had p_newer first
    assert r"\paragraph{Storage Latency.}" in rw
    assert r"\paragraph{Memory Efficiency.}" in rw
    idx_storage_hdr = rw.index(r"\paragraph{Storage Latency.}")
    idx_mem_hdr = rw.index(r"\paragraph{Memory Efficiency.}")
    idx_async = rw.index("Async prefetch")
    idx_kv = rw.index("Compressed KV cache")
    assert idx_storage_hdr < idx_async < idx_mem_hdr < idx_kv

    # 4. make_cite_key with 30 collisions must stay strictly alphanumeric (a..z, aa..ad)
    used: set[str] = set()
    keys = [make_cite_key({"title": "Same Title", "year": 2025, "authors": ["Jane Doe"]}, used) for _ in range(31)]
    assert len(set(keys)) == 31
    assert all(k.isalnum() for k in keys)
    assert keys[27].endswith("aa")


def test_redteam_build_pages_fallback_inside_out_dir_and_remote_assets(tmp_path):
    import sys
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import build_pages as bp

    # Remote https URLs containing /assets/ must be ignored by _AssetRefParser
    parser = bp._AssetRefParser()
    parser.feed('<img src="https://cdn.example.com/assets/remote_logo.png"><img src="../assets/logo.png">')
    assert "remote_logo.png" not in parser.assets
    assert "logo.png" in parser.assets

    # Fallback presets residing inside out_dir must survive rmtree and drop partial entries
    out_dir = tmp_path / "dist_test"
    fb_file = out_dir / "data" / "presets.json"
    fb_file.parent.mkdir(parents=True, exist_ok=True)
    fb_file.write_text(
        json.dumps(
            {
                "good query": {"papers": [{"paper_id": "p1", "title": "Good"}], "edges": [], "status": "ok"},
                "bad partial": {"papers": [{"paper_id": "p2", "title": "Bad"}], "edges": [], "status": "partial"},
            }
        ),
        encoding="utf-8",
    )
    summary = bp.build_pages(out_dir, offline=True, fallback_presets=fb_file, strict_presets=True)
    assert summary["presets"] == 1
    saved = json.loads((out_dir / "data" / "presets.json").read_text(encoding="utf-8"))
    assert "good query" in saved and "bad partial" not in saved
