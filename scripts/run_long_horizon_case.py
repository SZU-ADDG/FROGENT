from __future__ import annotations

import argparse
import dataclasses
import json
import os
import resource
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mcp"))

from agent.docking.docking_types import PocketRequest, TargetRequest
from agent.docking.rcsb_pocket import RCSBPocketProvider
from agent.docking.rcsb_target import RCSBTargetProvider
from agent.molecular.physchem import describe_smiles
from trioworkspace_mcp import build_server


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def serializable(value: Any) -> Any:
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"Unsupported result type: {type(value).__name__}")


class CaseRun:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()
        self.directory.relative_to(ROOT.resolve())
        self.directory.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "FROGENT-long-horizon-research/1.0"
        proxy = os.environ.get("FROGENT_CASE_HTTP_PROXY", "").strip()
        if proxy == "direct":
            self.session.trust_env = False
            proxy = ""
        if proxy:
            self.session.proxies.update({"http": proxy, "https": proxy})
        self.stage = "setup"
        self.call_stack = []

    def write(self, name: str, value: Any) -> Path:
        path = (self.directory / name).resolve()
        path.relative_to(self.directory)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                   default=serializable) + "\n", encoding="utf-8")
        return path

    def read(self, name: str) -> Any:
        path = (self.directory / name).resolve()
        path.relative_to(self.directory)
        return json.loads(path.read_text(encoding="utf-8"))

    def event(self, event_type: str, **fields: Any) -> None:
        record = {"event": event_type, "at": timestamp(), "stage": self.stage, **fields}
        with (self.directory / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False, default=serializable) + "\n")

    def call(self, tool: str, arguments: dict, operation: Callable[[], Any],
             *, category: str = "scientific") -> Any:
        call_id = uuid.uuid4().hex
        before = resource.getrusage(resource.RUSAGE_SELF)
        child_before = resource.getrusage(resource.RUSAGE_CHILDREN)
        started = time.monotonic()
        self.event("tool.started", call_id=call_id, tool=tool,
                   category=category, arguments=arguments,
                   parent_call_id=self.call_stack[-1] if self.call_stack else None)
        self.call_stack.append(call_id)
        try:
            result = operation()
        except Exception as error:
            self.event("tool.failed", call_id=call_id, tool=tool,
                       elapsed_seconds=time.monotonic() - started,
                       error_type=type(error).__name__, error=str(error))
            raise
        finally:
            self.call_stack.pop()
        after = resource.getrusage(resource.RUSAGE_SELF)
        child_after = resource.getrusage(resource.RUSAGE_CHILDREN)
        self.event("tool.completed", call_id=call_id, tool=tool,
                   elapsed_seconds=time.monotonic() - started,
                   cpu_seconds=(after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime),
                   child_cpu_seconds=(child_after.ru_utime + child_after.ru_stime
                                      - child_before.ru_utime - child_before.ru_stime),
                   process_peak_rss_bytes=after.ru_maxrss,
                   child_peak_rss_bytes=child_after.ru_maxrss)
        return result

    def get(self, url: str, params: dict | None = None) -> bytes:
        request_id = uuid.uuid4().hex
        started = time.monotonic()
        self.event("http.started", request_id=request_id, url=url, params=params or {})
        try:
            response = self.session.get(url, params=params, timeout=(20, 120))
        except requests.RequestException as error:
            self.event("http.failed", request_id=request_id,
                       elapsed_seconds=time.monotonic() - started,
                       error_type=type(error).__name__, error=str(error))
            raise
        artifact = self.directory / "raw" / f"{request_id}.response"
        artifact.parent.mkdir(exist_ok=True)
        artifact.write_bytes(response.content)
        self.event("http.completed", request_id=request_id, url=response.url,
                   status_code=response.status_code, bytes=len(response.content),
                   elapsed_seconds=time.monotonic() - started, artifact=str(artifact))
        response.raise_for_status()
        return response.content

    def fetch_json(self, url: str, params: dict | None = None) -> Any:
        return json.loads(self.get(url, params))

    def command(self, tool: str, argv: list[str]) -> str:
        def execute():
            call_directory = self.directory / "commands" / uuid.uuid4().hex
            call_directory.mkdir(parents=True)
            with (call_directory / "stdout.txt").open("w") as out, (call_directory / "stderr.txt").open("w") as err:
                completed = subprocess.run(argv, cwd=ROOT, stdout=out, stderr=err,
                                           text=True, check=False)
            self.write(str(call_directory.relative_to(self.directory) / "invocation.json"),
                       {"argv": argv, "returncode": completed.returncode})
            if completed.returncode:
                raise RuntimeError(f"{tool} exited {completed.returncode}; logs in {call_directory}")
            return (call_directory / "stdout.txt").read_text(encoding="utf-8")
        return self.call(tool, {"argv": argv}, execute, category="external_command")


