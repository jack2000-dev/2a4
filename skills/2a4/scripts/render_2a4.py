#!/usr/bin/env python3
"""Open Page 0 intake or render/serve a 2A4 JSON spec as a tabbed two-A4 HTML workspace.

Page 0: Interactive Project Brief (Goal, Target/Output/Users/Format, Constraints, Domain)
Page 1: Plan & Q&A (A4 Portrait print) — prerequisites, system plan, tech stack,
        skills, agent fan-out plan, folder structure, and interactive Q&A.
Page 2: Visuals & Architecture (A4 Landscape print) — interactive drag-and-drop C4
        diagram with component notes, dynamic agent fan-out graph, and output preview.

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
import textwrap
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def load_asset(filename: str) -> str:
    path = ASSETS_DIR / filename
    return path.read_text(encoding="utf-8")


def safe_inline_js(code: str) -> str:
    return code.replace("</script", "<\\/script")


def safe_inline_css(code: str) -> str:
    return code.replace("</style", "<\\/style")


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
    """Fill in spacious grid positions for any C4 node missing x/y."""
    positioned = []
    cols = 3
    for idx, raw in enumerate(nodes):
        node = dict(raw)
        if "x" not in node or "y" not in node:
            col = idx % cols
            row = idx // cols
            node["x"] = 48 + col * 260
            node["y"] = 48 + row * 165
        positioned.append(node)
    return positioned


def _truncate(text: str, limit: int) -> str:
    clean = " ".join(str(text).split())
    if len(clean) <= limit:
        return clean
    return clean[: max(1, limit - 1)].rstrip() + "…"


def render_fanout_svg(agents: dict[str, Any]) -> str:
    """Render a dynamic-height SVG of Orchestrator -> parallel workers -> Verify & Merge."""
    workers = agents.get("workers") or []
    mode = str(agents.get("mode", "Single owner"))
    count = agents.get("count", len(workers))

    display_workers = workers if workers else [{"name": "Single Owner", "slice": "End-to-end scope", "task": ""}]
    n = len(display_workers)

    width = 1040
    row_h = 56
    row_gap = 12
    pad_y = 20
    total_rows_h = n * row_h + max(0, n - 1) * row_gap
    height = max(170, total_rows_h + pad_y * 2)

    orch_x, orch_w, orch_h = 20, 210, 88
    orch_y = (height - orch_h) / 2

    gate_x, gate_w, gate_h = 815, 205, 88
    gate_y = (height - gate_h) / 2

    w_x, w_w = 305, 435
    start_y = (height - total_rows_h) / 2

    mode_lines = textwrap.wrap(mode, width=26)[:2] or ["Single owner"]

    parts = [
        f'<svg class="fanout-svg" viewBox="0 0 {width} {height}" role="img" aria-label="Agent fan-out topology">',
        "<defs>"
        '<marker id="fo-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b"/>'
        "</marker>"
        "</defs>",
    ]

    # Orchestrator node (left)
    mode_tspans = "".join(
        f'<tspan x="{orch_x + orch_w / 2}" dy="{14 if idx else 0}">{esc(line)}</tspan>'
        for idx, line in enumerate(mode_lines)
    )
    parts.append(
        f'<rect x="{orch_x}" y="{orch_y:.1f}" width="{orch_w}" height="{orch_h}" rx="10" fill="#0f172a" stroke="#0f172a"/>'
        f'<text x="{orch_x + orch_w / 2}" y="{orch_y + 24:.1f}" text-anchor="middle" fill="#f8fafc" font-size="12" font-weight="700">Orchestrator</text>'
        f'<text x="{orch_x + orch_w / 2}" y="{orch_y + 42:.1f}" text-anchor="middle" fill="#cbd5e1" font-size="10">{mode_tspans}</text>'
        f'<text x="{orch_x + orch_w / 2}" y="{orch_y + 74:.1f}" text-anchor="middle" fill="#94a3b8" font-size="9.5">{esc(count)} worker(s)</text>'
    )

    # Verify & Merge gate (right)
    parts.append(
        f'<rect x="{gate_x}" y="{gate_y:.1f}" width="{gate_w}" height="{gate_h}" rx="10" fill="#ecfdf5" stroke="#10b981" stroke-width="1.6"/>'
        f'<text x="{gate_x + gate_w / 2}" y="{gate_y + 28:.1f}" text-anchor="middle" fill="#065f46" font-size="12" font-weight="700">Verify &amp; Merge</text>'
        f'<text x="{gate_x + gate_w / 2}" y="{gate_y + 48:.1f}" text-anchor="middle" fill="#047857" font-size="10">Tests + real-surface check</text>'
        f'<text x="{gate_x + gate_w / 2}" y="{gate_y + 66:.1f}" text-anchor="middle" fill="#047857" font-size="9.5">Clean context handoff</text>'
    )

    # Worker lanes (center)
    for idx, w in enumerate(display_workers):
        wy = start_y + idx * (row_h + row_gap)
        mid_y = wy + row_h / 2
        w_name = _truncate(str(w.get("name", f"Worker {idx + 1}")), 48)
        w_slice = _truncate(str(w.get("slice", "")), 58)
        w_full = f"{w.get('name', '')}: {w.get('slice', '')} — {w.get('task', '')}"
        parts.append(
            f'<path d="M {orch_x + orch_w} {orch_y + orch_h / 2:.1f} C {orch_x + orch_w + 38} {orch_y + orch_h / 2:.1f}, {w_x - 38} {mid_y:.1f}, {w_x - 5} {mid_y:.1f}" '
            'fill="none" stroke="#94a3b8" stroke-width="1.5" marker-end="url(#fo-arrow)"/>'
            f'<path d="M {w_x + w_w} {mid_y:.1f} C {w_x + w_w + 38} {mid_y:.1f}, {gate_x - 38} {gate_y + gate_h / 2:.1f}, {gate_x - 5} {gate_y + gate_h / 2:.1f}" '
            'fill="none" stroke="#94a3b8" stroke-width="1.5" marker-end="url(#fo-arrow)"/>'
            f'<g><title>{esc(w_full)}</title>'
            f'<rect x="{w_x}" y="{wy:.1f}" width="{w_w}" height="{row_h}" rx="8" fill="#eff6ff" stroke="#3b82f6" stroke-width="1.3"/>'
            f'<text x="{w_x + 14}" y="{wy + 22:.1f}" fill="#1e3a8a" font-size="11.5" font-weight="700">{esc(w_name)}</text>'
            f'<text x="{w_x + 14}" y="{wy + 41:.1f}" fill="#334155" font-size="10" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">{esc(w_slice)}</text>'
            "</g>"
        )

    parts.append("</svg>")
    return "\n".join(parts)


def render_html(spec: dict[str, Any], *, serve_mode: bool = False, submit_token: str = "") -> str:
    title = spec.get("title", "2A4 Spec Sheet")
    subtitle = spec.get("subtitle", "Two-A4 Spec Sheet")
    date = spec.get("date", "")
    status = spec.get("status", "Draft for review")

    p0 = spec["page0"]
    p1 = spec["page1"]
    p2 = spec["page2"]

    # Page 1: Needs from you
    needs_list = p1.get("needs_from_you", [])
    needs_rows = []
    for idx, need in enumerate(needs_list):
        if isinstance(need, str):
            item, why, req = need, "", True
        else:
            item = need.get("item", "")
            why = need.get("why", "")
            req = need.get("required", True)
        badge = '<span class="pill pill-req">Required</span>' if req else '<span class="pill pill-opt">Optional</span>'
        why_html = f'<div class="check-why">{esc(why)}</div>' if why else ""
        needs_rows.append(
            f'<label class="check-row">'
            f'<input type="checkbox" data-need="{idx}" data-label="{esc(item)}">'
            f'<div class="check-body">'
            f'<div class="check-main"><strong>{esc(item)}</strong> {badge}</div>'
            f'{why_html}'
            f"</div></label>"
        )

    # Page 1: Tech stack (full-width table, never nowrap!)
    stack_rows = []
    for item in p1.get("tech_stack", []):
        stack_rows.append(
            f'<tr><td><span class="tech-name">{esc(item.get("name", ""))}</span></td>'
            f'<td>{esc(item.get("why", ""))}</td></tr>'
        )

    # Page 1: Skills (full-width table, clean skill badges)
    skill_rows = []
    for item in p1.get("skills", []):
        skill_rows.append(
            f'<tr><td><span class="skill-badge">{esc(item.get("name", ""))}</span></td>'
            f'<td>{esc(item.get("why", ""))}</td></tr>'
        )

    # Page 1: Agent Fan-Out Plan (responsive worker cards)
    agents = p1.get("agents", {})
    worker_cards = []
    for idx, w in enumerate(agents.get("workers", []), start=1):
        slice_text = w.get("slice", "")
        slice_html = f'<div class="worker-slice">{esc(slice_text)}</div>' if slice_text else ""
        worker_cards.append(
            f'<div class="worker-card">'
            f'<div class="worker-head"><span class="worker-num">W{idx}</span>'
            f'<span class="worker-name">{esc(w.get("name", f"Worker {idx}"))}</span></div>'
            f'{slice_html}'
            f'<div class="worker-task">{esc(w.get("task", ""))}</div>'
            f"</div>"
        )

    # Page 1: Folder structure (full-width dark code card)
    folder_raw = p1.get("folder_structure", [])
    folder_text = "\n".join(folder_raw) if isinstance(folder_raw, list) else str(folder_raw)

    # Page 1: Questions
    questions_list = p1.get("questions", [])
    question_blocks = []
    for idx, q in enumerate(questions_list, start=1):
        qid = q.get("id", f"q{idx}")
        qtext = q.get("question", "")
        options = q.get("options", [])
        recommended = q.get("recommended", options[0] if options else "")
        qwhy = q.get("why", "")
        opt_html = []
        for opt in options:
            checked = " checked" if opt == recommended else ""
            opt_html.append(
                f'<label class="opt-card">'
                f'<input type="radio" name="q_{esc(qid)}" value="{esc(opt)}"{checked}>'
                f'<span>{esc(opt)}</span>'
                f"</label>"
            )
        qwhy_html = f'<div class="q-why">{esc(qwhy)}</div>' if qwhy else ""
        question_blocks.append(
            f'<div class="q-card" data-qid="{esc(qid)}" data-qtext="{esc(qtext)}">'
            f'<div class="q-head"><span class="q-num">Q{idx}</span><span class="q-title">{esc(qtext)}</span></div>'
            f'{qwhy_html}'
            f'<div class="opt-list">{"".join(opt_html)}</div>'
            f'<input class="q-custom" type="text" placeholder="Or type a custom answer / override..." data-custom="{esc(qid)}">'
            f"</div>"
        )

    # Page 2: C4 interactive data & Output preview
    c4_nodes = assign_c4_positions(p2.get("c4_nodes", []))
    c4_edges = p2.get("c4_edges", [])
    config_json = json.dumps(
        {
            "c4Initial": {"nodes": c4_nodes, "edges": c4_edges},
            "serveMode": serve_mode,
            "submitToken": submit_token,
        }
    ).replace("</", "<\\/")

    preview = p2.get("output_preview", {})
    preview_title = preview.get("title", "Output preview")
    preview_lines = preview.get("lines", [])
    preview_text = "\n".join(preview_lines) if isinstance(preview_lines, list) else str(preview_lines)
    fanout_svg = render_fanout_svg(agents)

    styles_css = safe_inline_css(load_asset("styles.css"))
    spec_js = safe_inline_js(load_asset("spec.js"))

    if serve_mode:
        topbar_actions = (
            '<button type="button" class="btn btn-approve" id="btn-approve">Approve &amp; Build</button>'
            '<button type="button" class="btn btn-revise" id="btn-revise">Request Changes</button>'
            '<button type="button" class="btn btn-ghost js-copy-answers">Copy</button>'
            '<button type="button" class="btn btn-ghost" onclick="window.print()">Print 2×A4</button>'
        )
        bottom_final_action = (
            '<button type="button" class="btn btn-approve" id="btn-approve-bottom">Approve &amp; Build &rarr;</button>'
        )
    else:
        topbar_actions = (
            '<button type="button" class="btn btn-primary js-copy-answers">Copy Answers for Agent</button>'
            '<button type="button" class="btn btn-ghost" onclick="window.print()">Print / Save 2×A4 PDF</button>'
        )
        bottom_final_action = (
            '<button type="button" class="btn btn-primary js-copy-answers">Copy Answers for Agent</button>'
        )

    date_html = f" · {esc(date)}" if date else ""
    needs_total = len(needs_list)
    q_total = len(questions_list)
    node_total = len(c4_nodes)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — 2A4 Spec Sheet</title>
<style>
{styles_css}
</style>
</head>
<body>

<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <span class="brand-mark">2A4</span>
      <span class="brand-title">{esc(title)}</span>
      <span class="status-pill">{esc(status)}</span>
      <span id="toast" class="toast" role="status" aria-live="polite"></span>
    </div>

    <nav class="tab-bar" role="tablist" aria-label="2A4 Pages">
      <button type="button" class="tab-btn" role="tab" data-tab="page0">Page 0 · Brief</button>
      <button type="button" class="tab-btn active" role="tab" data-tab="page1">
        Page 1 · Plan &amp; Q&amp;A <span class="tab-badge" id="badge-questions">{q_total}/{q_total}</span>
      </button>
      <button type="button" class="tab-btn" role="tab" data-tab="page2">
        Page 2 · Visuals <span class="tab-badge" id="badge-nodes">{node_total}</span>
      </button>
      <button type="button" class="tab-btn" role="tab" data-tab="all" title="Show all pages stacked">All</button>
    </nav>

    <div class="topbar-actions">
      {topbar_actions}
    </div>
  </div>
</header>

<div id="submitted-banner" class="submitted-banner" role="status" aria-live="polite"></div>

<main class="workspace">

  <!-- TAB 0: PAGE 0 BRIEF -->
  <section class="tab-panel sheet-narrow" data-panel="page0" aria-label="Page 0: Project Brief">
    <div class="page-hero">
      <div>
        <h1>Page 0 — Project Brief</h1>
        <div class="page-sub">Edit any intake assumption below before approving. Changes are sent straight back to your agent.</div>
      </div>
      <div class="page-meta">Intake Brief{date_html}</div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">Intake Fields (Editable)</h2>
        <span class="card-counter">4 fields</span>
      </div>
      <div class="p0-grid">
        <div class="p0-field">
          <label for="p0-goal">Main Prompt / Goal</label>
          <textarea id="p0-goal" rows="4">{esc(p0.get("goal", ""))}</textarea>
        </div>
        <div class="p0-field">
          <label for="p0-target">Target, Output, Users &amp; Format</label>
          <textarea id="p0-target" rows="4">{esc(p0.get("target", ""))}</textarea>
        </div>
        <div class="p0-field">
          <label for="p0-constraints">Constraints &amp; Non-Goals</label>
          <textarea id="p0-constraints" rows="4">{esc(p0.get("constraints", ""))}</textarea>
        </div>
        <div class="p0-field">
          <label for="p0-domain">Your Domain &amp; Skills</label>
          <textarea id="p0-domain" rows="4">{esc(p0.get("domain", ""))}</textarea>
        </div>
      </div>
    </div>

    <div class="tab-nav">
      <span class="muted">Shortcuts: press <strong>1</strong>, <strong>2</strong>, <strong>3</strong> to switch tabs</span>
      <button type="button" class="btn btn-primary" data-goto-tab="page1">Next: Page 1 · Plan &amp; Q&amp;A &rarr;</button>
    </div>
  </section>

  <!-- TAB 1: PAGE 1 PLAN & Q&A (A4 PORTRAIT PRINT) -->
  <section class="tab-panel active sheet-narrow" data-panel="page1" aria-label="Page 1: Plan and Q&A">
    <div class="page-hero">
      <div>
        <h1>{esc(title)}</h1>
        <div class="page-sub">{esc(subtitle)}</div>
      </div>
      <div class="page-meta">Page 1 of 2 · A4 Portrait{date_html}</div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">What I Need From You</h2>
        <span class="card-counter" id="badge-needs">0/{needs_total} ready</span>
      </div>
      <div class="checklist">
        {"".join(needs_rows) or '<div class="muted">No prerequisites needed before build.</div>'}
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">Brief System Plan</h2>
      </div>
      <div class="plan-callout">{esc(p1.get("plan_summary", ""))}</div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">Tech Stack</h2>
        <span class="card-counter">{len(p1.get("tech_stack", []))} choices</span>
      </div>
      <table class="spec-table">
        <colgroup><col class="col-name"><col class="col-why"></colgroup>
        <thead><tr><th>Technology</th><th>Why (one line)</th></tr></thead>
        <tbody>{"".join(stack_rows)}</tbody>
      </table>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">Skills to Use</h2>
        <span class="card-counter">{len(p1.get("skills", []))} skills</span>
      </div>
      <table class="spec-table">
        <colgroup><col class="col-skill"><col class="col-why"></colgroup>
        <thead><tr><th>Skill</th><th>Why (one line)</th></tr></thead>
        <tbody>{"".join(skill_rows) or '<tr><td colspan="2" class="muted">No extra skills required.</td></tr>'}</tbody>
      </table>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">Agent Fan-Out Plan</h2>
        <span class="card-counter">{esc(agents.get("count", 0))} worker(s)</span>
      </div>
      <div class="agent-summary">
        <span class="mode-pill">{esc(agents.get("mode", "Single owner"))}</span>
        <span class="count-pill">{esc(agents.get("count", 0))} parallel slice(s)</span>
      </div>
      <p class="agent-why">{esc(agents.get("why", ""))}</p>
      <div class="worker-grid">{"".join(worker_cards)}</div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">Folder Structure</h2>
        <button type="button" class="btn btn-sm code-copy-btn" id="btn-copy-tree">Copy Tree</button>
      </div>
      <div class="code-card">
        <div class="code-bar">
          <div class="dots"><span></span><span></span><span></span></div>
          <span>Project layout</span>
        </div>
        <pre class="tree" id="folder-tree">{esc(folder_text)}</pre>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">Questions &amp; Extra Requirements</h2>
        <span class="card-counter">{q_total} decision(s)</span>
      </div>
      <div class="q-list">
        {"".join(question_blocks) or '<div class="muted">No open questions.</div>'}
      </div>
      <div class="extra-wrap">
        <label for="extra-req">Extra requirements or adjustments</label>
        <textarea id="extra-req" class="extra-box" rows="3" placeholder="Add any extra requirements, scope changes, or constraints before building..."></textarea>
      </div>
    </div>

    <div class="tab-nav">
      <button type="button" class="btn btn-sm" data-goto-tab="page0">&larr; Page 0 · Brief</button>
      <button type="button" class="btn btn-primary" data-goto-tab="page2">Next: Page 2 · Visuals &rarr;</button>
    </div>
  </section>

  <!-- TAB 2: PAGE 2 VISUALS & ARCHITECTURE (A4 LANDSCAPE PRINT) -->
  <section class="tab-panel sheet-wide" data-panel="page2" aria-label="Page 2: Architecture Visuals">
    <div class="page-hero">
      <div>
        <h1>{esc(title)} — Architecture &amp; Output Visuals</h1>
        <div class="page-sub">{esc(p2.get("c4_title", "C4 Architecture, Agent Fan-Out Topology, and Output Preview"))}</div>
      </div>
      <div class="page-meta">Page 2 of 2 · A4 Landscape{date_html}</div>
    </div>

    <div class="card c4-card">
      <div class="c4-toolbar">
        <div>
          <h2 class="card-title" style="margin:0">C4 System &amp; Container Diagram</h2>
          <div class="legend">
            <span><i class="dot" style="background:#1e3a8a"></i>Person</span>
            <span><i class="dot" style="background:#1d4ed8"></i>System</span>
            <span><i class="dot" style="background:#2563eb"></i>Container</span>
            <span><i class="dot" style="background:#7c3aed"></i>Component</span>
            <span><i class="dot" style="background:#0f766e"></i>Database</span>
            <span><i class="dot" style="background:#64748b"></i>External</span>
          </div>
        </div>
        <div class="c4-controls">
          <button type="button" class="btn btn-sm" id="c4-zoom-out" title="Zoom out">&minus;</button>
          <span id="c4-zoom-label" class="zoom-label">100%</span>
          <button type="button" class="btn btn-sm" id="c4-zoom-in" title="Zoom in">+</button>
          <button type="button" class="btn btn-sm" id="c4-fit">Fit</button>
          <button type="button" class="btn btn-sm" id="c4-reset">Reset</button>
        </div>
      </div>

      <div class="c4-stage">
        <svg id="c4-svg" viewBox="0 0 900 440" role="img" aria-label="Interactive C4 diagram"></svg>
      </div>

      <div class="c4-inspector" id="c4-inspector">
        <div class="inspector-top">
          <div>
            <strong id="c4-inspector-title">Click a node to inspect or annotate</strong>
            <span id="c4-inspector-meta" class="muted"></span>
          </div>
          <span class="muted print-hide">Drag any box to rearrange layout</span>
        </div>
        <div id="c4-inspector-desc" class="inspector-desc">Select any box in the C4 diagram to view its details or attach a review note for your agent.</div>
        <div class="c4-note-row">
          <input id="c4-note-input" type="text" placeholder="Select a node above, then type a note or requested change on it..." disabled>
          <button type="button" class="btn btn-sm" id="c4-note-save" disabled>Add Note</button>
        </div>
        <div id="c4-notes-list" class="notes-list"></div>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">Agent Fan-Out Topology</h2>
        <span class="card-counter">Context-window isolation</span>
      </div>
      <div class="fanout-stage">
        {fanout_svg}
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <h2 class="card-title">{esc(preview_title)}</h2>
        <span class="card-counter">Output preview</span>
      </div>
      <div class="preview-window">
        <div class="preview-bar">
          <div class="dots"><span></span><span></span><span></span></div>
          <span>{esc(preview.get("kind", "preview"))}</span>
        </div>
        <pre class="preview-code">{esc(preview_text)}</pre>
      </div>
    </div>

    <div class="tab-nav">
      <button type="button" class="btn btn-sm" data-goto-tab="page1">&larr; Page 1 · Plan &amp; Q&amp;A</button>
      {bottom_final_action}
    </div>
  </section>

</main>

<script>
window.__2A4_CONFIG__ = {config_json};
{spec_js}
</script>
</body>
</html>
"""


