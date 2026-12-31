---
name: 2a4
description: Turn a request into a two-A4 interactive spec sheet before any code is written. Page 1 (portrait) holds the intake, what the agent needs from you, the plan and tech stack, skills, the sub-agent fan-out plan, the folder structure, and questions. Page 2 (landscape) holds the visuals, an interactive C4 diagram, the agent fan-out graph, and an output preview. After the human reviews and approves, build it with fan-out sub-agents. Use for /2a4, "2a4 this", "two-page spec", or when the user wants to review a visual plan before building.
disable-model-invocation: true
---

# 2A4

Two A4 pages the human can read, answer, adjust, and approve. Then you build it by fanning out sub-agents, so each one works with a small, focused context.

Write no implementation code until the human approves the sheet.

## 1. Intake (Page 0)

Fill four fields from the user's message, the repository, and anything else in front of you:

1. **Goal:** what to build and why.
2. **Target, output, users, format:** who uses it and what the finished deliverable is.
3. **Constraints:** time, budget, stack or hosting limits, security or compliance, and non-goals.
4. **Domain:** the user's profession, skills, and technical depth. Match your jargon and detail to it.

Do not interview the user before drafting. Fill each gap with your most likely assumption, mark it `assumed`, and put the choices that matter in the Page 1 questions.

## 2. Decide

You make the engineering calls. Ask the user only about scope, cost, or product behavior.

- **Tech stack:** concrete tools, each with a one-line reason. Prefer what the project already uses. For an unfamiliar or costly choice, check the vendor's official documentation and pricing today, and mark anything you could not confirm `not verified`.
- **Skills:** the skills or playbooks available in this harness that you will use during the build, each with a one-line reason.
- **Agent plan:** the orchestration mode, the exact number of workers, each worker's slice and owned paths, and why. Follow [`references/fan-out.md`](references/fan-out.md).
- **Needs from the user:** permissions, environment setup, secrets, accounts, and access, each marked required or optional.

## 3. Render the sheet

Write a JSON spec in the shape of [`templates/spec.example.json`](templates/spec.example.json). Save it as `2a4-spec.json` in the workspace, or in a temporary folder if the repository should stay clean. Then render it, with the path to this skill's folder:

```bash
python3 <this skill folder>/scripts/render_2a4.py 2a4-spec.json --out 2a4-spec.html
```

The script needs only Python 3.9 or later. Run it with `--check` to validate the spec without writing HTML. Fix every error it reports.

**Page 1, portrait. Plan and questions.** Keep it dense enough to fit one page:

1. Page 0 intake, editable.
2. What I need from you, as a checklist.
3. System plan in two or three lines, and the tech stack table.
4. Skills table.
5. Agent fan-out plan: mode, worker count, slices, and owned paths.
6. Folder structure as a tree.
7. Three to six questions that change a decision, each with a recommended default, options, and a free-text box, and an extra-requirements box.

**Page 2, landscape. Visuals.** The aim is that a person understands the whole system, and what they will get, at a glance:

1. C4 diagram with `person`, `system`, `container`, `component`, `database`, and `external` nodes and labeled edges. Nodes can be dragged. If a draw.io tool is available, or the user asks for an editable diagram, also export a `.drawio.svg`.
2. Fan-out graph: orchestrator, then worker slices, then the verify and merge gate. The renderer draws this from the agent plan.
3. Output preview: a wireframe, terminal transcript, message, or file sketch of the finished result.

## 4. Review gate

Give the user:

- The path to `2a4-spec.html`. Open it in a preview pane if your harness has one.
- A short summary in chat: the Page 0 assumptions, the stack, the worker count, what you need from them, and the numbered questions.
- How to answer: edit the sheet and press **Copy Answers for Agent**, then paste, or reply in chat. Then say **go**.

Stop and wait.

## 5. Build

After the user answers and says go:

1. Apply every answer, override, and extra requirement. Confirm each required item from "What I need from you" before you write code.
2. Do the blocking steps yourself first: scaffolding, shared types, schemas, and contracts.
3. Fan out the independent slices per [`references/fan-out.md`](references/fan-out.md). Each worker that writes gets its own files or its own worktree.
4. Merge in dependency order, run every check, and verify the result on its real surface: the running app, the CLI, or the API.
5. Delete `2a4-spec.*` if it does not belong in the repository.

**Reply after step 4:** the sheet path, the intake summary, key decisions, what you need, and the numbered questions.

**Reply after step 5:** what you built, how the workers were split, the checks you ran with their results, and one next step.
