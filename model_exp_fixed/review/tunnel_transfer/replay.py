"""Run the independent tunnel diagnostic from an extracted city, without internet access."""
import json
from pathlib import Path
from transfer import run

if __name__=="__main__":
    here=Path(__file__).resolve().parent
    city=here.parents[1]
    records=json.loads((city/"connection_manifest.json").read_bytes())["layers"]
    raw={item["source"]:city/item["carried_as"] for item in records if item.get("carried_as")}
    run(raw["mta_oct24_tunnel_hours"],raw["mta_nov24_tunnel_hours"],city/"evidence/tunnel_period_shares.csv",here)
