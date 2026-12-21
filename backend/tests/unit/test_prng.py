import random
from decimal import Decimal

import pytest

from app.domain.prng import (
    DEMAND_NOISE_MAX,
    DEMAND_NOISE_MIN,
    DeterministicPRNG,
    PRNGState,
    derive_demand_noise,
    derive_digest,
    derive_normal,
    derive_uint64,
    derive_unit_float,
)


def test_known_answer_vectors_f14() -> None:
    """ADR-06 / M1-F14 / R-07: fixed golden vectors for SHA-256 digest & demand noise."""
    digest_hex = derive_digest(42, "day", 1).hex()
    assert digest_hex == "ddcbef406c213c735657484e5dc376e86b377db9b64233b42488dc4a642071f3"

    # Fixed golden expected values for deterministic demand noise
    noise_ref_1 = derive_demand_noise(seed=42, day=1, store_id="store-01", product_id=1)
    noise_ref_2 = derive_demand_noise(seed=777, day=4, store_id="store-01", product_id=2)
    assert noise_ref_1 == Decimal("1.0020")
    assert noise_ref_2 == Decimal("1.0595")
    assert DEMAND_NOISE_MIN <= noise_ref_1 <= DEMAND_NOISE_MAX
    assert DEMAND_NOISE_MIN <= noise_ref_2 <= DEMAND_NOISE_MAX


def test_canonical_encoding_int_str_equivalence_and_special_chars_f11() -> None:
    """ADR-06 / M1-F11: document int/str equivalence while preserving delimiter safety."""
    assert derive_digest(42, 1) == derive_digest(42, "1")
    assert derive_digest(42, "a:b", "c|d") != derive_digest(42, "a", "b:c|d")
    assert derive_digest(42, "", "x") != derive_digest(42, "x", "")
    assert derive_digest(42, "Ларёк", "Магазин") != derive_digest(42, "Магазин", "Ларёк")


def test_same_seed_produces_identical_sequences() -> None:
    rng_a = DeterministicPRNG(seed=123456789)
    rng_b = DeterministicPRNG(seed=123456789)

    assert rng_a.seed == 123456789
    assert rng_a.namespace == "default"
    assert [rng_a.next_uint64() for _ in range(50)] == [rng_b.next_uint64() for _ in range(50)]
    assert [rng_a.next_float() for _ in range(50)] == [rng_b.next_float() for _ in range(50)]
    assert [rng_a.next_int(-10, 10) for _ in range(50)] == [
        rng_b.next_int(-10, 10) for _ in range(50)
    ]
    assert [rng_a.next_normal(1.0, 0.05) for _ in range(25)] == [
        rng_b.next_normal(1.0, 0.05) for _ in range(25)
    ]


def test_different_seeds_and_namespaces_diverge() -> None:
    rng_a = DeterministicPRNG(seed=42)
    rng_b = DeterministicPRNG(seed=43)
    rng_ns = DeterministicPRNG(seed=42, namespace="baskets")

    assert [rng_a.next_uint64() for _ in range(10)] != [rng_b.next_uint64() for _ in range(10)]
    assert [rng_a.next_uint64() for _ in range(10)] != [rng_ns.next_uint64() for _ in range(10)]


def test_state_save_restore_and_dict_serialization() -> None:
    rng = DeterministicPRNG(seed=987654321, namespace="sim")
    _ = [rng.next_float() for _ in range(25)]

    saved_state = rng.get_state()
    serialized = saved_state.to_dict()
    restored_state = PRNGState.from_dict(serialized)
    assert restored_state == saved_state

    expected_tail = [rng.next_int(1, 1000) for _ in range(40)]

    rng_clone = DeterministicPRNG.from_state(restored_state)
    assert [rng_clone.next_int(1, 1000) for _ in range(40)] == expected_tail

    rng_other = DeterministicPRNG(seed=1)
    rng_other.set_state(restored_state)
    assert [rng_other.next_int(1, 1000) for _ in range(40)] == expected_tail


def test_independence_from_global_random_and_sibling_instances() -> None:
    random.seed(999999)
    rng_1 = DeterministicPRNG(seed=777)
    first_batch = [rng_1.next_uint64() for _ in range(20)]

    random.seed(1)
    _ = [random.random() for _ in range(100)]

    rng_2 = DeterministicPRNG(seed=777)
    rng_sibling = DeterministicPRNG(seed=555)
    _ = [rng_sibling.next_uint64() for _ in range(100)]

    assert [rng_2.next_uint64() for _ in range(20)] == first_batch


