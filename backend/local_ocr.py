"""Local-only image/PDF OCR using PaddleOCR 3.x and PP-OCRv6.

All model paths are checked before PaddleOCR construction to prevent its implicit
download behavior. This module never calls a network service or production DB.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
import logging
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from ocr_hardware import ADAPTIVE_ENGINES, TIERS, private_memory_mb, probe_hardware, select_runtime

logger = logging.getLogger(__name__)


class OfflineOCRError(RuntimeError):
    """A document cannot be read or local PaddleOCR failed."""


@dataclass
class OCRDocument:
    raw_text: str
    layout: list[dict]
    engine: str | None
    page_count: int
    warnings: list[str]
    timings: dict = field(default_factory=dict)
    refinements: list[dict] = field(default_factory=list)


def _model_dir(name: str, default: Path) -> Path:
    return Path(os.getenv(name, str(default))).expanduser()


def _positive_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _positive_env_alias(primary: str, legacy: str, default: int) -> int:
    """Read the current setting first, then a legacy JurisGuard setting."""
    if os.getenv(primary) is not None:
        return _positive_env(primary, default)
    return _positive_env(legacy, default)


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _choice_env(name: str, default: str, allowed: set[str]) -> str:
    value = os.getenv(name, default).strip().lower() or default
    if value in allowed:
        return value
    logger.warning("%s=%r is ignored, using %s. Use one of: %s.", name, value, default, ", ".join(sorted(allowed)))
    return default


def intake_refinement_regions(entries, width, height):
    """Locate both sections from printed evidence, never page percentages."""
    import re
    from paper_intake import APPLICANT, REPRESENTATIVE, HEADINGS, END
    starts = {key: next((e for e in entries if re.search(pattern, e['text'], re.I)), None)
              for key, pattern in HEADINGS.items()}
    end = next((e for e in entries if re.search(END, e['text'], re.I)), None)
    regions = []
    for section, finish in ((APPLICANT, starts[REPRESENTATIVE]), (REPRESENTATIVE, end)):
        start = starts[section]
        if not start or not finish or start['page'] != finish['page']:
            continue
        top, bottom = start['bbox'][3], finish['bbox'][1]
        if not 0 <= top < bottom <= height:
            continue
        block = [e for e in entries if e['page'] == start['page'] and top <= (e['bbox'][1]+e['bbox'][3])/2 < bottom]
        # These printed labels identify the right column on both Tagalog and English PAO forms.
        anchor_pattern = (
            r'^\s*(?:Naabot\b|Educational\s+Attainment\b|Language\s*/\s*D[il]alect\b|Address\s+of\s+Spouse\b)'
            if section == APPLICANT
            else r'^\s*Contact\s+N[o0]\.?'
        )
        anchors = [e for e in block if re.search(anchor_pattern, e['text'], re.I)]
        if not block or not anchors:
            continue
        left = max(0, min(e['bbox'][0] for e in block)-12)
        right = min(width, max(e['bbox'][2] for e in block)+40)
        split = min(e['bbox'][0] for e in anchors)-12
        if not left < split < right:
            continue
        for x1, x2 in ((left, split), (split, right)):
            regions.append((section, (x1, top, x2, bottom)))
    return regions


class LocalOCR:
    def __init__(self) -> None:
        cache = Path.home() / ".paddlex" / "official_models"
        self.model_profile = os.getenv("PADDLEOCR_MODEL_PROFILE", "mobile").strip().lower()
        if self.model_profile in {"medium", "handwriting"}:
            self.det_model_name = "PP-OCRv6_medium_det"
            self.rec_model_name = "PP-OCRv6_medium_rec"
        else:
            self.model_profile = "mobile"
            self.det_model_name = "PP-OCRv5_mobile_det"
            self.rec_model_name = "en_PP-OCRv5_mobile_rec"
        self.det_model = _model_dir("PADDLEOCR_DET_MODEL_DIR", cache / self.det_model_name)
        self.rec_model = _model_dir("PADDLEOCR_REC_MODEL_DIR", cache / self.rec_model_name)
        self.max_pages = _positive_env("LOCAL_OCR_MAX_PAGES", 8)
        self.max_pixels = _positive_env("LOCAL_OCR_MAX_PIXELS", 40000000)
        # A full-size PAO page has small handwritten entries. The optional
        # handwriting profile retains more pixels for detection and recognition.
        # It is deliberately not the interactive default: CPU inference is slow.
        image_limit = 3200 if self.model_profile == "handwriting" else 2500
        detection_limit = 1920 if self.model_profile == "handwriting" else 1280
        self.max_dimension = max(400, _positive_env_alias("LOCAL_OCR_MAX_DIMENSION", "PADDLEOCR_MAX_DIMENSION", image_limit))
        # PP-OCRv6 defaults to limit_type=min, so a full form otherwise reaches
        # the CPU detector at ~2500px. Limit detection only; recognition crops
        # still use the larger working image and coordinates remain in its space.
        self.det_limit = max(640, min(3200, _positive_env_alias("LOCAL_OCR_DET_MAX_DIMENSION", "PADDLEOCR_DET_LIMIT_SIDE_LEN", detection_limit)))
        self.cpu_threads = max(1, min(8, _positive_env("PADDLEOCR_CPU_THREADS", 4)))
        self.recognition_batch_size = max(1, min(32, _positive_env("PADDLEOCR_RECOGNITION_BATCH_SIZE", 8)))
        self.enable_mkldnn = _bool_env("PADDLEOCR_ENABLE_MKLDNN", False)
        # LOCAL_OCR_ENGINE=paddle leaves this None: the original path, exactly as configured above.
        self.runtime: dict | None = None
        requested = _choice_env("LOCAL_OCR_ENGINE", "auto", {"paddle", *ADAPTIVE_ENGINES})
        profile = _choice_env("LOCAL_OCR_PROFILE", "auto", {"auto", *TIERS})
        if requested != "paddle":
            self.hardware = probe_hardware()
            self.runtime = select_runtime(
                requested, profile, self.hardware,
                _positive_env("PADDLEOCR_CPU_THREADS", 8), _bool_env("LOCAL_OCR_WORKER_CRASHED"),
                mobile_models=self.model_profile == "mobile",
            )
            self.cpu_threads = self.runtime["cpu_threads"] = self.runtime["cpu_threads"] or self.cpu_threads
        self._paddle = None
        self._character_recognizer = None
        self._paddle_failure: str | None = None

    def _uses_onednn(self) -> bool:
        return bool(self.runtime) and self.runtime["engine"] == "onednn"

    def _abandon_onednn(self, exc: Exception) -> bool:
        """oneDNN only adds speed. Leave it for good once; the caller then retries on Paddle."""
        if not self._uses_onednn():
            return False
        self.runtime.update(engine="paddle", fallback=f"onednn_failed:{type(exc).__name__}")
        # The error text stays out: it may quote the document.
        logger.warning("oneDNN text recognition failed (%s). This worker now uses the slower original engine. "
                       "If this repeats, set LOCAL_OCR_ENGINE=paddle.", type(exc).__name__)
        self._paddle = self._character_recognizer = None
        return True

    def _recognize_sex_crop(self, crop: Image.Image) -> tuple[str, float] | None:
        """Read an isolated handwritten character without text detection."""
        try:
            if self._character_recognizer is None:
                if not self._model_complete(self.rec_model):
                    return None
                from paddleocr import TextRecognition

                self._character_recognizer = TextRecognition(
                    model_name=self.rec_model_name, model_dir=str(self.rec_model),
                    device="cpu", enable_mkldnn=self._uses_onednn() or self.enable_mkldnn, cpu_threads=self.cpu_threads,
                )
            enlarged = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.LANCZOS)
            readings = [
                self._character_recognizer.predict(np.asarray(image))[0].json["res"]
                for image in (crop, enlarged)
            ]
            answers = [reading["rec_text"].strip() for reading in readings]
            score = min(float(reading["rec_score"]) for reading in readings)
            if answers[0] in {"M", "m", "F", "f"} and answers[0].casefold() == answers[1].casefold() and score >= .85:
                return answers[0], score
            return None
        except Exception as exc:
            if self._abandon_onednn(exc):
                return self._recognize_sex_crop(crop)
            raise OfflineOCRError("Focused Sex field recognition failed") from exc

    def _recover_sex_fields(self, image, entries, refinements, regions):
        import re
        import cv2
        from paper_intake import label_pattern
        from paper_intake_layout import positioned_candidates

        if not regions:
            return []
        mapped = positioned_candidates("\n".join(entry["text"] for entry in entries), entries, refinements,
                                       fallback_sections=set())
        if mapped is None:
            return []
        values, states, _ = mapped
        recovered = []
        for section, (left, top, right, bottom) in regions:
            path = f"{section}.sex"
            if values[section]["sex"] or states[path] != "unverified_empty":
                continue
            block = [e for e in entries if left <= e["bbox"][0] < right and top <= sum(e["bbox"][1::2])/2 < bottom]
            sex = [e for e in block if re.fullmatch(r"Sex\s*[:.]?", e["text"], re.I)]
            civil = [e for e in block if re.fullmatch(label_pattern("Civil Status") + r"\s*[:.]?", e["text"], re.I)]
            if len(sex) != 1 or len(civil) != 1:
                continue
            a, b = sex[0]["bbox"], civil[0]["bbox"]
            height = a[3] - a[1]
            x1, x2 = a[2]+1, b[0]-2
            if height < 8 or not height <= x2-x1 <= height*6 or abs(sum(a[1::2])-sum(b[1::2])) > height:
                continue
            y1, y2 = max(top, min(a[1], b[1])-round(height*.4)), min(bottom, max(a[3], b[3]))
            crop = image.crop((x1,y1,x2,y2))
            gray = np.asarray(crop.convert("L"))
            ink = (gray < np.percentile(gray, 75)-45).astype("uint8")
            ink[ink.mean(axis=1) >= .5] = 0  # Ignore the printed horizontal rule.
            components = cv2.connectedComponentsWithStats(ink)[2][1:]
            strokes = [(x,y,w,h) for x,y,w,h,area in components
                       if x > 0 and x+w < crop.width and w >= height*.15 and h >= height*.35 and area >= height]
            if len(strokes) != 1:
                continue
            reading = self._recognize_sex_crop(crop)
            if reading:
                text, score = reading
                x, y, w, h = map(int, strokes[0])
                recovered.append({"page": sex[0]["page"], "text": text, "engine_score": score,
                                  "bbox": [x1+x, y1+y, x1+x+w, y1+y+h], "sex_field": section})
        return recovered

    @staticmethod
    def _model_complete(path: Path) -> bool:
        return all((path / name).is_file() for name in ("inference.json", "inference.pdiparams", "inference.yml"))

    def _paddle_engine(self):
        if self._paddle_failure:
            raise OfflineOCRError(self._paddle_failure)
        if self._paddle is not None:
            return self._paddle
        if not all(self._model_complete(path) for path in (self.det_model, self.rec_model)):
            raise OfflineOCRError("PaddleOCR local model files are missing; download is disabled.")
        try:
            paddleocr_version = version("paddleocr")
            paddle_version = version("paddlepaddle")
            if not paddleocr_version.startswith("3.") or not paddle_version.startswith("3."):
                raise OfflineOCRError("PaddleOCR 3.x and PaddlePaddle 3.x are required for PP-OCRv6.")
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
            onednn = self._uses_onednn()
            if onednn:
                # Paddle's cpu_threads does not bound oneDNN. OpenMP does, and
                # reads this once, when Paddle is first imported.
                os.environ["OMP_NUM_THREADS"] = str(self.cpu_threads)
            import paddleocr

            if not str(paddleocr.__version__).startswith("3."):
                raise OfflineOCRError("PaddleOCR version is not supported by this local model adapter.")
            engine_options = {"enable_mkldnn": self.enable_mkldnn}
            if onednn:
                from paddlex.inference import load_pipeline_config

                pipeline = load_pipeline_config("OCR")
                pipeline["SubModules"]["TextRecognition"]["engine_config"] = {
                    "paddle_static": {"run_mode": "mkldnn", "cpu_threads": self.cpu_threads},
                }
                engine_options = {"enable_mkldnn": False, "paddlex_config": pipeline}
            self._paddle = paddleocr.PaddleOCR(
                text_detection_model_name=self.det_model_name,
                text_detection_model_dir=str(self.det_model),
                text_recognition_model_name=self.rec_model_name,
                text_recognition_model_dir=str(self.rec_model),
                text_recognition_batch_size=self.recognition_batch_size,
                text_det_limit_side_len=self.det_limit,
                text_det_limit_type="max",
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=False,
                device="cpu",
                cpu_threads=self.cpu_threads,
                **engine_options,
            )
            return self._paddle
        except OfflineOCRError:
            raise
        except PackageNotFoundError as exc:
            raise OfflineOCRError("PaddleOCR or PaddlePaddle is not installed locally.") from exc
        except Exception as exc:
            if self._abandon_onednn(exc):
                return self._paddle_engine()
            raise OfflineOCRError(f"PaddleOCR initialization failed: {type(exc).__name__}.") from exc

    @staticmethod
    def _paddle_lines(result: object, page: int) -> list[dict]:
        entries: list[dict] = []
        if not isinstance(result, list) or len(result) != 1:
            raise OfflineOCRError("PaddleOCR returned an unexpected page result.")
        payload = getattr(result[0], "json", None)
        if not isinstance(payload, dict):
            raise OfflineOCRError("PaddleOCR returned an unexpected result format.")
        data = payload.get("res", payload)
        if not isinstance(data, dict):
            raise OfflineOCRError("PaddleOCR returned an unexpected result format.")
        texts, scores, boxes = (data.get(name) for name in ("rec_texts", "rec_scores", "rec_boxes"))
        if not all(isinstance(items, list) for items in (texts, scores, boxes)) or len(texts) != len(scores) or len(texts) != len(boxes):
            raise OfflineOCRError("PaddleOCR returned mismatched text and layout data.")
        for recognized_text, score, box in zip(texts, scores, boxes):
            if not str(recognized_text).strip():
                continue
            try:
                if len(box) != 4:
                    raise ValueError("invalid box")
                entries.append({
                    "page": page,
                    "text": str(recognized_text).strip(),
                    "bbox": [int(value) for value in box],
                    "engine_score": float(score),
                })
            except (TypeError, ValueError):
                raise OfflineOCRError("PaddleOCR returned invalid text or layout data.") from None
        # Paddle boxes on the same printed row often differ by several vertical
        # pixels. A plain y/x sort then places right-column values before their
        # left-column labels. Cluster by row first and sort each row left-to-right.
        if not entries:
            return entries
        typical_height = median(max(1, item["bbox"][3] - item["bbox"][1]) for item in entries)
        tolerance = max(5.0, typical_height * .55)
        rows: list[dict] = []
        for entry in sorted(entries, key=lambda item: ((item["bbox"][1] + item["bbox"][3]) / 2, item["bbox"][0])):
            center = (entry["bbox"][1] + entry["bbox"][3]) / 2
            matching = min(rows, key=lambda row: abs(row["center"] - center), default=None)
            if matching is None or abs(matching["center"] - center) > tolerance:
                rows.append({"center": center, "items": [entry]})
            else:
                matching["items"].append(entry)
                matching["center"] = sum((item["bbox"][1] + item["bbox"][3]) / 2 for item in matching["items"]) / len(matching["items"])
        ordered: list[dict] = []
        for row in sorted(rows, key=lambda item: item["center"]):
            ordered.extend(sorted(row["items"], key=lambda item: item["bbox"][0]))
        return ordered

    def _paddle_page(self, image: Image.Image, page: int) -> list[dict]:
        engine = self._paddle_engine()
        try:
            results = engine.predict(input=np.asarray(image.convert("RGB")))
            return self._paddle_lines(list(results), page)
        except OfflineOCRError:
            raise
        except Exception as exc:
            if self._abandon_onednn(exc):
                return self._paddle_page(image, page)
            self._paddle_failure = f"PaddleOCR inference failed: {type(exc).__name__}."
            raise OfflineOCRError(self._paddle_failure) from exc

    def _pages(self, path: Path):
        if not path.is_file():
            raise OfflineOCRError("Document file does not exist.")
        if path.suffix.lower() == ".pdf":
            try:
                import pypdfium2 as pdfium

                pdf = pdfium.PdfDocument(str(path))
                try:
                    count = len(pdf)
                    if not count or count > self.max_pages:
                        raise OfflineOCRError(f"PDF must contain 1 to {self.max_pages} pages.")
                    for index in range(count):
                        page = pdf[index]
                        try:
                            width, height = page.get_size()
                            if width * height * 4 > self.max_pixels:
                                raise OfflineOCRError("Rendered PDF page exceeds the pixel limit.")
                            bitmap = page.render(scale=2)
                            try:
                                image = bitmap.to_pil().convert("RGB")
                            finally:
                                bitmap.close()
                        finally:
                            page.close()
                        if image.width * image.height > self.max_pixels:
                            raise OfflineOCRError("Rendered PDF page exceeds the pixel limit.")
                        yield index + 1, image
                finally:
                    pdf.close()
            except ImportError as exc:
                raise OfflineOCRError("Local PDF renderer pypdfium2 is not installed.") from exc
            except OfflineOCRError:
                raise
            except Exception as exc:
                raise OfflineOCRError("PDF is corrupt or cannot be rendered locally.") from exc
        else:
            try:
                with Image.open(path) as source:
                    if source.width * source.height > self.max_pixels:
                        raise OfflineOCRError("Image exceeds the pixel limit.")
                    image = ImageOps.exif_transpose(source)
                    if image.width * image.height > self.max_pixels:
                        raise OfflineOCRError("Image exceeds the pixel limit.")
                    yield 1, image.convert("RGB")
            except OfflineOCRError:
                raise
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
                raise OfflineOCRError("Image is corrupt or unsupported.") from exc

    def extract(self, file_path: str | Path, target: str = "full") -> OCRDocument:
        started = time.perf_counter()
        path = Path(file_path)
        target = target.strip().lower()
        if target not in {"full", "client"}:
            raise OfflineOCRError("Unsupported OCR extraction target.")
        layout: list[dict] = []
        warnings: list[str] = []
        paddle_attempted = False
        page_count = 0
        page_timings = []
        refinements = []
        for page_number, original in self._pages(path):
            page_count += 1
            source_width, source_height = original.size
            offset_x = offset_y = 0
            region_name = "full_page"
            if target == "client" and source_height > source_width:
                top = round(source_height * .29)
                bottom = round(source_height * .45)
                if bottom > top:
                    original = original.crop((0, top, source_width, bottom))
                    offset_y = top
                    region_name = "applicant_block"
            working = original
            if max(working.size) > self.max_dimension:
                scale = self.max_dimension / max(working.size)
                working = working.resize((max(1, round(working.width * scale)), max(1, round(working.height * scale))), Image.Resampling.LANCZOS)
            gray = np.asarray(working.convert("L"))
            contrast = float(gray.std()) if gray.size else 0.0
            if math.isnan(contrast) or contrast < 2.0:
                warnings.append(f"Page {page_number}: image appears blank or unreadable.")
                continue
            if contrast < 12.0:
                warnings.append(f"Page {page_number}: low contrast; local autocontrast applied.")
                working = ImageOps.autocontrast(working)
            elif _bool_env("LOCAL_OCR_NORMALIZE_SHADOWS", True):
                from paper_capture import normalize_illumination
                working, shadow_normalized = normalize_illumination(working)
                if shadow_normalized:
                    warnings.append(f"Page {page_number}: uneven lighting normalized locally before OCR.")
            paddle_attempted = True
            page_started = time.perf_counter()
            entries = self._paddle_page(working, page_number)
            from paper_capture import detect_pao_form_page
            page_role = detect_pao_form_page("\n".join(item["text"] for item in entries))
            page_timings.append({"page": page_number, "seconds": round(time.perf_counter() - page_started, 3),
                                 "source_size": [source_width, source_height], "recognition_size": list(working.size),
                                 "page_role": page_role})
            if not entries:
                warnings.append(f"Page {page_number}: OCR found no readable text.")
            scale_x = original.width / working.width
            scale_y = original.height / working.height
            for entry in entries:
                x1, y1, x2, y2 = entry["bbox"]
                entry["bbox"] = [
                    round(x1 * scale_x + offset_x), round(y1 * scale_y + offset_y),
                    round(x2 * scale_x + offset_x), round(y2 * scale_y + offset_y),
                ]
                entry["region"] = region_name
                entry["line"] = len(layout) + 1
                layout.append(entry)
            # Re-read both bounded sections. Keep the first pass
            # immutable and expose the additional candidates separately.
            if target == "full" and _bool_env("LOCAL_OCR_REFINE_INTAKE", True):
                regions = intake_refinement_regions(entries, original.width, original.height)
                refinement_started = time.perf_counter()
                page_refinement_start = len(refinements)
                for section, (x1, top, x2, bottom) in regions:
                    if x2 <= x1 or bottom <= top:
                        continue
                    # Percentile clipping can erase faint pen strokes or
                    # small checkbox marks. Re-read original RGB pixels.
                    crop = original.crop((x1, top, x2, bottom))
                    factor = min(2.0, self.max_dimension / max(crop.size))
                    crop = crop.resize((max(1, round(crop.width*factor)), max(1, round(crop.height*factor))), Image.Resampling.LANCZOS)
                    if _bool_env("LOCAL_OCR_SUPPRESS_RULES", True):
                        from paper_capture import suppress_horizontal_rules
                        crop = suppress_horizontal_rules(crop)
                    previous_failure = self._paddle_failure
                    try:
                        refined = self._paddle_page(crop, page_number)
                    except OfflineOCRError:
                        self._paddle_failure = previous_failure
                        warnings.append(f"Page {page_number}: intake refinement failed; first-pass OCR preserved.")
                        break
                    for item in refined:
                        item["bbox"] = [round(item["bbox"][i]/factor + (x1 if i%2 == 0 else top)) for i in range(4)]
                        item["region"] = f"{section.split('_', 1)[0]}_refinement"
                    refinements.extend(refined)
                if regions:
                    try:
                        refinements.extend(self._recover_sex_fields(original, entries, refinements[page_refinement_start:], regions))
                    except OfflineOCRError:
                        warnings.append(f"Page {page_number}: focused Sex field recognition unavailable; compare with the scan.")
                    page_timings[-1]['refinement_seconds'] = round(time.perf_counter()-refinement_started, 3)
                    page_timings[-1]['refinement_regions'] = len(regions)
            if target == "client":
                break
        engine = "paddleocr" if paddle_attempted else None
        raw_text = "\n".join(item["text"] for item in layout)
        box_layout = [{key: value for key, value in item.items() if key != "text"} for item in layout]
        timings = {
            "total_seconds": round(time.perf_counter() - started, 3),
            "pages": page_timings, "detection_max_dimension": self.det_limit,
            "model_profile": self.model_profile, "target": target,
        }
        if self.runtime:
            used, limit = private_memory_mb(), self.runtime["memory_limit_mb"]
            timings["runtime"] = {
                **self.runtime, "hardware": self.hardware, "private_memory_mb": used,
                "recycle_worker": bool(used and limit and used > limit),
            }
        return OCRDocument(raw_text, box_layout, engine, page_count, warnings, timings, refinements)
