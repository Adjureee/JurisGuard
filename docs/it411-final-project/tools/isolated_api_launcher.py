"""Start the isolated, loopback-only JurisGuard API used by the IT411 system tests.

Usage (from the repository root, with the isolated-database environment set):
    backend\\venv\\Scripts\\python.exe docs\\it411-final-project\\tools\\isolated_api_launcher.py

It runs tests/loopback_only_api.py unchanged, with two compatibility fixes that
were needed during testing (see Part II, "Integration problems"):

1. The harness requires DATABASE_URL to start with ``postgresql://``. SQLAlchemy
   2.1 maps that prefix to psycopg v3, but backend/requirements.txt installs
   psycopg2-binary. The driver prefix is rewritten to ``postgresql+psycopg2://``
   inside create_engine only.
2. The OCR extraction worker is started with multiprocessing "spawn", which
   re-imports the parent's main module in the child process. The harness has no
   ``if __name__ == "__main__"`` guard, so as the main module it makes the child
   start a second API server and the worker dies (HTTP 503, "The extraction worker
   stopped"). This launcher is the guarded main module and runs the harness under
   a different module name.
"""
import runpy
import sys
from pathlib import Path

import sqlalchemy

_original_create_engine = sqlalchemy.create_engine


def _create_engine(url, *args, **kwargs):
    if isinstance(url, str) and url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return _original_create_engine(url, *args, **kwargs)


sqlalchemy.create_engine = _create_engine

if __name__ == "__main__":
    repo_root = Path(__file__).resolve().parents[3]
    harness = repo_root / "tests" / "loopback_only_api.py"
    sys.argv = [str(harness)]
    # A run_name other than "__main__" keeps this launcher as the main module, so
    # the spawned OCR worker re-imports this guarded file, not the harness.
    runpy.run_path(str(harness), run_name="loopback_only_api")
