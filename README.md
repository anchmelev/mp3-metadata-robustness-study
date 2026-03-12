# mp3-metadata-robustness-study

Reproducible comparative experiment for malformed Xing/Info metadata handling in lightweight MP3 decoders.

## What This Repository Contains

This repository packages a small experimental setup used to study parser robustness in compact MP3 decoders under malformed metadata inputs. The focus is low-bitrate truncated and forged VBR-related first-frame layouts, especially Xing/Info paths that are traversed before full residual-length validation.

The current experiment compares:

- `minimp3`
- `dr_mp3`
- `libmad`

The repository includes:

- a shared MP3 corpus with valid and malformed inputs
- one minimal harness per decoder
- a corpus generator
- a unified experiment runner for `ASan` and `UBSan`
- summarized experimental results

## Repository Layout

- `corpus/`
  - generated valid inputs
  - malformed regression-style inputs
  - `manifest.tsv` with file classes, hashes, and notes
- `harnesses/`
  - `minimp3_harness.c`
  - `dr_mp3_harness.c`
  - `libmad_harness.c`
- `scripts/`
  - `generate_corpus.py`
  - `run_experiment.py`
- `results/`
  - `summary.tsv`
  - `summary.json`
  - `aggregate.json`
- `third_party/`
  - curated vendored decoder sources required for reproduction

## Research Goal

The main question is whether malformed Xing/Info metadata handling weaknesses in a compact decoder are best understood as:

- an isolated bug in one codebase, or
- a recurring robustness pattern in lightweight metadata-directed parser paths

The setup is intentionally small. It is meant to support a clean, defensible comparative case study rather than a large ecosystem survey.

## Reproducing The Experiment

Prerequisites:

- `python3`
- `ffmpeg`
- `clang`
- `make`

Generate the corpus:

```bash
python3 scripts/generate_corpus.py
```

Run the full experiment:

```bash
python3 scripts/run_experiment.py
```

The runner builds sanitizer variants of the harnesses, executes the full corpus, and rewrites the summary files in `results/`.

## Notes

- The repository tracks reproducible experiment inputs, harnesses, and summarized outputs.
- Build artifacts, raw sanitizer logs, and local drafting files are intentionally excluded from version control.
- The scope is parser robustness and memory-safety behavior, not exploit development.