def render_intake_html(
    prefill: dict[str, str] | None = None,
    *,
    serve_mode: bool = False,
    submit_token: str = "",
) -> str:
    """Render the interactive Page 0 intake template/framework for the browser."""
    pre = prefill or {}
    config_json = json.dumps({"serveMode": serve_mode, "submitToken": submit_token}).replace("</", "<\\/")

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
        f'<button type="button" class="chip" data-group="format" data-value="{esc(label)}">{esc(label)}</button>'
        for label in format_chips
    )
    constraint_chip_html = "".join(
        f'<button type="button" class="chip" data-group="constraint" data-value="{esc(label)}">{esc(label)}</button>'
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
            '<button type="button" class="btn btn-approve" id="btn-submit">Generate 2A4 Spec &rarr;</button>'
            '<button type="button" class="btn btn-ghost" id="btn-example">Load Example</button>'
            '<button type="button" class="btn btn-ghost" id="btn-clear">Clear</button>'
            '<button type="button" class="btn btn-ghost" id="btn-copy">Copy Brief</button>'
        )
    else:
        toolbar_buttons = (
            '<button type="button" class="btn btn-primary" id="btn-copy">Copy Brief for Agent</button>'
            '<button type="button" class="btn btn-ghost" id="btn-example">Load Example</button>'
            '<button type="button" class="btn btn-ghost" id="btn-clear">Clear</button>'
        )

    styles_css = safe_inline_css(load_asset("styles.css"))
    intake_js = safe_inline_js(load_asset("intake.js"))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>2A4 — Page 0 Intake Framework</title>
