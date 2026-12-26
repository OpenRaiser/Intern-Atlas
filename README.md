<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg"><img src="assets/logo.svg" width="350" alt="Intern Atlas"></picture></p>

<p align="center"><strong>English</strong> · <a href="README.zh-CN.md">简体中文</a></p>

<p align="center">Trace how a research method evolved through the papers that shaped it.</p>

<p align="center"><strong><a href="https://intern-atlas.opendatalab.org.cn/">Browse the atlas ↗</a></strong> &nbsp; / &nbsp; <a href="https://openraiser.github.io/Intern-Atlas/">Web explorer ↗</a> &nbsp; / &nbsp; <a href="https://arxiv.org/abs/2604.28158">Paper</a> &nbsp; / &nbsp; <a href="https://huggingface.co/datasets/OpenRaiser/Intern-Atlas">Dataset</a> &nbsp; / &nbsp; <a href="docs/API_USAGE.md">API docs</a></p>

> **Evidence boundary at a glance** — Know which layer you are querying before citing claims:
>
> | Mode | Papers / Links | How edges are produced | Citation quotes (`contexts`) | Best used for |
> | --- | --- | --- | --- | --- |
> | **Hosted Atlas (`--remote`)** | ~4.2M total nodes (1.03M full papers + external citation stubs), 9.41M typed links | Full-corpus reference parsing + 2-stage LLM classification (70.4% audited edge-type accuracy) + SGT-MCTS | Available on hosted service | Broad literature lineage & neighborhood surveys |
> | **Local LLM build** | Your PDFs / `.bib` / arXiv | Local reference/citation matching + LLM bottleneck/mechanism/trade-off extraction | Grounded when PDF refs match (`llm_grounded`); abstract-only otherwise (`llm_abstract_only`) | Project reading lists & lab corpora |
> | **Local offline (`--no-llm`)** | Your local files | Curated JSON edges (`curated`) or terminology-overlap heuristics (`heuristic`) | Only on curated/patched edges | Zero-cost smoke tests & curated lineage packs |

## Web explorer

Open directly in a browser — no install or API key needed:

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention"><img src="assets/preview-hosted-dag.webp" alt="Time-aligned method lineage DAG on the hosted 4.2M-paper graph" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention">1. Time-Aligned Method Lineage DAG ↗</a></b><br>Follow how papers build on earlier work across years, color-coded by <code>improves</code>, <code>extends</code>, <code>replaces / adapts</code>, and <code>compares</code>.</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention&amp;select_edge=1"><img src="assets/preview-bottleneck-mechanism.webp" alt="Bottleneck to mechanism evidence inspector for a selected link" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention&amp;select_edge=1">2. Bottleneck → Mechanism Inspector ↗</a></b><br>Click any directed link to read the prior limitation alongside the mechanism introduced by the later paper and its confidence score.</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=ConvNeXt+ResNet+VGG&amp;path=1"><img src="assets/preview-path-tracing.webp" alt="Multi-hop shortest evolution path traced from ConvNeXt V2 back to VGG" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=ConvNeXt+ResNet+VGG&amp;path=1">3. Multi-Hop Path Tracing (Shift + Click) ↗</a></b><br>Select a paper and <code>Shift</code>-click another (such as ConvNeXt V2 back to VGG) to isolate the shortest chain and inspect each step.</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=pifold"><img src="assets/preview-paper-neighborhood.webp" alt="Paper-anchored neighborhood around PiFold in protein inverse folding" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=pifold">4. Paper-Anchored Neighborhood (e.g. PiFold) ↗</a></b><br>Search a specific paper or model name to center on the landmark work and map its precursors (GVP, ProteinMPNN) and follow-ups (KW-Design, Bridge-IF).</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=LoRA+QLoRA+DoRA+Adapter&amp;tab=edges"><img src="assets/preview-typed-links.webp" alt="Multi-lineage atlas and typed relationship list with confidence scores" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=LoRA+QLoRA+DoRA+Adapter&amp;tab=edges">5. Multi-Lineage View &amp; Typed Link Browser ↗</a></b><br>Compare parallel research threads on one canvas and switch between <code>Papers</code>, <code>Links</code>, <code>Methods</code>, and <code>Timeline</code>.</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention&amp;export=1"><img src="assets/preview-agent-export.webp" alt="Grounded prompt context preview and JSON, CSV, Markdown, BibTeX export" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention&amp;export=1">6. Grounded Agent Context &amp; Export ↗</a></b><br>Preview prompt context with paper IDs and typed links, copy it for a research agent, or download JSON, CSV, Markdown, and BibTeX (<code>.bib</code>).</sub></p>
    </td>
  </tr>
