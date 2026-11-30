# Screenshots

Real screenshots of the running tool (not generated or retouched). All but `13-effort.png` are already in
place; `13-effort.png` waits on a timed manual-vs-assisted labelling pass (the effort panel currently shows
no data). To reshoot any, use the filenames below — light ("Drafting Paper") theme, DataLab toolbar cropped.

| Filename | What it shows | Used in |
|---|---|---|
| `01-landing.png` | The landing page (animated hero) | README (optional), report |
| `02-editor.png` | Editor mid-work: a street scene with hybrid boxes + confidence, the AI-assist panel and the GPU badge | README header, report §1 |
| `03-dataset.png` | Dataset tab: stats cards (images / done / boxes / split) | report §2 |
| `04-classbalance.png` | Dataset tab: class-balance table | report §2 |
| `06-sam.png` | Rail → ✦ magic, an object traced as a SAM polygon | report §2 |
| `07-engine.png` | The Engine dropdown open (Auto / COCO / YOLO-World / Fine-tuned) | report §4 |
| `08-finetune.png` | Fine-tune panel showing `fine-tuned detector ready (train=27, val=7)` | report §4 |
| `09-runcheck.png` | **Run check** — metric cards (P 0.85 / R 0.94 / F1 0.89) + per-class table | README, report §4 |
| `10-export.png` | Export tab (the 6 format cards) | report §2 |
| `11-failure-window.png` | A street sign wrongly proposed as `window` (wrong-class failure) | report §4 |
| `12-failure-empty.png` | A bridge scene where the detector proposes **0 boxes** (nothing-detected failure) | report §4 |
| `13-effort.png` | Dataset effort panel — median manual vs AI-assisted + speed-up (do a timed pass first) | report §4 |

Minimum set for the submission: `02`, `06`, `07`, `08`, `09`, `11`, `12`, `10`.
