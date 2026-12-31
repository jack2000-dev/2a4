#!/usr/bin/env python3
"""Tests for skills/2a4/scripts/render_2a4.py and its frontend assets."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "2a4" / "scripts" / "render_2a4.py"
ASSETS = ROOT / "skills" / "2a4" / "assets"
EXAMPLE = ROOT / "skills" / "2a4" / "templates" / "spec.example.json"

_spec = importlib.util.spec_from_file_location("render_2a4", SCRIPT)
assert _spec and _spec.loader
render_2a4 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render_2a4)


def example() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def extract_token(html_doc: str) -> str:
    match = re.search(r'"submitToken"\s*:\s*"([^"]+)"', html_doc)
    assert match is not None, "submitToken not found in rendered HTML"
    return match.group(1)


class TestRender2A4(unittest.TestCase):
    def test_example_spec_validates_and_renders_tabbed_pages(self) -> None:
        data = example()
        self.assertEqual(render_2a4.validate_spec(data), [])

        out = render_2a4.render_html(data)
        for panel in ("page0", "page1", "page2"):
            self.assertIn(f'data-panel="{panel}"', out)
            self.assertIn(f'data-tab="{panel}"', out)
        self.assertIn('data-tab="all"', out)
        self.assertIn("@page portrait-page", out)
        self.assertIn("@page landscape-page", out)
        self.assertIn("Copy Answers for Agent", out)
        self.assertIn("fanout-svg", out)
        for worker in data["page1"]["agents"]["workers"]:
            self.assertIn(worker["name"], out)

    def test_stress_spec_long_names_and_many_workers(self) -> None:
        data = example()
        data["page1"]["tech_stack"].append(
            {
                "name": "Browser localStorage + Python static server",
                "why": "Persists top scores locally and serves .wasm with proper MIME type for instant local play.",
            }
        )
        data["page1"]["agents"]["workers"] = [
            {"name": f"Worker {i}: Subsystem {i}", "slice": f"crates/app-core/src/{{mod_{i},types_{i}}}.rs", "task": f"Build module {i}"}
            for i in range(1, 7)
        ]
        data["page1"]["agents"]["count"] = 6
        out = render_2a4.render_html(data)
        # All 6 workers appear in both cards and dynamic fan-out SVG (no truncation at 4)
        self.assertIn("Worker 6: Subsystem 6", out)
        self.assertIn("Browser localStorage + Python static server", out)
        self.assertNotIn("td class=\"nowrap\"", out)

    def test_js_assets_pass_node_syntax_check(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        for js_name in ("spec.js", "intake.js"):
            js_path = ASSETS / js_name
            run = subprocess.run([node, "--check", str(js_path)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, f"{js_name} syntax error: {run.stderr}")

    def test_missing_pages_are_reported(self) -> None:
        errors = render_2a4.validate_spec({"title": "Incomplete"})
        for key in ("page0", "page1", "page2"):
            self.assertTrue(any(key in e for e in errors), key)

    def test_edge_to_unknown_node_is_rejected(self) -> None:
        data = example()
        data["page2"]["c4_edges"].append({"from": "missing", "to": "parser", "label": "bad"})
        self.assertTrue(any("unknown node" in e for e in render_2a4.validate_spec(data)))

    def test_nodes_without_positions_get_a_grid_layout(self) -> None:
        nodes = [{"id": f"n{i}", "label": f"Node {i}", "kind": "container"} for i in range(4)]
        placed = render_2a4.assign_c4_positions(nodes)
        self.assertEqual(len({(n["x"], n["y"]) for n in placed}), 4)

    def test_user_text_is_escaped(self) -> None:
        data = example()
        data["title"] = '<script>alert("x")</script>'
        data["page2"]["c4_nodes"][0]["label"] = "</script><script>alert(1)</script>"
        out = render_2a4.render_html(data)
        self.assertNotIn('<script>alert("x")</script>', out)
        self.assertNotIn("</script><script>alert(1)</script>", out)

    def test_cli_check_and_render(self) -> None:
        check = subprocess.run([sys.executable, str(SCRIPT), str(EXAMPLE), "--check"], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "sheet.html"
            run = subprocess.run(
                [sys.executable, str(SCRIPT), str(EXAMPLE), "--out", str(out_file)], capture_output=True, text=True
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertGreater(out_file.stat().st_size, 5000)

    def test_cli_rejects_invalid_spec(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps({"title": "x"}), encoding="utf-8")
            run = subprocess.run([sys.executable, str(SCRIPT), str(bad), "--check"], capture_output=True, text=True)
            self.assertEqual(run.returncode, 1)
            self.assertIn("spec error", run.stderr)

    def test_serve_review_token_check_notes_and_approve(self) -> None:
        data = example()
        ready = threading.Event()
        info: dict[str, str] = {}
        box: dict[str, object] = {}

        def on_ready(url: str, token: str) -> None:
            info["url"] = url
            info["token"] = token
            ready.set()

        def run_server() -> None:
            box["result"] = render_2a4.serve_review(data, port=0, open_browser=False, on_ready=on_ready)

        thread = threading.Thread(target=run_server, daemon=True)
        thread.start()
        self.assertTrue(ready.wait(timeout=5), "server did not start")

        with urllib.request.urlopen(info["url"], timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            body = resp.read().decode("utf-8")
            self.assertIn("Approve &amp; Build", body)
            self.assertIn("Request Changes", body)
            self.assertIn(info["token"], body)

        payload = json.dumps(
            {
                "decision": "approve",
                "page0": {
                    "goal": "Updated goal",
                    "target": "Finance team",
                    "constraints": "Under $50/mo",
                    "domain": "Python",
                },
                "needs": [{"label": "Slack token", "checked": True}],
                "answers": [{"id": "q1", "question": "Threshold?", "answer": "Exact match"}],
                "extra_requirements": "Export JSON too",
                "node_notes": [{"id": "db", "label": "Finance Postgres", "note": "Use read replica for reports"}],
                "c4_layout": [{"id": "ops", "x": 120, "y": 140}],
            }
        ).encode("utf-8")

        bad_req = urllib.request.Request(
            info["url"] + "submit",
            data=payload,
            headers={"Content-Type": "application/json", "X-2A4-Token": "wrong"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(bad_req, timeout=5)
        self.assertEqual(ctx.exception.code, 403)

        ok_req = urllib.request.Request(
            info["url"] + "submit",
            data=payload,
            headers={"Content-Type": "application/json", "X-2A4-Token": info["token"]},
            method="POST",
        )
        with urllib.request.urlopen(ok_req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            ack = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(ack["ok"])
            self.assertEqual(ack["decision"], "approve")

        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        result = box["result"]
        assert isinstance(result, dict)
        self.assertEqual(result["decision"], "approve")

        md = render_2a4.format_review_markdown(result, initial_nodes=data["page2"]["c4_nodes"])
        self.assertIn("Decision: APPROVE", md)
        self.assertIn("Updated goal", md)
        self.assertIn("- [x] Slack token", md)
        self.assertIn("Export JSON too", md)
        self.assertIn("### Component Notes", md)
        self.assertIn("Use read replica for reports", md)
        self.assertIn("ops (120, 140)", md)

    def test_cli_serve_revise_and_response_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            resp_path = Path(tmp) / "review.json"
            static_path = Path(tmp) / "static.html"
            proc = subprocess.Popen(
                [
                    sys.executable,
                    str(SCRIPT),
                    str(EXAMPLE),
                    "--serve",
                    "--no-open",
                    "--out",
                    str(static_path),
                    "--response-out",
                    str(resp_path),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                assert proc.stderr is not None
                url = ""
                for _ in range(10):
                    line = proc.stderr.readline()
                    if not line:
                        break
                    match = re.search(r"(http://127\.0\.0\.1:\d+/)", line)
                    if match:
                        url = match.group(1)
                        break
                self.assertTrue(url, "CLI did not print server URL")

                with urllib.request.urlopen(url, timeout=5) as resp:
                    html_doc = resp.read().decode("utf-8")
                token = extract_token(html_doc)

                payload = json.dumps(
                    {
                        "decision": "revise",
                        "page0": {"goal": "G", "target": "T", "constraints": "C", "domain": "D"},
                        "needs": [],
                        "answers": [],
                        "extra_requirements": "Use SQLite instead of Postgres",
                    }
                ).encode("utf-8")
                req = urllib.request.Request(
                    url + "submit",
                    data=payload,
                    headers={"Content-Type": "application/json", "X-2A4-Token": token},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)

                stdout, stderr = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 0, stderr)
                self.assertIn("Decision: REVISE", stdout)
                self.assertIn("Use SQLite instead of Postgres", stdout)
                saved = json.loads(resp_path.read_text(encoding="utf-8"))
                self.assertEqual(saved["decision"], "revise")
                static_html = static_path.read_text(encoding="utf-8")
                self.assertNotIn("Approve &amp; Build", static_html)
                self.assertIn("Copy Answers for Agent", static_html)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)

    def test_intake_html_prefill_and_escaping(self) -> None:
        out = render_2a4.render_intake_html(
            {"goal": '<script>alert("x")</script>', "domain": "Python engineer"},
            serve_mode=True,
            submit_token="tok-123",
        )
        self.assertIn("Page 0 — Project Brief", out)
        self.assertIn("Generate 2A4 Spec", out)
        self.assertIn("Python engineer", out)
        self.assertNotIn('<script>alert("x")</script>', out)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", out)

    def test_serve_intake_validation_and_submit(self) -> None:
        ready = threading.Event()
        info: dict[str, str] = {}
        box: dict[str, object] = {}

        def on_ready(url: str, token: str) -> None:
            info["url"] = url
            info["token"] = token
            ready.set()

        def run_server() -> None:
            box["result"] = render_2a4.serve_intake(
                {"goal": "Initial idea"},
                port=0,
                open_browser=False,
                on_ready=on_ready,
            )

        thread = threading.Thread(target=run_server, daemon=True)
        thread.start()
        self.assertTrue(ready.wait(timeout=5), "intake server did not start")

        with urllib.request.urlopen(info["url"], timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            body = resp.read().decode("utf-8")
            self.assertIn("Initial idea", body)
            self.assertIn("Generate 2A4 Spec", body)

        empty_req = urllib.request.Request(
            info["url"] + "submit",
            data=json.dumps({"stage": "page0", "goal": "   "}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-2A4-Token": info["token"]},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(empty_req, timeout=5)
        self.assertEqual(ctx.exception.code, 400)

        bad_tok = urllib.request.Request(
            info["url"] + "submit",
            data=json.dumps({"stage": "page0", "goal": "Build CLI"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-2A4-Token": "nope"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(bad_tok, timeout=5)
        self.assertEqual(ctx.exception.code, 403)

        ok_req = urllib.request.Request(
            info["url"] + "submit",
            data=json.dumps(
                {
                    "stage": "page0",
                    "goal": "Build a backup monitor",
                    "target": "Format: CLI Tool — Ops engineer",
                    "constraints": "Local / Offline first — Zero cloud spend",
                    "domain": "Depth: Engineer (deep technical) — Linux + Python",
                    "references": "Inspired by restic",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-2A4-Token": info["token"]},
            method="POST",
        )
        with urllib.request.urlopen(ok_req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            ack = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(ack["ok"])
            self.assertEqual(ack["stage"], "page0")

        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        result = box["result"]
        assert isinstance(result, dict)
        md = render_2a4.format_intake_markdown(result)
        self.assertIn("Build a backup monitor", md)
        self.assertIn("Inspired by restic", md)

    def test_cli_intake_prefill_and_static_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            static_p0 = Path(tmp) / "page0.html"
            static_run = subprocess.run(
                [sys.executable, str(SCRIPT), "--intake", "--no-serve", "--goal", "Rough idea", "--out", str(static_p0)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(static_run.returncode, 0, static_run.stderr)
            static_html = static_p0.read_text(encoding="utf-8")
            self.assertIn("Rough idea", static_html)
            self.assertIn("Copy Brief for Agent", static_html)

            resp_path = Path(tmp) / "intake.json"
            proc = subprocess.Popen(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--intake",
                    "--no-open",
                    "--goal",
                    "Pre-filled goal",
                    "--response-out",
                    str(resp_path),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                assert proc.stderr is not None
                url = ""
                for _ in range(10):
                    line = proc.stderr.readline()
                    if not line:
                        break
                    match = re.search(r"(http://127\.0\.0\.1:\d+/)", line)
                    if match:
                        url = match.group(1)
                        break
                self.assertTrue(url, "CLI --intake did not print server URL")

                with urllib.request.urlopen(url, timeout=5) as resp:
                    html_doc = resp.read().decode("utf-8")
                self.assertIn("Pre-filled goal", html_doc)
                token = extract_token(html_doc)

                req = urllib.request.Request(
                    url + "submit",
                    data=json.dumps(
                        {
                            "stage": "page0",
                            "goal": "Final goal",
                            "target": "Web App",
                            "constraints": "Fast MVP",
                            "domain": "Builder",
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-2A4-Token": token},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)

                stdout, stderr = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 0, stderr)
                self.assertIn("Final goal", stdout)
                saved = json.loads(resp_path.read_text(encoding="utf-8"))
                self.assertEqual(saved["goal"], "Final goal")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
