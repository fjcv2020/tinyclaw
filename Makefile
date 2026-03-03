.PHONY: verify verify-python verify-node

verify: verify-python verify-node

verify-python:
	bash scripts/verify.sh

verify-node:
	@if command -v npm >/dev/null 2>&1; then \
		echo "[verify-node] npm run build"; \
		npm run build; \
	else \
		echo "[verify-node] npm not installed; skipping"; \
	fi
