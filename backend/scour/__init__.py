import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def fake_mode():
    return os.getenv("SCOUR_FAKE_SOURCES") == "1"
