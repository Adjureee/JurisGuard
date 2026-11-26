"""Unit tests for bilingual FOSS.F.003/REV.3 extraction, Page 2 parsing, preprocessing, and extended OMR."""

import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from paper_capture import detect_pao_form_page, normalize_illumination, suppress_horizontal_rules
from paper_checkboxes import detect_page_boxes, extract_extended_form_checkboxes
from paper_intake import APPLICANT, REPRESENTATIVE, extract_page_two_fields, extract_paper_intake


class BilingualFossExtractionTests(unittest.TestCase):
    def test_english_foss_filled_and_blank_sheets(self):
        filled = "\n".join([
            "I. NATURE OF REQUEST",
            "II. APPLICANT'S PERSONAL CIRCUMSTANCES",
            "Name: SYNTHETIC Juan Dela Cruz Age: 34 Sex: M Civil Status: Married",
            "Religion: Roman Catholic Educational Attainment: College Graduate",
            "Citizenship: Filipino Language/Dialect: Cebuano",
            "Address: Prk. 1, Brgy. Gredu, Panabo City Contact No.: 09171234567",
            "E-mail: juan.synthetic@example.test Spouse: Maria Dela Cruz",
            "Individual Monthly Income: 8500 Address of Spouse: Brgy. Gredu, Panabo City",
            "Detained: Yes No Contact No. of Spouse: 09181234567",
            "Detained Since: 01/15/2026 Place of Detention: Panabo City Jail",
            "II-A. REPRESENTATIVE'S PERSONAL CIRCUMSTANCES",
            "Name: SYNTHETIC Elena Cruz Age: 42 Sex: F Civil Status: Single",
            "Address: Brgy. New Pandan, Panabo City Contact No.: 09191234567",
            "Relationship to applicant: Sister E-mail: elena.synthetic@example.test",
            "III. NATURE OF THE CASE",
        ])
        result = extract_paper_intake(filled)
        app = result["sections"][APPLICANT]
        rep = result["sections"][REPRESENTATIVE]
        self.assertEqual(app["name"], "SYNTHETIC Juan Dela Cruz")
        self.assertEqual(app["age"], "34")
        self.assertEqual(app["sex"], "M")
        self.assertEqual(app["civil_status"], "Married")
        self.assertEqual(app["religion"], "Roman Catholic")
        self.assertEqual(app["educational_attainment"], "College Graduate")
        self.assertEqual(app["citizenship"], "Filipino")
        self.assertEqual(app["language_dialect"], "Cebuano")
        self.assertEqual(app["address"], "Prk. 1, Brgy. Gredu, Panabo City")
        self.assertEqual(app["contact_no"], "09171234567")
        self.assertEqual(app["spouse_name"], "Maria Dela Cruz")
        self.assertEqual(app["spouse_address"], "Brgy. Gredu, Panabo City")
        self.assertEqual(app["spouse_contact_no"], "09181234567")
        self.assertEqual(app["place_of_detention"], "Panabo City Jail")
        self.assertEqual(rep["name"], "SYNTHETIC Elena Cruz")
        self.assertEqual(rep["relationship_to_applicant"], "Sister")

        blank = "\n".join([
            "II. APPLICANT'S PERSONAL CIRCUMSTANCES",
            "Name: __________ Age: ____ Sex: ____ Civil Status: ________",
            "Religion: ________ Educational Attainment: ________",
            "Citizenship: ________ Language/Dialect: ________",
            "Address: ________ Contact No.: ________",
            "E-mail: ________ Spouse: ________",
            "Individual Monthly Income: ________ Address of Spouse: ________",
            "Detained: Yes No Contact No. of Spouse: ________",
            "Detained Since: ________ Place of Detention: ________",
            "II-A. REPRESENTATIVE'S PERSONAL CIRCUMSTANCES",
            "Name: ________ Age: ____ Sex: ____ Civil Status: ________",
            "Address: ________ Contact No.: ________",
            "Relationship to applicant: ________ E-mail: ________",
            "III. NATURE OF THE CASE",
        ])
        blank_result = extract_paper_intake(blank)
        for section in (APPLICANT, REPRESENTATIVE):
            self.assertTrue(all(v == "" for v in blank_result["sections"][section].values()))

    def test_page_two_structured_extraction_and_page_role_detection(self):
        page1_text = "I. NATURE OF REQUEST\nII. APPLICANT'S PERSONAL CIRCUMSTANCES\nV. AFFIDAVIT OF INDIGENCY"
        page2_text = "\n".join([
            "VI. CONFLICT-OF-INTEREST REPRESENTATION",
            "VII. PROOF OF INDIGENCY",
            "VIII. APPLICANT'S CASE INVOLVEMENT",
            "VIII-A. ADVERSE PARTY",
            "Name: SYNTHETIC Pedro Santos Address: Brgy. San Francisco, Panabo City",
            "VIII-B. FACTS OF THE CASE (Use separate sheet if necessary)",
            "Synthetic dispute over boundary fence on January 2026.",
            "VIII-C. CAUSE OF ACTION/NATURE OF OFFENSE",
            "Synthetic Unjust Vexation",
            "VIII-D. PENDING IN COURT? YES NO",
            "Title of the Case and Docket No:",
            "People vs. Dela Cruz, Crim. Case No. 2026-001",
            "Court/Body/Tribunal where pending:",
            "MTCC Panabo City",
            "FOSS.F.003/REV.3 (effective 14 April 2023)",
        ])
        self.assertEqual(detect_pao_form_page(page1_text), "page_1")
        self.assertEqual(detect_pao_form_page(page2_text), "page_2")
        self.assertEqual(detect_pao_form_page("Unrelated document text"), "unknown")

        p2 = extract_page_two_fields(page2_text)
        self.assertEqual(p2["adverse_party_name"], "SYNTHETIC Pedro Santos")
        self.assertEqual(p2["adverse_party_address"], "Brgy. San Francisco, Panabo City")
        self.assertIn("boundary fence", p2["facts_of_case"])
        self.assertEqual(p2["cause_of_action"], "Synthetic Unjust Vexation")
        self.assertEqual(p2["title_and_docket_no"], "People vs. Dela Cruz, Crim. Case No. 2026-001")
        self.assertEqual(p2["court_body_tribunal"], "MTCC Panabo City")

    def test_illumination_normalization_and_rule_suppression_preserve_geometry(self):
        clean = Image.new("RGB", (400, 400), (248, 248, 248))
        out, applied = normalize_illumination(clean)
        self.assertFalse(applied)
        self.assertEqual(out.size, clean.size)

        # Create a shadowed synthetic image (bright left, dark shadow right)
        arr = np.full((400, 400, 3), 240, dtype=np.uint8)
        arr[:, 200:] = 115
        arr[180:200, 260:320] = 20  # dark handwriting in shadow
        shadowed = Image.fromarray(arr)
        norm, applied = normalize_illumination(shadowed)
        self.assertTrue(applied)
        self.assertEqual(norm.size, shadowed.size)
        norm_arr = np.asarray(norm.convert("L"))
        # Background spread should drop dramatically after normalization
        self.assertLess(abs(float(np.percentile(norm_arr[:, :180], 85)) - float(np.percentile(norm_arr[:, 220:], 85))), 25.0)

        # Horizontal rule suppression lifts isolated thin rule while keeping vertical stroke
        crop_arr = np.full((60, 240, 3), 250, dtype=np.uint8)
        crop_arr[40:42, 20:220] = 30  # horizontal blank rule
        crop_arr[15:48, 100:103] = 25  # vertical letter stroke crossing rule
        cleaned = np.asarray(suppress_horizontal_rules(Image.fromarray(crop_arr)).convert("L"))
        self.assertGreater(int(cleaned[40, 50]), 200)  # isolated rule lifted
        self.assertLess(int(cleaned[30, 101]), 80)  # vertical stroke preserved

    def test_english_detained_checkbox_and_extended_omr(self):
        canvas = np.full((360, 620, 3), 255, dtype=np.uint8)
        # Draw Detained: Yes [X]  No [ ]
        cv2.rectangle(canvas, (150, 118), (172, 140), (0, 0, 0), 2)
        cv2.line(canvas, (153, 121), (169, 137), (0, 0, 0), 2)
        cv2.line(canvas, (169, 121), (153, 137), (0, 0, 0), 2)
        cv2.rectangle(canvas, (238, 118), (260, 140), (0, 0, 0), 2)
        # Draw Section III checkboxes: [X] Criminal   [ ] Civil
        cv2.rectangle(canvas, (40, 248), (60, 268), (0, 0, 0), 2)
        cv2.line(canvas, (43, 251), (57, 265), (0, 0, 0), 2)
        cv2.line(canvas, (57, 251), (43, 265), (0, 0, 0), 2)
        cv2.rectangle(canvas, (240, 248), (260, 268), (0, 0, 0), 2)

        pil_img = Image.fromarray(canvas)
        entries = [
            {"page": 1, "text": "II. APPLICANT'S PERSONAL CIRCUMSTANCES", "bbox": [20, 20, 480, 44], "engine_score": 0.99},
            {"page": 1, "text": "Detained: Yes No", "bbox": [20, 116, 262, 142], "engine_score": 0.99},
            {"page": 1, "text": "II-A. REPRESENTATIVE'S PERSONAL CIRCUMSTANCES", "bbox": [20, 175, 500, 199], "engine_score": 0.99},
            {"page": 1, "text": "III. NATURE OF THE CASE", "bbox": [20, 210, 320, 232], "engine_score": 0.99},
            {"page": 1, "text": "Criminal", "bbox": [70, 248, 150, 270], "engine_score": 0.99},
            {"page": 1, "text": "Civil", "bbox": [270, 248, 320, 270], "engine_score": 0.99},
            {"page": 1, "text": "IV. APPLICANT'S CLASSIFICATION", "bbox": [20, 300, 360, 322], "engine_score": 0.99},
        ]
        # Draw solid ink word for "Detained:" so _box_candidates finds label_end cleanly
        cv2.rectangle(canvas, (20, 120), (105, 138), (0, 0, 0), -1)
        pil_img = Image.fromarray(canvas)

        states, _ = detect_page_boxes(pil_img, entries, page=1)
        self.assertEqual(states["applicant_personal_circumstances.detained.oo"], "checked")
        self.assertEqual(states["applicant_personal_circumstances.detained.hindi"], "unchecked")

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "synthetic_foss.png"
            pil_img.save(img_path)
            raw_text = "\n".join(e["text"] for e in entries)
            ext = extract_extended_form_checkboxes(img_path, raw_text, entries)
            self.assertEqual(ext["nature_of_case"]["criminal"], "checked")
            self.assertEqual(ext["nature_of_case"]["civil"], "unchecked")
            self.assertEqual(ext["nature_of_case"]["labor"], "unknown")


if __name__ == "__main__":
    unittest.main()
