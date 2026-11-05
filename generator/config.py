from dataclasses import dataclass


@dataclass(frozen=True)
class Scale:
    customers: int
    transactions: int
    mule_networks: int
    change_batches: int = 3


SCALES = {
    "small": Scale(customers=10_000, transactions=500_000, mule_networks=200),
    "medium": Scale(customers=100_000, transactions=5_000_000, mule_networks=2_000),
    "large": Scale(customers=1_000_000, transactions=50_000_000, mule_networks=20_000),
}
