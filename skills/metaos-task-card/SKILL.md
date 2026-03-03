# SKILL: metaos-task-card

## When to activate

Activate at the start of EVERY agent session that processes a GitHub issue.
Read the Task Card before writing a single line of code.

## Required fields to extract

Before doing any work, verify all of these are present in the issue body:

- **Objective** (clear single sentence)
- **Vertical** (exactly one of: V:front, V:backend, V:agents, V:infra, V:docs)
- **Risk** (exactly one of: R:low, R:med, R:high)
- **Scope permitted** (explicit file or directory list)
- **NO tocar** (explicit forbidden paths)
- **Acceptance Criteria** (at least 1 measurable AC)
- **Definition of Done** (verify pass + reviewer ok + checklist)

## Validation rules

1. If ANY required field is missing → label issue `S:needs-task-card`, post comment explaining what is missing, STOP. Do not write any code.
2. If scope is ambiguous ("everything in src/") → ask for clarification, STOP.
3. If NO tocar paths overlap with your intended changes → STOP immediately, label `S:blocked`.

## How to summarize before acting

After reading the Task Card, produce this summary (5 bullets) and show it before starting:

```
TASK SUMMARY
- Objective: <one sentence>
- Scope: <file paths>
- Forbidden: <paths>
- ACs to satisfy: <count>
- Risk/Vertical: <R:*> / <V:*>
```

## Memory check

Before starting, check `.metaos/memory/worker_learnings.md` for any known failure patterns relevant to this vertical or scope.
