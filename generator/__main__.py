import argparse
from pathlib import Path

import pyarrow.parquet as pq

from generator.config import SCALES
from generator.core_banking import Output, generate


def write(output: Output, out: Path) -> None:
    for batch, tables in enumerate(output.batches):
        for name, table in tables.items():
            path = out / "bronze" / "core_banking" / name / f"batch_{batch:04d}.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            pq.write_table(table, path)
    (out / "control").mkdir(parents=True, exist_ok=True)
    pq.write_table(output.control_totals, out / "control" / "control_totals.parquet")
    (out / "ground_truth").mkdir(parents=True, exist_ok=True)
    pq.write_table(output.mule_accounts, out / "ground_truth" / "mule_accounts.parquet")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the synthetic core banking source as CDC batches.")
    parser.add_argument("--scale", choices=sorted(SCALES), default="small")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("data/generated"))
    args = parser.parse_args()
    write(generate(SCALES[args.scale], args.seed), args.out)


if __name__ == "__main__":
    main()
