#!/usr/bin/env python3
"""Build the Hosted-only static GitHub Pages bundle for Intern Atlas."""

from __future__ import annotations

import argparse
import html as html_lib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from intern_atlas.remote import InternAtlasClient  # noqa: E402
from intern_atlas.server import _render_markdown_body  # noqa: E402
from intern_atlas.ui import render_hosted_pages_html  # noqa: E402

PRESET_QUERIES = [
    "FlashAttention",
    "efficient attention",
    "ConvNeXt ResNet VGG",
    "LoRA QLoRA DoRA Adapter",
    "RLHF DPO GRPO",
    "pifold",
]


def _rewrite_static_doc_links(rendered_html: str, *, root_prefix: str) -> str:
    out = re.sub(r'(src|srcset|href)="assets/([^"]+)"', rf'\1="{root_prefix}assets/\2"', rendered_html)
    out = re.sub(
        r'href="docs/(API_USAGE|LLM_TOOL_INTEGRATION|LOCAL_GRAPH_BUILDER)\.md"',
        rf'href="{root_prefix}docs/\1.html"',
        out,
    )
    out = re.sub(r'href="examples/([^"]+)"', rf'href="{root_prefix}examples/\1"', out)
    out = out.replace('href="LICENSE"', f'href="{root_prefix}LICENSE"')
    out = out.replace('href="README.md"', f'href="{root_prefix}readme/en/"')
    out = out.replace('href="README.zh-CN.md"', f'href="{root_prefix}readme/"')
    out = out.replace('href="http://127.0.0.1:8000/"', f'href="{root_prefix}"')
    out = out.replace(
        'href="http://127.0.0.1:8000/api/',
        'href="https://intern-atlas.opendatalab.org.cn/api/',
    )
    return out


