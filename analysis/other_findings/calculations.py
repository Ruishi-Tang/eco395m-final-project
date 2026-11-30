"""Exploratory downstream changes during rising and falling oil prices."""

import pandas as pd


def summarize_oil_direction(changes, benchmark="MCOILBRENTEU"):
    """Describe product MoM within oil-up/down/unchanged months, without causality."""
    wide = changes.pivot(index="month", columns="series_id", values="mom_pct")
    if benchmark not in wide:
        raise ValueError("Include Brent for the oil-direction comparison.")
    if not set(wide.columns) - {benchmark}:
        raise ValueError("Include at least one downstream series for the comparison.")
    names = changes.drop_duplicates("series_id").set_index("series_id")["series_name"]
    rows = []
    for series_id in sorted(set(wide.columns) - {benchmark}):
        pair = wide[[benchmark, series_id]].dropna()
        for label, selected in (
            ("oil_up", pair[benchmark].gt(0)),
            ("oil_down", pair[benchmark].lt(0)),
            ("oil_unchanged", pair[benchmark].eq(0)),
        ):
            subset = pair.loc[selected]
            product = subset[series_id]
            rows.append({
                "series_id": series_id, "series_name": names.loc[series_id],
                "oil_direction": label, "n_pairs": len(subset),
                "mean_oil_mom_pct": subset[benchmark].mean(),
                "mean_product_mom_pct": product.mean(),
                "median_product_mom_pct": product.median(),
                "product_up_months": int(product.gt(0).sum()),
                "product_up_share_pct": product.gt(0).mean() * 100,
            })
    return pd.DataFrame(rows)