<style>
{styles_css}
</style>
</head>
<body>

<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <span class="brand-mark">2A4</span>
      <span class="brand-title">Page 0 · Intake Framework</span>
      <span id="toast" class="toast" role="status" aria-live="polite"></span>
    </div>
    <div class="topbar-actions">
      {toolbar_buttons}
    </div>
  </div>
</header>

<div id="submitted-banner" class="submitted-banner" role="status" aria-live="polite"></div>

<main class="workspace">
  <div class="sheet-narrow">
    <div class="page-hero">
      <div>
        <h1>Page 0 — Project Brief</h1>
        <div class="page-sub">Fill in what you want to build. Your agent will decide the stack, skills, fan-out plan, and visuals on Page 1 &amp; Page 2.</div>
      </div>
      <div class="page-meta">Step 1 of 3</div>
    </div>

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
      <textarea id="p0-goal" rows="4" placeholder="e.g. Parse incoming PDF invoices, check them against purchase orders in Postgres, and post a daily digest of anomalies to Slack.">{esc(pre.get("goal", ""))}</textarea>
      <div class="error-msg">Please describe your goal before generating the 2A4 spec.</div>
    </section>

    <section class="card">
      <div class="card-head">
        <label class="card-title" for="p0-target">2. Target, Output, Users &amp; Format</label>
        <span class="opt">Pick chips and/or describe</span>
      </div>
      <div class="hint">Who will use this, and what does the finished deliverable look like?</div>
      <div class="chips">{format_chip_html}</div>
      <textarea id="p0-target" rows="3" placeholder="e.g. Finance ops team of 4; output is a daily Slack summary with approve/flag actions plus a CSV attachment.">{esc(pre.get("target", ""))}</textarea>
    </section>

    <section class="card">
      <div class="card-head">
        <label class="card-title" for="p0-constraints">3. Constraints &amp; Non-Goals</label>
        <span class="opt">Optional</span>
      </div>
      <div class="hint">Budget, timeline, stack or hosting limits, privacy/security rules, or things to leave out.</div>
      <div class="chips">{constraint_chip_html}</div>
      <textarea id="p0-constraints" rows="3" placeholder="e.g. Under $50/mo infra, no external LLM training on invoice data, ship MVP in 1 week, reuse existing Postgres.">{esc(pre.get("constraints", ""))}</textarea>
    </section>

    <section class="card">
      <div class="card-head">
        <label class="card-title" for="p0-domain">4. Your Domain &amp; Skills</label>
        <span class="opt">Calibrates depth &amp; jargon</span>
      </div>
      <div class="hint">Your profession, tools or languages you already know, and how technical the plan should be.</div>
      <div class="depth-row">{depth_html}</div>
      <textarea id="p0-domain" rows="3" placeholder="e.g. Operations engineer comfortable with Python, SQL, and Docker; prefer low-maintenance code.">{esc(pre.get("domain", ""))}</textarea>
    </section>

    <section class="card">
      <div class="card-head">
        <label class="card-title" for="p0-refs">5. Extra Context or References</label>
        <span class="opt">Optional</span>
      </div>
      <div class="hint">Existing repo/folder notes, links, or tools you want it inspired by.</div>
      <textarea id="p0-refs" rows="2" placeholder="e.g. Must fit into our existing monorepo under apps/billing; inspired by ...">{esc(pre.get("references", ""))}</textarea>
    </section>

    <div class="tab-nav">
      <span class="muted">Tip: press <strong>Ctrl/Cmd + Enter</strong> to submit.</span>
      <span class="muted">Your agent will draft Page 1 (plan &amp; Q&amp;A) + Page 2 (visuals) before writing code.</span>
    </div>
  </div>
</main>

<script>
window.__2A4_INTAKE__ = {config_json};
{intake_js}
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

    node_notes = payload.get("node_notes") or []
    if node_notes:
        lines.extend(["", "### Component Notes"])
        for note in node_notes:
            label = note.get("label") or note.get("id") or "component"
            lines.append(f"- **{label}:** {note.get('note', '')}")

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
    parser = argparse.ArgumentParser(description="Open Page 0 intake or render/serve a 2A4 JSON spec as a tabbed two-A4 interactive HTML sheet.")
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
