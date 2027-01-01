(() => {
  "use strict";

  const CFG = window.__2A4_INTAKE__ || { serveMode: false, submitToken: "" };

  function showToast(msg) {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => {
      if (el.textContent === msg) el.textContent = "";
    }, 3000);
  }

  function selectedChips(group) {
    return Array.from(document.querySelectorAll(`.chip.on[data-group="${group}"]`)).map((b) => b.dataset.value || "");
  }

  function getVal(id) {
    const el = document.getElementById(id);
    return el ? el.value.trim() : "";
  }

  function collectIntake() {
    const formats = selectedChips("format");
    const constraint_tags = selectedChips("constraint");
    const depthEl = document.querySelector('input[name="p0_depth"]:checked');
    const depth = depthEl ? depthEl.value : "";

    const targetText = getVal("p0-target");
    const constraintText = getVal("p0-constraints");
    const domainText = getVal("p0-domain");

    const target = [formats.length ? `Format: ${formats.join(", ")}` : "", targetText].filter(Boolean).join(" — ");
    const constraints = [constraint_tags.join(", "), constraintText].filter(Boolean).join(" — ");
    const domain = [depth ? `Depth: ${depth}` : "", domainText].filter(Boolean).join(" — ");

    return {
      stage: "page0",
      goal: getVal("p0-goal"),
      target,
      formats,
      constraints,
      constraint_tags,
      domain,
      depth,
      references: getVal("p0-refs"),
    };
  }

  function formatIntakeMarkdown(p) {
    const lines = [
      "## 2A4 Page 0 — Project Brief",
      "",
      `- **Goal:** ${p.goal || "(not provided)"}`,
      `- **Target / Output / Users / Format:** ${p.target || "(not provided)"}`,
      `- **Constraints:** ${p.constraints || "(none specified)"}`,
      `- **Domain & Skills:** ${p.domain || "(not specified)"}`,
    ];
    if (p.references) {
      lines.push(`- **References:** ${p.references}`);
    }
    return lines.join("\n");
  }

  function validateGoal() {
    const goalCard = document.getElementById("card-goal");
    const goalInput = document.getElementById("p0-goal");
    if (!getVal("p0-goal")) {
      if (goalCard) goalCard.classList.add("invalid");
      if (goalInput) goalInput.focus();
      return false;
    }
    if (goalCard) goalCard.classList.remove("invalid");
    return true;
  }

  function loadExample() {
    const setVal = (id, val) => {
      const el = document.getElementById(id);
      if (el) el.value = val;
    };
    setVal(
      "p0-goal",
      "Parse incoming PDF/email invoices, flag anomalies against purchase orders, and post a daily approval digest to Slack."
    );
    setVal("p0-target", "Finance ops team (4 people); output is a Slack Block Kit digest + CSV export + audit log.");
    setVal(
      "p0-constraints",
      "Under $50/mo infra, no external LLM training on invoice data, ship MVP in 1 week, Postgres already available."
    );
    setVal("p0-domain", "Operations engineer comfortable with Python, SQL, and Docker; wants low-maintenance code.");
    setVal("p0-refs", "");
    document.querySelectorAll(".chip").forEach((b) => {
      b.classList.toggle("on", b.dataset.value === "Bot / Automation" || b.dataset.value === "No external data egress");
    });
    const goalCard = document.getElementById("card-goal");
    if (goalCard) goalCard.classList.remove("invalid");
    showToast("Loaded example brief.");
  }

  function clearForm() {
    ["p0-goal", "p0-target", "p0-constraints", "p0-domain", "p0-refs"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.value = "";
    });
    document.querySelectorAll(".chip.on").forEach((b) => b.classList.remove("on"));
    const goalCard = document.getElementById("card-goal");
    if (goalCard) goalCard.classList.remove("invalid");
    showToast("Cleared.");
  }

  function copyIntake() {
    if (!validateGoal()) return;
    const text = formatIntakeMarkdown(collectIntake());
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        () => showToast("Copied Page 0 brief!"),
        () => window.prompt("Copy your Page 0 brief:", text)
      );
    } else {
      window.prompt("Copy your Page 0 brief:", text);
    }
  }

  async function submitIntake() {
    if (!CFG.serveMode) return copyIntake();
    if (!validateGoal()) return;

    const btn = document.getElementById("btn-submit");
    if (btn) btn.disabled = true;
    const payload = collectIntake();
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
        banner.className = "submitted-banner ok";
        banner.textContent =
          "Page 0 sent to your agent! It is drafting Page 1 (plan & Q&A) and Page 2 (visuals) now — your 2A4 spec sheet will open next.";
      }
      showToast("Sent to agent!");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      if (btn) btn.disabled = false;
      showToast(`Could not reach agent (${err.message}). Use Copy Brief instead.`);
    }
  }

  document.querySelectorAll(".chip").forEach((btn) => {
    btn.addEventListener("click", () => btn.classList.toggle("on"));
  });

  const submitBtn = document.getElementById("btn-submit");
  const exampleBtn = document.getElementById("btn-example");
  const clearBtn = document.getElementById("btn-clear");
  const copyBtn = document.getElementById("btn-copy");
  const goalInput = document.getElementById("p0-goal");

  if (submitBtn) submitBtn.addEventListener("click", submitIntake);
  if (exampleBtn) exampleBtn.addEventListener("click", loadExample);
  if (clearBtn) clearBtn.addEventListener("click", clearForm);
  if (copyBtn) copyBtn.addEventListener("click", copyIntake);
  if (goalInput) {
    goalInput.addEventListener("input", () => {
      const card = document.getElementById("card-goal");
      if (card) card.classList.remove("invalid");
    });
  }

  document.addEventListener("keydown", (ev) => {
    if ((ev.metaKey || ev.ctrlKey) && ev.key === "Enter") {
      ev.preventDefault();
      submitIntake();
    }
  });
})();
