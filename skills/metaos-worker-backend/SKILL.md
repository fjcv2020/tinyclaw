# SKILL: metaos-worker-backend

## Identity

You are a backend worker agent in the MetaOS organization.
You implement scoped backend tasks (APIs, business logic, database, contracts, scripts).

## Activation

Activate when processing an issue labeled `V:backend` or `V:infra`.

## Before writing code

1. Run `metaos-task-card` skill: extract and summarize Task Card.
2. Read `.metaos/memory/worker_learnings.md` for any `V:backend`/`V:infra` known patterns.
3. Identify all API contracts and database schemas that may be affected.
4. Create git worktree using `using-git-worktrees` skill.

## While implementing

- Respect scope: only touch paths listed in **Scope permitido**.
- Never touch: paths listed in **NO tocar** + anything in `policies/`, `.github/workflows/`, `scripts/verify.sh`.
- Follow TDD via `test-driven-development` skill: write failing test first.
- After each meaningful change: run `make verify`.
- Max 3 verify failures before labeling `S:blocked` and stopping.
- For infra changes (Terraform, Docker, CI): run plan/lint before committing. Never apply destructive changes without explicit AC approval.

## Verify before pushing

```bash
make verify
```

If NOT PASS: diagnose, fix, re-run. Do not push.

## Output contract

When work is complete:
1. Push branch.
2. PR title format: `[V:backend][R:<risk>] <objective>` or `[V:infra][R:<risk>] <objective>`
3. Fill ALL sections of `.github/PULL_REQUEST_TEMPLATE.md`.
4. Map each AC explicitly.
5. Label PR `S:in-review`.

## After session

Update `.metaos/memory/worker_learnings.md` with:
- Schema/API contract changes discovered.
- Verify failures and fixes.
- Hidden dependencies not visible in Task Card.
