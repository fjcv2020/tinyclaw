# Bootstrap Scripts

## check_prereqs.ps1 (Windows)

Runs local preflight checks for:
- required CLIs,
- GitHub CLI auth,
- baseline repository files.

Run:

```powershell
./scripts/bootstrap/check_prereqs.ps1
```

## check_prereqs.sh (macOS/Linux)

Runs equivalent preflight checks for execution node setup.

Run:

```bash
chmod +x scripts/bootstrap/check_prereqs.sh
./scripts/bootstrap/check_prereqs.sh
```

## create_labels.ps1 (Windows)

Creates/updates MetaOS labels in GitHub (`V:*`, `R:*`, `S:*`, `System:*`).

Run:

```powershell
./scripts/bootstrap/create_labels.ps1
```

## create_labels.sh (macOS/Linux)

Creates/updates the same label taxonomy for the target repository.

Run:

```bash
chmod +x scripts/bootstrap/create_labels.sh
./scripts/bootstrap/create_labels.sh
```

If repository auto-detection fails, set:

```bash
export GITHUB_REPOSITORY=owner/repo
```

## setup_branch_protection.ps1 (Windows)

Applies branch protection on `main` (or custom branch) with required checks:
- `verify`
- `reviewer-exec`

Run:

```powershell
./scripts/bootstrap/setup_branch_protection.ps1
```

Or with custom branch:

```powershell
./scripts/bootstrap/setup_branch_protection.ps1 develop
```

## setup_branch_protection.sh (macOS/Linux)

Applies the same branch protection policy from bash.

Run:

```bash
chmod +x scripts/bootstrap/setup_branch_protection.sh
./scripts/bootstrap/setup_branch_protection.sh
```

Or with custom branch:

```bash
./scripts/bootstrap/setup_branch_protection.sh develop
```
