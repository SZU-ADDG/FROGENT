from __future__ import annotations

import ast
import itertools
import json
from collections import Counter

from rdkit import Chem
from rdkit.Chem import rdChemReactions

from run_long_horizon_case import CaseRun, timestamp
from long_horizon_cartilage import CASE
from long_horizon_live_providers import content_value


TRANSFORMS = {
    "amide_condensation_graph": "[C:1](=[O:2])-[O;H1].[N;H1,H2;!$(N-C=O):3]>>[C:1](=[O:2])-[N:3]",
    "tert_butyl_ester_deprotection_graph": "[C:1](=[O:2])-[O:3]-[C]([CH3])([CH3])[CH3]>>[C:1](=[O:2])-[OH:3]",
    "methyl_ester_hydrolysis_graph": "[C:1](=[O:2])-[O:3]-[CH3]>>[C:1](=[O:2])-[OH:3]",
    "aryl_amine_coupling_graph": "[c:1]-[Cl,Br,I].[N;H1;R:2]>>[c:1]-[N:2]",
    "heterocycle_N_alkylation_graph": "[nH:1].[C;X4:2]-[Cl,Br,I]>>[n:1]-[C:2]",
    "Boc_deprotection_graph": "[N:1]-[C](=[O])-[O]-[C]([CH3])([CH3])[CH3]>>[NH:1]",
    "benzyl_ether_deprotection_graph": "[O:1]-[CH2]-[c]1[cH][cH][cH][cH][cH]1>>[OH:1]",
}


def identity(smiles):
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        raise ValueError("Provider route contains an invalid chemical graph")
    return molecule, Chem.MolToSmiles(molecule), Chem.MolToInchiKey(molecule)


def heavy_elements(molecules):
    return Counter(a.GetSymbol() for m in molecules for a in m.GetAtoms() if a.GetAtomicNum() > 1)


def repaired_steps(routes, reactions):
    examples = []
    for identifier, required_element in [("r1_Ndimethylaminoethyl", "F"), ("r2_Nhydroxypropyl", "N")]:
        bad = [(r, s) for r in routes if r["id"] == identifier for s in r["steps"]
               if required_element in s["heavy_element_deficit_from_listed_inputs"]
               and any(t["transform"] == ("aryl_amine_coupling_graph" if identifier.startswith("r1")
                    else "heterocycle_N_alkylation_graph") for t in s["scoped_graph_replays"])]
        if not bad:
            raise ValueError("Expected concrete provider precursor error is absent")
        route, step = bad[0]
        corrected = list(step["precursors"])
        transform = "aryl_amine_coupling_graph" if identifier.startswith("r1") else "heterocycle_N_alkylation_graph"
        if identifier.startswith("r1"):
            replacement = "O=C(c1ccc2c(c1)OCCN2)N1CCC(F)(F)CC1"
            indexes = [i for i, s in enumerate(corrected) if "Br" not in s]
            if len(indexes) != 1:
                raise ValueError("Faulty bis-benzoxazine precursor is not unique")
            corrected[indexes[0]] = replacement
            rationale = "Replace the fluorine-free bis-benzoxazine ketone with the difluoropiperidine amide benzoxazine NH fragment already used by correct route proposals."
        else:
            product = Chem.MolFromSmiles(step["product"])
            matches = product.GetSubstructMatches(Chem.MolFromSmarts("[n]-[CH2]-[CH2]-[CH2]-[O;H1]"))
            if len(matches) != 1:
                raise ValueError("Propyl alcohol N-substituent is not unique")
            match = matches[0]
            editable = Chem.RWMol(product)
            editable.GetAtomWithIdx(match[0]).SetNumExplicitHs(1)
            for index in sorted(match[1:], reverse=True):
                editable.RemoveAtom(index)
            precursor = editable.GetMol()
            Chem.SanitizeMol(precursor)
            indexes = [i for i, s in enumerate(corrected) if Chem.MolFromSmiles(s).GetNumHeavyAtoms() > 10]
            if len(indexes) != 1:
                raise ValueError("Faulty heterocycle precursor is not unique")
            corrected[indexes[0]] = Chem.MolToSmiles(precursor)
            rationale = "Use the exact fused triazolopyridone NH advanced intermediate. The provider used a smaller monocyclic pyrimidinone graph; propyl bromide cannot add the missing fused-ring atoms."
        expected = step["product"]
        success = False
        for inputs in itertools.permutations([identity(s)[0] for s in corrected]):
            reaction = reactions[transform]
            if len(inputs) != reaction.GetNumReactantTemplates() or not all(m.HasSubstructMatch(reaction.GetReactantTemplate(i)) for i, m in enumerate(inputs)):
                continue
            for products in reaction.RunReactants(inputs):
                for product in products:
                    if Chem.SanitizeMol(product, catchErrors=True) == Chem.SanitizeFlags.SANITIZE_NONE:
                        success |= Chem.MolToSmiles(product) == expected
        if not success:
            raise ValueError("Corrected advanced-precursor graph did not restore the exact target product")
        examples.append({"id": identifier, "provider_tool": route["provider_tool"], "route_id": route["route_id"],
            "original_step": step, "corrected_precursors": corrected, "transform": transform,
            "rationale": rationale, "exact_product_recovered": success,
            "scope": "Corrects a specific molecular graph and proves scoped forward connectivity. Advanced-intermediate preparation, N/O chemoselectivity, conditions and yield still require laboratory verification."})
    return examples