</table>

## Use in Your AI Agent

<p>
  <img src="assets/icons/claudecode-color.svg" width="18" height="18" alt="Claude Code" /> <b>Claude Code</b> &nbsp;·&nbsp;
  <img src="assets/icons/codex-color.svg" width="18" height="18" alt="Codex" /> <b>Codex</b> &nbsp;·&nbsp;
  <img src="assets/icons/deepseek-color.svg" width="18" height="18" alt="DSH" /> <b>DSH</b> &nbsp;·&nbsp;
  <img src="assets/icons/antigravity-color.svg" width="18" height="18" alt="AGY" /> <b>AGY</b> &nbsp;·&nbsp;
  <img src="assets/icons/workbuddy-color.svg" width="18" height="18" alt="WorkBuddy" /> <b>WorkBuddy</b>
</p>

Just send this prompt to your agent (requires Python `≥ 3.10`, no API key needed for the hosted graph):

> Clone `https://github.com/OpenRaiser/Intern-Atlas`, install it, set up its MCP server (`intern-atlas mcp --remote` for the hosted graph) following the repo instructions, and verify it works.

Or install the lightweight core (`httpx` only — no PyMuPDF or FastAPI needed for `--remote`) and register the MCP server (replace `--remote` with `--db /path/to/outputs/curated.db` for a local SQLite graph):

```bash
git clone --depth 1 https://github.com/OpenRaiser/Intern-Atlas.git
pip install -e ./Intern-Atlas
```

```json
{
  "mcpServers": {
    "intern-atlas": {
      "command": "intern-atlas",
      "args": ["mcp", "--remote"]
    }
  }
}
```

**12 Built-in MCP Tools + 3 MCP Prompts** (plus native `skills/intern-atlas/SKILL.md` installed via `intern-atlas setup --agent all`):
- **4 High-Level Composite Tools** (share persistent `ResearchCase` `case_id@rev` so an agent finishes a full proposal stress-test + Related Work in 2 calls): `atlas_landscape` · `atlas_idea_radar` · `atlas_frontier` · `atlas_related_work`.
- **8 Granular Drill-Down Tools**: `intern_atlas_evidence_context` (defaults to token-frugal `format="compact"`, supports `"full"` and `"prompt"`) · `intern_atlas_search_papers` · `intern_atlas_get_paper` · `intern_atlas_search_methods` · `intern_atlas_evolution_edges` · `intern_atlas_paper_neighborhood` · `intern_atlas_find_path` (`mode="bridge"|"lineage"`) · `intern_atlas_evolution_chain`.

### Live Atlas Growth, Decision Workflows & 2025–2026 Frontier Atlases

Grow a live **"Method Git Log"** for any emerging topic or arXiv/DOI seed in ~30 seconds (OpenAlex + arXiv with zero-LLM `1000 → 40` milestone core selection and a 5-paper reading path), slice HuggingFace datasets locally, or run Prior-Art Radar, Frontier Gaps, and LaTeX/BibTeX/Mermaid Paper Pack export right from the CLI:

```bash
# 1. Grow a live atlas from a seed paper or emerging topic (works with or without an LLM key)
intern-atlas grow --seed 2501.12948 --topic "Reasoning RL GRPO" --out outputs/r1.db --no-llm

# 2. Slice a topic subgraph from HuggingFace OpenRaiser/Intern-Atlas
intern-atlas pull-hf --query "FlashAttention" --out outputs/hf_flash.db

# 3. Stress-test an idea (collision radar + Reviewer-2 must-cite baselines), scan frontier gaps, and export Paper Pack
intern-atlas build --input examples/atlases/reasoning_rl.json --out outputs/reasoning_rl.db --no-llm --max-pairs 0
intern-atlas radar --db outputs/reasoning_rl.db --idea "Remove length bias and use sequence-level importance ratios in GRPO for MoE reasoning"
intern-atlas gaps --db outputs/reasoning_rl.db
intern-atlas pack --db outputs/reasoning_rl.db --topic "Reasoning RL" --out-dir outputs/paper_pack

# 4. Install native Agent Skill for Claude Code, Codex, and Antigravity
intern-atlas setup --agent all
```

