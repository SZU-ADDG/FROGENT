from __future__ import annotations

import argparse
import json
import sys

from long_horizon_cartilage import CASE
from run_long_horizon_case import CaseRun

sys.path.insert(0, str(CASE / "python-packages"))

import GEOparse
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.multitest import multipletests


GENES = ["HPGD", "GDF5", "ALDH1A2", "FGF18", "CLK2", "ADAMTS5", "PTGS2",
         "PTGER1", "PTGER2", "PTGER3", "PTGER4", "SOX9", "ACAN", "COL2A1",
         "COL1A1", "COL10A1", "RUNX2", "MMP13", "CDKN2A"]


def characteristics(sample):
    return {key.strip().casefold(): value.strip() for item in sample["characteristics_ch1"]
            for key, separator, value in [item.partition(":")] if separator}


def finite_rows(frame):
    return json.loads(frame.to_json(orient="records"))


def bulk_analysis(run):
    run.stage = "05"
    workbook = pd.ExcelFile(run.directory / "transcriptomics/GSE114007-raw_counts.xlsx")
    normal = pd.read_excel(workbook, sheet_name="Normal").set_index("symbol")
    disease = pd.read_excel(workbook, sheet_name="OA").set_index("symbol")
    if not normal.index.is_unique or not disease.index.is_unique or not normal.index.equals(disease.index):
        raise ValueError("Raw gene identities must be unique and identical between sheets")
    counts = pd.concat([normal, disease], axis=1)
    if not np.isfinite(counts.to_numpy()).all() or (counts.to_numpy() < 0).any() or not np.equal(counts, counts.round()).all().all():
        raise ValueError("Expected finite nonnegative integer raw counts")
    metadata = run.read("transcriptomics/GSE114007-sample-metadata.json")
    by_title = {sample["title"][0].casefold(): sample for sample in metadata}
    rows = []
    for column in counts:
        sample = by_title[column.casefold()]
        fields = characteristics(sample)
        rows.append({"sample": column, "gsm": sample["gsm"], "oa": int(fields["oa grade"]) == 4,
                     "age": float(fields["age"]), "female": fields["sex"] == "F",
                     "platform": sample["platform_id"][0], "oa_grade": int(fields["oa grade"]),
                     "library_size": int(counts[column].sum())})
    meta = pd.DataFrame(rows).set_index("sample")
    if len(meta) != len(metadata) or meta.index.duplicated().any():
        raise ValueError("Sample identity correspondence is incomplete")
    design = pd.DataFrame({"intercept": 1.0, "oa": meta.oa.astype(float),
                           "age_centered": meta.age - meta.age.mean(), "female": meta.female.astype(float),
                           "platform_GPL18573": (meta.platform == "GPL18573").astype(float)})
    rank = int(np.linalg.matrix_rank(design))
    if rank != design.shape[1]:
        raise ValueError("OA contrast is not identifiable after covariate adjustment")
    logcpm = np.log2(counts.divide(counts.sum(axis=0), axis=1) * 1e6 + 0.5)
    results = []
    for gene in GENES:
        if gene not in logcpm.index:
            results.append({"gene": gene, "status": "absent_from_matrix"})
            continue
        y = logcpm.loc[gene]
        fit = sm.OLS(y, design).fit(cov_type="HC3")
        interval = fit.conf_int().loc["oa"]
        oa, control = y.loc[meta.oa], y.loc[~meta.oa]
        sensitivity = sm.OLS(np.log2(counts.loc[gene] / counts.sum(axis=0) * 1e6 + 1.0), design).fit(cov_type="HC3")
        row = {"gene": gene, "status": "analyzed", "normal_mean_log2cpm": float(control.mean()),
               "oa_mean_log2cpm": float(oa.mean()), "unadjusted_difference": float(oa.mean() - control.mean()),
               "adjusted_oa_difference": float(fit.params["oa"]), "adjusted_95ci": [float(x) for x in interval],
               "adjusted_p": float(fit.pvalues["oa"]), "pseudocount_1_adjusted_difference": float(sensitivity.params["oa"]),
               "within_platform": {}}
        for platform in meta.platform.unique():
            selected = meta.platform == platform
            subgroup = design.loc[selected].drop(columns="platform_GPL18573")
            if np.linalg.matrix_rank(subgroup) != subgroup.shape[1]:
                raise ValueError(f"Within-platform contrast rank deficient: {platform}")
            subfit = sm.OLS(y.loc[selected], subgroup).fit(cov_type="HC3")
            row["within_platform"][platform] = {"adjusted_difference": float(subfit.params["oa"]),
                                               "95ci": [float(x) for x in subfit.conf_int().loc["oa"]],
                                               "normal_n": int((selected & ~meta.oa).sum()), "oa_n": int((selected & meta.oa).sum())}
        results.append(row)
    measured = [x for x in results if x["status"] == "analyzed"]
    qvalues = multipletests([x["adjusted_p"] for x in measured], method="fdr_bh")[1]
    for row, qvalue in zip(measured, qvalues):
        row["selected_gene_family_bh_q"] = float(qvalue)
    run.write("transcriptomics/GSE114007-analysis.json", {
        "method": "Exploratory OLS on log2(CPM+0.5), age/sex/platform adjusted, HC3 covariance; selected-gene BH, not a genome-wide DESeq/voom reanalysis.",
        "design_columns": list(design), "design_rank": rank, "condition_number": float(np.linalg.cond(design)),
        "samples": finite_rows(meta.reset_index()), "genes_in_raw_matrix": len(counts),
        "age_by_group": finite_rows(meta.groupby("oa").age.agg(["count", "mean", "min", "max"]).reset_index()),
        "platform_by_group": finite_rows(pd.crosstab(meta.platform, meta.oa).reset_index()),
        "interpretation": "Cross-sectional end-stage tissue association; age imbalance and limited age overlap remain. No causal therapeutic direction is inferred from expression.",
        "results": results})
    pd.DataFrame(measured).drop(columns="within_platform").to_csv(run.directory / "transcriptomics/GSE114007-target-results.csv", index=False)
    print(json.dumps({"samples": len(meta), "age": finite_rows(meta.groupby("oa").age.agg(["mean", "min", "max"]).reset_index()),
                      "selected_results": [{k: v for k, v in row.items() if k != "within_platform"} for row in results[:6]]}))


