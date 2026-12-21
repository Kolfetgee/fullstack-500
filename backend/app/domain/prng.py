"""Deterministic SHA-256 PRNG for FULLSTACK-500 (Architecture v1.2.2 FROZEN).

Adheres strictly to architecture/ARCHITECTURE.md (§3), architecture/ADAPTIVE_DEMAND.md (§1),
and accepted ADR-06 (M1-F11, M1-F14):
- Canonical argument encoding: each `str | int` part is encoded as
  `f"{len(raw_utf8)}:" + raw_utf8 + b"|"` where `raw_utf8 = str(part).encode("utf-8")`.
  Boundaries between parts are unambiguous; decimal `int` and its identical `str` form
  (e.g., `1` and `"1"`) intentionally map to the same canonical bytes to preserve replay
  compatibility with M1.1/M1.2.
- Fixed internal namespace argument types:
  - `demand_noise`: `(seed: int, "demand_noise", day: int, store_id: str, product_id: int)`
  - `baskets`: `fork("baskets", day: int, store_id: str)`
- Replay guarantee: bit-identical digests and sequences within the supported Python 3.12 /
  Docker runtime environment; cross-platform float math (`math.log`/`sqrt`/`cos`) equivalence
  is verified via known-answer vectors on target environments rather than assumed a priori.
- Completely independent of Python's global `random` state and system wall-clock time.
"""

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, TypeVar

from app.domain.finance_math import q4

T = TypeVar("T")

_UINT53_MASK = (1 << 53) - 1
_UINT53_SCALE = float(1 << 53)
_UINT64_MASK = (1 << 64) - 1

DEMAND_NOISE_MEAN = 1.0
DEMAND_NOISE_STD = 0.05
DEMAND_NOISE_MIN = Decimal("0.8500")
DEMAND_NOISE_MAX = Decimal("1.1500")


def _require_seed(seed: int) -> int:
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TypeError("seed must be an int (bool is prohibited)")
    return seed


def _require_counter(counter: int) -> int:
    if isinstance(counter, bool) or not isinstance(counter, int):
        raise TypeError("counter must be an int (bool is prohibited)")
    if counter < 0:
        raise ValueError("counter must be >= 0")
    return counter


def _require_namespace(namespace: str) -> str:
    if not isinstance(namespace, str) or not namespace.strip():
        raise ValueError("namespace must be a non-empty string")
    return namespace


def _canonical_encode_parts(*parts: str | int) -> bytes:
    """Length-prefixed UTF-8 encoding (`len:str(part)|`) preserving boundaries and replay compatibility."""
    chunks: list[bytes] = []
    for part in parts:
        if isinstance(part, bool) or not isinstance(part, (str, int)):
            raise TypeError("PRNG context parts must be str or int (bool is prohibited)")
        raw = str(part).encode("utf-8")
        chunks.append(f"{len(raw)}:".encode("ascii") + raw + b"|")
    return b"".join(chunks)


def derive_digest(seed: int, *context: str | int) -> bytes:
    """Return deterministic 32-byte SHA-256 digest for `(seed, *context)`."""
    valid_seed = _require_seed(seed)
    payload = _canonical_encode_parts(valid_seed, *context)
    return hashlib.sha256(payload).digest()


def derive_uint64(seed: int, *context: str | int) -> int:
    """Return deterministic unsigned 64-bit integer in `[0, 2^64 - 1]`."""
    digest = derive_digest(seed, *context)
    return int.from_bytes(digest[:8], byteorder="big", signed=False)


def derive_unit_float(seed: int, *context: str | int) -> float:
    """Return deterministic float uniformly distributed in `[0.0, 1.0)` (53-bit precision)."""
    value = derive_uint64(seed, *context) >> 11
    return (value & _UINT53_MASK) / _UINT53_SCALE


def derive_normal(
    seed: int,
    *context: str | int,
    mean: float = 0.0,
    std: float = 1.0,
) -> float:
    """Return deterministic Normal(mean, std) sample via Box-Muller over SHA-256 uniforms."""
    if isinstance(std, bool) or not isinstance(std, (int, float)) or not math.isfinite(std):
        raise ValueError("std must be a finite number")
    if isinstance(mean, bool) or not isinstance(mean, (int, float)) or not math.isfinite(mean):
        raise ValueError("mean must be a finite number")
    if std < 0:
        raise ValueError("std must be >= 0")
    if std == 0:
        return float(mean)

    # Map u1 into (0.0, 1.0] so math.log(u1) is always finite and defined.
    u1_raw = derive_unit_float(seed, *context, "bm_u1")
    u1 = 1.0 - u1_raw
    u2 = derive_unit_float(seed, *context, "bm_u2")
    z0 = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
    return float(mean) + float(std) * z0


def derive_demand_noise(
    seed: int,
    day: int,
    store_id: str,
    product_id: str | int,
) -> Decimal:
    """Deterministic demand noise ε(s, p, d) = clamp(Normal(1.0, 0.05), 0.85, 1.15).

    Matches architecture/ADAPTIVE_DEMAND.md §1 (`SHA-256(seed, d, s, p)`).
    """
    if isinstance(day, bool) or not isinstance(day, int) or day < 1:
        raise ValueError("day must be an integer >= 1")
    if not isinstance(store_id, str) or not store_id.strip():
        raise ValueError("store_id must be a non-empty string")
    if isinstance(product_id, bool) or not isinstance(product_id, (str, int)):
        raise TypeError("product_id must be str or int")

    sample = derive_normal(
        seed,
        "demand_noise",
        day,
        store_id,
        product_id,
        mean=DEMAND_NOISE_MEAN,
        std=DEMAND_NOISE_STD,
    )
    dec = q4(Decimal(f"{sample:.10f}"))
    if dec < DEMAND_NOISE_MIN:
        return DEMAND_NOISE_MIN
    if dec > DEMAND_NOISE_MAX:
        return DEMAND_NOISE_MAX
    return dec


