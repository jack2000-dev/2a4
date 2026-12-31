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

The sheet is one self-contained HTML file. Edit it in the browser, press **Copy Answers for Agent**, paste the result back into chat, and say **go**. **Print / Save 2×A4 PDF** prints one portrait page and one landscape page.

## How it works

1. **Intake.** The agent fills in your goal, target, constraints, and domain from what you said. It marks guesses as `assumed` instead of interviewing you first.
2. **Decide.** The agent picks the stack, the skills, and the sub-agent plan. It asks you only about scope, cost, or product behavior.
3. **Render.** The agent writes a JSON spec and turns it into the sheet with `skills/2a4/scripts/render_2a4.py`.
4. **Review.** The agent stops. You answer, adjust, and approve.
5. **Build.** It does the blocking steps first (scaffold and shared contracts), fans out independent slices to sub-agents that each own their files, then merges and verifies. See [`fan-out.md`](./skills/2a4/references/fan-out.md).

## Install

```bash
npx skills add jack2000-dev/2a4
```

Or copy `skills/2a4/` into your harness's skills folder: `~/.claude/skills/` for Claude Code, `~/.agents/skills/` for most others. The renderer needs only Python 3.9 or later, with no packages.

## Try the renderer

```bash
python3 skills/2a4/scripts/render_2a4.py skills/2a4/templates/spec.example.json --out /tmp/2a4-example.html
```

## Development

```bash
python3 scripts/validate.py            # frontmatter, links, referenced files, example spec
python3 -m unittest discover tests -v  # renderer tests
```

## Inspired by

Lavish, ADLC, ponytail, [pstack](https://github.com/backnotprop/pstack), and grill-me.
