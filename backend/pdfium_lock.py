"""One lock for every PDFium call made by the API process.

PDFium is not thread-safe, even for separate documents, and the API opens PDFs
from several worker threads. Hold this lock from opening a document until its
pages, bitmaps and the document itself are closed. The scan worker is a separate
process with its own copy of PDFium, so it does not need the lock.
"""

import threading

PDFIUM_LOCK = threading.Lock()