def test_fork_and_nested_fork_independence() -> None:
    parent_a = DeterministicPRNG(seed=2026)
    parent_b = DeterministicPRNG(seed=2026)

    child_1 = parent_a.fork("day", 1, "store-1")
    child_2 = parent_b.fork("day", 1, "store-1")
    child_other = parent_a.fork("day", 1, "store-2")
    grandchild_a = child_1.fork("visit", 1)
    grandchild_b = child_2.fork("visit", 1)

    assert parent_a.counter == 0
    assert parent_b.counter == 0
    assert [child_1.next_int(0, 100) for _ in range(15)] == [
        child_2.next_int(0, 100) for _ in range(15)
    ]
    assert [grandchild_a.next_uint64() for _ in range(10)] == [
        grandchild_b.next_uint64() for _ in range(10)
    ]
    assert [child_other.next_int(0, 100) for _ in range(15)] != [
        child_1.next_int(0, 100) for _ in range(15)
    ]


def test_stateless_derivation_and_validation_guards() -> None:
    assert derive_digest(42, "1", "23") != derive_digest(42, "12", "3")
    assert derive_uint64(42, "day", 1) == derive_uint64(42, "day", 1)
    assert 0.0 <= derive_unit_float(42, "slot", 5) < 1.0
    assert derive_normal(42, "x", mean=2.5, std=0.0) == 2.5

    # Validation guards for full branch coverage
    with pytest.raises(TypeError):
        derive_digest(42, 1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        derive_normal(42, "x", mean=float("nan"), std=1.0)
    with pytest.raises(ValueError):
        derive_normal(42, "x", mean=0.0, std=-1.0)
    with pytest.raises(ValueError):
        derive_normal(42, "x", mean=0.0, std=float("inf"))
    with pytest.raises(ValueError):
        derive_demand_noise(seed=42, day=0, store_id="s", product_id=1)
    with pytest.raises(ValueError):
        derive_demand_noise(seed=42, day=1, store_id="", product_id=1)
    with pytest.raises(TypeError):
        derive_demand_noise(seed=42, day=1, store_id="s", product_id=True)  # type: ignore[arg-type]

    # Exercise both clamp extremes of derive_demand_noise across deterministic seeds
    noises = [derive_demand_noise(seed=i, day=1, store_id="s", product_id=1) for i in range(4000)]
    assert min(noises) == DEMAND_NOISE_MIN
    assert max(noises) == DEMAND_NOISE_MAX


def test_choice_shuffle_boundary_ranges_and_validation() -> None:
    rng = DeterministicPRNG(seed=101)
    assert rng.next_int(5, 5) == 5
    assert -10 <= rng.next_int(-10, -5) <= -5
    assert rng.next_normal(mean=3.0, std=0.0) == 3.0

    items = ("A", "B", "C", "D", "E")
    assert rng.choice(items) in items
    assert sorted(rng.shuffle(items)) == sorted(items)
    assert items == ("A", "B", "C", "D", "E")

    with pytest.raises(ValueError):
        rng.next_int(10, 5)
    with pytest.raises(TypeError):
        rng.next_int(True, 5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        rng.next_int(0, False)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        rng.next_int(0, 1 << 64)
    with pytest.raises(ValueError):
        rng.choice([])
    with pytest.raises(ValueError):
        rng.next_normal(mean=0.0, std=-0.1)
    with pytest.raises(ValueError):
        rng.next_normal(mean=float("nan"), std=1.0)
    with pytest.raises(ValueError):
        rng.next_normal(mean=0.0, std=float("inf"))
    with pytest.raises(ValueError):
        rng.fork()
    with pytest.raises(TypeError):
        DeterministicPRNG(seed=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        DeterministicPRNG(seed=1, namespace="")
    with pytest.raises(TypeError):
        DeterministicPRNG(seed=1, counter=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        DeterministicPRNG(seed=1, counter=-1)
    with pytest.raises(TypeError):
        PRNGState.from_dict("not-a-dict")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        PRNGState.from_dict({"seed": 1, "namespace": "default"})
    with pytest.raises(TypeError):
        rng.set_state("bad")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        DeterministicPRNG.from_state("bad")  # type: ignore[arg-type]


def test_long_sequence_reproducibility_with_midstream_checkpoint() -> None:
    rng_full = DeterministicPRNG(seed=314159265)
    first_half = [rng_full.next_uint64() for _ in range(1000)]
    checkpoint = rng_full.get_state()
    second_half = [rng_full.next_uint64() for _ in range(1000)]

    rng_replay = DeterministicPRNG(seed=314159265)
    assert [rng_replay.next_uint64() for _ in range(1000)] == first_half
    assert [rng_replay.next_uint64() for _ in range(1000)] == second_half

    rng_from_ckpt = DeterministicPRNG.from_state(checkpoint)
    assert [rng_from_ckpt.next_uint64() for _ in range(1000)] == second_half