@dataclass(frozen=True, slots=True)
class PRNGState:
    """Serializable immutable snapshot of a `DeterministicPRNG` stream."""

    seed: int
    namespace: str
    counter: int

    def __post_init__(self) -> None:
        _require_seed(self.seed)
        _require_namespace(self.namespace)
        _require_counter(self.counter)

    def to_dict(self) -> dict[str, int | str]:
        return {
            "seed": self.seed,
            "namespace": self.namespace,
            "counter": self.counter,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PRNGState":
        if not isinstance(data, Mapping):
            raise TypeError("PRNG state data must be a mapping")
        required = ("seed", "namespace", "counter")
        for key in required:
            if key not in data:
                raise ValueError(f"Missing PRNG state key: {key}")
        return cls(
            seed=data["seed"],
            namespace=data["namespace"],
            counter=data["counter"],
        )


class DeterministicPRNG:
    """Counter-mode SHA-256 PRNG with explicit state save/restore and stream forking."""

    def __init__(
        self,
        seed: int,
        *,
        namespace: str = "default",
        counter: int = 0,
    ) -> None:
        self._seed = _require_seed(seed)
        self._namespace = _require_namespace(namespace)
        self._counter = _require_counter(counter)

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def namespace(self) -> str:
        return self._namespace

    @property
    def counter(self) -> int:
        return self._counter

    def get_state(self) -> PRNGState:
        return PRNGState(
            seed=self._seed,
            namespace=self._namespace,
            counter=self._counter,
        )

    def set_state(self, state: PRNGState) -> None:
        if not isinstance(state, PRNGState):
            raise TypeError("state must be a PRNGState instance")
        self._seed = state.seed
        self._namespace = state.namespace
        self._counter = state.counter

    @classmethod
    def from_state(cls, state: PRNGState) -> "DeterministicPRNG":
        if not isinstance(state, PRNGState):
            raise TypeError("state must be a PRNGState instance")
        return cls(state.seed, namespace=state.namespace, counter=state.counter)

    def fork(self, *context: str | int) -> "DeterministicPRNG":
        """Create an independent child stream scoped to `context` without mutating self."""
        if not context:
            raise ValueError("fork requires at least one context element")
        child_ns_digest = hashlib.sha256(
            _canonical_encode_parts(self._namespace, *context)
        ).hexdigest()[:16]
        return DeterministicPRNG(
            self._seed,
            namespace=f"{self._namespace}/{child_ns_digest}",
            counter=0,
        )

    def next_uint64(self) -> int:
        val = derive_uint64(self._seed, self._namespace, self._counter)
        self._counter += 1
        return val

    def next_float(self) -> float:
        """Return next uniform float in `[0.0, 1.0)`."""
        value = self.next_uint64() >> 11
        return (value & _UINT53_MASK) / _UINT53_SCALE

    def next_int(self, low: int, high: int) -> int:
        """Return unbiased integer uniformly in inclusive range `[low, high]`."""
        if isinstance(low, bool) or not isinstance(low, int):
            raise TypeError("low must be an int")
        if isinstance(high, bool) or not isinstance(high, int):
            raise TypeError("high must be an int")
        if low > high:
            raise ValueError("low must be <= high")
        span = high - low + 1
        if span == 1:
            return low
        if span > (1 << 64):
            raise ValueError("range span exceeds 2^64")

        # Rejection sampling avoids modulo bias across 64-bit draws.
        limit = ((_UINT64_MASK + 1) // span) * span
        while True:
            raw = self.next_uint64()
            if raw < limit:
                return low + (raw % span)

    def next_normal(self, mean: float = 0.0, std: float = 1.0) -> float:
        """Return Normal(mean, std) sample using two sequential stream floats."""
        if isinstance(std, bool) or not isinstance(std, (int, float)) or not math.isfinite(std):
            raise ValueError("std must be a finite number")
        if isinstance(mean, bool) or not isinstance(mean, (int, float)) or not math.isfinite(mean):
            raise ValueError("mean must be a finite number")
        if std < 0:
            raise ValueError("std must be >= 0")
        if std == 0:
            return float(mean)

        u1 = 1.0 - self.next_float()
        u2 = self.next_float()
        z0 = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
        return float(mean) + float(std) * z0

    def choice(self, seq: Sequence[T]) -> T:
        """Select a deterministic element from a non-empty sequence without mutating it."""
        if len(seq) == 0:
            raise ValueError("cannot choose from an empty sequence")
        idx = self.next_int(0, len(seq) - 1)
        return seq[idx]

    def shuffle(self, items: Sequence[T]) -> list[T]:
        """Return a new deterministically shuffled list (input sequence is never mutated)."""
        result = list(items)
        for i in range(len(result) - 1, 0, -1):
            j = self.next_int(0, i)
            result[i], result[j] = result[j], result[i]
        return result
