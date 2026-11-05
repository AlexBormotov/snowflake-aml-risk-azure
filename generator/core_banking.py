"""Synthetic core banking source with planted mule networks, emitted as CDC net-change batches.

Batch 0 is the initial snapshot (all inserts). Each later batch covers BATCH_DAYS of new activity and carries
SCD2 customer changes, backdated amount corrections and deletes. Rows have the shape of SQL Server
cdc.fn_cdc_get_net_changes_* output, so bronze looks the same whether it comes from here or from ADF.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import numpy as np
import pyarrow as pa

from generator.checksum import key_hash
from generator.config import Scale

EPOCH = np.datetime64(date(2026, 1, 1), "D")
SNAPSHOT_DAYS = 181
BATCH_DAYS = 7
OP_DELETE, OP_INSERT, OP_UPDATE = 1, 2, 4
LSN_BATCH_STRIDE = 10**9

ACCOUNTS_PER_NETWORK = {"layer1": 3, "layer2": 2, "cashout": 1}
VICTIMS_PER_NETWORK = 5

FIRST_NAMES = np.array(
    ["Anna", "Bram", "Chen", "Daan", "Eva", "Farah", "Gijs", "Hana", "Ivan", "Julia",
     "Kofi", "Lena", "Milan", "Noor", "Omar", "Petra", "Quinn", "Ruben", "Sara", "Tomas"],
    dtype=object,
)  # fmt: skip
LAST_NAMES = np.array(
    ["de Vries", "Jansen", "Bakker", "Visser", "Smit", "Meijer", "Mulder", "Bos", "Vos", "Peters",
     "Hendriks", "Dekker", "Brouwer", "Wijk", "Kok", "Novak", "Rossi", "Garcia", "Schmidt", "Dubois"],
    dtype=object,
)  # fmt: skip
STREETS = np.array(["Kerkstraat", "Dorpsstraat", "Stationsweg", "Molenweg", "Schoolstraat", "Parklaan"], dtype=object)
CITIES = np.array(["Amsterdam", "Rotterdam", "Utrecht", "Eindhoven", "Groningen", "Leiden"], dtype=object)
CURRENCIES = np.array(["EUR", "USD", "GBP"], dtype=object)
CHANNELS = np.array(["CARD", "SEPA", "SWIFT", "INTERNAL"], dtype=object)


@dataclass
class Table:
    """Current source state of one table. Keys are 1..n and never reused, so a key's row index is key - 1."""

    key: str
    columns: dict[str, np.ndarray]
    alive: np.ndarray = field(init=False)
    hashes: list[int] = field(init=False)

    def __post_init__(self):
        keys = self.columns[self.key]
        self.alive = np.ones(len(keys), dtype=bool)
        self.hashes = [key_hash(int(k)) for k in keys]

    def __len__(self):
        return len(self.alive)

    def append(self, columns: dict[str, np.ndarray]) -> np.ndarray:
        start = len(self)
        for name in self.columns:
            self.columns[name] = np.concatenate([self.columns[name], columns[name]])
        keys = columns[self.key]
        self.alive = np.concatenate([self.alive, np.ones(len(keys), dtype=bool)])
        self.hashes.extend(key_hash(int(k)) for k in keys)
        return np.arange(start, start + len(keys))

    def take(self, idx: np.ndarray) -> dict[str, np.ndarray]:
        return {name: values[idx] for name, values in self.columns.items()}


@dataclass
class Output:
    batches: list[dict[str, pa.Table]]
    control_totals: pa.Table
    mule_accounts: pa.Table


def _days(offsets: np.ndarray) -> np.ndarray:
    return EPOCH + np.asarray(offsets, dtype="int64").astype("timedelta64[D]")


def _addresses(rng: np.random.Generator, n: int) -> np.ndarray:
    numbers = rng.integers(1, 300, n)
    streets = STREETS[rng.integers(0, len(STREETS), n)]
    cities = CITIES[rng.integers(0, len(CITIES), n)]
    return np.array([f"{a} {s}, {c}" for a, s, c in zip(numbers, streets, cities, strict=True)], dtype=object)


