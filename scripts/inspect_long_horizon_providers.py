from __future__ import annotations

import ast
import copy
import json
import subprocess
import sys
from pathlib import Path


SOURCES = [
    "/work/pqh/projects/agent/mcp-toolset/FragGen/server.py",
    "/work/pqh/projects/agent/mcp-toolset/FragGen/extension_generate.py",
    "/work/pqh/projects/agent/mcp-toolset/FragGen/model.py",
    "/work/pqh/projects/agent/mcp-toolset/DirectMultiStep/server.py",
    "/work/pqh/projects/agent/mcp-toolset/DirectMultiStep/directmultistep/generate.py",
    "/work/pqh/projects/agent/mcp-toolset/admet_ai/server.py",
    "/work/pqh/projects/agent/mcp-toolset/admet_ai/admet_ai/admet_model.py",
]


def call_expression(node):
    expression = copy.deepcopy(node)
    for item in ast.walk(expression):
        if isinstance(item, ast.Constant):
            item.value = "<literal>"
    return ast.unparse(expression)


def inspect_sources():
    records = []
    for filename in SOURCES:
        tree = ast.parse(Path(filename).read_text(), filename=filename)
        imports = sorted({node.module for node in ast.walk(tree)
                          if isinstance(node, ast.ImportFrom) and node.module})
        functions = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            calls = sorted({call_expression(item.func) for item in ast.walk(node)
                            if isinstance(item, ast.Call)})
            functions.append({"name": node.name, "line": node.lineno, "calls": calls,
                "returned_value_node_types": sorted({type(item.value).__name__
                    for item in ast.walk(node) if isinstance(item, ast.Return)})})
        global_calls = sorted({call_expression(item.func) for node in tree.body
                               if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                               for item in ast.walk(node) if isinstance(item, ast.Call)})
        records.append({"source": filename, "imports": imports,
                        "global_calls": global_calls, "functions": functions})
    return records


def main():
    if "--remote" in sys.argv:
        print(json.dumps(inspect_sources()))
        return
    from run_long_horizon_case import CaseRun, timestamp

    run = CaseRun(Path(__file__).resolve().parents[1] / "runtime/long_horizon/brd4-bd1-20261214")
    run.stage = "18"
    def query():
        result = subprocess.run(["ssh", "-o", "BatchMode=yes", "doomx_3nd", "python3", "-", "--remote"],
            input=Path(__file__).read_text(), capture_output=True, text=True, check=True)
        return json.loads(result.stdout)
    records = run.call("provider.inspect_readonly_implementation", {"sources": SOURCES}, query,
                       category="infrastructure")
    run.write("providers/implementation-inspection.json", {"recorded_at": timestamp(),
        "scope": "Read-only AST inspection of deployed source paths. No string literal values, credentials, model weights or complete source snapshots are copied. Runtime checkpoint identity and model training provenance require separate evidence.",
        "records": records})
    for record in records:
        print(json.dumps({"source": record["source"], "global_calls": record["global_calls"],
            "functions": [{"name": item["name"], "calls": item["calls"]}
                          for item in record["functions"] if item["name"] in {
                              "generate_smiles_from_fragments", "generate_routes_flash", "generate_routes_explorer",
                              "calculate_admet_properties", "generate_routes", "predict", "__init__", "generate"}]}))


if __name__ == "__main__":
    main()
