"""Field layout and optional CSV exports for the Chile processors."""

import csv


# Field names and types follow the NZ processors in the team's three-table country interface.
TABLE_FIELDS = {
    "data_sources": ("source_id", "source_name", "source_url", "access_method"),
    "price_series": (
        "series_id", "series_name", "source_id", "source_series_id", "country_code",
        "market_name", "market_scope", "product_family", "product", "carbon_group",
        "original_grade", "octane_value", "octane_system", "ethanol_label",
        "currency", "unit", "frequency", "price_type",
    ),
    "price_observations": ("series_id", "month", "value", "source_updated_at", "fetched_at"),
}


def write_tables(output_dir, result, tables):
    """Export only the requested tables, using the same headers as the NZ example."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for table in tables:
        with (output_dir / f"{table}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=TABLE_FIELDS[table])
            writer.writeheader()
            writer.writerows(result[table])