def _customers(rng: np.random.Generator, ids: np.ndarray) -> dict[str, np.ndarray]:
    n = len(ids)
    first = FIRST_NAMES[rng.integers(0, len(FIRST_NAMES), n)]
    last = LAST_NAMES[rng.integers(0, len(LAST_NAMES), n)]
    return {
        "customer_id": ids,
        "full_name": np.array([f"{a} {b}" for a, b in zip(first, last, strict=True)], dtype=object),
        "email": np.array([f"customer{i:07d}@example.com" for i in ids], dtype=object),
        "phone": np.array([f"+316{p:08d}" for p in rng.integers(0, 10**8, n)], dtype=object),
        "date_of_birth": _days(-rng.integers(18 * 365, 80 * 365, n)),
        "address": _addresses(rng, n),
        "segment": np.where(rng.random(n) < 0.15, "SME", "RETAIL").astype(object),
    }


def _accounts(rng: np.random.Generator, first_id: int, owners: np.ndarray, opened_day: int | None):
    per_owner = rng.integers(1, 4, len(owners))
    customer_id = np.repeat(owners, per_owner)
    n = len(customer_id)
    ids = np.arange(first_id, first_id + n)
    opened = np.full(n, opened_day) if opened_day is not None else -rng.integers(30, 3650, n)
    return {
        "account_id": ids,
        "customer_id": customer_id,
        "iban": np.array([f"NL00AMLB{i:010d}" for i in ids], dtype=object),
        "currency": CURRENCIES[rng.choice(len(CURRENCIES), n, p=[0.7, 0.2, 0.1])],
        "opened_date": _days(opened),
    }


def _transfers(rng, accounts: Table, first_id: int, debit, credit, amount, day, device=None):
    n = len(debit)
    owner = accounts.columns["customer_id"][debit - 1]
    if device is None:
        device = np.array([f"DEV{c:07d}" for c in owner], dtype=object)
    return {
        "transaction_id": np.arange(first_id, first_id + n),
        "debit_account_id": debit,
        "credit_account_id": credit,
        "amount_minor": np.asarray(amount, dtype="int64"),
        "currency": accounts.columns["currency"][debit - 1],
        "booking_date": _days(day),
        "value_date": _days(np.asarray(day) + (rng.random(n) < 0.3)),
        "channel": CHANNELS[rng.integers(0, len(CHANNELS), n)],
        "device_id": np.asarray(device, dtype=object),
    }


def _random_transfers(rng, accounts: Table, eligible: np.ndarray, first_id: int, n: int, day_lo: int, day_hi: int):
    i = rng.integers(0, len(eligible), n)
    j = (i + 1 + rng.integers(0, len(eligible) - 1, n)) % len(eligible)
    amount = np.maximum(1, np.round(rng.lognormal(np.log(5_000), 1.2, n))).astype("int64")
    return _transfers(rng, accounts, first_id, eligible[i], eligible[j], amount, rng.integers(day_lo, day_hi, n))