def audit(run):
    reactions = {name: rdChemReactions.ReactionFromSmarts(smarts) for name, smarts in TRANSFORMS.items()}
    routes = []
    for path in sorted((run.directory / "synthesis").glob("*/generate_routes_*.json")):
        record = json.loads(path.read_text())
        _, expected_smiles, expected_key = identity(record["arguments"]["target"])
        for route_id, encoded in content_value(record).items():
            steps_raw = ast.literal_eval(encoded.strip("`"))
            if not isinstance(steps_raw, list) or not steps_raw:
                raise ValueError("Expected a nonempty route-step list")
            seen_precursors, steps = set(), []
            for index, raw in enumerate(steps_raw):
                left, right = raw.split("->", 1)
                product_raw, precursors_raw = ast.literal_eval(left), ast.literal_eval(right)
                product, canonical, key = identity(product_raw)
                precursor, _, _ = identity(precursors_raw)
                fragments = Chem.GetMolFrags(precursor, asMols=True)
                precursors = [Chem.MolToSmiles(m) for m in fragments]
                connected = index == 0 or canonical in seen_precursors
                seen_precursors.update(precursors)
                deficit = heavy_elements([product]) - heavy_elements(fragments)
                replay, invalid_products = [], 0
                for name, reaction in reactions.items():
                    matched, recovered = False, False
                    for inputs in itertools.permutations(fragments, reaction.GetNumReactantTemplates()):
                        if not all(m.HasSubstructMatch(reaction.GetReactantTemplate(i)) for i, m in enumerate(inputs)):
                            continue
                        matched = True
                        for products in reaction.RunReactants(inputs):
                            for proposed in products:
                                status = Chem.SanitizeMol(proposed, catchErrors=True)
                                if status != Chem.SanitizeFlags.SANITIZE_NONE:
                                    invalid_products += 1
                                    continue
                                recovered |= Chem.MolToSmiles(proposed) == canonical and Chem.MolToInchiKey(proposed) == key
                    if matched:
                        replay.append({"transform": name, "exact_product_recovered": recovered})
                steps.append({"index": index + 1, "product": canonical, "product_inchikey": key,
                    "precursors": precursors, "connected_to_root": connected,
                    "heavy_element_deficit_from_listed_inputs": dict(deficit),
                    "scoped_graph_replays": replay, "invalid_enumerated_products": invalid_products,
                    "exact_product_recovered": any(r["exact_product_recovered"] for r in replay)})
            root = steps[0]
            routes.append({"id": path.parent.name, "provider_tool": record["tool"], "route_id": route_id,
                "root_exact_smiles_and_inchikey": root["product"] == expected_smiles and root["product_inchikey"] == expected_key,
                "all_steps_connected": all(s["connected_to_root"] for s in steps), "steps": steps,
                "all_steps_recovered_by_scoped_transforms": all(s["exact_product_recovered"] for s in steps),
                "contains_unlisted_heavy_element_source": any(s["heavy_element_deficit_from_listed_inputs"] for s in steps)})
    result = {"recorded_at": timestamp(), "routes": routes, "route_proposals": len(routes),
        "exact_root_identities": sum(r["root_exact_smiles_and_inchikey"] for r in routes),
        "step_occurrences": sum(len(r["steps"]) for r in routes),
        "unique_transformations": len({(s["product"], tuple(sorted(s["precursors"]))) for r in routes for s in r["steps"]}),
        "exact_replayed_step_occurrences": sum(s["exact_product_recovered"] for r in routes for s in r["steps"]),
        "fully_replayed_proposals": sum(r["all_steps_recovered_by_scoped_transforms"] for r in routes),
        "proposals_with_unlisted_element_sources": sum(r["contains_unlisted_heavy_element_source"] for r in routes),
        "templates": TRANSFORMS,
        "interpretation": "Exact graph replay checks only declared bond transforms. Proposals share steps and advanced intermediates. Missing elemental sources require an unlisted reagent or a corrected precursor; an uncovered transform alone does not establish reaction failure. No catalysts, N/O regioselectivity, yields, purchasability or complete laboratory synthesis is verified.",
        "expert_decision": "Keep exact amide/coupling/ester transformations as a partial forward route. Do not use unbalanced triazolopyridone construction proposals as a complete synthesis. Published JMC main text explicitly notes limited tractability of the compound1 triazolopyridone motif and directs intermediate synthesis to SI, which was not read here. Prioritize known R-SW209415 as the first functional tool while new scaffold probes await chemical-route verification."}
    run.write("synthesis/route-audit.json", result)
    repairs = repaired_steps(routes, reactions)
    run.write("synthesis/explicit-precursor-repairs.json", {"repairs": repairs,
        "repair_count": len(repairs), "all_exact_products_recovered": all(r["exact_product_recovered"] for r in repairs),
        "original_proposals_preserved": True, "complete_laboratory_routes_verified": 0})
    print(json.dumps({k: v for k, v in result.items() if k not in {"routes", "templates"}}), flush=True)
    return result


if __name__ == "__main__":
    case = CaseRun(CASE)
    case.stage = "20"
    case.call("synthesis.independent_graph_and_element_balance_audit", {}, lambda: audit(case))