def paired_analysis(run):
    run.stage = "06"
    path = run.directory / "transcriptomics/GSE57218-family.soft.gz"
    geo = GEOparse.get_GEO(filepath=str(path), silent=True)
    annotations = geo.gpls["GPL6947"].table.set_index("ID")
    records = []
    for gsm, sample in geo.gsms.items():
        fields = characteristics(sample.metadata)
        title = sample.metadata["title"][0]
        donor = title.rsplit("_", 2)[-2]
        records.append({"gsm": gsm, "donor": donor, "state": fields["disease state"],
                        "age": float(fields["age (yrs)"]), "sex": fields["sex"]})
    meta = pd.DataFrame(records)
    pairs = meta[meta.state.isin(["OA", "Preserved"])].pivot(index="donor", columns="state", values="gsm")
    if pairs.isna().any().any() or len(pairs) != 33:
        raise ValueError("Expected 33 complete matched OA/preserved donor pairs")
    matrix = pd.concat({gsm: sample.table.set_index("ID_REF")["VALUE"] for gsm, sample in geo.gsms.items()}, axis=1)
    if not np.isfinite(matrix.to_numpy()).all():
        raise ValueError("Provided normalized array values contain non-finite entries")
    results = []
    for gene in GENES:
        probes = annotations.index[annotations.Symbol == gene].intersection(matrix.index)
        if probes.empty:
            results.append({"gene": gene, "status": "no_exact_symbol_probe"})
            continue
        values = matrix.loc[probes].median(axis=0)
        differences = np.array([values[row.OA] - values[row.Preserved] for row in pairs.itertuples()])
        test = stats.ttest_1samp(differences, 0)
        ci = stats.t.interval(0.95, len(differences) - 1, loc=differences.mean(), scale=stats.sem(differences))
        probe_rows = []
        for probe in probes:
            difference = np.array([matrix.loc[probe, row.OA] - matrix.loc[probe, row.Preserved] for row in pairs.itertuples()])
            probe_rows.append({"probe": probe, "mean_paired_difference": float(difference.mean()),
                               "positive_pairs": int((difference > 0).sum())})
        results.append({"gene": gene, "status": "analyzed", "probes": probe_rows,
                        "median_probe_mean_paired_difference": float(differences.mean()),
                        "95ci": [float(x) for x in ci], "paired_p": float(test.pvalue),
                        "positive_pairs": int((differences > 0).sum()), "paired_n": len(differences)})
    measured = [x for x in results if x["status"] == "analyzed"]
    for row, qvalue in zip(measured, multipletests([x["paired_p"] for x in measured], method="fdr_bh")[1]):
        row["selected_gene_family_bh_q"] = float(qvalue)
    run.write("transcriptomics/GSE57218-paired-analysis.json", {
        "method": "Within-donor OA minus preserved, median across exact-symbol probes, paired t confidence interval and selected-gene BH.",
        "units": "Depositor-provided VST/robust-spline-normalized array intensity; differences are not log2 fold changes.",
        "pairs": finite_rows(pairs.reset_index()), "sample_metadata": finite_rows(meta),
        "excluded_healthy_samples": int((meta.state == "Healthy").sum()),
        "scope": "OA-affected joints in RAAK; preserved tissue is not healthy-donor cartilage, and public sample metadata does not identify joint site for each donor.",
        "results": results})
    print(json.dumps({"paired_n": len(pairs), "results": results[:6]}))


