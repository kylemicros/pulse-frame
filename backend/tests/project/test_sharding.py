import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.sharding import shard_of

BACKEND = Path(__file__).resolve().parents[2]
SHARD = "PULSE_FRAME_TEST_SHARD"
SHARDS = "PULSE_FRAME_TEST_SHARDS"
CODE = "BAD_TEST_SHARD"
SMALL_PATHS = ("tests/project", "tests/architecture")
HIDDEN_TEST = (
    "tests/project/test_sharding.py::test_shard_variables_are_absent_inside_a_test"
)
SUMMARY = re.compile(r"^(?:(\d+)/)?(\d+) tests? collected")


def clean_env(extra: dict[str, str]) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTEST_ADDOPTS", "PYTHONWARNINGS", SHARD, SHARDS}
    }
    env.update(extra)
    return env


def run_pytest(
    args: list[str], extra: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=BACKEND,
        env=clean_env(extra),
    )


def collect(paths: tuple[str, ...], extra: dict[str, str]) -> tuple[list[str], str]:
    result = run_pytest(["--collect-only", *paths], extra)
    assert result.returncode == 0, result.stdout + result.stderr
    nodeids = [line for line in result.stdout.splitlines() if "::" in line]
    summary = next(line for line in result.stdout.splitlines() if SUMMARY.match(line))
    return nodeids, summary


@pytest.fixture(scope="module")
def suite_nodeids() -> list[str]:
    nodeids, summary = collect((), {})
    match = SUMMARY.match(summary)
    assert match is not None
    assert len(nodeids) == int(match.group(2))
    assert len(nodeids) == len(set(nodeids))
    return nodeids


@pytest.fixture(scope="module")
def small_nodeids() -> list[str]:
    nodeids, _ = collect(SMALL_PATHS, {})
    assert nodeids
    return nodeids


@pytest.mark.parametrize("total", list(range(1, 9)), ids=lambda total: f"of{total}")
def test_every_collected_test_lands_in_exactly_one_shard(
    suite_nodeids: list[str], total: int
) -> None:
    shards: dict[int, set[str]] = {index: set() for index in range(1, total + 1)}
    for nodeid in suite_nodeids:
        index = shard_of(nodeid, total)
        assert index in shards, f"{nodeid} went to shard {index} of {total}"
        shards[index].add(nodeid)
    assert set().union(*shards.values()) == set(suite_nodeids)
    assert sum(len(members) for members in shards.values()) == len(suite_nodeids)


def test_shard_is_the_same_across_calls_and_processes(
    small_nodeids: list[str],
) -> None:
    first = [shard_of(nodeid, 4) for nodeid in small_nodeids]
    second = [shard_of(nodeid, 4) for nodeid in small_nodeids]
    assert first == second
    expected = sorted(
        nodeid for nodeid, index in zip(small_nodeids, first, strict=True) if index == 2
    )
    selections = []
    for seed in ("0", "1", "4242"):
        nodeids, _ = collect(
            SMALL_PATHS, {SHARD: "2", SHARDS: "4", "PYTHONHASHSEED": seed}
        )
        selections.append(sorted(nodeids))
    assert selections == [expected, expected, expected]


@pytest.mark.parametrize(
    ("shards", "low", "high"),
    [(4, 0.15, 0.35), (6, 0.10, 0.25)],
    ids=["four_shards_15_to_35_percent", "six_shards_10_to_25_percent"],
)
def test_each_shard_gets_a_balanced_share_of_the_tests(
    suite_nodeids: list[str], shards: int, low: float, high: float
) -> None:
    counts = dict.fromkeys(range(1, shards + 1), 0)
    for nodeid in suite_nodeids:
        counts[shard_of(nodeid, shards)] += 1
    total = len(suite_nodeids)
    shares = {index: count / total for index, count in counts.items()}
    assert all(low <= share <= high for share in shares.values()), shares


def test_hook_keeps_every_test_when_the_shard_variables_are_unset() -> None:
    nodeids, summary = collect(SMALL_PATHS, {})
    match = SUMMARY.match(summary)
    assert match is not None
    assert match.group(1) is None, summary
    assert "deselected" not in summary
    assert len(nodeids) == int(match.group(2))


@pytest.mark.parametrize("index", [1, 2, 3], ids=lambda index: f"shard{index}of3")
def test_hook_keeps_only_this_shards_tests(
    small_nodeids: list[str], index: int
) -> None:
    nodeids, summary = collect(SMALL_PATHS, {SHARD: str(index), SHARDS: "3"})
    mine = sorted(n for n in small_nodeids if shard_of(n, 3) == index)
    assert mine
    assert sorted(nodeids) == mine
    assert f"({len(small_nodeids) - len(mine)} deselected)" in summary


@pytest.mark.parametrize(
    "extra",
    [
        {SHARD: "x", SHARDS: "4"},
        {SHARD: "", SHARDS: "4"},
        {SHARD: "1.5", SHARDS: "4"},
        {SHARD: "1", SHARDS: "four"},
        {SHARD: "1", SHARDS: "0"},
        {SHARD: "1", SHARDS: "-2"},
        {SHARD: "0", SHARDS: "4"},
        {SHARD: "5", SHARDS: "4"},
        {SHARD: "-1", SHARDS: "4"},
        {SHARD: "--1", SHARDS: "4"},
        {SHARD: "1", SHARDS: "--4"},
        {SHARD: "2"},
        {SHARDS: "4"},
    ],
    ids=[
        "index_not_integer",
        "index_empty",
        "index_fraction",
        "total_not_integer",
        "total_zero",
        "total_negative",
        "index_zero",
        "index_above_total",
        "index_negative",
        "index_double_minus",
        "total_double_minus",
        "only_index_set",
        "only_total_set",
    ],
)
def test_bad_shard_setting_fails_the_session_with_a_coded_message(
    extra: dict[str, str],
) -> None:
    result = run_pytest(["--collect-only", *SMALL_PATHS], extra)
    output = result.stdout + result.stderr
    assert result.returncode == pytest.ExitCode.USAGE_ERROR, output
    assert f"{CODE}:" in output
    assert SHARD in output
    assert SHARDS in output
    assert not [line for line in result.stdout.splitlines() if "::" in line]


def test_shard_variables_are_absent_inside_a_test() -> None:
    assert SHARD not in os.environ
    assert SHARDS not in os.environ


def test_shard_variables_do_not_leak_into_tests() -> None:
    result = run_pytest([HIDDEN_TEST], {SHARD: "1", SHARDS: "1"})
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
