(() => {
  "use strict";

  const CFG = window.__2A4_CONFIG__ || {
    c4Initial: { nodes: [], edges: [] },
    serveMode: false,
    submitToken: "",
  };

  const KIND_STYLE = {
    person: { fill: "#1e3a8a", stroke: "#1e3a8a", text: "#ffffff", sub: "#bfdbfe", tag: "PERSON", dash: "" },
    system: { fill: "#1d4ed8", stroke: "#1d4ed8", text: "#ffffff", sub: "#dbeafe", tag: "SYSTEM", dash: "" },
    container: { fill: "#eff6ff", stroke: "#2563eb", text: "#0f172a", sub: "#334155", tag: "CONTAINER", dash: "" },
    component: { fill: "#f5f3ff", stroke: "#7c3aed", text: "#0f172a", sub: "#4c1d95", tag: "COMPONENT", dash: "" },
    database: { fill: "#f0fdfa", stroke: "#0f766e", text: "#0f172a", sub: "#115e59", tag: "DATABASE", dash: "" },
    external: { fill: "#f8fafc", stroke: "#64748b", text: "#0f172a", sub: "#475569", tag: "EXTERNAL", dash: "5 3" },
  };

  const NODE_W = 196;
  const NODE_H = 84;

  let c4State = deepClone(CFG.c4Initial || { nodes: [], edges: [] });
  let selectedNodeId = null;
  let nodeNotes = {};
  let baseViewBox = { x: 0, y: 0, w: 900, h: 440 };
  let viewBox = { x: 0, y: 0, w: 900, h: 440 };
  let zoomLevel = 1;
  let edgeLayer = null;
  let nodeLayer = null;
  let labelLayer = null;
  let nodeGroups = new Map();

  function deepClone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function showToast(msg) {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => {
      if (el.textContent === msg) el.textContent = "";
    }, 3000);
  }

  function svgEl(tag, attrs = {}) {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v !== "" && v !== null && v !== undefined) {
        el.setAttribute(k, String(v));
      }
    }
    return el;
  }

  function wrapLines(text, maxChars, maxLines) {
    const words = String(text || "").trim().split(/\s+/).filter(Boolean);
    if (!words.length) return [];
    const lines = [];
    let current = "";
    for (const word of words) {
      const candidate = current ? `${current} ${word}` : word;
      if (candidate.length <= maxChars) {
        current = candidate;
      } else if (!current) {
        lines.push(word.slice(0, Math.max(1, maxChars - 1)) + "…");
        current = "";
      } else {
        lines.push(current);
        current = word;
      }
      if (lines.length === maxLines) break;
    }
    if (current && lines.length < maxLines) {
      lines.push(current.length > maxChars ? current.slice(0, maxChars - 1) + "…" : current);
    }
    if (lines.length === maxLines && words.join(" ").length > lines.join(" ").length) {
      const last = lines[maxLines - 1];
      if (!last.endsWith("…")) {
        lines[maxLines - 1] = last.slice(0, Math.max(1, maxChars - 1)) + "…";
      }
    }
    return lines;
  }

  // --------------------------------------------------------------------------
  // Tab Navigation
  // --------------------------------------------------------------------------

  const VALID_TABS = new Set(["page0", "page1", "page2", "all"]);

  function setTab(name, { scroll = true, updateHash = true } = {}) {
    if (!VALID_TABS.has(name)) name = "page1";
    document.body.classList.toggle("view-all", name === "all");

    document.querySelectorAll(".tab-btn[data-tab]").forEach((btn) => {
      const isActive = btn.dataset.tab === name;
      btn.classList.toggle("active", isActive);
      btn.setAttribute("aria-selected", isActive ? "true" : "false");
    });

    document.querySelectorAll(".tab-panel[data-panel]").forEach((panel) => {
      panel.classList.toggle("active", name === "all" || panel.dataset.panel === name);
    });

    if (updateHash) {
      try {
        history.replaceState(null, "", `#${name}`);
      } catch (_) {}
    }

    if (name === "page2" || name === "all") {
      requestAnimationFrame(() => fitC4());
    }
    if (scroll) {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  function initTabs() {
    document.querySelectorAll(".tab-btn[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => setTab(btn.dataset.tab));
    });
    document.querySelectorAll("[data-goto-tab]").forEach((btn) => {
      btn.addEventListener("click", () => setTab(btn.dataset.gotoTab));
    });

    document.addEventListener("keydown", (ev) => {
      const tag = (ev.target && ev.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (ev.target && ev.target.isContentEditable)) {
        return;
      }
      if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
      if (ev.key === "1") setTab("page0");
      else if (ev.key === "2") setTab("page1");
      else if (ev.key === "3") setTab("page2");
      else if (ev.key === "4") setTab("all");
    });

    const initialHash = (window.location.hash || "").replace(/^#/, "");
    setTab(VALID_TABS.has(initialHash) ? initialHash : "page1", { scroll: false, updateHash: false });
  }

  // --------------------------------------------------------------------------
  // Live Counters & Copy Tree
  // --------------------------------------------------------------------------

  function updateCounters() {
    const needs = Array.from(document.querySelectorAll("input[data-need]"));
    const needsBadge = document.getElementById("badge-needs");
    if (needsBadge) {
      const checked = needs.filter((cb) => cb.checked).length;
      needsBadge.textContent = `${checked}/${needs.length} ready`;
    }

    const qCards = Array.from(document.querySelectorAll(".q-card"));
    const qBadge = document.getElementById("badge-questions");
    if (qBadge) {
      let answered = 0;
      qCards.forEach((card) => {
        const qid = card.dataset.qid;
        const selected = card.querySelector(`input[name="q_${qid}"]:checked`);
        const customEl = card.querySelector(`input[data-custom="${qid}"]`);
        const custom = customEl ? customEl.value.trim() : "";
        if (custom || selected) answered += 1;
      });
      qBadge.textContent = `${answered}/${qCards.length}`;
    }
  }

  function initInteractiveLists() {
    document.querySelectorAll("input[data-need]").forEach((cb) => {
      cb.addEventListener("change", updateCounters);
    });
    document.querySelectorAll(".q-card input").forEach((el) => {
      el.addEventListener("change", updateCounters);
      el.addEventListener("input", updateCounters);
    });

    const copyTreeBtn = document.getElementById("btn-copy-tree");
    if (copyTreeBtn) {
      copyTreeBtn.addEventListener("click", () => {
        const treeEl = document.getElementById("folder-tree");
        const text = treeEl ? treeEl.textContent : "";
        copyText(text, "Copied folder structure!");
      });
    }

    updateCounters();
  }

  // --------------------------------------------------------------------------
  // Interactive C4 SVG Diagram Engine
  // --------------------------------------------------------------------------

  function clipToBox(cx, cy, tx, ty, w, h, pad) {
    const dx = tx - cx;
    const dy = ty - cy;
    const hw = w / 2 + pad;
    const hh = h / 2 + pad;
    if (dx === 0 && dy === 0) return { x: cx, y: cy };
    const sx = dx !== 0 ? hw / Math.abs(dx) : Infinity;
    const sy = dy !== 0 ? hh / Math.abs(dy) : Infinity;
    const t = Math.min(sx, sy);
    return { x: cx + dx * t, y: cy + dy * t };
  }

  function applyViewBox() {
    const svg = document.getElementById("c4-svg");
    if (!svg) return;
    svg.setAttribute("viewBox", `${viewBox.x.toFixed(1)} ${viewBox.y.toFixed(1)} ${viewBox.w.toFixed(1)} ${viewBox.h.toFixed(1)}`);
    const label = document.getElementById("c4-zoom-label");
    if (label) {
      label.textContent = `${Math.round(zoomLevel * 100)}%`;
    }
  }

  function fitC4() {
    const nodes = c4State.nodes || [];
    if (!nodes.length) {
      baseViewBox = { x: 0, y: 0, w: 900, h: 440 };
    } else {
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      for (const n of nodes) {
        minX = Math.min(minX, n.x);
        minY = Math.min(minY, n.y);
        maxX = Math.max(maxX, n.x + NODE_W);
        maxY = Math.max(maxY, n.y + NODE_H);
      }
      const pad = 48;
      const contentW = Math.max(760, maxX - minX + pad * 2);
      const contentH = Math.max(420, maxY - minY + pad * 2);
      const cx = (minX + maxX) / 2;
      const cy = (minY + maxY) / 2;
      baseViewBox = {
        x: cx - contentW / 2,
        y: cy - contentH / 2,
        w: contentW,
        h: contentH,
      };
    }
    zoomLevel = 1;
    viewBox = { ...baseViewBox };
    applyViewBox();
  }

  function zoomC4(factor) {
    const nextZoom = Math.max(0.45, Math.min(2.4, zoomLevel * factor));
    const ratio = zoomLevel / nextZoom;
    const cx = viewBox.x + viewBox.w / 2;
    const cy = viewBox.y + viewBox.h / 2;
    viewBox.w *= ratio;
    viewBox.h *= ratio;
    viewBox.x = cx - viewBox.w / 2;
    viewBox.y = cy - viewBox.h / 2;
    zoomLevel = nextZoom;
    applyViewBox();
  }

  function renderEdges() {
    if (!edgeLayer) return;
    edgeLayer.replaceChildren();
    if (labelLayer) labelLayer.replaceChildren();

    const byId = Object.fromEntries((c4State.nodes || []).map((n) => [n.id, n]));
    const edges = c4State.edges || [];
    const pairSet = new Set(edges.map((e) => `${e.from}::${e.to}`));

    for (const edge of edges) {
      const a = byId[edge.from];
      const b = byId[edge.to];
      if (!a || !b) continue;

      const ax = a.x + NODE_W / 2;
      const ay = a.y + NODE_H / 2;
      const bx = b.x + NODE_W / 2;
      const by = b.y + NODE_H / 2;

      const start = clipToBox(ax, ay, bx, by, NODE_W, NODE_H, 2);
      const end = clipToBox(bx, by, ax, ay, NODE_W, NODE_H, 6);

      const isBidi = pairSet.has(`${edge.to}::${edge.from}`);
      let labelX = (start.x + end.x) / 2;
      let labelY = (start.y + end.y) / 2;

      if (isBidi) {
        const dx = end.x - start.x;
        const dy = end.y - start.y;
        const dist = Math.hypot(dx, dy) || 1;
        const nx = (-dy / dist) * 26;
        const ny = (dx / dist) * 26;
        const ctrlX = (start.x + end.x) / 2 + nx;
        const ctrlY = (start.y + end.y) / 2 + ny;
        edgeLayer.appendChild(
          svgEl("path", {
            d: `M ${start.x.toFixed(1)} ${start.y.toFixed(1)} Q ${ctrlX.toFixed(1)} ${ctrlY.toFixed(1)} ${end.x.toFixed(1)} ${end.y.toFixed(1)}`,
            fill: "none",
            stroke: "#64748b",
            "stroke-width": "1.65",
            "marker-end": "url(#c4-arrow)",
          })
        );
        labelX = 0.25 * start.x + 0.5 * ctrlX + 0.25 * end.x;
        labelY = 0.25 * start.y + 0.5 * ctrlY + 0.25 * end.y;
      } else {
        edgeLayer.appendChild(
          svgEl("line", {
            x1: start.x.toFixed(1),
            y1: start.y.toFixed(1),
            x2: end.x.toFixed(1),
            y2: end.y.toFixed(1),
            stroke: "#64748b",
            "stroke-width": "1.65",
            "marker-end": "url(#c4-arrow)",
          })
        );
      }

      if (edge.label) {
        const textVal = String(edge.label);
        const pillW = Math.max(36, textVal.length * 6.3 + 14);
        const pillH = 18;
        const targetLayer = labelLayer || edgeLayer;
        targetLayer.appendChild(
          svgEl("rect", {
            x: (labelX - pillW / 2).toFixed(1),
            y: (labelY - pillH / 2 - 1).toFixed(1),
            width: pillW.toFixed(1),
            height: pillH,
            rx: "9",
            fill: "#ffffff",
            stroke: "#cbd5e1",
            "stroke-width": "1",
          })
        );
        const txt = svgEl("text", {
          x: labelX.toFixed(1),
          y: (labelY + 3).toFixed(1),
          "text-anchor": "middle",
          fill: "#334155",
          "font-size": "10",
          "font-weight": "600",
        });
        txt.textContent = textVal;
        targetLayer.appendChild(txt);
      }
    }
  }

  function updateNodeNoteBadges() {
    for (const [id, g] of nodeGroups.entries()) {
      const dot = g.querySelector(".node-note-dot");
      if (dot) {
        dot.style.display = nodeNotes[id] ? "inline" : "none";
      }
    }
  }

  function selectNode(node) {
    selectedNodeId = node ? node.id : null;
    for (const [id, g] of nodeGroups.entries()) {
      g.classList.toggle("selected", id === selectedNodeId);
    }

    const titleEl = document.getElementById("c4-inspector-title");
    const metaEl = document.getElementById("c4-inspector-meta");
    const descEl = document.getElementById("c4-inspector-desc");
    const inputEl = document.getElementById("c4-note-input");
    const saveBtn = document.getElementById("c4-note-save");

    if (!node) {
      if (titleEl) titleEl.textContent = "Click a node to inspect or annotate";
      if (metaEl) metaEl.textContent = "";
      if (descEl) descEl.textContent = "Select any box in the C4 diagram to view its details or attach a review note for your agent.";
      if (inputEl) {
        inputEl.value = "";
        inputEl.disabled = true;
      }
      if (saveBtn) saveBtn.disabled = true;
      return;
    }

    if (titleEl) titleEl.textContent = node.label || node.id;
    if (metaEl) metaEl.textContent = ` · ${(node.kind || "container").toUpperCase()}${node.tech ? ` · ${node.tech}` : ""}`;
    if (descEl) descEl.textContent = node.desc || "No description provided.";
    if (inputEl) {
      inputEl.disabled = false;
      inputEl.value = nodeNotes[node.id] ? nodeNotes[node.id].note : "";
      inputEl.placeholder = `Add a review note or requested change for ${node.label || node.id}...`;
    }
    if (saveBtn) saveBtn.disabled = false;
  }

  function renderNotesList() {
    const listEl = document.getElementById("c4-notes-list");
    if (!listEl) return;
    listEl.replaceChildren();

    Object.entries(nodeNotes).forEach(([id, entry]) => {
      const chip = document.createElement("span");
      chip.className = "node-note-chip";

      const strong = document.createElement("strong");
      strong.textContent = `${entry.label}:`;
      const text = document.createTextNode(` ${entry.note}`);
      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.title = "Remove note";
      removeBtn.textContent = "×";
      removeBtn.addEventListener("click", () => {
        delete nodeNotes[id];
        renderNotesList();
        updateNodeNoteBadges();
        if (selectedNodeId === id) {
          const inputEl = document.getElementById("c4-note-input");
          if (inputEl) inputEl.value = "";
        }
      });

      chip.appendChild(strong);
      chip.appendChild(text);
      chip.appendChild(removeBtn);
      listEl.appendChild(chip);
    });
  }

  function buildC4() {
    const svg = document.getElementById("c4-svg");
    if (!svg) return;
    svg.replaceChildren();
    nodeGroups.clear();

    const defs = svgEl("defs");
    const marker = svgEl("marker", {
      id: "c4-arrow",
      viewBox: "0 0 10 10",
      refX: "9",
      refY: "5",
      markerWidth: "6",
      markerHeight: "6",
      orient: "auto-start-reverse",
    });
    marker.appendChild(svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "#64748b" }));
    defs.appendChild(marker);
    svg.appendChild(defs);

    edgeLayer = svgEl("g", { class: "c4-edges" });
    nodeLayer = svgEl("g", { class: "c4-nodes" });
    labelLayer = svgEl("g", { class: "c4-labels", "pointer-events": "none" });
    svg.appendChild(edgeLayer);
    svg.appendChild(nodeLayer);
    svg.appendChild(labelLayer);

    for (const node of c4State.nodes || []) {
      const st = KIND_STYLE[node.kind] || KIND_STYLE.container;
      const g = svgEl("g", {
        class: "c4-node",
        "data-node-id": node.id,
        transform: `translate(${node.x}, ${node.y})`,
      });

      // Outer box
      const rx = node.kind === "database" ? "14" : "10";
      g.appendChild(
        svgEl("rect", {
          class: "node-frame",
          width: NODE_W,
          height: NODE_H,
          rx: rx,
          fill: st.fill,
          stroke: st.stroke,
          "stroke-width": "1.7",
          "stroke-dasharray": st.dash,
        })
      );

      if (node.kind === "database") {
        g.appendChild(
          svgEl("path", {
            d: `M 4 14 Q ${NODE_W / 2} 22 ${NODE_W - 4} 14`,
            fill: "none",
            stroke: st.stroke,
            "stroke-width": "1.2",
            opacity: "0.45",
          })
        );
      }

      // Kind tag
      const tag = svgEl("text", {
        x: "12",
        y: node.kind === "database" ? "26" : "17",
        fill: st.sub,
        "font-size": "8.5",
        "font-weight": "800",
        "letter-spacing": "0.07em",
      });
      tag.textContent = st.tag;
      g.appendChild(tag);

      // Note indicator badge (top-right)
      const noteDot = svgEl("circle", {
        class: "node-note-dot",
        cx: NODE_W - 12,
        cy: 13,
        r: 4.5,
        fill: "#f59e0b",
        stroke: "#ffffff",
        "stroke-width": "1.5",
        style: nodeNotes[node.id] ? "display:inline" : "display:none",
      });
      g.appendChild(noteDot);

      // Auto-wrapped label (up to 2 lines)
      const titleLines = wrapLines(node.label || node.id, 22, 2);
      const titleStartY = node.kind === "database" ? 43 : 35;
      const titleEl = svgEl("text", {
        x: "12",
        y: titleStartY,
        fill: st.text,
        "font-size": "12.5",
        "font-weight": "700",
      });
      titleLines.forEach((line, idx) => {
        const tspan = svgEl("tspan", { x: "12", dy: idx === 0 ? "0" : "14" });
        tspan.textContent = line;
        titleEl.appendChild(tspan);
      });
      g.appendChild(titleEl);

      // Auto-wrapped tech subtitle
      const techMaxLines = titleLines.length > 1 ? 1 : 2;
      const techLines = wrapLines(node.tech || "", 28, techMaxLines);
      if (techLines.length) {
        const techStartY = titleStartY + titleLines.length * 14 + 3;
        const techEl = svgEl("text", {
          x: "12",
          y: techStartY,
          fill: st.sub,
          "font-size": "10",
        });
        techLines.forEach((line, idx) => {
          const tspan = svgEl("tspan", { x: "12", dy: idx === 0 ? "0" : "12" });
          tspan.textContent = line;
          techEl.appendChild(tspan);
        });
        g.appendChild(techEl);
      }

      // Smooth pointer drag without destroying DOM
      g.addEventListener("pointerdown", (ev) => {
        ev.preventDefault();
        selectNode(node);
        const ctm = svg.getScreenCTM();
        if (!ctm) return;
        const inv = ctm.inverse();
        const pt = svg.createSVGPoint();
        const toSvg = (e) => {
          pt.x = e.clientX;
          pt.y = e.clientY;
          return pt.matrixTransform(inv);
        };

        const start = toSvg(ev);
        const origX = node.x;
        const origY = node.y;
        g.classList.add("dragging");
        try {
          g.setPointerCapture(ev.pointerId);
        } catch (_) {}

        const onMove = (e) => {
          const cur = toSvg(e);
          node.x = Math.round(origX + (cur.x - start.x));
          node.y = Math.round(origY + (cur.y - start.y));
          g.setAttribute("transform", `translate(${node.x}, ${node.y})`);
          renderEdges();
        };

        const onUp = () => {
          g.classList.remove("dragging");
          window.removeEventListener("pointermove", onMove);
          window.removeEventListener("pointerup", onUp);
          window.removeEventListener("pointercancel", onUp);
        };

        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp);
        window.addEventListener("pointercancel", onUp);
      });

      nodeGroups.set(node.id, g);
      nodeLayer.appendChild(g);
    }

    renderEdges();
    fitC4();
    if (selectedNodeId) {
      const current = (c4State.nodes || []).find((n) => n.id === selectedNodeId);
      selectNode(current || null);
    }
  }

  function initC4Controls() {
    const zoomInBtn = document.getElementById("c4-zoom-in");
    const zoomOutBtn = document.getElementById("c4-zoom-out");
    const fitBtn = document.getElementById("c4-fit");
    const resetBtn = document.getElementById("c4-reset");
    const saveNoteBtn = document.getElementById("c4-note-save");
    const noteInput = document.getElementById("c4-note-input");

    if (zoomInBtn) zoomInBtn.addEventListener("click", () => zoomC4(1.18));
    if (zoomOutBtn) zoomOutBtn.addEventListener("click", () => zoomC4(1 / 1.18));
    if (fitBtn) fitBtn.addEventListener("click", () => fitC4());
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        c4State = deepClone(CFG.c4Initial || { nodes: [], edges: [] });
        buildC4();
        showToast("Diagram layout reset.");
      });
    }

    const commitNote = () => {
      if (!selectedNodeId || !noteInput) return;
      const val = noteInput.value.trim();
      const node = (c4State.nodes || []).find((n) => n.id === selectedNodeId);
      if (!val) {
        delete nodeNotes[selectedNodeId];
      } else {
        nodeNotes[selectedNodeId] = { label: (node && node.label) || selectedNodeId, note: val };
      }
      renderNotesList();
      updateNodeNoteBadges();
      showToast(val ? "Component note saved." : "Component note removed.");
    };

    if (saveNoteBtn) saveNoteBtn.addEventListener("click", commitNote);
    if (noteInput) {
      noteInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          commitNote();
        }
      });
    }
  }

  // --------------------------------------------------------------------------
  // Review Collection, Copy & Submit
  // --------------------------------------------------------------------------

  function collectReview(decision) {
    const needs = [];
    document.querySelectorAll("input[data-need]").forEach((cb) => {
      needs.push({ label: cb.dataset.label || "", checked: cb.checked });
    });

    const answers = [];
    document.querySelectorAll(".q-card").forEach((card) => {
      const qid = card.dataset.qid;
      const qtext = card.dataset.qtext || "";
      const selectedEl = card.querySelector(`input[name="q_${qid}"]:checked`);
      const selected = selectedEl ? selectedEl.value : "";
      const customEl = card.querySelector(`input[data-custom="${qid}"]`);
      const custom = customEl ? customEl.value.trim() : "";
      answers.push({
        id: qid,
        question: qtext,
        selected,
        custom,
        answer: custom || selected || "(unanswered)",
      });
    });

    const node_notes = Object.entries(nodeNotes).map(([id, entry]) => ({
      id,
      label: entry.label,
      note: entry.note,
    }));

    const c4_layout = (c4State.nodes || []).map((n) => ({
      id: n.id,
      x: Math.round(n.x),
      y: Math.round(n.y),
    }));

    const getVal = (id) => {
      const el = document.getElementById(id);
      return el ? el.value.trim() : "";
    };

    return {
      decision,
      page0: {
        goal: getVal("p0-goal"),
        target: getVal("p0-target"),
        constraints: getVal("p0-constraints"),
        domain: getVal("p0-domain"),
      },
      needs,
      answers,
      extra_requirements: getVal("extra-req"),
      node_notes,
      c4_layout,
    };
  }

  function formatReviewMarkdown(payload) {
    const lines = [
      payload.decision === "revise" ? "## 2A4 Review — Changes Requested" : "## 2A4 Review & Approval",
      "",
      "### Page 0 (Intake)",
      `- **Goal:** ${payload.page0.goal}`,
      `- **Target / Output:** ${payload.page0.target}`,
      `- **Constraints:** ${payload.page0.constraints}`,
      `- **Domain:** ${payload.page0.domain}`,
      "",
      "### Prerequisites Checked",
    ];
    payload.needs.forEach((item) => {
      lines.push(`- [${item.checked ? "x" : " "}] ${item.label}`);
    });
    lines.push("", "### Answers");
    payload.answers.forEach((a, i) => {
      lines.push(`${i + 1}. **${a.question}** -> ${a.answer}`);
    });
    if (payload.extra_requirements) {
      lines.push("", "### Extra Requirements", payload.extra_requirements);
    }
    if (payload.node_notes && payload.node_notes.length) {
      lines.push("", "### Component Notes");
      payload.node_notes.forEach((n) => {
        lines.push(`- **${n.label}:** ${n.note}`);
      });
    }
    lines.push(
      "",
      payload.decision === "revise"
        ? "Changes requested — update the 2A4 spec and re-open for review."
        : "Approved — go ahead and build."
    );
    return lines.join("\n");
  }

  function copyText(text, successMsg) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        () => showToast(successMsg),
        () => window.prompt("Copy text:", text)
      );
    } else {
      window.prompt("Copy text:", text);
    }
  }

  function copyAnswers() {
    copyText(formatReviewMarkdown(collectReview("approve")), "Copied answers to clipboard!");
  }

  async function submitReview(decision) {
    if (!CFG.serveMode) return copyAnswers();
    const btns = ["btn-approve", "btn-approve-bottom", "btn-revise"]
      .map((id) => document.getElementById(id))
      .filter(Boolean);
    btns.forEach((b) => {
      b.disabled = true;
    });

    const payload = collectReview(decision);
    try {
      const res = await fetch("/submit", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-2A4-Token": CFG.submitToken || "",
        },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error(`Server returned ${res.status}`);
      const banner = document.getElementById("submitted-banner");
      if (banner) {
        banner.className = `submitted-banner ${decision}`;
        banner.textContent =
          decision === "approve"
            ? "Approved and sent back to your agent. You can close this tab."
            : "Changes sent back to your agent. You can close this tab — a revised sheet will open next.";
      }
      showToast("Sent to agent!");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      btns.forEach((b) => {
        b.disabled = false;
      });
      showToast(`Could not reach agent (${err.message}). Use Copy instead.`);
    }
  }

  function initActions() {
    document.querySelectorAll(".js-copy-answers").forEach((btn) => {
      btn.addEventListener("click", copyAnswers);
    });
    const approveBtn = document.getElementById("btn-approve");
    const approveBottomBtn = document.getElementById("btn-approve-bottom");
    const reviseBtn = document.getElementById("btn-revise");
    if (approveBtn) approveBtn.addEventListener("click", () => submitReview("approve"));
    if (approveBottomBtn) approveBottomBtn.addEventListener("click", () => submitReview("approve"));
    if (reviseBtn) reviseBtn.addEventListener("click", () => submitReview("revise"));
  }

  initTabs();
  initInteractiveLists();
  initC4Controls();
  buildC4();
  initActions();
})();
