"""Descriptive, calendar-aligned oil-price correlations."""

import pandas as pd


def correlation_stats(pair):
    """Return descriptive Pearson/rank correlations for complete monthly pairs."""
    pair = pair.dropna().sort_index()
    n = len(pair)
    status = "ok"
    if n < 3:
        status = "fewer_than_three_pairs"
    elif (pair.nunique() < 2).any():
        status = "constant_series"
    pearson = spearman = float("nan")
    if status == "ok":
        pearson = pair.iloc[:, 0].corr(pair.iloc[:, 1])
        ranks = pair.rank(method="average")
        spearman = ranks.iloc[:, 0].corr(ranks.iloc[:, 1])
    return {
        "n_pairs": n,
        "first_pair_month": pair.index.min() if n else pd.NaT,
        "last_pair_month": pair.index.max() if n else pd.NaT,
        "pearson_r": pearson, "spearman_r": spearman, "status": status,
    }


def analyze_correlations(changes, benchmark="MCOILBRENTEU"):
    """Return same-month Pearson/Spearman coefficients and complete-pair counts."""
    if benchmark not in set(changes["series_id"]):
        raise ValueError("Include Brent in the requested series for correlations.")
    if not set(changes["series_id"]) - {benchmark}:
        raise ValueError("Include at least one downstream series for correlations.")
    metadata = changes.drop_duplicates("series_id").set_index("series_id")
    results = []
    for metric in ("mom_pct", "yoy_pct"):
        wide = changes.pivot(index="month", columns="series_id", values=metric)
        for series_id in sorted(set(wide.columns) - {benchmark}):
            pair = wide[[benchmark, series_id]].dropna().sort_index()
            results.append({
                "series_id": series_id,
                "series_name": metadata.loc[series_id, "series_name"],
                "scope": metadata.loc[series_id, "scope"], "metric": metric,
                **correlation_stats(pair),
            })
    return pd.DataFrame(results)
