"""Fit local OCR speed settings to the PC it runs on (LOCAL_OCR_ENGINE=paddle turns this off).

oneDNN accelerates the text recogniser only; the detector fails on it with the
supported PaddlePaddle version. Both engines read the same model files, so a tier
changes speed and memory use, never the model, image size or field rules.
"""
from __future__ import annotations

import os

ADAPTIVE_ENGINES = {"onednn", "auto"}
# tier: (most recogniser threads, private MB after which the worker is replaced between scans)
TIERS = {"low": (2, 1200), "standard": (8, 1600), "strong": (8, 1600)}
STANDARD_AVAILABLE_MB = 4096
# Below this much free memory, auto keeps the slower engine that needs less of it.
# Running out inside oneDNN kills the worker, so stay above the highest peaks measured:
# 1,596 MB over 13 real scans and 1,630 MB over dense multi-page documents.
ONEDNN_AVAILABLE_MB = 1800


def probe_hardware() -> dict:
    """Measure this PC. A value that cannot be read stays None and never raises the tier."""
    cores = available = None
    try:
        import psutil

        cores = psutil.cpu_count(logical=False)
        allowed = len(psutil.Process().cpu_affinity())
        cores = min(cores, allowed) if cores else None
        available = psutil.virtual_memory().available // 2**20
    except Exception:  # Missing psutil or a restricted system: stay on the low tier.
        pass
    try:
        from numpy.core._multiarray_umath import __cpu_features__

        avx2 = bool(__cpu_features__.get("AVX2"))
    except Exception:
        avx2 = None
    return {"physical_cores": cores, "available_mb": available, "avx2": avx2, "windows": os.name == "nt"}


def select_runtime(requested: str, profile: str, hardware: dict, thread_limit: int, crashed: bool = False,
                   mobile_models: bool = True) -> dict:
    """Pure tier decision. `profile` and `thread_limit` are the administrator's overrides."""
    if requested == "auto" and not (hardware["windows"] and mobile_models):
        # Speed, memory and identical output were only measured on Windows with the
        # mobile models. Elsewhere keep Paddle, its thread setting and its worker.
        return {"requested": requested, "engine": "paddle", "tier": None, "cpu_threads": None,
                "memory_limit_mb": None, "fallback": "unmeasured_setup"}
    cores, available = hardware["physical_cores"], hardware["available_mb"]
    if profile in TIERS:
        tier = profile
    elif not cores or cores < 4 or not hardware["avx2"] or not available or available < STANDARD_AVAILABLE_MB:
        tier = "low"
    else:
        tier = "strong" if cores >= 8 else "standard"
    threads, memory_limit = TIERS[tier]
    fallback = None
    if crashed:
        fallback = "worker_crash"
    elif requested == "auto" and available is None:
        fallback = "memory_unknown"
    elif requested == "auto" and available < ONEDNN_AVAILABLE_MB:
        fallback = "low_memory"
    return {
        "requested": requested, "engine": "paddle" if fallback else "onednn", "tier": tier,
        "cpu_threads": max(1, min(threads, cores or threads, thread_limit)),
        "memory_limit_mb": memory_limit, "fallback": fallback,
    }


def private_memory_mb() -> int | None:
    try:
        import psutil

        info = psutil.Process().memory_info()
        return getattr(info, "private", info.rss) // 2**20
    except Exception:
        return None
