# 2a4

An [Agent Skill](https://agentskills.io) that turns a request into a **two-page A4 spec sheet** you can review before the agent writes any code. Once you approve, the agent builds it by fanning out sub-agents.

```text
/2a4 a bot that reads our invoice PDFs, checks them against purchase orders, and posts a daily digest to Slack
```

## The two pages

| Page | Layout | What's on it |
|---|---|---|
| **1. Plan and questions** | A4 portrait | Your goal, target, constraints, and domain (editable) · what the agent needs from you · system plan and tech stack, one line of why each · skills it will use · how many sub-agents and what each owns · folder structure · questions with a recommended answer, plus a box for extra requirements |
| **2. Visuals** | A4 landscape | Interactive C4 diagram (drag the boxes) · agent fan-out graph · preview of what the output will look like |

When you run `/2a4`, the renderer starts a local review server (`--serve`) and opens the sheet in your browser. Edit the intake, answer the questions, add extra requirements, or drag diagram boxes, then click **Approve & Build** (or **Request Changes** to iterate). Your review goes straight back to the agent and the local server exits. You can also render a standalone HTML file (`--out`), use **Copy Answers for Agent**, or **Print / Save 2×A4 PDF** for one portrait page and one landscape page.

## How it works

1. **Intake.** The agent fills in your goal, target, constraints, and domain from what you said. It marks guesses as `assumed` instead of interviewing you first.
2. **Decide.** The agent picks the stack, the skills, and the sub-agent plan. It asks you only about scope, cost, or product behavior.
3. **Render & open.** The agent writes a JSON spec and runs `skills/2a4/scripts/render_2a4.py --serve`, which opens the sheet in your browser.
4. **Review.** You answer, adjust, and click **Approve & Build** (or **Request Changes** so the agent updates the spec and re-opens it).
5. **Build.** It does the blocking steps first (scaffold and shared contracts), fans out independent slices to sub-agents that each own their files, then merges and verifies. See [`fan-out.md`](./skills/2a4/references/fan-out.md).

## Install

```bash
npx skills add jack2000-dev/2a4
```

Or copy `skills/2a4/` into your harness's skills folder: `~/.claude/skills/` for Claude Code, `~/.agents/skills/` for most others. The renderer needs only Python 3.9 or later, with no packages.

## Try the renderer

```bash
# Open in your browser with Approve & Build / Request Changes
python3 skills/2a4/scripts/render_2a4.py skills/2a4/templates/spec.example.json --serve

# Or write a standalone HTML file
python3 skills/2a4/scripts/render_2a4.py skills/2a4/templates/spec.example.json --out /tmp/2a4-example.html
```

## Development

```bash
python3 scripts/validate.py            # frontmatter, links, referenced files, example spec
python3 -m unittest discover tests -v  # renderer tests
```

## Inspired by

Lavish, ADLC, ponytail, [pstack](https://github.com/backnotprop/pstack), and grill-me.
