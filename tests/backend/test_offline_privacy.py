"""Verify JurisGuard operates 100% offline with zero external cloud egress."""

import socket
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_service import JurisGuardExtractionEngine
from extraction_mapping import ocr_status_for_result


class OfflinePrivacyEnforcementTests(unittest.TestCase):
    def test_cloud_intake_module_is_removed(self):
        cloud_module = Path(__file__).resolve().parents[2] / "backend" / "cloud_intake.py"
        self.assertFalse(cloud_module.exists(), "External cloud_intake.py must be removed for offline-only privacy.")

    def test_cloud_mode_is_rejected_for_all_targets(self):
        engine = JurisGuardExtractionEngine.__new__(JurisGuardExtractionEngine)
        for target in ("full", "client", "paper_intake"):
            with self.subTest(target=target):
                with self.assertRaises(ValueError) as caught:
                    engine.execute_extraction("unused.png", extraction_mode="cloud", extraction_target=target)
                self.assertIn("offline", str(caught.exception).lower())

    def test_auto_and_offline_modes_make_zero_outbound_socket_connections(self):
        engine = JurisGuardExtractionEngine.__new__(JurisGuardExtractionEngine)
        engine._run_offline_pipeline = lambda *_args: {
            "document_type": "unknown",
            "inventory": {},
            "diagnostics": {},
            "needs_review": True,
            "extraction_mode": "OFFLINE_ROUTER_ONLY",
        }
        engine._sectioned_from_flat = lambda _data: {}
        with patch.object(socket, "create_connection", side_effect=AssertionError("outbound network call forbidden")):
            for mode in ("offline", "auto"):
                result = engine.execute_extraction("unused.png", extraction_mode=mode)
                self.assertEqual(result["extraction_mode"], "OFFLINE_ROUTER_ONLY")

    def test_engine_has_no_online_mistral_attributes_or_methods(self):
        self.assertFalse(hasattr(JurisGuardExtractionEngine, "_run_online_pipeline"))
        self.assertFalse(hasattr(JurisGuardExtractionEngine, "_run_cloud_then_offline_fallback"))
        self.assertEqual(ocr_status_for_result({"extraction_mode": "OFFLINE_OCR_FAILED"}), "FAILED")
        self.assertEqual(ocr_status_for_result({"extraction_mode": "OFFLINE_PAPER_INTAKE"}), "COMPLETED")


if __name__ == "__main__":
    unittest.main()
