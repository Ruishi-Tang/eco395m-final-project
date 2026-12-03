import json
from pathlib import Path

import pandas as pd

def read_api_json(path):
    """Read a JSON file at the given path and return its data as a dictionary."""
    return json.loads(path.read_text(encoding="utf-8"))


raw_dir=Path("data/raw")
eia=read_api_json(raw_dir / "eia_brent.json")
bls=read_api_json(raw_dir / "bls_ppi.json")

rows=[]

for item in eia["response"]["data"]:
    month=item["period"] + "-01"
    rows.append(("MCOILBRENTEU", month, item["value"]))

monthly_periods={f"M{number:02d}" for number in range(1, 13)}

for series in bls["Results"]["series"]:
    for item in series["data"]:
        period=item["period"]
        if period in monthly_periods:
            month=f"{item['year']}-{period[1:]}-01"
            rows.append((series["seriesID"], month, item["value"]))

prices=pd.DataFrame(rows, columns=["series_id", "month", "value"])

prices["month"]=pd.to_datetime(
    prices["month"], format="%Y-%m-%d", errors="coerce"
)
prices["value"]=pd.to_numeric(prices["value"], errors="coerce")

if prices.isna().any().any():
    raise ValueError("A date or value is missing or invalid.")
if prices["value"].isin([float("inf"), -float("inf")]).any():
    raise ValueError("A value is not finite.")
if prices.duplicated(["series_id", "month"]).any():
    raise ValueError("A series contains a duplicate month.")

expected_ids={
    "MCOILBRENTEU",
    "PCU3241103241101",
    "WPU02",
    "WPU071201",
    "PCU3256113256114",
    "WPU0614",
    "WPU06751501",
}
expected_months=set(pd.date_range("2020-01-01", "2023-12-01", freq="MS"))

if set(prices["series_id"])!=expected_ids:
    raise ValueError("Check which series were returned.")

for series_id, group in prices.groupby("series_id"):
    if set(group["month"])!=expected_months:
        raise ValueError(f"Check the dates for {series_id}.")

baseline=prices.loc[prices["month"]==pd.Timestamp("2022-01-01")]
if (baseline["value"]<=0).any():
    raise ValueError("A January 2022 baseline is not positive.")

prices=prices.sort_values(["series_id", "month"])
output_dir=Path("data/processed")
output_dir.mkdir(parents=True, exist_ok=True)

prices.to_csv(
    output_dir / "monthly_prices.csv",
    index=False,
    date_format="%Y/%m/%d",
)

quality=prices.groupby("series_id")["month"].agg(
    months="size", first_month="min", last_month="max"
)
quality.to_csv(output_dir / "quality_check.csv")

print(quality.to_string())
print(f"Saved {len(prices)} clean monthly observations.")