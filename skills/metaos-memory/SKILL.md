# SKILL: metaos-memory

## Purpose

This skill governs how agents read and write persistent memory in MetaOS.
Memory files are Markdown, version-controlled, and updated after each work session.

## Files

| File | Owner | Contents |
|---|---|---|
| `.metaos/memory/worker_learnings.md` | Workers | Patterns, discoveries, verify failures and resolutions |
| `.metaos/memory/reviewer_patterns.md` | Reviewers | Recurrent defect patterns by vertical |

## Read protocol (start of session)

Before starting work:
1. Open the relevant memory file for your role.
2. Filter sections relevant to your current vertical (`V:*`).
3. Note any patterns that apply to your current Task Card scope.

## Write protocol (end of session)

After completing or abandoning work:
1. Open the memory file.
2. Add a new dated entry at the top in this format:

```markdown
## YYYY-MM-DD | <issue-id> | <V:*>

### Observed
- <what you found that wasn't in the Task Card>

### Resolved
- <how you fixed it, or why you stopped>

### Patterns for future agents
- <reusable insight>
```

3. Commit the memory file as part of your PR or as a standalone commit on `main` after merge.

## Rules

- Never delete existing entries.
- Never summarize/compress old entries (history is valuable).
- Entries must be factual: no opinions, only observed behaviors and resolutions.
