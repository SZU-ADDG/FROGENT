from __future__ import annotations

import itertools
import json

from rdkit import Chem
from rdkit.Chem import rdChemReactions, rdMolDescriptors

from run_long_horizon_case import CaseRun, ROOT, timestamp


TRANSFORMS = {
    "primary_arylamine_amide_coupling": "[C:1](=[O:2])[O;H1].[N;H2:3]>>[C:1](=[O:2])[NH:3]",
    "alkyl_ester_hydrolysis": "[C:1](=[O:2])[O:3][C]>>[C:1](=[O:2])[OH:3]",
    "aryl_nitro_reduction": "[c:1][N+:2](=[O])[O-]>>[c:1][NH2+0:2]",
    "lactam_N_methylation": "[nH:1].[CH3:2][I,Br,Cl]>>[n:1][CH3:2]",
    "heteroaryl_O_primary_alkylation": "[O;H1:1][c:2].[C;H2:3][I,Br,Cl]>>[O:1]([c:2])[CH2:3]",
}


def replay(step, reactions):
    expected = Chem.MolToInchiKey(Chem.MolFromSmiles(step["product"]))
    fragments = [Chem.MolFromSmiles(smiles) for smiles in step["precursors"]]
    evidence = []
    for name, reaction in reactions.items():
        if reaction.GetNumReactantTemplates() != len(fragments):
            continue
        products = set()
        invalid_products = []
        for inputs in itertools.permutations(fragments, reaction.GetNumReactantTemplates()):
            if not all(molecule.HasSubstructMatch(reaction.GetReactantTemplate(index))
                       for index, molecule in enumerate(inputs)):
                continue
            for group in reaction.RunReactants(inputs):
                for product in group:
                    status = Chem.SanitizeMol(product, catchErrors=True)
                    if status != Chem.SanitizeFlags.SANITIZE_NONE:
                        invalid_products.append(str(status))
                        continue
                    products.add(Chem.MolToInchiKey(product))
        if products or invalid_products:
            evidence.append({"transform": name, "exact_product_recovered": expected in products,
                "generated_product_keys": sorted(products), "invalid_product_sanitization": invalid_products})
    return {"product": step["product"], "precursors": step["precursors"],
        "expected_inchikey": expected, "transforms": evidence,
        "exact_product_recovered": any(row["exact_product_recovered"] for row in evidence)}


def main():
    run = CaseRun(ROOT / "runtime/long_horizon/brd4-bd1-20261214")
    run.stage = "17"
    reactions = {name: rdChemReactions.ReactionFromSmarts(smarts) for name, smarts in TRANSFORMS.items()}
    routes = [row for row in run.read("synthesis/reaction-replays-final.json")["routes"]
              if row["id"] == "trio_08_assigned"]
    def inspect():
        return [{"tool": row["tool"], "route_id": row["route_id"],
                 "steps": [replay(step, reactions) for step in row["steps"]]} for row in routes]
    audits = run.call("retrosynthesis.verify_new_scaffold_transforms", {
        "target": "trio_08_assigned", "transform_smarts": TRANSFORMS,
        "scope": "Five additional graph transforms selected after inspecting the new routes; separate from the original three-transform audit."}, inspect)
    failures = [{"tool": route["tool"], "route_id": route["route_id"], "step": index, **step}
                for route in audits for index, step in enumerate(route["steps"], 1)
                if not step["exact_product_recovered"]]
    repairs = []
    for failure in failures:
        if failure["tool"] != "generate_routes_explorer" or failure["route_id"] != "routes 4" or failure["step"] != 3:
            continue
        corrected = {"product": failure["product"], "precursors": [
            "O=c1ccc2ccc([N+](=O)[O-])cc2[nH]1", "CI"]}
        evidence = run.call("retrosynthesis.verify_constitutional_precursor_repair", corrected,
                            lambda: replay(corrected, reactions))
        repairs.append({"source": {key: failure[key] for key in ("tool", "route_id", "step")},
            "original_precursors": failure["precursors"], "proposed_repair": evidence,
            "reason": "The proposed methylation precursor contains a different heteroaromatic ring and lacks the target nitro group. Methyl iodide alone cannot perform those skeletal and functional-group changes. The corrected nitroquinolinone precursor also appears in Explorer route 1.",
            "precursor_formulas": [rdMolDescriptors.CalcMolFormula(Chem.MolFromSmiles(smiles)) for smiles in failure["precursors"]],
            "target_formula": rdMolDescriptors.CalcMolFormula(Chem.MolFromSmiles(failure["product"]))})
    report = {"recorded_at": timestamp(), "target": "trio_08_assigned", "route_count": len(audits),
        "step_count": sum(len(row["steps"]) for row in audits),
        "recovered_step_count": sum(step["exact_product_recovered"] for row in audits for step in row["steps"]),
        "transform_smarts": TRANSFORMS, "routes": audits, "failures": failures, "repair_proposals": repairs,
        "expert_review": ["The acid/aniline disconnection is chemically coherent at graph level across all seven entries.",
            "Ester hydrolysis, nitro reduction and alkylation steps require experimental conditions and chemoselectivity assessment, including N/O competition in quinolinone and pyrazolone-type precursors.",
            "Availability and preparation of the advanced heterocyclic starting materials remain unresolved; the model routes do not establish a complete synthesis from verified purchasable reagents."],
        "interpretation": "Scoped forward-graph verification and main-agent chemical review, not an experimental reaction-success rate. Original provider routes remain unchanged; the constitutional correction is a new local proposal."}
    run.write("synthesis/trio-scaffold-route-audit.json", report)
    print(json.dumps({key: report[key] for key in ("route_count", "step_count", "recovered_step_count", "failures", "repair_proposals")}, indent=2), flush=True)
    if len(failures) != 1 or len(repairs) != 1 or not repairs[0]["proposed_repair"]["exact_product_recovered"]:
        raise ValueError("New-scaffold route review has unresolved or unexpected graph failures")


if __name__ == "__main__":
    main()
