import json
import subprocess
import sys
from dataclasses import dataclass

import pytest

PROBE_TIMEOUT_S = 40
ENTRY_MODULES = (
    "pulse_frame.vision",
    "pulse_frame.vision.errors",
    "pulse_frame.vision.model",
    "pulse_frame.vision.motion",
    "pulse_frame.vision.regions",
    "pulse_frame.vision.landmarks",
    "pulse_frame.stream.app",
    "pulse_frame.stream.__main__",
)
LANDMARKER_NAMES = (
    "FaceLandmarker",
    "FaceLandmarkerOptions",
    "FaceLandmarkerResult",
    "RunningMode",
)
ABSENT = "absent"
NONE = "none"

PROBE = """
import ctypes.util
import importlib
import json
import sys

calls = []
real_find_library = ctypes.util.find_library


def spy(name):
    calls.append(name)
    return real_find_library(name)


ctypes.util.find_library = spy

for module in sys.argv[1].split(","):
    importlib.import_module(module)

import mediapipe
from mediapipe.tasks.python import vision

if "sounddevice" not in sys.modules:
    sounddevice = "absent"
elif sys.modules["sounddevice"] is None:
    sounddevice = "none"
else:
    sounddevice = "loaded"

print(json.dumps({
    "find_library_calls": calls,
    "sounddevice": sounddevice,
    "mediapipe_loaded": sys.modules.get("mediapipe") is mediapipe,
    "landmarker_names": [
        name for name in sys.argv[2].split(",") if hasattr(vision, name)
    ],
}))
"""


@dataclass(frozen=True)
class ImportRecord:
    find_library_calls: list[str]
    sounddevice: str
    mediapipe_loaded: bool
    landmarker_names: list[str]


@pytest.fixture(scope="module")
def entry_imports() -> ImportRecord:
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            PROBE,
            ",".join(ENTRY_MODULES),
            ",".join(LANDMARKER_NAMES),
        ],
        capture_output=True,
        text=True,
        timeout=PROBE_TIMEOUT_S,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return ImportRecord(**json.loads(done.stdout.strip().splitlines()[-1]))


def test_backend_entry_imports_never_load_the_sounddevice_audio_library(
    entry_imports: ImportRecord,
) -> None:
    assert entry_imports.sounddevice in {ABSENT, NONE}, entry_imports


def test_backend_entry_imports_never_search_for_a_native_library(
    entry_imports: ImportRecord,
) -> None:
    assert entry_imports.find_library_calls == [], entry_imports


def test_mediapipe_and_the_face_landmarker_classes_still_import(
    entry_imports: ImportRecord,
) -> None:
    assert entry_imports.mediapipe_loaded
    assert entry_imports.landmarker_names == list(LANDMARKER_NAMES)
