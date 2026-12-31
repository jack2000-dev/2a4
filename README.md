# 2a4

An [Agent Skill](https://agentskills.io) that opens an interactive **Page 0** brief template in your browser the moment you run `/2a4`, turns it into a **two-page A4 spec sheet** for you to review and adjust, and then builds it with fan-out sub-agents.

```text
/2a4
```

You can also pass a rough idea (`/2a4 invoice triage bot`) to pre-fill the goal box.

## The pages

| Page | Layout | What's on it |
|---|---|---|
| **0. Intake framework** | Interactive browser form | Opens right when you invoke `/2a4`: your goal · target, output, users, and format (with quick-pick chips) · constraints and non-goals · your domain, skills, and technical depth · optional references |
| **1. Plan and questions** | A4 portrait | Your Page 0 brief (editable) · what the agent needs from you · system plan and tech stack, one line of why each · skills it will use · how many sub-agents and what each owns · folder structure · questions with a recommended answer, plus a box for extra requirements |
| **2. Visuals** | A4 landscape | Interactive C4 diagram (drag the boxes) · agent fan-out graph · preview of what the output will look like |

Both browser steps run on a built-in localhost server (`127.0.0.1`, zero dependencies) and return your input straight to the agent when you click **Generate 2A4 Spec**, **Approve & Build**, or **Request Changes**. On the spec sheet, each page gets its own clean tab (**Page 0 · Brief**, **Page 1 · Plan & Q&A**, **Page 2 · Visuals**, plus an **All** view) so nothing feels cramped; on Page 2 you can drag, zoom, and attach notes directly onto C4 diagram components. You can also write standalone HTML files (`--out`) or press **Print 2×A4** for one portrait page and one landscape page.

## How it works

1. **Page 0 in the browser.** Run `/2a4`. The agent runs `render_2a4.py --intake`, which opens the Page 0 template in your browser. Fill in your brief and click **Generate 2A4 Spec**.
2. **Decide.** The agent picks the stack, the skills, and the sub-agent plan. It asks you only about scope, cost, or product behavior.
3. **Page 1 + Page 2 in the browser.** The agent writes `2a4-spec.json` and runs `render_2a4.py 2a4-spec.json --serve`, which opens the two-A4 spec sheet in your browser.
4. **Review.** Answer questions, adjust requirements, drag diagram boxes, and click **Approve & Build** (or **Request Changes** so the agent revises the spec and re-opens it).
5. **Build.** It does the blocking steps first (scaffold and shared contracts), fans out independent slices to sub-agents that each own their files, then merges and verifies. See [`fan-out.md`](./skills/2a4/references/fan-out.md).

## Install

```bash
npx skills add jack2000-dev/2a4
```

Or copy `skills/2a4/` into your harness's skills folder: `~/.claude/skills/` for Claude Code, `~/.agents/skills/` for most others. The script needs only Python 3.9 or later, with no packages.

## Try it locally

```bash
# 1. Open the Page 0 intake template in your browser
python3 skills/2a4/scripts/render_2a4.py --intake

# 2. Open the worked Page 1 + Page 2 example in your browser
python3 skills/2a4/scripts/render_2a4.py skills/2a4/templates/spec.example.json --serve

# Or write a standalone HTML file
python3 skills/2a4/scripts/render_2a4.py skills/2a4/templates/spec.example.json --out /tmp/2a4-example.html
```

## Development

```bash
python3 scripts/validate.py            # frontmatter, links, referenced files, example spec
python3 -m unittest discover tests -v  # renderer & review server tests
```

## Inspired by

Lavish, ADLC, ponytail, [pstack](https://github.com/backnotprop/pstack), and grill-me.
