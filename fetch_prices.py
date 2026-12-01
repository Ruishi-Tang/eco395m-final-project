import requests
from pathlib import Path

eia_url="https://api.eia.gov/v2/petroleum/pri/spt/data/"

def save_raw_responses(eia_content, bls_content):
    """Save the EIA and BLS response bytes as two JSON files in data/raw/."""
    raw_dir=Path("data/raw")
    raw_dir.mkdir(parents=True, exist_ok=True)

    (raw_dir/"eia_brent.json").write_bytes(eia_content)
    (raw_dir/"bls_ppi.json").write_bytes(bls_content)

eia_params={
    "api_key": "DEMO_KEY",
    "frequency": "monthly",
    "data[0]": "value",
    "facets[series][]": "RBRTE",
    "start": "2020-01",
    "end": "2023-12",
    "length": 100,
}

eia_response=requests.get(eia_url, params=eia_params, timeout=20)
print("EIA HTTP status:", eia_response.status_code)
eia_response.raise_for_status()

eia_data=eia_response.json()
eia_rows=eia_data["response"]["data"]

print("EIA rows:", len(eia_rows))
print("One EIA record:", eia_rows[0])

bls_url="https://api.bls.gov/publicAPI/v2/timeseries/data/"

bls_payload={
    "seriesid": [
        "PCU3241103241101",
        "WPU02",
        "WPU071201",
        "PCU3256113256114",
        "WPU0614",
        "WPU06751501",
    ],
    "startyear": "2020",
    "endyear": "2023",
    "annualaverage": False,
}

bls_response=requests.post(bls_url, json=bls_payload, timeout=20)
print("BLS HTTP status:", bls_response.status_code)
bls_response.raise_for_status()

bls_data=bls_response.json()
if bls_data["status"]!="REQUEST_SUCCEEDED":
    raise ValueError(bls_data["message"])

for series in bls_data["Results"]["series"]:
    print(series["seriesID"], len(series["data"]))

save_raw_responses(eia_response.content, bls_response.content)
print("Saved both API responses in data/raw.")