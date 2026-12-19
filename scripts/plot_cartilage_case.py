from __future__ import annotations

import json
import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
CONFIG = (PROJECT / "runtime/long_horizon/cartilage-wish-20261215/tmp/matplotlib").resolve()
CONFIG.relative_to(PROJECT)
os.environ["MPLCONFIGDIR"] = str(CONFIG)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from run_long_horizon_case import CaseRun
from long_horizon_cartilage import CASE
from long_horizon_brd4 import contained


GENES = ["HPGD", "FGF18", "ALDH1A2", "GDF5", "ADAMTS5", "CLK2"]
COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#777777"]


def save(run, fig, name):
    for extension in ["pdf", "svg", "png"]:
        fig.savefig(contained(run, f"figures/{name}.{extension}"), dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def figures(run):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
        "axes.spines.right": False, "pdf.fonttype": 42, "svg.fonttype": "none"})
    bulk = pd.read_csv(run.directory / "transcriptomics/GSE114007-target-results.csv").set_index("gene")
    paired = {r["gene"]: r for r in run.read("transcriptomics/GSE57218-paired-analysis.json")["results"]}
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), layout="constrained")
    for index, ax in enumerate(axes):
        if index == 0:
            values = [float(bulk.loc[g, "adjusted_oa_difference"]) for g in GENES]
            intervals = [json.loads(bulk.loc[g, "adjusted_95ci"]) for g in GENES]
            title = "A  GSE114007: 18 normal, 20 OA"
            label = "Adjusted OA difference in log2(CPM + 0.5)"
        else:
            values = [paired[g]["median_probe_mean_paired_difference"] for g in GENES]
            intervals = [paired[g]["95ci"] for g in GENES]
            title = "B  GSE57218: 33 same-joint pairs"
            label = "OA − preserved intensity (VST/RSN units)"
        errors = np.array([[v - c[0], c[1] - v] for v, c in zip(values, intervals)]).T
        ax.bar(np.arange(6), values, color=COLORS, edgecolor="black", linewidth=.5,
            yerr=errors, capsize=3, error_kw={"elinewidth": 1})
        ax.axhline(0, color="black", linewidth=.7)
        ax.set_xticks(np.arange(6), GENES, rotation=35, ha="right")
        ax.set_ylabel(label)
        ax.set_title(title, loc="left", fontsize=11)
    save(run, fig, "target-expression")
    redocking = run.read("calibration/redocking.json")
    groups = [[r["poses"][0]["heavy_atom_rmsd_angstrom"] for r in redocking if r["pdb"] == pdb]
        for pdb in ["9PFL", "9PFM"]]
    fig, ax = plt.subplots(figsize=(6, 3.8), layout="constrained")
    ax.bar([0, 1], [np.mean(x) for x in groups], yerr=[np.std(x, ddof=1) for x in groups],
        color=COLORS[:2], edgecolor="black", linewidth=.5, capsize=4)
    ax.axhline(2, color="black", linestyle="--", linewidth=1, label="Declared 2 Å criterion")
    ax.set_xticks([0, 1], ["Compound 1 / 9PFL", "SW209415 / 9PFM"])
    ax.set_ylabel("Top-ranked native-ligand RMSD (Å)")
    ax.set_ylim(0, 2.35)
    ax.set_title("Native NAD retained; three search seeds per structure", fontsize=11)
    ax.legend(frameon=False, fontsize=9)
    save(run, fig, "native-redocking")
    trajectories = pd.read_csv(run.directory / "exposure/example-trajectories.csv")
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4), layout="constrained")
    for ax, scenario, title in zip(axes, ["mouse_scenario", "human_scenario"], ["A  Thin-cartilage scenario (0.07 mm)", "B  Thick-cartilage scenario (2 mm)"]):
        for release, color, style in zip([0, 6, 24], COLORS[:3], ["-", "--", ":"]):
            subset = trajectories[(trajectories.scenario == scenario) & (trajectories.release_duration_hours == release)]
            ax.plot(subset.time_hours, subset.deep_relative_concentration, color=color, linestyle=style,
                linewidth=1.7, label="Bolus" if release == 0 else f"{release}-hour release")
        ax.set_xlim(0, 72)
        ax.set_ylim(bottom=0)
        ax.set_xlabel("Time (hours)")
        ax.set_ylabel("Deep free concentration / initial bolus")
        ax.set_title(title, fontsize=11, loc="left")
        ax.legend(frameon=False, fontsize=9)
    save(run, fig, "exposure-scenarios")
    run.write("figures/figure-captions.json", {
        "target-expression": "Bars show estimated differences with 95% intervals. Panel A: age, sex and platform-adjusted OLS with HC3 intervals, selected-gene analysis and limited age overlap. Panel B: paired t intervals on depositor VST/RSN units, mixed/unknown joint sites. Different scales must not be pooled. No HPGD disease-overexpression replication is established.",
        "native-redocking": "Bars are mean with sample SD across three random seeds, not biological uncertainty. RMSD is symmetry-aware in the deposited receptor frame without fitting ligand coordinates. Both structures retain exact native NAD.",
        "exposure-scenarios": "Declared sensitivity simulations, not measured drug or patient PK. Equal total dose within each geometry; D=0.36mm2/h, binding retardation=10 and synovial clearance half-life=2h. No between-species dose equivalence, efficacy threshold or clinical injection interval is inferred. The complete parameter grid contains 72 scenarios."})
    print(json.dumps({"figures": 3, "formats": ["pdf", "svg", "png"]}), flush=True)


if __name__ == "__main__":
    case = CaseRun(CASE)
    case.stage = "22"
    case.call("visualization.render_evidence_and_simulation", {}, lambda: figures(case))
