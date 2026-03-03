import unittest
import sys
from pathlib import Path

ORCH_DIR = Path(__file__).resolve().parent
if str(ORCH_DIR) not in sys.path:
    sys.path.insert(0, str(ORCH_DIR))

from validate_task_card import validate_body


VALID_BODY = """
## Task Card

**Objetivo**: Probar contrato

**Vertical**: V:agents

**Riesgo**: R:med

**Execution Lane**: metaos

**Scope permitido**:
- scripts/orchestrator/

**NO tocar**:
- policies/

**Acceptance Criteria**:
- [ ] AC1: uno
- [ ] AC2: dos
- [ ] AC3: tres

**Cómo probar**:
```bash
make verify
```

**Definition of Done**:
- [ ] Verify PASS
- [ ] Reviewer OK
""".strip()


class ValidateTaskCardContractTest(unittest.TestCase):
    def test_valid_body_passes(self):
        self.assertEqual(validate_body(VALID_BODY), [])

    def test_missing_execution_lane_fails(self):
        body = VALID_BODY.replace("**Execution Lane**: metaos\n\n", "")
        missing = validate_body(body)
        self.assertIn("EXECUTION_LANE:metaos|tinyclaw|dual|canary", missing)

    def test_invalid_risk_fails(self):
        body = VALID_BODY.replace("R:med", "R:critical")
        missing = validate_body(body)
        self.assertIn("RISK_INVALID:R:low|R:med|R:high", missing)


if __name__ == "__main__":
    unittest.main()
