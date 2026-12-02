from pathlib import Path

import pytest

from pulse_frame.platform.sandbox import SandboxStatus
from tests import hrv_goldens

UNSANDBOXED = SandboxStatus(
    applied=False,
    code="SANDBOX_UNSUPPORTED",
    reason="sandbox_init is not available here",
)


def test_hrv_generator_exits_with_the_sandbox_code_and_reason_before_writing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(hrv_goldens, "GENERATOR_SANDBOX", UNSANDBOXED)
    monkeypatch.setattr(hrv_goldens, "FIXTURES", tmp_path)
    with pytest.raises(SystemExit) as exited:
        hrv_goldens.main([])
    message = str(exited.value.code)
    assert message.startswith(f"{UNSANDBOXED.code}: {UNSANDBOXED.reason}")
    assert list(tmp_path.iterdir()) == []
