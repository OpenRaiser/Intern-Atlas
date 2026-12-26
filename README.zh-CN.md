<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg"><img src="assets/logo.svg" width="350" alt="Intern Atlas"></picture></p>

<p align="center"><a href="README.md">English</a> · <strong>简体中文</strong></p>

<p align="center">从一个研究方法出发，沿着论文追溯它的演变。</p>

<p align="center"><strong><a href="https://intern-atlas.opendatalab.org.cn/">浏览图谱 ↗</a></strong> &nbsp; / &nbsp; <a href="https://openraiser.github.io/Intern-Atlas/">网页看板 ↗</a> &nbsp; / &nbsp; <a href="https://arxiv.org/abs/2604.28158">论文</a> &nbsp; / &nbsp; <a href="https://huggingface.co/datasets/OpenRaiser/Intern-Atlas">数据集</a> &nbsp; / &nbsp; <a href="docs/API_USAGE.md">API 文档</a></p>

> **证据边界速览** — 在引用任何演进结论前，请先确认当前查询所在的数据层：
>
> | 使用模式 | 规模口径 | 关系生成方式 | 原文引句 (`contexts`) | 适用场景 |
> | --- | --- | --- | --- | --- |
> | **在线托管图谱 (`--remote`)** | 约 420 万总节点（103 万全文论文 + 外部引用占位节点），941 万带类型边 | 全库引文解析 + 两阶段模型分类（抽查边类型准确率 70.4%）+ SGT-MCTS | 托管端可用 | 广域文献谱系追溯与代表作邻域调研 |
> | **本地 LLM 建图** | 你自己的 PDF / `.bib` / arXiv 集合 | 本地尾页参考文献与正文引句锚定 + LLM 抽取瓶颈/机制/代价 | 命中参考文献时附原句（`llm_grounded`）；否则标为 `llm_abstract_only` | 课题组文献库与专题综述整理 |
> | **本地离线 (`--no-llm`)** | 本地文件 | 人工精标边（`curated`）或词面共现启发式（`heuristic`） | 仅精标/补丁边提供 | 零密钥快速验证与精标谱系探索 |

## 网页看板预览

浏览器直接打开即可使用，无需安装或配置密钥：

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention"><img src="assets/preview-hosted-dag.webp" alt="直连 420 万公共论文库的按年份方法演化图" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention">1. 按年份分列的方法谱系图 ↗</a></b><br>沿时间轴追踪论文之间的承继脉络，按 <code>improves</code>、<code>extends</code>、<code>replaces / adapts</code> 与 <code>compares</code> 四类关系着色区分。</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention&amp;select_edge=1"><img src="assets/preview-bottleneck-mechanism.webp" alt="点击连线查看前序瓶颈与新机制对照" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention&amp;select_edge=1">2. 瓶颈 → 机制证据对照 ↗</a></b><br>点击任意有向连线，并排阅读前序方法的局限（Prior bottleneck）、后继论文提出的具体机制（New mechanism）及置信度。</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=ConvNeXt+ResNet+VGG&amp;path=1"><img src="assets/preview-path-tracing.webp" alt="按住 Shift 点击两端追踪从 ConvNeXt V2 到 VGG 的多跳最短路径" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=ConvNeXt+ResNet+VGG&amp;path=1">3. 多跳最短路径追踪（Shift + 点击）↗</a></b><br>选中起点后按住 <code>Shift</code> 点击终点（如从 ConvNeXt V2 回溯 VGG），自动高亮最短演化链并逐跳列出每一步的改进要点。</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=pifold"><img src="assets/preview-paper-neighborhood.webp" alt="搜索具体论文名 PiFold 自动锚定代表作并展开上下游邻域" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=pifold">4. 代表作锚定邻域探索（示例：PiFold）↗</a></b><br>输入具体模型或论文名，自动定位代表作并展开上游先驱（GVP、ProteinMPNN）与下游演进（KW-Design、Bridge-IF、ProtInvTree）。</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=LoRA+QLoRA+DoRA+Adapter&amp;tab=edges"><img src="assets/preview-typed-links.webp" alt="多脉络同屏对照与右侧带类型关系列表" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=LoRA+QLoRA+DoRA+Adapter&amp;tab=edges">5. 多脉络同屏与有向关系筛选 ↗</a></b><br>在同一画布对照并行研究分支，右侧切换 <code>Papers</code>、<code>Links</code>、<code>Methods</code> 与 <code>Timeline</code> 按关系或方法名检索高亮。</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention&amp;export=1"><img src="assets/preview-agent-export.webp" alt="研究智能体上下文预览与 JSON、CSV、Markdown、BibTeX 导出" /></a>
      <p align="center"><sub><b><a href="https://openraiser.github.io/Intern-Atlas/?q=FlashAttention&amp;export=1">6. 智能体证据上下文与多格式导出 ↗</a></b><br>自动生成带论文 ID 与演化边的 Prompt 上下文（含字符与 Token 估算），支持一键复制或导出 JSON、CSV、Markdown 与 BibTeX（<code>.bib</code>）。</sub></p>
    </td>
  </tr>
