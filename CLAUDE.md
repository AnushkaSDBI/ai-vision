# AI Vision — project context

SRH AI Vision course project, solo. Owner: Anu (MSc Data Science & AI; strong on data engineering and
Python, so skip basics). This file carries context because the claude.ai Project and memory do not travel
with a teleported session.

## Deliverables
- **Part A — annotation platform** (`app/`): a Roboflow-style MVP. Built and tested. Not Roboflow; do not oversell it.
- **Part B — ML experiment** (`notebook/`, `report/`): public dataset, executed notebook with training plots,
  and a six-section report (dataset & preprocessing; top papers; baseline architecture; improved model & rationale;
  results & comparison; critical discussion).

## Decisions
- Deadline: 30 Nov 2026.
- Datasets: BOTH, via one dataset-agnostic notebook with a `DATASET` switch.
  1. Oxford-IIIT Pet (37 breeds, ~7.4k) — ties to the app; saturated (~97%), so "match/beat a reproduced baseline".
  2. FGVC-Aircraft (100 classes, ~10k) — real headroom; stronger "beat a reproduced baseline" story.
  Both are in torchvision with official splits. (Stanford Cars considered and rejected: unreliable official download.)
- Claim framing: "improved over a reproduced baseline under identical settings", published SOTA cited for context.
  Beating published SOTA outright is unrealistic on a student budget.
- Compute: Google Colab + SRH DataLab GPU (both available). Training does not run on the laptop or cloud sandbox.
- Report format: Word, then final PDF (default; confirm against course template).
- App stack: FastAPI + plain JS/canvas + SQLite. UI is light/editorial on purpose — not a dark vibecoded theme.

## Hard rules
- No fabricated numbers. Every report figure comes from the executed notebook or a cited source. Verify SOTA by search, not memory.
- Official train/test split. Carve validation out of train. No tuning on test.
- 3+ seeds, mean ± std, plus a bootstrap CI or McNemar test.
- Writing: plain prose, no AI-sounding filler. Diagrams grayscale, rounded boxes.

## Status (2026-11-10, local Windows checkout)
- `app/` rebuilt here from the tested cloud version. Verify it runs, then it is ready.
- Phase 1 research ~half done — see `notebook/pets_sota_notes.md`.
- Notebook and report: not started.
- Open inputs still needed: deadline, GPU access confirmed, report format/template, dataset confirmation.

## Split of work
Claude: research, notebook, app, report. Anu: run the notebook on a GPU, send the executed notebook back. Report
numbers come after that.