def collect(run: CaseRun) -> None:
    protocol = json.loads((ROOT / "evaluation/long_horizon/brd4-bd1.json").read_text())
    if not (run.directory / "protocol.json").exists():
        run.write("protocol.json", {**protocol, "recorded_at": timestamp(),
                                   "code_commit": subprocess.check_output(
                                       ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()})
        run.event("run.started", case_id=protocol["case_id"])
    run.stage = "02"
    queries = [
        'TITLE:"Selective targeting of BD1 and BD2"',
        '(BRD4 OR BET) AND (GSK778 OR GSK046 OR GSK789)',
        'TITLE:"Discovery of potent BET bromodomain 1 stereoselective inhibitors"',
        '(BRD4 BD1 selective) AND (resistance OR toxicity OR selectivity) FIRST_PDATE:[2023-01-01 TO 2026-12-14]'
    ]
    papers = {}
    for index, query in enumerate(queries):
        result = run.call("europe_pmc.search", {"query": query, "limit": 12}, lambda q=query:
            run.fetch_json("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                           {"query": q, "format": "json", "resultType": "core", "pageSize": 12}))
        run.write(f"literature/query-{index + 1}.json", result)
        for paper in result["resultList"]["result"]:
            identity = paper.get("pmid") or paper.get("pmcid") or paper.get("doi")
            if identity:
                papers[identity] = paper
    run.write("literature/records.json", list(papers.values()))
    collect_structures(run)
    collect_references(run)
    print(json.dumps({"papers": len(papers)}, indent=2))


def collect_structures(run: CaseRun) -> None:
    run.stage = "04"
    entry = run.call("rcsb.entry", {"pdb_id": "6SWN"}, lambda:
                     run.fetch_json("https://data.rcsb.org/rest/v1/core/entry/6SWN"))
    run.write("structures/6SWN-entry.json", entry)
    provider = RCSBTargetProvider(ROOT, run.directory / "structures", transport=run)
    target = run.call("target.resolve", {"pdb_id": "6SWN", "chain": "A"},
                      lambda: provider.resolve(TargetRequest("pdb", "6SWN", "A")))
    run.write("structures/6SWN-target.json", target)
    ligands = []
    for entity in entry["rcsb_entry_container_identifiers"].get("non_polymer_entity_ids", []):
        ligand = run.call("rcsb.nonpolymer_entity", {"pdb_id": "6SWN", "entity": entity}, lambda entity=entity:
            run.fetch_json(f"https://data.rcsb.org/rest/v1/core/nonpolymer_entity/6SWN/{entity}"))
        ligands.append(ligand)
    run.write("structures/6SWN-ligands.json", ligands)
    print(json.dumps({"target": target.identifier, "ligand_entities": len(ligands)}, indent=2))


def collect_references(run: CaseRun) -> None:
    protocol = json.loads((ROOT / "evaluation/long_horizon/brd4-bd1.json").read_text())
    run.stage = "06"
    compounds = []
    for name in protocol["reference_compounds"]:
        compound = run.call("pubchem.identity", {"name": name}, lambda name=name:
            run.fetch_json(f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{name}/property/CanonicalSMILES,IsomericSMILES,InChIKey,MolecularFormula/JSON"))
        compounds.append({"name": name, "pubchem": compound})
    run.write("references/pubchem.json", compounds)
    run.stage = "setup"
    server = build_server(ROOT)
    health = run.call("trio.health", {}, lambda: server.tools.call("trio_health", {}), category="infrastructure")
    run.write("trio/health.json", health)
    print(json.dumps({"references": len(compounds)}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["collect", "structures", "references"])
    parser.add_argument("--run-root", type=Path, default=ROOT / "runtime/long_horizon/brd4-bd1-20261214")
    arguments = parser.parse_args()
    run = CaseRun(arguments.run_root)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["TMPDIR"] = str(run.directory / "tmp")
    (run.directory / "tmp").mkdir(exist_ok=True)
    {"collect": collect, "structures": collect_structures,
     "references": collect_references}[arguments.action](run)


if __name__ == "__main__":
    main()
