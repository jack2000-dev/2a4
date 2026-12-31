#!/usr/bin/env python3
"""Tests for skills/2a4/scripts/render_2a4.py."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "2a4" / "scripts" / "render_2a4.py"
EXAMPLE = ROOT / "skills" / "2a4" / "templates" / "spec.example.json"

_spec = importlib.util.spec_from_file_location("render_2a4", SCRIPT)
assert _spec and _spec.loader
render_2a4 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render_2a4)


def example() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


class TestRender2A4(unittest.TestCase):
    def test_example_spec_validates_and_renders_both_pages(self) -> None:
        data = example()
        self.assertEqual(render_2a4.validate_spec(data), [])

        out = render_2a4.render_html(data)
        self.assertIn("sheet-portrait", out)
        self.assertIn("sheet-landscape", out)
        self.assertIn("@page portrait-page { size: A4 portrait;", out)
        self.assertIn("@page landscape-page { size: A4 landscape;", out)
        self.assertIn("Copy Answers for Agent", out)
        self.assertIn("fanout-svg", out)
        for worker in data["page1"]["agents"]["workers"]:
            self.assertIn(worker["name"], out)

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


if __name__ == "__main__":
    unittest.main()
