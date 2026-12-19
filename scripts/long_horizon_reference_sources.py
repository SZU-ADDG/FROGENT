from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

from run_long_horizon_case import CaseRun, ROOT, timestamp


SOURCES = {
    "jq1-pubchem": "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/46907787/property/IsomericSMILES,InChIKey,MolecularFormula,Charge/JSON",
    "jq1-primary": "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC3010259/fullTextXML",
    "jq1-primary-ncbi": "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=3010259",
    "gilan-primary-ncbi": "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=7610820",
    "gilan-supplement": "https://pmc.ncbi.nlm.nih.gov/articles/PMC7610820/bin/EMS123766-supplement-Supplementary_Materials.pdf",
    "gilan-supplement-instance": "https://pmc.ncbi.nlm.nih.gov/articles/instance/7610820/bin/EMS123766-supplement-Supplementary_Materials.pdf",
    "gilan-supplement-europepmc": "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC7610820/supplementaryFiles",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=[*SOURCES, "gilan-supplement-gap"])
    parser.add_argument("--network-route", choices=["direct", "configured"], default="direct")
    arguments = parser.parse_args()
    run = CaseRun(ROOT / "runtime/long_horizon/brd4-bd1-20261214")
    run.stage = "06" if arguments.source == "jq1-pubchem" else "03"
    if arguments.source == "gilan-supplement-gap":
        responses = []
        for suffix, response_suffix in (("pdf", "pmc-response.html"), ("zip", "europepmc-response.xml")):
            original = (run.directory / f"literature/gilan-2020-supplement.{suffix}").resolve(strict=True)
            destination = (run.directory / f"literature/gilan-2020-supplement.{response_suffix}").resolve()
            original.relative_to(run.directory)
            destination.relative_to(run.directory)
            if destination.exists():
                raise ValueError("A preserved supplement response already exists")
            original.rename(destination)
            responses.append(str(destination))
        run.write("literature/gilan-2020-supplement-source.json", {
            "recorded_at": timestamp(), "status": "not_retrieved", "supplement_read": False,
            "attempted_urls": [url for name, url in SOURCES.items() if name.startswith("gilan-supplement")],
            "preserved_responses": responses,
            "observed_failures": ["Direct PMC TLS connection failed; configured route returned HTTP 404 for the article/bin URL.",
                "Europe PMC returned an XML error stating that the article is outside its open-access supplement service.",
                "The PMC instance URL returned an HTML preparing-download page, not PDF bytes."],
            "main_session_web_invocations_in_this_followup": 5,
            "coverage": "Gilan main text and its JATS supplementary-file identifier were read. The synthetic supplement and its reaction conditions were not read.",
            "decision": "Retain advanced-core preparation, new-design protecting groups, chemoselectivity, conditions and yields as unresolved synthesis requirements."})
        print(json.dumps({"supplement_status": "not_retrieved", "preserved_responses": responses}))
        return
    if arguments.source.startswith("gilan-supplement"):
        destination = (run.directory / "literature/gilan-2020-supplement.pdf").resolve()
        destination.relative_to(run.directory)
        download = destination.with_suffix(".zip") if arguments.source.endswith("europepmc") else destination
        run.command("reference.fetch_supplement", [
            "curl", *(["--noproxy", "*"] if arguments.network_route == "direct" else []),
            "--fail", "--location", "--silent", "--show-error",
            "--connect-timeout", "10", "--max-time", "45", "--output", str(download),
            SOURCES[arguments.source]])
        if download.suffix == ".zip":
            with ZipFile(download) as archive:
                members = [name for name in archive.namelist()
                           if Path(name).name == "EMS123766-supplement-Supplementary_Materials.pdf"]
                if len(members) != 1:
                    raise ValueError("Supplement archive has no unique requested PDF")
                destination.write_bytes(archive.read(members[0]))
        if not destination.read_bytes().startswith(b"%PDF-"):
            raise ValueError("Public supplement endpoint did not return a PDF; preserve response for inspection")
        text_path = destination.with_suffix(".txt")
        run.command("reference.extract_supplement", [
            "/opt/homebrew/bin/pdftotext", "-layout", str(destination), str(text_path)])
        metadata = {"recorded_at": timestamp(), "url": SOURCES[arguments.source],
                    "pdf": str(destination), "text": str(text_path),
                    "bytes": destination.stat().st_size, "supplement_read": False}
        run.write("literature/gilan-2020-supplement-source.json", metadata)
        print(json.dumps(metadata))
        return
    text = run.command("reference.fetch_public_source", [
        "curl", "--noproxy", "*", "--fail", "--silent", "--show-error", "--connect-timeout", "10",
        "--max-time", "45", SOURCES[arguments.source]])
    if arguments.source == "jq1-pubchem":
        data = json.loads(text)
        run.write("references/JQ1-PubChem-response.json", data)
        print(json.dumps(data))
    else:
        root = etree.fromstring(text.encode())
        articles = root.xpath("self::article | .//article")
        if len(articles) != 1:
            raise ValueError("Expected exactly one requested full-text article")
        article = articles[0]
        identifiers = article.xpath("front/article-meta/article-id/text()")
        expected_pmc = "7610820" if arguments.source == "gilan-primary-ncbi" else "3010259"
        if not any(item.removeprefix("PMC") == expected_pmc for item in identifiers):
            raise ValueError("Retrieved full-text article does not match the requested primary reference")
        body = article.find("body")
        if body is None:
            raise ValueError("Requested primary article has no accessible main text")
        stem = "gilan-2020" if expected_pmc == "7610820" else "filippakopoulos-2010"
        destination = (run.directory / f"literature/{stem}-main.txt").resolve()
        destination.relative_to(run.directory)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("\n".join(body.itertext()))
        links = [{"tag": item.tag, "attributes": dict(item.attrib)}
                 for item in article.xpath(".//supplementary-material//ext-link | .//supplementary-material//media")]
        run.write(f"literature/{stem}-source.json", {
            "recorded_at": timestamp(), "url": SOURCES[arguments.source],
            "article_identifiers": identifiers, "body_text": str(destination),
            "main_text_characters": len("".join(body.itertext())), "supplement_read": False, "supplementary_links": links})
        print(json.dumps({"source": SOURCES[arguments.source], "body_text": str(destination), "supplementary_links": links}))


if __name__ == "__main__":
    main()
