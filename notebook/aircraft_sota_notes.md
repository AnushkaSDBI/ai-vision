# FGVC-Aircraft: published results (Phase 1)

Status: 2026-11-23. Every number below was read from a cited source. Anything not listed was not verified.

Dataset: 100 aircraft *variants*, 10,000 images (Maji et al. 2013, arXiv 1306.5151). The official release ships
three equal splits of ~3,333 each (train / val / test); torchvision exposes `train` (3,334), `val` (3,333),
`trainval` (6,667) and `test` (3,333). Most fine-grained papers **train on `trainval` (6,667) and report on
`test` (3,333)** at the variant level — which is exactly our protocol (notebook `load_official`, with a 15%
stratified validation slice carved out of `trainval` for model selection, never from test).

## Verified numbers

| Method | Backbone | Protocol | Aircraft acc. (%) | Source |
|---|---|---|---|---|
| CAP | ResNet-50 | trainval → test, fine-tuned | 94.9 | arXiv 2101.06635, Table 3 |
| DCL | ResNet-50 | fine-tuned | 93.0 | as quoted in CAP, Table 2 |
| ACNet | ResNet-50 | 6,667 / 3,333 split, fine-tuned | 93.0 | arXiv 1909.11378 |
| MC-Loss | — | fine-tuned | 92.9 | as quoted in CAP, Table 2 |
| GPipe | AmoebaNet-B | fine-tuned | 92.7 | as quoted in CAP, Table 2 |
| BARM | — | fine-tuned | 92.5 | as quoted in CAP, Table 2 |
| DFL | — | fine-tuned | 92.0 | as quoted in CAP, Table 2 |
| ACNet | VGG-16 | 6,667 / 3,333 split, fine-tuned | 91.2 | arXiv 1909.11378 |

So the credible fine-tuned SOTA band is roughly **92–95%**, with CAP's 94.9% (ResNet-50) the top verified entry
and directly comparable to our setup (same trainval → test protocol, 100 variants).

## Caveats

- **CAP 94.9** is the strongest verified number and uses the standard protocol. CAP is the same paper that tops
  the Pets notes (97.3). Treat it as "published SOTA for context," not a target to beat on a student budget.
- **Frozen / limited-protocol transformer numbers are not comparable.** GFT (arXiv 2504.09852) reports plain
  ViT-B 65.9, TransFG-B 76.5, GFT-B 76.5 on Aircraft — these come from a restricted protocol and sit far below
  the fine-tuned CNN numbers above. Do not put them in the same comparison as our fine-tune.
- **Run-to-run variance is real on this dataset.** Gwilliam & Shrivastava (WACV 2021) show FGVC accuracies swing
  across identically trained runs, so a single best run and an averaged run are not comparable. This is the
  justification for our 3-seed mean ± std + McNemar, not an optional nicety.
- An outlier 97.77% ("combined feature", Sequential Random Network, arXiv 2103.07230) could not be reconciled with
  the rest of the literature and is excluded.
- Split mismatch to watch: some papers (e.g. ACNet) describe a two-way 6,667 / 3,333 train/test split, i.e. they
  fold val into train before testing. That matches training on `trainval`, so the numbers stay comparable; just
  don't compare against any paper that reports on `val` or uses a custom split.

## Statistical resolution of the test set

Official test set: 3,333 images. At 90% accuracy the binomial SE is ~0.52 points, so a 95% CI is ~±1.0 point
(at 92% it is ~±0.9). One image is 0.030 points. A gain under ~1 point cannot be told from noise with a single
model — so, as with Pets, use 3+ seeds and a paired McNemar test on the same test images, plus a bootstrap CI on
the accuracy gain.

## Why Aircraft is the stronger story (vs Pets)

Pets is saturated (~97% SOTA, our improved run already at 94.0% test). Aircraft has 100 classes over the same
~10k images (so ~67 train images per class vs ~90 for Pets) and SOTA sits lower (~92–95%), so a from-scratch
fine-tuned **baseline lands further below SOTA and the baseline → improved gap is larger and easier to show
cleanly**. Expect lower absolute accuracy than Pets but a clearer, more defensible "improved over a reproduced
baseline under identical settings" result. Fill the actual numbers from `outputs/aircraft/summary.json` once the
run returns.