Built-in 2025–2026 Frontier Atlases (1-click loadable in the Web Canvas under **2026 Reasoning RL / Agentic Coding / World Models**):
- [examples/atlases/reasoning_rl.json](examples/atlases/reasoning_rl.json) (`CoT → PRM / s1` vs `GRPO → DeepSeek-R1 → Dr. GRPO / DAPO / GSPO → ProRL`)
- [examples/atlases/agentic_coding.json](examples/atlases/agentic_coding.json) (`ReAct → SWE-agent / CodeAct / Agentless / OpenHands / SWE-smith → R2E-Gym`)
- [examples/atlases/world_models.json](examples/atlases/world_models.json) (`DiT → GameNGen / Genie / Wan2.1 → Matrix-Game 2.0 → DreamZero`)

**Example Prompts**:
- **Trace method lineage & draft grounded Related Work**: *"Trace how `FlashAttention` evolved from `Transformer`, listing each hop's paper ID, prior bottleneck, new mechanism, trade-off, confidence, and provenance, then draft a Related Work paragraph citing only verified IDs with BibTeX."*
- **Anchor neighborhood survey & open-bottleneck audit**: *"Expand the paper neighborhood around `PiFold` in protein inverse folding, compare its precursors (GVP, ProteinMPNN) against follow-up works by bottleneck and mechanism, and highlight two bottlenecks that have no recorded resolution within this retrieved evidence pack (marking unverified inferences clearly)."*

## Quick start

**Install.** Use Python 3.10 or later. Install the minimal core (`intern-atlas`) for CLI/MCP, add `[server]` for the local Web workspace, `[pdf]` for PDF ingestion, or `[all]` for everything:

```bash
git clone https://github.com/OpenRaiser/Intern-Atlas.git
cd Intern-Atlas
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[all]"
```

<details>
<summary>Install on Windows with PowerShell</summary>

```powershell
git clone https://github.com/OpenRaiser/Intern-Atlas.git
cd Intern-Atlas
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[all]"
```

From the repository root in this PowerShell session, replace the CLI executable `intern-atlas` with `.\.venv\Scripts\intern-atlas.exe`.

</details>

**Build the graph.** The [sample file](examples/curated_lineage.json) lists 23 papers, their methods and the links between them. Use a fresh `outputs/curated.db` for this example.

```bash
intern-atlas build --input examples/curated_lineage.json --out outputs/curated.db --json outputs/curated.json --no-llm --max-pairs 0
```

`--no-llm` skips model calls, so you don’t need an API key. `--max-pairs 0` tells the builder to use only the links in the file.

> **Expected result**　23 papers · 25 method entries · 26 links.

**Start the workspace.**

```bash
intern-atlas serve --db outputs/curated.db --host 127.0.0.1 --port 8000
```

