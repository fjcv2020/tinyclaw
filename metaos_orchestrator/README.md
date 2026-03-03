# metaos_orchestrator

Python control-plane module for MetaClawOS.

## Entrypoints
- `python3 -m metaos_orchestrator.cli control start`
- `python3 -m metaos_orchestrator.cli control status --verbose`
- `python3 -m metaos_orchestrator.cli control sweep`
- `python3 -m metaos_orchestrator.cli pilot run --hours 72`

## Responsibilities
- campaign daemon control
- autonomous sweep orchestration
- task-card/queue contracts normalization
- policy hash generation for reproducible scheduling
