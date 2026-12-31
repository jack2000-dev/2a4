#!/usr/bin/env python3
"""Render a 2A4 JSON spec into a self-contained two-A4 interactive HTML sheet.

Page 1: A4 Portrait (210mm x 297mm) — Page 0 intake, prerequisites, plan & stack,
        skills, agent fan-out plan, folder structure, and interactive Q&A.
Page 2: A4 Landscape (297mm x 210mm) — interactive drag-and-drop C4 architecture
        diagram, agent fan-out graph, and output preview.

Usage:
  python3 render_2a4.py --intake
  python3 render_2a4.py --intake --goal "Rough idea to pre-fill"
  python3 render_2a4.py spec.json --serve
  python3 render_2a4.py spec.json --out 2a4-spec.html
  python3 render_2a4.py spec.json --check
"""

from __future__ import annotations

import argparse
import hmac
import html
import json
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def validate_spec(spec: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(spec, dict):
        return ["Spec root must be a JSON object."]
    for key in ("title", "page0", "page1", "page2"):
        if key not in spec:
            errors.append(f"Missing required top-level key: {key}")

    p0 = spec.get("page0", {})
    if isinstance(p0, dict):
        for key in ("goal", "target", "constraints", "domain"):
            if not p0.get(key):
                errors.append(f"page0.{key} is required")
    else:
        errors.append("page0 must be an object")

    p1 = spec.get("page1", {})
    if isinstance(p1, dict):
        for key in ("needs_from_you", "plan_summary", "tech_stack", "skills", "agents", "folder_structure", "questions"):
            if key not in p1:
                errors.append(f"page1.{key} is required")
    else:
        errors.append("page1 must be an object")

    p2 = spec.get("page2", {})
    if isinstance(p2, dict):
        nodes = p2.get("c4_nodes", [])
        if not isinstance(nodes, list) or not nodes:
            errors.append("page2.c4_nodes must be a non-empty list")
        else:
            node_ids = {n.get("id") for n in nodes if isinstance(n, dict) and n.get("id")}
            for edge in p2.get("c4_edges", []):
                if edge.get("from") not in node_ids or edge.get("to") not in node_ids:
                    errors.append(f"page2.c4_edges references unknown node: {edge}")
    else:
        errors.append("page2 must be an object")

    return errors


def assign_c4_positions(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fill in clean default grid positions for any C4 node missing x/y."""
    positioned = []
    cols = 3
    for idx, raw in enumerate(nodes):
        node = dict(raw)
        if "x" not in node or "y" not in node:
            col = idx % cols
            row = idx // cols
            node["x"] = 40 + col * 230
            node["y"] = 45 + row * 145
        positioned.append(node)
    return positioned


def render_fanout_svg(agents: dict[str, Any]) -> str:
    workers = agents.get("workers") or []
    mode = agents.get("mode", "Single owner")
    count = agents.get("count", len(workers))

    width = 980
    height = 175
    parts = [
        f'<svg class="fanout-svg" viewBox="0 0 {width} {height}" role="img" aria-label="Agent fan-out topology">',
        "<defs>"
        '<marker id="fo-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b"/>'
        "</marker>"
        "</defs>",
    ]

    # Orchestrator box (left)
    orch_x, orch_y, orch_w, orch_h = 16, 48, 175, 78
    parts.append(
        f'<rect x="{orch_x}" y="{orch_y}" width="{orch_w}" height="{orch_h}" rx="8" fill="#0f172a" stroke="#0f172a"/>'
        f'<text x="{orch_x + orch_w / 2}" y="{orch_y + 28}" text-anchor="middle" fill="#f8fafc" font-size="11" font-weight="700">Orchestrator</text>'
        f'<text x="{orch_x + orch_w / 2}" y="{orch_y + 46}" text-anchor="middle" fill="#cbd5e1" font-size="9.5">{esc(mode[:26])}</text>'
        f'<text x="{orch_x + orch_w / 2}" y="{orch_y + 62}" text-anchor="middle" fill="#94a3b8" font-size="9">{esc(count)} worker(s)</text>'
    )

    # Gate box (right)
    gate_x, gate_y, gate_w, gate_h = 795, 48, 168, 78
    parts.append(
        f'<rect x="{gate_x}" y="{gate_y}" width="{gate_w}" height="{gate_h}" rx="8" fill="#ecfdf5" stroke="#10b981" stroke-width="1.5"/>'
        f'<text x="{gate_x + gate_w / 2}" y="{gate_y + 30}" text-anchor="middle" fill="#065f46" font-size="11" font-weight="700">Verify &amp; Merge</text>'
        f'<text x="{gate_x + gate_w / 2}" y="{gate_y + 48}" text-anchor="middle" fill="#047857" font-size="9.5">Tests + real-surface check</text>'
        f'<text x="{gate_x + gate_w / 2}" y="{gate_y + 64}" text-anchor="middle" fill="#047857" font-size="9">Clean context handoff</text>'
    )

    # Workers in the middle
    display_workers = workers[:4] if workers else [{"name": "Single Owner", "slice": "End-to-end scope", "task": ""}]
    n = len(display_workers)
    w_x, w_w = 270, 445
    row_h = min(44, int((height - 20) / max(n, 1)) - 6)
    total_h = n * row_h + (n - 1) * 8
    start_y = (height - total_h) / 2

    for i, w in enumerate(display_workers):
        wy = start_y + i * (row_h + 8)
        mid_y = wy + row_h / 2
        w_name = str(w.get("name", f"Worker {i + 1}"))
        w_slice = str(w.get("slice", ""))
        parts.append(
            f'<path d="M {orch_x + orch_w} {orch_y + orch_h / 2} C {orch_x + orch_w + 35} {orch_y + orch_h / 2}, {w_x - 35} {mid_y}, {w_x - 4} {mid_y}" '
            'fill="none" stroke="#64748b" stroke-width="1.4" marker-end="url(#fo-arrow)"/>'
            f'<path d="M {w_x + w_w} {mid_y} C {w_x + w_w + 35} {mid_y}, {gate_x - 35} {gate_y + gate_h / 2}, {gate_x - 4} {gate_y + gate_h / 2}" '
            'fill="none" stroke="#64748b" stroke-width="1.4" marker-end="url(#fo-arrow)"/>'
            f'<rect x="{w_x}" y="{wy}" width="{w_w}" height="{row_h}" rx="6" fill="#eff6ff" stroke="#3b82f6" stroke-width="1.2"/>'
            f'<text x="{w_x + 12}" y="{wy + 16}" fill="#1e3a8a" font-size="10.5" font-weight="700">{esc(w_name)}</text>'
            f'<text x="{w_x + 12}" y="{wy + 31}" fill="#334155" font-size="9.5" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">{esc(w_slice[:68])}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def render_html(spec: dict[str, Any], *, serve_mode: bool = False, submit_token: str = "") -> str:
    title = spec.get("title", "2A4 Spec Sheet")
    subtitle = spec.get("subtitle", "Two-A4 Spec Sheet")
    date = spec.get("date", "")
    status = spec.get("status", "Draft")

    p0 = spec["page0"]
    p1 = spec["page1"]
    p2 = spec["page2"]

    # Page 1: Needs from you
    needs_rows = []
    for idx, need in enumerate(p1.get("needs_from_you", [])):
        if isinstance(need, str):
            item, why, req = need, "", True
        else:
            item = need.get("item", "")
            why = need.get("why", "")
            req = need.get("required", True)
        badge = '<span class="pill pill-req">Required</span>' if req else '<span class="pill pill-opt">Optional</span>'
        why_html = f' <span class="muted">— {esc(why)}</span>' if why else ""
        needs_rows.append(
            f'<label class="check-row">'
            f'<input type="checkbox" data-need="{idx}" data-label="{esc(item)}">'
            f'<span><strong>{esc(item)}</strong> {badge}{why_html}</span>'
            f"</label>"
        )

    # Page 1: Tech stack
    stack_rows = []
    for item in p1.get("tech_stack", []):
        stack_rows.append(
            f"<tr><td class=\"nowrap\"><strong>{esc(item.get('name', ''))}</strong></td>"
            f"<td>{esc(item.get('why', ''))}</td></tr>"
        )

    # Page 1: Skills
    skill_rows = []
    for item in p1.get("skills", []):
        skill_rows.append(
            f"<tr><td class=\"nowrap\"><code>{esc(item.get('name', ''))}</code></td>"
            f"<td>{esc(item.get('why', ''))}</td></tr>"
        )

    # Page 1: Agents
    agents = p1.get("agents", {})
    worker_rows = []
    for w in agents.get("workers", []):
        worker_rows.append(
            f"<li><strong>{esc(w.get('name', ''))}</strong> "
            f"<code>{esc(w.get('slice', ''))}</code> — {esc(w.get('task', ''))}</li>"
        )

    # Page 1: Folder structure
    folder_raw = p1.get("folder_structure", [])
    folder_text = "\n".join(folder_raw) if isinstance(folder_raw, list) else str(folder_raw)

    # Page 1: Questions
    question_blocks = []
    for idx, q in enumerate(p1.get("questions", []), start=1):
        qid = q.get("id", f"q{idx}")
        qtext = q.get("question", "")
        options = q.get("options", [])
        recommended = q.get("recommended", options[0] if options else "")
        qwhy = q.get("why", "")
        opt_html = []
        for opt in options:
            checked = " checked" if opt == recommended else ""
            opt_html.append(
                f'<label class="opt-pill">'
                f'<input type="radio" name="q_{esc(qid)}" value="{esc(opt)}"{checked}>'
                f'<span>{esc(opt)}</span>'
                f"</label>"
            )
        qwhy_html = f'<div class="q-why">{esc(qwhy)}</div>' if qwhy else ""
        question_blocks.append(
            f'<div class="q-card" data-qid="{esc(qid)}" data-qtext="{esc(qtext)}">'
            f'<div class="q-title"><span class="q-num">Q{idx}</span> {esc(qtext)}</div>'
            f'{qwhy_html}'
            f'<div class="opt-row">{"".join(opt_html)}</div>'
            f'<input class="q-custom" type="text" placeholder="Or type your answer / override..." data-custom="{esc(qid)}">'
            f"</div>"
        )

    # Page 2: C4 interactive data
    c4_nodes = assign_c4_positions(p2.get("c4_nodes", []))
    c4_edges = p2.get("c4_edges", [])
    c4_payload = json.dumps({"nodes": c4_nodes, "edges": c4_edges}).replace("</", "<\\/")

    # Page 2: Output preview
    preview = p2.get("output_preview", {})
    preview_title = preview.get("title", "Output preview")
    preview_lines = preview.get("lines", [])
    preview_text = "\n".join(preview_lines) if isinstance(preview_lines, list) else str(preview_lines)

    fanout_svg = render_fanout_svg(agents)
    serve_flag = "true" if serve_mode else "false"
    token_json = json.dumps(submit_token).replace("</", "<\\/")

    if serve_mode:
        toolbar_buttons = (
            '<button class="btn btn-approve" id="btn-approve" onclick="submitReview(\'approve\')">Approve &amp; Build</button>'
            '<button class="btn btn-revise" id="btn-revise" onclick="submitReview(\'revise\')">Request Changes</button>'
            '<button class="btn" onclick="copyAnswers()">Copy Answers</button>'
            '<button class="btn" onclick="resetLayout()">Reset Diagram</button>'
            '<button class="btn" onclick="window.print()">Print / Save 2×A4 PDF</button>'
        )
    else:
        toolbar_buttons = (
            '<button class="btn btn-primary" onclick="copyAnswers()">Copy Answers for Agent</button>'
            '<button class="btn" onclick="resetLayout()">Reset Diagram</button>'
            '<button class="btn" onclick="window.print()">Print / Save 2×A4 PDF</button>'
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — 2A4 Spec Sheet</title>
<style>
  :root {{
    --ink: #0f172a;
    --muted: #475569;
    --border: #cbd5e1;
    --soft: #f8fafc;
    --accent: #1d4ed8;
    --accent-soft: #eff6ff;
    --good: #047857;
    --warn: #b45309;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 24px 16px 64px;
    background: #e2e8f0;
    color: var(--ink);
    font: 11.5px/1.42 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }}
  .toolbar {{
    position: sticky;
    top: 10px;
    z-index: 20;
    max-width: 297mm;
    margin: 0 auto 16px;
    padding: 8px 14px;
    background: #0f172a;
    color: #f8fafc;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.2);
  }}
  .toolbar-title {{ font-weight: 700; font-size: 13px; }}
  .toolbar-actions {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .btn {{
    border: 1px solid #475569;
    background: #1e293b;
    color: #f8fafc;
    padding: 6px 11px;
    border-radius: 6px;
    font-size: 11.5px;
    font-weight: 600;
    cursor: pointer;
  }}
  .btn:hover {{ background: #334155; }}
  .btn:disabled {{ opacity: 0.55; cursor: not-allowed; }}
  .btn-primary {{ background: #2563eb; border-color: #3b82f6; }}
  .btn-primary:hover {{ background: #1d4ed8; }}
  .btn-approve {{ background: #059669; border-color: #10b981; }}
  .btn-approve:hover {{ background: #047857; }}
  .btn-revise {{ background: #d97706; border-color: #f59e0b; }}
  .btn-revise:hover {{ background: #b45309; }}
  .toast {{ font-size: 11px; color: #86efac; margin-left: 6px; }}
  .submitted-banner {{
    display: none;
    max-width: 297mm;
    margin: 0 auto 14px;
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 12.5px;
    font-weight: 600;
  }}
  .submitted-banner.approve {{ display: block; background: #ecfdf5; color: #065f46; border: 1px solid #10b981; }}
  .submitted-banner.revise {{ display: block; background: #fffbeb; color: #92400e; border: 1px solid #f59e0b; }}

  .sheet {{
    background: #ffffff;
    margin: 0 auto 24px;
    padding: 11mm 12mm;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.14);
    border-radius: 4px;
    position: relative;
  }}
  .sheet-portrait {{
    width: 210mm;
    min-height: 297mm;
    page: portrait-page;
  }}
  .sheet-landscape {{
    width: 297mm;
    min-height: 210mm;
    page: landscape-page;
    break-before: page;
  }}

  .sheet-header {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    border-bottom: 2px solid var(--ink);
    padding-bottom: 7px;
    margin-bottom: 9px;
  }}
  .sheet-header h1 {{ margin: 0; font-size: 18px; letter-spacing: -0.02em; }}
  .sheet-header .sub {{ color: var(--muted); font-size: 11px; margin-top: 2px; }}
  .meta-right {{ text-align: right; font-size: 10.5px; color: var(--muted); }}
  .badge {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--accent-soft);
    color: var(--accent);
    font-weight: 700;
    font-size: 10px;
    margin-bottom: 3px;
  }}

  .section {{ margin-bottom: 9px; }}
  .section-title {{
    font-size: 10.5px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--accent);
    border-bottom: 1px solid var(--border);
    padding-bottom: 2px;
    margin: 0 0 6px;
  }}

  .p0-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 6px;
    background: var(--soft);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 7px 9px;
  }}
  .p0-field label {{
    display: block;
    font-size: 9.5px;
    font-weight: 700;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 2px;
  }}
  .p0-field textarea {{
    width: 100%;
    border: 1px solid #e2e8f0;
    border-radius: 4px;
    padding: 4px 6px;
    font: inherit;
    font-size: 10.8px;
    resize: vertical;
    min-height: 32px;
    background: #ffffff;
    color: var(--ink);
  }}

  .two-col {{ display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 10px; }}
  .two-col-eq {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}

  .check-row {{
    display: flex;
    gap: 6px;
    align-items: flex-start;
    margin-bottom: 4px;
    cursor: pointer;
  }}
  .check-row input {{ margin-top: 2px; }}
  .pill {{
    display: inline-block;
    font-size: 9px;
    font-weight: 700;
    padding: 0 5px;
    border-radius: 4px;
    vertical-align: middle;
  }}
  .pill-req {{ background: #fef3c7; color: var(--warn); }}
  .pill-opt {{ background: #f1f5f9; color: var(--muted); }}
  .muted {{ color: var(--muted); }}

  table {{ width: 100%; border-collapse: collapse; font-size: 10.8px; }}
  th, td {{
    text-align: left;
    padding: 3.5px 5px;
    border-bottom: 1px solid #e2e8f0;
    vertical-align: top;
  }}
  th {{ font-size: 9.5px; text-transform: uppercase; color: var(--muted); }}
  .nowrap {{ white-space: nowrap; }}
  code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 10px;
    background: #f1f5f9;
    padding: 1px 4px;
    border-radius: 3px;
  }}

  .plan-box {{
    background: var(--soft);
    border-left: 3px solid var(--accent);
    padding: 6px 8px;
    margin-bottom: 6px;
    font-size: 11px;
  }}
  .worker-list {{ margin: 4px 0 0; padding-left: 16px; }}
  .worker-list li {{ margin-bottom: 3px; font-size: 10.6px; }}

  pre.tree {{
    margin: 0;
    padding: 7px 9px;
    background: #0f172a;
    color: #e2e8f0;
    border-radius: 6px;
    font: 10px/1.38 ui-monospace, SFMono-Regular, Menlo, monospace;
    overflow-x: auto;
  }}

  .q-card {{
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 6px 8px;
    margin-bottom: 6px;
    background: #ffffff;
  }}
  .q-title {{ font-weight: 700; font-size: 11px; margin-bottom: 2px; }}
  .q-num {{
    display: inline-block;
    background: var(--accent);
    color: #fff;
    border-radius: 4px;
    padding: 0 5px;
    font-size: 9.5px;
    margin-right: 4px;
  }}
  .q-why {{ font-size: 10px; color: var(--muted); margin-bottom: 5px; }}
  .opt-row {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 5px; }}
  .opt-pill {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px 7px;
    border: 1px solid var(--border);
    border-radius: 999px;
    font-size: 10.3px;
    background: var(--soft);
    cursor: pointer;
  }}
  .q-custom, .extra-box {{
    width: 100%;
    border: 1px solid var(--border);
    border-radius: 4px;
    padding: 4px 7px;
    font: inherit;
    font-size: 10.5px;
  }}
  .extra-box {{ min-height: 44px; resize: vertical; }}

  /* Page 2 Landscape visuals */
  .p2-grid {{
    display: grid;
    grid-template-columns: 1.55fr 0.95fr;
    gap: 10px;
    margin-bottom: 9px;
  }}
  .canvas-wrap {{
    border: 1px solid var(--border);
    border-radius: 8px;
    background: radial-gradient(#e2e8f0 1px, transparent 1px) 0 0 / 16px 16px, #ffffff;
    overflow: hidden;
    position: relative;
  }}
  .canvas-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 5px 9px;
    background: var(--soft);
    border-bottom: 1px solid var(--border);
    font-size: 10.5px;
    font-weight: 700;
  }}
  .canvas-hint {{ font-weight: 400; color: var(--muted); font-size: 10px; }}
  #c4-svg {{ width: 100%; height: 340px; display: block; user-select: none; }}
  .c4-node {{ cursor: grab; }}
  .c4-node:active {{ cursor: grabbing; }}
  .c4-detail {{
    padding: 6px 9px;
    border-top: 1px solid var(--border);
    background: var(--soft);
    font-size: 10.5px;
    min-height: 30px;
  }}
  .preview-box {{
    border: 1px solid var(--border);
    border-radius: 8px;
    background: #0f172a;
    color: #e2e8f0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }}
  .preview-bar {{
    padding: 6px 10px;
    background: #1e293b;
    color: #cbd5e1;
    font-size: 10.5px;
    font-weight: 700;
    border-bottom: 1px solid #334155;
  }}
  .preview-box pre {{
    margin: 0;
    padding: 10px;
    font: 10.2px/1.48 ui-monospace, SFMono-Regular, Menlo, monospace;
    white-space: pre-wrap;
    flex: 1;
  }}
  .fanout-card {{
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px 10px;
    background: #ffffff;
  }}
  .fanout-svg {{ width: 100%; height: auto; display: block; }}

  .legend {{ display: flex; gap: 10px; flex-wrap: wrap; font-size: 9.8px; color: var(--muted); }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 4px; vertical-align: middle; }}

  @page portrait-page {{ size: A4 portrait; margin: 0; }}
  @page landscape-page {{ size: A4 landscape; margin: 0; }}
  @media print {{
    body {{ background: #ffffff; padding: 0; }}
    .toolbar, .submitted-banner {{ display: none !important; }}
    .sheet {{ margin: 0; box-shadow: none; border-radius: 0; }}
    .btn-mini {{ display: none !important; }}
  }}
</style>
</head>
<body>

<div class="toolbar">
  <div>
    <span class="toolbar-title">2A4 Spec Sheet — {esc(title)}</span>
    <span id="toast" class="toast"></span>
  </div>
  <div class="toolbar-actions">
    {toolbar_buttons}
  </div>
</div>
<div id="submitted-banner" class="submitted-banner" role="status" aria-live="polite"></div>

<!-- PAGE 1: VERTICAL A4 (PORTRAIT) -->
<section class="sheet sheet-portrait" aria-label="Page 1: Plan and Q&A">
  <header class="sheet-header">
    <div>
      <h1>{esc(title)}</h1>
      <div class="sub">{esc(subtitle)}</div>
    </div>
    <div class="meta-right">
      <div class="badge">{esc(status)}</div><br>
      Page 1 of 2 (A4 Portrait) {f"· {esc(date)}" if date else ""}
    </div>
  </header>

  <div class="section">
    <h2 class="section-title">Page 0 — Intake Brief (editable)</h2>
    <div class="p0-grid">
      <div class="p0-field">
        <label for="p0-goal">Main Prompt / Goal</label>
        <textarea id="p0-goal">{esc(p0.get("goal", ""))}</textarea>
      </div>
      <div class="p0-field">
        <label for="p0-target">Target, Output, Users, Format</label>
        <textarea id="p0-target">{esc(p0.get("target", ""))}</textarea>
      </div>
      <div class="p0-field">
        <label for="p0-constraints">Constraints</label>
        <textarea id="p0-constraints">{esc(p0.get("constraints", ""))}</textarea>
      </div>
      <div class="p0-field">
        <label for="p0-domain">Your Domain &amp; Skills</label>
        <textarea id="p0-domain">{esc(p0.get("domain", ""))}</textarea>
      </div>
    </div>
  </div>

  <div class="section">
    <h2 class="section-title">What I Need From You</h2>
    {"".join(needs_rows) or '<div class="muted">No prerequisites needed before build.</div>'}
  </div>

  <div class="section">
    <h2 class="section-title">Brief System Plan &amp; Tech Stack</h2>
    <div class="plan-box">{esc(p1.get("plan_summary", ""))}</div>
    <div class="two-col-eq">
      <table>
        <thead><tr><th>Tech Stack</th><th>Why (one line)</th></tr></thead>
        <tbody>{"".join(stack_rows)}</tbody>
      </table>
      <table>
        <thead><tr><th>Skills to Use</th><th>Why (one line)</th></tr></thead>
        <tbody>{"".join(skill_rows)}</tbody>
      </table>
    </div>
  </div>

  <div class="section two-col">
    <div>
      <h2 class="section-title">Agent Fan-Out Plan ({esc(agents.get("count", 0))} workers)</h2>
      <div><strong>Mode:</strong> {esc(agents.get("mode", ""))}</div>
      <div class="muted" style="margin-top:2px">{esc(agents.get("why", ""))}</div>
      <ul class="worker-list">{"".join(worker_rows)}</ul>
    </div>
    <div>
      <h2 class="section-title">Folder Structure</h2>
      <pre class="tree">{esc(folder_text)}</pre>
    </div>
  </div>

  <div class="section">
    <h2 class="section-title">Questions &amp; Extra Requirements</h2>
    {"".join(question_blocks)}
    <label for="extra-req" style="display:block;font-weight:700;font-size:10.5px;margin:5px 0 3px;">Extra requirements or adjustments</label>
    <textarea id="extra-req" class="extra-box" placeholder="Add any extra requirements, scope changes, or constraints before saying go..."></textarea>
  </div>
</section>

<!-- PAGE 2: HORIZONTAL A4 (LANDSCAPE) -->
<section class="sheet sheet-landscape" aria-label="Page 2: Architecture Visuals">
  <header class="sheet-header">
    <div>
      <h1>{esc(title)} — Architecture &amp; Output Visuals</h1>
      <div class="sub">{esc(p2.get("c4_title", "C4 Architecture, Fan-Out Topology, and Output Preview"))}</div>
    </div>
    <div class="meta-right">
      <div class="badge">Visual Spec</div><br>
      Page 2 of 2 (A4 Landscape) {f"· {esc(date)}" if date else ""}
    </div>
  </header>

  <div class="p2-grid">
    <div class="canvas-wrap">
      <div class="canvas-bar">
        <span>C4 System &amp; Container Diagram</span>
        <span class="canvas-hint">Drag nodes to rearrange · Click a node for details</span>
      </div>
      <svg id="c4-svg" viewBox="0 0 700 340" role="img" aria-label="Interactive C4 diagram"></svg>
      <div class="c4-detail" id="c4-detail">
        <div class="legend">
          <span><i class="dot" style="background:#1e3a8a"></i>Person</span>
          <span><i class="dot" style="background:#2563eb"></i>Container / Service</span>
          <span><i class="dot" style="background:#0f766e"></i>Database</span>
          <span><i class="dot" style="background:#64748b"></i>External System</span>
          <span><i class="dot" style="background:#7c3aed"></i>Component</span>
        </div>
      </div>
    </div>

    <div class="preview-box">
      <div class="preview-bar">{esc(preview_title)}</div>
      <pre>{esc(preview_text)}</pre>
    </div>
  </div>

  <div class="fanout-card">
    <h2 class="section-title" style="margin-bottom:4px">Agent Fan-Out Topology (Context-Window Isolation)</h2>
    {fanout_svg}
  </div>
</section>

<script>
const C4_INITIAL = {c4_payload};
const SERVE_MODE = {serve_flag};
const SUBMIT_TOKEN = {token_json};
const KIND_STYLE = {{
  person:    {{ fill: "#1e3a8a", stroke: "#1e3a8a", text: "#ffffff", sub: "#bfdbfe", tag: "PERSON" }},
  system:    {{ fill: "#1d4ed8", stroke: "#1d4ed8", text: "#ffffff", sub: "#dbeafe", tag: "SYSTEM" }},
  container: {{ fill: "#eff6ff", stroke: "#2563eb", text: "#0f172a", sub: "#334155", tag: "CONTAINER" }},
  component: {{ fill: "#f5f3ff", stroke: "#7c3aed", text: "#0f172a", sub: "#4c1d95", tag: "COMPONENT" }},
  database:  {{ fill: "#f0fdfa", stroke: "#0f766e", text: "#0f172a", sub: "#115e59", tag: "DATABASE" }},
  external:  {{ fill: "#f1f5f9", stroke: "#64748b", text: "#0f172a", sub: "#475569", tag: "EXTERNAL" }}
}};
const NODE_W = 164;
const NODE_H = 68;

let c4State = JSON.parse(JSON.stringify(C4_INITIAL));

function svgEl(tag, attrs = {{}}) {{
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
  return el;
}}

function renderC4() {{
  const svg = document.getElementById("c4-svg");
  svg.innerHTML = "";
  const defs = svgEl("defs");
  const marker = svgEl("marker", {{
    id: "c4-arrow", viewBox: "0 0 10 10", refX: "9", refY: "5",
    markerWidth: "6", markerHeight: "6", orient: "auto-start-reverse"
  }});
  marker.appendChild(svgEl("path", {{ d: "M 0 1 L 10 5 L 0 9 z", fill: "#475569" }}));
  defs.appendChild(marker);
  svg.appendChild(defs);

  const edgeLayer = svgEl("g");
  const nodeLayer = svgEl("g");
  svg.appendChild(edgeLayer);
  svg.appendChild(nodeLayer);

  const byId = Object.fromEntries(c4State.nodes.map(n => [n.id, n]));

  for (const edge of c4State.edges) {{
    const a = byId[edge.from];
    const b = byId[edge.to];
    if (!a || !b) continue;
    const ax = a.x + NODE_W / 2, ay = a.y + NODE_H / 2;
    const bx = b.x + NODE_W / 2, by = b.y + NODE_H / 2;
    const dx = bx - ax, dy = by - ay;
    const dist = Math.hypot(dx, dy) || 1;
    const sx = ax + (dx / dist) * (NODE_W * 0.48);
    const sy = ay + (dy / dist) * (NODE_H * 0.48);
    const ex = bx - (dx / dist) * (NODE_W * 0.52);
    const ey = by - (dy / dist) * (NODE_H * 0.52);

    edgeLayer.appendChild(svgEl("line", {{
      x1: sx, y1: sy, x2: ex, y2: ey,
      stroke: "#475569", "stroke-width": "1.6", "marker-end": "url(#c4-arrow)"
    }}));
    if (edge.label) {{
      const mx = (sx + ex) / 2;
      const my = (sy + ey) / 2 - 4;
      const bg = svgEl("rect", {{
        x: mx - edge.label.length * 3.1 - 4, y: my - 9,
        width: edge.label.length * 6.2 + 8, height: 13,
        rx: "3", fill: "#ffffff", opacity: "0.9"
      }});
      const txt = svgEl("text", {{
        x: mx, y: my, "text-anchor": "middle",
        fill: "#334155", "font-size": "9.5", "font-weight": "600"
      }});
      txt.textContent = edge.label;
      edgeLayer.appendChild(bg);
      edgeLayer.appendChild(txt);
    }}
  }}

  for (const node of c4State.nodes) {{
    const st = KIND_STYLE[node.kind] || KIND_STYLE.container;
    const g = svgEl("g", {{ class: "c4-node", transform: `translate(${{node.x}}, ${{node.y}})` }});
    g.appendChild(svgEl("rect", {{
      width: NODE_W, height: NODE_H, rx: node.kind === "database" ? "16" : "8",
      fill: st.fill, stroke: st.stroke, "stroke-width": "1.6"
    }}));
    const tag = svgEl("text", {{ x: "10", y: "16", fill: st.sub, "font-size": "8", "font-weight": "800", "letter-spacing": "0.06em" }});
    tag.textContent = st.tag;
    const lbl = svgEl("text", {{ x: "10", y: "34", fill: st.text, "font-size": "12", "font-weight": "700" }});
    lbl.textContent = node.label || node.id;
    const tech = svgEl("text", {{ x: "10", y: "51", fill: st.sub, "font-size": "9.5" }});
    tech.textContent = node.tech || "";
    g.appendChild(tag);
    g.appendChild(lbl);
    g.appendChild(tech);

    g.addEventListener("pointerdown", (ev) => {{
      const detail = document.getElementById("c4-detail");
      const strong = document.createElement("strong");
      strong.textContent = node.label || node.id;
      const info = document.createTextNode(` (${{node.tech || node.kind}}): ${{node.desc || "No description."}}`);
      detail.replaceChildren(strong, info);
      const pt = svg.createSVGPoint();
      const toSvg = (e) => {{
        pt.x = e.clientX; pt.y = e.clientY;
        return pt.matrixTransform(svg.getScreenCTM().inverse());
      }};
      const start = toSvg(ev);
      const origX = node.x, origY = node.y;
      g.setPointerCapture(ev.pointerId);
      const onMove = (e) => {{
        const cur = toSvg(e);
        node.x = Math.max(8, Math.min(700 - NODE_W - 8, origX + (cur.x - start.x)));
        node.y = Math.max(8, Math.min(340 - NODE_H - 8, origY + (cur.y - start.y)));
        renderC4();
      }};
      const onUp = () => {{
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
      }};
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
    }});

    nodeLayer.appendChild(g);
  }}
}}

function resetLayout() {{
  c4State = JSON.parse(JSON.stringify(C4_INITIAL));
  renderC4();
  showToast("Diagram layout reset.");
}}

function showToast(msg) {{
  const el = document.getElementById("toast");
  el.textContent = msg;
  setTimeout(() => {{ if (el.textContent === msg) el.textContent = ""; }}, 3000);
}}

function collectReview(decision) {{
  const needs = [];
  document.querySelectorAll("input[data-need]").forEach(cb => {{
    needs.push({{ label: cb.dataset.label, checked: cb.checked }});
  }});
  const answers = [];
  document.querySelectorAll(".q-card").forEach(card => {{
    const qid = card.dataset.qid;
    const qtext = card.dataset.qtext;
    const selectedEl = card.querySelector(`input[name="q_${{qid}}"]:checked`);
    const selected = selectedEl ? selectedEl.value : "";
    const custom = card.querySelector(`input[data-custom="${{qid}}"]`).value.trim();
    answers.push({{
      id: qid,
      question: qtext,
      selected: selected,
      custom: custom,
      answer: custom || selected || "(unanswered)"
    }});
  }});
  const c4_layout = c4State.nodes.map(n => ({{ id: n.id, x: Math.round(n.x), y: Math.round(n.y) }}));
  return {{
    decision: decision,
    page0: {{
      goal: document.getElementById("p0-goal").value.trim(),
      target: document.getElementById("p0-target").value.trim(),
      constraints: document.getElementById("p0-constraints").value.trim(),
      domain: document.getElementById("p0-domain").value.trim()
    }},
    needs: needs,
    answers: answers,
    extra_requirements: document.getElementById("extra-req").value.trim(),
    c4_layout: c4_layout
  }};
}}

function formatReviewMarkdown(payload) {{
  const lines = [
    payload.decision === "revise" ? "## 2A4 Review — Changes Requested" : "## 2A4 Review & Approval",
    "",
    "### Page 0 (Intake)",
    "- **Goal:** " + payload.page0.goal,
    "- **Target / Output:** " + payload.page0.target,
    "- **Constraints:** " + payload.page0.constraints,
    "- **Domain:** " + payload.page0.domain,
    "",
    "### Prerequisites Checked"
  ];
  payload.needs.forEach(item => {{
    lines.push(`- [${{item.checked ? "x" : " "}}] ${{item.label}}`);
  }});
  lines.push("", "### Answers");
  payload.answers.forEach((a, i) => {{
    lines.push(`${{i + 1}}. **${{a.question}}** -> ${{a.answer}}`);
  }});
  if (payload.extra_requirements) {{
    lines.push("", "### Extra Requirements", payload.extra_requirements);
  }}
  lines.push(
    "",
    payload.decision === "revise"
      ? "Changes requested — update the 2A4 spec and re-open for review."
      : "Approved — go ahead and build."
  );
  return lines.join("\\n");
}}

function copyAnswers() {{
  const text = formatReviewMarkdown(collectReview("approve"));
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(text).then(() => showToast("Copied answers to clipboard!"));
  }} else {{
    prompt("Copy your 2A4 answers:", text);
  }}
}}

async function submitReview(decision) {{
  if (!SERVE_MODE) return copyAnswers();
  const approveBtn = document.getElementById("btn-approve");
  const reviseBtn = document.getElementById("btn-revise");
  if (approveBtn) approveBtn.disabled = true;
  if (reviseBtn) reviseBtn.disabled = true;

  const payload = collectReview(decision);
  try {{
    const res = await fetch("/submit", {{
      method: "POST",
      headers: {{
        "Content-Type": "application/json",
        "X-2A4-Token": SUBMIT_TOKEN
      }},
      body: JSON.stringify(payload)
    }});
    if (!res.ok) {{
      throw new Error("Server returned " + res.status);
    }}
    const banner = document.getElementById("submitted-banner");
    banner.className = "submitted-banner " + decision;
    banner.textContent = decision === "approve"
      ? "Approved and sent back to your agent. You can close this tab."
      : "Changes sent back to your agent. You can close this tab — a revised sheet will open next.";
    showToast("Sent to agent!");
  }} catch (err) {{
    if (approveBtn) approveBtn.disabled = false;
    if (reviseBtn) reviseBtn.disabled = false;
    showToast("Could not reach agent (" + err.message + "). Use Copy Answers instead.");
  }}
}}

renderC4();
</script>
</body>
</html>
"""


def format_review_markdown(payload: dict[str, Any], initial_nodes: list[dict[str, Any]] | None = None) -> str:
    decision = payload.get("decision", "approve")
    heading = "## 2A4 Review — Changes Requested" if decision == "revise" else "## 2A4 Review — Approved"
    p0 = payload.get("page0") or {}
    lines = [
        heading,
        "",
        f"Decision: {'REVISE' if decision == 'revise' else 'APPROVE'}",
        "",
        "### Page 0 (Intake)",
        f"- **Goal:** {p0.get('goal', '')}",
        f"- **Target / Output:** {p0.get('target', '')}",
        f"- **Constraints:** {p0.get('constraints', '')}",
        f"- **Domain:** {p0.get('domain', '')}",
        "",
        "### Prerequisites",
    ]
    needs = payload.get("needs") or []
    if needs:
        for item in needs:
            mark = "x" if item.get("checked") else " "
            lines.append(f"- [{mark}] {item.get('label', '')}")
    else:
        lines.append("- (none)")

    lines.extend(["", "### Answers"])
    answers = payload.get("answers") or []
    if answers:
        for idx, ans in enumerate(answers, start=1):
            lines.append(f"{idx}. **{ans.get('question', '')}** -> {ans.get('answer', '(unanswered)')}")
    else:
        lines.append("- (none)")

    extra = (payload.get("extra_requirements") or "").strip()
    if extra:
        lines.extend(["", "### Extra Requirements", extra])

    layout = payload.get("c4_layout") or []
    if layout and initial_nodes:
        initial_pos = {n["id"]: (round(n.get("x", 0)), round(n.get("y", 0))) for n in initial_nodes if "id" in n}
        moved = [
            f"{n['id']} ({n.get('x')}, {n.get('y')})"
            for n in layout
            if n.get("id") in initial_pos and (n.get("x"), n.get("y")) != initial_pos[n["id"]]
        ]
        if moved:
            lines.extend(["", "### Diagram Layout Updates", "- " + ", ".join(moved)])

    lines.append("")
    lines.append(
        "Changes requested — update 2a4-spec.json and re-run --serve."
        if decision == "revise"
        else "Approved — go ahead and build."
    )
    return "\n".join(lines)


def render_intake_html(
    prefill: dict[str, str] | None = None,
    *,
    serve_mode: bool = False,
    submit_token: str = "",
) -> str:
    """Render the interactive Page 0 intake template/framework for the browser."""
    pre = prefill or {}
    serve_flag = "true" if serve_mode else "false"
    token_json = json.dumps(submit_token).replace("</", "<\\/")

    format_chips = [
        "Web App",
        "CLI Tool",
        "API / Backend",
        "Bot / Automation",
        "Data Pipeline",
        "Dashboard / Report",
        "Agent Skill / Plugin",
    ]
    constraint_chips = [
        "Low / $0 infra cost",
        "Local / Offline first",
        "No external data egress",
        "Ship MVP fast",
        "Minimal dependencies",
        "Use existing repo stack",
    ]
    depths = [
        ("plain", "Plain English (non-technical)"),
        ("builder", "Builder (comfortable with tools)"),
        ("engineer", "Engineer (deep technical)"),
    ]

    format_chip_html = "".join(
        f'<button type="button" class="chip" data-group="format" data-value="{esc(label)}" onclick="toggleChip(this)">{esc(label)}</button>'
        for label in format_chips
    )
    constraint_chip_html = "".join(
        f'<button type="button" class="chip" data-group="constraint" data-value="{esc(label)}" onclick="toggleChip(this)">{esc(label)}</button>'
        for label in constraint_chips
    )
    depth_html = "".join(
        f'<label class="depth-pill">'
        f'<input type="radio" name="p0_depth" value="{esc(label)}"{" checked" if key == "builder" else ""}>'
        f'<span>{esc(label)}</span>'
        f"</label>"
        for key, label in depths
    )

    if serve_mode:
        toolbar_buttons = (
            '<button class="btn btn-approve" id="btn-submit" onclick="submitIntake()">Generate 2A4 Spec &rarr;</button>'
            '<button class="btn" onclick="loadExample()">Load Example</button>'
            '<button class="btn" onclick="clearForm()">Clear</button>'
            '<button class="btn" onclick="copyIntake()">Copy Brief</button>'
        )
    else:
        toolbar_buttons = (
            '<button class="btn btn-primary" onclick="copyIntake()">Copy Brief for Agent</button>'
            '<button class="btn" onclick="loadExample()">Load Example</button>'
            '<button class="btn" onclick="clearForm()">Clear</button>'
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>2A4 — Page 0 Intake Framework</title>
<style>
  :root {{
    --ink: #0f172a;
    --muted: #475569;
    --border: #cbd5e1;
    --soft: #f8fafc;
    --accent: #1d4ed8;
    --accent-soft: #eff6ff;
    --good: #059669;
    --bad: #dc2626;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 24px 16px 64px;
    background: #e2e8f0;
    color: var(--ink);
    font: 13px/1.48 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }}
  .toolbar {{
    position: sticky;
    top: 10px;
    z-index: 20;
    max-width: 210mm;
    margin: 0 auto 16px;
    padding: 9px 14px;
    background: #0f172a;
    color: #f8fafc;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.2);
  }}
  .toolbar-title {{ font-weight: 700; font-size: 13.5px; }}
  .toolbar-actions {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .btn {{
    border: 1px solid #475569;
    background: #1e293b;
    color: #f8fafc;
    padding: 6px 12px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }}
  .btn:hover {{ background: #334155; }}
  .btn:disabled {{ opacity: 0.55; cursor: not-allowed; }}
  .btn-primary {{ background: #2563eb; border-color: #3b82f6; }}
  .btn-primary:hover {{ background: #1d4ed8; }}
  .btn-approve {{ background: #059669; border-color: #10b981; }}
  .btn-approve:hover {{ background: #047857; }}
  .toast {{ font-size: 11.5px; color: #86efac; margin-left: 8px; }}

  .submitted-banner {{
    display: none;
    max-width: 210mm;
    margin: 0 auto 14px;
    padding: 12px 15px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 600;
  }}
  .submitted-banner.ok {{ display: block; background: #ecfdf5; color: #065f46; border: 1px solid #10b981; }}

  .sheet {{
    width: 210mm;
    max-width: 100%;
    margin: 0 auto;
    padding: 12mm 13mm;
    background: #ffffff;
    border-radius: 6px;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.14);
  }}
  .sheet-header {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    border-bottom: 2px solid var(--ink);
    padding-bottom: 9px;
    margin-bottom: 12px;
  }}
  .sheet-header h1 {{ margin: 0; font-size: 20px; letter-spacing: -0.02em; }}
  .sheet-header .sub {{ color: var(--muted); font-size: 12px; margin-top: 3px; }}
  .badge {{
    display: inline-block;
    padding: 2px 9px;
    border-radius: 999px;
    background: var(--accent-soft);
    color: var(--accent);
    font-weight: 700;
    font-size: 10.5px;
  }}

  .steps {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 6px;
    margin-bottom: 14px;
  }}
  .step {{
    padding: 6px 8px;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: var(--soft);
    font-size: 10.8px;
    color: var(--muted);
  }}
  .step.active {{
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
    font-weight: 700;
  }}

  .card {{
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 11px 13px;
    margin-bottom: 11px;
    background: #ffffff;
  }}
  .card.invalid {{ border-color: var(--bad); background: #fef2f2; }}
  .card-head {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-bottom: 4px;
  }}
  .card-title {{
    font-size: 12px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--accent);
  }}
  .req {{ font-size: 10.5px; color: var(--bad); font-weight: 700; }}
  .opt {{ font-size: 10.5px; color: var(--muted); }}
  .hint {{ font-size: 11.5px; color: var(--muted); margin-bottom: 7px; }}
  .error-msg {{ display: none; color: var(--bad); font-size: 11.5px; font-weight: 600; margin-top: 4px; }}
  .card.invalid .error-msg {{ display: block; }}

  .chips {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }}
  .chip {{
    border: 1px solid var(--border);
    background: var(--soft);
    color: var(--ink);
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 11.3px;
    cursor: pointer;
  }}
  .chip:hover {{ border-color: var(--accent); }}
  .chip.on {{
    background: var(--accent);
    border-color: var(--accent);
    color: #ffffff;
    font-weight: 600;
  }}

  .depth-row {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; }}
  .depth-pill {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4px 10px;
    border: 1px solid var(--border);
    border-radius: 999px;
    font-size: 11.5px;
    background: var(--soft);
    cursor: pointer;
  }}

  textarea {{
    width: 100%;
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 8px 10px;
    font: inherit;
    font-size: 12.5px;
    line-height: 1.45;
    resize: vertical;
    min-height: 62px;
    color: var(--ink);
    background: #ffffff;
  }}
  textarea:focus {{ outline: 2px solid #93c5fd; border-color: var(--accent); }}
  #p0-goal {{ min-height: 82px; }}
  #p0-refs {{ min-height: 46px; }}

  .footer-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 14px;
    padding-top: 10px;
    border-top: 1px solid var(--border);
    font-size: 11.5px;
    color: var(--muted);
  }}
</style>
</head>
<body>

<div class="toolbar">
  <div>
    <span class="toolbar-title">2A4 — Page 0 Intake</span>
    <span id="toast" class="toast"></span>
  </div>
  <div class="toolbar-actions">
    {toolbar_buttons}
  </div>
</div>
<div id="submitted-banner" class="submitted-banner" role="status" aria-live="polite"></div>

<main class="sheet">
  <header class="sheet-header">
    <div>
      <h1>Page 0 — Project Brief</h1>
      <div class="sub">Fill in what you want to build. Your agent will decide the stack, skills, fan-out plan, and visuals on Page 1 &amp; Page 2.</div>
    </div>
    <div><span class="badge">Step 1 of 3</span></div>
  </header>

  <div class="steps">
    <div class="step active">1. Page 0 · Fill Brief</div>
    <div class="step">2. Page 1 · Plan &amp; Q&amp;A</div>
    <div class="step">3. Page 2 · Visuals &amp; C4</div>
    <div class="step">4. Fan-Out Build</div>
  </div>

  <section class="card" id="card-goal">
    <div class="card-head">
      <label class="card-title" for="p0-goal">1. Main Prompt / Goal</label>
      <span class="req">Required</span>
    </div>
    <div class="hint">What are you building, and what problem should it solve? Plain words are fine.</div>
    <textarea id="p0-goal" placeholder="e.g. Parse incoming PDF invoices, check them against purchase orders in Postgres, and post a daily digest of anomalies to Slack.">{esc(pre.get("goal", ""))}</textarea>
    <div class="error-msg">Please describe your goal before generating the 2A4 spec.</div>
  </section>

  <section class="card">
    <div class="card-head">
      <label class="card-title" for="p0-target">2. Target, Output, Users &amp; Format</label>
      <span class="opt">Pick chips and/or describe</span>
    </div>
    <div class="hint">Who will use this, and what does the finished deliverable look like?</div>
    <div class="chips">{format_chip_html}</div>
    <textarea id="p0-target" placeholder="e.g. Finance ops team of 4; output is a daily Slack summary with approve/flag actions plus a CSV attachment.">{esc(pre.get("target", ""))}</textarea>
  </section>

  <section class="card">
    <div class="card-head">
      <label class="card-title" for="p0-constraints">3. Constraints &amp; Non-Goals</label>
      <span class="opt">Optional</span>
    </div>
    <div class="hint">Budget, timeline, stack or hosting limits, privacy/security rules, or things to leave out.</div>
    <div class="chips">{constraint_chip_html}</div>
    <textarea id="p0-constraints" placeholder="e.g. Under $50/mo infra, no external LLM training on invoice data, ship MVP in 1 week, reuse existing Postgres.">{esc(pre.get("constraints", ""))}</textarea>
  </section>

  <section class="card">
    <div class="card-head">
      <label class="card-title" for="p0-domain">4. Your Domain &amp; Skills</label>
      <span class="opt">Calibrates depth &amp; jargon</span>
    </div>
    <div class="hint">Your profession, tools or languages you already know, and how technical the plan should be.</div>
    <div class="depth-row">{depth_html}</div>
    <textarea id="p0-domain" placeholder="e.g. Operations engineer comfortable with Python, SQL, and Docker; prefer low-maintenance code.">{esc(pre.get("domain", ""))}</textarea>
  </section>

  <section class="card">
    <div class="card-head">
      <label class="card-title" for="p0-refs">5. Extra Context or References</label>
      <span class="opt">Optional</span>
    </div>
    <div class="hint">Existing repo/folder notes, links, or tools you want it inspired by.</div>
    <textarea id="p0-refs" placeholder="e.g. Must fit into our existing monorepo under apps/billing; inspired by ...">{esc(pre.get("references", ""))}</textarea>
  </section>

  <div class="footer-bar">
    <span>Tip: press <strong>Ctrl/Cmd + Enter</strong> to submit.</span>
    <span>The agent will draft Page 1 (plan &amp; Q&amp;A) + Page 2 (visuals) before writing any code.</span>
  </div>
</main>

<script>
const SERVE_MODE = {serve_flag};
const SUBMIT_TOKEN = {token_json};

function toggleChip(btn) {{
  btn.classList.toggle("on");
}}

function selectedChips(group) {{
  return Array.from(document.querySelectorAll(`.chip.on[data-group="${{group}}"]`)).map(b => b.dataset.value);
}}

function showToast(msg) {{
  const el = document.getElementById("toast");
  el.textContent = msg;
  setTimeout(() => {{ if (el.textContent === msg) el.textContent = ""; }}, 3000);
}}

function collectIntake() {{
  const formats = selectedChips("format");
  const constraint_tags = selectedChips("constraint");
  const depthEl = document.querySelector('input[name="p0_depth"]:checked');
  const depth = depthEl ? depthEl.value : "";

  const targetText = document.getElementById("p0-target").value.trim();
  const constraintText = document.getElementById("p0-constraints").value.trim();
  const domainText = document.getElementById("p0-domain").value.trim();

  const target = [formats.length ? "Format: " + formats.join(", ") : "", targetText].filter(Boolean).join(" — ");
  const constraints = [constraint_tags.join(", "), constraintText].filter(Boolean).join(" — ");
  const domain = [depth ? "Depth: " + depth : "", domainText].filter(Boolean).join(" — ");

  return {{
    stage: "page0",
    goal: document.getElementById("p0-goal").value.trim(),
    target: target,
    formats: formats,
    constraints: constraints,
    constraint_tags: constraint_tags,
    domain: domain,
    depth: depth,
    references: document.getElementById("p0-refs").value.trim()
  }};
}}

function formatIntakeMarkdown(p) {{
  const lines = [
    "## 2A4 Page 0 — Project Brief",
    "",
    "- **Goal:** " + (p.goal || "(not provided)"),
    "- **Target / Output / Users / Format:** " + (p.target || "(not provided)"),
    "- **Constraints:** " + (p.constraints || "(none specified)"),
    "- **Domain & Skills:** " + (p.domain || "(not specified)")
  ];
  if (p.references) {{
    lines.push("- **References:** " + p.references);
  }}
  return lines.join("\\n");
}}

function loadExample() {{
  document.getElementById("p0-goal").value = "Parse incoming PDF/email invoices, flag anomalies against purchase orders, and post a daily approval digest to Slack.";
  document.getElementById("p0-target").value = "Finance ops team (4 people); output is a Slack Block Kit digest + CSV export + audit log.";
  document.getElementById("p0-constraints").value = "Under $50/mo infra, no external LLM training on invoice data, ship MVP in 1 week, Postgres already available.";
  document.getElementById("p0-domain").value = "Operations engineer comfortable with Python, SQL, and Docker; wants low-maintenance code.";
  document.getElementById("p0-refs").value = "";
  document.querySelectorAll(".chip").forEach(b => {{
    b.classList.toggle("on", b.dataset.value === "Bot / Automation" || b.dataset.value === "No external data egress");
  }});
  document.getElementById("card-goal").classList.remove("invalid");
  showToast("Loaded example brief.");
}}

function clearForm() {{
  ["p0-goal", "p0-target", "p0-constraints", "p0-domain", "p0-refs"].forEach(id => {{
    document.getElementById(id).value = "";
  }});
  document.querySelectorAll(".chip.on").forEach(b => b.classList.remove("on"));
  document.getElementById("card-goal").classList.remove("invalid");
  showToast("Cleared.");
}}

function copyIntake() {{
  const payload = collectIntake();
  if (!payload.goal) {{
    document.getElementById("card-goal").classList.add("invalid");
    document.getElementById("p0-goal").focus();
    return;
  }}
  const text = formatIntakeMarkdown(payload);
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(text).then(() => showToast("Copied Page 0 brief!"));
  }} else {{
    prompt("Copy your Page 0 brief:", text);
  }}
}}

async function submitIntake() {{
  if (!SERVE_MODE) return copyIntake();
  const payload = collectIntake();
  const goalCard = document.getElementById("card-goal");
  if (!payload.goal) {{
    goalCard.classList.add("invalid");
    document.getElementById("p0-goal").focus();
    return;
  }}
  goalCard.classList.remove("invalid");

  const btn = document.getElementById("btn-submit");
  if (btn) btn.disabled = true;
  try {{
    const res = await fetch("/submit", {{
      method: "POST",
      headers: {{
        "Content-Type": "application/json",
        "X-2A4-Token": SUBMIT_TOKEN
      }},
      body: JSON.stringify(payload)
    }});
    if (!res.ok) throw new Error("Server returned " + res.status);
    const banner = document.getElementById("submitted-banner");
    banner.className = "submitted-banner ok";
    banner.textContent = "Page 0 sent to your agent! It is drafting Page 1 (plan & Q&A) and Page 2 (visuals) now — your 2A4 spec sheet will open next.";
    showToast("Sent to agent!");
  }} catch (err) {{
    if (btn) btn.disabled = false;
    showToast("Could not reach agent (" + err.message + "). Use Copy Brief instead.");
  }}
}}

document.addEventListener("keydown", (ev) => {{
  if ((ev.metaKey || ev.ctrlKey) && ev.key === "Enter") {{
    ev.preventDefault();
    submitIntake();
  }}
}});
document.getElementById("p0-goal").addEventListener("input", () => {{
  document.getElementById("card-goal").classList.remove("invalid");
}});
</script>
</body>
</html>
"""


def format_intake_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "## 2A4 Page 0 — Project Brief",
        "",
        f"- **Goal:** {payload.get('goal') or '(not provided)'}",
        f"- **Target / Output / Users / Format:** {payload.get('target') or '(not provided)'}",
        f"- **Constraints:** {payload.get('constraints') or '(none specified)'}",
        f"- **Domain & Skills:** {payload.get('domain') or '(not specified)'}",
    ]
    refs = (payload.get("references") or "").strip()
    if refs:
        lines.append(f"- **References:** {refs}")
    lines.extend(
        [
            "",
            "Next: Decide stack, skills, fan-out plan, folder structure, questions, C4 visuals, and output preview -> write 2a4-spec.json -> run --serve.",
        ]
    )
    return "\n".join(lines)


def _serve_html_once(
    render_fn: Any,
    validate_payload: Any,
    *,
    port: int = 0,
    open_browser: bool = True,
    on_ready: Any = None,
    ready_label: str = "2A4 sheet",
    wait_label: str = "submission in browser",
) -> dict[str, Any]:
    """Serve an HTML page on 127.0.0.1 and block until one valid POST /submit arrives."""
    token = secrets.token_urlsafe(24)
    html_bytes = render_fn(token).encode("utf-8")
    result: dict[str, Any] = {}
    submitted = threading.Event()

    class SessionHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(html_bytes)
            elif self.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self) -> None:
            if self.path != "/submit":
                self.send_response(404)
                self.end_headers()
                return

            supplied = self.headers.get("X-2A4-Token", "")
            if not hmac.compare_digest(supplied, token):
                self.send_response(403)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"invalid token"}')
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 1_000_000:
                    raise ValueError("invalid content length")
                body = self.rfile.read(length)
                payload = json.loads(body.decode("utf-8"))
                ack = validate_payload(payload)
            except Exception as exc:
                err = json.dumps({"error": str(exc)}).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
                return

            if not submitted.is_set():
                result.update(payload)
                submitted.set()

            resp = json.dumps(ack).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    server = ThreadingHTTPServer(("127.0.0.1", port), SessionHandler)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"

    if on_ready is not None:
        on_ready(url, token)
    else:
        print(f"Serving {ready_label} at {url}", file=sys.stderr, flush=True)
        print(f"Waiting for {wait_label} (Ctrl+C to cancel)...", file=sys.stderr, flush=True)

    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.server_close()

    return result


def serve_intake(
    prefill: dict[str, str] | None = None,
    *,
    port: int = 0,
    open_browser: bool = True,
    on_ready: Any = None,
) -> dict[str, Any]:
    """Serve the Page 0 intake form locally and block until the user submits."""
    def validate_intake(payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict) or not str(payload.get("goal", "")).strip():
            raise ValueError("goal is required")
        return {"ok": True, "stage": "page0"}

    return _serve_html_once(
        lambda tok: render_intake_html(prefill, serve_mode=True, submit_token=tok),
        validate_intake,
        port=port,
        open_browser=open_browser,
        on_ready=on_ready,
        ready_label="2A4 Page 0 intake",
        wait_label="Page 0 brief submission in browser",
    )


def serve_review(
    spec: dict[str, Any],
    *,
    port: int = 0,
    open_browser: bool = True,
    on_ready: Any = None,
) -> dict[str, Any]:
    """Serve the interactive 2A4 sheet locally and block until the user submits."""
    def validate_review(payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict) or payload.get("decision") not in ("approve", "revise"):
            raise ValueError("decision must be 'approve' or 'revise'")
        return {"ok": True, "decision": payload["decision"]}

    return _serve_html_once(
        lambda tok: render_html(spec, serve_mode=True, submit_token=tok),
        validate_review,
        port=port,
        open_browser=open_browser,
        on_ready=on_ready,
        ready_label="2A4 review sheet",
        wait_label="Approve & Build or Request Changes in browser",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Open Page 0 intake or render/serve a 2A4 JSON spec as a two-A4 interactive HTML sheet.")
    parser.add_argument("spec", nargs="?", type=Path, help="Path to 2A4 JSON spec file (omit when using --intake)")
    parser.add_argument("--intake", action="store_true", help="Open the interactive Page 0 intake form in the browser and print the filled brief to stdout")
    parser.add_argument("--goal", default="", help="With --intake, pre-fill the Goal field")
    parser.add_argument("--target", default="", help="With --intake, pre-fill the Target/Output/Users/Format field")
    parser.add_argument("--constraints", default="", help="With --intake, pre-fill the Constraints field")
    parser.add_argument("--domain", default="", help="With --intake, pre-fill the Domain & Skills field")
    parser.add_argument("--references", default="", help="With --intake, pre-fill the Extra Context / References field")
    parser.add_argument("--out", type=Path, help="Write standalone HTML to this path (defaults to <spec-stem>.html when rendering a spec without --serve)")
    parser.add_argument("--check", action="store_true", help="Validate spec JSON only without writing HTML")
    parser.add_argument("--serve", action="store_true", help="Serve spec locally, open in browser, wait for review submission, and print feedback to stdout")
    parser.add_argument("--no-serve", action="store_true", help="With --intake and --out, write a static Page 0 HTML file without starting a server")
    parser.add_argument("--port", type=int, default=0, help="Localhost port for --intake / --serve (default: 0 for an auto-selected free port)")
    parser.add_argument("--no-open", action="store_true", help="With --intake / --serve, print the URL instead of opening the browser")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format for --intake / --serve submission (default: markdown)")
    parser.add_argument("--response-out", type=Path, help="With --intake / --serve, also write the structured JSON response to this file")
    args = parser.parse_args()

    if args.intake:
        prefill = {
            "goal": args.goal,
            "target": args.target,
            "constraints": args.constraints,
            "domain": args.domain,
            "references": args.references,
        }
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(render_intake_html(prefill, serve_mode=False), encoding="utf-8")
            if args.no_serve:
                print(f"Wrote {args.out}")
                return 0
            print(f"Wrote static copy to {args.out}", file=sys.stderr, flush=True)
        elif args.no_serve:
            print("--no-serve requires --out", file=sys.stderr)
            return 1

        try:
            intake = serve_intake(prefill, port=args.port, open_browser=not args.no_open)
        except KeyboardInterrupt:
            print("\nCancelled before submission.", file=sys.stderr)
            return 130
        if not intake:
            print("No intake received.", file=sys.stderr)
            return 1
        if args.response_out:
            args.response_out.parent.mkdir(parents=True, exist_ok=True)
            args.response_out.write_text(json.dumps(intake, indent=2) + "\n", encoding="utf-8")
        if args.format == "json":
            print(json.dumps(intake, indent=2))
        else:
            print(format_intake_markdown(intake))
        return 0

    if not args.spec:
        parser.error("provide a spec JSON path, or use --intake to open the Page 0 form")

    try:
        data = json.loads(args.spec.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"Failed to read JSON from {args.spec}: {exc}", file=sys.stderr)
        return 1

    errors = validate_spec(data)
    if errors:
        print(f"{len(errors)} spec error(s):", *errors, sep="\n  - ", file=sys.stderr)
        return 1

    if args.check:
        print(f"OK: {args.spec} is valid.")
        return 0

    if args.serve:
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(render_html(data, serve_mode=False), encoding="utf-8")
            print(f"Wrote static copy to {args.out}", file=sys.stderr, flush=True)
        try:
            review = serve_review(data, port=args.port, open_browser=not args.no_open)
        except KeyboardInterrupt:
            print("\nCancelled before submission.", file=sys.stderr)
            return 130
        if not review:
            print("No review received.", file=sys.stderr)
            return 1
        if args.response_out:
            args.response_out.parent.mkdir(parents=True, exist_ok=True)
            args.response_out.write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")
        if args.format == "json":
            print(json.dumps(review, indent=2))
        else:
            initial_nodes = assign_c4_positions(data.get("page2", {}).get("c4_nodes", []))
            print(format_review_markdown(review, initial_nodes=initial_nodes))
        return 0

    out_path = args.out or args.spec.with_suffix(".html")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_html(data), encoding="utf-8")
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