</table>

## 在你的 AI 助手中使用

<p>
  <img src="assets/icons/claudecode-color.svg" width="18" height="18" alt="Claude Code" /> <b>Claude Code</b> &nbsp;·&nbsp;
  <img src="assets/icons/codex-color.svg" width="18" height="18" alt="Codex" /> <b>Codex</b> &nbsp;·&nbsp;
  <img src="assets/icons/deepseek-color.svg" width="18" height="18" alt="DSH" /> <b>DSH</b> &nbsp;·&nbsp;
  <img src="assets/icons/antigravity-color.svg" width="18" height="18" alt="AGY" /> <b>AGY</b> &nbsp;·&nbsp;
  <img src="assets/icons/workbuddy-color.svg" width="18" height="18" alt="WorkBuddy" /> <b>WorkBuddy</b>
</p>

直接把下面这句话发给你的 Agent 即可自动接入（需 Python `≥ 3.10`，直连在线图谱免 API Key）：

> 帮我把 `https://github.com/OpenRaiser/Intern-Atlas` 克隆到本地安装好，并按仓库说明配好 MCP 服务（默认 `intern-atlas mcp --remote` 直连在线图谱），测通后告诉我。

也可以安装轻量核心包（直连 `--remote` 仅需 `httpx`，无需安装 PyMuPDF 或 FastAPI）并配置 MCP（接入本地自建图谱时，把 `--remote` 换为 `--db /path/to/outputs/curated.db`）：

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

**内置 12 个 MCP 工具 + 3 个 MCP Prompts**（附官方科研技能 [skills/intern-atlas/SKILL.md](skills/intern-atlas/SKILL.md)，可运行 `intern-atlas setup --agent all` 一键安装）：
- **4 个高层科研复合工具**（共享持久化 `ResearchCase` `case_id@rev`，Agent 2 轮调用即可打完开题查重 + Related Work）：`atlas_landscape` · `atlas_idea_radar` · `atlas_frontier` · `atlas_related_work`。
- **8 个细粒度下钻工具**：`intern_atlas_evidence_context`（默认省 Token 的 `format="compact"`，可选 `"full"`/`"prompt"`）· `intern_atlas_search_papers` · `intern_atlas_get_paper` · `intern_atlas_search_methods` · `intern_atlas_evolution_edges` · `intern_atlas_paper_neighborhood` · `intern_atlas_find_path`（支持 `mode="bridge"|"lineage"`）· `intern_atlas_evolution_chain`。

### 活图谱实时生长、科研决策工作流与 2025–2026 前沿专题

30 秒内给任意新方向或 arXiv/DOI 种子实时长出“方法的 Git Log”（OpenAlex + arXiv，内置无 LLM `1000 → 40` 里程碑选核与“只读 5 篇”精读路线），或直接运行 Idea 防撞车雷达、技术债开放瓶颈扫描与 LaTeX/BibTeX/Mermaid 论文素材包导出：