Keep the server running and open [the local workspace](http://127.0.0.1:8000/). Click the search box and pick **Vision backbones**. Select **ConvNeXt V2**, then hold `Shift` and click **VGG** to trace the path through ConvNeXt and ResNet.

Click a link to read the sample’s notes on the problem and how the later paper addressed it. You can copy the context or download JSON, CSV, Markdown and BibTeX under **Export**.

<details>
<summary>Try the rules on three abstracts</summary>

<p align="center"><a href="examples/papers.txt"><picture><source media="(max-width: 600px)" srcset="assets/sample-index-mobile.webp"><img src="assets/sample-index.webp" width="800" alt="Sample abstracts: Attention Is All You Need (2017), LoRA (2021), and FlashAttention (2022)."></picture></a></p>

```bash
intern-atlas build --input examples/papers.txt --out outputs/smoke.db --json outputs/smoke.json --no-llm
```

With a new `outputs/smoke.db`, you get 3 papers, 4 method entries and 1 candidate link. The rules also pick up `Memory-Efficient Exact Attention`, a phrase in the FlashAttention title.

In `outputs/smoke.json`, *FlashAttention* points to *Attention Is All You Need*. The papers share the method name `Transformer`, so the rule labels the link `extends` (score 0.61). The bottleneck and mechanism fields contain fixed text.

</details>

<details>
<summary>Preview the local workspace with the three-abstract sample</summary>

![Local evidence workspace after searching the three-abstract sample for FlashAttention](assets/local-workspace.webp)

</details>

## Build from your own papers

Set the API base URL, key and model in the terminal that will run the builder. The client appends `/chat/completions` to the base URL (legacy `S4S_LLM_*` and `OPENAI_*` variables also remain supported). In Bash:

```bash
export INTERN_ATLAS_LLM_BASE_URL="https://your-openai-compatible-host/v1"
export INTERN_ATLAS_LLM_API_KEY="YOUR_API_KEY"
export INTERN_ATLAS_LLM_MODELS="gpt-4o-mini"
```

<details>
<summary>Set the same variables in PowerShell</summary>

```powershell
$env:INTERN_ATLAS_LLM_BASE_URL = "https://your-openai-compatible-host/v1"
$env:INTERN_ATLAS_LLM_API_KEY = "YOUR_API_KEY"
$env:INTERN_ATLAS_LLM_MODELS = "gpt-4o-mini"
```

The multiline CLI and curl examples below use Bash syntax. In PowerShell, enter CLI arguments on one line.

</details>

Keep API keys, `.env` files, generated databases and PDF corpora out of version control.

The builder extracts paper metadata (including publication year, authors, venue, and tail PDF References), prioritizes citation-grounded pairs with per-paper round-robin fairness up to `max_pairs` (default 120), and classifies each pair with retry backoff. Every edge records its `provenance` (`curated`, `llm_grounded`, `llm_abstract_only`, `heuristic`, or `patch`) plus any newly introduced `tradeoff`. [Builder](src/intern_atlas/builder.py) · [CLI defaults](src/intern_atlas/cli.py)

For fallback models, set `INTERN_ATLAS_LLM_MODELS` to a comma-separated list such as `model-a,model-b,model-c`.

**From a folder of PDFs.** This example reads up to eight pages per paper and makes up to six model requests at a time. On later runs, the builder reuses saved responses for matching papers and pairs.

```bash
intern-atlas build \
  --pdf-dir ./papers \
  --out outputs/local_graph.db \
  --json outputs/local_graph.json \
  --max-pdf-pages 8 \
  --concurrency 6 \
  --cache-dir outputs/cache
```

**From BibTeX, arXiv IDs, or text files.**

```bash
intern-atlas build \
  --input refs.bib \
  --arxiv 1706.03762 --arxiv 2205.14135 \
  --out outputs/local_graph.db \
  --json outputs/local_graph.json
```

| Input | Expected layout |
| --- | --- |
| PDF | A directory of papers passed to `--pdf-dir` |
| BibTeX (`.bib`) | `@inproceedings` or `@article` entries passed to `--input` |
| arXiv (`--arxiv`) | One or more arXiv IDs or URLs fetched from the arXiv Atom API |
| TXT | Repeated `Title:`, `Year:` and `Abstract:` blocks |
| JSON | Paper records with optional per-paper `methods` and top-level `edges` |
| JSONL | One paper record per line with optional `methods` |
| CSV | At least `title` and `abstract` columns |

Use a fresh `--out` path for a clean build. Pass `--cache-dir` to reuse saved model responses across runs, and `--json` to write a JSON copy alongside the database. [Local graph builder guide](docs/LOCAL_GRAPH_BUILDER.md)

<details>
<summary><strong>Inside the SQLite graph</strong></summary>

| Table | What you can trace |
| --- | --- |
| `papers` / `papers_fts` | Source papers, metadata and full-text search index |
| `methods` / `methods_fts` | Normalized method names and method lookup index |
| `method_aliases` | Normalized lookup keys and display names from local method mentions |
| `paper_methods` | Which papers introduce, use, extend or compare a method |
| `citations` | Typed links between papers (`extends`, `improves`, `replaces`, `adapts`, `combines`, `uses_component`, `compares`) |

</details>

## Retrieve evidence locally


Leave the sample server running. In a second Bash terminal, query the same database:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/evidence/context" \
  -H "Content-Type: application/json" \
  -d '{"query":"FlashAttention","mode":"balanced"}'
```

The query returns five papers in `papers` and five links in `method_edges`. The link from *FlashAttention* to *Attention Is All You Need* carries the label `improves` from the sample file. `suggested_prompt_context` gives a text summary of the results. On your own corpus, add filters such as `year_from` or limits such as `max_papers` to the request.

To switch to a database you built from your own papers, stop the sample server with Ctrl+C in its original terminal. Then run:

```bash
intern-atlas serve --db outputs/local_graph.db --host 127.0.0.1 --port 8000
```

[Browser workspace](http://127.0.0.1:8000/) · [Interactive API docs](http://127.0.0.1:8000/api/docs) · [Health](http://127.0.0.1:8000/api/health) · [Graph statistics](http://127.0.0.1:8000/api/stats)

<details>
<summary><strong>Paper search, method search and agent integration</strong></summary>

```bash
curl "http://127.0.0.1:8000/api/papers/search?q=attention"
curl "http://127.0.0.1:8000/api/methods?q=Transformer"
curl -X POST "http://127.0.0.1:8000/api/assist/context" \
  -H "Content-Type: application/json" \
  -d '{"query":"efficient attention","max_nodes":80}'
```

Use the versioned endpoints when connecting an LLM or research agent.

| Request | Purpose |
| --- | --- |
| `GET /api/v1/health` | Check the local API and whether the full-text index is present |
| `POST /api/v1/evidence/context` | Assemble evidence for a research query |
| `GET /api/v1/methods/search` | Look up a method name |
| `GET /api/v1/evolution/edges` | Find relationships between papers |
| `GET /api/v1/papers/{paper_id}/neighborhood` | Inspect incoming and outgoing links around one paper |
| `GET /api/v1/papers/{paper_id}/ancestry` | Follow outgoing links to earlier papers |
| `GET /api/v1/papers/{paper_id}/branch` | Follow incoming links to later papers |
| `GET /api/v1/path` | Find the shortest path between two papers |
| `GET /api/v1/llm/tools` | Inspect the machine-readable tool manifest |

Retrieval controls include mode, year range, edge type, method, graph depth and limits on papers and edges. [LLM tool integration guide](docs/LLM_TOOL_INTEGRATION.md)

</details>

### Query the graph with MCP

The MCP server communicates over standard input and output. If your client uses `mcpServers`, set the database path in this example to the absolute path of `outputs/curated.db`.

```json
{
  "mcpServers": {
    "intern-atlas": {
      "command": "intern-atlas",
      "args": ["mcp", "--db", "/path/to/outputs/curated.db"]
    }
  }
}
```

If your client can’t find `intern-atlas`, set `command` to the executable’s full path. Use `tools/list` to see the six tools. To query the hosted graph, set `args` to `["mcp", "--remote"]`.

## Query the hosted graph

After installation, the CLI targets the public service by default. Run these commands directly to search the hosted graph and retrieve an evolution chain.

```bash
intern-atlas remote health
intern-atlas remote search "FlashAttention" --include-subgraph
intern-atlas remote chain "attention" --max-chains 5
```

<details>
<summary><strong>Evidence retrieval, idea generation and evaluation</strong></summary>

```bash
intern-atlas remote evidence "efficient long-context attention"

intern-atlas remote context "efficient long-context attention"

intern-atlas remote methods "Transformer"

intern-atlas remote edges --method attention --limit 20

intern-atlas remote ideas "long-context efficient attention" --use-llm

intern-atlas remote eval \
  "Use FlashAttention and LoRA for parameter-efficient vision transformer tuning."
```

```bash
intern-atlas remote query "efficient attention" --max-nodes 80
```

</details>

<details>
<summary><strong>Use your own deployment or connect through the browser</strong></summary>

To use a different deployment, set its URL. Set the API key only if that deployment requires authentication.

```bash
export INTERN_ATLAS_REMOTE_BASE_URL="https://your-host.example.com/api"
export INTERN_ATLAS_API_KEY="YOUR_ATLAS_API_KEY"
```

To override the endpoint once, pass `--base-url` after the remote subcommand, for example `intern-atlas remote health --base-url https://your-host.example.com/api`. If the public demo returns an upstream error, point the client at your own deployment.

In the local workspace, switch the source to **Hosted** in the header, then open **Filters** to enter the base URL and optional key. The workspace sends requests through the local FastAPI proxy. To use that proxy directly, run the local server and call:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/remote/evidence/context" \
  -H "Content-Type: application/json" \
  -d '{"query":"efficient attention","mode":"deep","base_url":"https://intern-atlas.opendatalab.org.cn/"}'
```

</details>

[Hosted API reference](https://jcnc4nyy2d5p.feishu.cn/wiki/EL1sw9XqAizaCYkGoxpcPAoNnKc) · [Endpoint guide and Python examples](docs/API_USAGE.md)

<p align="center"><img src="assets/paper-bridge.webp" width="440" alt="An ant crosses a folded blue paper bridge between two loose pages."></p>

## How the research graph works

<p align="center"><a href="https://arxiv.org/abs/1512.03385"><img src="assets/resnet-excerpt.svg" width="680" alt="The ResNet abstract opens with “Deeper neural networks are more difficult to train.”"></a></p>

### Which graph are you inspecting?

| Object | Where a link comes from | How to interpret it |
| --- | --- | --- |
| Local `--no-llm` output | A rule compares pairs of supplied papers | Inspect the two inputs and the score. A row in `citations` can exist without a parsed bibliographic citation. |
| Local model-assisted output | A model classifies shortlisted pairs from paper summaries, with per-pair heuristic fallback on errors | Inspect the descriptions against your papers. The local writer initializes `contexts_json` as an empty list. |
| Research graph in the paper | References resolved from the corpus, classified using the citing text and enriched with evidence | Use the source passage to assess whether the reported relation and its direction are justified. |

[Local pair classifier](src/intern_atlas/builder.py) · [SQLite writer & schema migrations](src/intern_atlas/db.py) · [Research pipeline](https://arxiv.org/html/2604.28158v2#S3.SS2)

You can reproduce the difference between **shortest-hop bridge search** (`mode=bridge`, which skips intermediate milestones like ResNeXt when a direct citation shortcut exists) and **mechanism-covering lineage recovery** (`mode=lineage`), or apply auditable JSONL community corrections:

```bash
intern-atlas build --input examples/benchmark_lineages.json --out outputs/bench.db --no-llm --max-pairs 0
intern-atlas eval-lineage --db outputs/bench.db --benchmark examples/benchmark_lineages.json --mode both
intern-atlas patch --db outputs/curated.db --patch examples/sample_patch.jsonl
```

### From a citation to a traversable edge

When a paper cites an older architecture as a baseline, Intern Atlas labels the citation `compares`. When the authors build on that architecture, the citation may lead to an earlier method in its lineage.

1. **Resolve the entities.** Alias resolution maps different names for a method to one canonical node. A citation to a work outside the corpus can terminate at a stub. The authors report 1,030,314 papers, 8,155 canonical methods and 9,410,201 typed edges in the research graph. [Graph construction](https://arxiv.org/html/2604.28158v2#S3.SS2)
2. **Classify the citation.** The first model pass reads the citing text and references. Lineage search follows four labels: `extends`, `improves`, `replaces` and `adapts`. The remaining labels record component reuse, comparisons and background. [Edge definitions](https://arxiv.org/html/2604.28158v2#A1.T5)
3. **Attach the evidence.** For each non-background candidate, a second pass extracts the bottleneck, mechanism and trade-off, along with a confidence score. A validator checks the quoted spans against the citing text. In the authors’ audit, the production model assigned the correct edge type in **70.4%** of cases. [Extraction protocol](https://arxiv.org/html/2604.28158v2#A1.SS3) · [Limitations](https://arxiv.org/html/2604.28158v2#A6)

**Component reuse.** If method B uses module A, the method graph stores A → B as `component_of`. Citations labeled `compares` remain available for retrieval. [Projection rules, Table 6](https://arxiv.org/html/2604.28158v2#A1.T6)

### How a branch gets selected

At a method with several eligible neighbors, SGT-MCTS balances promising routes with less visited ones. It adds a graph-specific term to the usual UCT score:

`selection score = UCT + 0.5 × edge confidence × temporal coherence`

For example, take two hypothetical edges with confidence 0.8 and the same UCT score. A two-year gap contributes **0.40** to selection. A five-year gap contributes **0.32**. The preference can change which branch gets explored first. Because the time prior was calibrated on post-2015 AI work, a field with longer research cycles could warrant different weights. [Selection rule](https://arxiv.org/html/2604.28158v2#S3.SS3.SSS1) · [Parameters](https://arxiv.org/html/2604.28158v2#A2)

<p align="center"><img src="assets/branch-choice.png" width="620" alt="With equal confidence and UCT scores, a two-year gap adds 0.40 and a five-year gap adds 0.32."></p>

SGT-MCTS runs 200 iterations per seed in each direction. It joins backward and forward paths and ranks them by length, mean edge confidence and visit count. To explore another route at a fork, it masks edges already covered and searches again with half the budget. [Search procedure](https://arxiv.org/html/2604.28158v2#A2)

### Case study: from ConvNeXt V2 to VGG

**Start from ConvNeXt V2. Can you trace it back to VGG?** Three searches start from the same method. Beam search reaches ResNet via Highway Networks and recovers ResNeXt, ConvNeXt and ConvNeXt V2. Its path omits VGG. Random walk finds ResNet and misses ResNeXt. SGT-MCTS recovers all five reference methods in order. [ConvNet case study, Table 8](https://arxiv.org/html/2604.28158v2#A5.T8)

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/search-scorecard.png"><img src="assets/search-scorecard.webp" width="460" alt="Reference methods recovered in the ConvNeXt V2 case: SGT-MCTS five of five, beam search four, random walk three. Extra results are omitted."></picture></p>

Each blue mark is a match to one of the five reference methods. The SGT-MCTS path also includes Caffe before VGG and a downstream recognition paper after ConvNeXt V2.

### What the benchmark measures

The benchmark contains 133 reference chains from 30 surveys. An LLM extracted candidate chains, and domain researchers checked method names, relations and their direction against the surveys. [Benchmark construction](https://arxiv.org/html/2604.28158v2#A4.SS1)

**Graph coverage.** Intern Atlas matched 91.0% of reference nodes. For 89.7% of reference relations, the authors found a directed path between the two endpoints. That path can pass through intermediate methods. [Graph quality](https://arxiv.org/html/2604.28158v2#S4.SS1)

**Lineage search.** Edge recall counts adjacent steps recovered from a reference chain. SGT-MCTS scored 79.0 and Beam@10 scored 23.2, a difference of **55.8 points**. [All configurations, Table 1](https://arxiv.org/html/2604.28158v2#S4.T1)

| Search | Node recall (NR) | Edge recall (ER) | Chain alignment score (CAS) |
| --- | ---: | ---: | ---: |
| Beam, width 10 | 44.9 | 23.2 | 44.9 |
| SGT-MCTS | 84.8 | 79.0 | 84.8 |

### What a research agent can do with the evidence

**Idea evaluation.** The evaluator scores novelty, feasibility, significance, validity and clarity. On 100 idea profiles rated by 10 AI PhD researchers, the Spearman correlation with expert overall ratings was **0.81** for Intern Atlas and **0.58** for the LLM-only judge. [Idea evaluation](https://arxiv.org/html/2604.28158v2#S4.SS2)

**Idea generation.** The generator can propose a way to address an open bottleneck or revisit a recurring trade-off. Each proposal identifies a graph edge, quotes its stored bottleneck and explains why the problem remains open. If the quote fails an exact match, the pipeline builds a fallback proposal from the stored evidence. [Generation procedure](https://arxiv.org/html/2604.28158v2#S3.SS3.SSS3)

Across 100 questions, the authors kept the generation pipeline fixed and varied its source material. Their idea evaluator gave Intern Atlas a mean overall score of **7.20**, followed by Semantic Scholar (6.18), BM25 retrieval (6.15), OpenAlex (6.03) and generation without external knowledge (5.78). [Experiment and Table 3](https://arxiv.org/html/2604.28158v2#S4.T3)

In the separate blind expert comparison, the authors report an **81% overall win rate** against BM25. Experts could choose either anonymized proposal or declare a tie. [Figure 5b](https://arxiv.org/html/2604.28158v2#S4.F5) · [Expert protocol](https://arxiv.org/html/2604.28158v2#A4.SS4)

To explore a lineage, try the [hosted chain and evidence queries](#query-the-hosted-graph).

## Citation

```bibtex
@inproceedings{wu2026internatlas,
  title={Intern-Atlas: A Methodological Evolution Graph as Research Infrastructure for {AI} Scientists},
  author={Yujun Wu and Dongxu Zhang and Xinchen Li and Yiling Duan and Jinhang Xu and Yumou Liu and Jiabao Pan and Qiyuan Zhu and Xuanhe Zhou and Jingxuan Wei and Siyuan Li and Jintao Chen and Conghui He and Cheng Tan},
  booktitle={The Fortieth Annual Conference on Neural Information Processing Systems},
  year={2026},
  url={https://openreview.net/forum?id=PBFQonL9J2}
}
```

## License

The toolkit is distributed under the [MIT License](LICENSE).

<p align="right"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/one-more-paper.webp"><img src="assets/paper-ant-walk.webp" width="390" alt="An ant carries a note across the margin."></picture></p>
