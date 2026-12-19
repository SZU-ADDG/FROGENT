from __future__ import annotations

import itertools
import json
import os

import numpy as np
import pandas as pd
from scipy.integrate import solve_ivp
from scipy.sparse import lil_matrix

from run_long_horizon_case import CaseRun
from long_horizon_cartilage import CASE


def simulate(thickness, area, volume, diffusion, retardation, half_life, release, cells=40):
    dx = thickness / cells
    clearance = np.log(2) / half_life
    matrix = lil_matrix((cells + 2, cells + 2))
    transfer = diffusion / dx ** 2 / retardation
    surface = 2 * diffusion / dx
    matrix[0, 0] = -clearance - area * surface / volume
    matrix[0, 1] = area * surface / volume
    for i in range(1, cells + 1):
        matrix[i, i] = -2 * transfer
        if i > 1:
            matrix[i, i - 1] = transfer
        if i < cells:
            matrix[i, i + 1] = transfer
    matrix[1, 0], matrix[1, 1] = 2 * transfer, -3 * transfer
    matrix[cells, cells] = -transfer
    matrix[-1, 0] = clearance * volume
    matrix = matrix.tocsr()
    initial = np.zeros(cells + 2)
    initial[0] = float(release == 0)
    times = np.unique(np.r_[np.linspace(0, 6, 121), np.linspace(6, 168, 325)])
    def rhs(t, y):
        derivative = matrix @ y
        if release > 0 and t < release:
            derivative[0] += 1 / release
        return derivative
    solution = solve_ivp(rhs, (0, 168), initial, method="BDF", t_eval=times,
                         jac=matrix, rtol=1e-7, atol=1e-10, max_step=.5)
    if not solution.success:
        raise RuntimeError(solution.message)
    c = solution.y
    if float(c.min()) < -1e-7:
        raise ValueError("Transport solution produced negative concentrations")
    expected = volume * (np.minimum(times / release, 1) if release else np.ones_like(times))
    total = volume * c[0] + retardation * area * dx * c[1:cells + 1].sum(axis=0) + c[-1]
    error = float(np.abs(total - expected).max() / volume)
    if error > 1e-4:
        raise ValueError("Transport calculation violates administered-dose mass balance")
    return {"times": times, "synovial": c[0], "deep": c[cells],
            "deep_max_relative_to_initial_bolus": float(c[cells].max()),
            "deep_auc_relative_concentration_hours": float(np.trapezoid(c[cells], times)),
            "time_of_deep_max_hours": float(times[c[cells].argmax()]),
            "mass_balance_relative_error": error}


def analyze(run):
    run.stage = "19"
    rows = []
    settings = {"mouse_scenario": (.07, 10., 10.), "human_scenario": (2., 2000., 5000.)}
    for (species, geometry), diffusion, binding, half_life, release in itertools.product(
            settings.items(), [.036, .36], [1., 10.], [.5, 2., 6.], [0., 6., 24.]):
        result = simulate(*geometry, diffusion, binding, half_life, release)
        rows.append({"scenario": species, "thickness_mm": geometry[0], "surface_area_mm2": geometry[1],
            "synovial_volume_mm3": geometry[2], "diffusion_mm2_per_hour": diffusion,
            "binding_retardation": binding, "synovial_clearance_half_life_hours": half_life,
            "release_duration_hours": release, **{k:v for k,v in result.items() if k not in {"times", "synovial", "deep"}}})
    coarse = simulate(2., 2000., 5000., .36, 10., 2., 6., cells=40)
    fine = simulate(2., 2000., 5000., .36, 10., 2., 6., cells=80)
    convergence = abs(coarse["deep_max_relative_to_initial_bolus"] / fine["deep_max_relative_to_initial_bolus"] - 1)
    if convergence > .05:
        raise ValueError("Deep concentration failed declared grid convergence criterion")
    path = (run.directory / "exposure/scenario-results.csv").resolve()
    path.relative_to(run.directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)
    example = []
    for label, geometry in settings.items():
        for release in [0., 6., 24.]:
            result = simulate(*geometry, .36, 10., 2., release)
            example.extend({"scenario": label, "release_duration_hours": release,
                "time_hours": float(t), "synovial_relative_concentration": float(s), "deep_relative_concentration": float(d)}
                for t, s, d in zip(result["times"], result["synovial"], result["deep"]))
    pd.DataFrame(example).to_csv(path.with_name("example-trajectories.csv"), index=False)
    report = {"scenario_count": len(rows), "hypothesis": "Finite, locally delivered drug must enter cartilage and cells before clearance; matched-dose release may change deep exposure.",
        "model": "One-dimensional finite-volume diffusion coupled to a well-mixed synovial compartment, reversible linear binding retardation, synovial first-order clearance and no flux at bone. Uniform initial bolus versus equal-total-dose zero-order release.",
        "parameter_status": "All geometry, diffusion, binding, release and clearance values are declared sensitivity scenarios, not measurements of the designed molecules or a fitted human knee. D=.36mm2/h corresponds to 1e-6cm2/s as discussed in the transport letter, not a measured HPGD-inhibitor coefficient.",
        "source_context": "DOI10.1016/j.ocarto.2026.100794 is a transport letter; its scaling argument does not demonstrate candidate penetration.",
        "normalization": "Each case has identical administered mass within a geometry; initial bolus synovial concentration=1 arbitrary unit. No IC50-to-dose conversion and no inferred clinical injection interval.",
        "checks": {"maximum_mass_balance_relative_error": max(r["mass_balance_relative_error"] for r in rows),
                   "grid_40_to_80_relative_deep_peak_difference": convergence,
                   "grid_acceptance_relative_difference": .05, "nonnegative_tolerance": 1e-7},
        "limitations_that_change_next_step": ["Measure actual cartilage and intracellular unbound concentrations, diffusion, binding and synovial clearance before selecting a depot.",
            "Matrix binding can increase total tissue drug while delaying free-drug penetration; bulk tissue concentration cannot establish cellular HPGD inhibition.",
            "Longer exposure also lengthens PGE2 perturbation in off-target joint compartments. Select the shortest exposure that preserves post-washout mechanics."]}
    run.write("exposure/model-and-numerical-checks.json", report)
    print(json.dumps(report), flush=True)
    return report


if __name__ == "__main__":
    os.environ["TMPDIR"] = str(CASE / "tmp")
    case = CaseRun(CASE)
    case.stage = "19"
    case.call("pharmacology.cartilage_diffusion_clearance_sensitivity", {"matched_total_dose": True,
        "biological_measurements": False}, lambda: analyze(case))