```bash
# 1. 从种子论文或前沿主题实时长出方法演化图（无需 LLM Key 即可出骨架，有 Key 自动精读机制）
intern-atlas grow --seed 2501.12948 --topic "Reasoning RL GRPO" --out outputs/r1.db --no-llm

# 2. 从 HuggingFace OpenRaiser/Intern-Atlas 按主题切出本地子库
intern-atlas pull-hf --query "FlashAttention" --out outputs/hf_flash.db

# 3. 对 Idea 做防撞车 + Reviewer-2 必引基线体检、扫描前沿未解瓶颈、一键导出 Related Work 套件
intern-atlas build --input examples/atlases/reasoning_rl.json --out outputs/reasoning_rl.db --no-llm --max-pairs 0
intern-atlas radar --db outputs/reasoning_rl.db --idea "Remove length bias and use sequence-level importance ratios in GRPO for MoE reasoning"
intern-atlas gaps --db outputs/reasoning_rl.db
intern-atlas pack --db outputs/reasoning_rl.db --topic "Reasoning RL" --out-dir outputs/paper_pack

# 4. 为 Claude Code / Codex / Antigravity 一键安装官方 Research Skill
intern-atlas setup --agent all
```

内置 3 个 2025–2026 前沿专题图谱包（Web 画布顶栏支持一键切换，并提供 **Merge Expand 增量展开、Compare 对比矩阵、Frontier Gaps 弧光、Idea 雷达与离线单文件 HTML 汇报导出**）：
- [examples/atlases/reasoning_rl.json](examples/atlases/reasoning_rl.json)（`CoT → PRM / s1` vs `GRPO → DeepSeek-R1 → Dr. GRPO / DAPO / GSPO → ProRL`）
- [examples/atlases/agentic_coding.json](examples/atlases/agentic_coding.json)（`ReAct → SWE-agent / CodeAct / Agentless / mini-SWE-agent / SWE-smith → R2E-Gym`）
- [examples/atlases/world_models.json](examples/atlases/world_models.json)（`DiT → GameNGen / Genie / Wan2.1 → Matrix-Game 2.0 → DreamZero`）

**示例提示词**：
- **追溯方法演进脉络并写有出处的 Related Work**：*「帮我查一下 `FlashAttention` 是如何从 `Transformer` 演进过来的，逐跳列出论文 ID、前序瓶颈（bottleneck）、新机制（mechanism）、新增代价（tradeoff）、置信度与来源标记（provenance），再基于已核实 ID 导出 Related Work 段落和 BibTeX。」*
- **围绕代表作做邻域调研与瓶颈审计**：*「以蛋白质逆折叠代表作 `PiFold` 为锚点展开上下游邻域，对比上游先驱（GVP、ProteinMPNN）与后续改进工作的瓶颈和机制，再列出本次检索证据范围内尚未发现明确解决记录的两个瓶颈（清晰区分证据事实与推断）。」*

## 快速开始

**安装。** 需要 Python 3.10 或更高版本。基础包仅含 `httpx`（满足远程 CLI 与 MCP），本地工作台加装 `[server]`，PDF 解析加装 `[pdf]`，或一次安装 `[all]`：

```bash
git clone https://github.com/OpenRaiser/Intern-Atlas.git
cd Intern-Atlas
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[all]"
```

<details>
<summary>在 Windows 上用 PowerShell 安装</summary>

```powershell
git clone https://github.com/OpenRaiser/Intern-Atlas.git
cd Intern-Atlas
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[all]"
```

在当前 PowerShell 窗口中，从仓库根目录运行后续命令，并将命令开头的 `intern-atlas` 换成 `.\.venv\Scripts\intern-atlas.exe`。

</details>

**建图。** [示例文件](examples/curated_lineage.json)列出了 23 篇论文、各篇提到的方法和论文之间的关系。运行前，请确认 `outputs/curated.db` 还不存在。

```bash
intern-atlas build --input examples/curated_lineage.json --out outputs/curated.db --json outputs/curated.json --no-llm --max-pairs 0
```

`--no-llm` 跳过模型调用，无需 API 密钥。`--max-pairs 0` 表示只导入已有关系，不再推断其他关系。

> **预期结果**　23 篇论文 · 25 条方法记录 · 26 条关系。

