# Oxford-IIIT Pet: published results (Phase 1, partial)

Status: 2026-11-09. Every number below was read from a cited source. Anything not listed was not verified.

## Verified numbers

| Method | Backbone | Protocol | Pets acc. (%) | Source |
|---|---|---|---|---|
| DINOv2 | ViT-g/14 | linear probe, frozen | 96.7 | DINOv2 paper, Table 8 (arXiv 2304.07193) |
| DINOv2 | ViT-L/14 | linear probe, frozen | 96.6 | same |
| DINOv2 | ViT-B/14 | linear probe, frozen | 96.2 | same |
| DINOv2 | ViT-S/14 | linear probe, frozen | 95.1 | same |
| OpenCLIP | ViT-G/14 | linear probe, frozen | 95.7 | same table |
| DINO | ViT-B/8 | linear probe, frozen | 93.2 | same table |
| MAE | ViT-H/14 | linear probe, frozen | 89.4 | same table |
| iBOT | ViT-L/16 | linear probe, frozen | 87.7 | same table |
| CAP | NASNetMobile, 224 crop | fine-tuned, 3,680 train / 3,669 test | 97.3 | arXiv 2101.06635, Tables 2-3 |
| GPipe | AmoebaNet-B | fine-tuned | 95.9 | as quoted in the CAP paper, Table 2 |

DINOv2 linear-probe protocol (Appendix B.3): linear layer, SGD, 12,500 iterations, random-resized-crop,
grid search on LR, 1 or 4 output layers, and optional patch-token concat. Best config picked on validation accuracy.

## Caveats

- CAP 97.3 is the top aggregator-leaderboard entry. The paper says only "pre-trained weights" and does not
  name the pretraining data, nor confirm the official split. Not checked against code. Do not treat as a hard target.
- Aggregator rows C-TPT, TPT, MTA, R-TPT, CLIP are CLIP zero-shot or test-time prompt tuning. Not comparable to supervised fine-tuning.
- EVA-02 does not report Pets accuracy in the text read.
- arXiv 2602.07534 uses a 12-breed cat subset with a custom split. Not comparable.
- Not yet verified: CLIP-paper linear-probe Pets numbers, SigLIP/SigLIP 2, any 2024-2026 fine-tune on all 37 breeds with the official split.

## Statistical resolution of the test set

Official test set: 3,669 images. At 97% accuracy the binomial SE is ~0.28 points, so a 95% CI is ~±0.55 points.
One image is 0.027 points. A gain under ~0.5 points cannot be told from noise with a single model.
Use 3+ seeds and a paired McNemar test on the same test images.
