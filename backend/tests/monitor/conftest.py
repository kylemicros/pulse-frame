from typing import Any

import pytest

from tests.pulse_goldens import load_clip_golden


@pytest.fixture(scope="session")
def stored_clip_golden() -> dict[str, Any]:
    return load_clip_golden()
