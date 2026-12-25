"""Unit tests for the workspace-confined rDock MCP server (stdio + Streamable HTTP)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mcp.rdock_mcp_server import RdockMcpServer, RdockTools, is_origin_allowed, parse_sd_records


SAMPLE_SD = """L_1YET
  rDock test

  1  0  0  0  0  0  0  0  0  0999 V2000
    1.2500   -2.5000    3.7500 C   0  0  0  0  0  0  0  0  0  0  0  0
M  END
>  <SCORE>
-44.8298

>  <SCORE.INTER>
-40.1000

$$$$
"""


class RdockMcpTests(unittest.TestCase):
    def test_initialize_and_tools_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = RdockMcpServer(RdockTools(Path(tmp)))
            init = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            self.assertEqual("frogent-rdock-mcp", init["result"]["serverInfo"]["name"])
            listed = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            names = [tool["name"] for tool in listed["result"]["tools"]]
            self.assertEqual(
                [
                    "rdock_environment",
                    "rdock_generate_cavity",
                    "rdock_dock",
                    "rdock_read_results",
                    "rdock_run_benchmark",
                ],
                names,
            )

    def test_path_traversal_and_overwrite_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            server = RdockMcpServer(RdockTools(root))
            escape = server.handle({
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "rdock_read_results", "arguments": {"sd_path": "../outside.sd"}},
            })
            self.assertTrue(escape["result"]["isError"])
            self.assertIn("escapes workspace root", escape["result"]["content"][0]["text"])

            existing = root / "dock_out.sd"
            existing.write_text(SAMPLE_SD, encoding="utf-8")
            (root / "rec.prm").write_text("RBT_PARAMETER_FILE_V1.00\n", encoding="utf-8")
            (root / "lig.sd").write_text(SAMPLE_SD, encoding="utf-8")
            blocked = server.handle({
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "rdock_dock",
                    "arguments": {
                        "prm_path": "rec.prm",
                        "ligand_sd": "lig.sd",
                        "output_prefix": "dock_out",
                        "overwrite": False,
                    },
                },
            })
            self.assertTrue(blocked["result"]["isError"])
            self.assertIn("refusing to overwrite", blocked["result"]["content"][0]["text"])

    def test_parse_sd_and_read_results(self) -> None:
        records = parse_sd_records(SAMPLE_SD)
        self.assertEqual(1, len(records))
        self.assertAlmostEqual(-44.8298, records[0]["score"])
        self.assertEqual([1.25, -2.5, 3.75], records[0]["first_atom_xyz"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "1YET_test_out.sd").write_text(SAMPLE_SD, encoding="utf-8")
            server = RdockMcpServer(RdockTools(root))
            res = server.handle({
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "rdock_read_results", "arguments": {"sd_path": "1YET_test_out.sd"}},
            })
            self.assertFalse(res["result"]["isError"])
            payload = json.loads(res["result"]["content"][0]["text"])
            self.assertAlmostEqual(-44.8298, payload["records"][0]["score"])

    def test_origin_validation(self) -> None:
        self.assertTrue(is_origin_allowed(None))
        self.assertTrue(is_origin_allowed("http://127.0.0.1:9007"))
        self.assertTrue(is_origin_allowed("http://localhost:3000"))
        self.assertFalse(is_origin_allowed("https://evil.example.com"))


if __name__ == "__main__":
    unittest.main()