def single_cell_analysis(run):
    run.stage = "06"
    qc = pd.read_excel(run.directory / "transcriptomics/GSE104782-cell-quality.xlsx").set_index("Cell")
    counts = pd.read_csv(run.directory / "transcriptomics/GSE104782-counts.txt.gz", sep="\t", index_col="gene")
    if not counts.index.is_unique or not counts.columns.is_unique or set(counts.columns) != set(qc.index):
        raise ValueError("Single-cell count and annotation identities do not match exactly")
    accepted = qc[qc.Cluster.notna()].copy()
    accepted["donor"] = accepted.index.str.extract(r"^(OA[0-9]+)_", expand=False)
    if accepted.donor.isna().any():
        raise ValueError("Single-cell donor identity is missing")
    counts = counts.loc[:, accepted.index]
    if not np.isfinite(counts.to_numpy()).all() or (counts.to_numpy() < 0).any():
        raise ValueError("Single-cell matrix has invalid counts")
    libraries = counts.sum(axis=0)
    if (libraries <= 0).any():
        raise ValueError("Accepted single cell has zero total counts")
    pseudobulk = counts.T.groupby(accepted.donor).sum().T
    results = []
    for gene in GENES:
        if gene not in counts.index:
            results.append({"gene": gene, "status": "absent_from_matrix"})
            continue
        values = counts.loc[gene]
        cells = accepted.assign(count=values, detected=values > 0)
        clusters = []
        for (donor, cluster), group in cells.groupby(["donor", "Cluster"]):
            clusters.append({"donor": donor, "cluster": cluster, "cells": len(group),
                             "detected_cells": int(group.detected.sum()),
                             "detected_fraction": float(group.detected.mean()),
                             "pseudobulk_cpm": float(group["count"].sum() / libraries.loc[group.index].sum() * 1e6)})
        donor_values = pseudobulk.loc[gene] / pseudobulk.sum(axis=0) * 1e6
        results.append({"gene": gene, "status": "analyzed", "detected_cells": int((values > 0).sum()),
                        "accepted_cells": len(values), "detected_fraction": float((values > 0).mean()),
                        "donor_pseudobulk_cpm": {k: float(v) for k, v in donor_values.items()},
                        "donor_cluster": clusters})
    run.write("transcriptomics/GSE104782-localization.json", {
        "method": "Depositor-assigned accepted clusters, exact cell matching, donor and donor/cluster pseudobulk plus detection fractions. No per-cell independent-sample significance tests.",
        "all_cells": len(qc), "accepted_cells": len(accepted), "unassigned_excluded": int(qc.Cluster.isna().sum()),
        "donors": sorted(accepted.donor.unique()), "cluster_counts": {k: int(v) for k, v in accepted.Cluster.value_counts().items()},
        "donor_cluster_counts": finite_rows(accepted.groupby(["donor", "Cluster"]).size().rename("n").reset_index()),
        "scope": "OA cartilage only; this dataset cannot estimate OA versus healthy differential expression. Dropout is not evidence of absent protein or enzyme activity.",
        "results": results})
    print(json.dumps({"accepted_cells": len(accepted), "donors": accepted.donor.nunique(),
                      "targets": [{k:v for k,v in row.items() if k != "donor_cluster"} for row in results[:6]]}))


