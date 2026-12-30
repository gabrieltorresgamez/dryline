"""Gives freed memory back to the system (QR26)."""

import ctypes
import threading
import time


def give_back() -> None:
    """Every second, from now on. The C library would keep it for each thread, in total about 200 MB
    with many riders. Its own settings for this make searches slower (QR2).
    """
    trim = getattr(ctypes.CDLL(None), "malloc_trim", None)  # Only on Linux with glibc

    def run() -> None:
        while trim:
            time.sleep(1)
            trim(0)

    threading.Thread(target=run, name="memory", daemon=True).start()
