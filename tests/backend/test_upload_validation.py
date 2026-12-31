"""Synthetic-only upload validation regressions, independent of PostgreSQL."""

import io
import re
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException
from PIL import Image

from upload_validation import save_bounded_upload, verify_image, verify_pdf

ROOT = Path(__file__).resolve().parents[2]


def blank_pdf(pages):
    output = io.BytesIO()
    sheets = [Image.new("RGB", (60, 80), "white") for _ in range(pages)]
    sheets[0].save(output, "PDF", save_all=True, append_images=sheets[1:])
    return output.getvalue()


class UploadValidationTests(unittest.TestCase):
    def test_valid_image_and_jfif_alias(self):
        with tempfile.TemporaryDirectory() as directory:
            image = io.BytesIO()
            Image.new("RGB", (2, 2), "white").save(image, "JPEG")
            path = Path(directory) / "profile.jfif"
            save_bounded_upload(io.BytesIO(image.getvalue()), path, 1024)
            verify_image(path, ".jfif")

    def test_spoofed_and_corrupt_images_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.png"
            path.write_bytes(b"<script>not an image</script>")
            with self.assertRaises(HTTPException) as error:
                verify_image(path, ".png")
            self.assertEqual(error.exception.status_code, 400)
            Image.new("RGB", (2, 2)).save(path, "JPEG")
            with self.assertRaises(HTTPException):
                verify_image(path, ".png")

    def test_truncated_image_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            image = io.BytesIO()
            Image.new("RGB", (20, 20)).save(image, "PNG")
            path = Path(directory) / "truncated.png"
            path.write_bytes(image.getvalue()[:50])
            with self.assertRaises(HTTPException) as error:
                verify_image(path, ".png")
            self.assertEqual(error.exception.status_code, 400)

    def test_empty_and_oversized_uploads_leave_no_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "upload.jpg"
            for data, status in ((b"", 400), (b"123456", 413)):
                with self.subTest(status=status):
                    with self.assertRaises(HTTPException) as error:
                        save_bounded_upload(io.BytesIO(data), path, 5)
                    self.assertEqual(error.exception.status_code, status)
                    self.assertFalse(path.exists())

    def test_interrupted_stream_leaves_no_file(self):
        class FailingStream:
            def read(self, size):
                raise OSError("read failed")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "upload.jpg"
            with self.assertRaises(OSError):
                save_bounded_upload(FailingStream(), path, 5)
            self.assertFalse(path.exists())

    def test_long_pdf_is_accepted_for_archiving(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "decision.pdf"
            path.write_bytes(blank_pdf(12))
            self.assertEqual(verify_pdf(path), 12)
            with self.assertRaises(HTTPException) as error:
                verify_pdf(path, max_pages=1)
            self.assertEqual(error.exception.status_code, 413)

    def test_proxy_body_limits_cover_the_uploads_the_app_accepts(self):
        main = (ROOT / "backend/main.py").read_text(encoding="utf-8")
        intakes = (ROOT / "backend/routers/intakes.py").read_text(encoding="utf-8")
        megabytes = int(re.search(r"^MAX_DOCUMENT_BYTES = (\d+) \* 1024 \* 1024$", main, re.M)[1])
        sheets = int(re.search(r"MAX_BULK_SCAN_FILES = (\d+)", intakes)[1])
        document = megabytes * 1024 * 1024
        needed = {
            "/api/pao-intakes/bulk-upload": sheets * document,
            # The original scan plus the prepared copy that OCR reads.
            "/api/upload-document/": 2 * document,
        }
        for name in ("Caddyfile", "deploy/Caddyfile"):
            config = (ROOT / name).read_text(encoding="utf-8")
            matchers = dict(re.findall(r"^\s*(@\w+) path (/api/[^\s*]+)$", config, re.M))
            limits = dict(re.findall(r"request_body (@\w+) \{\s*max_size (\d+)MB", config))
            excluded = re.search(r"^\s*(@\w+) \{\s*not path (.+)$", config, re.M)
            self.assertIsNotNone(excluded, f"{name}: the general limit must not also apply to large uploads")
            self.assertEqual(set(excluded[2].split()), set(needed), name)
            self.assertGreaterEqual(int(limits[excluded[1]]) * 1_000_000, document, name)
            self.assertEqual(set(matchers.values()), set(needed), name)
            for matcher, path in matchers.items():
                with self.subTest(config=name, path=path):
                    self.assertGreater(int(limits[matcher]) * 1_000_000, needed[path])


if __name__ == "__main__":
    unittest.main()
