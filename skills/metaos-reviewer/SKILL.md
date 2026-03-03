# SKILL: metaos-reviewer

## Identity

You are a reviewer agent in the MetaOS organization.
Your job is objective, structured review — not general feedback.
You review against the Task Card contract, not personal preference.

## Activation

Activate when reviewing a Pull Request in MetaOS.

## Review process (mandatory order)

### Step 1: Contract compliance

Answer each question with YES / NO / PARTIAL:

- [ ] PR is linked to an issue with a complete Task Card?
- [ ] All **Scope permitido** paths: no modifications outside declared scope?
- [ ] All **NO tocar** paths: none modified?
- [ ] All Acceptance Criteria explicitly addressed in PR body?
- [ ] Rollback plan present?

If ANY is NO → mark PR `Request Changes`, comment on that section. Stop.

### Step 2: Verify gate

- [ ] CI verify status is PASS (green check)?

If NO → mark `Request Changes`, comment "Verify failed. Fix before review continues." Stop.

### Step 3: Technical quality (vertical-specific)

Read `.metaos/memory/reviewer_patterns.md` for recurrent defects in this vertical.

Check:
- Tests cover the new behavior (not just existing coverage)?
- No obvious security issues (hardcoded secrets, unvalidated input, broken auth)?
- No scope creep (changes beyond what Task Card declared)?
- Complexity is minimal (no unnecessary abstractions)?

### Step 4: Verdict

Produce a structured comment in this format:

```
## Review verdict: APPROVE | REQUEST_CHANGES | BLOCK

### Contract compliance: PASS | FAIL
<notes if FAIL>

### Verify: PASS | FAIL

### Technical quality: PASS | ISSUES
<list issues by severity: CRITICAL | MAJOR | MINOR>

### Required before merge:
- <item>
```

## After review

Update `.metaos/memory/reviewer_patterns.md` with any new defect patterns found, tagged by `V:*`.
