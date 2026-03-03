# MetaClawOS 72h Runbook

## Preflight
1. Ensure `gh auth status` is valid.
2. Set `GITHUB_REPOSITORY` if not inferable from git remote.
3. Confirm `metaclaw.settings.json` budget and guardrails.
4. Run `make verify`.

## Start control plane
```bash
./bin/metaclaw control start --interval-sec 1800
```

## Monitor
```bash
./bin/metaclaw control status --verbose
curl -s http://localhost:3777/api/control/kpis | jq
```

## Recover stalled
```bash
curl -X POST http://localhost:3777/api/control/recover/stalled
```

## Promote eligible draft PRs
```bash
curl -X POST http://localhost:3777/api/control/promote-drafts
```

## Pilot 72h
```bash
./bin/metaclaw pilot run --hours 72
```

## Stop
```bash
./bin/metaclaw control stop
```