def _plant_networks(rng, scale: Scale, customers: Table, accounts: Table, first_tx_id: int):
    """Mule chains: victims -> layer1 -> layer2 -> cashout. Members share an address and initiate from one device."""
    per_network = sum(ACCOUNTS_PER_NETWORK.values())
    roles = np.array([r for r, k in ACCOUNTS_PER_NETWORK.items() for _ in range(k)], dtype=object)
    member_customers = rng.choice(len(customers), scale.mule_networks * per_network, replace=False) + 1
    first_account = np.searchsorted(accounts.columns["customer_id"], member_customers) + 1
    members = first_account.reshape(scale.mule_networks, per_network)

    mule_set = set(first_account.tolist())
    normal = np.array([a for a in accounts.columns["account_id"] if a not in mule_set])

    tx = {"debit": [], "credit": [], "amount": [], "day": [], "device": []}

    def send(debit, credit, amount, day, device):
        tx["debit"].append(debit)
        tx["credit"].append(credit)
        tx["amount"].append(amount)
        tx["day"].append(day)
        tx["device"].append(device)

    for n in range(scale.mule_networks):
        accts = members[n]
        layer1, layer2, cashout = accts[:3], accts[3:5], accts[5]
        customers.columns["address"][member_customers[n * per_network : (n + 1) * per_network] - 1] = _addresses(
            rng, 1
        )[0]
        device = f"DEVM{n:05d}"
        start = int(rng.integers(0, SNAPSHOT_DAYS - 3))
        for victim in rng.choice(normal, VICTIMS_PER_NETWORK, replace=False):
            owner = accounts.columns["customer_id"][victim - 1]
            send(victim, rng.choice(layer1), int(rng.integers(50_000, 200_000)), start, f"DEV{owner:07d}")
        for src in layer1:
            for dst in layer2:
                send(src, dst, int(rng.integers(40_000, 150_000)), start + 1, device)
        for src in layer2:
            send(src, cashout, int(rng.integers(80_000, 300_000)), start + 2, device)

    columns = _transfers(
        rng,
        accounts,
        first_tx_id,
        np.array(tx["debit"]),
        np.array(tx["credit"]),
        tx["amount"],
        np.array(tx["day"]),
        np.array(tx["device"], dtype=object),
    )
    labels = pa.table(
        {
            "account_id": pa.array(members.ravel(), pa.int64()),
            "network_id": pa.array(np.repeat(np.arange(scale.mule_networks), per_network), pa.int32()),
            "role": pa.array(np.tile(roles, scale.mule_networks), pa.string()),
        }
    )
    return columns, labels, normal, set(member_customers.tolist())


class _Lsn:
    def __init__(self):
        self.batch = 0
        self.next = 0

    def start(self, batch: int):
        self.batch, self.next = batch, 0

    def take(self, n: int) -> list[bytes]:
        base = self.batch * LSN_BATCH_STRIDE + self.next
        self.next += n
        return [(base + i).to_bytes(10, "big") for i in range(n)]


def _emit(table: Table, changes: list[tuple[int, np.ndarray]], lsn: _Lsn) -> pa.Table:
    ops, parts = [], []
    for op, idx in changes:
        ops.append(np.full(len(idx), op, dtype="int32"))
        parts.append(table.take(idx))
    op = np.concatenate(ops)
    data = {name: np.concatenate([p[name] for p in parts]) for name in table.columns}
    return pa.table(
        {
            "__$start_lsn": pa.array(lsn.take(len(op)), pa.binary(10)),
            "__$operation": pa.array(op, pa.int32()),
            "__$update_mask": pa.nulls(len(op), pa.binary()),
            **{name: pa.array(values) for name, values in data.items()},
        }
    )


def _control_totals(batch: int, tables: dict[str, Table]) -> list[dict]:
    rows = []
    for name, table in tables.items():
        idx = np.flatnonzero(table.alive)
        if "booking_date" not in table.columns:
            checksum = sum(table.hashes[i] for i in idx)
            rows.append(dict(batch=batch, table=name, business_date=None, row_count=len(idx), amount=0, ck=checksum))
            continue
        days = table.columns["booking_date"][idx]
        amounts = table.columns["amount_minor"][idx]
        totals: dict = {}
        for i, d, a in zip(idx.tolist(), days.tolist(), amounts.tolist(), strict=True):
            count, amount, ck = totals.get(d, (0, 0, 0))
            totals[d] = (count + 1, amount + a, ck + table.hashes[i])
        for d in sorted(totals):
            count, amount, ck = totals[d]
            rows.append(dict(batch=batch, table=name, business_date=d, row_count=count, amount=amount, ck=ck))
    return rows


