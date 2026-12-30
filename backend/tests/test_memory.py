import ctypes
import subprocess
import sys

import pytest

# Many small pieces, of which every hundredth stays, so that the C library keeps the others too.
USES_AND_FREES = """
import time
from dryline.memory import give_back

def held():
    with open("/proc/self/status") as status:
        return next(int(line.split()[1]) for line in status if line.startswith("RssAnon"))

give_back()
pieces = [bytes(2000) for _ in range(50_000)]
kept = pieces[::100]
del pieces
before = held()
for _ in range(50):
    time.sleep(0.1)
    if held() < before - 50_000:
        break
print(before - held())
"""


@pytest.mark.skipif(not hasattr(ctypes.CDLL(None), "malloc_trim"), reason="another C library")
def test_qr26_freed_memory_goes_back_to_the_system() -> None:
    ended = subprocess.run(
        [sys.executable, "-c", USES_AND_FREES], capture_output=True, text=True, check=True
    )
    assert int(ended.stdout) > 50_000  # Kilobytes of 100,000