def inspect_inputs(run):
    run.stage = "05"
    summary = {}
    for accession in ["GSE114007", "GSE57218", "GSE104782"]:
        path = run.directory / "transcriptomics" / f"{accession}-family.soft.gz"
        if not path.is_file():
            continue
        geo = run.call("geo.parse_sample_metadata", {"accession": accession, "parser": "GEOparse-2.0.4"},
                       lambda p=path: GEOparse.get_GEO(filepath=str(p), silent=True))
        sample_rows = [{"gsm": key, **sample.metadata} for key, sample in geo.gsms.items()]
        run.write(f"transcriptomics/{accession}-sample-metadata.json", sample_rows)
        summary[accession] = {"sample_count": len(sample_rows), "series": geo.metadata,
                              "first_samples": sample_rows[:3],
                              "platforms": {k: {"shape": list(v.table.shape), "columns": list(v.table.columns),
                                                 "first_rows": v.table.head(2).fillna("").to_dict(orient="records")}
                                            for k, v in geo.gpls.items()}}
    workbook = pd.ExcelFile(run.directory / "transcriptomics/GSE114007-raw_counts.xlsx")
    summary["GSE114007_workbook"] = {"sheets": workbook.sheet_names,
                                    "head": pd.read_excel(workbook, nrows=4).fillna("").to_dict(orient="records")}
    qc_path = run.directory / "transcriptomics/GSE104782-cell-quality.xlsx"
    if qc_path.exists():
        qc = pd.ExcelFile(qc_path)
        summary["single_cell_quality"] = {"sheets": qc.sheet_names,
                                         "head": pd.read_excel(qc, nrows=8).fillna("").to_dict(orient="records")}
    count_path = run.directory / "transcriptomics/GSE104782-counts.txt.gz"
    if count_path.exists():
        preview = pd.read_csv(count_path, sep="\t", nrows=3)
        summary["single_cell_counts"] = {"columns": list(preview.columns[:20]), "ncolumns": len(preview.columns),
                                         "first_values": preview.iloc[:, :8].fillna("").to_dict(orient="records")}
    run.write("transcriptomics/input-inspection.json", summary)
    print(json.dumps(summary, ensure_ascii=False, default=str)[:28000])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["inspect", "bulk", "paired", "single-cell"])
    args = parser.parse_args()
    run = CaseRun(CASE)
    run.stage = "05" if args.action in ["inspect", "bulk"] else "06"
    {"inspect": inspect_inputs,
     "bulk": lambda r: r.call("transcriptomics.adjusted_bulk_target_analysis", {"genes": GENES}, lambda: bulk_analysis(r)),
     "paired": lambda r: r.call("transcriptomics.within_donor_target_analysis", {"genes": GENES}, lambda: paired_analysis(r)),
     "single-cell": lambda r: r.call("transcriptomics.donor_aware_cell_localization", {"genes": GENES}, lambda: single_cell_analysis(r))}[args.action](run)


if __name__ == "__main__":
    main()
