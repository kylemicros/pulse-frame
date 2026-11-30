import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass

SHARD_VARIABLE = "PULSE_FRAME_TEST_SHARD"
SHARDS_VARIABLE = "PULSE_FRAME_TEST_SHARDS"
BAD_TEST_SHARD = "BAD_TEST_SHARD"
WHOLE_NUMBER = re.compile(r"-?[0-9]+")
SHARD_ACTION = (
    f"Set both {SHARD_VARIABLE} and {SHARDS_VARIABLE} to whole numbers,"
    f" with {SHARDS_VARIABLE} at least 1 and {SHARD_VARIABLE} from 1 to"
    f" {SHARDS_VARIABLE}, or unset both to run every test."
)


@dataclass(frozen=True)
class ShardChoice:
    index: int
    total: int


class BadTestShardError(ValueError):
    pass


def shard_of(nodeid: str, total: int) -> int:
    digest = hashlib.sha256(nodeid.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % total + 1


def whole_number(name: str, value: str) -> int:
    if WHOLE_NUMBER.fullmatch(value) is None:
        raise BadTestShardError(f"{name} is {value!r}, which is not a whole number.")
    return int(value)


def shard_choice(environ: Mapping[str, str]) -> ShardChoice | None:
    index_text = environ.get(SHARD_VARIABLE)
    total_text = environ.get(SHARDS_VARIABLE)
    if index_text is None and total_text is None:
        return None
    if index_text is None or total_text is None:
        set_name = SHARD_VARIABLE if index_text is not None else SHARDS_VARIABLE
        unset_name = SHARDS_VARIABLE if index_text is not None else SHARD_VARIABLE
        raise BadTestShardError(
            f"{set_name} is set but {unset_name} is not; the two go together."
        )
    index = whole_number(SHARD_VARIABLE, index_text)
    total = whole_number(SHARDS_VARIABLE, total_text)
    if total < 1:
        raise BadTestShardError(f"{SHARDS_VARIABLE} is {total}, below 1.")
    if not 1 <= index <= total:
        raise BadTestShardError(
            f"{SHARD_VARIABLE} is {index}, outside 1 to {total} ({SHARDS_VARIABLE})."
        )
    return ShardChoice(index=index, total=total)


def bad_shard_message(error: BadTestShardError) -> str:
    return f"{BAD_TEST_SHARD}: {error} {SHARD_ACTION}"
