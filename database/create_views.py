from sqlalchemy import text

VIEW_SQL = """
CREATE OR REPLACE VIEW energy.v_monthly_prices AS
WITH joined AS (
    SELECT s.*, p.month, p.value, p.source_updated_at, p.fetched_at,
           d.source_name, d.source_url,
           CASE WHEN s.currency = 'USD' THEN 1::NUMERIC
                ELSE e.exchange_rate_to_usd END AS exchange_rate_to_usd,
           CASE WHEN s.currency = 'USD' THEN NULL
                ELSE e.source_id END AS exchange_rate_source_id,
           CASE
               WHEN s.product = 'gasoline' THEN 'litre'
               WHEN s.product = 'crude_oil' THEN 'barrel'
               WHEN s.product = 'natural_gas' THEN 'MMBtu'
               WHEN s.product IN ('propane', 'butanes', 'n_butane',
                                  'isobutane', 'ethane', 'lng',
                                  'natural_gas_gaseous') THEN 'kg'
               ELSE NULL
           END AS standard_unit
    FROM energy.price_observations AS p
    JOIN energy.price_series AS s ON s.series_id = p.series_id
    JOIN energy.data_sources AS d ON d.source_id = s.source_id
    LEFT JOIN energy.exchange_rates AS e
        ON e.currency = s.currency AND e.rate_date = p.month
), converted AS (
    SELECT joined.*,
           CASE
               WHEN unit = standard_unit THEN 1::NUMERIC
               WHEN standard_unit = 'litre' AND unit = 'US_gallon'
                   THEN 3.785411784::NUMERIC
               WHEN standard_unit = 'barrel' AND unit = 'kL'
                   THEN 1000::NUMERIC / 158.987294928::NUMERIC
               WHEN standard_unit = 'MMBtu' AND unit = 'GJ'
                   THEN 1::NUMERIC / 1.05505585262::NUMERIC
               WHEN standard_unit = 'MMBtu' AND unit = 'MWh'
                   THEN 3.6::NUMERIC / 1.05505585262::NUMERIC
               -- Project assumption for Chile LNG, not measured monthly heat content.
               WHEN series_id = 'CL_natural_gas_LNG_import_CIF'
                    AND country_code = 'CL'
                    AND standard_unit = 'MMBtu' AND unit = 'tonne'
                   THEN 52.54::NUMERIC
               WHEN standard_unit = 'kg' AND unit = 'tonne'
                   THEN 1000::NUMERIC
               ELSE NULL
           END AS unit_conversion_factor
    FROM joined
)
SELECT series_id, series_name, country_code, product_family, product,
       carbon_group, original_grade,
       octane_value AS octane_specification, octane_system, ethanol_label,
       month, value, currency, unit, exchange_rate_to_usd,
       value * exchange_rate_to_usd AS value_usd,
       standard_unit, unit_conversion_factor,
       value * exchange_rate_to_usd / unit_conversion_factor
           AS value_usd_standard_unit,
       price_type, source_id, source_name, source_url,
       exchange_rate_source_id, source_updated_at, fetched_at
FROM converted;
"""


def create_views(engine):
    """Create the original-grade view and retire its legacy mapping table."""
    with engine.begin() as connection:
        legacy_view = connection.execute(text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'energy'
                  AND table_name = 'v_monthly_prices'
                  AND column_name = 'normalized_grade'
            )
        """)).scalar_one()
        # PostgreSQL cannot remove a view column with CREATE OR REPLACE.
        if legacy_view:
            connection.execute(text("DROP VIEW energy.v_monthly_prices"))
        connection.execute(text(VIEW_SQL))
        connection.execute(text("DROP TABLE IF EXISTS energy.gasoline_grade_mapping"))
