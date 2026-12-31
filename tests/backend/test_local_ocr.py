"""Local OCR, router handoff, and JSONB payload regressions; synthetic data only."""

import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from ai_service import JurisGuardExtractionEngine
from extraction_mapping import ocr_status_for_result, public_extraction_payload
from inventory_mvp import INVENTORY_FIELDS, empty_inventory
from local_ocr import LocalOCR, OCRDocument, OfflineOCRError


RTC_TEXT = """REPUBLIC OF THE PHILIPPINES
REGIONAL TRIAL COURT
Branch 12
PEOPLE OF THE PHILIPPINES
-versus-
JUAN DELA CRUZ, Accused.
Criminal Case No. 00045-24
DECISION"""
SANDIGANBAYAN_TEXT = """REPUBLIC OF THE PHILIPPINES
Sandiganbayan
FOURTH DIVISION
PEOPLE OF THE PHILIPPINES
Case No. SB-25-CRM-0042
DECISION
The Regional Trial Court was discussed in the case history."""


class LocalOCRTests(unittest.TestCase):
    def test_focused_sex_recovery_reads_a_bounded_mark_and_skips_blank_row(self):
        from local_ocr import intake_refinement_regions
        from paper_intake import APPLICANT, REPRESENTATIVE, extract_paper_intake

        entries = [dict(page=1, text=text, bbox=box) for text, box in [
            ('II. IMPORMASYON UKOL SA APLIKANTE', [0,10,590,30]),
            ('Pangalan:', [10,40,100,60]), ('Sex:', [350,40,390,60]), ('Civil Status:', [460,40,580,60]),
            ('Naabot na pag-aaral:', [320,70,580,90]),
            ('II-A. IMPORMASYON UKOL SA REPRESENTATIVE', [0,150,590,170]),
            ('Pangalan:', [10,180,100,200]), ('Sex:', [350,180,390,200]), ('Civil Status:', [460,180,580,200]),
            ('Contact No.:', [320,210,580,230]), ('III. URI NG KASO', [0,270,590,290]),
        ]]
        image = Image.new('RGB', (600, 320), 'white')
        draw = ImageDraw.Draw(image)
        draw.line((400, 57, 400, 43, 410, 43), fill='black', width=3)
        draw.line((400, 49, 408, 49), fill='black', width=3)
        draw.line((393, 197, 456, 197), fill='black', width=2)
        engine = LocalOCR()
        with patch.object(engine, '_recognize_sex_crop', return_value=('f', .96)) as recognize:
            focused = engine._recover_sex_fields(image, entries, [], intake_refinement_regions(entries, *image.size))
        recognize.assert_called_once()
        result = extract_paper_intake('\n'.join(entry['text'] for entry in entries), entries, focused)
        self.assertEqual(result['sections'][APPLICANT]['sex'], 'f')
        self.assertEqual(result['sections'][REPRESENTATIVE]['sex'], '')
        self.assertEqual(result['diagnostics']['field_states'][f'{APPLICANT}.sex'], 'uncertain')
        self.assertEqual(result['diagnostics']['field_evidence'][f'{APPLICANT}.sex']['source_text'], 'f')

    def test_both_sections_receive_separate_bounded_refinement_regions(self):
        from local_ocr import intake_refinement_regions
        from paper_intake import APPLICANT, REPRESENTATIVE
        entries = [dict(page=1, text=text, bbox=box) for text, box in [
            ('II. IMPORMASYON UKOL SA APLIKANTE', [10,10,590,30]),
            ('Pangalan:', [10,40,100,60]), ('Naabot na pag-aaral:', [320,40,580,60]),
            ('II-A. IMPORMASYON UKOL SA REPRESENTATIVE', [10,150,590,170]),
            ('Pangalan:', [10,180,100,200]), ('Contact N0.:', [320,210,580,230]),
            ('III. URI NG KASO', [10,270,590,290])]]
        regions = intake_refinement_regions(entries, 600, 800)
        self.assertEqual([s for s, _ in regions], [APPLICANT, APPLICANT, REPRESENTATIVE, REPRESENTATIVE])
        self.assertTrue(all(box[1] == 170 and box[3] == 270 for s, box in regions if s == REPRESENTATIVE))
        self.assertEqual(intake_refinement_regions(entries[:-1], 600, 800), regions[:2])
        # A similarly named section on another page is not a valid boundary.
        entries[-1]['page'] = 2
        self.assertEqual(intake_refinement_regions(entries, 600, 800), regions[:2])

    def test_refinement_preserves_faint_original_pixels_without_percentile_clipping(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'synthetic-faint.png'
            image = Image.new('RGB', (300, 200), (240, 240, 240))
            draw = ImageDraw.Draw(image)
            draw.rectangle((0, 0, 299, 10), fill='black')
            draw.line((30, 60, 90, 65), fill=(235, 235, 235), width=2)
            image.save(path)
            entries = [dict(page=1, text=text, bbox=box, engine_score=.9) for text, box in [
                ('II. IMPORMASYON UKOL SA APLIKANTE', [0,10,290,20]),
                ('Pangalan:', [10,40,110,55]),
                ('Naabot na pag-aaral:', [160,40,260,55]),
                ('II-A. IMPORMASYON UKOL SA REPRESENTATIVE', [0,120,290,130])]]
            calls = []
            def recognize(crop, page):
                calls.append(crop.copy())
                return entries if len(calls) == 1 else []
            with patch.dict('os.environ', {'LOCAL_OCR_REFINE_INTAKE': 'true'}):
                ocr = LocalOCR()
                with patch.object(ocr, '_paddle_page', side_effect=recognize):
                    ocr.extract(path)
            self.assertEqual(len(calls), 3)
            # Lanczos interpolation can overshoot by a pixel level; percentile
            # autocontrast would instead stretch this paper background to 255.
            self.assertTrue(all(crop.getextrema()[0][1] <= 242 for crop in calls[1:]))

    def test_handwriting_profile_uses_cached_medium_models_and_higher_resolution(self):
        with patch("local_ocr.os.getenv", side_effect=lambda name, default=None: "handwriting" if name == "PADDLEOCR_MODEL_PROFILE" else default):
            ocr = LocalOCR()
        self.assertEqual(ocr.det_model_name, "PP-OCRv6_medium_det")
        self.assertEqual(ocr.rec_model_name, "PP-OCRv6_medium_rec")
        self.assertEqual(ocr.max_dimension, 3200)
        self.assertEqual(ocr.det_limit, 1920)

    def test_handwriting_profile_respects_explicit_resolution_limits(self):
        values = {
            "PADDLEOCR_MODEL_PROFILE": "handwriting",
            "LOCAL_OCR_MAX_DIMENSION": "2800",
            "LOCAL_OCR_DET_MAX_DIMENSION": "1600",
        }
        with patch("local_ocr.os.getenv", side_effect=lambda name, default=None: values.get(name, default)):
            ocr = LocalOCR()
        self.assertEqual(ocr.max_dimension, 2800)
        self.assertEqual(ocr.det_limit, 1600)

    def test_legacy_performance_settings_remain_effective(self):
        values = {
            "PADDLEOCR_MAX_DIMENSION": "1600",
            "PADDLEOCR_DET_LIMIT_SIDE_LEN": "960",
            "PADDLEOCR_CPU_THREADS": "3",
            "PADDLEOCR_ENABLE_MKLDNN": "true",
            "LOCAL_OCR_ENGINE": "paddle",
        }
        with patch("local_ocr.os.getenv", side_effect=lambda name, default=None: values.get(name, default)):
            ocr = LocalOCR()
        self.assertEqual(ocr.max_dimension, 1600)
        self.assertEqual(ocr.det_limit, 960)
        self.assertEqual(ocr.cpu_threads, 3)
        self.assertTrue(ocr.enable_mkldnn)

    def test_missing_models_never_reach_paddle_constructor(self):
        ocr = LocalOCR()
        ocr.det_model = Path("missing-det-model")
        with self.assertRaisesRegex(OfflineOCRError, "download is disabled"):
            ocr._paddle_engine()

    def test_incompatible_paddle_runtime_fails_before_inference(self):
        ocr = LocalOCR()
        with patch.object(ocr, "_model_complete", return_value=True), patch("local_ocr.version", side_effect=["2.8.1", "2.6.2"]):
            with self.assertRaisesRegex(OfflineOCRError, "PaddleOCR 3.x"):
                ocr._paddle_engine()

    def test_paddle_constructor_uses_only_checked_local_model_paths(self):
        with patch.dict("os.environ", {"LOCAL_OCR_ENGINE": "paddle"}):
            ocr = LocalOCR()
        called = {}
        fake_module = SimpleNamespace(__version__="3.7.0", PaddleOCR=lambda **kwargs: called.update(kwargs) or object())
        with patch.object(ocr, "_model_complete", return_value=True), patch("local_ocr.version", side_effect=["3.7.0", "3.3.1"]), patch.dict("sys.modules", {"paddleocr": fake_module}):
            ocr._paddle_engine()
        self.assertEqual(called["text_detection_model_dir"], str(ocr.det_model))
        self.assertEqual(called["text_recognition_model_dir"], str(ocr.rec_model))
        self.assertEqual(called["text_detection_model_name"], ocr.det_model_name)
        self.assertEqual(called["text_recognition_model_name"], ocr.rec_model_name)
        self.assertEqual(called["text_recognition_batch_size"], ocr.recognition_batch_size)
        self.assertEqual(called["text_det_limit_side_len"], ocr.det_limit)
        self.assertEqual(called["text_det_limit_type"], "max")
        self.assertFalse(called["enable_mkldnn"])
        self.assertFalse(called["use_doc_orientation_classify"])
        self.assertFalse(called["use_doc_unwarping"])
        self.assertFalse(called["use_textline_orientation"])

    def test_paddle_boxes_remain_separate_lines_even_at_same_height(self):
        page = SimpleNamespace(json={"res": {
            "rec_texts": ["Ana", "Name:"],
            "rec_scores": [0.2, 0.9],
            "rec_boxes": [[90, 10, 130, 30], [10, 10, 80, 30]],
        }})
        lines = LocalOCR._paddle_lines([page], 1)
        self.assertEqual([item["text"] for item in lines], ["Name:", "Ana"])
        self.assertEqual(lines[1]["engine_score"], 0.2)

    def test_paddle_boxes_with_vertical_jitter_are_ordered_by_form_row(self):
        page = SimpleNamespace(json={"res": {
            "rec_texts": ["Edad: 32", "Alina Testoria", "Pangalan:"],
            "rec_scores": [.9, .9, .9],
            "rec_boxes": [[500, 96, 620, 116], [150, 101, 310, 121], [10, 104, 130, 124]],
        }})
        lines = LocalOCR._paddle_lines([page], 1)
        self.assertEqual([item["text"] for item in lines], ["Pangalan:", "Alina Testoria", "Edad: 32"])

    def test_three_synthetic_large_intake_variations_keep_recognition_resolution(self):
        # Exactly three stress variations: scan noise, changed layout, missing value.
        variants = [
            ("INTERV1EW SHEET\nName: Ana Sample\nContact No.: 0000-000-0000", (240, 240, 240)),
            ("INTERVIEW SHEET\nPangalan:\nBela Sample\nTirahan: TEST Street", "white"),
            ("INTERVIEW SHEET\nName:\nContact No.: 0000-000-0000", "white"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            for i, (text, background) in enumerate(variants):
                with self.subTest(variation=i):
                    path = Path(directory) / f"synthetic_intake_{i}.png"
                    image = Image.new("RGB", (2550, 3900), background)
                    ImageDraw.Draw(image).multiline_text((150, 100), text, fill="black")
                    ImageDraw.Draw(image).rectangle((100, 300, 2400, 310), fill="black")
                    image.save(path)
                    ocr = LocalOCR()
                    with patch.object(ocr, "_paddle_page", return_value=[{
                        "text": text, "page": 1, "bbox": [0, 0, 100, 100], "engine_score": .7,
                    }]) as predict:
                        result = ocr.extract(path)
                    working = predict.call_args.args[0]
                    self.assertEqual(max(working.size), ocr.max_dimension)
                    self.assertGreater(max(working.size), ocr.det_limit)
                    self.assertEqual(result.raw_text, text)
                    self.assertEqual(result.timings["detection_max_dimension"], ocr.det_limit)

    def test_client_target_reads_only_the_applicant_block(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic_standard_form.png"
            image = Image.new("RGB", (2550, 3900), "white")
            ImageDraw.Draw(image).rectangle((100, 1200, 2400, 1240), fill="black")
            image.save(path)
            ocr = LocalOCR()
            with patch.object(ocr, "_paddle_page", return_value=[{
                "text": "Pangalan: Alina Testoria", "page": 1,
                "bbox": [10, 10, 100, 30], "engine_score": .9,
            }]) as predict:
                result = ocr.extract(path, "client")
            working = predict.call_args.args[0]
            self.assertLess(working.height, working.width)
            self.assertEqual(result.raw_text, "Pangalan: Alina Testoria")
            self.assertEqual(result.timings["target"], "client")
            self.assertEqual(result.layout[0]["region"], "applicant_block")
            self.assertGreater(result.layout[0]["bbox"][1], 1000)

    def test_mismatched_paddle_output_requires_review(self):
        page = SimpleNamespace(json={"res": {"rec_texts": ["Name"], "rec_scores": [], "rec_boxes": [[0, 0, 1, 1]]}})
        with self.assertRaisesRegex(OfflineOCRError, "mismatched"):
            LocalOCR._paddle_lines([page], 1)

    def test_blank_and_corrupt_images_are_handled(self):
        with tempfile.TemporaryDirectory() as directory:
            blank = Path(directory) / "blank.png"
            Image.new("RGB", (300, 200), "white").save(blank)
            result = LocalOCR().extract(blank)
            self.assertEqual(result.raw_text, "")
            self.assertTrue(any("blank" in warning for warning in result.warnings))
            corrupt = Path(directory) / "corrupt.png"
            corrupt.write_bytes(b"not an image")
            with self.assertRaisesRegex(OfflineOCRError, "corrupt"):
                LocalOCR().extract(corrupt)

    def test_low_contrast_image_is_flagged_for_review(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "faint.png"
            image = Image.new("RGB", (300, 100), (230, 230, 230))
            ImageDraw.Draw(image).rectangle((20, 20, 280, 70), fill=(220, 220, 220))
            image.save(path)
            ocr = LocalOCR()
            with patch.object(ocr, "_paddle_page", return_value=[{"page": 1, "text": "Name: Ana", "bbox": [0, 0, 10, 10], "engine_score": 0.9}]):
                result = ocr.extract(path)
            self.assertEqual(result.raw_text, "Name: Ana")
            self.assertTrue(any("low contrast" in warning for warning in result.warnings))

    def test_paddle_failure_stops_ocr_without_switching_engines(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.png"
            image = Image.new("RGB", (300, 100), "white")
            ImageDraw.Draw(image).rectangle((20, 20, 280, 70), fill="black")
            image.save(path)
            ocr = LocalOCR()
            with patch.object(ocr, "_paddle_page", side_effect=OfflineOCRError("PaddleOCR unavailable")) as paddle:
                with self.assertRaisesRegex(OfflineOCRError, "PaddleOCR unavailable"):
                    ocr.extract(path)
            paddle.assert_called_once()

    def test_local_pdf_page_renders_without_database_or_network(self):
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "synthetic.pdf"
            Image.new("RGB", (200, 100), "white").save(pdf, "PDF")
            pages = list(LocalOCR()._pages(pdf))
            self.assertEqual(len(pages), 1)
            self.assertEqual(pages[0][0], 1)


class IntegrationTests(unittest.TestCase):
    def test_paddle_failure_returns_reviewable_empty_inventory(self):
        engine = object.__new__(JurisGuardExtractionEngine)
        engine.local_ocr = LocalOCR()
        with patch.object(engine.local_ocr, "extract", side_effect=OfflineOCRError("PaddleOCR unavailable")):
            result = engine._run_offline_pipeline("synthetic.png")
        self.assertEqual(result["extraction_mode"], "OFFLINE_OCR_FAILED")
        self.assertEqual(result["document_type"], "unknown")
        self.assertEqual(result["inventory"], empty_inventory())
        self.assertIsNone(result["diagnostics"]["ocr_engine"])
        self.assertTrue(result["needs_review"])
        self.assertEqual(ocr_status_for_result(result), "FAILED")

    def test_sandiganbayan_routes_to_criminal_case_number_only(self):
        engine = object.__new__(JurisGuardExtractionEngine)
        engine.local_ocr = type("FakeOCR", (), {"extract": lambda self, _: OCRDocument(SANDIGANBAYAN_TEXT, [], "fake", 1, [])})()
        with patch("ai_service.spacy_extract_pao_fields", side_effect=AssertionError("intake parser called")):
            result = engine._run_offline_pipeline("unused.png")
        self.assertEqual(result["document_type"], "sandiganbayan_document")
        self.assertEqual(result["inventory"]["Case No."], "SB-25-CRM-0042")
        self.assertTrue(all(value is None for field, value in result["inventory"].items() if field != "Case No."))
        self.assertFalse(result["needs_review"])
        self.assertEqual(public_extraction_payload(result)["document_type"], "sandiganbayan_document")

    def test_rtc_routes_without_running_intake_spacy(self):
        engine = object.__new__(JurisGuardExtractionEngine)
        engine.local_ocr = type("FakeOCR", (), {"extract": lambda self, _: OCRDocument(RTC_TEXT, [], "fake", 1, [])})()
        with patch("ai_service.spacy_extract_pao_fields", side_effect=AssertionError("intake parser called")):
            result = engine._run_offline_pipeline("unused.png")
        self.assertEqual(result["document_type"], "rtc_decision")
        self.assertEqual(result["inventory"]["Case No."], "00045-24")
        self.assertIsNone(result["inventory"]["Status of the Case"])
        self.assertEqual(result["raw_text"], RTC_TEXT)

    def test_structured_pao_form_routes_to_legacy_intake_parser(self):
        text = "Rehiyon XI District Office PAO Panabo\nControl No.: XI-001\nI. URI NG INIHIHINGI NG TULONG\nII. IMPORMASYON UKOL SA APLIKANTE\nPangalan: Ana Reyes Edad: 24"
        engine = object.__new__(JurisGuardExtractionEngine)
        engine.local_ocr = type("FakeOCR", (), {"extract": lambda self, _: OCRDocument(text, [], "fake", 1, [])})()
        result = engine._run_offline_pipeline("unused.png")
        self.assertEqual(result["document_type"], "intake_form")
        self.assertEqual(result["extraction_mode"], "OFFLINE_SPACY_RULES")
        self.assertEqual(result["inventory"]["Party Represented"], "Ana Reyes")

    def test_auto_mode_uses_only_offline_path(self):
        import socket
        engine = object.__new__(JurisGuardExtractionEngine)
        engine._run_offline_pipeline = lambda _: {"document_type": "unknown", "inventory": empty_inventory(), "diagnostics": {}, "needs_review": True}
        engine._sectioned_from_flat = lambda _: {}
        with patch.object(socket, "create_connection", side_effect=AssertionError("network request")):
            result = engine.execute_extraction("unused.png", extraction_mode="auto")
        self.assertEqual(result["inventory"], empty_inventory())

    def test_public_jsonb_mapping_preserves_exact_inventory_and_review(self):
        inventory = empty_inventory()
        inventory["Contact Number"] = "00123"
        payload = public_extraction_payload({"inventory": inventory, "document_type": "intake_form", "raw_text": "Name: Ana", "needs_review": False, "diagnostics": {"warnings": []}})
        self.assertEqual(tuple(payload["inventory"]), INVENTORY_FIELDS)
        self.assertEqual(payload["inventory"]["Contact Number"], "00123")
        self.assertFalse(payload["needs_review"])
        invalid = public_extraction_payload({"inventory": {"Extra": 1}, "needs_review": False})
        self.assertEqual(invalid["inventory"], empty_inventory())
        self.assertTrue(invalid["needs_review"])
        self.assertEqual(ocr_status_for_result({"extraction_mode": "OFFLINE_OCR_FAILED"}), "FAILED")


if __name__ == "__main__":
    unittest.main()
