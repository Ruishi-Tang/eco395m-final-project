import argparse
from pathlib import Path

from database.initialize_database import create_database_engine
from database.create_tables import create_tables
from database.create_views import create_views
from database.load_data import load_processed_directory


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def setup_database(processed_dir=None):
    """Create tables, load saved CSVs, and create the integrated view."""
    if processed_dir is None:
        directory = PROJECT_ROOT / "data" / "processed"
    else:
        directory = Path(processed_dir)

    engine = create_database_engine()

    try:
        create_tables(engine)

        counts = load_processed_directory(
            engine,
            directory,
        )

        create_views(engine)

        for table, count in counts.items():
            print(
                f"energy.{table}: "
                f"{count} input records loaded"
            )

        print("Created energy.v_monthly_prices")

    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--processed-dir",
        type=Path,
        default=None,
    )

    args = parser.parse_args()

    setup_database(
        processed_dir=args.processed_dir
    )