def _wrap_static_doc_page(title: str, body_html: str, *, active: str, root_prefix: str) -> str:
    other_lang_href = f"{root_prefix}readme/en/" if active == "zh" else f"{root_prefix}readme/"
    other_lang_label = "English" if active == "zh" else "简体中文"
    doc_links = [
        ("api", "API Usage", f"{root_prefix}docs/API_USAGE.html"),
        ("llm", "Agent Guide", f"{root_prefix}docs/LLM_TOOL_INTEGRATION.html"),
        ("builder", "Builder Guide", f"{root_prefix}docs/LOCAL_GRAPH_BUILDER.html"),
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
      color-scheme: light;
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
    body {{
      margin: 0;
      background: var(--canvas);
      color: var(--ink);
      font-size: 15px;
      line-height: 1.72;
      -webkit-font-smoothing: antialiased;
    }}
    .topbar {{
      position: sticky;
      top: 0;
      z-index: 20;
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
      font-size: 15px;
      font-weight: 600;
      color: var(--ink);
      text-decoration: none;
      white-space: nowrap;
    }}
    .workspace-link {{
      font-size: 13px;
      font-weight: 500;
      color: var(--accent);
      text-decoration: none;
      white-space: nowrap;
    }}
    .workspace-link:hover {{ text-decoration: underline; }}
    .nav-link {{
      font-size: 13px;
      font-weight: 500;
      color: var(--ink-muted);
      text-decoration: none;
      white-space: nowrap;
    }}
    .nav-link:hover, .nav-link.is-active {{ color: var(--ink); }}
    .doc-shell {{
      max-width: 820px;
      margin: 0 auto;
      padding: 40px 24px 72px;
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
      <a class="wordmark" href="{root_prefix}">Intern Atlas</a>
      <a class="workspace-link" href="{root_prefix}">← Workspace</a>
      <span class="topbar-docs" style="display:inline-flex;gap:14px">{nav_html}</span>
    </div>
    <div class="topbar-right">
      <a class="nav-link" href="{other_lang_href}">{other_lang_label}</a>
      <a class="nav-link" href="https://github.com/OpenRaiser/Intern-Atlas" target="_blank" rel="noopener">GitHub</a>
      <a class="nav-link" href="https://intern-atlas.opendatalab.org.cn/api/docs" target="_blank" rel="noopener">API</a>
    </div>
  </header>
  <article class="doc-shell">{body_html}</article>
</body>
</html>"""


def _copy_referenced_assets(out_dir: Path) -> int:
    referenced: set[str] = set()
    for md_name in ("README.md", "README.zh-CN.md"):
        p = REPO_ROOT / md_name
        if p.is_file():
            txt = p.read_text(encoding="utf-8")
            referenced.update(re.findall(r"assets/([A-Za-z0-9._-]+)", txt))

    assets_out = out_dir / "assets"
    assets_out.mkdir(parents=True, exist_ok=True)
    copied = 0
    for name in sorted(referenced):
        if name.endswith(".mp4"):
            continue
        local_file = REPO_ROOT / "assets" / name
        if local_file.is_file():
            shutil.copy2(local_file, assets_out / name)
            copied += 1
            continue
        try:
            chk = subprocess.run(
                ["git", "cat-file", "--batch-check=%(objectsize:disk)"],
                input=f"HEAD:assets/{name}\n".encode("utf-8"),
                cwd=REPO_ROOT,
                capture_output=True,
                timeout=2.0,
                check=False,
            )
            sz = chk.stdout.decode("utf-8", errors="replace").strip()
            if chk.returncode == 0 and sz.isdigit() and int(sz) > 0:
                blob = subprocess.run(
                    ["git", "cat-file", "blob", f"HEAD:assets/{name}"],
                    cwd=REPO_ROOT,
                    capture_output=True,
                    timeout=3.0,
                    check=False,
                )
                if blob.returncode == 0 and blob.stdout:
                    (assets_out / name).write_bytes(blob.stdout)
                    copied += 1
        except Exception:
            continue
    return copied


def _build_presets(out_dir: Path, *, offline: bool) -> int:
    data_dir = out_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    presets: dict[str, dict] = {}
    if not offline:
        client = InternAtlasClient(timeout_seconds=15.0)
        try:
            for q in PRESET_QUERIES:
                try:
                    pack = client.evidence_context(
                        q,
                        mode="balanced",
                        max_papers=24,
                        max_edges=50,
                        depth=1,
                        include_prompt_context=True,
                    )
                    if pack.get("papers"):
                        presets[q.lower()] = pack
                except Exception as exc:
                    print(f"[warn] skipped preset {q!r}: {exc}", file=sys.stderr)
        finally:
            client.close()
    (data_dir / "presets.json").write_text(
        json.dumps(presets, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return len(presets)


def build_pages(out_dir: Path, *, offline: bool = False) -> dict[str, int]:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    # 1. Hosted-only interactive workspace
    (out_dir / "index.html").write_text(render_hosted_pages_html(), encoding="utf-8")

    # 2. Static documentation routes (/readme/, /readme/en/, /docs/*.html)
    readme_zh = REPO_ROOT / "README.zh-CN.md"
    if readme_zh.is_file():
        (out_dir / "readme").mkdir(parents=True, exist_ok=True)
        body = _rewrite_static_doc_links(_render_markdown_body(readme_zh.read_text(encoding="utf-8")), root_prefix="../")
        (out_dir / "readme" / "index.html").write_text(
            _wrap_static_doc_page("README.zh-CN.md", body, active="zh", root_prefix="../"),
            encoding="utf-8",
        )

    readme_en = REPO_ROOT / "README.md"
    if readme_en.is_file():
        (out_dir / "readme" / "en").mkdir(parents=True, exist_ok=True)
        body = _rewrite_static_doc_links(_render_markdown_body(readme_en.read_text(encoding="utf-8")), root_prefix="../../")
        (out_dir / "readme" / "en" / "index.html").write_text(
            _wrap_static_doc_page("README.md", body, active="en", root_prefix="../../"),
            encoding="utf-8",
        )

    docs_out = out_dir / "docs"
    docs_out.mkdir(parents=True, exist_ok=True)
    doc_keys = {
        "API_USAGE.md": "api",
        "LLM_TOOL_INTEGRATION.md": "llm",
        "LOCAL_GRAPH_BUILDER.md": "builder",
    }
    for md_name, key in doc_keys.items():
        src = REPO_ROOT / "docs" / md_name
        if src.is_file():
            body = _rewrite_static_doc_links(_render_markdown_body(src.read_text(encoding="utf-8")), root_prefix="../")
            (docs_out / md_name.replace(".md", ".html")).write_text(
                _wrap_static_doc_page(md_name, body, active=key, root_prefix="../"),
                encoding="utf-8",
            )

    # 3. Supporting files (LICENSE, examples, assets, pre-baked presets)
    lic = REPO_ROOT / "LICENSE"
    if lic.is_file():
        shutil.copy2(lic, out_dir / "LICENSE")
    ex_dir = REPO_ROOT / "examples"
    if ex_dir.is_dir():
        shutil.copytree(ex_dir, out_dir / "examples", dirs_exist_ok=True)

    assets_copied = _copy_referenced_assets(out_dir)
    presets_baked = _build_presets(out_dir, offline=offline)
    return {"assets": assets_copied, "presets": presets_baked}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="dist", help="Output directory for static GitHub Pages files.")
    parser.add_argument("--offline", action="store_true", help="Skip live preset snapshot pre-fetching.")
    args = parser.parse_args()
    summary = build_pages((REPO_ROOT / args.out).resolve(), offline=args.offline)
    print(json.dumps({"out": args.out, **summary}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
