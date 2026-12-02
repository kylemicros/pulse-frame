# Test fixtures

## astronaut.jpg

- Source: `https://raw.githubusercontent.com/scikit-image/scikit-image/v0.25.2/skimage/data/astronaut.png`
- Subject: Eileen Collins, NASA astronaut. Photograph by NASA.
- License: public domain, as stated in scikit-image's data documentation (`skimage.data.astronaut`).
- Changes: downscaled from 512 x 512 to 256 x 256 pixels with OpenCV (area interpolation) and saved as JPEG at quality 90 (22,877 bytes).

## pulse_goldens.json and pulse_goldens_*.json

- Source: synthetic only. `backend/tests/pulse_goldens.py` made them from the backend's live pulse path at product commit `007314a`: the frame processor's joining rules, the motion gate, resampling, POS, the band-pass, the rate estimate and its gates, and the tracker, read at the stream's once a second reading cadence. The inputs come from the seeded builders in `backend/tests/signal/synthetic.py` and seeded generators in the generator itself, drawn as small generated frames; no recorded, personal or downloaded data.
- Layout: `pulse_goldens.json` is the index (constants, filter, faults, motion and the list of parts); the stages, the two gate cases, and each tracker case's frames (330 per file) and updates are separate files, each under 100,000 bytes and written one row per line.
- Purpose: golden vectors shared by the backend pin tests and the browser specs, so a change to either side's pulse maths fails its tests.
- Regenerate: from `backend/`, `uv run --locked python -m tests.pulse_goldens`. The output is byte identical between runs on the same machine.
- License: the project's own (MIT).
- Size: 26 files, 981,782 bytes in all; the largest is 75,233 bytes.

## pulse_clip_golden.json and pulse_clip_golden_*.json

- Source: region means and capture times recorded in the built preview from Chromium's fake camera looping `astronaut.jpg` above (public domain), built from the first browser pulse maths build on top of product commit `007314a` (before review, 2026-12-02), with Chromium's `--use-fake-ui-for-media-stream`, `--use-fake-device-for-media-stream` and `--use-file-for-fake-video-capture` flags; no personal data. Only the face finder's region means and capture times were recorded, and that code is unchanged since. The recorded inputs are kept inside the files (the `frames` columns), and the expected outputs come from the backend's live pulse path at product commit `007314a`, run by `backend/tests/pulse_goldens.py` at the stream's once a second reading cadence.
- Layout: `pulse_clip_golden.json` is the index; the case's frames (330 per file) and updates are separate files, each under 100,000 bytes and written one row per line.
- Purpose: the clip golden the browser specs and the backend pin test share.
- Regenerate: from `backend/`, `uv run --locked python -m tests.pulse_goldens`, which reads the inputs back from these files; to import a new recording, add its path as the one argument.
- License: the project's own (MIT) for the numbers; the source photograph is public domain.
- Size: 5 files, 185,540 bytes in all; the largest is 60,867 bytes.
