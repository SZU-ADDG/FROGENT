from __future__ import annotations

import argparse
import ast
import csv
import io
import itertools
import json
import math
from pathlib import Path

import httpx
from httpx_sse import EventSource
from rdkit import Chem
from rdkit.Chem import rdChemReactions

from run_long_horizon_case import CaseRun, ROOT, timestamp


PORTS = {"fraggen": 19002, "retrosynthesis": 19003, "admet": 19004}
ADMET_ENDPOINTS = ["Solubility_AqSolDB", "Caco2_Wang", "PAMPA_NCATS", "Pgp_Broccatelli",
                   "Clearance_Hepatocyte_AZ", "Clearance_Microsome_AZ", "hERG", "AMES",
                   "DILI", "CYP3A4_Veith", "CYP2D6_Veith", "PPBR_AZ"]


class LiveMCP:
    def __init__(self, run, provider):
        self.run, self.provider = run, provider
        self.url = f"http://127.0.0.1:{PORTS[provider]}/mcp/"
        self.client = httpx.Client(trust_env=False, timeout=httpx.Timeout(None, connect=15))
        self.session = None
        self.identifier = 0
        self.exchange("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                     "clientInfo": {"name": "frogent-long-horizon", "version": "1"}})
        if not self.session:
            raise ValueError("MCP initialization did not return a session")
        self.exchange("notifications/initialized", {})

    def exchange(self, method, parameters):
        self.identifier += 1
        payload = {"jsonrpc": "2.0", "method": method, "params": parameters}
        if not method.startswith("notifications/"):
            payload["id"] = self.identifier
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        def execute():
            with self.client.stream("POST", self.url, json=payload, headers=headers) as response:
                response.raise_for_status()
                self.session = response.headers.get("mcp-session-id", self.session)
                if response.status_code == 202:
                    return None
                if response.headers.get("content-type", "").startswith("application/json"):
                    return json.loads(response.read())
                messages = [json.loads(event.data) for event in EventSource(response).iter_sse() if event.data]
                if not messages:
                    raise ValueError("MCP returned no response message")
                return messages[-1]
        result = self.run.call(f"mcp.{method}", {"provider": self.provider, "parameters": parameters},
                               execute, category="transport")
        if result is not None and "error" in result:
            raise ValueError(f"MCP protocol error: {result['error']}")
        return result

    def invoke(self, tool, arguments, output):
        if (self.run.directory / output).exists():
            return self.run.read(output)
        result = self.run.call(f"{self.provider}.{tool}", arguments,
            lambda: self.exchange("tools/call", {"name": tool, "arguments": arguments}), category="remote_tool")
        self.run.write(output, {"provider": self.provider, "tool": tool, "arguments": arguments,
                                "recorded_at": timestamp(), "response": result})
        if result["result"].get("isError"):
            raise RuntimeError(f"{tool} returned an error; raw response is preserved in {output}")
        return self.run.read(output)


def content_value(record):
    result = record["response"]["result"]
    if "structuredContent" in result:
        structured = result["structuredContent"]
        return structured.get("result", structured) if isinstance(structured, dict) else structured
    blocks = [item["text"] for item in result["content"] if item["type"] == "text"]
    if len(blocks) != 1:
        raise ValueError("Expected exactly one text content block")
    return json.loads(blocks[0])


def discover(run):
    run.stage = "setup"
    run.write("providers/transport.json", {"recorded_at": timestamp(), "server": "doomx_3nd",
        "transport": "Mac-initiated SSH local forwards to existing streamable-HTTP MCP services",
        "ports": PORTS, "remote_filesystem": "read_only", "model_downloads": 0})
    for provider in PORTS:
        client = LiveMCP(run, provider)
        result = client.exchange("tools/list", {})
        run.write(f"providers/{provider}-schema.json", result)
        print(json.dumps({"provider": provider, "tools": [tool["name"] for tool in result["result"]["tools"]]}), flush=True)


def admet(run, panel):
    run.stage = "14"
    client = LiveMCP(run, "admet")
    summary = []
    for candidate in run.read(panel):
        molecule = Chem.MolFromSmiles(candidate["smiles"])
        if molecule is None or Chem.MolToInchiKey(molecule) != candidate["inchikey"]:
            raise ValueError("ADMET input identity differs from the validated candidate")
        output = f"properties/admet/{candidate['id']}.json"
        record = client.invoke("calculate_admet_properties",
            {"smiles": candidate["smiles"], "proper_lst": ADMET_ENDPOINTS}, output)
        values = content_value(record)
        if set(values) != set(ADMET_ENDPOINTS) or any(not isinstance(x, (int, float)) or not math.isfinite(x) for x in values.values()):
            raise ValueError(f"Incomplete or non-finite ADMET outputs for {candidate['id']}")
        summary.append({"id": candidate["id"], "inchikey": candidate["inchikey"], "prediction": values})
        run.write(f"properties/{Path(panel).stem}-admet-summary.json", summary)
        print(json.dumps({"id": candidate["id"], "predicted_endpoints": len(values),
                          "solubility_model_output": values["Solubility_AqSolDB"], "hERG_model_output": values["hERG"]}), flush=True)


def endpoint_metadata(run):
    run.stage = "14"
    text = run.command("admet.metadata.readonly", ["ssh", "-o", "BatchMode=yes", "doomx_3nd", "cat",
        "/work/pqh/projects/agent/mcp-toolset/admet_ai/admet_ai/resources/data/admet.csv"])
    rows = [row for row in csv.DictReader(io.StringIO(text)) if row["id"] in ADMET_ENDPOINTS]
    if len(rows) != len(ADMET_ENDPOINTS):
        raise ValueError("ADMET endpoint metadata is incomplete")
    run.write("properties/endpoint-metadata.json", rows)
    print(json.dumps(rows), flush=True)


def audit_admet(run):
    run.stage = "14"
    metadata = {row["id"]: row for row in run.read("properties/endpoint-metadata.json")}
    invalid, valid = [], 0
    for path in sorted((run.directory / "properties/admet").glob("*.json")):
        record = json.loads(path.read_text())
        for endpoint, value in content_value(record).items():
            info = metadata[endpoint]
            inside = float(info["minimum"]) <= value <= float(info["maximum"])
            valid += inside
            if not inside:
                invalid.append({"id": path.stem, "endpoint": endpoint, "value": value,
                                "units": info["units"], "allowed_range": [info["minimum"], info["maximum"]]})
    run.write("properties/admet-range-audit.json", {"recorded_at": timestamp(), "valid_endpoint_outputs": valid,
        "out_of_range": invalid, "policy": "Preserve raw values; exclude out-of-range predictions from ranking. Do not clip or interpret negative clearance as biological benefit.",
        "screening_interpretation": "Classification outputs are model screening signals, not calibrated individual risk. ADMET-AI point estimates have no case-specific uncertainty estimate. Small endpoint differences do not establish improvement."})
    print(json.dumps({"valid": valid, "out_of_range": invalid}), flush=True)


def retrosynthesis(run, panel):
    run.stage = "17"
    client = LiveMCP(run, "retrosynthesis")
    for candidate in run.read(panel):
        for tool in ("generate_routes_flash", "generate_routes_explorer"):
            record = client.invoke(tool, {"target": candidate["smiles"], "starting_material": None},
                                   f"synthesis/{candidate['id']}/{tool}.json")
            value = content_value(record)
            print(json.dumps({"id": candidate["id"], "tool": tool, "returned_routes": len(value)}), flush=True)


def analyze_routes(run, output_path="synthesis/reaction-replays.json"):
    run.stage = "17"
    templates = {
        "Suzuki_graph_transform": rdChemReactions.ReactionFromSmarts("[c:1]-[Cl,Br,I].[c:2]-[B](-[O])-[O]>>[c:1]-[c:2]"),
        "Boc_deprotection_graph_transform": rdChemReactions.ReactionFromSmarts("[N:1]-[C](=[O])-[O]-[C]([CH3])([CH3])[CH3]>>[NH:1]"),
        "aryl_ether_SNAr_graph_transform": rdChemReactions.ReactionFromSmarts("[c:1]-[F,Cl,Br].[O;H1:2]-[C:3]>>[c:1]-[O:2]-[C:3]")}
    records = []
    for path in sorted((run.directory / "synthesis").glob("*/*.json")):
        if path.name not in {"generate_routes_flash.json", "generate_routes_explorer.json"}:
            continue
        record = json.loads(path.read_text())
        expected = Chem.MolToInchiKey(Chem.MolFromSmiles(record["arguments"]["target"]))
        routes = content_value(record)
        for route_id, encoded in routes.items():
            transformations = ast.literal_eval(encoded.strip("`"))
            steps = []
            for encoded_step in transformations:
                encoded_product, encoded_precursors = encoded_step.split("->", 1)
                product_smiles, precursor_smiles = ast.literal_eval(encoded_product), ast.literal_eval(encoded_precursors)
                product, precursors = Chem.MolFromSmiles(product_smiles), Chem.MolFromSmiles(precursor_smiles)
                if product is None or precursors is None:
                    raise ValueError("Returned retrosynthetic route contains invalid chemical species")
                expected_step = Chem.MolToInchiKey(product)
                fragments = Chem.GetMolFrags(precursors, asMols=True)
                replay = []
                for name, reaction in templates.items():
                    recovered = False
                    matched = False
                    connectivity_recovered = False
                    stereo_mismatches = []
                    for inputs in itertools.permutations(fragments, reaction.GetNumReactantTemplates()):
                        if not all(molecule.HasSubstructMatch(reaction.GetReactantTemplate(index)) for index, molecule in enumerate(inputs)):
                            continue
                        matched = True
                        for products in reaction.RunReactants(inputs):
                            for proposed in products:
                                Chem.SanitizeMol(proposed)
                                key = Chem.MolToInchiKey(proposed)
                                recovered |= key == expected_step
                                connectivity_recovered |= key.split("-")[0] == expected_step.split("-")[0]
                                if key != expected_step and key.split("-")[0] == expected_step.split("-")[0]:
                                    stereo_mismatches.append({"product_smiles": Chem.MolToSmiles(proposed), "inchikey": key})
                    if matched:
                        replay.append({"template": name, "expected_product_graph_recovered": recovered,
                                       "connectivity_recovered": connectivity_recovered,
                                       "same_connectivity_different_stereochemistry": stereo_mismatches})
                steps.append({"product": product_smiles, "precursors": [Chem.MolToSmiles(item) for item in fragments],
                              "product_inchikey": expected_step, "templates_tested": replay,
                              "expected_product_graph_recovered": any(item["expected_product_graph_recovered"] for item in replay)})
            records.append({"id": path.parent.name, "tool": record["tool"], "route_id": route_id,
                            "root_exact_identity": bool(steps) and steps[0]["product_inchikey"] == expected,
                            "steps": steps, "all_steps_replayed_by_scoped_templates": bool(steps) and all(item["expected_product_graph_recovered"] for item in steps)})
    result = {"recorded_at": timestamp(), "routes": records,
        "route_count": len(records), "root_exact_identity_count": sum(item["root_exact_identity"] for item in records),
        "step_count": sum(len(item["steps"]) for item in records),
        "recovered_step_count": sum(step["expected_product_graph_recovered"] for item in records for step in item["steps"]),
        "interpretation": "RDKit validates chemical graphs and replays only three declared reaction transforms. Catalysts, reagents, yield, chemoselectivity, building-block availability, and a complete synthesis from purchasable starting materials are not established."}
    run.write(output_path, result)
    print(json.dumps({key: value for key, value in result.items() if key != "routes"}), flush=True)


def repair_precursor_stereo(run, input_path="synthesis/reaction-replays.json", output_path="synthesis/precursor-stereo-repairs.json"):
    run.stage = "17"
    evidence = run.read(input_path)
    reaction = rdChemReactions.ReactionFromSmarts("[c:1]-[Cl,Br,I].[c:2]-[B](-[O])-[O]>>[c:1]-[c:2]")
    unique = {}
    for route in evidence["routes"]:
        for index, step in enumerate(route["steps"], 1):
            if not any(item["template"] == "Suzuki_graph_transform" and item["same_connectivity_different_stereochemistry"]
                       for item in step["templates_tested"]):
                continue
            key = (step["product_inchikey"], tuple(sorted(step["precursors"])))
            unique.setdefault(key, {"step": step, "sources": []})["sources"].append(
                {"id": route["id"], "tool": route["tool"], "route_id": route["route_id"], "step": index})
    repairs = []
    for entry in unique.values():
        step = entry["step"]
        def search():
            reactants = [Chem.MolFromSmiles(smiles) for smiles in step["precursors"]]
            solutions = []
            for molecule_index, molecule in enumerate(reactants):
                for atom in molecule.GetAtoms():
                    if atom.GetChiralTag() not in {Chem.ChiralType.CHI_TETRAHEDRAL_CW, Chem.ChiralType.CHI_TETRAHEDRAL_CCW}:
                        continue
                    changed = Chem.Mol(molecule)
                    changed.GetAtomWithIdx(atom.GetIdx()).InvertChirality()
                    Chem.AssignStereochemistry(changed, cleanIt=True, force=True)
                    trial = list(reactants)
                    trial[molecule_index] = changed
                    for ordered in itertools.permutations(trial, 2):
                        if not all(item.HasSubstructMatch(reaction.GetReactantTemplate(i)) for i, item in enumerate(ordered)):
                            continue
                        for products in reaction.RunReactants(ordered):
                            product = products[0]
                            Chem.SanitizeMol(product)
                            if Chem.MolToInchiKey(product) == step["product_inchikey"]:
                                solutions.append({"original_precursor": Chem.MolToSmiles(molecule),
                                    "proposed_corrected_precursor": Chem.MolToSmiles(changed), "atom_index": atom.GetIdx(),
                                    "original_CIP": atom.GetProp("_CIPCode") if atom.HasProp("_CIPCode") else None,
                                    "corrected_CIP": changed.GetAtomWithIdx(atom.GetIdx()).GetProp("_CIPCode"),
                                    "forward_product": Chem.MolToSmiles(product), "exact_product_inchikey": step["product_inchikey"]})
            return list({(item["proposed_corrected_precursor"], item["exact_product_inchikey"]): item for item in solutions}.values())
        solutions = run.call("retrosynthesis.check_precursor_stereochemical_repair",
            {"expected_product": step["product_inchikey"], "precursors": step["precursors"]}, search)
        repairs.append({"sources": entry["sources"], "original_step": step, "repair_proposals": solutions})
    run.write(output_path, {"recorded_at": timestamp(), "unique_transforms": len(repairs),
        "repaired_transforms": sum(bool(item["repair_proposals"]) for item in repairs), "repairs": repairs,
        "interpretation": "Original model routes remain unchanged. These new graph-level proposals replace a remote precursor stereoisomer and regenerate the exact target stereochemical graph. Reaction conditions, yield and precursor preparation remain unverified."})
    print(json.dumps({"unique_transforms": len(repairs), "repaired_transforms": sum(bool(item["repair_proposals"]) for item in repairs)}), flush=True)


def fraggen(run):
    run.stage = "10"
    parent = run.read("structures/6SWN/binding.json")
    fragment = Chem.MolFromSmiles(parent["smiles"].removesuffix("c1ccccc1") + "c1ccc(*)cc1")
    dummy = [atom.GetIdx() for atom in fragment.GetAtoms() if atom.GetAtomicNum() == 0]
    if len(dummy) != 1:
        raise ValueError("Expected one defined para growth vector")
    restored = Chem.DeleteSubstructs(fragment, Chem.MolFromSmarts("[#0]"))
    Chem.SanitizeMol(restored)
    if Chem.MolToInchiKey(restored) != parent["inchikey"]:
        raise ValueError("Fragment generation changed the parent stereochemical graph")
    smiles = Chem.MolToSmiles(fragment, rootedAtAtom=dummy[0])
    if not smiles.startswith("*"):
        raise ValueError("FragGen attachment point must be at the start")
    run.write("candidates/fraggen-input.json", {"recorded_at": timestamp(), "fragments": [smiles],
        "rationale": "Explore the para phenyl growth vector while retaining the GSK778 anchor, pyrrolidine motif, and both stereocenters. Screen added mass, chemical identity, and pocket placement before advancing.",
        "scope": "Fragment-conditioned generation; no pocket coordinates supplied to this provider."})
    result = LiveMCP(run, "fraggen").invoke("generate_smiles_from_fragments", {"fragments": [smiles]},
                                              "candidates/fraggen-raw.json")
    print(json.dumps(result, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["discover", "admet", "retrosynthesis", "fraggen", "endpoint-metadata", "audit-admet", "analyze-routes", "repair-stereo"])
    parser.add_argument("--panel", default="candidates/characterization.json")
    parser.add_argument("--analysis-output", default="synthesis/reaction-replays.json")
    parser.add_argument("--analysis-input", default="synthesis/reaction-replays.json")
    parser.add_argument("--repair-output", default="synthesis/precursor-stereo-repairs.json")
    parser.add_argument("--run-root", type=Path, default=ROOT / "runtime/long_horizon/brd4-bd1-20261214")
    arguments = parser.parse_args()
    run = CaseRun(arguments.run_root)
    if arguments.action in {"discover", "fraggen", "endpoint-metadata", "audit-admet", "analyze-routes", "repair-stereo"}:
        {"discover": discover, "fraggen": fraggen, "endpoint-metadata": endpoint_metadata,
         "audit-admet": lambda run: run.call("admet.check_endpoint_ranges", {}, lambda: audit_admet(run)),
         "analyze-routes": lambda run: run.call("retrosynthesis.replay_scoped_graph_transforms", {"output": arguments.analysis_output}, lambda: analyze_routes(run, arguments.analysis_output)),
         "repair-stereo": lambda run: repair_precursor_stereo(run, arguments.analysis_input, arguments.repair_output)}[arguments.action](run)
    else:
        {"admet": admet, "retrosynthesis": retrosynthesis}[arguments.action](run, arguments.panel)


if __name__ == "__main__":
    main()
