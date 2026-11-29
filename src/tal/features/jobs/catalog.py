"""Validate and add curated ATS boards from a CSV file to the shared catalogue."""

import argparse
import asyncio
import csv
from pathlib import Path

from tal.db.session import SessionFactory
from tal.features.jobs.service import register_catalog_board


async def import_catalog(csv_path: Path) -> tuple[int, int]:
    accepted = failed = 0
    with csv_path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            try:
                board_url = row.get("board_url")
                company_name = row.get("company_name")
                if not board_url or not company_name:
                    raise ValueError("Both company_name and board_url are required")
                async with SessionFactory() as session:
                    board = await register_catalog_board(session, board_url, company_name)
                print(f"accepted {board.provider}/{board.slug}: {board.company_name}")
                accepted += 1
            except ValueError as error:
                print(f"rejected {row}: {error}")
                failed += 1
    return accepted, failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path, help="CSV with company_name and board_url columns")
    args = parser.parse_args()
    accepted, failed = asyncio.run(import_catalog(args.csv_file))
    print(f"accepted={accepted} rejected={failed}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
