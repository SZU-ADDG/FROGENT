from __future__ import annotations

import json

from run_long_horizon_case import CaseRun, timestamp
from long_horizon_cartilage import CASE


def compile_evidence(run):
    targets = run.read("reviews/target-evidence.json")
    clinical = run.read("reviews/translation-evidence.json")
    records = run.read("literature/canonical-records.json")
    admitted = []
    for record in targets["source_records"]:
        admitted.append({"reader": "target", "source": record,
            "admission": "Admit only the reader's explicitly verified claim and declared reading coverage; title-only records remain leads."})
    for record in clinical["records"]:
        admitted.append({"reader": "translation", "source": record,
            "admission": "Keep trial families grouped, primary outcomes separate from subgroups and sponsor statements."})
    pmids, dois = set(), set()
    for item in targets["source_records"]:
        identifiers = item.get("identifiers", {})
        if identifiers.get("pmid"):
            pmids.add(str(identifiers["pmid"]))
        if identifiers.get("doi"):
            dois.add(identifiers["doi"].lower())
    for item in clinical["records"]:
        for source in item["source_links"]:
            if source.get("pmid"):
                pmids.add(str(source["pmid"]))
            if source.get("doi"):
                dois.add(source["doi"].lower())
    pmids.update(["26068857", "29472361", "21072165", "36774348", "40864846", "30081074"])
    dois.update(["10.1126/science.aaa2340", "10.3324/haematol.2017.178376", "10.1371/journal.pone.0013719",
                 "10.1038/s41467-023-36463-7", "10.1021/acs.jmedchem.5c01231"])
    screening = []
    for key, record in records.items():
        selected = str(record.get("pmid")) in pmids or record.get("doi", "").lower() in dois
        screening.append({"record": key, "title": record["title"], "pmid": record.get("pmid"), "doi": record.get("doi"),
            "decision": "selected_for_focused_primary_review" if selected else "retrieved_not_admitted",
            "reason": "Linked to a focused source record; reading coverage remains source-specific." if selected else
                "Outside the bounded focused source set; no claim of independent abstract screening or irrelevance.",
            "working_memory_admission": selected})
    run.write("literature/screening-ledger.json", screening)
    run.write("literature/qualified-source-records.json", {"recorded_at": timestamp(), "source_families": admitted,
        "chemistry_sources": ["PMC4481126", "PMC6058768", "PMC2970562", "PMC9922282", "10.1021/acs.jmedchem.5c01231"],
        "admission_scope": "A selected bibliographic record is not blanket approval of all its claims. Only the verified claims with reading coverage and decision relevance enter synthesis. Raw search records and unknown-source predictions do not enter evidence memory."})
    comparison = [
        {"rank": 1, "gene": "HPGD", "uniprot": "P15428", "direction": "Local inhibition, shortest effective exposure with measured recovery",
         "evidence": "Adult-mouse intervention and seven-day human OA explant enzyme/matrix/stiffness response; no robust overexpression replication in the three Main-run GEO analyses.",
         "counterevidence": "Human lifelong deficiency causes hypertrophic osteoarthropathy; a low-selectivity-inhibitor conference abstract gives an opposite tissue response. Published cartilage dosing was repeated.",
         "decision": "Main small-molecule hypothesis; test pulse versus published repeat regimen and require post-washout loaded tissue benefit."},
        {"rank": 2, "gene": "FGF18", "uniprot": "O76093", "direction": "Local activation with recombinant FGF18/sprifermin",
         "evidence": "FORWARD randomized human cartilage-thickness signal, persistent at five years; strongest human structural comparator among the six.",
         "counterevidence": "No overall WOMAC pain separation or proof of tissue integration and load-bearing matrix quality. An acute-impact explant model has catabolic counterevidence.",
         "decision": "Prioritized independent modality comparator, with matrix/mechanical and pain outcomes separately tested."},
        {"rank": 3, "gene": "ALDH1A2", "uniprot": "O94788", "direction": "Restore physiological retinoic-acid production with a defined dose window",
         "evidence": "Strong human genetic/effector-gene and primary chondrocyte evidence; 2026 high-confidence tissue-eQTL shortlist.",
         "counterevidence": "Risk signal strongest for hand OA and retinoid dosage is bidirectional; no direct adult load-bearing regeneration.",
         "decision": "Retain a genetically supported functional program; do not select enzyme inhibition from low or differential expression."},
        {"rank": 4, "gene": "GDF5", "uniprot": "P43026", "direction": "Spatially and temporally restricted restoration",
         "evidence": "Human cis-regulatory OA-risk direction and tissue-eQTL prioritization.",
         "counterevidence": "Developmental joint geometry may mediate risk; adult treatment direction and regeneration require separate perturbation evidence.",
         "decision": "Reserve causal-risk comparator; first test adult tissue mechanics and hypertrophy before chemistry."},
        {"rank": 5, "gene": "ADAMTS5", "uniprot": "Q9UNA0", "direction": "Selective anti-catabolic inhibition",
         "evidence": "Strong Main-run bulk expression contrast and ex vivo cartilage-degradation inhibition.",
         "counterevidence": "ROCCELLA GLPG1972 phase II did not meet structural or symptomatic endpoints; anti-catabolism does not establish new matrix formation.",
         "decision": "Combination/protection hypothesis, below direct regeneration candidates; failure of one compound does not invalidate every modality."},
        {"rank": 6, "gene": "CLK2", "uniprot": "P49760", "direction": "Selective inhibition with explicit kinase profiling",
         "evidence": "LQ23 preclinical pharmacology supports a testable hypothesis; direct human tissue/genetic bridge not established in the bounded review.",
         "counterevidence": "Lorecivivint clinical programs failed major pain endpoints. Its compound-level multi-pathway pharmacology cannot isolate CLK2 causal efficacy.",
         "decision": "Defer to a selective mechanistic tissue test; avoid interpreting pathway plausibility as adult regeneration."}
    ]
    run.write("decisions/target-modality-decision.json", {"recorded_at": timestamp(), "main_judgment": True,
        "no_additive_score": True, "provider_ranking_preserved_at": "targets/open-targets-ranked.json",
        "target_preselected_at_start": False, "primary_program": "HPGD inhibition", "comparator_program": "FGF18 activation",
        "rationale": "Prioritize evidence close to adult repair, then test the human exposure/durability gap. Retain genetic risk mechanisms separately from treatment efficacy.",
        "six_target_comparison": comparison,
        "delivery_decision": "Begin with a reversible local small-molecule pulse and measured PK/PD. Compare same-total-dose finite release only after real drug penetration and washout are measured. No continuous depot or sparse-injection claim is selected from the wish alone.",
        "literature_baseline": "Published HPGD mouse intra-articular regimen: twice weekly for four weeks; human explant treatment: seven days with medium/drug refreshed every other day.",
        "task_class": "hybrid", "quantitative_search_allowed_for": "Geometric pose search within explicitly validated receptor/cofactor states.",
        "agent_judgment_required_for": "Target/modality choice, contradictory tissue results, property tradeoffs, exposure window and experiment priority."})
    print(json.dumps({"retrieved_records": len(records), "focused_primary_links": sum(r["working_memory_admission"] for r in screening),
        "reader_source_families": len(admitted), "ranked_targets": [r["gene"] for r in comparison]}), flush=True)


if __name__ == "__main__":
    case = CaseRun(CASE)
    case.stage = "07"
    case.call("research.integrate_target_and_modality_evidence", {}, lambda: compile_evidence(case), category="agent_decision")
