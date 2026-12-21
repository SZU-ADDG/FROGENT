# Eight-task regression inputs

This directory contains the model-visible inputs from the exposed eight-task benchmark, with 20 cases per task. The CSV files retain the input fields in their original row order. Reference answers, drug reference structures, rationales and subject annotations are excluded. The scoring script reads the separate reference archive.

The binding-mechanism cases use the original 6 Å binding-site excerpts in `test_data6PDB/`. The design cases use the 20 pocket files in `test_data7/`, ordered by filename. Preserve the line breaks inside questions and the fixed-width PDB records when editing data.

The two protocols under `runtime/evaluation/revision-20260807/` specify the external adaptations and the three-seed comparison. The selected score reader combines the paired results from `revision-20260805/` with the chemistry and two retrieval summaries from `revision-20260811/`. These six JSON files are tracked individually. No other local run directories are required for the regression tests listed in the [project README](../../../../README.md).

## Robin attribution

`robin-resources.json` is the recorded prompt resource manifest for the first target-retrieval batch at seed 20260807. Both retrieval tasks used the same resource list. The file contains truncated excerpts from [Future-House/robin at 4a5cce3](https://github.com/Future-House/robin/tree/4a5cce310f3bc7663a67117db88af43b84733ffe), distributed under the [Apache License 2.0](Robin-LICENSE.txt). Each digest refers to the complete upstream file. The 24,000-character prompt budget leaves the final entry with an empty excerpt.
