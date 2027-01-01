#!/usr/bin/env python3
"""Check that every skill loads, every link and referenced file exists, and the example spec is valid."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"

FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
LINK = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
FILE_REF = re.compile(r"`((?:references|scripts|templates)/[\w./-]+\.\w+)`")
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def frontmatter(path: Path) -> dict[str, str]:
    match = FRONTMATTER.match(path.read_text(encoding="utf-8"))
    pairs = (line.split(":", 1) for line in match.group(1).splitlines() if ":" in line) if match else ()
    return {k.strip(): v.strip().strip('"') for k, v in pairs}


def check_skills(errors: list[str]) -> list[Path]:
    folders = sorted(p for p in SKILLS.iterdir() if p.is_dir())
    for folder in folders:
        skill = folder / "SKILL.md"
        if not skill.exists():
            errors.append(f"{folder.name}: no SKILL.md")
            continue
        meta = frontmatter(skill)
        name = meta.get("name", "")
        if name != folder.name:
            errors.append(f"{folder.name}: frontmatter name is {name!r}")
        if not NAME.match(name) or len(name) > 64:
            errors.append(f"{folder.name}: name must be lowercase letters, digits, and hyphens, at most 64 characters")
        if not 1 <= len(meta.get("description", "")) <= 1024:
            errors.append(f"{folder.name}: description must be 1 to 1024 characters")
        if meta.get("disable-model-invocation") == "true" and not (folder / "agents" / "openai.yaml").exists():
            errors.append(f"{folder.name}: explicit-only skill needs agents/openai.yaml for Codex")
    return folders


def check_references(errors: list[str]) -> int:
    docs = [ROOT / "README.md", *sorted(SKILLS.rglob("*.md"))]
    for doc in docs:
        text = doc.read_text(encoding="utf-8")
        name = doc.relative_to(ROOT)
        for target in LINK.findall(text):
            path = target.split("#", 1)[0]
            if path and not re.match(r"[a-z]+:", path) and not (doc.parent / path).exists():
                errors.append(f"{name}: broken link {target}")
        skill_root = next((p for p in doc.parents if (p / "SKILL.md").exists()), None)
        for ref in set(FILE_REF.findall(text)):
            bases = [doc.parent] + ([skill_root] if skill_root else [])
            if not any((base / ref).exists() for base in bases):
                errors.append(f"{name}: no file {ref}")
    return len(docs)


def check_examples(errors: list[str]) -> None:
    for folder in sorted(SKILLS.iterdir()):
        renderer = folder / "scripts" / "render_2a4.py"
        if not renderer.exists():
            continue
        for asset in ("styles.css", "spec.js", "intake.js"):
            if not (folder / "assets" / asset).exists():
                errors.append(f"{folder.name}: missing asset assets/{asset}")
        for example in sorted((folder / "templates").glob("*.json")):
            run = subprocess.run(
                [sys.executable, str(renderer), str(example), "--check"],
                capture_output=True,
                text=True,
                check=False,
            )
            if run.returncode != 0:
                errors.append(f"{example.relative_to(ROOT)}: {run.stderr.strip()}")


def main() -> int:
    errors: list[str] = []
    skills = check_skills(errors)
    docs = check_references(errors)
    check_examples(errors)
    if errors:
        print(f"{len(errors)} problem(s):", *errors, sep="\n  - ", file=sys.stderr)
        return 1
    print(f"OK: {len(skills)} skill(s), {docs} document(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