**启动工作台。**

```bash
intern-atlas serve --db outputs/curated.db --host 127.0.0.1 --port 8000
```

保持服务运行，打开[本地工作台](http://127.0.0.1:8000/)。点击搜索框并选择 **Vision backbones**，先选中 **ConvNeXt V2**，再按住 `Shift` 点击 **VGG**，高亮路径会依次经过 ConvNeXt 和 ResNet。

点击连线，可以查看示例对原方法局限和改进办法的说明。要复制上下文或导出 JSON、CSV、Markdown、BibTeX，请点击顶栏的 **Export**。

<details>
<summary>看看规则如何处理三篇摘要</summary>

<p align="center"><a href="examples/papers.txt"><picture><source media="(max-width: 600px)" srcset="assets/sample-index-zh-mobile.webp"><img src="assets/sample-index-zh.webp" width="800" alt="示例摘要：2017 年的 Attention Is All You Need、2021 年的 LoRA 和 2022 年的 FlashAttention。"></picture></a></p>

```bash
intern-atlas build --input examples/papers.txt --out outputs/smoke.db --json outputs/smoke.json --no-llm
```

在新建的 `outputs/smoke.db` 中，可以看到 3 篇论文、4 条方法记录和 1 条候选关系。方法记录中有一条是标题里的短语 `Memory-Efficient Exact Attention`。

在 `outputs/smoke.json` 中，*FlashAttention* 指向 *Attention Is All You Need*。两篇论文都提到了 `Transformer`，因此规则把这条关系标为 `extends`，得分为 0.61。瓶颈和机制两个字段填入的是预设文字。

</details>

<details>
<summary>查看三篇摘要示例下的本地工作台截图</summary>

![在本地工作台中搜索三篇摘要示例后的界面](assets/local-workspace.webp)

</details>

## 用自己的论文建图

在运行构建器的终端中设置 API 地址、密钥和模型名。客户端会在基础地址末尾追加 `/chat/completions`（继续向后兼容旧版 `S4S_LLM_*` 与 `OPENAI_*` 变量）。以下为 Bash 写法。

```bash
export INTERN_ATLAS_LLM_BASE_URL="https://your-openai-compatible-host/v1"
export INTERN_ATLAS_LLM_API_KEY="YOUR_API_KEY"
export INTERN_ATLAS_LLM_MODELS="gpt-4o-mini"
```

<details>
<summary>在 PowerShell 中设置同样的环境变量</summary>

```powershell
$env:INTERN_ATLAS_LLM_BASE_URL = "https://your-openai-compatible-host/v1"
$env:INTERN_ATLAS_LLM_API_KEY = "YOUR_API_KEY"
$env:INTERN_ATLAS_LLM_MODELS = "gpt-4o-mini"
```

下文的多行 CLI 和 curl 示例使用 Bash 的续行语法。在 PowerShell 中，请将同一条命令及其参数写在一行。

</details>

请将 API 密钥、`.env` 文件、生成的数据库和 PDF 语料保存在版本库之外。

构建器会抽取论文元数据（含年份、作者、会议与 PDF 尾页参考文献），优先对命中引文的论文对按篇轮转配额筛选候选（默认上限 120 对），并带指数退避重试地调用模型抽取瓶颈、机制与新增代价（`tradeoff`）。每条边均记录来源标记 `provenance`（`curated` / `llm_grounded` / `llm_abstract_only` / `heuristic` / `patch`）。[构建代码](src/intern_atlas/builder.py) · [CLI 默认参数](src/intern_atlas/cli.py)

如需备用模型，可把 `INTERN_ATLAS_LLM_MODELS` 设为逗号分隔的列表，例如 `model-a,model-b,model-c`。

**从 PDF 目录读取。** 下面的命令每篇最多读八页，同时最多向模型发送六个请求。再次运行时，构建器会复用已缓存的抽取和分类结果。

```bash
intern-atlas build \
  --pdf-dir ./papers \
  --out outputs/local_graph.db \
  --json outputs/local_graph.json \
  --max-pdf-pages 8 \
  --concurrency 6 \
  --cache-dir outputs/cache
```

**从 BibTeX、arXiv 编号或文本文件读取。**

```bash
intern-atlas build \
  --input refs.bib \
  --arxiv 1706.03762 --arxiv 2205.14135 \
  --out outputs/local_graph.db \
  --json outputs/local_graph.json
```

| 输入格式 | 文件内容 |
| --- | --- |
| PDF | 用 `--pdf-dir` 指定存放论文的目录 |
| BibTeX（`.bib`） | `@inproceedings` 或 `@article` 条目，通过 `--input` 传入 |
| arXiv（`--arxiv`） | 一个或多个 arXiv 编号或链接，从 arXiv Atom API 获取元数据 |
| TXT | 每篇论文一组 `Title:`、`Year:` 和 `Abstract:` |
| JSON | 论文记录，可附带每篇的 `methods` 和顶层 `edges` |
| JSONL | 每行一条论文记录，可附带 `methods` |
| CSV | 至少包含 `title` 和 `abstract` 两列 |

如果要从头建图，请为 `--out` 指定新路径。传入 `--cache-dir` 可在后续运行中复用已保存的模型结果，传入 `--json` 可同时写出一份 JSON 文件。[本地建图指南](docs/LOCAL_GRAPH_BUILDER.md)

<details>
<summary><strong>查看 SQLite 图谱中的表</strong></summary>

| 表名 | 记录内容 |
| --- | --- |
| `papers` / `papers_fts` | 论文元数据与全文检索索引 |
| `methods` / `methods_fts` | 规范化方法名与方法检索索引 |
| `method_aliases` | 本地方法提及的规范化检索键与显示名 |
| `paper_methods` | 哪篇论文提出、使用、扩展或比较了某种方法 |
| `citations` | 论文之间的有向关系（`extends`、`improves`、`replaces`、`adapts`、`combines`、`uses_component`、`compares`） |

</details>

## 在本地检索证据


保持示例服务运行，在另一个 Bash 窗口中查询同一个数据库。

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/evidence/context" \
  -H "Content-Type: application/json" \
  -d '{"query":"FlashAttention","mode":"balanced"}'
```

`papers` 中有 5 篇论文，`method_edges` 中有 5 条关系。示例文件把从 *FlashAttention* 指向 *Attention Is All You Need* 的关系标为 `improves`。`suggested_prompt_context` 是这次查询的文字摘要。查询自己的语料时，可以用 `year_from` 限定起始年份，用 `max_papers` 限定论文数。

要切换到自己构建的数据库，请在原终端按 Ctrl+C 停止示例服务，然后运行以下命令。

```bash
intern-atlas serve --db outputs/local_graph.db --host 127.0.0.1 --port 8000
```

[浏览器工作台](http://127.0.0.1:8000/) · [交互式 API 文档](http://127.0.0.1:8000/api/docs) · [服务状态](http://127.0.0.1:8000/api/health) · [图谱统计](http://127.0.0.1:8000/api/stats)

<details>
<summary><strong>检索论文和方法，接入研究智能体</strong></summary>

```bash
curl "http://127.0.0.1:8000/api/papers/search?q=attention"
curl "http://127.0.0.1:8000/api/methods?q=Transformer"
curl -X POST "http://127.0.0.1:8000/api/assist/context" \
  -H "Content-Type: application/json" \
  -d '{"query":"efficient attention","max_nodes":80}'
```

接入大语言模型或研究智能体时，使用带版本号的接口。

| 请求 | 用途 |
| --- | --- |
| `GET /api/v1/health` | 检查本地服务及全文索引是否存在 |
| `POST /api/v1/evidence/context` | 为研究问题汇集证据 |
| `GET /api/v1/methods/search` | 查找方法名记录 |
| `GET /api/v1/evolution/edges` | 查找论文之间的关系 |
| `GET /api/v1/papers/{paper_id}/neighborhood` | 查看一篇论文的入边与出边邻域 |
| `GET /api/v1/papers/{paper_id}/ancestry` | 沿出边追溯前序论文 |
| `GET /api/v1/papers/{paper_id}/branch` | 沿入边查看后续论文 |
| `GET /api/v1/path` | 查找两篇论文间的最短路径 |
| `GET /api/v1/llm/tools` | 查看机器可读工具清单 |

检索时可以设置模式、年份范围、关系类型、方法名、图的搜索深度，以及论文和关系的数量上限。[模型工具接入指南](docs/LLM_TOOL_INTEGRATION.md)

</details>

### 用 MCP 查询图谱

MCP 服务通过标准输入输出与客户端通信。若客户端使用 `mcpServers` 配置，请把下例中的数据库路径换成 `outputs/curated.db` 的绝对路径。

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

如果客户端找不到 `intern-atlas`，请把 `command` 换成可执行文件的完整路径。用 `tools/list` 可以查看六个工具。要查询在线图谱，请把 `args` 改为 `["mcp", "--remote"]`。

## 查询在线图谱

安装后，CLI 默认连接公共服务。下面三条命令依次检查服务状态、搜索论文并获取方法演化链。

```bash
intern-atlas remote health
intern-atlas remote search "FlashAttention" --include-subgraph
intern-atlas remote chain "attention" --max-chains 5
```

<details>
<summary><strong>检索证据、生成与评估研究设想</strong></summary>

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
<summary><strong>连接自己的部署，或从浏览器访问</strong></summary>

连接其他部署时，将基础地址设为该服务的 URL。如果该部署要求身份验证，再设置 API 密钥。

```bash
export INTERN_ATLAS_REMOTE_BASE_URL="https://your-host.example.com/api"
export INTERN_ATLAS_API_KEY="YOUR_ATLAS_API_KEY"
```

如需临时更换地址，将 `--base-url` 放在远程子命令之后，例如 `intern-atlas remote health --base-url https://your-host.example.com/api`。若公共演示服务返回上游错误，也可以将客户端指向自己的部署。

在本地工作台顶栏将数据来源切换到 **Hosted**，然后点击 **Filters** 填写基础地址和可选的密钥。浏览器会通过本地 FastAPI 服务转发请求。也可以启动本地服务后，直接调用代理接口。

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/remote/evidence/context" \
  -H "Content-Type: application/json" \
  -d '{"query":"efficient attention","mode":"deep","base_url":"https://intern-atlas.opendatalab.org.cn/"}'
```

</details>

[在线 API 参考](https://jcnc4nyy2d5p.feishu.cn/wiki/EL1sw9XqAizaCYkGoxpcPAoNnKc) · [接口指南与 Python 示例](docs/API_USAGE.md)

<p align="center"><img src="assets/paper-bridge.webp" width="440" alt="一只蚂蚁沿折成桥的蓝纸条，从一页论文走到另一页。"></p>

## 研究图谱的工作原理

<p align="center"><a href="https://arxiv.org/abs/1512.03385"><img src="assets/resnet-excerpt-zh.svg" width="680" alt="ResNet 摘要原文：更深的神经网络更难训练。"></a></p>

### 你正在看哪一种图？

| 图谱来源 | 关系如何生成 | 怎样阅读结果 |
| --- | --- | --- |
| 本地离线模式（`--no-llm`） | 规则对输入论文两两比较 | 对照两篇输入论文及其得分。即使没有解析出参考文献，`citations` 表里也可能有候选关系。 |
| 本地模型辅助模式 | 模型根据摘要信息对候选论文对分类，单次调用出错时改用规则 | 将关系描述与原文对照。本地写入器会把 `contexts_json` 初始化为空列表。 |
| 论文中的研究图谱 | 从语料中解析参考文献，根据引用处的文字分类，并附上证据 | 阅读引用原文，判断它能否支持这条关系及其方向。 |

[本地论文对分类器](src/intern_atlas/builder.py) · [SQLite 写入与版本迁移](src/intern_atlas/db.py) · [论文中的建图流程](https://arxiv.org/html/2604.28158v2#S3.SS2)

你可以直接在本地复现**最短桥接路径（`mode=bridge`，遇跨代直引捷径时会跳过 ResNeXt）**与**机制覆盖主干谱系恢复（`mode=lineage`）**的 `NR / ER / CAS` 指标差异，或用版本化 JSONL 补丁修订边证据：

```bash
intern-atlas build --input examples/benchmark_lineages.json --out outputs/bench.db --no-llm --max-pairs 0
intern-atlas eval-lineage --db outputs/bench.db --benchmark examples/benchmark_lineages.json --mode both
intern-atlas patch --db outputs/curated.db --patch examples/sample_patch.jsonl
```

### 一条引用如何成为图中可追溯的边

同样是引用旧架构，拿它当对照基线时，引用会被标为 `compares`；在它的基础上改进方法时，这条引用就可能成为追溯前代方法的线索。

1. **确定引用指向谁。** 别名消歧会把同一方法的不同名称归到一个规范节点。引用指向语料以外的文献时，图中可以保留一个占位节点。作者报告，研究图谱包含 1,030,314 篇论文、8,155 种规范化方法和 9,410,201 条带类型的边。[图谱构建](https://arxiv.org/html/2604.28158v2#S3.SS2)
2. **判断引用的用途。** 第一轮模型读取引用处的文字和参考文献。追溯谱系时会沿四类边搜索：`extends`、`improves`、`replaces` 和 `adapts`。其余标签记录组件复用、方法对比和背景引用。[关系类型定义](https://arxiv.org/html/2604.28158v2#A1.T5)
3. **把判断连回原文。** 对于非背景类的候选引用，第二轮抽取瓶颈、机制与取舍，并给出置信度。验证器再核对引文片段能否在原文中找到。在作者的抽查中，生产模型对边类型的判断有 **70.4%** 正确。[抽取流程](https://arxiv.org/html/2604.28158v2#A1.SS3) · [局限性](https://arxiv.org/html/2604.28158v2#A6)

**组件复用。** 如果方法 B 使用模块 A，方法图中会以 `component_of` 记录 A → B。`compares` 类型的引用也可用于检索。[投影规则，表 6](https://arxiv.org/html/2604.28158v2#A1.T6)

### 遇到分叉时，搜索走哪条路？

当一个方法有多个可选邻居时，SGT-MCTS 会兼顾有潜力的路径和访问较少的分支。它在常规 UCT 分数上加入了与边有关的一项。

`选择分数 = UCT + 0.5 × 边置信度 × 时间一致性`

假设两条候选边的置信度都为 0.8，UCT 分数也相同。论文间隔两年时，附加项为 **0.40**；间隔五年时为 **0.32**。这个差别就可能改变搜索顺序。时间先验依据 2015 年以后的 AI 研究校准，在研究周期更长的领域，权重可能需要调整。[选择规则](https://arxiv.org/html/2604.28158v2#S3.SS3.SSS1) · [参数说明](https://arxiv.org/html/2604.28158v2#A2)

<p align="center"><img src="assets/branch-choice-zh.png" width="620" alt="在边置信度和 UCT 分数相同的条件下，两年间隔和五年间隔分别给选择分数增加 0.40 和 0.32。"></p>

SGT-MCTS 从每个种子节点分别向前、向后各迭代 200 次，再将两个方向的路径拼接起来，按路径长度、平均边置信度和访问次数排序。为了探索分叉处的其他路线，它会屏蔽已经覆盖的边，以一半的预算再次搜索。[搜索过程](https://arxiv.org/html/2604.28158v2#A2)

### 案例：从 ConvNeXt V2 到 VGG

**从 ConvNeXt V2 出发，能一路追溯到 VGG 吗？** 论文用三种算法从同一起点搜索。束搜索经过 Highway Networks 到达 ResNet，也找到了 ResNeXt、ConvNeXt 和 ConvNeXt V2，唯独漏掉 VGG。随机游走找到了 ResNet，却跳过了 ResNeXt。SGT-MCTS 按参考顺序找全了五种方法。[卷积网络案例，表 8](https://arxiv.org/html/2604.28158v2#A5.T8)

<p align="center"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/search-scorecard-zh.png"><img src="assets/search-scorecard-zh.webp" width="460" alt="从 ConvNeXt V2 回溯，SGT-MCTS 找到了五种参考方法，束搜索找到四种，随机游走找到三种。"></picture></p>

每个蓝色标记代表一种命中的参考方法。SGT-MCTS 的完整路径还包括 VGG 之前的 Caffe，以及 ConvNeXt V2 之后的一篇下游识别任务论文。

### 基准评测衡量什么？

基准包含来自 30 篇综述的 133 条参考谱系。大语言模型先抽取候选链，再由领域研究人员逐一对照综述，核查方法名、关系及其方向。[基准构建](https://arxiv.org/html/2604.28158v2#A4.SS1)

**图谱覆盖率。** Intern Atlas 匹配到了 91.0% 的参考节点。对于 89.7% 的参考关系，作者能在两端之间找到一条有向路径，沿途可以经过中间方法。[图谱质量](https://arxiv.org/html/2604.28158v2#S4.SS1)

**谱系搜索。** 边召回率衡量参考链中有多少相邻步骤被找回。SGT-MCTS 得分 79.0，宽度为 10 的束搜索得分 23.2，相差 **55.8 个百分点**。[全部搜索配置，表 1](https://arxiv.org/html/2604.28158v2#S4.T1)

| 搜索算法 | 节点召回率（NR） | 边召回率（ER） | 链对齐分数（CAS） |
| --- | ---: | ---: | ---: |
| 束搜索，宽度 10 | 44.9 | 23.2 | 44.9 |
| SGT-MCTS | 84.8 | 79.0 | 84.8 |

### 研究智能体怎样利用这些证据？

**评估研究设想。** 评估器从新颖性、可行性、重要性、有效性和清晰度五个维度打分。10 位 AI 方向的博士研究人员评审了 100 份设想。按综合评分计算，Intern Atlas 与专家的 Spearman 秩相关系数为 **0.81**，仅用大语言模型评分时为 **0.58**。[设想评估实验](https://arxiv.org/html/2604.28158v2#S4.SS2)

**生成研究设想。** 生成器可以围绕尚未解决的瓶颈提出思路，也可以重新审视反复出现的取舍。每个提案都指明一条图谱关系，引用其中记录的瓶颈，并解释问题为何仍未解决。如果引文无法精确匹配，流程会依据保存的证据生成备用提案。[生成流程](https://arxiv.org/html/2604.28158v2#S3.SS3.SSS3)

在 100 个研究问题上，作者固定生成流程，只改变提供给生成器的资料。评估器给 Intern Atlas 组的平均综合分为 **7.20**，其后依次为 Semantic Scholar（6.18）、BM25 检索（6.15）、OpenAlex（6.03）和不使用外部资料（5.78）。[实验与表 3](https://arxiv.org/html/2604.28158v2#S4.T3)

在另一项专家盲评中，评审者在两个匿名提案之间选择，也可以判为平局。作者报告，Intern Atlas 相对于 BM25 的**综合胜率为 81%**。[图 5b](https://arxiv.org/html/2604.28158v2#S4.F5) · [专家评审流程](https://arxiv.org/html/2604.28158v2#A4.SS4)

想亲自追一条方法谱系，可以从[在线演化链与证据查询](#查询在线图谱)开始。

## 引用

```bibtex
@inproceedings{wu2026internatlas,
  title={Intern-Atlas: A Methodological Evolution Graph as Research Infrastructure for {AI} Scientists},
  author={Yujun Wu and Dongxu Zhang and Xinchen Li and Yiling Duan and Jinhang Xu and Yumou Liu and Jiabao Pan and Qiyuan Zhu and Xuanhe Zhou and Jingxuan Wei and Siyuan Li and Jintao Chen and Conghui He and Cheng Tan},
  booktitle={The Fortieth Annual Conference on Neural Information Processing Systems},
  year={2026},
  url={https://openreview.net/forum?id=PBFQonL9J2}
}
```

## 许可证

本工具包采用 [MIT 许可证](LICENSE)。

<p align="right"><picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/one-more-paper.webp"><img src="assets/paper-ant-walk.webp" width="390" alt="蚂蚁扛着笔记，沿页边走过。"></picture></p>
