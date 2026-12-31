# Fan-out

Sub-agents keep each context window small. Use them where the work truly splits, and not elsewhere.

## How many

| Workers | When |
|---|---|
| 0 | One file, or an obvious change. Do it yourself. |
| 1 | You want an independent reviewer or tester for risky work. |
| 2 to 4 | Parts are truly separate, touch different files, and each takes minutes. |
| More than 4 | Rarely worth it. Merging and reviewing cost more than the parallel time saves. |

## Order

1. **Blocking first.** Scaffolding, shared types, schemas, and API contracts come before any fan-out, so workers build against a fixed shape.
2. **Split by ownership.** Give each worker paths that no other worker writes. If two slices must change the same file, split the file first, or run them one after the other.
3. **Verify and merge last.** Merge in dependency order, then run all checks on the combined result.

## Modes

| Mode | Use it for |
|---|---|
| Single owner | Tightly coupled work, such as one feature or one migration |
| Parallel slices | Independent modules, layers, or services |
| Competing designs | Two or three workers on the same brief, when the right shape is unclear. Choose how you will pick the winner before they start. |
| Adversarial review | Workers try to break the finished change, and keep only findings they prove with a run |

## Worker brief

Every brief stands alone. The worker has not seen your conversation.

```text
Goal: <one sentence>
Your slice: <what to build>
You own: <paths you may write>. Do not change anything else.
Contracts: <shared types, schemas, or interfaces to honour, with paths>
Done when: <the exact check or command that must pass>
Rules: Do not ask the user questions. Make the reversible choice and say what you chose.
       Never print a secret. Never write to production.
Report: PASS, ISSUES, or BLOCKED, a short summary, the files you changed,
        and the check you ran with its result. No bulk output.
```

## Tool names

| Action | Claude Code | Codex | Antigravity | OpenCode | omp |
|---|---|---|---|---|---|
| Start a sub-agent | `Agent` | `spawn_agent` | `invoke_subagent` | `task` | `task` |
| Separate copy for a writer | `isolation: "worktree"` | `git worktree` | `Workspace: "branch"` | `git worktree` | `git worktree` |
| Ask the user | `AskUserQuestion` | chat | `ask_question` | `question` | `ask` |

If a name here is wrong, trust the tools you actually have. With no sub-agent tool, do the slices yourself, one after another, in the same order.
