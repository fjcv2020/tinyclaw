import unittest

from scripts.orchestrator import ads_dual_probe


class AdsDualProbeTest(unittest.TestCase):
    def test_validate_demo_payload_accepts_required_fields(self):
        payload = {
            "engine": "metaos",
            "timestamp_utc": "2026-03-02T09:30:00Z",
            "google_ads_ok": True,
            "meta_ads_ok": True,
            "queries": {"google_ads": "q1", "meta_ads": "q2"},
            "latency_ms": {"google_ads": 100, "meta_ads": 120, "total": 220},
        }
        self.assertTrue(ads_dual_probe.validate_demo_payload(payload))

    def test_validate_demo_payload_rejects_missing_keys(self):
        payload = {
            "engine": "metaos",
            "timestamp_utc": "2026-03-02T09:30:00Z",
            "google_ads_ok": True,
        }
        self.assertFalse(ads_dual_probe.validate_demo_payload(payload))


if __name__ == "__main__":
    unittest.main()
