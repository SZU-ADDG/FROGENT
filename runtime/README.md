# FROGENT runtime

This directory holds local execution state alongside versioned, curated evaluation and long-horizon campaign artifacts:

- `app/`: local application environment, uploads, memory database, and generated static files (ignored by Git);
- `tools/`: project-local scientific executables, environments, source packages, and canary outputs (ignored by Git);
- `evaluation/`: curated datasets, protocols, and retained outputs from bounded FROGENT benchmark evaluations;
- `long_horizon/`: curated, manuscript-facing artifacts (protocols, per-call tool traces, stage ledgers, verified SDF/CSV structures, calibration/ADMET/synthesis audits, figures, and falsification plans) for the two instrumented multi-hour prospective discovery campaigns (`cartilage-wish-20261215` and `brd4-bd1-20261214`); raw HTTP caches, bulky third-party GEO archives, copyrighted PDFs, and intermediate docking scratch files are excluded;
- `cache/`: local package-manager and model caches (ignored by Git).

All other local runtime payloads remain untracked and must never contain credentials or secrets.
