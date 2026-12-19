from __future__ import annotations

import argparse
import json
import os
import subprocess
import uuid
from pathlib import Path

from lxml import etree

from run_long_horizon_case import CaseRun, ROOT, timestamp
from agent.research.structured_target_evidence import rank_disease_targets


CASE = ROOT / "runtime/long_horizon/cartilage-wish-20261215"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"


def initialize(run):
    protocol = json.loads((ROOT / "evaluation/long_horizon/cartilage-wish.json").read_text())
    if (run.directory / "protocol.json").exists():
        raise FileExistsError("Case already initialized")
    run.write("protocol.json", {**protocol, "recorded_at": timestamp(),
                              "code_commit": subprocess.check_output(
                                  ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()})
    run.event("run.started", case_id=protocol["case_id"])
    run.write("execution-boundary.json", {
        **protocol["execution_boundary"],
        "reader_agents": [
            {"id": "01a277fb-83f4-71e3-adf4-941662c8b747", "task": "target evidence", "model": "gpt-6-luna", "reasoning_effort": "max"},
            {"id": "01a277fb-8458-7f21-8d61-b8d156c16b80", "task": "clinical translation", "model": "gpt-6-luna", "reasoning_effort": "max"}
        ],
        "pre_instrumentation": "Initial scope selection, local inspection, native reader creation and public web discovery precede run.started; these calls are outside the primary recorder."
    })
    run.stage = "01"
    run.call("research.define_therapeutic_wish", {}, lambda: run.write("decisions/therapeutic-profile.json", {
        "wish": protocol["wish"], "target_preselected": False,
        "profile": protocol["product_profile"],
        "decision_rule": "Prioritize a causal intervention with direct regeneration evidence, a testable human-tissue bridge, and a feasible exposure window. Human genetics, expression and ligand tractability are evaluated separately; no additive evidence score."
    }))
    print(json.dumps({"case": protocol["case_id"], "started": timestamp()}))


def recorded_json(run, url, payload=None):
    if payload is None:
        return run.fetch_json(url)
    request_id = uuid.uuid4().hex
    response = run.session.post(url, json=payload, timeout=(20, 120))
    name = f"raw/{request_id}.json"
    path = (run.directory / name).resolve()
    path.relative_to(run.directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    run.event("http.response", url=url, method="POST", status_code=response.status_code,
              bytes=len(response.content), artifact=name)
    response.raise_for_status()
    return response.json()


def target_discovery(run):
    run.stage = "03"
    value = run.call("target.rank-by-disease", {"disease": "osteoarthritis", "max_results": 100},
                     lambda: rank_disease_targets("osteoarthritis", max_results=100,
                                                   fetcher=lambda u, p=None: recorded_json(run, u, p)))
    run.write("targets/open-targets-ranked.json", value)
    print(json.dumps({"disease": value["resolved_disease"], "count": value["association_count"],
                      "first_20": value["results"][:20]}))


def literature(run):
    run.stage = "03"
    queries = [
        '(osteoarthritis AND cartilage AND (regeneration OR rejuvenation)) AND (TARGET:HPGD OR "15-PGDH" OR "15-hydroxyprostaglandin" OR "GDF5" OR "ALDH1A2" OR "FGF18")',
        '(osteoarthritis AND (genome-wide OR colocalization OR "effector genes")) FIRST_PDATE:[2024-01-01 TO 2026-12-15]',
        '(osteoarthritis AND (sprifermin OR lorecivivint OR UBX0101 OR GLPG1972)) AND (trial OR placebo OR failure)',
        '("15-PGDH" OR "15-hydroxyprostaglandin dehydrogenase") AND (inhibitor OR structure OR SW033291 OR SW209415)',
        '(cartilage AND ("PGE2" OR "prostaglandin E2") AND (pain OR hypertrophy OR degradation OR regeneration))',
        'EXT_ID:29898362 OR DOI:10.1126/science.adx6649 OR TITLE:"Genome-wide RNA sequencing identifies new regulators"'
    ]
    records = {}
    links = []
    for index, query in enumerate(queries, 1):
        name = f"literature/query-{index:02d}.json"
        if (run.directory / name).exists():
            result = run.read(name)
        else:
            result = run.call("literature.europe_pmc_search", {"query": query, "limit": 40}, lambda q=query:
                              run.fetch_json(f"{EPMC}/search", {"query": q, "format": "json", "resultType": "core", "pageSize": 40}))
            run.write(name, {"query": query, "retrieved_at": timestamp(), **result})
        for row in result["resultList"]["result"]:
            identity = row.get("pmid") or row.get("pmcid") or row.get("doi") or f"{row['source']}:{row['id']}"
            records[identity] = row
            links.append({"query": index, "record": identity})
    run.write("literature/canonical-records.json", records)
    run.write("literature/query-record-links.json", links)
    print(json.dumps({"queries": len(queries), "unique_records": len(records), "links": len(links)}))


def geo_discovery(run):
    run.stage = "05"
    for accession in ["GSE104782"]:
        group = accession[:-3] + "nnn"
        url = f"https://ftp.ncbi.nlm.nih.gov/geo/series/{group}/{accession}/suppl/"
        content = run.call("geo.supplement_listing", {"accession": accession, "url": url}, lambda u=url: run.get(u))
        path = run.directory / "transcriptomics" / f"{accession}-listing.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    print("GEO supplement listings saved")


def download_expression(run):
    run.stage = "05"
    files = {
        "GSE114007-raw_counts.xlsx": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE114nnn/GSE114007/suppl/GSE114007_raw_counts.xlsx",
        "GSE114007-family.soft.gz": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE114nnn/GSE114007/soft/GSE114007_family.soft.gz",
        "GSE57218-series_matrix.txt.gz": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE57nnn/GSE57218/matrix/GSE57218_series_matrix.txt.gz",
        "GSE57218-family.soft.gz": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE57nnn/GSE57218/soft/GSE57218_family.soft.gz",
        "GSE104782-cell-quality.xlsx": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE104nnn/GSE104782/suppl/GSE104782_Table_Cell_quality_information_and_clustering_information.xlsx",
        "GSE104782-counts.txt.gz": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE104nnn/GSE104782/suppl/GSE104782_allcells_UMI_count.txt.gz",
        "GSE104782-barcodes.txt.gz": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE104nnn/GSE104782/suppl/GSE104782_all_processed_data_barcode.txt.gz",
        "GSE104782-family.soft.gz": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE104nnn/GSE104782/soft/GSE104782_family.soft.gz"
    }
    for name, url in files.items():
        path = (run.directory / "transcriptomics" / name).resolve()
        path.relative_to(run.directory)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size:
            continue
        value = run.call("geo.download_expression", {"url": url}, lambda u=url: run.get(u))
        path.write_bytes(value)
    print("Expression matrices and original sample metadata downloaded")


def hypothesis_identities(run):
    run.stage = "04"
    rows = []
    for gene in ["GDF5", "ALDH1A2", "FGF18", "HPGD", "CLK2", "ADAMTS5"]:
        query = f"gene_exact:{gene} AND organism_id:9606 AND reviewed:true"
        result = run.call("uniprot.resolve_human_target", {"query": query}, lambda q=query:
                          run.fetch_json("https://rest.uniprot.org/uniprotkb/search", {"query": q, "format": "json", "size": 5}))
        exact = [r for r in result["results"] if any(g.get("geneName", {}).get("value") == gene for g in r.get("genes", []))]
        if len(exact) != 1:
            raise ValueError(f"Human target identity ambiguous for {gene}")
        target = exact[0]
        run.write(f"targets/{gene}-uniprot.json", target)
        rows.append({"gene": gene, "uniprot": target["primaryAccession"], "sequence_length": target["sequence"]["length"],
                     "function": [c for c in target.get("comments", []) if c["commentType"] in ["FUNCTION", "DISEASE", "CATALYTIC ACTIVITY"]]})
    run.write("targets/standardized-hypotheses.json", rows)
    print(json.dumps([{k:v for k,v in r.items() if k != "function"} for r in rows]))


def chemistry_sources(run):
    run.stage = "10"
    queries = ['DOI:10.1126/science.aaa2340', 'TITLE:"A second-generation 15-PGDH inhibitor"', 'EXT_ID:21072165']
    rows = []
    for index, query in enumerate(queries, 1):
        output = f"literature/chemistry-anchor-{index}.json"
        if (run.directory / output).exists():
            result = run.read(output)
        else:
            result = run.call("literature.anchor_lookup", {"query": query}, lambda q=query:
                              run.fetch_json(f"{EPMC}/search", {"query": q, "format": "json", "resultType": "core", "pageSize": 5}))
            run.write(output, result)
        rows.extend(result["resultList"]["result"])
    run.write("literature/chemistry-anchors.json", rows)
    for paper in rows:
        pmcid = paper.get("pmcid")
        if not pmcid:
            continue
        path = run.directory / "literature" / f"{pmcid}.xml"
        if path.exists():
            continue
        raw = run.call("literature.europe_pmc_primary_fulltext", {"pmcid": pmcid}, lambda ident=pmcid:
                       run.get(f"{EPMC}/{ident}/fullTextXML"))
        root = etree.fromstring(raw)
        if not root.xpath(".//body"):
            raise ValueError(f"Full-text body unavailable: {pmcid}")
        path.write_bytes(raw)
        text = "\n\n".join(" ".join("".join(p.itertext()).split()) for p in root.xpath(".//article-title | .//abstract | .//body//title | .//body//p | .//table-wrap"))
        path.with_suffix(".txt").write_text(text, encoding="utf-8")
    pdf = run.directory / "literature/dodda-2025-15pgdh.pdf"
    url = "https://www.nimbustx.com/wp-content/uploads/dodda-et-al-2025-knowledge-and-structure-based-drug-design-of-15-pgdh-inhibitors-1-2.pdf"
    if not pdf.exists():
        raw = run.call("literature.author_repository_pdf", {"url": url}, lambda: run.get(url))
        if not raw.startswith(b"%PDF-"):
            raise ValueError("Author repository response is not a PDF")
        pdf.write_bytes(raw)
        run.command("literature.pdf_text", ["pdftotext", "-layout", str(pdf), str(pdf.with_suffix(".txt"))])
    print(json.dumps([{k:row.get(k) for k in ["title", "pmid", "pmcid", "doi"]} for row in rows]))


def ligand_evidence(run):
    run.stage = "10"
    target = run.read("references/chembl-target.json") if (run.directory / "references/chembl-target.json").exists() else run.call(
        "chembl.verify_human_target", {"target": "CHEMBL1293255", "expected_accession": "P15428"}, lambda:
        run.fetch_json("https://www.ebi.ac.uk/chembl/api/data/target/CHEMBL1293255.json"))
    if target["organism"] != "Homo sapiens" or not any(c["accession"] == "P15428" for c in target["target_components"]):
        raise ValueError("ChEMBL target differs from human HPGD")
    run.write("references/chembl-target.json", target)
    activities = run.read("references/chembl-activities.json") if (run.directory / "references/chembl-activities.json").exists() else []
    url = "https://www.ebi.ac.uk/chembl/api/data/activity.json"
    offset = 0
    while not activities or offset:
        params = {"target_chembl_id": "CHEMBL1293255", "standard_type__in": "IC50,Ki,Kd", "limit": 1000, "offset": offset}
        result = run.call("chembl.target_bioactivity", params, lambda p=params: run.fetch_json(url, p))
        run.write(f"references/chembl-activities-{offset}.json", result)
        activities.extend(result["activities"])
        if not result["page_meta"]["next"]:
            break
        offset += 1000
        if offset > 10000:
            raise ValueError("ChEMBL target activity branch exceeded expected scope")
    run.write("references/chembl-activities.json", activities)
    for name, namespace, identity in [("SW033291", "name", "SW033291"), ("SW209415", "cid", "129281194"),
                                      ("SW222746", "cid", "135300446"), ("ML148", "cid", "3243760")]:
        if (run.directory / f"references/{name}-pubchem.json").exists():
            continue
        result = run.call("pubchem.reference_identity", {"name": name, "namespace": namespace, "identifier": identity}, lambda ns=namespace, ident=identity:
                          run.fetch_json(f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/{ns}/{ident}/property/CanonicalSMILES,IsomericSMILES,InChIKey,MolecularFormula/JSON"))
        run.write(f"references/{name}-pubchem.json", result)
    print(json.dumps({"target": target["pref_name"], "activity_records": len(activities)}))


def focused_fulltexts(run):
    run.stage = "10"
    for pmcid in ["PMC9922282", "PMC13127300", "PMC6245598"]:
        path = run.directory / "literature" / f"{pmcid}.xml"
        if path.exists():
            continue
        raw = run.call("literature.ncbi_bioc_primary_fulltext", {"pmcid": pmcid,
                       "reason": "Europe PMC JATS endpoint returned HTTP 503; use the official NCBI BioC representation."},
                       lambda ident=pmcid: run.get(
                           f"https://www.ncbi.nlm.nih.gov/research/bionlp/RESTful/pmcoa.cgi/BioC_xml/{ident}/unicode"))
        root = etree.fromstring(raw)
        if not root.xpath(".//document/passage/text"):
            raise ValueError(f"Primary full text body missing: {pmcid}")
        path.write_bytes(raw)
        text = "\n\n".join(" ".join("".join(p.itertext()).split()) for p in root.xpath(".//document/passage/text"))
        path.with_suffix(".txt").write_text(text, encoding="utf-8")
    print("Focused primary full texts saved")


def inspect_chemistry_figures(run):
    run.stage = "12"
    prefix = (run.directory / "literature/dodda-pages/page").resolve()
    prefix.parent.mkdir(parents=True, exist_ok=True)
    run.command("literature.render_sar_pages", ["pdftoppm", "-f", "2", "-l", "5", "-scale-to", "1900", "-png",
                                                str(run.directory / "literature/dodda-2025-15pgdh.pdf"), str(prefix)])


def clinical_registry(run):
    run.stage = "08"
    summary = []
    for nct in ["NCT01919164", "NCT05603754", "NCT03595618", "NCT07613684", "NCT07921420"]:
        output = f"clinical/{nct}.json"
        if (run.directory / output).exists():
            data = run.read(output)
        else:
            data = run.call("clinicaltrials.current_registered_study", {"nct": nct}, lambda identifier=nct:
                run.fetch_json(f"https://clinicaltrials.gov/api/v2/studies/{identifier}"))
            run.write(output, data)
        protocol = data["protocolSection"]
        if protocol["identificationModule"]["nctId"] != nct:
            raise ValueError("Clinical registry identity mismatch")
        summary.append({"nct": nct, "title": protocol["identificationModule"]["briefTitle"],
            "status": protocol["statusModule"]["overallStatus"],
            "last_update": protocol["statusModule"]["lastUpdatePostDateStruct"],
            "conditions": protocol.get("conditionsModule", {}).get("conditions", []),
            "enrollment": protocol["designModule"].get("enrollmentInfo"),
            "has_results": "resultsSection" in data,
            "primary_outcomes": data.get("resultsSection", {}).get("outcomeMeasuresModule", {}).get("outcomeMeasures", [])[:1]})
    run.write("clinical/current-registry-summary.json", summary)
    print(json.dumps([{k:v for k,v in r.items() if k != "primary_outcomes"} for r in summary]), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "targets", "literature", "geo", "expression", "identities", "chemistry-sources", "ligand-evidence", "fulltexts", "chemistry-figures", "clinical-registry"])
    args = parser.parse_args()
    run = CaseRun(CASE)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["TMPDIR"] = str(run.directory / "tmp")
    (run.directory / "tmp").mkdir(exist_ok=True)
    {"init": initialize, "targets": target_discovery, "literature": literature,
     "geo": geo_discovery, "expression": download_expression, "identities": hypothesis_identities,
     "chemistry-sources": chemistry_sources, "ligand-evidence": ligand_evidence,
     "fulltexts": focused_fulltexts, "chemistry-figures": inspect_chemistry_figures,
     "clinical-registry": clinical_registry}[args.action](run)


if __name__ == "__main__":
    main()
