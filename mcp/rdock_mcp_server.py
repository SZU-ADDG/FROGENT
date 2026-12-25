#!/usr/bin/env python3
"""Zero-dependency MCP server for rDock (stdio and Streamable HTTP)."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18", "2026-07-28"}
ALLOWED_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

TOOLS: tuple[dict[str, Any], ...] = (
    {
        "name": "rdock_environment",
        "description": "Inspect the rDock runtime environment, binaries, and library paths.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "rdock_generate_cavity",
        "description": "Generate an rDock cavity (.as) file using rbcavity inside workspace_root.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prm_path": {"type": "string"},
                "overwrite": {"type": "boolean", "default": False},
            },
            "required": ["prm_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rdock_dock",
        "description": "Run rbdock molecular docking inside workspace_root.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prm_path": {"type": "string"},
                "ligand_sd": {"type": "string"},
                "protocol": {"type": "string", "default": "dock.prm"},
                "output_prefix": {"type": "string"},
                "num_runs": {"type": "integer", "minimum": 1, "default": 1},
                "seed": {"type": "integer", "default": 48151623},
                "overwrite": {"type": "boolean", "default": False},
            },
            "required": ["prm_path", "ligand_sd", "output_prefix"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rdock_read_results",
        "description": "Parse rDock output SD records and return scores and first-atom coordinates.",
        "inputSchema": {
            "type": "object",
            "properties": {"sd_path": {"type": "string"}},
            "required": ["sd_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rdock_run_benchmark",
        "description": "Run the built-in 1YET cavity + docking benchmark and compare to reference.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "output_prefix": {"type": "string", "default": "tests/results/1YET_mcp_out"},
                "seed": {"type": "integer", "default": 48151623},
                "overwrite": {"type": "boolean", "default": True},
            },
            "additionalProperties": False,
        },
    },
)
TOOL_NAMES = frozenset(tool["name"] for tool in TOOLS)


def parse_sd_records(sd_text: str) -> list[dict[str, Any]]:
    """Parse rDock SD entries for scores and first-atom coordinates."""
    records: list[dict[str, Any]] = []
    for raw in sd_text.split("$$$$"):
        block = raw.strip("\r\n")
        if not block.strip():
            continue
        lines = block.splitlines()
        name = lines[0].strip() if lines else ""
        first_atom: list[float] | None = None
        if len(lines) >= 5:
            parts = lines[4].split()
            if len(parts) >= 3:
                try:
                    first_atom = [float(parts[0]), float(parts[1]), float(parts[2])]
                except ValueError:
                    first_atom = None
        scores: dict[str, float] = {}
        for idx, line in enumerate(lines):
            match = re.match(r"^>\s*<([^>]+)>", line.strip())
            if match and idx + 1 < len(lines):
                key = match.group(1).strip()
                if key.startswith("SCORE"):
                    try:
                        scores[key] = float(lines[idx + 1].strip())
                    except ValueError:
                        pass
        records.append({
            "name": name,
            "score": scores.get("SCORE"),
            "scores": scores,
            "first_atom_xyz": first_atom,
        })
    return records


def is_origin_allowed(origin: str | None) -> bool:
    """Validate Origin header for local Streamable HTTP requests."""
    if not origin:
        return True
    parsed = urlparse(origin)
    return parsed.scheme in {"http", "https"} and (parsed.hostname or "") in ALLOWED_LOCAL_HOSTS


class RdockTools:
    def __init__(self, workspace_root: Path):
        self.root = workspace_root.resolve()

    def _safe_path(self, raw: str) -> Path:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("path must be a non-empty string")
        candidate = Path(raw)
        resolved = (candidate if candidate.is_absolute() else (self.root / candidate)).resolve()
        try:
            resolved.relative_to(self.root)
        except ValueError as error:
            raise ValueError(f"path escapes workspace root: {raw}") from error
        return resolved

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        env.setdefault("RBT_ROOT", str(self.root))
        lib_dir = str(self.root / "lib")
        existing = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = f"{lib_dir}:{existing}" if existing else lib_dir
        return env

    def _binary(self, name: str) -> str | None:
        local = self.root / "bin" / name
        if local.is_file():
            return str(local)
        return shutil.which(name)

    def _check_overwrite(self, path: Path, overwrite: bool) -> None:
        if path.exists() and not overwrite:
            raise ValueError(f"refusing to overwrite existing output without overwrite=true: {path.name}")

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(args, dict):
            raise ValueError("arguments must be a JSON object")
        if name == "rdock_environment":
            return {
                "workspace_root": str(self.root),
                "rbt_root": os.environ.get("RBT_ROOT", str(self.root)),
                "rbcavity": self._binary("rbcavity"),
                "rbdock": self._binary("rbdock"),
                "lib_rbt_present": (self.root / "lib" / "libRbt.so").is_file(),
            }
        if name == "rdock_generate_cavity":
            prm = self._safe_path(args["prm_path"])
            overwrite = bool(args.get("overwrite", False))
            cavity_path = prm.with_suffix(".as")
            self._check_overwrite(cavity_path, overwrite)
            rbcavity = self._binary("rbcavity")
            if not rbcavity:
                raise ValueError("rbcavity executable not found in workspace bin/ or PATH")
            proc = subprocess.run(
                [rbcavity, "-was", "-d", "-r", str(prm)],
                cwd=prm.parent, env=self._env(), text=True, capture_output=True, check=False,
            )
            vol_match = re.search(r"Total volume\s+([0-9.]+)\s+A\^3", proc.stdout)
            return {
                "returncode": proc.returncode,
                "cavity_path": str(cavity_path),
                "cavity_volume_A3": float(vol_match.group(1)) if vol_match else None,
                "stdout_tail": proc.stdout[-1200:],
                "stderr_tail": proc.stderr[-800:],
            }
        if name == "rdock_dock":
            prm = self._safe_path(args["prm_path"])
            ligand = self._safe_path(args["ligand_sd"])
            out_prefix = self._safe_path(args["output_prefix"])
            overwrite = bool(args.get("overwrite", False))
            sd_out = Path(f"{out_prefix}.sd")
            self._check_overwrite(sd_out, overwrite)
            rbdock = self._binary("rbdock")
            if not rbdock:
                raise ValueError("rbdock executable not found in workspace bin/ or PATH")
            out_prefix.parent.mkdir(parents=True, exist_ok=True)
            proc = subprocess.run(
                [
                    rbdock, "-r", str(prm), "-i", str(ligand),
                    "-p", str(args.get("protocol", "dock.prm")),
                    "-n", str(int(args.get("num_runs", 1))),
                    "-s", str(int(args.get("seed", 48151623))),
                    "-o", str(out_prefix),
                ],
                cwd=prm.parent, env=self._env(), text=True, capture_output=True, check=False,
            )
            records = parse_sd_records(sd_out.read_text(encoding="utf-8", errors="ignore")) if sd_out.is_file() else []
            return {
                "returncode": proc.returncode,
                "output_sd": str(sd_out),
                "pose_count": len(records),
                "top_score": records[0]["score"] if records else None,
                "records": records,
                "stderr_tail": proc.stderr[-800:],
            }
        if name == "rdock_read_results":
            sd_path = self._safe_path(args["sd_path"])
            if not sd_path.is_file():
                raise ValueError(f"SD file not found: {sd_path.name}")
            records = parse_sd_records(sd_path.read_text(encoding="utf-8", errors="ignore"))
            return {"sd_path": str(sd_path), "pose_count": len(records), "records": records}
        if name == "rdock_run_benchmark":
            prm = self._safe_path("tests/data/1YET_test.prm")
            ligand = self._safe_path("tests/data/1YET_c.sd")
            ref_sd = self._safe_path("tests/data/1YET_reference_out.sd")
            cav = self.call("rdock_generate_cavity", {"prm_path": str(prm), "overwrite": True})
            dock = self.call("rdock_dock", {
                "prm_path": str(prm),
                "ligand_sd": str(ligand),
                "output_prefix": str(args.get("output_prefix", "tests/results/1YET_mcp_out")),
                "num_runs": 1,
                "seed": int(args.get("seed", 48151623)),
                "overwrite": bool(args.get("overwrite", True)),
            })
            passed, score_diff, coord_diff = False, None, None
            if dock["returncode"] == 0 and dock["records"] and ref_sd.is_file():
                ref_records = parse_sd_records(ref_sd.read_text(encoding="utf-8", errors="ignore"))
                if ref_records and dock["records"][0]["score"] is not None and ref_records[0]["score"] is not None:
                    score_diff = abs(dock["records"][0]["score"] - ref_records[0]["score"])
                    a, b = dock["records"][0]["first_atom_xyz"], ref_records[0]["first_atom_xyz"]
                    if a and b:
                        coord_diff = math.dist(a, b)
                        passed = score_diff < 1e-3 and coord_diff < 1e-3
            return {
                "benchmark": "1YET",
                "passed": passed,
                "cavity_volume_A3": cav.get("cavity_volume_A3"),
                "top_score": dock.get("top_score"),
                "score_diff": score_diff,
                "first_atom_coord_diff": coord_diff,
                "output_sd": dock.get("output_sd"),
            }
        raise ValueError(f"unknown rDock tool: {name}")


class RdockMcpServer:
    def __init__(self, tools: RdockTools):
        self.tools = tools

    def handle(self, request: Any) -> dict[str, Any] | None:
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            return _error(request.get("id") if isinstance(request, dict) else None, -32600, "Invalid Request")
        req_id, method = request.get("id"), request.get("method")
        if not isinstance(method, str):
            return _error(req_id, -32600, "Invalid Request")
        if method.startswith("notifications/"):
            return None
        try:
            result = self._dispatch(method, request.get("params", {}))
        except ValueError as error:
            if method == "tools/call":
                result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
            else:
                return _error(req_id, -32602, str(error))
        except Exception as error:
            if method == "tools/call":
                result = {"content": [{"type": "text", "text": f"rdock failed: {type(error).__name__}: {error}"}], "isError": True}
            else:
                return _error(req_id, -32603, "Internal error")
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def _dispatch(self, method: str, params: Any) -> Any:
        if method == "initialize":
            ver = params.get("protocolVersion", PROTOCOL_VERSION) if isinstance(params, dict) else PROTOCOL_VERSION
            return {
                "protocolVersion": ver if ver in SUPPORTED_PROTOCOL_VERSIONS else PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "frogent-rdock-mcp", "version": "0.1.0"},
                "instructions": "Workspace-confined rDock MCP tools (cavity generation, docking, SD parsing, 1YET benchmark).",
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            if params not in ({}, None):
                raise ValueError("tools/list accepts no parameters")
            return {"tools": list(TOOLS)}
        if method == "tools/call":
            if not isinstance(params, dict) or set(params) - {"name", "arguments"}:
                raise ValueError("tools/call params are invalid")
            name = params.get("name")
            if not isinstance(name, str) or name not in TOOL_NAMES:
                raise ValueError("unknown rDock tool")
            data = self.tools.call(name, params.get("arguments", {}))
            return {
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, separators=(",", ":"))}],
                "structuredContent": data,
                "isError": False,
            }
        raise ValueError(f"unsupported MCP method: {method}")


def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def make_http_handler(mcp_server: RdockMcpServer) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            if self.path != "/mcp":
                self.send_error(404, "Not Found")
                return
            if not is_origin_allowed(self.headers.get("Origin")):
                self.send_error(403, "Forbidden Origin")
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                body = json.dumps(_error(None, -32700, "Parse error")).encode("utf-8")
                self._send_json(400, body)
                return
            response = mcp_server.handle(payload)
            if response is None:
                self.send_response(202)
                self.send_header("MCP-Protocol-Version", PROTOCOL_VERSION)
                self.end_headers()
                return
            self._send_json(200, json.dumps(response, ensure_ascii=False).encode("utf-8"))

        def _send_json(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("MCP-Protocol-Version", PROTOCOL_VERSION)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    return Handler


def run_stdio(mcp_server: RdockMcpServer) -> int:
    for line in sys.stdin.buffer:
        try:
            request = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            response = _error(None, -32700, "Parse error")
        else:
            response = mcp_server.handle(request)
        if response is not None:
            sys.stdout.write(json.dumps(response, separators=(",", ":"), ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FROGENT rDock MCP server (stdio or Streamable HTTP).")
    parser.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9007)
    parser.add_argument("--workspace-root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    mcp_server = RdockMcpServer(RdockTools(args.workspace_root))
    if args.transport == "stdio":
        return run_stdio(mcp_server)
    httpd = ThreadingHTTPServer((args.host, args.port), make_http_handler(mcp_server))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
