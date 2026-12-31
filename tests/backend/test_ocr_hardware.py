"""Hardware-adaptive OCR: engine and tier choice, fallback and audit trail. Simulated PCs, no models or network."""
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw

from extraction_runtime import ExtractionWorker, ExtractionWorkerError
from local_ocr import LocalOCR, OfflineOCRError
from ocr_hardware import probe_hardware, select_runtime
from paper_provenance import canonical_digest, local_settings


def pc(cores, available_mb, avx2=True, windows=True):
    return {"physical_cores": cores, "available_mb": available_mb, "avx2": avx2, "windows": windows}


def opt_in(hardware, **env):
    settings = {"LOCAL_OCR_ENGINE": "auto", "PADDLEOCR_CPU_THREADS": "8", **env}
    with patch.dict(os.environ, settings), patch("local_ocr.probe_hardware", return_value=hardware):
        return LocalOCR()


def page_result():
    return [SimpleNamespace(json={"res": {"rec_texts": ["SYNTHETIC"], "rec_scores": [.9], "rec_boxes": [[1, 1, 60, 20]]}})]


class FakePaddleOCR:
    """Records each engine built; oneDNN ones fail the way the test asks."""
    __version__ = "3.7.0"

    def __init__(self, fail_init=False, fail_predict=False, fail_plain=False):
        self.built, self.fails = [], (fail_init, fail_predict, fail_plain)

    def PaddleOCR(self, **options):
        fail_init, fail_predict, fail_plain = self.fails
        onednn = "paddlex_config" in options
        self.built.append(options)
        if onednn and fail_init:
            raise RuntimeError("synthetic oneDNN init failure")

        def predict(input):
            if (onednn and fail_predict) or (not onednn and fail_plain):
                raise NotImplementedError("synthetic inference failure")
            return page_result()
        return SimpleNamespace(predict=predict)


