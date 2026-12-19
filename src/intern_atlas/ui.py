"""Embedded browser UI for the local Intern Atlas lineage workspace."""

from __future__ import annotations

INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Intern Atlas</title>
  <style>
    :root {
      color-scheme: light;
      --canvas: #ffffff;
      --stage-bg: #f8fafc;
      --surface: #f5f7fa;
      --surface-hover: #eef2f6;
      --ink: #0f172a;
      --ink-secondary: #334155;
      --ink-muted: #64748b;
      --hairline: #e2e8f0;
      --control-border: #cbd5e1;
      --graph-edge: #8792a0;
      --accent: #2455b8;
      --accent-hover: #1d4598;
      --accent-subtle: #eff5ff;
      --rel-improves: #3b6fe0;
      --rel-extends: #249688;
      --rel-replaces: #d97706;
      --rel-compares: #8b97a8;
      --success: #34634d;
      --warning: #885c20;
      --danger: #a33b3b;
      --radius: 6px;
      --radius-pop: 8px;
      --shadow-pop: 0 12px 32px rgba(25, 33, 42, 0.12), 0 2px 6px rgba(25, 33, 42, 0.06);
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
    }

    * { box-sizing: border-box; }
    html, body {
      height: 100%;
      margin: 0;
      background: var(--canvas);
      color: var(--ink);
      font-size: 14px;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }

    button, input, select { font: inherit; color: inherit; }

    button {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      height: 36px;
      padding: 0 12px;
      border: 1px solid var(--control-border);
      border-radius: var(--radius);
      background: var(--canvas);
      color: var(--ink);
      font-size: 13px;
      font-weight: 500;
      cursor: pointer;
      white-space: nowrap;
      transition: background 100ms ease, border-color 100ms ease, color 100ms ease;
    }
    button:hover:not(:disabled) {
      background: var(--surface);
      border-color: var(--ink-muted);
    }
    button:focus-visible, input:focus-visible, select:focus-visible, a:focus-visible {
      outline: 2px solid var(--accent);
      outline-offset: 2px;
    }
    button.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #fff;
    }
    button.primary:hover:not(:disabled) {
      background: var(--accent-hover);
      border-color: var(--accent-hover);
    }
    button.ghost {
      border-color: transparent;
      background: transparent;
      color: var(--ink-secondary);
    }
    button.ghost:hover:not(:disabled) {
      background: var(--surface);
      color: var(--ink);
      border-color: transparent;
    }
    button.is-active {
      background: var(--accent-subtle);
      border-color: var(--accent);
      color: var(--accent);
    }
    button.sm {
      height: 30px;
      padding: 0 10px;
      font-size: 12px;
    }
    button:disabled {
      opacity: 0.42;
      cursor: not-allowed;
    }

    input, select {
      height: 36px;
      width: 100%;
      min-width: 0;
      padding: 0 10px;
      border: 1px solid var(--control-border);
      border-radius: var(--radius);
      background: var(--canvas);
      color: var(--ink);
      font-size: 14px;
    }
    input:focus, select:focus {
      outline: none;
      border-color: var(--accent);
      box-shadow: 0 0 0 3px rgba(36, 85, 184, 0.14);
    }

    .app {
      height: 100vh;
      display: grid;
      grid-template-rows: 56px auto minmax(0, 1fr);
      overflow: hidden;
    }

    /* Top bar */
    .topbar {
      display: flex;
      align-items: center;
      gap: 10px;
      padding: 0 16px;
      border-bottom: 1px solid var(--hairline);
      background: var(--canvas);
      z-index: 20;
    }
    .brand-link {
      font-size: 15px;
      font-weight: 600;
      color: var(--ink);
      text-decoration: none;
      letter-spacing: -0.01em;
      white-space: nowrap;
      padding-right: 4px;
    }
    .divider-v {
      width: 1px;
      height: 20px;
      background: var(--hairline);
      flex: 0 0 auto;
    }
    .seg-group {
      display: inline-flex;
      padding: 2px;
      border: 1px solid var(--hairline);
      border-radius: var(--radius);
      background: var(--surface);
      flex: 0 0 auto;
    }
    .seg-group button {
      height: 30px;
      padding: 0 10px;
      border: none;
      border-radius: 4px;
      background: transparent;
      color: var(--ink-secondary);
      font-size: 12px;
      font-weight: 500;
    }
    .seg-group button.is-active {
      background: var(--canvas);
      color: var(--ink);
      box-shadow: 0 1px 2px rgba(25, 33, 42, 0.08);
    }
    .search-box {
      position: relative;
      flex: 1 1 320px;
      max-width: 520px;
      display: flex;
      gap: 6px;
    }
    .search-box input {
      padding-left: 12px;
    }
    .suggestions {
      position: absolute;
      top: calc(100% + 4px);
      left: 0;
      right: 78px;
      background: var(--canvas);
      border: 1px solid var(--hairline);
      border-radius: var(--radius-pop);
      box-shadow: var(--shadow-pop);
      padding: 6px;
      display: none;
      z-index: 40;
    }
    .suggestions.is-open { display: block; }
    .suggestions-label {
      padding: 4px 8px 6px;
      font-size: 12px;
      color: var(--ink-muted);
      font-weight: 500;
    }
    .suggestions button {
      width: 100%;
      height: 32px;
      justify-content: space-between;
      border: none;
      background: transparent;
      padding: 0 8px;
      font-size: 13px;
      font-weight: 400;
      color: var(--ink);
    }
    .suggestions button:hover {
      background: var(--surface);
    }
    .suggestions button span {
      color: var(--ink-muted);
      font-size: 12px;
    }

    .topbar-right {
      margin-left: auto;
      display: flex;
      align-items: center;
      gap: 6px;
      flex: 0 0 auto;
    }
    .nav-text-link {
      display: inline-flex;
      align-items: center;
      height: 34px;
      padding: 0 8px;
      font-size: 13px;
      font-weight: 500;
      color: var(--ink-secondary);
      text-decoration: none;
      border-radius: var(--radius);
    }
    .nav-text-link:hover {
      color: var(--ink);
      background: var(--surface);
    }

    /* Popovers */
    .popover-anchor { position: relative; }
    .popover {
      position: absolute;
      top: calc(100% + 6px);
      right: 0;
      width: 380px;
      max-height: calc(100vh - 80px);
      overflow-y: auto;
      background: var(--canvas);
      border: 1px solid var(--hairline);
      border-radius: var(--radius-pop);
      box-shadow: var(--shadow-pop);
      padding: 16px;
      display: none;
      z-index: 50;
    }
    .popover.is-open { display: block; }
    .popover.wide { width: 460px; }
    .pop-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 12px;
    }
    .pop-head h3 {
      margin: 0;
      font-size: 14px;
      font-weight: 600;
    }
    .field-grid {
      display: grid;
      gap: 12px;
    }
    .field-row {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }
    .field-row-3 {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 8px;
    }
    .field label {
      display: block;
      margin-bottom: 4px;
      font-size: 12px;
      font-weight: 500;
      color: var(--ink-secondary);
    }
    .field input, .field select {
      height: 34px;
      font-size: 13px;
    }
    .checkline {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 13px;
      color: var(--ink-secondary);
      cursor: pointer;
    }
    .checkline input { width: 15px; height: 15px; }
    .pop-divider {
      height: 1px;
      background: var(--hairline);
      margin: 12px 0;
    }
    .remote-settings {
      display: none;
      gap: 10px;
      padding: 12px;
      border: 1px solid var(--hairline);
      border-radius: var(--radius);
      background: var(--surface);
    }
    .remote-settings.is-visible { display: grid; }
    .corpus-disclosure summary {
      font-size: 13px;
      font-weight: 500;
      color: var(--ink-secondary);
      cursor: pointer;
      padding: 4px 0;
    }
    .year-bars {
      display: flex;
      align-items: flex-end;
      gap: 3px;
      height: 44px;
      margin-top: 8px;
    }
    .year-bar-btn {
      flex: 1 1 0;
      height: 100%;
      padding: 0;
      border: none;
      background: transparent;
      flex-direction: column;
      justify-content: flex-end;
      gap: 2px;
      font-size: 10px;
      color: var(--ink-muted);
      font-variant-numeric: tabular-nums;
    }
    .year-bar-btn i {
      display: block;
      width: 100%;
      max-width: 22px;
      border-radius: 2px 2px 0 0;
      background: #c5cdd8;
    }
    .year-bar-btn:hover i, .year-bar-btn.is-active i {
      background: var(--accent);
    }
    .edge-dist-list {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 8px;
    }
    .context-preview {
      margin: 0 0 12px;
      padding: 10px 12px;
      background: var(--surface);
      border: 1px solid var(--hairline);
      border-radius: var(--radius);
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      line-height: 1.55;
      color: var(--ink-secondary);
      max-height: 220px;
      overflow: auto;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .export-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }

    /* Sub-bar: summary + removable filter tokens + inline error */
    .subbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      min-height: 40px;
      padding: 6px 16px;
      border-bottom: 1px solid var(--hairline);
      background: var(--surface);
      flex-wrap: wrap;
    }
    .subbar-left {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
      min-width: 0;
    }
    .summary-line {
      font-size: 13px;
      color: var(--ink-secondary);
      font-variant-numeric: tabular-nums;
    }
    .summary-line strong {
      color: var(--ink);
      font-weight: 600;
    }
    .filter-bar {
      display: inline-flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }
    .filter-token {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      height: 24px;
      padding: 0 8px;
      border: 1px solid var(--hairline);
      border-radius: 4px;
      background: var(--canvas);
      color: var(--ink-secondary);
      font-size: 12px;
    }
    .filter-token button {
      height: 18px;
      width: 18px;
      padding: 0;
      border: none;
      background: transparent;
      color: var(--ink-muted);
      font-size: 13px;
    }
    .filter-token button:hover { color: var(--ink); background: transparent; }
    .subbar-right {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
      margin-left: auto;
    }
    .topic-pill {
      height: 26px;
      padding: 0 10px;
      border-radius: 999px;
      border: 1px solid var(--hairline);
      background: var(--canvas);
      color: var(--ink-secondary);
      font-size: 12px;
      font-weight: 500;
    }
    .topic-pill:hover {
      border-color: var(--accent);
      color: var(--accent);
      background: var(--accent-subtle);
    }
    .topic-pill.is-active,
    .topic-pill.is-active:hover:not(:disabled) {
      background: var(--accent);
      border-color: var(--accent);
      color: #fff;
    }
    .toast {
      font-size: 12px;
      font-weight: 500;
      color: var(--danger);
    }

    /* Main split workspace */
    .workspace {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 416px;
      min-height: 0;
      overflow: hidden;
    }
    .app.focus-graph .workspace {
      grid-template-columns: minmax(0, 1fr);
    }
    .app.focus-graph .reader {
      display: none;
    }

    /* Graph pane */
    .graph-pane {
      position: relative;
      display: flex;
      flex-direction: column;
      min-width: 0;
      min-height: 0;
      background: var(--canvas);
      border-right: 1px solid var(--hairline);
    }
    .app.focus-graph .graph-pane { border-right: none; }

    .path-bar {
      display: none;
      align-items: center;
      gap: 8px;
      padding: 8px 14px;
      border-bottom: 1px solid var(--hairline);
      background: var(--accent-subtle);
      flex-wrap: wrap;
      font-size: 13px;
    }
    .path-bar.is-open { display: flex; }
    .path-bar select {
      width: auto;
      height: 30px;
      font-size: 12px;
      max-width: 210px;
    }
    .path-bar strong {
      font-size: 12px;
      font-weight: 600;
      color: var(--accent);
    }

    .graph-stage {
      position: relative;
      flex: 1 1 auto;
      min-height: 0;
      overflow: hidden;
      background-color: var(--stage-bg);
      background-image: radial-gradient(#dde4ee 1px, transparent 1px);
      background-size: 20px 20px;
      user-select: none;
      touch-action: none;
    }
    svg#graphSvg {
      width: 100%;
      height: 100%;
      display: block;
      cursor: grab;
    }
    svg#graphSvg.is-panning { cursor: grabbing; }

    .loading-shade {
      position: absolute;
      inset: 0;
      display: none;
      place-items: center;
      background: rgba(255, 255, 255, 0.78);
      color: var(--accent);
      font-size: 13px;
      font-weight: 500;
      z-index: 6;
    }
    .graph-empty {
      position: absolute;
      inset: 0;
      display: grid;
      place-items: center;
      padding: 24px;
      text-align: center;
      color: var(--ink-muted);
      font-size: 14px;
      pointer-events: none;
    }
    .graph-footer {
      position: absolute;
      left: 14px;
      right: 14px;
      bottom: 14px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      pointer-events: none;
      z-index: 4;
    }
    .graph-footer > * { pointer-events: auto; }
    .graph-key {
      display: inline-flex;
      align-items: center;
      gap: 12px;
      height: 32px;
      padding: 0 12px;
      background: rgba(255, 255, 255, 0.94);
      border: 1px solid var(--hairline);
      border-radius: var(--radius);
      font-size: 12px;
      color: var(--ink-muted);
    }
    .key-line {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-weight: 500;
      color: var(--ink-secondary);
    }
    .key-line i {
      width: 16px;
      height: 0;
      border-top: 2px solid currentColor;
      display: inline-block;
    }
    .key-line i.dashed {
      border-top-style: dashed;
    }
    .canvas-tools {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 2px;
      background: rgba(255, 255, 255, 0.94);
      border: 1px solid var(--hairline);
      border-radius: var(--radius);
    }
    .canvas-tools button {
      height: 28px;
      padding: 0 9px;
      border: none;
      background: transparent;
      font-size: 12px;
      color: var(--ink-secondary);
    }
    .canvas-tools button:hover {
      background: var(--surface);
      color: var(--ink);
    }
    .canvas-tools button.is-active {
      background: var(--accent-subtle);
      color: var(--accent);
    }

    .graph-tooltip {
      position: absolute;
      pointer-events: none;
      z-index: 8;
      max-width: 300px;
      padding: 8px 10px;
      background: var(--ink);
      color: #fff;
      border-radius: var(--radius);
      font-size: 12px;
      line-height: 1.45;
      box-shadow: var(--shadow-pop);
      display: none;
    }
    .graph-tooltip strong {
      display: block;
      font-weight: 600;
      margin-bottom: 2px;
    }
    .graph-tooltip span {
      display: block;
      color: #c5cdd8;
      font-size: 11.5px;
    }

    /* Persistent SVG styling — structured paper cards & semantic edges */
    .g-edge { cursor: pointer; }
    .g-edge path.edge-hit {
      stroke: transparent;
      stroke-width: 16;
      fill: none;
    }
    .g-edge path.edge-line {
      stroke: var(--rel-improves);
      stroke-width: 1.65;
      stroke-opacity: 0.72;
      fill: none;
      transition: stroke-opacity 110ms ease, stroke-width 110ms ease;
    }
    .g-edge.tone-improves path.edge-line { stroke: var(--rel-improves); }
    .g-edge.tone-extends path.edge-line { stroke: var(--rel-extends); }
    .g-edge.tone-replaces path.edge-line { stroke: var(--rel-replaces); }
    .g-edge.tone-compares path.edge-line {
      stroke: var(--rel-compares);
      stroke-dasharray: 5 3.5;
      stroke-width: 1.45;
    }
    .g-edge.is-incident path.edge-line {
      stroke-width: 2.2;
      stroke-opacity: 0.96;
    }
    .g-edge.is-selected path.edge-line,
    .g-edge.is-path path.edge-line,
    .g-edge.is-hover-hi path.edge-line {
      stroke-width: 2.65;
      stroke-opacity: 1;
    }
    .g-edge.is-dim path.edge-line,
    .g-edge.is-hover-dim path.edge-line {
      stroke-opacity: 0.13;
    }

    .g-node { cursor: pointer; transition: opacity 110ms ease; }
    .g-node rect.node-card {
      fill: #ffffff;
      stroke: #cbd5e1;
      stroke-width: 1.2;
      filter: drop-shadow(0 1px 2.5px rgba(15, 23, 42, 0.06));
      transition: stroke 110ms ease, fill 110ms ease, stroke-width 110ms ease;
    }
    .g-node rect.node-stripe {
      fill: #cbd5e1;
      transition: fill 110ms ease;
    }
    .g-node.is-seed rect.node-card {
      stroke: #94a3b8;
    }
    .g-node.is-seed rect.node-stripe {
      fill: var(--accent);
    }
    .g-node:hover rect.node-card {
      stroke: var(--accent);
      stroke-width: 1.6;
    }
    .g-node.is-method-hit rect.node-card {
      fill: #f0fdfa;
      stroke: #0d9488;
      stroke-width: 1.8;
    }
    .g-node.is-method-hit rect.node-stripe {
      fill: #0d9488;
    }
    .g-node.is-selected rect.node-card,
    .g-node.is-path rect.node-card {
      fill: #eff6ff;
      stroke: #1d4ed8;
      stroke-width: 2.1;
      filter: drop-shadow(0 3px 8px rgba(29, 78, 216, 0.16));
    }
    .g-node.is-selected rect.node-stripe,
    .g-node.is-path rect.node-stripe {
      fill: #1d4ed8;
    }
    .g-node.is-dim,
    .g-node.is-hover-dim {
      opacity: 0.22;
    }
    .g-node text.node-title {
      fill: #0f172a;
      font-size: 12.5px;
      font-weight: 600;
      letter-spacing: -0.01em;
    }
    .g-node.is-selected text.node-title,
    .g-node.is-path text.node-title {
      fill: #1e3a8a;
    }
    .g-node text.node-sub {
      fill: #64748b;
      font-size: 10.5px;
      font-weight: 500;
      font-variant-numeric: tabular-nums;
    }
    .g-node text.node-deg {
      fill: #3b82f6;
      font-size: 10px;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
    }

    .rel-badge {
      display: inline-flex;
      align-items: center;
      height: 20px;
      padding: 0 7px;
      border-radius: 4px;
      font-size: 11px;
      font-weight: 600;
      letter-spacing: 0.01em;
    }
    .rel-badge.tone-improves { background: #eef4ff; color: #1d4ed8; }
    .rel-badge.tone-extends { background: #ecfdf5; color: #0f766e; }
    .rel-badge.tone-replaces { background: #fffbeb; color: #b45309; }
    .rel-badge.tone-compares { background: #f1f5f9; color: #475569; }

    /* Right contextual reader */
    .reader {
      display: flex;
      flex-direction: column;
      min-width: 0;
      min-height: 0;
      background: var(--canvas);
    }
    .reader-tabs {
      display: flex;
      border-bottom: 1px solid var(--hairline);
      padding: 0 12px;
      gap: 4px;
      flex: 0 0 auto;
    }
    .reader-tabs button {
      height: 44px;
      padding: 0 10px;
      border: none;
      border-bottom: 2px solid transparent;
      border-radius: 0;
      background: transparent;
      color: var(--ink-muted);
      font-size: 13px;
      font-weight: 500;
    }
    .reader-tabs button:hover {
      color: var(--ink);
      background: transparent;
    }
    .reader-tabs button.is-active {
      color: var(--accent);
      border-bottom-color: var(--accent);
      background: transparent;
    }
    .reader-search {
      padding: 10px 16px;
      border-bottom: 1px solid var(--hairline);
      flex: 0 0 auto;
    }
    .reader-search input {
      height: 34px;
      font-size: 13px;
      background: var(--surface);
      border-color: transparent;
    }
    .reader-search input:focus {
      background: var(--canvas);
      border-color: var(--accent);
    }
    .reader-body {
      flex: 1 1 auto;
      overflow-y: auto;
      min-height: 0;
    }

    /* Quiet list rows */
    .list-row {
      padding: 14px 16px;
      border-bottom: 1px solid var(--hairline);
      cursor: pointer;
      transition: background 90ms ease;
    }
    .list-row:hover { background: var(--surface); }
    .list-row.is-active {
      background: var(--accent-subtle);
      box-shadow: inset 3px 0 0 var(--accent);
    }
    .row-title {
      font-size: 14px;
      font-weight: 500;
      line-height: 1.4;
      color: var(--ink);
    }
    .row-meta {
      margin-top: 3px;
      font-size: 12px;
      color: var(--ink-muted);
      font-variant-numeric: tabular-nums;
    }
    .row-snippet {
      margin-top: 6px;
      font-size: 13px;
      line-height: 1.5;
      color: var(--ink-secondary);
    }
    .inline-tags {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 8px;
    }
    .tag {
      display: inline-flex;
      align-items: center;
      padding: 2px 8px;
      border: 1px solid var(--hairline);
      border-radius: 4px;
      background: var(--surface);
      color: var(--ink-secondary);
      font-size: 12px;
      font-weight: 500;
    }
    .tag.clickable { cursor: pointer; }
    .tag.clickable:hover {
      border-color: var(--accent);
      color: var(--accent);
      background: var(--accent-subtle);
    }

    /* Confidence bar (block display so width renders properly) */
    .conf-meter {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      color: var(--ink-muted);
      font-variant-numeric: tabular-nums;
    }
    .conf-track {
      display: inline-block;
      width: 48px;
      height: 4px;
      border-radius: 2px;
      background: var(--hairline);
      overflow: hidden;
      vertical-align: middle;
    }
    .conf-fill {
      display: block;
      height: 100%;
      background: var(--accent);
    }

    /* Detail inspector inside right reader */
    .detail-view {
      padding: 20px;
    }
    .detail-back {
      margin: -6px 0 12px -8px;
    }
    .detail-title {
      margin: 0;
      font-size: 18px;
      font-weight: 600;
      line-height: 1.35;
      color: var(--ink);
    }
    .detail-meta {
      margin-top: 6px;
      font-size: 13px;
      color: var(--ink-muted);
      line-height: 1.5;
      font-variant-numeric: tabular-nums;
    }
    .detail-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 14px;
      padding-bottom: 16px;
      border-bottom: 1px solid var(--hairline);
    }
    .detail-section {
      margin-top: 18px;
    }
    .detail-section h4 {
      margin: 0 0 8px;
      font-size: 12px;
      font-weight: 600;
      color: var(--ink-muted);
    }
    .detail-prose {
      margin: 0;
      font-size: 14px;
      line-height: 1.65;
      color: var(--ink-secondary);
    }
    .evidence-block {
      padding: 12px 14px;
      background: var(--surface);
      border-left: 3px solid var(--control-border);
      border-radius: 4px var(--radius) var(--radius) 4px;
      margin-bottom: 12px;
    }
    .evidence-block.bottleneck {
      background: #fffdf7;
      border-left-color: #d97706;
    }
    .evidence-block.mechanism {
      background: #f5f9ff;
      border-left-color: #2563eb;
    }
    .evidence-block h5 {
      margin: 0 0 4px;
      font-size: 12px;
      font-weight: 600;
      color: var(--ink-muted);
    }
    .evidence-block p {
      margin: 0;
      font-size: 14px;
      line-height: 1.6;
      color: var(--ink);
    }
    .rel-link {
      padding: 10px 0;
      border-top: 1px solid var(--hairline);
      cursor: pointer;
    }
    .rel-link:first-of-type { border-top: none; padding-top: 2px; }
    .rel-link:hover .rel-link-title { color: var(--accent); }
    .rel-link-title {
      font-size: 13.5px;
      font-weight: 500;
      color: var(--ink);
      line-height: 1.4;
    }
    .rel-link-meta {
      font-size: 12px;
      color: var(--ink-muted);
      margin-top: 2px;
    }
    .rel-link-note {
      font-size: 13px;
      color: var(--ink-secondary);
      margin-top: 4px;
      line-height: 1.5;
    }
    .path-step-item {
      padding: 12px 0;
      border-bottom: 1px solid var(--hairline);
      cursor: pointer;
    }
    .path-step-item:hover .row-title { color: var(--accent); }

    .empty-msg {
      padding: 36px 20px;
      text-align: center;
      color: var(--ink-muted);
      font-size: 13px;
      line-height: 1.6;
    }

    .hosted-badge {
      display: none;
      align-items: center;
      height: 24px;
      padding: 0 8px;
      border-radius: 999px;
      background: var(--accent-subtle);
      border: 1px solid rgba(36, 85, 184, 0.22);
      color: var(--accent);
      font-size: 11.5px;
      font-weight: 600;
      white-space: nowrap;
    }
    body.hosted-only .source-seg { display: none !important; }
    body.hosted-only .hosted-badge { display: inline-flex; }
    body.hosted-only .local-corpus-block { display: none !important; }

    @media (max-width: 960px) {
      .app { height: auto; min-height: 100vh; overflow: visible; }
      .topbar { flex-wrap: wrap; height: auto; padding: 10px 14px; }
      .search-box { order: 3; flex: 1 1 100%; max-width: none; }
      .workspace { grid-template-columns: 1fr; overflow: visible; }
      .graph-pane { height: 58vh; min-height: 360px; border-right: none; border-bottom: 1px solid var(--hairline); }
      .reader { min-height: 420px; }
      .popover, .popover.wide { position: fixed; left: 12px; right: 12px; top: 64px; width: auto; }
    }
  </style>
</head>
<body>
  <div id="app" class="app">
    <header class="topbar">
      <a class="brand-link" href="./">Intern Atlas</a>
      <span class="hosted-badge">Hosted · 4.2M</span>
      <button id="backBtn" type="button" class="ghost sm" title="Back to previous view" disabled>←</button>
      <div class="seg-group source-seg" role="group" aria-label="Data source">
        <button type="button" data-source="local" class="is-active">Local</button>
        <button type="button" data-source="hosted">Hosted</button>
      </div>

      <div class="search-box">
        <input id="query" value="efficient attention" placeholder="Search papers, methods, or bottlenecks…" autocomplete="off" />
        <button id="runBtn" type="button" class="primary">Search</button>
        <div id="suggestions" class="suggestions">
          <div class="suggestions-label">Sample topics</div>
          <button type="button" data-quick-query="efficient attention">Efficient attention <span>Transformer → FlashAttention → MLA</span></button>
          <button type="button" data-quick-query="ConvNeXt ResNet VGG">Vision backbones <span>VGG → ResNet → ConvNeXt V2</span></button>
          <button type="button" data-quick-query="LoRA QLoRA adapter">Parameter-efficient tuning <span>Adapter → LoRA → QLoRA / DoRA</span></button>
          <button type="button" data-quick-query="RLHF DPO GRPO">Post-training alignment <span>RLHF → DPO / GRPO</span></button>
        </div>
      </div>

      <div class="topbar-right">
        <div class="popover-anchor">
          <button id="filtersToggle" type="button">Filters</button>
          <div id="filtersPopover" class="popover" role="dialog" aria-label="Search filters">
            <div class="pop-head">
              <h3>Filters &amp; retrieval</h3>
              <button id="resetBtn" type="button" class="ghost sm">Reset</button>
            </div>
            <div class="field-grid">
              <div class="field">
                <label>Retrieval mode</label>
                <div class="seg-group" style="width:100%" role="group" aria-label="Retrieval mode">
                  <button type="button" data-mode="light" style="flex:1">Light</button>
                  <button type="button" data-mode="balanced" class="is-active" style="flex:1">Balanced</button>
                  <button type="button" data-mode="deep" style="flex:1">Deep</button>
                </div>
              </div>

              <div id="remoteSettings" class="remote-settings">
                <div class="field">
                  <label for="remoteBaseUrl">Hosted base URL</label>
                  <input id="remoteBaseUrl" placeholder="https://intern-atlas.opendatalab.org.cn/" />
                </div>
                <div class="field">
                  <label for="remoteApiKey">API key (optional)</label>
                  <input id="remoteApiKey" type="password" placeholder="Bearer token" autocomplete="off" />
                </div>
                <button id="remoteHealthBtn" type="button" class="sm">Check connection</button>
              </div>

              <div class="field-row">
                <div class="field">
                  <label for="yearFrom">Year from</label>
                  <input id="yearFrom" type="number" min="1900" max="2100" placeholder="Any" />
                </div>
                <div class="field">
                  <label for="yearTo">Year to</label>
                  <input id="yearTo" type="number" min="1900" max="2100" placeholder="Any" />
                </div>
              </div>

              <div class="field-row">
                <div class="field">
                  <label for="edgeType">Relationship</label>
                  <select id="edgeType">
                    <option value="">Any relationship</option>
                    <option value="extends">Extends</option>
                    <option value="improves">Improves</option>
                    <option value="replaces">Replaces</option>
                    <option value="adapts">Adapts</option>
                    <option value="combines">Combines</option>
                    <option value="uses_component">Uses component</option>
                    <option value="compares">Compares</option>
                  </select>
                </div>
                <div class="field">
                  <label for="methodFilter">Method</label>
                  <input id="methodFilter" placeholder="e.g. LoRA, attention" />
                </div>
              </div>

              <div class="field-row-3">
                <div class="field">
                  <label for="maxPapers">Max papers</label>
                  <input id="maxPapers" type="number" min="1" max="100" value="24" />
                </div>
                <div class="field">
                  <label for="maxEdges">Max links</label>
                  <input id="maxEdges" type="number" min="0" max="300" value="50" />
                </div>
                <div class="field">
                  <label for="depth">Depth</label>
                  <input id="depth" type="number" min="0" max="4" value="1" />
                </div>
              </div>

              <label class="checkline">
                <input id="includeContext" type="checkbox" checked />
                Include prompt context
              </label>

              <button id="applyFiltersBtn" type="button" class="primary">Apply filters</button>

              <div class="pop-divider local-corpus-block" style="margin:4px 0"></div>
              <details class="corpus-disclosure local-corpus-block">
                <summary id="corpusSummary">Local corpus overview</summary>
                <div id="yearHistogram" class="year-bars"></div>
                <div id="edgeDistList" class="edge-dist-list"></div>
              </details>
            </div>
          </div>
        </div>

        <div class="popover-anchor">
          <button id="exportToggle" type="button">Export</button>
          <div id="exportPopover" class="popover wide" role="dialog" aria-label="Export evidence">
            <div class="pop-head">
              <h3>Context &amp; export</h3>
              <span id="contextMeta" style="font-size:12px;color:var(--ink-muted)">0 chars</span>
            </div>
            <pre id="contextPreview" class="context-preview">Run a search to prepare grounded context.</pre>
            <div style="display:flex;gap:8px;margin-bottom:12px">
              <button id="copyBtn" type="button" class="primary sm" style="flex:1" disabled>Copy context</button>
            </div>
            <div class="export-grid">
              <button id="downloadJsonBtn" type="button" class="sm" disabled>Evidence JSON</button>
              <button id="downloadPapersBtn" type="button" class="sm" disabled>Papers CSV</button>
              <button id="downloadEdgesBtn" type="button" class="sm" disabled>Relationships CSV</button>
              <button id="downloadContextBtn" type="button" class="sm" disabled>Context Markdown</button>
              <button id="downloadBibtexBtn" type="button" class="sm" disabled style="grid-column:1 / -1">BibTeX (.bib)</button>
            </div>
          </div>
        </div>

        <a class="nav-text-link" href="/readme?lang=zh">Docs</a>
        <a class="nav-text-link" href="/api/docs">API</a>
      </div>
    </header>

    <div class="subbar">
      <div class="subbar-left">
        <div id="summaryLine" class="summary-line">Ready</div>
        <div id="filterBar" class="filter-bar"></div>
        <div id="toast" class="toast" role="alert" aria-live="polite"></div>
      </div>
      <div class="subbar-right" aria-label="Sample lineages">
        <button type="button" class="topic-pill" data-quick-query="efficient attention">Attention</button>
        <button type="button" class="topic-pill" data-quick-query="ConvNeXt ResNet VGG">Vision backbones</button>
        <button type="button" class="topic-pill" data-quick-query="LoRA QLoRA DoRA Adapter">PEFT / LoRA</button>
        <button type="button" class="topic-pill" data-quick-query="RLHF DPO GRPO">RLHF / GRPO</button>
        <button type="button" class="topic-pill" data-quick-query="Transformer VGG Adapter RLHF" data-quick-deep="1">Full atlas</button>
      </div>
    </div>

    <div class="workspace">
      <section class="graph-pane" aria-label="Methodology evolution graph">
        <div id="pathBar" class="path-bar">
          <strong>Trace path</strong>
          <select id="pathFromSelect" aria-label="Path start paper"></select>
          <span>→</span>
          <select id="pathToSelect" aria-label="Path end paper"></select>
          <select id="pathDirSelect" aria-label="Path direction">
            <option value="evolution">Evolution (older → newer)</option>
            <option value="ancestry">Ancestry (newer → older)</option>
            <option value="both">Any connection</option>
          </select>
          <button id="runPathBtn" type="button" class="primary sm">Find path</button>
          <button id="clearPathBtn" type="button" class="ghost sm">Clear</button>
        </div>

        <div id="graphStage" class="graph-stage">
          <svg id="graphSvg" aria-label="Interactive methodology evolution graph">
            <defs>
              <marker id="arrow-improves" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="5.8" markerHeight="5.8" orient="auto-start-reverse">
                <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#3b6fe0"></path>
              </marker>
              <marker id="arrow-extends" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="5.8" markerHeight="5.8" orient="auto-start-reverse">
                <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#249688"></path>
              </marker>
              <marker id="arrow-replaces" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="5.8" markerHeight="5.8" orient="auto-start-reverse">
                <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#d97706"></path>
              </marker>
              <marker id="arrow-compares" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="5.6" markerHeight="5.6" orient="auto-start-reverse">
                <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#8b97a8"></path>
              </marker>
              <marker id="arrow-active" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="6.4" markerHeight="6.4" orient="auto-start-reverse">
                <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#1d4ed8"></path>
              </marker>
            </defs>
            <g id="layerGuides"></g>
            <g id="graphViewport">
              <g id="layerEdges"></g>
              <g id="layerNodes"></g>
              <g id="layerEdgeLabels"></g>
            </g>
          </svg>
          <div id="graphTooltip" class="graph-tooltip"></div>
          <div id="graphEmpty" class="graph-empty">Search a topic or method to map how papers build on one another.</div>
          <div id="loadingShade" class="loading-shade">Loading graph…</div>

          <div class="graph-footer">
            <div class="graph-key">
              <span class="key-line" style="color:#3b6fe0"><i></i>Improves</span>
              <span class="key-line" style="color:#249688"><i></i>Extends</span>
              <span class="key-line" style="color:#d97706"><i></i>Replaces / Adapts</span>
              <span class="key-line" style="color:#8b97a8"><i class="dashed"></i>Compares</span>
            </div>
            <div class="canvas-tools">
              <button id="togglePathBarBtn" type="button" title="Trace path between two papers">Path</button>
              <button id="zoomOutBtn" type="button" title="Zoom out (-)">−</button>
              <button id="zoomFitBtn" type="button" title="Fit to view (0)">Fit</button>
              <button id="zoomInBtn" type="button" title="Zoom in (+)">+</button>
              <button id="focusBtn" type="button" title="Focus graph (F)">Focus</button>
            </div>
          </div>
        </div>
      </section>

      <aside class="reader" aria-label="Evidence reader">
        <div id="readerBrowser" style="display:flex;flex-direction:column;height:100%;min-height:0">
          <div class="reader-tabs" role="tablist">
            <button type="button" data-tab="papers" class="is-active" role="tab">Papers <span id="cntPapers"></span></button>
            <button type="button" data-tab="edges" role="tab">Links <span id="cntEdges"></span></button>
            <button type="button" data-tab="methods" role="tab">Methods <span id="cntMethods"></span></button>
            <button type="button" data-tab="timeline" role="tab">Timeline</button>
          </div>
          <div class="reader-search">
            <input id="listFilter" placeholder="Filter visible results…" autocomplete="off" />
          </div>
          <div id="readerList" class="reader-body"></div>
        </div>

        <div id="readerDetail" class="reader-body" style="display:none">
          <div class="detail-view">
            <button id="detailBackBtn" type="button" class="ghost sm detail-back">← All results</button>
            <h2 id="detailTitle" class="detail-title"></h2>
            <div id="detailMeta" class="detail-meta"></div>
            <div id="detailActions" class="detail-actions">
              <button id="openNeighborhoodBtn" type="button" class="sm">Neighborhood</button>
              <button id="openAncestryBtn" type="button" class="sm">Earlier work</button>
              <button id="openBranchBtn" type="button" class="sm">Later work</button>
              <button id="detailTraceBtn" type="button" class="sm">Trace path</button>
            </div>
            <div id="detailContent"></div>
          </div>
        </div>
      </aside>
    </div>
  </div>

  <script>
    const $ = (id) => document.getElementById(id);
    const SVG_NS = 'http://www.w3.org/2000/svg';
    const HOSTED_ONLY_MODE = false;
    const STATIC_PRESETS_URL = '';
    const DEFAULT_HOSTED_API = 'https://intern-atlas.opendatalab.org.cn/api';

    const REL_LABELS = {
      extends: 'Extends',
      improves: 'Improves',
      replaces: 'Replaces',
      adapts: 'Adapts',
      combines: 'Combines',
      uses_component: 'Uses component',
      compares: 'Compares',
    };
    const humanRel = (v) => REL_LABELS[v] || String(v || 'Link').replace(/_/g, ' ');
    const humanDim = (v) => String(v || '').replace(/_/g, ' ');
    function relTone(edgeType) {
      if (edgeType === 'improves') return 'improves';
      if (edgeType === 'replaces' || edgeType === 'adapts') return 'replaces';
      if (edgeType === 'compares') return 'compares';
      return 'extends';
    }

    const modePresets = {
      light: { maxPapers: 12, maxEdges: 18, depth: 0 },
      balanced: { maxPapers: 24, maxEdges: 50, depth: 1 },
      deep: { maxPapers: 100, maxEdges: 300, depth: 2 },
    };

    const state = {
      corpusStats: null,
      evidence: null,
      papers: {},
      edges: [],
      overlayPapers: {},
      overlayEdges: [],
      selection: null, // null | { kind: 'paper', id } | { kind: 'edge', key }
      activeMethod: null,
      activeTab: 'papers',
      pathEdges: [],
      pathNodeIds: new Set(),
      pathEdgeKeys: new Set(),
      pathMeta: null,
      history: [],
      mode: 'balanced',
      source: 'local',
      resultSource: null,
      view: 'empty',
      neighborhood: null,
      busy: false,
      reqSeq: 0,
      lastLatencyMs: null,
      // Graph world positions & screen camera
      worldPos: {},
      yearCols: [],
      cam: { x: 0, y: 0, k: 1 },
      nodeEls: new Map(),
      edgeEls: new Map(),
      edgeLabelEls: new Map(),
      hoveredId: null,
    };

    const edgeKeyOf = (e) => `${e.source_paper_id}->${e.target_paper_id}`;
    const allPapersMap = () => ({ ...state.overlayPapers, ...state.papers });
    const allEdgesList = () => {
      const seen = new Set();
      const out = [];
      for (const e of [...state.edges, ...state.overlayEdges]) {
        const k = edgeKeyOf(e);
        if (seen.has(k)) continue;
        seen.add(k);
        out.push(e);
      }
      return out;
    };

    async function api(path, opts = {}) {
      const res = await fetch(path, {
        headers: { 'Content-Type': 'application/json' },
        ...opts,
      });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`API ${res.status}: ${text.slice(0, 200)}`);
      }
      return res.json();
    }

    function escapeHtml(value) {
      return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;',
      }[ch]));
    }

    function short(text, n = 140) {
      const s = String(text || '');
      return s.length > n ? s.slice(0, n - 1) + '…' : s;
    }

    const GENERIC_METHOD_NAMES = new Set([
      'adam', 'adamw', 'attention', 'attention mechanism', 'batch normalization',
      'convolutional neural network', 'deep learning', 'image', 'layer normalization',
      'multilayer perceptron', 'neural network', 'neural networks', 'positional encoding',
      'reinforcement learning', 'sgd', 'softmax', 'transformer',
    ]);

    function shortMethodTitle(paper) {
      const methods = paper.methods || [];
      const intro = methods.find((m) => m.relationship === 'introduces');
      if (intro?.canonical_name) return intro.canonical_name;
      const t = String(paper.title || paper.paper_id || '').trim();
      const colon = t.indexOf(':');
      if (colon > 1 && colon <= 26) return t.slice(0, colon).trim();
      const tLc = t.toLowerCase();
      const titleMatched = methods.find((m) => {
        const cn = String(m.canonical_name || '').trim();
        return cn.length >= 3 && !GENERIC_METHOD_NAMES.has(cn.toLowerCase()) && tLc.includes(cn.toLowerCase());
      });
      if (titleMatched?.canonical_name) return titleMatched.canonical_name;
      if (t) return short(t, 26);
      return methods[0]?.canonical_name || String(paper.paper_id || 'Paper');
    }

    function formatConfidence(v) {
      const n = Number(v || 0);
      return n ? n.toFixed(2) : '—';
    }

    function showMessage(msg) {
      $('toast').textContent = msg ? String(msg.message || msg) : '';
    }

    function setBusy(v) {
      state.busy = v;
      $('runBtn').disabled = v;
      $('loadingShade').style.display = v ? 'grid' : 'none';
      updateExportButtons();
    }

    function closePopovers() {
      $('filtersPopover').classList.remove('is-open');
      $('exportPopover').classList.remove('is-open');
      $('suggestions').classList.remove('is-open');
    }

    function pushHistory() {
      if (!Object.keys(state.papers).length) return;
      state.history.push({
        evidence: state.evidence,
        papers: { ...state.papers },
        edges: [...state.edges],
        selection: state.selection ? { ...state.selection } : null,
        activeMethod: state.activeMethod,
        resultSource: state.resultSource,
        view: state.view,
        neighborhood: state.neighborhood ? { ...state.neighborhood } : null,
        worldPos: JSON.parse(JSON.stringify(state.worldPos)),
        cam: { ...state.cam },
        query: $('query').value,
      });
      if (state.history.length > 20) state.history.shift();
      $('backBtn').disabled = state.history.length === 0;
    }

    function popHistory() {
      const prev = state.history.pop();
      $('backBtn').disabled = state.history.length === 0;
      if (!prev) return;
      state.evidence = prev.evidence;
      state.papers = prev.papers;
      state.edges = prev.edges;
      state.overlayPapers = {};
      state.overlayEdges = [];
      state.selection = prev.selection;
      state.activeMethod = prev.activeMethod;
      state.resultSource = prev.resultSource;
      state.view = prev.view;
      state.neighborhood = prev.neighborhood;
      state.worldPos = prev.worldPos;
      state.cam = prev.cam;
      clearPath(false);
      $('query').value = prev.query;
      renderAll(false);
    }

    function setMode(mode, applyPreset = true) {
      state.mode = modePresets[mode] ? mode : 'balanced';
      document.querySelectorAll('[data-mode]').forEach((b) => {
        b.classList.toggle('is-active', b.dataset.mode === state.mode);
      });
      if (applyPreset) {
        const p = modePresets[state.mode];
        $('maxPapers').value = p.maxPapers;
        $('maxEdges').value = p.maxEdges;
        $('depth').value = p.depth;
      }
    }

    const clientRemoteCache = new Map();
    const clientInflight = new Map();
    let staticPresetsPromise = null;

    function normalizeHostedBaseUrl(rawUrl) {
      const cleaned = String(rawUrl || '').trim().replace(/\/+$/, '');
      if (!cleaned) return DEFAULT_HOSTED_API;
      try {
        const u = new URL(cleaned);
        const p = u.pathname.replace(/\/+$/, '');
        u.pathname = (!p || p === '/') ? '/api' : p;
        u.search = '';
        u.hash = '';
        return u.toString().replace(/\/+$/, '');
      } catch {
        return cleaned;
      }
    }

    function directHostedHeaders(hasBody = false) {
      const h = {};
      if (hasBody) h['Content-Type'] = 'application/json';
      const k = $('remoteApiKey').value.trim();
      if (k) h['Authorization'] = `Bearer ${k}`;
      return h;
    }

    async function directHostedFetch(path, opts = {}) {
      const base = normalizeHostedBaseUrl($('remoteBaseUrl').value);
      const hasBody = Boolean(opts.body);
      const res = await fetch(`${base}${path}`, {
        headers: directHostedHeaders(hasBody),
        ...opts,
      });
      if (!res.ok) {
        const txt = await res.text();
        throw new Error(`Hosted API ${res.status}: ${txt.slice(0, 180)}`);
      }
      return res.json();
    }

    /* Direct-CORS smart Hosted query planner & subgraph hydrator (for static GitHub Pages) */
    const JS_GENERIC_MODIFIERS = new Set([
      'a','an','and','based','better','by','deep','efficient','exact','fast','faster','for','from',
      'general','high','improved','in','large','modern','neural','new','of','on','optimal','over',
      'scalable','simple','to','towards','unified','using','via','with',
    ]);
    const JS_HEAD_NOUNS = new Set([
      'adaptation','alignment','architecture','attention','backbone','backbones','learning','mechanism',
      'model','models','network','networks','optimization','pretraining','reasoning','search','serving',
      'training','transformer','transformers','tuning',
    ]);
    const JS_VERSION_RE = /^(?:v?\d+(?:\.\d+)?|xl|xxl|tiny|small|base|large)$/i;

    function isMalformedHostedStub(pid, p) {
      const isStub = String(pid).startsWith('stub:') || String(p?.status || '').toLowerCase() === 'stub';
      if (!isStub) return false;
      const title = String(p?.title || '').trim();
      if (title.length < 8 || title.length > 220) return true;
      if (/^(?:fig(?:ure)?\.?\s*\d+|table\s*\d+|alg(?:orithm)?\.?\s*\d+|sec(?:tion)?\.?\s*\d+|appendix\b|\d+[\.\)]?\s+[a-z])/i.test(title)) return true;
      if (/(?:\bet\s+al\.,?\s*20\d\d\b|[†‡±]|\d+\.\d+\s*[–\-—]\s*|\bwhile\s+the\b|\brespectively\s*\.?$|\bare\s+reference\s+ones\b|\bconfidence\s+distributions\s+of\b)/i.test(title)) return true;
      if ((title.match(/\b\d+\.\d+\b/g) || []).length >= 2) return true;
      return false;
    }

    function cleanHostedVenue(venue, year) {
      let raw = String(venue || '').trim();
      if (!raw) return '';
      raw = raw.replace(/^(?:Conference|Journal|Workshop)\s+/i, '').trim();
      if (year && raw.endsWith(` ${year}`)) raw = raw.slice(0, -String(year).length).trim();
      return raw;
    }

    function hydrateHostedSubgraphJs(raw) {
      if (!raw || typeof raw !== 'object') return { papers: {}, methods: {}, edges: [] };
      const methodLookup = {};
      if (Array.isArray(raw.methods)) {
        raw.methods.forEach((m) => { if (m?.method_id) methodLookup[m.method_id] = m; });
      } else if (raw.methods && typeof raw.methods === 'object') {
        Object.assign(methodLookup, raw.methods);
      }
      const papersIter = Array.isArray(raw.papers)
        ? raw.papers.map((p) => [String(p?.paper_id || ''), p])
        : Object.entries(raw.papers || {});

      const tempPapers = {};
      for (const [pid, p] of papersIter) {
        if (!pid || !p || isMalformedHostedStub(pid, p)) continue;
        const pc = { ...p, paper_id: pid, venue: cleanHostedVenue(p.venue, p.year) };
        if (!Array.isArray(pc.methods) || !pc.methods.length) {
          const tLc = String(pc.title || '').toLowerCase();
          const ranked = (pc.method_ids || []).map((mid) => {
            const mi = methodLookup[String(mid)] || {};
            const cname = mi.canonical_name || String(mid).replace(/_/g, ' ').trim();
            if (!cname) return null;
            const isOrigin = mi.origin_paper_id === pid;
            const aliases = [cname, ...(mi.aliases || [])];
            const inTitle = aliases.some((a) => String(a).length >= 3 && tLc.includes(String(a).toLowerCase()));
            const isGen = GENERIC_METHOD_NAMES.has(cname.toLowerCase());
            const prio = isOrigin ? 2 : (inTitle && !isGen ? 1 : (!isGen ? 0 : -1));
            return [prio, { method_id: String(mid), canonical_name: cname, relationship: isOrigin ? 'introduces' : 'uses', description: mi.description || '' }];
          }).filter(Boolean).sort((a, b) => b[0] - a[0]);
          pc.methods = ranked.map((r) => r[1]);
        }
        tempPapers[pid] = pc;
      }

      // Deduplicate preprint + published conference editions
      const editionScore = (pid, p) => [
        (pid.startsWith('stub:') || String(p.status || '').toLowerCase() === 'stub') ? 0 : 1,
        (p.venue && !String(p.venue).toLowerCase().startsWith('arxiv')) ? 1 : 0,
        Number(p.citation_count || 0),
      ];
      const sortedEntries = Object.entries(tempPapers).sort((a, b) => {
        const sa = editionScore(a[0], a[1]);
        const sb = editionScore(b[0], b[1]);
        return (sb[0] - sa[0]) || (sb[1] - sa[1]) || (sb[2] - sa[2]);
      });
      const titleGroups = new Map();
      const idRemap = new Map();
      const papersOut = {};
      for (const [pid, p] of sortedEntries) {
        const tnorm = String(p.title || '').toLowerCase().replace(/[^a-z0-9]+/g, '');
        if (tnorm.length >= 22 && titleGroups.has(tnorm)) {
          idRemap.set(pid, titleGroups.get(tnorm));
          continue;
        }
        if (tnorm.length >= 22) titleGroups.set(tnorm, pid);
        papersOut[pid] = p;
      }

      const seenEdges = new Set();
      const edgesOut = [];
      for (const e of (raw.edges || raw.evolution_edges || raw.method_edges || [])) {
        if (!e) continue;
        const src = idRemap.get(String(e.source_paper_id || e.source_id || '').trim()) || String(e.source_paper_id || e.source_id || '').trim();
        const tgt = idRemap.get(String(e.target_paper_id || e.target_id || '').trim()) || String(e.target_paper_id || e.target_id || '').trim();
        const et = String(e.edge_type || '').trim();
        if (!src || !tgt || src === tgt || et === 'background') continue;
        if (!papersOut[src] || !papersOut[tgt]) continue;
        const ek = `${src}->${tgt}`;
        if (seenEdges.has(ek)) continue;
        seenEdges.add(ek);
        edgesOut.push({
          ...e,
          source_paper_id: src,
          target_paper_id: tgt,
          dimension: e.dimension || (Array.isArray(e.dimensions) && e.dimensions[0] ? String(e.dimensions[0]) : ''),
          confidence: Number(e.confidence || 0.75) || 0.75,
        });
      }
      const centerId = idRemap.get(String(raw.center_id || '')) || raw.center_id || null;
      return { papers: papersOut, methods: methodLookup, edges: edgesOut, center_id: centerId };
    }

    function planHostedQueryShardsJs(query) {
      let norm = String(query || '').trim()
        .replace(/\blong\s+context\b/gi, 'long-context')
        .replace(/\bmulti\s+head\b/gi, 'multi-head')
        .replace(/\bself\s+attention\b/gi, 'self-attention')
        .replace(/\bcross\s+attention\b/gi, 'cross-attention')
        .replace(/\bflash\s+attention\b/gi, 'FlashAttention')
        .replace(/\bgrouped\s+query\b/gi, 'grouped-query')
        .replace(/\bmulti\s+query\b/gi, 'multi-query')
        .replace(/\blow\s+rank\b/gi, 'low-rank')
        .replace(/\bparameter\s+efficient\b/gi, 'parameter-efficient');
      const rawToks = norm.split(/\s+/).map((t) => t.replace(/^[,;:/]+|[,;:/]+$/g, '')).filter(Boolean);
      if (!rawToks.length) return [String(query || '').trim()];
      const tokens = [];
      for (const tok of rawToks) {
        if (tokens.length && JS_VERSION_RE.test(tok)) tokens[tokens.length - 1] += ` ${tok}`;
        else tokens.push(tok);
      }
      const isProper = (t) => {
        const c = t.replace(/^[,;:/()]+|[,;:/()]+$/g, '');
        if (c.length < 2 || JS_GENERIC_MODIFIERS.has(c.toLowerCase()) || JS_HEAD_NOUNS.has(c.toLowerCase())) return false;
        return /[A-Z]/.test(c.slice(1)) || (c === c.toUpperCase() && c.length >= 2) || (/[A-Z]/.test(c[0]) && c.length >= 3);
      };
      if (tokens.length === 1) return tokens;
      if (tokens.length === 2) {
        if (JS_HEAD_NOUNS.has(tokens[1].toLowerCase()) || JS_GENERIC_MODIFIERS.has(tokens[0].toLowerCase())) return [`${tokens[0]} ${tokens[1]}`];
        if (isProper(tokens[0]) && isProper(tokens[1])) return tokens;
        return [`${tokens[0]} ${tokens[1]}`];
      }
      const proper = [];
      const seen = new Set();
      for (const t of tokens) {
        const k = t.toLowerCase();
        if (!seen.has(k) && (isProper(t) || t.includes('-'))) { seen.add(k); proper.push(t); }
      }
      if (proper.length >= 2) return proper.slice(0, 4);
      const meaningful = tokens.filter((t) => !JS_GENERIC_MODIFIERS.has(t.toLowerCase()));
      if (!meaningful.length) return [tokens.slice(0, 2).join(' ')];
      if (meaningful.length <= 2) {
        if (meaningful.length === 2 && (meaningful[0].includes('-') || meaningful[1].includes('-'))) return meaningful;
        return [meaningful.join(' ')];
      }
      return [meaningful[0], meaningful.slice(-2).join(' ')];
    }

    function pickAnchorPaperIdJs(term, candidates) {
      const clean = String(term || '').trim().toLowerCase();
      const norm = clean.replace(/[^a-z0-9]+/g, '');
      if (!norm) return null;
      let bestId = null;
      let bestScore = -1;
      for (const p of (candidates || [])) {
        const pid = String(p?.paper_id || '').trim();
        if (!pid || isMalformedHostedStub(pid, p)) continue;
        const title = String(p?.title || '').trim();
        const tLc = title.toLowerCase();
        const prefix = tLc.split(':')[0].split(' - ')[0].trim().replace(/[^a-z0-9]+/g, '');
        let score = 0;
        if (prefix === norm || tLc.startsWith(`${clean}:`) || tLc.startsWith(`${clean} `)) score += 50;
        else if (norm.length >= 4 && prefix.includes(norm)) score += 30;
        else if (tLc.replace(/[^a-z0-9]+/g, '').includes(norm)) score += 10;
        if (score <= 0) continue;
        if (!pid.startsWith('stub:') && String(p?.status || 'full').toLowerCase() !== 'stub') score += 15;
        score += Math.min(8, Number(p?.citation_count || 0) / 100);
        if (score > bestScore) { bestScore = score; bestId = pid; }
      }
      return bestScore >= 20 ? bestId : null;
    }

    async function resolveSingleShardDirect(term, maxNodes, depth) {
      const clean = String(term || '').trim();
      const words = clean.split(/\s+/);
      const norm = clean.toLowerCase().replace(/[^a-z0-9]+/g, '');
      const shouldProbe = norm.length >= 3
        && (words.length === 1 || clean.includes(':') || (words.length === 2 && JS_VERSION_RE.test(words[1])))
        && !JS_HEAD_NOUNS.has(clean.toLowerCase());
      if (shouldProbe) {
        let mHits = [];
        try { mHits = await directHostedFetch(`/methods?q=${encodeURIComponent(clean)}&limit=5`); } catch {}
        const matched = (mHits || []).some((m) => {
          const names = [m?.canonical_name, m?.method_id, ...(m?.aliases || [])].filter(Boolean);
          return names.some((n) => {
            const nn = String(n).toLowerCase().replace(/[^a-z0-9]+/g, '');
            return nn && (nn.includes(norm) || (nn.length >= 3 && norm.includes(nn)));
          });
        });
        if (!matched) {
          let pHits = [];
          try { pHits = await directHostedFetch(`/papers/search?q=${encodeURIComponent(clean)}&limit=8`); } catch {}
          const anchorId = pickAnchorPaperIdJs(clean, pHits);
          if (anchorId) {
            const nbDepth = depth >= 2 ? 2 : 1;
            const rawNb = await directHostedFetch(`/papers/${encodeURIComponent(anchorId)}/neighborhood?depth=${nbDepth}&limit=${maxNodes}`);
            const sg = hydrateHostedSubgraphJs(rawNb);
            sg.center_id = sg.center_id || anchorId;
            return sg;
          }
        }
      }
      const rawQ = await directHostedFetch('/query', { method: 'POST', body: JSON.stringify({ query: clean, max_nodes: maxNodes }) });
      const sg = hydrateHostedSubgraphJs(rawQ);
      if (!sg.center_id) {
        const anchorId = pickAnchorPaperIdJs(clean, Object.values(sg.papers || {}));
        if (anchorId) sg.center_id = anchorId;
      }
      return sg;
    }

    async function loadStaticPresets() {
      if (!STATIC_PRESETS_URL) return null;
      if (!staticPresetsPromise) {
        staticPresetsPromise = fetch(STATIC_PRESETS_URL)
          .then((r) => (r.ok ? r.json() : null))
          .catch(() => null);
      }
      return staticPresetsPromise;
    }

    async function directHostedEvidenceContext(payload) {
      const usingDefaultHost = !$('remoteBaseUrl').value.trim()
        || normalizeHostedBaseUrl($('remoteBaseUrl').value) === DEFAULT_HOSTED_API;
      const hasCustomFilters = Boolean(payload.year_from || payload.year_to || payload.edge_type || payload.method);
      if (usingDefaultHost && !hasCustomFilters && payload.mode === 'balanced') {
        const presets = await loadStaticPresets();
        const key = String(payload.query || '').trim().toLowerCase();
        if (presets && presets[key]) {
          return presets[key];
        }
      }

      const maxPapers = Math.max(1, Math.min(100, Number(payload.max_papers || 24)));
      const maxEdges = Math.max(0, Math.min(300, Number(payload.max_edges || 50)));
      const depth = Number(payload.depth ?? 1);
      const focus = payload.method && !payload.query.toLowerCase().includes(payload.method.toLowerCase())
        ? `${payload.query} ${payload.method}`.trim()
        : payload.query;
      const oversample = Math.min(80, Math.max(maxPapers + 8, Math.round(maxPapers * 1.4)));
      const shards = planHostedQueryShardsJs(focus);

      let sg;
      if (shards.length <= 1) {
        sg = await resolveSingleShardDirect(shards[0] || focus, oversample, depth);
      } else {
        const perShard = Math.max(8, Math.min(32, Math.ceil(oversample / shards.length) + 4));
        const parts = await Promise.all(shards.map((s) => resolveSingleShardDirect(s, perShard, 1).catch(() => ({ papers: {}, methods: {}, edges: [] }))));
        const mergedPapers = {};
        const mergedEdges = [];
        const seen = new Set();
        for (const pt of parts) {
          Object.assign(mergedPapers, pt.papers || {});
          for (const e of (pt.edges || [])) {
            const k = `${e.source_paper_id}->${e.target_paper_id}`;
            if (!seen.has(k)) { seen.add(k); mergedEdges.push(e); }
          }
        }
        sg = { papers: mergedPapers, edges: mergedEdges, center_id: null };
      }

      // Filter & rank
      const papersMap = sg.papers || {};
      const methodLc = String(payload.method || '').trim().toLowerCase();
      const filteredIds = new Set();
      for (const [pid, p] of Object.entries(papersMap)) {
        const yr = Number(p.year);
        if (payload.year_from && (!yr || yr < payload.year_from)) continue;
        if (payload.year_to && (!yr || yr > payload.year_to)) continue;
        if (methodLc) {
          const mStr = (p.methods || []).map((m) => m.canonical_name).join(' ').toLowerCase();
          if (!mStr.includes(methodLc) && !String(p.title || '').toLowerCase().includes(methodLc)) continue;
        }
        filteredIds.add(pid);
      }
      const etLc = String(payload.edge_type || '').trim().toLowerCase();
      const prioMap = { improves: 3, extends: 3, replaces: 3, adapts: 3, combines: 2, uses_component: 2, compares: 0 };
      const candEdges = (sg.edges || []).filter((e) =>
        filteredIds.has(e.source_paper_id) && filteredIds.has(e.target_paper_id)
        && (!etLc || String(e.edge_type || '').toLowerCase() === etLc)
      ).sort((a, b) => ((prioMap[b.edge_type] ?? 1) - (prioMap[a.edge_type] ?? 1)) || (b.confidence - a.confidence));

      const centerId = String(sg.center_id || '');
      const centerNbrs = new Set();
      const deg = {};
      for (const e of candEdges) {
        deg[e.source_paper_id] = (deg[e.source_paper_id] || 0) + 1;
        deg[e.target_paper_id] = (deg[e.target_paper_id] || 0) + 1;
        if (centerId && e.source_paper_id === centerId) centerNbrs.add(e.target_paper_id);
        if (centerId && e.target_paper_id === centerId) centerNbrs.add(e.source_paper_id);
      }
      const qTerms = String(payload.query || '').toLowerCase().split(/[\s\-_/]+/).filter((t) => t.length >= 2 && !JS_GENERIC_MODIFIERS.has(t));
      const seedIds = new Set();
      const scored = [...filteredIds].map((pid) => {
        const p = papersMap[pid];
        const hay = `${p.title || ''} ${(p.methods || []).map((m) => m.canonical_name).join(' ')}`.toLowerCase();
        const hits = qTerms.filter((t) => hay.includes(t)).length;
        if (hits > 0 || pid === centerId) seedIds.add(pid);
        const isStub = pid.startsWith('stub:') || String(p.status || '').toLowerCase() === 'stub';
        const s = (pid === centerId ? 1000 : 0) + (centerNbrs.has(pid) ? 14 : 0) + hits * 5 + (deg[pid] || 0) * 2.5 - (isStub ? 7 : 0);
        return [s, pid];
      }).sort((a, b) => b[0] - a[0]);

      let keptIds = new Set(scored.slice(0, maxPapers).map((x) => x[1]));
      const rawKept = candEdges.filter((e) => keptIds.has(e.source_paper_id) && keptIds.has(e.target_paper_id));
      let keptEdges;
      if (!etLc) {
        const lin = rawKept.filter((e) => e.edge_type !== 'compares');
        const cmp = rawKept.filter((e) => e.edge_type === 'compares');
        const cov = new Set();
        lin.forEach((e) => { cov.add(e.source_paper_id); cov.add(e.target_paper_id); });
        const ess = [];
        const ext = [];
        for (const e of cmp) {
          if (!cov.has(e.source_paper_id) || !cov.has(e.target_paper_id)) {
            ess.push(e); cov.add(e.source_paper_id); cov.add(e.target_paper_id);
          } else ext.push(e);
        }
        keptEdges = [...lin, ...ess, ...ext.slice(0, lin.length >= 6 ? 4 : maxEdges)].slice(0, maxEdges);
      } else {
        keptEdges = rawKept.slice(0, maxEdges);
      }
      if (keptEdges.length) {
        const en = new Set();
        keptEdges.forEach((e) => { en.add(e.source_paper_id); en.add(e.target_paper_id); });
        keptIds = new Set([...keptIds].filter((id) => en.has(id) || seedIds.has(id)));
      }
      const papersList = scored.filter(([, id]) => keptIds.has(id)).map(([, id]) => ({
        ...papersMap[id],
        evidence_role: seedIds.has(id) ? 'seed' : 'context',
      }));
      const timeline = [...papersList].sort((a, b) => (a.year || 9999) - (b.year || 9999)).map((p) => ({
        year: p.year,
        paper_id: p.paper_id,
        title: p.title || p.paper_id,
        evidence_role: p.evidence_role,
        methods: (p.methods || []).map((m) => m.canonical_name).filter(Boolean),
      }));
      return {
        query: payload.query,
        source: 'hosted',
        papers: papersList,
        method_edges: keptEdges,
        timeline,
        suggested_prompt_context: '',
        counts: { papers: papersList.length, method_edges: keptEdges.length },
        parameters: {
          mode: payload.mode,
          depth,
          max_papers: maxPapers,
          max_edges: maxEdges,
          year_from: payload.year_from ?? null,
          year_to: payload.year_to ?? null,
          edge_type: payload.edge_type ?? null,
          method: payload.method ?? null,
        },
      };
    }

    async function cachedPostApi(endpoint, bodyObj, useCache = false) {
      const serialized = JSON.stringify(bodyObj);
      const runCall = () => {
        if (HOSTED_ONLY_MODE) {
          if (endpoint === '/api/v1/remote/evidence/context') return directHostedEvidenceContext(bodyObj);
          if (endpoint.startsWith('/api/v1/remote/papers/')) {
            const kind = endpoint.split('/').pop();
            return directHostedFetch(`/papers/${encodeURIComponent(bodyObj.paper_id)}/${kind}?depth=${bodyObj.depth}&limit=${bodyObj.limit}`)
              .then(hydrateHostedSubgraphJs);
          }
        }
        return api(endpoint, { method: 'POST', body: serialized });
      };
      if (!useCache) {
        return runCall();
      }
      const key = `${endpoint}|${serialized}`;
      if (clientRemoteCache.has(key)) {
        return clientRemoteCache.get(key);
      }
      if (clientInflight.has(key)) {
        return clientInflight.get(key);
      }
      const p = runCall()
        .then((res) => {
          clientRemoteCache.set(key, res);
          if (clientRemoteCache.size > 80) {
            const oldest = clientRemoteCache.keys().next().value;
            clientRemoteCache.delete(oldest);
          }
          return res;
        })
        .finally(() => {
          clientInflight.delete(key);
        });
      clientInflight.set(key, p);
      return p;
    }

    function prefetchHostedQuery(queryText, modeOverride = null) {
      const q = String(queryText || '').trim();
      if (!q) return;
      const m = modeOverride || state.mode;
      const preset = modePresets[m] || modePresets.balanced;
      const body = {
        query: q,
        mode: m,
        max_papers: preset.maxPapers,
        max_edges: preset.maxEdges,
        depth: preset.depth,
        include_prompt_context: $('includeContext').checked,
        ...remoteConfig(),
      };
      cachedPostApi('/api/v1/remote/evidence/context', body, true).catch(() => {});
    }

    function setSource(source, interactive = false) {
      const next = HOSTED_ONLY_MODE ? 'hosted' : (source === 'hosted' ? 'hosted' : 'local');
      const changed = state.source !== next;
      state.source = next;
      document.querySelectorAll('[data-source]').forEach((b) => {
        b.classList.toggle('is-active', b.dataset.source === state.source);
      });
      $('remoteSettings').classList.toggle('is-visible', state.source === 'hosted');
      if (state.source === 'hosted' && !HOSTED_ONLY_MODE) {
        const curQ = $('query').value.trim();
        api('/api/v1/remote/prewarm', {
          method: 'POST',
          body: JSON.stringify({ queries: curQ ? [curQ] : [], ...remoteConfig() }),
        }).catch(() => {});
      }
      if (interactive && changed && $('query').value.trim()) {
        runEvidenceSearch();
      }
    }

    function remoteConfig() {
      const out = {};
      const base_url = $('remoteBaseUrl').value.trim();
      const api_key = $('remoteApiKey').value.trim();
      if (base_url) out.base_url = base_url;
      if (api_key) out.api_key = api_key;
      return out;
    }

    function readNumber(id, label, min, max, fallback) {
      const raw = $(id).value.trim();
      if (!raw) return fallback;
      const n = Number(raw);
      if (!Number.isInteger(n) || n < min || n > max) {
        throw new Error(`${label} must be between ${min} and ${max}.`);
      }
      return n;
    }

    function buildEvidencePayload() {
      const query = $('query').value.trim();
      if (!query) throw new Error('Enter a search query.');
      const yearFrom = readNumber('yearFrom', 'Year from', 1900, 2100, null);
      const yearTo = readNumber('yearTo', 'Year to', 1900, 2100, null);
      if (yearFrom !== null && yearTo !== null && yearFrom > yearTo) {
        throw new Error('Year from cannot exceed Year to.');
      }
      const payload = {
        query,
        mode: state.mode,
        max_papers: readNumber('maxPapers', 'Max papers', 1, 100, 24),
        max_edges: readNumber('maxEdges', 'Max links', 0, 300, 50),
        depth: readNumber('depth', 'Depth', 0, 4, 1),
        include_prompt_context: $('includeContext').checked,
      };
      if (yearFrom !== null) payload.year_from = yearFrom;
      if (yearTo !== null) payload.year_to = yearTo;
      const edgeType = $('edgeType').value.trim();
      const method = $('methodFilter').value.trim();
      if (edgeType) payload.edge_type = edgeType;
      if (method) payload.method = method;
      return payload;
    }

    async function runEvidenceSearch() {
      closePopovers();
      showMessage('');
      let payload;
      try {
        payload = buildEvidencePayload();
      } catch (err) {
        showMessage(err);
        return;
      }
      const seq = ++state.reqSeq;
      pushHistory();
      setBusy(true);
      try {
        const endpoint = state.source === 'hosted'
          ? '/api/v1/remote/evidence/context'
          : '/api/v1/evidence/context';
        const body = state.source === 'hosted' ? { ...payload, ...remoteConfig() } : payload;
        const t0 = performance.now();
        const data = await cachedPostApi(endpoint, body, state.source === 'hosted');
        if (seq !== state.reqSeq) return;
        state.lastLatencyMs = Math.max(1, Math.round(performance.now() - t0));
        state.evidence = data;
        state.papers = Object.fromEntries((data.papers || []).map((p) => [p.paper_id, p]));
        state.edges = data.method_edges || data.evolution_edges || data.edges || [];
        state.overlayPapers = {};
        state.overlayEdges = [];
        state.selection = null;
        state.activeMethod = null;
        state.resultSource = data.source === 'hosted' || state.source === 'hosted' ? 'hosted' : 'local';
        state.view = 'evidence';
        state.neighborhood = null;
        clearPath(false);
        renderAll(true);
      } catch (err) {
        if (seq === state.reqSeq) showMessage(err);
      } finally {
        if (seq === state.reqSeq) setBusy(false);
      }
    }

    async function openPaperSubgraph(kind) {
      if (state.selection?.kind !== 'paper') return;
      const centerId = state.selection.id;
      const center = allPapersMap()[centerId] || {};
      const seq = ++state.reqSeq;
      pushHistory();
      showMessage('');
      setBusy(true);
      try {
        const depth = Math.max(kind === 'neighborhood' ? 1 : 2, readNumber('depth', 'Depth', 0, 4, 1));
        const limit = Math.max(10, readNumber('maxPapers', 'Max papers', 1, 100, 60));
        const useHosted = state.resultSource === 'hosted';
        const remoteRoutes = {
          neighborhood: '/api/v1/remote/papers/neighborhood',
          ancestry: '/api/v1/remote/papers/ancestry',
          branch: '/api/v1/remote/papers/branch',
        };
        const t0 = performance.now();
        const sg = useHosted
          ? await cachedPostApi(
              remoteRoutes[kind] || remoteRoutes.neighborhood,
              { paper_id: centerId, depth, limit, ...remoteConfig() },
              true
            )
          : await api(`/api/v1/papers/${encodeURIComponent(centerId)}/${kind}?depth=${depth}&limit=${limit}`);
        if (seq !== state.reqSeq) return;
        state.lastLatencyMs = Math.max(1, Math.round(performance.now() - t0));
        state.evidence = null;
        state.papers = sg.papers || {};
        state.edges = sg.edges || [];
        state.overlayPapers = {};
        state.overlayEdges = [];
        state.selection = state.papers[centerId] ? { kind: 'paper', id: centerId } : null;
        state.activeMethod = null;
        state.view = 'neighborhood';
        state.neighborhood = { center_id: centerId, kind, title: center.title || centerId, depth };
        clearPath(false);
        renderAll(true);
      } catch (err) {
        if (seq === state.reqSeq) showMessage(err);
      } finally {
        if (seq === state.reqSeq) setBusy(false);
      }
    }

    async function runPathTrace(fromId, toId, direction = 'evolution') {
      if (!fromId || !toId || fromId === toId) {
        showMessage('Choose two different papers to trace a path.');
        return;
      }
      showMessage('');
      setBusy(true);
      try {
        const useHosted = state.resultSource === 'hosted';
        const t0 = performance.now();
        const fetchPath = (dir) => {
          if (HOSTED_ONLY_MODE) {
            return directHostedFetch(`/path?from_id=${encodeURIComponent(fromId)}&to_id=${encodeURIComponent(toId)}&direction=${encodeURIComponent(dir)}&max_depth=8`);
          }
          if (useHosted) {
            return api('/api/v1/remote/path', {
              method: 'POST',
              body: JSON.stringify({ from_id: fromId, to_id: toId, direction: dir, max_depth: 8, ...remoteConfig() }),
            });
          }
          return api(`/api/v1/path?from_id=${encodeURIComponent(fromId)}&to_id=${encodeURIComponent(toId)}&direction=${encodeURIComponent(dir)}&max_depth=8`);
        };
        let hops = await fetchPath(direction);

        // If directed search returns empty, retry in opposite direction when invoked via Shift+click
        if ((!Array.isArray(hops) || !hops.length) && direction === 'evolution') {
          const rev = await fetchPath('ancestry');
          if (Array.isArray(rev) && rev.length) {
            hops = rev;
            direction = 'ancestry';
            $('pathDirSelect').value = 'ancestry';
          }
        }

        const elapsedMs = Math.max(1, Math.round(performance.now() - t0));
        if (!Array.isArray(hops) || !hops.length) {
          clearPath(true);
          showMessage('No path found for the selected direction. Try "Any connection".');
          return;
        }

        // Fetch any intermediate papers missing from the current result set so the full path always renders
        const existing = allPapersMap();
        const missingIds = new Set();
        hops.forEach((h) => {
          if (!existing[h.source_paper_id]) missingIds.add(h.source_paper_id);
          if (!existing[h.target_paper_id]) missingIds.add(h.target_paper_id);
        });
        const newOverlays = {};
        if (missingIds.size) {
          await Promise.all([...missingIds].map(async (pid) => {
            try {
              const p = HOSTED_ONLY_MODE
                ? await directHostedFetch(`/papers/${encodeURIComponent(pid)}`)
                : useHosted
                  ? await api('/api/v1/remote/papers/detail', { method: 'POST', body: JSON.stringify({ paper_id: pid, ...remoteConfig() }) })
                  : await api(`/api/papers/${encodeURIComponent(pid)}`);
              newOverlays[pid] = p;
            } catch {
              newOverlays[pid] = { paper_id: pid, title: pid, methods: [] };
            }
          }));
        }

        state.overlayPapers = newOverlays;
        state.overlayEdges = hops;
        state.pathEdges = hops;
        state.pathNodeIds = new Set([fromId, toId]);
        state.pathEdgeKeys = new Set();
        hops.forEach((h) => {
          state.pathNodeIds.add(h.source_paper_id);
          state.pathNodeIds.add(h.target_paper_id);
          state.pathEdgeKeys.add(edgeKeyOf(h));
        });
        state.pathMeta = { fromId, toId, direction, elapsedMs, addedCount: Object.keys(newOverlays).length };
        $('pathBar').classList.add('is-open');
        $('pathFromSelect').value = fromId;
        $('pathToSelect').value = toId;
        state.selection = { kind: 'path' };
        rebuildGraph(Object.keys(newOverlays).length > 0);
        renderSummaryAndFilters();
        renderReader();
      } catch (err) {
        showMessage(err);
      } finally {
        setBusy(false);
      }
    }

    function clearPath(rerender = true) {
      state.overlayPapers = {};
      state.overlayEdges = [];
      state.pathEdges = [];
      state.pathNodeIds = new Set();
      state.pathEdgeKeys = new Set();
      state.pathMeta = null;
      if (state.selection?.kind === 'path') state.selection = null;
      if (rerender) {
        rebuildGraph(false);
        renderSummaryAndFilters();
        renderReader();
      }
    }

    function clearWorkspace() {
      state.evidence = null;
      state.papers = {};
      state.edges = [];
      state.overlayPapers = {};
      state.overlayEdges = [];
      state.selection = null;
      state.activeMethod = null;
      state.resultSource = null;
      state.view = 'empty';
      state.neighborhood = null;
      clearPath(false);
      renderAll(true);
    }

    function resetFilters() {
      $('query').value = HOSTED_ONLY_MODE ? 'FlashAttention' : 'efficient attention';
      $('yearFrom').value = '';
      $('yearTo').value = '';
      $('edgeType').value = '';
      $('methodFilter').value = '';
      $('includeContext').checked = true;
      setMode('balanced', true);
      setSource(HOSTED_ONLY_MODE ? 'hosted' : 'local');
      showMessage('');
      clearWorkspace();
    }

    async function loadStats() {
      const s = await api('/api/stats');
      state.corpusStats = s;
      $('corpusSummary').textContent = `Local corpus: ${s.papers ?? 0} papers · ${s.methods ?? 0} methods · ${s.edges ?? 0} links`;
      renderCorpusMiniCharts(s);
    }

    function renderCorpusMiniCharts(s) {
      const years = Object.entries(s?.year_distribution || {})
        .filter(([yr]) => /^\d{4}$/.test(String(yr)))
        .sort((a, b) => Number(a[0]) - Number(b[0]));
      const maxY = Math.max(1, ...years.map(([, c]) => Number(c)));
      const yFrom = $('yearFrom').value.trim();
      const yTo = $('yearTo').value.trim();
      $('yearHistogram').innerHTML = years.map(([yr, cnt]) => {
        const h = Math.max(4, Math.round((Number(cnt) / maxY) * 28));
        const act = yFrom === yr && yTo === yr;
        return `<button type="button" class="year-bar-btn ${act ? 'is-active' : ''}" data-yr="${escapeHtml(yr)}" title="${escapeHtml(yr)}: ${Number(cnt)} papers"><i style="height:${h}px"></i><span>${escapeHtml(yr.slice(-2))}</span></button>`;
      }).join('');
      $('yearHistogram').querySelectorAll('[data-yr]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const yr = btn.dataset.yr;
          if ($('yearFrom').value === yr && $('yearTo').value === yr) {
            $('yearFrom').value = '';
            $('yearTo').value = '';
          } else {
            $('yearFrom').value = yr;
            $('yearTo').value = yr;
          }
          renderCorpusMiniCharts(state.corpusStats);
        });
      });

      const edgeDist = Object.entries(s?.edge_type_distribution || {}).sort((a, b) => Number(b[1]) - Number(a[1]));
      const curEt = $('edgeType').value.trim();
      $('edgeDistList').innerHTML = edgeDist.map(([et, cnt]) => `
        <button type="button" class="sm ${curEt === et ? 'is-active' : ''}" data-et="${escapeHtml(et)}">${escapeHtml(humanRel(et))} (${Number(cnt)})</button>
      `).join('');
      $('edgeDistList').querySelectorAll('[data-et]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const et = btn.dataset.et;
          $('edgeType').value = $('edgeType').value === et ? '' : et;
          renderCorpusMiniCharts(state.corpusStats);
        });
      });
    }

    async function checkRemoteHealth() {
      showMessage('');
      setBusy(true);
      try {
        const data = HOSTED_ONLY_MODE
          ? await directHostedFetch('/health')
          : await api('/api/v1/remote/health', { method: 'POST', body: JSON.stringify(remoteConfig()) });
        showMessage('');
        $('summaryLine').innerHTML = `<strong>Hosted API connected</strong> (${escapeHtml(data.status || 'ok')})`;
      } catch (err) {
        showMessage(err);
      } finally {
        setBusy(false);
      }
    }

    function renderAll(resetLayout = true) {
      populatePathSelects();
      renderSummaryAndFilters();
      rebuildGraph(resetLayout);
      renderReader();
      renderContextPreview();
      updateExportButtons();
    }

    function populatePathSelects() {
      const papers = Object.values(allPapersMap()).sort((a, b) => (a.year || 9999) - (b.year || 9999) || String(a.title).localeCompare(String(b.title)));
      const opts = papers.map((p) => `<option value="${escapeHtml(p.paper_id)}">${escapeHtml((p.year ? `[${p.year}] ` : '') + short(shortMethodTitle(p), 28))}</option>`).join('');
      const prevFrom = $('pathFromSelect').value;
      const prevTo = $('pathToSelect').value;
      $('pathFromSelect').innerHTML = opts;
      $('pathToSelect').innerHTML = opts;
      if (papers.length >= 2) {
        $('pathFromSelect').value = papers.some((p) => p.paper_id === prevFrom) ? prevFrom : papers[0].paper_id;
        $('pathToSelect').value = papers.some((p) => p.paper_id === prevTo) ? prevTo : papers[papers.length - 1].paper_id;
      }
    }

    function renderSummaryAndFilters() {
      const papers = Object.values(state.papers);
      const edges = state.edges;
      if (state.view === 'empty') {
        $('summaryLine').textContent = 'Ready';
        $('filterBar').innerHTML = '';
        return;
      }
      const latency = state.lastLatencyMs ? ` · ${state.lastLatencyMs} ms` : '';
      const srcTag = state.resultSource === 'hosted' ? 'Hosted · ' : '';
      if (state.view === 'neighborhood' && state.neighborhood) {
        const label = state.neighborhood.kind === 'ancestry' ? 'Earlier work' : state.neighborhood.kind === 'branch' ? 'Later work' : 'Neighborhood';
        $('summaryLine').innerHTML = `${srcTag}<strong>${escapeHtml(label)}</strong> of ${escapeHtml(short(state.neighborhood.title, 44))} · ${papers.length} papers · ${edges.length} links${latency}`;
      } else {
        const q = state.evidence?.query || $('query').value.trim();
        const modeLabel = (state.evidence?.parameters?.mode || state.mode);
        $('summaryLine').innerHTML = `${srcTag}<strong>${escapeHtml(q)}</strong> · ${papers.length} papers · ${edges.length} links · ${escapeHtml(modeLabel)}${latency}`;
      }

      const tokens = [];
      const params = state.evidence?.parameters || {};
      if (params.year_from || params.year_to) {
        tokens.push({ key: 'years', label: `Years: ${params.year_from || '…'}–${params.year_to || '…'}` });
      }
      if (params.edge_type) {
        tokens.push({ key: 'edge_type', label: `Link: ${humanRel(params.edge_type)}` });
      }
      if (params.method) {
        tokens.push({ key: 'method', label: `Method: ${params.method}` });
      }
      if (state.activeMethod) {
        tokens.push({ key: 'highlight_method', label: `Highlighted: ${state.activeMethod}` });
      }
      if (state.pathMeta) {
        tokens.push({ key: 'path', label: `Path: ${state.pathEdges.length} hop${state.pathEdges.length > 1 ? 's' : ''}` });
      }
      $('filterBar').innerHTML = tokens.map((t) =>
        `<span class="filter-token">${escapeHtml(t.label)}<button type="button" data-clear-token="${t.key}" aria-label="Remove ${escapeHtml(t.label)}">×</button></span>`
      ).join('');
      $('filterBar').querySelectorAll('[data-clear-token]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const k = btn.dataset.clearToken;
          if (k === 'years') { $('yearFrom').value = ''; $('yearTo').value = ''; runEvidenceSearch(); }
          else if (k === 'edge_type') { $('edgeType').value = ''; runEvidenceSearch(); }
          else if (k === 'method') { $('methodFilter').value = ''; runEvidenceSearch(); }
          else if (k === 'highlight_method') { state.activeMethod = null; updateVisualStates(); renderSummaryAndFilters(); renderReader(); }
          else if (k === 'path') { clearPath(true); }
        });
      });
    }

    /* ============== LINEAGE CARD DAG ENGINE (PERSISTENT SVG) ============== */

    const CARD_W = 140;
    function wrapCardTitle(rawTitle) {
      const text = String(rawTitle || '').trim();
      if (text.length <= 17) return [text];
      const words = text.split(/\s+/);
      if (words.length === 1) return [short(text, 18)];
      let line1 = '';
      let idx = 0;
      while (idx < words.length) {
        const candidate = line1 ? `${line1} ${words[idx]}` : words[idx];
        if (candidate.length <= 17 || !line1) {
          line1 = candidate;
          idx += 1;
        } else {
          break;
        }
      }
      if (idx >= words.length) return [short(line1, 18)];
      const line2 = short(words.slice(idx).join(' '), 18);
      return [short(line1, 18), line2];
    }

    function cardSizeFor(paper) {
      const lines = wrapCardTitle(shortMethodTitle(paper));
      return { w: CARD_W, h: lines.length > 1 ? 60 : 48, lines };
    }

    function computeWorldLayout(papers, edges) {
      const sorted = [...papers].sort((a, b) => (a.year || 9999) - (b.year || 9999) || String(a.title).localeCompare(String(b.title)));
      const byYear = new Map();
      const cardMeta = {};
      sorted.forEach((p) => {
        const yr = Number(p.year) || '—';
        if (!byYear.has(yr)) byYear.set(yr, []);
        byYear.get(yr).push(p);
        cardMeta[p.paper_id] = cardSizeFor(p);
      });

      const colKeys = [...byYear.keys()];
      const colIndexOf = new Map();
      const colSpacing = colKeys.length >= 8 ? 176 : 188;
      const yearCols = colKeys.map((yr, ci) => {
        colIndexOf.set(yr, ci);
        return { yr, x: ci * colSpacing };
      });

      // Adjacency maps: older = e.target_paper_id -> newer = e.source_paper_id
      const parentsOf = new Map();
      const childrenOf = new Map();
      const degOf = new Map();
      papers.forEach((p) => {
        parentsOf.set(p.paper_id, []);
        childrenOf.set(p.paper_id, []);
        degOf.set(p.paper_id, 0);
      });
      edges.forEach((e) => {
        if (!parentsOf.has(e.source_paper_id) || !childrenOf.has(e.target_paper_id)) return;
        parentsOf.get(e.source_paper_id).push(e.target_paper_id);
        childrenOf.get(e.target_paper_id).push(e.source_paper_id);
        degOf.set(e.source_paper_id, (degOf.get(e.source_paper_id) || 0) + 1);
        degOf.set(e.target_paper_id, (degOf.get(e.target_paper_id) || 0) + 1);
      });

      // Topological DFS rank from earliest roots so distinct lineages stay in coherent horizontal lanes
      const dfsOrder = new Map();
      let rankCounter = 0;
      function visitDfs(pid) {
        if (dfsOrder.has(pid)) return;
        dfsOrder.set(pid, rankCounter++);
        const kids = [...(childrenOf.get(pid) || [])].sort((a, b) => (degOf.get(b) || 0) - (degOf.get(a) || 0));
        kids.forEach(visitDfs);
      }
      sorted.filter((p) => (parentsOf.get(p.paper_id) || []).length === 0).forEach((p) => visitDfs(p.paper_id));
      sorted.forEach((p) => visitDfs(p.paper_id));

      // Generous vertical spacing matched to horizontal span so canvas never looks squished
      const spanX = Math.max(200, (colKeys.length - 1) * colSpacing);
      const maxColCount = Math.max(1, ...colKeys.map((k) => byYear.get(k).length));
      const targetSpanY = Math.max(240, Math.min(540, spanX * 0.48));
      const rowStep = Math.max(84, Math.min(132, targetSpanY / Math.max(2, maxColCount - 0.3)));

      const pos = {};
      colKeys.forEach((yr, ci) => {
        const x = ci * colSpacing;
        const group = byYear.get(yr);
        group.sort((a, b) => (dfsOrder.get(a.paper_id) ?? 0) - (dfsOrder.get(b.paper_id) ?? 0));
        const totalH = (group.length - 1) * rowStep;
        group.forEach((p, ri) => {
          pos[p.paper_id] = {
            x,
            y: ri * rowStep - totalH / 2,
            col: ci,
            w: cardMeta[p.paper_id].w,
            h: cardMeta[p.paper_id].h,
            lines: cardMeta[p.paper_id].lines,
            deg: degOf.get(p.paper_id) || 0,
          };
        });
      });

      function resolveColumnCollisions(group) {
        group.sort((a, b) => pos[a.paper_id].y - pos[b.paper_id].y);
        for (let i = 1; i < group.length; i++) {
          const prev = pos[group[i - 1].paper_id];
          const cur = pos[group[i].paper_id];
          const minGap = (prev.h + cur.h) / 2 + 26;
          if (cur.y - prev.y < minGap) {
            cur.y = prev.y + minGap;
          }
        }
        // Recenter gently only around group centroid shift (preserve lane offsets!)
        if (group.length > 1) {
          const midShift = 0;
          group.forEach((p) => { pos[p.paper_id].y -= midShift; });
        }
      }

      // 8 passes of forward + backward barycenter Y-relaxation to align lineages into clean horizontal streams
      for (let iter = 0; iter < 8; iter++) {
        const keys = iter % 2 === 0 ? colKeys : [...colKeys].reverse();
        keys.forEach((yr) => {
          const group = byYear.get(yr);
          group.forEach((p) => {
            const pid = p.paper_id;
            const nbrs = [...(parentsOf.get(pid) || []), ...(childrenOf.get(pid) || [])];
            if (!nbrs.length) return;
            const avg = nbrs.reduce((s, nid) => s + pos[nid].y, 0) / nbrs.length;
            pos[pid].y = pos[pid].y * 0.32 + avg * 0.68;
          });
          resolveColumnCollisions(group);
        });
      }

      // Clear intermediate obstacles lying directly on long-span horizontal chords (e.g. ResNet 2016 -> ConvNeXt 2022)
      edges.forEach((e) => {
        const a = pos[e.target_paper_id];
        const b = pos[e.source_paper_id];
        if (!a || !b || Math.abs(b.col - a.col) <= 1) return;
        const loCol = Math.min(a.col, b.col);
        const hiCol = Math.max(a.col, b.col);
        for (let ci = loCol + 1; ci < hiCol; ci++) {
          const group = byYear.get(colKeys[ci]) || [];
          group.forEach((p) => {
            if (p.paper_id === e.target_paper_id || p.paper_id === e.source_paper_id) return;
            const node = pos[p.paper_id];
            const t = (node.x - a.x) / ((b.x - a.x) || 1);
            const lineY = a.y + (b.y - a.y) * t;
            if (Math.abs(node.y - lineY) < node.h * 0.72) {
              node.y += (node.y >= lineY ? 1 : -1) * (node.h * 0.85 + 16);
              resolveColumnCollisions(group);
            }
          });
        }
      });

      // Center global Y around 0
      const allYs = Object.values(pos).map((n) => n.y);
      if (allYs.length) {
        const midY = (Math.min(...allYs) + Math.max(...allYs)) / 2;
        Object.values(pos).forEach((n) => { n.y -= midY; });
      }

      // Compute fanned left/right edge port offsets per paper card
      const edgePorts = {};
      papers.forEach((p) => {
        const pid = p.paper_id;
        const outs = edges.filter((e) => e.target_paper_id === pid && pos[e.source_paper_id])
          .sort((a, b) => pos[a.source_paper_id].y - pos[b.source_paper_id].y);
        const ins = edges.filter((e) => e.source_paper_id === pid && pos[e.target_paper_id])
          .sort((a, b) => pos[a.target_paper_id].y - pos[b.target_paper_id].y);
        const spread = Math.min(13, (pos[pid]?.h || 48) * 0.28);
        outs.forEach((e, idx) => {
          const k = edgeKeyOf(e);
          if (!edgePorts[k]) edgePorts[k] = { outDy: 0, inDy: 0 };
          edgePorts[k].outDy = outs.length <= 1 ? 0 : ((idx / (outs.length - 1)) * 2 - 1) * spread;
        });
        ins.forEach((e, idx) => {
          const k = edgeKeyOf(e);
          if (!edgePorts[k]) edgePorts[k] = { outDy: 0, inDy: 0 };
          edgePorts[k].inDy = ins.length <= 1 ? 0 : ((idx / (ins.length - 1)) * 2 - 1) * spread;
        });
      });

      return { pos, yearCols, edgePorts };
    }

    function fitCamera() {
      const stage = $('graphStage');
      const w = stage.clientWidth || 960;
      const h = stage.clientHeight || 640;
      const pts = Object.values(state.worldPos);
      if (!pts.length) {
        state.cam = { x: w / 2, y: h / 2, k: 1 };
        return;
      }
      const minX = Math.min(...pts.map((p) => p.x - (p.w || CARD_W) / 2));
      const maxX = Math.max(...pts.map((p) => p.x + (p.w || CARD_W) / 2));
      const minY = Math.min(...pts.map((p) => p.y - (p.h || 50) / 2));
      const maxY = Math.max(...pts.map((p) => p.y + (p.h || 50) / 2));
      const padLeft = 28;
      const padRight = 28;
      const padTop = 54;    // top year pills
      const padBottom = 62; // bottom legend & zoom controls
      const spanX = Math.max(180, maxX - minX);
      const spanY = Math.max(150, maxY - minY);
      const availW = Math.max(240, w - padLeft - padRight);
      const availH = Math.max(200, h - padTop - padBottom);
      const k = Math.min(1.18, Math.max(0.42, Math.min(availW / spanX, availH / spanY)));
      const cx = (minX + maxX) / 2;
      const cy = (minY + maxY) / 2;
      state.cam = {
        k,
        x: padLeft + availW / 2 - cx * k,
        y: padTop + availH / 2 - cy * k,
      };
    }

    function edgePathData(olderId, newerId, key) {
      const a = state.worldPos[olderId];
      const b = state.worldPos[newerId];
      if (!a || !b) return { d: '', lx: 0, ly: 0 };
      const port = (state.edgePorts && state.edgePorts[key]) || { outDy: 0, inDy: 0 };
      const aw = (a.w || CARD_W) / 2;
      const bw = (b.w || CARD_W) / 2;

      // Same-column vertical bow around right side of cards
      if (Math.abs(b.x - a.x) < 40) {
        const x1 = a.x + aw;
        const y1 = a.y + port.outDy;
        const x2 = b.x + bw;
        const y2 = b.y + port.inDy;
        const bow = 44;
        return {
          d: `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + bow).toFixed(1)} ${y1.toFixed(1)}, ${(x2 + bow).toFixed(1)} ${y2.toFixed(1)}, ${(x2 + 2).toFixed(1)} ${y2.toFixed(1)}`,
          lx: x1 + bow - 4,
          ly: (y1 + y2) / 2,
        };
      }

      const forward = b.x >= a.x;
      const x1 = forward ? a.x + aw : a.x - aw;
      const y1 = a.y + port.outDy;
      const x2 = forward ? b.x - bw - 2 : b.x + bw + 2;
      const y2 = b.y + port.inDy;
      const dx = x2 - x1;
      const dy = y2 - y1;
      const dir = dx >= 0 ? 1 : -1;
      const bend = Math.max(26, Math.min(130, Math.abs(dx) * 0.44));

      // Check if any intermediate node card sits close to this chord and arc smoothly around it
      let arch = 0;
      const loX = Math.min(a.x, b.x) + 30;
      const hiX = Math.max(a.x, b.x) - 30;
      if (hiX > loX) {
        for (const [pid, n] of Object.entries(state.worldPos)) {
          if (pid === olderId || pid === newerId) continue;
          if (n.x < loX || n.x > hiX) continue;
          const t = (n.x - x1) / (dx || 1);
          const chordY = y1 + dy * t;
          const distY = n.y - chordY;
          if (Math.abs(distY) < (n.h || 50) * 0.72) {
            arch = distY >= 0 ? -44 : 44;
            break;
          }
        }
      }

      const c1x = x1 + dir * bend;
      const c1y = y1 + arch;
      const c2x = x2 - dir * bend;
      const c2y = y2 + arch;
      const flatBonus = Math.abs(dy) < 22 && arch === 0 ? -15 : 0;
      return {
        d: `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${c1x.toFixed(1)} ${c1y.toFixed(1)}, ${c2x.toFixed(1)} ${c2y.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`,
        lx: (x1 + x2) / 2,
        ly: (y1 + y2) / 2 + arch * 0.75 + flatBonus,
      };
    }

    function svgEl(tag, attrs = {}) {
      const el = document.createElementNS(SVG_NS, tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
      return el;
    }

    function rebuildGraph(resetLayout = true) {
      $('graphTooltip').style.display = 'none';
      const papers = Object.values(allPapersMap());
      const ids = new Set(papers.map((p) => p.paper_id));
      const edges = allEdgesList().filter((e) => ids.has(e.source_paper_id) && ids.has(e.target_paper_id));

      $('graphEmpty').style.display = papers.length ? 'none' : 'grid';
      const gGuides = $('layerGuides');
      const gEdges = $('layerEdges');
      const gLabels = $('layerEdgeLabels');
      const gNodes = $('layerNodes');
      gGuides.innerHTML = '';
      gEdges.innerHTML = '';
      gLabels.innerHTML = '';
      gNodes.innerHTML = '';
      state.nodeEls.clear();
      state.edgeEls.clear();
      state.edgeLabelEls.clear();

      if (!papers.length) return;

      if (resetLayout || papers.some((p) => !state.worldPos[p.paper_id])) {
        const layout = computeWorldLayout(papers, edges);
        state.worldPos = layout.pos;
        state.yearCols = layout.yearCols;
        state.edgePorts = layout.edgePorts;
        fitCamera();
      }

      // Highlight matching subbar quick-pill if active
      const activeQ = ($('query').value || '').trim().toLowerCase();
      document.querySelectorAll('.topic-pill').forEach((btn) => {
        btn.classList.toggle('is-active', (btn.dataset.quickQuery || '').toLowerCase() === activeQ);
      });

      // 1. Year timeline headers (top pill) & subtle vertical dashed guide lines
      state.yearCols.forEach((col) => {
        const g = svgEl('g', { 'data-col-x': col.x });
        const line = svgEl('line', { stroke: '#e2e8f0', 'stroke-width': 1, 'stroke-dasharray': '3 4' });
        const pill = svgEl('rect', { y: 10, width: 46, height: 22, rx: 11, fill: '#eef2f7', stroke: '#dbe3ee', 'stroke-width': 1 });
        const txt = svgEl('text', {
          y: 25,
          'text-anchor': 'middle',
          fill: '#475569',
          'font-size': 11.5,
          'font-weight': 600,
          'font-variant-numeric': 'tabular-nums',
        });
        txt.textContent = String(col.yr);
        g.appendChild(line);
        g.appendChild(pill);
        g.appendChild(txt);
        gGuides.appendChild(g);
      });

      // 2. Semantic colored edges & on-demand relationship pills
      edges.forEach((edge) => {
        const key = edgeKeyOf(edge);
        const tone = relTone(edge.edge_type);
        const g = svgEl('g', { class: `g-edge tone-${tone}`, 'data-edge': key, 'data-tone': tone });
        const hit = svgEl('path', { class: 'edge-hit' });
        const line = svgEl('path', { class: 'edge-line', 'marker-end': `url(#arrow-${tone})` });
        g.appendChild(hit);
        g.appendChild(line);
        gEdges.appendChild(g);
        state.edgeEls.set(key, { g, hit, line, edge, tone });

        const lg = svgEl('g', { style: 'display:none;pointer-events:none' });
        const rect = svgEl('rect', { height: 20, rx: 5, fill: '#ffffff', stroke: '#1d4ed8', 'stroke-width': 1.2 });
        const txt = svgEl('text', {
          'text-anchor': 'middle',
          fill: '#1e3a8a',
          'font-size': 10.5,
          'font-weight': 600,
        });
        txt.textContent = humanRel(edge.edge_type);
        lg.appendChild(rect);
        lg.appendChild(txt);
        gLabels.appendChild(lg);
        state.edgeLabelEls.set(key, { lg, rect, txt, edge });
      });

      // 3. Structured Paper Node Cards (100% labeled, zero overlap)
      papers.forEach((paper) => {
        const pid = paper.paper_id;
        const meta = state.worldPos[pid] || cardSizeFor(paper);
        const cw = meta.w || CARD_W;
        const ch = meta.h || 48;
        const lines = meta.lines || wrapCardTitle(shortMethodTitle(paper));
        const g = svgEl('g', { class: 'g-node', 'data-id': pid, tabindex: '0', role: 'button', 'aria-label': paper.title || pid });

        const card = svgEl('rect', {
          class: 'node-card',
          x: -cw / 2,
          y: -ch / 2,
          width: cw,
          height: ch,
          rx: 8,
        });
        const stripe = svgEl('rect', {
          class: 'node-stripe',
          x: -cw / 2 + 3.5,
          y: -ch / 2 + 7,
          width: 3,
          height: ch - 14,
          rx: 1.5,
        });
        g.appendChild(card);
        g.appendChild(stripe);

        const textLeft = -cw / 2 + 12;
        const titleStartY = lines.length > 1 ? -ch / 2 + 17 : -ch / 2 + 19;
        lines.forEach((ln, idx) => {
          const t = svgEl('text', { class: 'node-title', x: textLeft, y: titleStartY + idx * 14 });
          t.textContent = ln;
          g.appendChild(t);
        });

        const sub = svgEl('text', { class: 'node-sub', x: textLeft, y: ch / 2 - 9 });
        sub.textContent = [paper.year, paper.venue ? short(paper.venue, 11) : ''].filter(Boolean).join(' · ');
        g.appendChild(sub);

        if ((meta.deg || 0) >= 3) {
          const degTxt = svgEl('text', { class: 'node-deg', x: cw / 2 - 8, y: ch / 2 - 9, 'text-anchor': 'end' });
          degTxt.textContent = `${meta.deg}×`;
          g.appendChild(degTxt);
        }

        gNodes.appendChild(g);
        state.nodeEls.set(pid, { g, card, stripe, sub, paper });
      });

      updatePositionsInPlace();
      updateVisualStates();
    }

    let rafPending = false;
    function schedulePositionUpdate() {
      if (rafPending) return;
      rafPending = true;
      requestAnimationFrame(() => {
        rafPending = false;
        updatePositionsInPlace();
      });
    }

    function updatePositionsInPlace() {
      const stage = $('graphStage');
      const h = stage.clientHeight || 580;

      // Apply world-to-screen camera transform in one composite SVG transform
      $('graphViewport').setAttribute(
        'transform',
        `translate(${state.cam.x.toFixed(1)}, ${state.cam.y.toFixed(1)}) scale(${state.cam.k.toFixed(4)})`
      );

      // Keep top year pills pinned cleanly at screen-top aligned to each world column X
      $('layerGuides').querySelectorAll('g').forEach((g) => {
        const wx = Number(g.getAttribute('data-col-x'));
        const sx = wx * state.cam.k + state.cam.x;
        const line = g.children[0];
        const pill = g.children[1];
        const txt = g.children[2];
        line.setAttribute('x1', sx.toFixed(1));
        line.setAttribute('x2', sx.toFixed(1));
        line.setAttribute('y1', '34');
        line.setAttribute('y2', String(Math.max(60, h - 52)));
        pill.setAttribute('x', (sx - 23).toFixed(1));
        txt.setAttribute('x', sx.toFixed(1));
      });

      // Position nodes in world space
      for (const [pid, item] of state.nodeEls) {
        const wp = state.worldPos[pid];
        if (!wp) continue;
        item.g.setAttribute('transform', `translate(${wp.x.toFixed(1)}, ${wp.y.toFixed(1)})`);
      }

      // Position Bezier edges & labels in world space
      for (const [key, item] of state.edgeEls) {
        const { d, lx, ly } = edgePathData(item.edge.target_paper_id, item.edge.source_paper_id, key);
        item.hit.setAttribute('d', d);
        item.line.setAttribute('d', d);
        const lbl = state.edgeLabelEls.get(key);
        if (lbl) {
          const textW = Math.max(54, lbl.txt.textContent.length * 6.5 + 14);
          lbl.rect.setAttribute('x', (lx - textW / 2).toFixed(1));
          lbl.rect.setAttribute('y', (ly - 10).toFixed(1));
          lbl.rect.setAttribute('width', textW.toFixed(1));
          lbl.txt.setAttribute('x', lx.toFixed(1));
          lbl.txt.setAttribute('y', (ly + 3.5).toFixed(1));
        }
      }
    }

    function updateVisualStates() {
      const selPaper = state.selection?.kind === 'paper' ? state.selection.id : null;
      const selEdge = state.selection?.kind === 'edge' ? state.selection.key : null;
      const hasPath = state.pathNodeIds.size > 0;
      const methodHitIds = new Set();
      if (state.activeMethod) {
        const target = state.activeMethod.toLowerCase();
        for (const [pid, item] of state.nodeEls) {
          if ((item.paper.methods || []).some((m) => String(m.canonical_name || '').toLowerCase() === target)) {
            methodHitIds.add(pid);
          }
        }
      }
      const hasMethod = methodHitIds.size > 0;
      const selEdgeEndpoints = new Set();
      if (selEdge && state.edgeEls.has(selEdge)) {
        const e = state.edgeEls.get(selEdge).edge;
        selEdgeEndpoints.add(e.source_paper_id);
        selEdgeEndpoints.add(e.target_paper_id);
      }

      for (const [key, item] of state.edgeEls) {
        const e = item.edge;
        const isSel = selEdge === key;
        const isPath = state.pathEdgeKeys.has(key);
        const isIncident = Boolean(selPaper && (e.source_paper_id === selPaper || e.target_paper_id === selPaper));
        const isDim = (hasPath && !isPath && !isSel) || (hasMethod && !isSel && !methodHitIds.has(e.source_paper_id) && !methodHitIds.has(e.target_paper_id));
        item.g.classList.toggle('is-selected', isSel);
        item.g.classList.toggle('is-path', isPath);
        item.g.classList.toggle('is-incident', isIncident && !isSel && !isPath);
        item.g.classList.toggle('is-dim', isDim);
        item.line.setAttribute('marker-end', (isSel || isPath) ? 'url(#arrow-active)' : `url(#arrow-${item.tone})`);

        const lbl = state.edgeLabelEls.get(key);
        if (lbl) lbl.lg.style.display = (isSel || isPath) ? '' : 'none';
      }

      for (const [pid, item] of state.nodeEls) {
        const isSel = selPaper === pid || selEdgeEndpoints.has(pid);
        const isPath = state.pathNodeIds.has(pid);
        const isSeed = item.paper.evidence_role === 'seed';
        const isMethodHit = methodHitIds.has(pid);
        const isDim = (hasPath && !isPath && !isSel) || (hasMethod && !isMethodHit && !isSel);
        item.g.classList.toggle('is-selected', isSel);
        item.g.classList.toggle('is-path', isPath);
        item.g.classList.toggle('is-seed', isSeed);
        item.g.classList.toggle('is-method-hit', isMethodHit);
        item.g.classList.toggle('is-dim', isDim);
      }
      updatePositionsInPlace();
    }

    function applyHoverVisuals(kind, idOrKey) {
      clearHoverVisuals();
      if (!kind) return;
      if (kind === 'paper') {
        const related = new Set([idOrKey]);
        for (const [key, item] of state.edgeEls) {
          const hit = item.edge.source_paper_id === idOrKey || item.edge.target_paper_id === idOrKey;
          item.g.classList.toggle('is-hover-hi', hit);
          item.g.classList.toggle('is-hover-dim', !hit);
          if (hit) {
            related.add(item.edge.source_paper_id);
            related.add(item.edge.target_paper_id);
          }
        }
        for (const [pid, item] of state.nodeEls) {
          item.g.classList.toggle('is-hover-dim', !related.has(pid));
        }
      } else if (kind === 'edge') {
        const target = state.edgeEls.get(idOrKey);
        if (!target) return;
        target.g.classList.add('is-hover-hi');
        const lbl = state.edgeLabelEls.get(idOrKey);
        if (lbl) lbl.lg.style.display = '';
      }
    }

    function clearHoverVisuals() {
      for (const [key, item] of state.edgeEls) {
        item.g.classList.remove('is-hover-hi', 'is-hover-dim');
        const keepAccent = item.g.classList.contains('is-selected') || item.g.classList.contains('is-path');
        item.line.setAttribute('marker-end', keepAccent ? 'url(#arrow-active)' : `url(#arrow-${item.tone})`);
        const lbl = state.edgeLabelEls.get(key);
        if (lbl) lbl.lg.style.display = keepAccent ? '' : 'none';
      }
      for (const item of state.nodeEls.values()) {
        item.g.classList.remove('is-hover-dim');
      }
    }

    // Delegated pointer events bound ONCE on persistent SVG (zero rebinding, 60fps drag)
    (function bindSvgPointerInteractions() {
      const svg = $('graphSvg');
      const stage = $('graphStage');
      const tooltip = $('graphTooltip');
      let gesture = null;

      function moveTooltip(evt) {
        const rect = stage.getBoundingClientRect();
        let left = evt.clientX - rect.left + 14;
        let top = evt.clientY - rect.top + 14;
        const tw = tooltip.offsetWidth || 260;
        const th = tooltip.offsetHeight || 72;
        if (left + tw > rect.width - 8) left = Math.max(8, evt.clientX - rect.left - tw - 14);
        if (top + th > rect.height - 8) top = Math.max(8, evt.clientY - rect.top - th - 14);
        tooltip.style.left = `${left}px`;
        tooltip.style.top = `${top}px`;
      }

      svg.addEventListener('pointerover', (evt) => {
        if (gesture) return;
        const nodeEl = evt.target.closest('.g-node');
        if (nodeEl) {
          const pid = nodeEl.getAttribute('data-id');
          const p = allPapersMap()[pid];
          if (!p) return;
          applyHoverVisuals('paper', pid);
          tooltip.innerHTML = `<strong>${escapeHtml(p.title || pid)}</strong><span>${escapeHtml([p.year, p.venue].filter(Boolean).join(' · '))}</span>`;
          tooltip.style.display = 'block';
          moveTooltip(evt);
          return;
        }
        const edgeEl = evt.target.closest('.g-edge');
        if (edgeEl) {
          const key = edgeEl.getAttribute('data-edge');
          const item = state.edgeEls.get(key);
          if (!item) return;
          applyHoverVisuals('edge', key);
          const older = allPapersMap()[item.edge.target_paper_id];
          const newer = allPapersMap()[item.edge.source_paper_id];
          tooltip.innerHTML = `<strong>${escapeHtml(humanRel(item.edge.edge_type))} · ${formatConfidence(item.edge.confidence)}</strong><span>${escapeHtml(shortMethodTitle(older || { paper_id: item.edge.target_paper_id }))} → ${escapeHtml(shortMethodTitle(newer || { paper_id: item.edge.source_paper_id }))}</span>`;
          tooltip.style.display = 'block';
          moveTooltip(evt);
        }
      });

      svg.addEventListener('pointermove', (evt) => {
        if (gesture) {
          tooltip.style.display = 'none';
          const dx = evt.clientX - gesture.startX;
          const dy = evt.clientY - gesture.startY;
          if (!gesture.moved && Math.hypot(dx, dy) > 4) gesture.moved = true;
          if (!gesture.moved) return;
          if (gesture.kind === 'node') {
            const prev = state.worldPos[gesture.id] || {};
            state.worldPos[gesture.id] = {
              ...prev,
              x: gesture.origX + dx / state.cam.k,
              y: gesture.origY + dy / state.cam.k,
            };
          } else {
            state.cam.x = gesture.origX + dx;
            state.cam.y = gesture.origY + dy;
          }
          schedulePositionUpdate();
          return;
        }
        if (tooltip.style.display === 'block') moveTooltip(evt);
      });

      svg.addEventListener('pointerout', (evt) => {
        if (gesture) return;
        const leftTarget = evt.target.closest('.g-node, .g-edge');
        const enteredTarget = evt.relatedTarget?.closest?.('.g-node, .g-edge');
        if (leftTarget && leftTarget !== enteredTarget) {
          tooltip.style.display = 'none';
          clearHoverVisuals();
        }
      });

      svg.addEventListener('pointerdown', (evt) => {
        if (evt.button !== 0) return;
        const nodeEl = evt.target.closest('.g-node');
        if (nodeEl) {
          const pid = nodeEl.getAttribute('data-id');
          const wp = state.worldPos[pid];
          if (!wp) return;
          gesture = { kind: 'node', id: pid, startX: evt.clientX, startY: evt.clientY, origX: wp.x, origY: wp.y, moved: false };
          svg.setPointerCapture(evt.pointerId);
          return;
        }
        const edgeEl = evt.target.closest('.g-edge');
        if (edgeEl) {
          const key = edgeEl.getAttribute('data-edge');
          selectEdge(key);
          return;
        }
        gesture = { kind: 'pan', startX: evt.clientX, startY: evt.clientY, origX: state.cam.x, origY: state.cam.y, moved: false };
        svg.classList.add('is-panning');
        svg.setPointerCapture(evt.pointerId);
      });

      svg.addEventListener('pointerup', (evt) => {
        if (!gesture) return;
        const finished = gesture;
        gesture = null;
        svg.classList.remove('is-panning');
        try { svg.releasePointerCapture(evt.pointerId); } catch {}
        if (!finished.moved && finished.kind === 'node') {
          if (evt.shiftKey && state.selection?.kind === 'paper' && state.selection.id !== finished.id) {
            runPathTrace(state.selection.id, finished.id, $('pathDirSelect').value || 'evolution');
          } else {
            selectPaper(finished.id);
          }
        } else if (!finished.moved && finished.kind === 'pan') {
          if (state.selection) {
            state.selection = null;
            updateVisualStates();
            renderReader();
          }
        }
      });

      svg.addEventListener('wheel', (evt) => {
        evt.preventDefault();
        const rect = svg.getBoundingClientRect();
        const mx = evt.clientX - rect.left;
        const my = evt.clientY - rect.top;
        const delta = Math.max(-120, Math.min(120, evt.deltaY));
        const factor = Math.exp(-delta * 0.0022);
        const nextK = Math.min(2.6, Math.max(0.32, state.cam.k * factor));
        const ratio = nextK / state.cam.k;
        state.cam.x = mx - (mx - state.cam.x) * ratio;
        state.cam.y = my - (my - state.cam.y) * ratio;
        state.cam.k = nextK;
        schedulePositionUpdate();
      }, { passive: false });

      if (typeof ResizeObserver !== 'undefined') {
        new ResizeObserver(() => {
          if (state.nodeEls.size) schedulePositionUpdate();
        }).observe(stage);
      }
    })();

    function zoomBy(factor) {
      const stage = $('graphStage');
      const cx = (stage.clientWidth || 860) / 2;
      const cy = (stage.clientHeight || 540) / 2;
      const nextK = Math.min(2.6, Math.max(0.32, state.cam.k * factor));
      const ratio = nextK / state.cam.k;
      state.cam.x = cx - (cx - state.cam.x) * ratio;
      state.cam.y = cy - (cy - state.cam.y) * ratio;
      state.cam.k = nextK;
      schedulePositionUpdate();
    }

    /* ============== CONTEXTUAL READER ============== */

    function selectPaper(paperId) {
      if (!paperId || !allPapersMap()[paperId]) return;
      $('graphTooltip').style.display = 'none';
      state.selection = { kind: 'paper', id: paperId };
      clearHoverVisuals();
      updateVisualStates();
      renderReader();
    }

    function selectEdge(edgeKey) {
      if (!edgeKey) return;
      $('graphTooltip').style.display = 'none';
      state.selection = { kind: 'edge', key: edgeKey };
      clearHoverVisuals();
      updateVisualStates();
      renderReader();
    }

    function renderReader() {
      const papers = Object.values(state.papers);
      const edges = state.edges;
      const methods = aggregateMethods(papers);
      $('cntPapers').textContent = papers.length ? `(${papers.length})` : '';
      $('cntEdges').textContent = edges.length ? `(${edges.length})` : '';
      $('cntMethods').textContent = methods.length ? `(${methods.length})` : '';

      if (state.selection) {
        $('readerBrowser').style.display = 'none';
        $('readerDetail').style.display = 'block';
        renderDetailReader();
        return;
      }

      $('readerDetail').style.display = 'none';
      $('readerBrowser').style.display = 'flex';
      renderBrowserList(papers, edges, methods);
    }

    function aggregateMethods(papers) {
      const map = new Map();
      papers.forEach((p) => {
        (p.methods || []).forEach((m) => {
          const name = m.canonical_name;
          if (!name) return;
          if (!map.has(name)) map.set(name, { name, count: 0, desc: m.description || '' });
          map.get(name).count += 1;
          if (!map.get(name).desc && m.description) map.get(name).desc = m.description;
        });
      });
      return [...map.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
    }

    function renderBrowserList(papers, edges, methods) {
      const q = ($('listFilter').value || '').trim().toLowerCase();
      const box = $('readerList');

      if (state.activeTab === 'papers') {
        const list = q
          ? papers.filter((p) => `${p.title} ${p.abstract} ${p.venue} ${(p.methods || []).map((m) => m.canonical_name).join(' ')}`.toLowerCase().includes(q))
          : papers;
        box.innerHTML = list.length ? list.map((p) => {
          const tags = (p.methods || []).slice(0, 4).map((m) => `<span class="tag">${escapeHtml(m.canonical_name)}</span>`).join('');
          return `<div class="list-row" data-sel-paper="${escapeHtml(p.paper_id)}">
            <div class="row-title">${escapeHtml(p.title || p.paper_id)}</div>
            <div class="row-meta">${escapeHtml([p.year, p.venue, p.evidence_role === 'seed' ? 'Matched' : 'Neighbor'].filter(Boolean).join(' · '))}</div>
            ${p.abstract ? `<div class="row-snippet">${escapeHtml(short(p.abstract, 130))}</div>` : ''}
            ${tags ? `<div class="inline-tags">${tags}</div>` : ''}
          </div>`;
        }).join('') : '<div class="empty-msg">No papers match the current filter.</div>';
        box.querySelectorAll('[data-sel-paper]').forEach((el) => {
          el.addEventListener('click', () => selectPaper(el.dataset.selPaper));
        });
        return;
      }

      if (state.activeTab === 'edges') {
        const list = q
          ? edges.filter((e) => {
              const a = state.papers[e.target_paper_id]?.title || e.target_paper_id;
              const b = state.papers[e.source_paper_id]?.title || e.source_paper_id;
              return `${a} ${b} ${e.edge_type} ${e.bottleneck} ${e.mechanism} ${e.dimension}`.toLowerCase().includes(q);
            })
          : edges;
        box.innerHTML = list.length ? list.map((e) => {
          const older = state.papers[e.target_paper_id] || { paper_id: e.target_paper_id, title: e.target_paper_id };
          const newer = state.papers[e.source_paper_id] || { paper_id: e.source_paper_id, title: e.source_paper_id };
          const pct = Math.round(Number(e.confidence || 0) * 100);
          const tone = relTone(e.edge_type);
          return `<div class="list-row" data-sel-edge="${escapeHtml(edgeKeyOf(e))}">
            <div class="row-title">${escapeHtml(shortMethodTitle(older))} → ${escapeHtml(shortMethodTitle(newer))}</div>
            <div class="row-meta" style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:5px">
              <span><span class="rel-badge tone-${tone}">${escapeHtml(humanRel(e.edge_type))}</span>${e.dimension ? ' · ' + escapeHtml(humanDim(e.dimension)) : ''}</span>
              <span class="conf-meter"><span class="conf-track"><span class="conf-fill" style="width:${pct}%"></span></span>${formatConfidence(e.confidence)}</span>
            </div>
            ${e.bottleneck ? `<div class="row-snippet">${escapeHtml(short(e.bottleneck, 120))}</div>` : ''}
          </div>`;
        }).join('') : '<div class="empty-msg">No relationships match the current filter.</div>';
        box.querySelectorAll('[data-sel-edge]').forEach((el) => {
          el.addEventListener('click', () => selectEdge(el.dataset.selEdge));
        });
        return;
      }

      if (state.activeTab === 'methods') {
        const list = q ? methods.filter((m) => `${m.name} ${m.desc}`.toLowerCase().includes(q)) : methods;
        box.innerHTML = list.length ? list.map((m) => `
          <div class="list-row ${state.activeMethod === m.name ? 'is-active' : ''}" data-hl-method="${escapeHtml(m.name)}">
            <div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px">
              <div class="row-title">${escapeHtml(m.name)}</div>
              <span class="row-meta" style="margin:0">${m.count} paper${m.count > 1 ? 's' : ''}</span>
            </div>
            ${m.desc ? `<div class="row-snippet">${escapeHtml(short(m.desc, 110))}</div>` : ''}
          </div>
        `).join('') : '<div class="empty-msg">No methods extracted in current view.</div>';
        box.querySelectorAll('[data-hl-method]').forEach((el) => {
          el.addEventListener('click', () => {
            const name = el.dataset.hlMethod;
            state.activeMethod = state.activeMethod === name ? null : name;
            updateVisualStates();
            renderSummaryAndFilters();
            renderReader();
          });
        });
        return;
      }

      // Timeline
      const tl = (state.evidence?.timeline || buildTimelineFromCurrentPapers()).filter((item) =>
        !q || `${item.year} ${item.title} ${(item.methods || []).join(' ')}`.toLowerCase().includes(q)
      );
      box.innerHTML = tl.length ? tl.map((item) => `
        <div class="list-row" data-sel-paper="${escapeHtml(item.paper_id)}">
          <div class="row-meta" style="margin-top:0;margin-bottom:2px;font-weight:600;color:var(--ink-secondary)">${escapeHtml(item.year || '—')}</div>
          <div class="row-title">${escapeHtml(item.title)}</div>
          ${(item.methods || []).length ? `<div class="inline-tags">${item.methods.slice(0, 4).map((m) => `<span class="tag">${escapeHtml(m)}</span>`).join('')}</div>` : ''}
        </div>
      `).join('') : '<div class="empty-msg">No timeline entries match the filter.</div>';
      box.querySelectorAll('[data-sel-paper]').forEach((el) => {
        el.addEventListener('click', () => selectPaper(el.dataset.selPaper));
      });
    }

    function renderDetailReader() {
      const sel = state.selection;
      const pMap = allPapersMap();
      const eList = allEdgesList();
      const actionsBar = $('detailActions');

      if (sel?.kind === 'path' && state.pathMeta) {
        actionsBar.style.display = 'none';
        const fromP = pMap[state.pathMeta.fromId] || { title: state.pathMeta.fromId };
        const toP = pMap[state.pathMeta.toId] || { title: state.pathMeta.toId };
        $('detailTitle').textContent = `${shortMethodTitle(fromP)} → ${shortMethodTitle(toP)}`;
        const addedNote = state.pathMeta.addedCount ? ` · ${state.pathMeta.addedCount} intermediate paper(s) added to canvas` : '';
        $('detailMeta').textContent = `${state.pathEdges.length} hop(s) · ${state.pathMeta.direction} · ${state.pathMeta.elapsedMs} ms${addedNote}`;
        $('detailContent').innerHTML = state.pathEdges.map((edge, idx) => {
          const older = pMap[edge.target_paper_id] || { paper_id: edge.target_paper_id, title: edge.target_paper_id };
          const newer = pMap[edge.source_paper_id] || { paper_id: edge.source_paper_id, title: edge.source_paper_id };
          return `<div class="path-step-item" data-jump-edge="${escapeHtml(edgeKeyOf(edge))}">
            <div class="row-meta" style="margin-top:0">Step ${idx + 1} · ${escapeHtml(humanRel(edge.edge_type))} · ${formatConfidence(edge.confidence)}</div>
            <div class="row-title" style="margin-top:3px">${escapeHtml(older.title)} → ${escapeHtml(newer.title)}</div>
            ${edge.bottleneck ? `<div class="row-snippet"><strong>Bottleneck:</strong> ${escapeHtml(edge.bottleneck)}</div>` : ''}
            ${edge.mechanism ? `<div class="row-snippet"><strong>Mechanism:</strong> ${escapeHtml(edge.mechanism)}</div>` : ''}
          </div>`;
        }).join('');
        $('detailContent').querySelectorAll('[data-jump-edge]').forEach((el) => {
          el.addEventListener('click', () => selectEdge(el.dataset.jumpEdge));
        });
        return;
      }

      if (sel?.kind === 'edge') {
        actionsBar.style.display = 'none';
        const edge = eList.find((e) => edgeKeyOf(e) === sel.key);
        if (!edge) { state.selection = null; renderReader(); return; }
        const older = pMap[edge.target_paper_id] || { paper_id: edge.target_paper_id, title: edge.target_paper_id };
        const newer = pMap[edge.source_paper_id] || { paper_id: edge.source_paper_id, title: edge.source_paper_id };
        const pct = Math.round(Number(edge.confidence || 0) * 100);
        const tone = relTone(edge.edge_type);
        $('detailTitle').textContent = `${shortMethodTitle(older)} → ${shortMethodTitle(newer)}`;
        $('detailMeta').innerHTML = `<span class="rel-badge tone-${tone}">${escapeHtml(humanRel(edge.edge_type))}</span>${edge.dimension ? ' · ' + escapeHtml(humanDim(edge.dimension)) : ''} · <span class="conf-meter"><span class="conf-track"><span class="conf-fill" style="width:${pct}%"></span></span>${formatConfidence(edge.confidence)}</span>`;
        $('detailContent').innerHTML = `
          <div class="detail-section">
            <div class="evidence-block bottleneck">
              <h5>Prior bottleneck</h5>
              <p>${escapeHtml(edge.bottleneck || 'Not recorded in this graph.')}</p>
            </div>
            <div class="evidence-block mechanism">
              <h5>New mechanism</h5>
              <p>${escapeHtml(edge.mechanism || 'Not recorded in this graph.')}</p>
            </div>
          </div>
          <div class="detail-section">
            <h4>Connected papers</h4>
            <div class="rel-link" data-jump-paper="${escapeHtml(older.paper_id)}">
              <div class="rel-link-meta">Earlier work · ${escapeHtml([older.year, older.venue].filter(Boolean).join(' · '))}</div>
              <div class="rel-link-title">${escapeHtml(older.title)}</div>
            </div>
            <div class="rel-link" data-jump-paper="${escapeHtml(newer.paper_id)}">
              <div class="rel-link-meta">Later work · ${escapeHtml([newer.year, newer.venue].filter(Boolean).join(' · '))}</div>
              <div class="rel-link-title">${escapeHtml(newer.title)}</div>
            </div>
          </div>`;
        $('detailContent').querySelectorAll('[data-jump-paper]').forEach((el) => {
          el.addEventListener('click', () => selectPaper(el.dataset.jumpPaper));
        });
        return;
      }

      if (sel?.kind === 'paper') {
        actionsBar.style.display = 'flex';
        const paper = pMap[sel.id];
        if (!paper) { state.selection = null; renderReader(); return; }
        $('detailTitle').textContent = paper.title || paper.paper_id;
        const authors = (paper.authors || []).slice(0, 6).join(', ') + ((paper.authors || []).length > 6 ? ' et al.' : '');
        $('detailMeta').textContent = [paper.year, paper.venue, authors].filter(Boolean).join(' · ');

        const upstream = eList.filter((e) => e.source_paper_id === paper.paper_id);
        const downstream = eList.filter((e) => e.target_paper_id === paper.paper_id);
        const methodHtml = (paper.methods || []).map((m) =>
          `<span class="tag clickable" data-filter-method="${escapeHtml(m.canonical_name)}">${escapeHtml(m.canonical_name)}</span>`
        ).join('');

        const renderLinked = (list, field) => list.length ? list.map((e) => {
          const otherId = e[field];
          const other = pMap[otherId] || { paper_id: otherId, title: otherId };
          return `<div class="rel-link" data-jump-paper="${escapeHtml(otherId)}">
            <div class="rel-link-title">${escapeHtml(other.title)}</div>
            <div class="rel-link-meta">${escapeHtml(humanRel(e.edge_type))}${other.year ? ' · ' + escapeHtml(other.year) : ''} · ${formatConfidence(e.confidence)}</div>
            <div class="rel-link-note">${escapeHtml(short(field === 'target_paper_id' ? e.bottleneck : e.mechanism, 130))}</div>
          </div>`;
        }).join('') : '<div style="font-size:13px;color:var(--ink-muted)">None in current view.</div>';

        $('detailContent').innerHTML = `
          ${methodHtml ? `<div class="detail-section"><h4>Methods</h4><div class="inline-tags" style="margin-top:0">${methodHtml}</div></div>` : ''}
          ${paper.abstract ? `<div class="detail-section"><h4>Abstract</h4><p class="detail-prose">${escapeHtml(paper.abstract)}</p></div>` : ''}
          <div class="detail-section"><h4>Builds on (${upstream.length})</h4>${renderLinked(upstream, 'target_paper_id')}</div>
          <div class="detail-section"><h4>Followed by (${downstream.length})</h4>${renderLinked(downstream, 'source_paper_id')}</div>`;

        $('detailContent').querySelectorAll('[data-jump-paper]').forEach((el) => {
          el.addEventListener('click', () => selectPaper(el.dataset.jumpPaper));
        });
        $('detailContent').querySelectorAll('[data-filter-method]').forEach((el) => {
          el.addEventListener('click', () => {
            $('methodFilter').value = el.dataset.filterMethod;
            runEvidenceSearch();
          });
        });
      }
    }

    /* ============== EXPORT & CONTEXT ============== */

    function currentPromptContext() {
      if (state.evidence?.suggested_prompt_context) return state.evidence.suggested_prompt_context;
      const papers = Object.values(state.papers);
      if (!papers.length) return '';
      const lines = [
        'Use this Intern Atlas evidence view to support research idea generation.',
        'Ground claims in the listed paper IDs and avoid inventing papers or results.',
        `Source: ${state.resultSource || state.source}`,
        `Research query: ${state.evidence?.query || $('query').value.trim() || 'not specified'}`,
        '',
        'Papers:',
      ];
      buildTimelineFromCurrentPapers().slice(0, 30).forEach((p, idx) => {
        const methods = (p.methods || []).join(', ') || 'methods not extracted';
        lines.push(`${idx + 1}. [${p.year || 'unknown'}] ${p.title} (${p.paper_id}): ${methods}`);
      });
      lines.push('', 'Method-evolution edges:');
      state.edges.slice(0, 50).forEach((e, idx) => {
        const older = state.papers[e.target_paper_id]?.title || e.target_paper_id;
        const newer = state.papers[e.source_paper_id]?.title || e.source_paper_id;
        lines.push(`${idx + 1}. ${older} -> ${newer}: ${e.edge_type || 'edge'}; bottleneck=${e.bottleneck || ''}; mechanism=${e.mechanism || ''}`);
      });
      return lines.join('\n');
    }

    function renderContextPreview() {
      const ctx = currentPromptContext();
      $('contextMeta').textContent = `${ctx.length.toLocaleString()} chars · ~${Math.round(ctx.length / 4).toLocaleString()} tokens`;
      $('contextPreview').textContent = ctx || 'Run a search to prepare grounded context.';
    }

    function updateExportButtons() {
      const hasPapers = Object.keys(state.papers).length > 0;
      const hasEdges = state.edges.length > 0;
      const hasCtx = Boolean(currentPromptContext());
      $('downloadJsonBtn').disabled = !hasPapers;
      $('downloadPapersBtn').disabled = !hasPapers;
      $('downloadEdgesBtn').disabled = !hasEdges;
      $('downloadContextBtn').disabled = !hasCtx;
      $('downloadBibtexBtn').disabled = !hasPapers;
      $('copyBtn').disabled = !hasCtx || state.busy;
    }

    function buildTimelineFromCurrentPapers() {
      return Object.values(state.papers).map((p) => ({
        year: p.year,
        paper_id: p.paper_id,
        title: p.title,
        evidence_role: p.evidence_role || '',
        methods: (p.methods || []).map((m) => m.canonical_name),
      })).sort((a, b) => (a.year || 9999) - (b.year || 9999));
    }

    function toCsv(rows) {
      if (!rows.length) return '';
      const headers = Object.keys(rows[0]);
      const quote = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
      return [headers.join(','), ...rows.map((r) => headers.map((h) => quote(r[h])).join(','))].join('\n');
    }

    function escapeBib(value) {
      return String(value ?? '').replace(/[{}]/g, '').replace(/\s+/g, ' ').trim();
    }

    function downloadFile(filename, text, type) {
      const blob = new Blob([text], { type });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    }

    function downloadJson() {
      const payload = state.evidence || {
        view: state.view,
        source: state.resultSource || state.source,
        papers: Object.values(state.papers),
        method_edges: state.edges,
        timeline: buildTimelineFromCurrentPapers(),
      };
      downloadFile('intern-atlas-evidence.json', JSON.stringify(payload, null, 2), 'application/json');
    }

    function downloadPapersCsv() {
      downloadFile('intern-atlas-papers.csv', toCsv(Object.values(state.papers).map((p) => ({
        paper_id: p.paper_id,
        title: p.title,
        year: p.year || '',
        venue: p.venue || '',
        role: p.evidence_role || '',
        methods: (p.methods || []).map((m) => m.canonical_name).join('; '),
        abstract: p.abstract || '',
      }))), 'text/csv');
    }

    function downloadEdgesCsv() {
      downloadFile('intern-atlas-edges.csv', toCsv(state.edges.map((e) => ({
        source_paper_id: e.source_paper_id,
        target_paper_id: e.target_paper_id,
        edge_type: e.edge_type,
        confidence: e.confidence,
        source_method: e.source_method || '',
        target_method: e.target_method || '',
        bottleneck: e.bottleneck || '',
        mechanism: e.mechanism || '',
      }))), 'text/csv');
    }

    function downloadContextMd() {
      downloadFile('intern-atlas-context.md', currentPromptContext(), 'text/markdown');
    }

    function downloadBibtex() {
      const entries = Object.values(state.papers).map((p) => {
        const key = String(p.paper_id || 'paper').replace(/[^a-zA-Z0-9_-]/g, '_');
        const venue = String(p.venue || '');
        const isPreprint = !venue || venue.toLowerCase() === 'arxiv';
        const entryType = isPreprint ? 'article' : 'inproceedings';
        const venueField = isPreprint ? 'journal' : 'booktitle';
        const lines = [
          `@${entryType}{${key},`,
          `  title = {${escapeBib(p.title)}},`,
        ];
        if ((p.authors || []).length) lines.push(`  author = {${p.authors.map(escapeBib).join(' and ')}},`);
        if (p.year) lines.push(`  year = {${Number(p.year)}},`);
        if (venue) lines.push(`  ${venueField} = {${escapeBib(venue)}},`);
        lines.push('}');
        return lines.join('\n');
      });
      downloadFile('intern-atlas-papers.bib', entries.join('\n\n') + '\n', 'application/x-bibtex');
    }

    /* ============== EVENT BINDINGS ============== */

    document.querySelectorAll('[data-source]').forEach((b) => b.addEventListener('click', () => setSource(b.dataset.source, true)));
    document.querySelectorAll('[data-mode]').forEach((b) => b.addEventListener('click', () => setMode(b.dataset.mode, true)));
    document.querySelectorAll('.reader-tabs button').forEach((b) => {
      b.addEventListener('click', () => {
        state.activeTab = b.dataset.tab;
        document.querySelectorAll('.reader-tabs button').forEach((x) => x.classList.toggle('is-active', x === b));
        renderReader();
      });
    });
    document.querySelectorAll('[data-quick-query]').forEach((b) => {
      b.addEventListener('pointerenter', () => {
        if (state.source === 'hosted') {
          prefetchHostedQuery(b.dataset.quickQuery, b.dataset.quickDeep === '1' ? 'deep' : 'balanced');
        }
      });
      b.addEventListener('click', () => {
        $('query').value = b.dataset.quickQuery;
        if (b.dataset.quickDeep === '1') {
          setMode('deep', true);
        } else if (state.mode === 'deep') {
          setMode('balanced', true);
        }
        runEvidenceSearch();
      });
    });

    $('query').addEventListener('focus', () => {
      closePopovers();
      $('suggestions').classList.add('is-open');
    });
    $('query').addEventListener('keydown', (evt) => {
      if (evt.key === 'Enter') runEvidenceSearch();
      if (evt.key === 'Escape') $('suggestions').classList.remove('is-open');
    });

    $('filtersToggle').addEventListener('click', (evt) => {
      evt.stopPropagation();
      const wasOpen = $('filtersPopover').classList.contains('is-open');
      closePopovers();
      if (!wasOpen) $('filtersPopover').classList.add('is-open');
    });
    $('exportToggle').addEventListener('click', (evt) => {
      evt.stopPropagation();
      const wasOpen = $('exportPopover').classList.contains('is-open');
      closePopovers();
      if (!wasOpen) {
        renderContextPreview();
        $('exportPopover').classList.add('is-open');
      }
    });
    document.addEventListener('click', (evt) => {
      if (!evt.target.closest('.popover-anchor') && !evt.target.closest('.search-box')) closePopovers();
    });

    $('runBtn').addEventListener('click', runEvidenceSearch);
    $('applyFiltersBtn').addEventListener('click', runEvidenceSearch);
    $('resetBtn').addEventListener('click', resetFilters);
    $('backBtn').addEventListener('click', popHistory);
    $('remoteHealthBtn').addEventListener('click', checkRemoteHealth);
    $('detailBackBtn').addEventListener('click', () => {
      state.selection = null;
      updateVisualStates();
      renderReader();
    });
    $('openNeighborhoodBtn').addEventListener('click', () => openPaperSubgraph('neighborhood'));
    $('openAncestryBtn').addEventListener('click', () => openPaperSubgraph('ancestry'));
    $('openBranchBtn').addEventListener('click', () => openPaperSubgraph('branch'));
    $('detailTraceBtn').addEventListener('click', () => {
      $('pathBar').classList.add('is-open');
      if (state.selection?.kind === 'paper') $('pathFromSelect').value = state.selection.id;
      $('pathToSelect').focus();
    });
    $('togglePathBarBtn').addEventListener('click', () => {
      const open = $('pathBar').classList.toggle('is-open');
      $('togglePathBarBtn').classList.toggle('is-active', open);
    });
    $('runPathBtn').addEventListener('click', () => {
      runPathTrace($('pathFromSelect').value, $('pathToSelect').value, $('pathDirSelect').value);
    });
    $('clearPathBtn').addEventListener('click', () => {
      clearPath(true);
      $('pathBar').classList.remove('is-open');
      $('togglePathBarBtn').classList.remove('is-active');
    });
    $('zoomInBtn').addEventListener('click', () => zoomBy(1.22));
    $('zoomOutBtn').addEventListener('click', () => zoomBy(0.82));
    $('zoomFitBtn').addEventListener('click', () => { fitCamera(); schedulePositionUpdate(); });
    $('focusBtn').addEventListener('click', () => {
      const on = $('app').classList.toggle('focus-graph');
      $('focusBtn').classList.toggle('is-active', on);
      $('focusBtn').textContent = on ? 'Exit focus' : 'Focus';
      requestAnimationFrame(() => { fitCamera(); schedulePositionUpdate(); });
    });

    $('copyBtn').addEventListener('click', async () => {
      const ctx = currentPromptContext();
      if (!ctx) return;
      try {
        await navigator.clipboard.writeText(ctx);
        $('copyBtn').textContent = 'Copied';
        setTimeout(() => { $('copyBtn').textContent = 'Copy context'; }, 1400);
      } catch {
        showMessage('Clipboard blocked. Download Context Markdown instead.');
      }
    });
    $('downloadJsonBtn').addEventListener('click', downloadJson);
    $('downloadPapersBtn').addEventListener('click', downloadPapersCsv);
    $('downloadEdgesBtn').addEventListener('click', downloadEdgesCsv);
    $('downloadContextBtn').addEventListener('click', downloadContextMd);
    $('downloadBibtexBtn').addEventListener('click', downloadBibtex);
    $('listFilter').addEventListener('input', () => renderReader());

    document.addEventListener('keydown', (evt) => {
      const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName);
      if (evt.key === 'Escape') {
        closePopovers();
        if ($('app').classList.contains('focus-graph')) $('focusBtn').click();
        else if (state.pathEdges.length) clearPath(true);
        else if (state.selection) { state.selection = null; updateVisualStates(); renderReader(); }
        return;
      }
      if (typing || evt.metaKey || evt.ctrlKey || evt.altKey) return;
      if (evt.key === '/') { evt.preventDefault(); $('query').focus(); $('query').select(); }
      else if (evt.key === 'f' || evt.key === 'F') { evt.preventDefault(); $('focusBtn').click(); }
      else if (evt.key === '+' || evt.key === '=') zoomBy(1.22);
      else if (evt.key === '-') zoomBy(0.82);
      else if (evt.key === '0') { fitCamera(); schedulePositionUpdate(); }
    });

    function autoHighlightLongestLocalChain() {
      const edges = state.edges || [];
      if (!edges.length) return;
      // DAG longest directed evolution path within loaded subgraph (older = target -> newer = source)
      const outs = new Map();
      const nodes = new Set();
      edges.forEach((e) => {
        if (e.edge_type === 'compares') return;
        nodes.add(e.target_paper_id);
        nodes.add(e.source_paper_id);
        if (!outs.has(e.target_paper_id)) outs.set(e.target_paper_id, []);
        outs.get(e.target_paper_id).push(e);
      });
      let bestChain = [];
      const memo = new Map();
      function dfs(u, visiting) {
        if (memo.has(u)) return memo.get(u);
        visiting.add(u);
        let best = [];
        for (const e of (outs.get(u) || [])) {
          const v = e.source_paper_id;
          if (visiting.has(v)) continue;
          const tail = dfs(v, visiting);
          const cand = [e, ...tail];
          if (cand.length > best.length) best = cand;
        }
        visiting.delete(u);
        memo.set(u, best);
        return best;
      }
      nodes.forEach((n) => {
        const ch = dfs(n, new Set());
        if (ch.length > bestChain.length) bestChain = ch;
      });
      if (bestChain.length >= 2) {
        const fromId = bestChain[0].target_paper_id;
        const toId = bestChain[bestChain.length - 1].source_paper_id;
        state.pathEdges = bestChain;
        state.pathNodeIds = new Set([fromId, toId]);
        state.pathEdgeKeys = new Set();
        bestChain.forEach((h) => {
          state.pathNodeIds.add(h.source_paper_id);
          state.pathNodeIds.add(h.target_paper_id);
          state.pathEdgeKeys.add(edgeKeyOf(h));
        });
        state.pathMeta = { fromId, toId, direction: 'evolution', elapsedMs: 1, addedCount: 0 };
        $('pathBar').classList.add('is-open');
        $('pathFromSelect').value = fromId;
        $('pathToSelect').value = toId;
        state.selection = { kind: 'path' };
        updateVisualStates();
        renderSummaryAndFilters();
        renderReader();
      }
    }

    async function applyPostBootUrlActions(sp) {
      if (sp.get('from') && sp.get('to')) {
        await runPathTrace(sp.get('from'), sp.get('to'), sp.get('dir') || 'evolution');
      } else if (sp.get('path') === '1') {
        autoHighlightLongestLocalChain();
      } else if (sp.get('select_edge') === '1' && state.edges.length) {
        const bestEdge = state.edges.find((e) => e.edge_type === 'improves' && e.bottleneck && e.mechanism)
          || state.edges.find((e) => e.bottleneck && e.mechanism)
          || state.edges[0];
        if (bestEdge) selectEdge(edgeKeyOf(bestEdge));
      } else if (sp.get('export') === '1') {
        renderContextPreview();
        $('exportPopover').classList.add('is-open');
      }
    }

    (function boot() {
      const sp = new URLSearchParams(window.location.search || '');
      const urlMode = sp.get('mode');
      setMode(modePresets[urlMode] ? urlMode : 'balanced', true);
      if (HOSTED_ONLY_MODE) {
        setSource('hosted');
      } else {
        setSource(sp.get('source') === 'hosted' ? 'hosted' : 'local');
      }
      if (sp.get('q')) {
        $('query').value = sp.get('q');
      }
      const urlTab = sp.get('tab');
      if (['papers', 'edges', 'methods', 'timeline'].includes(urlTab)) {
        state.activeTab = urlTab;
        document.querySelectorAll('.reader-tabs button').forEach((x) => {
          x.classList.toggle('is-active', x.dataset.tab === urlTab);
        });
      }
      updateExportButtons();
      if (HOSTED_ONLY_MODE) {
        loadStaticPresets();
        runEvidenceSearch().then(() => applyPostBootUrlActions(sp));
      } else {
        loadStats().catch(showMessage).finally(() => {
          runEvidenceSearch().then(() => applyPostBootUrlActions(sp));
        });
      }
    })();
  </script>
</body>
</html>"""


def render_hosted_pages_html(*, presets_url: str = "./data/presets.json") -> str:
    """Render the standalone Hosted-only HTML edition for GitHub Pages deployment."""
    html = INDEX_HTML
    html = html.replace("<body>", '<body class="hosted-only">', 1)
    html = html.replace(
        '<input id="query" value="efficient attention"',
        '<input id="query" value="FlashAttention"',
        1,
    )
    html = html.replace(
        '<button type="button" class="topic-pill" data-quick-query="efficient attention">Attention</button>',
        '<button type="button" class="topic-pill" data-quick-query="FlashAttention">FlashAttention</button>',
        1,
    )
    html = html.replace(
        '<button type="button" class="topic-pill" data-quick-query="Transformer VGG Adapter RLHF" data-quick-deep="1">Full atlas</button>',
        '<button type="button" class="topic-pill" data-quick-query="pifold">Protein (PiFold)</button>',
        1,
    )
    html = html.replace(
        '<a class="nav-text-link" href="/readme?lang=zh">Docs</a>\n        <a class="nav-text-link" href="/api/docs">API</a>',
        '<a class="nav-text-link" href="./readme/">Docs</a>\n'
        '        <a class="nav-text-link" href="https://github.com/OpenRaiser/Intern-Atlas" target="_blank" rel="noopener">GitHub</a>\n'
        '        <a class="nav-text-link" href="https://intern-atlas.opendatalab.org.cn/api/docs" target="_blank" rel="noopener">API</a>',
        1,
    )
    html = html.replace("const HOSTED_ONLY_MODE = false;", "const HOSTED_ONLY_MODE = true;", 1)
    html = html.replace("const STATIC_PRESETS_URL = '';", f"const STATIC_PRESETS_URL = '{presets_url}';", 1)
    return html
