---
name: 2a4
description: Open an interactive Page 0 brief template in the browser right when /2a4 is called, then turn the user's brief into a two-A4 interactive spec sheet — Page 1 (portrait) with prerequisites, plan and tech stack, skills, fan-out sub-agent plan, folder structure, and questions, plus Page 2 (landscape) with an interactive C4 diagram, fan-out graph, and output preview — and build with fan-out sub-agents after approval. Use for /2a4, "2a4 this", "two-page spec", or when the user wants a structured browser template and visual spec before building.
disable-model-invocation: true
---

# 2A4

When the user invokes `/2a4`, open the **Page 0** intake framework in their browser first so they can fill in what they want cleanly, then draft **Page 1** (vertical plan & Q&A) and **Page 2** (horizontal visuals) in the browser for review, and build with fan-out sub-agents after approval.

Write no implementation code until the human approves the sheet.

## 1. Open Page 0 in the browser (Intake)

As soon as the user runs `/2a4`, run the built-in intake server (using the path to this skill's folder) so a browser tab opens immediately with the Page 0 template ready to fill in:

```bash
python3 <this skill folder>/scripts/render_2a4.py --intake
```

- If the user included a rough idea after `/2a4`, pre-fill it with `--goal "<their text>"` (and `--target`, `--constraints`, `--domain` if they gave those too) so they can refine it in the browser instead of retyping.
- If your harness has a built-in browser preview or you are on a remote host, pass `--no-open` and open or share the printed `http://127.0.0.1:<port>/` URL.
- If a live localhost server cannot be reached, write a static Page 0 form with `--intake --no-serve --out 2a4-page0.html` (or collect the 4 fields in chat).
- Skip `--intake` only when the user already gave a complete brief covering all four Page 0 fields (goal, target/output/users/format, constraints, domain) and explicitly asked to jump straight to the spec sheet.

When the user clicks **Generate 2A4 Spec**, the command prints their Page 0 brief to stdout and exits. Fill any blank optional fields with your most likely assumption, marked `assumed`, and put real choices in Page 1's questions.

## 2. Decide

You make the engineering calls. Ask the user only about scope, cost, or product behavior.

- **Tech stack:** concrete tools, each with a one-line reason. Prefer what the project already uses. For an unfamiliar or costly choice, check the vendor's official documentation and pricing today, and mark anything you could not confirm `not verified`.
- **Skills:** the skills or playbooks available in this harness that you will use during the build, each with a one-line reason.
- **Agent plan:** the orchestration mode, the exact number of workers, each worker's slice and owned paths, and why. Follow [`references/fan-out.md`](references/fan-out.md).
- **Needs from the user:** permissions, environment setup, secrets, accounts, and access, each marked required or optional.

## 3. Render and open Page 1 + Page 2 for review

Write a JSON spec in the shape of [`templates/spec.example.json`](templates/spec.example.json). Save it as `2a4-spec.json` in the workspace, or in a temporary folder if the repository should stay clean. Validate it first, then serve it in the browser:

```bash
python3 <this skill folder>/scripts/render_2a4.py 2a4-spec.json --check
python3 <this skill folder>/scripts/render_2a4.py 2a4-spec.json --serve
```

The script needs only Python 3.9 or later and no packages. `--serve` starts a localhost server, opens the two-A4 sheet in the user's browser, waits until they press **Approve & Build** or **Request Changes**, prints their edits and answers to stdout, and exits.

- Pass `--no-open` if you are on a remote host or using a harness preview pane, or `--out 2a4-spec.html` for a standalone offline file (**Copy Answers for Agent**).

**Page 1, portrait. Plan and questions.** Keep it dense enough to fit one page:

1. Page 0 intake, editable.
2. What I need from you, as a checklist.
3. System plan in two or three lines, and the tech stack table.
4. Skills table.
5. Agent fan-out plan: mode, worker count, slices, and owned paths.
6. Folder structure as a tree.
7. Three to six questions that change a decision, each with a recommended default, options, and a free-text box, and an extra-requirements box.

**Page 2, landscape. Visuals.** The aim is that a person understands the whole system, and what they will get, at a glance:

1. C4 diagram with `person`, `system`, `container`, `component`, `database`, and `external` nodes and labeled edges. Nodes can be dragged, zoomed, inspected, and annotated with component notes; updated positions and notes are returned on submit. If a draw.io tool is available, or the user asks for an editable diagram, also export a `.drawio.svg`.
2. Fan-out graph: orchestrator, then worker slices, then the verify and merge gate. The renderer draws this from the agent plan.
3. Output preview: a wireframe, terminal transcript, message, or file sketch of the finished result.

## 4. Review gate

Before or alongside opening the sheet, give the user a short summary in chat: the Page 0 assumptions, the stack, the worker count, what you need from them, and the numbered questions (plus the URL or file path if you used `--no-open` or `--out`).

- **If the submission says `Decision: REVISE`:** apply their edits, answers, extra requirements, component notes, and any dragged C4 coordinates to `2a4-spec.json`, then run `--serve` again.
- **If the submission says `Decision: APPROVE`** (or the user approves in chat): continue to step 5.

Do not write implementation code until the sheet is approved.

## 5. Build

After approval:

1. Apply every answer, override, and extra requirement. Confirm each required item from "What I need from you" before you write code.
2. Do the blocking steps yourself first: scaffolding, shared types, schemas, and contracts.
3. Fan out the independent slices per [`references/fan-out.md`](references/fan-out.md). Each worker that writes gets its own files or its own worktree.
4. Merge in dependency order, run every check, and verify the result on its real surface: the running app, the CLI, or the API.
5. Delete temporary `2a4-*` files if they do not belong in the repository.

**Reply if waiting on static review:** the sheet path or URL, the intake summary, key decisions, what you need, and the numbered questions.

**Reply after step 5:** what you built, how the workers were split, the checks you ran with their results, and one next step.