class EngineTests(unittest.TestCase):
    def run_page(self, ocr, fake):
        config = lambda _name: {"SubModules": {"TextDetection": {}, "TextRecognition": {}}}
        with patch.object(ocr, "_model_complete", return_value=True), \
                patch("local_ocr.version", side_effect=lambda name: {"paddleocr": "3.7.0", "paddlepaddle": "3.3.1"}[name]), \
                patch.dict("sys.modules", {"paddleocr": fake, "paddlex.inference": SimpleNamespace(load_pipeline_config=config)}), \
                patch.dict(os.environ):
            lines = ocr._paddle_page(Image.new("RGB", (80, 40), "white"), 1)
            return lines, os.environ.get("OMP_NUM_THREADS")

    def test_default_adapts_to_the_pc(self):
        for engine in (None, ""):
            with self.subTest(engine=engine), patch.dict(os.environ), patch("local_ocr.probe_hardware", return_value=pc(4, 6000)):
                os.environ.pop("LOCAL_OCR_ENGINE", None)
                if engine is not None:
                    os.environ["LOCAL_OCR_ENGINE"] = engine
                runtime = LocalOCR().runtime
                self.assertEqual((runtime["requested"], runtime["engine"], runtime["tier"]), ("auto", "onednn", "standard"))

    def test_auto_leaves_setups_it_was_not_measured_on_as_configured(self):
        for name, hardware, env in (
            ("larger models", pc(8, 9000), {"PADDLEOCR_MODEL_PROFILE": "medium"}),
            ("handwriting profile", pc(8, 9000), {"PADDLEOCR_MODEL_PROFILE": "handwriting"}),
            ("Linux server", pc(8, 9000, windows=False), {"PADDLEOCR_MODEL_PROFILE": "mobile"}),
        ):
            with self.subTest(name=name):
                ocr = opt_in(hardware, PADDLEOCR_CPU_THREADS="3", **env)
                self.assertEqual((ocr.runtime["engine"], ocr.runtime["fallback"]), ("paddle", "unmeasured_setup"))
                self.assertEqual((ocr.cpu_threads, ocr.runtime["cpu_threads"], ocr.runtime["memory_limit_mb"]), (3, 3, None))
                fake = FakePaddleOCR()
                self.run_page(ocr, fake)
                self.assertNotIn("paddlex_config", fake.built[0])
                # An administrator can still ask for it by name.
                self.assertEqual(opt_in(hardware, LOCAL_OCR_ENGINE="onednn", **env).runtime["engine"], "onednn")

    def test_a_setup_without_a_memory_limit_never_asks_for_a_new_worker(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.png"
            Image.new("RGB", (400, 200), "white").save(path)
            ocr = opt_in(pc(8, 9000), PADDLEOCR_MODEL_PROFILE="medium")
            with patch.object(ocr, "_paddle_page", return_value=[]), patch("local_ocr.private_memory_mb", return_value=9999):
                self.assertFalse(ocr.extract(path).timings["runtime"]["recycle_worker"])

    def test_rollback_to_paddle_restores_the_original_path(self):
        with patch.dict(os.environ, {"LOCAL_OCR_ENGINE": "paddle", "PADDLEOCR_CPU_THREADS": "3"}):
            with patch("local_ocr.probe_hardware", side_effect=AssertionError("rollback must not probe")):
                ocr = LocalOCR()
        self.assertEqual(ocr.cpu_threads, 3)
        fake = FakePaddleOCR()
        self.run_page(ocr, fake)
        self.assertIsNone(ocr.runtime)
        self.assertNotIn("paddlex_config", fake.built[0])
        self.assertNotIn("runtime", local_settings(ocr))

    def test_misspelled_settings_keep_the_default_and_say_so(self):
        with patch.dict(os.environ, {"LOCAL_OCR_ENGINE": "mkldnn", "LOCAL_OCR_PROFILE": "slow"}):
            with self.assertLogs("local_ocr", "WARNING") as log:
                self.assertEqual(LocalOCR().runtime["requested"], "auto")
        self.assertEqual([name for name in ("LOCAL_OCR_ENGINE", "LOCAL_OCR_PROFILE") if name in " ".join(log.output)],
                         ["LOCAL_OCR_ENGINE", "LOCAL_OCR_PROFILE"])

    def test_valid_or_empty_settings_do_not_warn(self):
        for engine, profile in (("", ""), ("paddle", "auto"), (" Paddle ", "LOW")):
            with self.subTest(engine=engine), patch.dict(os.environ, {"LOCAL_OCR_ENGINE": engine, "LOCAL_OCR_PROFILE": profile}):
                with self.assertNoLogs("local_ocr", "WARNING"):
                    LocalOCR()

    def test_onednn_is_limited_to_the_recogniser_and_the_chosen_threads(self):
        ocr = opt_in(pc(4, 6000), PADDLEOCR_ENABLE_MKLDNN="true")
        fake = FakePaddleOCR()
        lines, omp_threads = self.run_page(ocr, fake)
        options = fake.built[0]
        modules = options["paddlex_config"]["SubModules"]
        self.assertEqual(modules["TextRecognition"]["engine_config"], {"paddle_static": {"run_mode": "mkldnn", "cpu_threads": 4}})
        self.assertNotIn("engine_config", modules["TextDetection"])
        self.assertFalse(options["enable_mkldnn"])
        self.assertEqual(options["text_recognition_model_dir"], str(ocr.rec_model))
        self.assertEqual(omp_threads, "4")
        self.assertEqual(lines[0]["text"], "SYNTHETIC")

    def test_onednn_failure_rereads_the_page_on_paddle_once(self):
        for stage in ("fail_init", "fail_predict"):
            with self.subTest(stage=stage):
                ocr, fake = opt_in(pc(4, 6000)), FakePaddleOCR(**{stage: True})
                before = canonical_digest(local_settings(ocr))
                with self.assertLogs("local_ocr", "WARNING") as log:
                    lines, _ = self.run_page(ocr, fake)
                self.assertEqual(len(log.output), 1)
                self.assertIn("LOCAL_OCR_ENGINE=paddle", log.output[0])
                self.assertNotIn("synthetic", log.output[0])  # Error text could quote a document.
                self.assertEqual(lines[0]["text"], "SYNTHETIC")
                self.assertEqual(["paddlex_config" in options for options in fake.built], [True, False])
                self.assertEqual(ocr.runtime["engine"], "paddle")
                self.assertTrue(ocr.runtime["fallback"].startswith("onednn_failed:"))
                self.assertNotEqual(canonical_digest(local_settings(ocr)), before)
                self.run_page(ocr, fake)
                self.assertEqual(len(fake.built), 2)

    def test_failure_of_both_engines_still_requires_manual_review(self):
        ocr, fake = opt_in(pc(4, 6000)), FakePaddleOCR(fail_predict=True, fail_plain=True)
        with self.assertRaisesRegex(OfflineOCRError, "inference failed"):
            self.run_page(ocr, fake)
        self.assertEqual(len(fake.built), 2)

    def test_scan_reports_runtime_and_asks_for_a_new_worker_over_the_limit(self):
        image = Image.new("RGB", (400, 200), "white")
        ImageDraw.Draw(image).rectangle((20, 20, 300, 60), fill="black")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.png"
            image.save(path)
            for used, recycle in ((900, False), (1201, True), (None, False)):
                ocr = opt_in(pc(2, 2500))
                with patch.object(ocr, "_paddle_page", return_value=[]), patch("local_ocr.private_memory_mb", return_value=used):
                    runtime = ocr.extract(path).timings["runtime"]
                self.assertEqual((runtime["private_memory_mb"], runtime["recycle_worker"]), (used, recycle))
                self.assertEqual(runtime["hardware"]["physical_cores"], 2)

    def test_volatile_memory_readings_stay_out_of_the_settings_fingerprint(self):
        first, second = opt_in(pc(4, 6000)), opt_in(pc(4, 7000))
        self.assertEqual(canonical_digest(local_settings(first)), canonical_digest(local_settings(second)))
        self.assertEqual(local_settings(first)["runtime"]["tier"], "standard")
        # Little free memory picks other settings, so that scan must have its own fingerprint.
        self.assertNotEqual(canonical_digest(local_settings(opt_in(pc(4, 3000)))), canonical_digest(local_settings(first)))


class TierTests(unittest.TestCase):
    def choose(self, hardware, requested="auto", profile="auto", threads=8, crashed=False):
        chosen = select_runtime(requested, profile, hardware, threads, crashed)
        return chosen["tier"], chosen["engine"], chosen["cpu_threads"], chosen["fallback"]

    def test_simulated_office_pcs(self):
        for name, hardware, expected in (
            ("2 cores, 4 GB, little free", pc(2, 1200), ("low", "paddle", 2, "low_memory")),
            ("free memory just under the measured peak", pc(4, 1799), ("low", "paddle", 2, "low_memory")),
            ("free memory just enough", pc(4, 1800), ("low", "onednn", 2, None)),
            ("2 cores, enough free", pc(2, 2500), ("low", "onednn", 2, None)),
            ("4 cores, 4 GB", pc(4, 2500), ("low", "onednn", 2, None)),
            ("4 cores without AVX2", pc(4, 6000, avx2=False), ("low", "onednn", 2, None)),
            ("4 cores, 8 GB", pc(4, 5000), ("standard", "onednn", 4, None)),
            ("6 cores, 16 GB", pc(6, 9000), ("standard", "onednn", 6, None)),
            ("16 core LAN host", pc(16, 24000), ("strong", "onednn", 8, None)),
            ("single core", pc(1, 2500), ("low", "onednn", 1, None)),
            ("nothing readable", pc(None, None, None), ("low", "paddle", 2, "memory_unknown")),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.choose(hardware), expected)

    def test_administrator_overrides(self):
        self.assertEqual(self.choose(pc(8, 9000), profile="low"), ("low", "onednn", 2, None))
        self.assertEqual(self.choose(pc(2, 2500), profile="strong"), ("strong", "onednn", 2, None))
        self.assertEqual(self.choose(pc(8, 9000), threads=3), ("strong", "onednn", 3, None))
        self.assertEqual(self.choose(pc(2, 900), requested="onednn"), ("low", "onednn", 2, None))

    def test_a_crashed_worker_never_returns_to_onednn(self):
        for requested in ("auto", "onednn"):
            self.assertEqual(self.choose(pc(8, 9000), requested=requested, crashed=True), ("strong", "paddle", 8, "worker_crash"))

    def test_probe_survives_missing_measurements(self):
        with patch.dict("sys.modules", {"psutil": None}):
            hardware = probe_hardware()
        self.assertIsNone(hardware["physical_cores"])
        self.assertIsNone(hardware["available_mb"])


def runtime_worker(connection):
    """Fake OCR worker. 'fat' reports it is over its memory limit; 'crash' dies like a native fault."""
    try:
        while True:
            request = connection.recv()
            if request[0] == "crash":
                os._exit(3)
            connection.send((True, {"worker_pid": os.getpid(), "request": request, "diagnostics": {
                "ocr_timings": {"runtime": {"recycle_worker": request[0] == "fat"}}}}))
    except (EOFError, BrokenPipeError, OSError):
        pass


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.worker = ExtractionWorker(timeout_seconds=20, target=runtime_worker)
        self.addCleanup(self.worker.close)

    def test_worker_over_its_memory_limit_is_replaced_between_scans(self):
        first, second = self.worker.extract("ok"), self.worker.extract("fat")
        self.assertEqual(first["worker_pid"], second["worker_pid"])
        self.assertIsNone(self.worker._process)
        self.assertNotEqual(self.worker.extract("ok")["worker_pid"], second["worker_pid"])

    def test_native_crash_fails_fast_and_later_scans_avoid_onednn(self):
        self.assertEqual(len(self.worker.extract("ok")["request"]), 2)
        started = time.monotonic()
        with self.assertRaises(ExtractionWorkerError), self.assertLogs("extraction_runtime", "WARNING") as log:
            self.worker.extract("crash")
        self.assertIn("LOCAL_OCR_ENGINE=paddle", log.output[0])
        self.assertEqual(len(log.output), 1)
        self.assertLess(time.monotonic() - started, 5)
        for target in ("full", "paper_intake"):
            self.assertEqual(self.worker.extract("ok", "offline", target=target)["request"], ("ok", "offline", target, True))


if __name__ == "__main__":
    unittest.main()