def generate(scale: Scale, seed: int) -> Output:
    rng = np.random.default_rng(seed)
    lsn = _Lsn()
    daily_rate = scale.transactions / (SNAPSHOT_DAYS + scale.change_batches * BATCH_DAYS)

    customers = Table("customer_id", _customers(rng, np.arange(1, scale.customers + 1)))
    accounts = Table("account_id", _accounts(rng, 1, customers.columns["customer_id"], opened_day=None))
    mule_tx, labels, eligible, mule_customers = _plant_networks(rng, scale, customers, accounts, first_tx_id=1)
    transactions = Table("transaction_id", mule_tx)
    protected_tx = len(transactions)  # mule transfers are never corrected or deleted, so ground truth stays valid
    transactions.append(
        _random_transfers(
            rng, accounts, eligible, len(transactions) + 1, int(daily_rate * SNAPSHOT_DAYS), 0, SNAPSHOT_DAYS
        )
    )
    tables = {"customers": customers, "accounts": accounts, "transactions": transactions}

    lsn.start(0)
    batches = [{name: _emit(t, [(OP_INSERT, np.arange(len(t)))], lsn) for name, t in tables.items()}]
    control = _control_totals(0, tables)

    for batch in range(1, scale.change_batches + 1):
        lsn.start(batch)
        day_lo = SNAPSHOT_DAYS + (batch - 1) * BATCH_DAYS

        candidates = np.array([i for i in np.flatnonzero(customers.alive) if i + 1 not in mule_customers])
        scd2 = np.sort(rng.choice(candidates, max(1, len(candidates) // 100), replace=False))
        customers.columns["address"][scd2] = _addresses(rng, len(scd2))
        flip = scd2[rng.random(len(scd2)) < 0.2]
        customers.columns["segment"][flip] = np.where(customers.columns["segment"][flip] == "SME", "RETAIL", "SME")

        new_ids = np.arange(len(customers) + 1, len(customers) + 1 + max(1, scale.customers // 200))
        new_customers = customers.append(_customers(rng, new_ids))
        new_accounts = accounts.append(_accounts(rng, len(accounts) + 1, new_ids, opened_day=day_lo))
        eligible = np.concatenate([eligible, accounts.columns["account_id"][new_accounts]])

        existing = np.flatnonzero(transactions.alive[protected_tx:]) + protected_tx
        n_corr = max(1, len(existing) // 2_000)
        n_del = max(1, len(existing) // 10_000)
        picked = rng.choice(existing, n_corr + n_del, replace=False)
        corrected, deleted = np.sort(picked[:n_corr]), np.sort(picked[n_corr:])
        old = transactions.columns["amount_minor"][corrected]
        delta = np.maximum(1, np.round(old * rng.uniform(0.01, 0.1, n_corr))).astype("int64")
        delta *= np.where(rng.random(n_corr) < 0.5, -1, 1)
        new = old + delta
        transactions.columns["amount_minor"][corrected] = np.where(new < 1, old + np.abs(delta), new)
        transactions.alive[deleted] = False

        inserted = transactions.append(
            _random_transfers(
                rng,
                accounts,
                eligible,
                len(transactions) + 1,
                int(daily_rate * BATCH_DAYS),
                day_lo,
                day_lo + BATCH_DAYS,
            )
        )

        batches.append(
            {
                "customers": _emit(customers, [(OP_UPDATE, scd2), (OP_INSERT, new_customers)], lsn),
                "accounts": _emit(accounts, [(OP_INSERT, new_accounts)], lsn),
                "transactions": _emit(
                    transactions, [(OP_DELETE, deleted), (OP_UPDATE, corrected), (OP_INSERT, inserted)], lsn
                ),
            }
        )
        control.extend(_control_totals(batch, tables))

    control_totals = pa.table(
        {
            "batch": pa.array([r["batch"] for r in control], pa.int32()),
            "table": pa.array([r["table"] for r in control], pa.string()),
            "business_date": pa.array([r["business_date"] for r in control], pa.date32()),
            "row_count": pa.array([r["row_count"] for r in control], pa.int64()),
            "amount_minor_sum": pa.array([r["amount"] for r in control], pa.int64()),
            "key_checksum": pa.array([Decimal(r["ck"]) for r in control], pa.decimal128(38, 0)),
        }
    )
    return Output(batches=batches, control_totals=control_totals, mule_accounts=labels)
