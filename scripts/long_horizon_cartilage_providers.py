from __future__ import annotations

import argparse
import json
import math
import os

from rdkit import Chem

from run_long_horizon_case import CaseRun, timestamp
from long_horizon_cartilage import CASE
from long_horizon_live_providers import LiveMCP, ADMET_ENDPOINTS, content_value, endpoint_metadata, audit_admet


def discover(run):
    run.stage = "setup"
    for provider in ["retrosynthesis", "admet"]:
        client = LiveMCP(run, provider)
        result = client.exchange("tools/list", {})
        run.write(f"providers/{provider}-schema.json", result)
        print(json.dumps({"provider": provider, "tools": [t["name"] for t in result["result"]["tools"]]}), flush=True)
    run.write("providers/transport.json", {"recorded_at": timestamp(), "server": "doomx_3nd",
        "observed_hostname": "szdx-4090-23-22", "transport": "Dedicated Mac-initiated SSH process, independent of shared control masters",
        "forwards": {"19003": "127.0.0.1:9003", "19004": "127.0.0.1:9004"},
        "remote_filesystem": "read_only", "model_downloads": 0})


def properties(run, panel):
    run.stage = "15" if "round1" in panel else "17"
    client = LiveMCP(run, "admet")
    summary = []
    for row in run.read(panel):
        molecule = Chem.MolFromSmiles(row["smiles"])
        if molecule is None or Chem.MolToInchiKey(molecule) != row["inchikey"]:
            raise ValueError("Property prediction chemical identity mismatch")
        output = f"properties/admet/{row['id']}.json"
        record = client.invoke("calculate_admet_properties", {"smiles": row["smiles"], "proper_lst": ADMET_ENDPOINTS}, output)
        prediction = content_value(record)
        if set(prediction) != set(ADMET_ENDPOINTS) or any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in prediction.values()):
            raise ValueError("Incomplete or non-finite property prediction")
        summary.append({"id": row["id"], "inchikey": row["inchikey"], "prediction": prediction})
        run.write(f"properties/{panel.split('/')[-1].replace('.json', '')}-admet-summary.json", summary)
        print(json.dumps({"id": row["id"], "predicted_endpoints": len(prediction), "solubility_model_output": prediction["Solubility_AqSolDB"]}), flush=True)


def routes(run, panel):
    run.stage = "20"
    client = LiveMCP(run, "retrosynthesis")
    for row in run.read(panel):
        for tool in ["generate_routes_flash", "generate_routes_explorer"]:
            result = client.invoke(tool, {"target": row["smiles"], "starting_material": None},
                f"synthesis/{row['id']}/{tool}.json")
            print(json.dumps({"id": row["id"], "tool": tool, "returned_routes": len(content_value(result))}), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["discover", "metadata", "properties", "audit", "routes"])
    parser.add_argument("--panel", default="candidates/round1-panel.json")
    args = parser.parse_args()
    os.environ["TMPDIR"] = str(CASE / "tmp")
    run = CaseRun(CASE)
    if args.action == "properties":
        properties(run, args.panel)
    elif args.action == "routes":
        routes(run, args.panel)
    else:
        {"discover": discover, "metadata": endpoint_metadata, "audit": audit_admet}[args.action](run)


if __name__ == "__main__":
    main()
