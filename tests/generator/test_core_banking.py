from collections import defaultdict
from pathlib import Path

import pyarrow.compute as pc
import pytest

from generator.__main__ import write
from generator.checksum import key_hash
from generator.config import SCALES, Scale
from generator.core_banking import (
    ACCOUNTS_PER_NETWORK,
    BATCH_DAYS,
    EPOCH,
    OP_DELETE,
    OP_UPDATE,
    SNAPSHOT_DAYS,
    generate,
)

TINY = Scale(customers=500, transactions=5_000, mule_networks=5)
KEYS = {"customers": "customer_id", "accounts": "account_id", "transactions": "transaction_id"}


@pytest.fixture(scope="module")
def small():
    return generate(SCALES["small"], seed=42)


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*.parquet"))}


def test_same_seed_gives_byte_identical_output(tmp_path):
    write(generate(TINY, seed=7), tmp_path / "a")
    write(generate(TINY, seed=7), tmp_path / "b")
    write(generate(TINY, seed=8), tmp_path / "c")
    a, b, c = (_files(tmp_path / d) for d in "abc")
    assert a and a == b
    assert a != c


def test_small_counts_within_five_percent(small):
    customers = sum(b["customers"].num_rows for b in small.batches) - sum(
        pc.sum(pc.equal(b["customers"]["__$operation"], OP_UPDATE)).as_py() or 0 for b in small.batches
    )
    transaction_ids = set()
    for b in small.batches:
        transaction_ids.update(b["transactions"]["transaction_id"].to_pylist())
    assert abs(customers - 10_000) <= 500
    assert abs(len(transaction_ids) - 500_000) <= 25_000


def test_two_hundred_labelled_networks(small):
    labels = small.mule_accounts
    assert len(set(labels["network_id"].to_pylist())) == 200
    assert labels.num_rows == 200 * sum(ACCOUNTS_PER_NETWORK.values())
    assert len(set(labels["account_id"].to_pylist())) == labels.num_rows


def test_each_change_batch_has_scd2_backdated_correction_and_delete(small):
    for number, batch in enumerate(small.batches[1:], start=1):
        batch_start = (EPOCH + SNAPSHOT_DAYS + (number - 1) * BATCH_DAYS).item()
        customers = batch["customers"].to_pylist()
        transactions = batch["transactions"].to_pylist()
        assert any(r["__$operation"] == OP_UPDATE for r in customers)
        assert any(r["__$operation"] == OP_UPDATE and r["booking_date"] < batch_start for r in transactions)
        assert any(r["__$operation"] == OP_DELETE for r in transactions)


def test_control_totals_match_replayed_cdc():
    # Oracle: apply the net changes as a consumer would and recompute the totals independently.
    output = generate(TINY, seed=3)
    state = {name: {} for name in KEYS}
    control = output.control_totals.to_pylist()
    for number, batch in enumerate(output.batches):
        for name, table in batch.items():
            for row in table.to_pylist():
                key = row[KEYS[name]]
                if row["__$operation"] == OP_DELETE:
                    del state[name][key]
                else:
                    state[name][key] = row
        expected = defaultdict(lambda: [0, 0, 0])
        for name, rows in state.items():
            for key, row in rows.items():
                totals = expected[(name, row.get("booking_date"))]
                totals[0] += 1
                totals[1] += row.get("amount_minor", 0)
                totals[2] += key_hash(key)
        actual = {
            (r["table"], r["business_date"]): [r["row_count"], r["amount_minor_sum"], int(r["key_checksum"])]
            for r in control
            if r["batch"] == number
        }
        assert actual == dict(expected)
