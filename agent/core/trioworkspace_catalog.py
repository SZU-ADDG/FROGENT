"""Additive TrioWorkspace capabilities kept outside frozen eval identity."""

from __future__ import annotations

from agent.core.catalog import CAPABILITIES
from agent.core.contracts import Capability
from agent.core.registry import CapabilityRegistry


def _capability(id: str, tool: str, summary: str) -> Capability:
    return Capability(id=id, server="trio-workspace", tool=tool, summary=summary)


TRIOWORKSPACE_CAPABILITIES = (
    _capability("trio.health", "trio_health", "Check the private TrioWorkspace control plane."),
    _capability("trio.capabilities", "trio_capabilities", "Describe accepted Trio engine contracts."),
    _capability("trio.task.list", "trio_list_tasks", "List owned asynchronous Trio tasks."),
    _capability("trio.task.get", "trio_get_task", "Read one task and artifact metadata."),
    _capability(
        "trio.artifact.download",
        "trio_download_artifact",
        "Download a checksum-verified result artifact.",
    ),
    _capability(
        "trio.mol2.run",
        "trio_submit_mol2",
        "Run bounded structure-based small-molecule generation.",
    ),
    _capability(
        "trio.peptide.run",
        "trio_submit_peptide",
        "Run bounded receptor-conditioned peptide design.",
    ),
    _capability(
        "trio.protac.run",
        "trio_submit_protac",
        "Run the accepted BRD4 TrioPROTAC task.",
    ),
    _capability(
        "trio.ires.run",
        "trio_submit_ires",
        "Run bounded CrPV or PSIV IRES design.",
    ),
    _capability(
        "trio.dna.run",
        "trio_submit_dna",
        "Run bounded exact-context DNA design.",
    ),
)

def _rdock_capability(id: str, tool: str, summary: str) -> Capability:
    return Capability(id=id, server="rdock", tool=tool, summary=summary)


RDOCK_CAPABILITIES = (
    _rdock_capability("rdock.environment", "rdock_environment", "Inspect rDock runtime paths and binaries."),
    _rdock_capability("rdock.cavity", "rdock_generate_cavity", "Generate an rDock binding cavity (.as) file."),
    _rdock_capability("rdock.dock", "rdock_dock", "Run rDock molecular docking inside workspace bounds."),
    _rdock_capability("rdock.results", "rdock_read_results", "Parse rDock SD scores and pose coordinates."),
    _rdock_capability("rdock.benchmark", "rdock_run_benchmark", "Run the built-in 1YET rDock reference check."),
)

TRIOWORKSPACE_SERVER_NAMES = frozenset({"trio-workspace"})
CURRENT_CAPABILITIES = (*CAPABILITIES, *TRIOWORKSPACE_CAPABILITIES, *RDOCK_CAPABILITIES)
CURRENT_SERVER_NAMES = frozenset(capability.server for capability in CURRENT_CAPABILITIES)


def build_current_registry() -> CapabilityRegistry:
    return CapabilityRegistry(CURRENT_CAPABILITIES)
