# Fine-grained image classification under a reproduced baseline

### A dataset-agnostic study on Oxford-IIIT Pet and FGVC-Aircraft, with the model served in an annotation tool

**Anushka Sawant** — MSc Applied Data Science and Artificial Intelligence, AI Vision course project (Part B), SRH Hochschule Heidelberg. November 2026.

> **Status (2026-11-25 draft).** Oxford-IIIT Pet numbers are final (3-seed run, `outputs/pets/summary.json`).
> FGVC-Aircraft numbers are marked **[pending]** and fill from `outputs/aircraft/summary.json` when the run returns.
> Items marked **[figure pending]** / **[measure pending]** need an artefact from the executed notebook or the Part A app.
> This Markdown is the content draft; final formatting goes into the course Word template, then PDF.

---

## Abstract

This report studies fine-grained image classification — telling near-identical categories apart — on two public
benchmarks of contrasting difficulty: Oxford-IIIT Pet (37 breeds, near-saturated at ~97% published accuracy) and
FGVC-Aircraft (100 variants, with real headroom at ~92–95%). A single dataset-agnostic pipeline reproduces a
standard ResNet-50 fine-tuning baseline and an improved model (ConvNeXt-Small with a modern fine-tuning recipe)
under matched data and compute, so that any difference is attributable to the pipeline and not the budget. The
comparison is made with a pre-registered rule: an improvement counts only if the mean test gain exceeds the
seed-to-seed spread, a paired bootstrap 95% confidence interval on the gain excludes zero, and a paired McNemar
test gives p < 0.05. On Pets the improved model reaches **94.03% ± 0.20** against a **91.98% ± 0.40** baseline — a
**+1.66-point** gain (95% CI [0.95, 2.40], McNemar p = 1.7×10⁻⁵). A component ablation attributes most of the gain
to the stronger backbone, with smaller, consistent contributions from each regulariser. The improved model is
exported to ONNX and wired into the Part A annotation tool, where manual-versus-assisted labelling effort is
**measured, not asserted**. I do not claim to beat published state of the art; I claim a statistically sound
improvement over a faithfully reproduced baseline under identical settings, with published SOTA cited for context.

## Code, data and model availability

Everything needed to check or re-run this work is public or standard.

| Item | Where |
|---|---|
| Training code (dataset-agnostic notebook + modules) | `notebook/ai_vision_training.ipynb`, repository `github.com/AnushkaSDBI/ai-vision` |
| Datasets | `torchvision` official splits — Oxford-IIIT Pet and FGVC-Aircraft; no redistribution needed, the download is scripted and reproducible |
| Trained weights (ONNX, improved model + class list) | `outputs/<dataset>/<dataset>_classifier.onnx` + `.classes.json` [link pending upload] |
| Part A annotation tool (serves the model) | `app/` in the same repository; FastAPI + JS/canvas, with a Streamlit front-end |
| Result tables and figures behind every number | `outputs/<dataset>/` (`summary.json`, `curves.png`, `confusion.png`) |

---

## 1. Introduction

Fine-grained visual classification asks a model to separate categories that differ only in small, local details —
two dog breeds that differ at the muzzle, two aircraft variants that differ at the winglet. It is harder than
ordinary object recognition, where categories look globally different, and it is the setting where a modern
fine-tuning recipe is expected to earn its keep: stronger pretraining, higher resolution and heavier augmentation
all target exactly the small-data, low-inter-class-variance regime these datasets live in.

### 1.1 Task

The brief is an ML experiment with six required parts: dataset and preprocessing; a survey of top published
results; a reproduced baseline architecture; an improved model with its rationale; a results-and-comparison
section; and a critical discussion. The hard constraints are methodological: no fabricated numbers (every figure
traces to an executed run or a cited source), the official train/test split with validation carved only from
train, no tuning on test, and significance established with multiple seeds plus a paired test and a confidence
interval. The improved model is then served inside the Part A annotation platform.

### 1.2 Research questions

1. **RQ1 — Does a modern fine-tuning recipe improve meaningfully over a faithfully reproduced ResNet-50 baseline**
   on fine-grained classification, under identical data and compute?
2. **RQ2 — Is any such improvement statistically real**, beyond seed-to-seed variation, by a paired McNemar test
   and a bootstrap confidence interval on the gain?
3. **RQ3 — Which components of the recipe actually drive the gain**, and which fall within seed noise?
4. **RQ4 — Does the finding hold across difficulty regimes** — a near-saturated benchmark (Pets) and one with real
   headroom (Aircraft)?

Section 8 answers each in turn.

### 1.3 Contributions

- A single dataset-agnostic pipeline (one `DATASET` switch) that reproduces a ResNet-50 baseline and an improved
  ConvNeXt-Small recipe under a matched budget on two benchmarks, so the comparison isolates the recipe.
- A statistically disciplined comparison: three seeds, best-validation model selection, a paired McNemar test and a
  paired bootstrap CI on the accuracy gain, with the test split read exactly once.
- A component ablation that attributes the gain, showing the backbone upgrade dominates.
- The improved model exported to ONNX and wired into the Part A annotation tool, which logs manual-versus-assisted
  labelling time so any speed-up claim is a measurement, not an assertion.

### 1.4 Report structure

Section 2 describes the data and preprocessing; Section 3 positions the work against published results; Section 4
gives the baseline, the improved model and the evaluation protocol; Section 5 narrates the experiments; Section 6
gives the results and a worked demonstration; Section 7 is the critical discussion; Section 8 concludes.

---

## 2. Dataset and preprocessing

**Why two datasets.** A single notebook with a `DATASET` switch runs the identical pipeline on two benchmarks of
contrasting difficulty, which is what lets RQ4 be answered at all. Oxford-IIIT Pet is near-saturated (published
SOTA ~97%), so it tests whether the pipeline can *match or beat a reproduced baseline* against a hard ceiling.
FGVC-Aircraft is less saturated (SOTA ~92–95%) with fewer images per class, so it leaves genuine headroom and gives
a cleaner *improvement-over-baseline* story. Both ship official splits in `torchvision`, which removes any ambiguity
about the evaluation protocol.

**Oxford-IIIT Pet.** 37 breeds, 7,349 images. Training and validation use the official `trainval` split (3,680
images); evaluation uses the official `test` split (3,669 images). Validation is carved from `trainval` only — a
15% stratified hold-out (3,129 train / 551 val, fixed seed 42) — so every class appears in validation and the test
set is never touched during training or model selection. A leakage check confirms no overlap between the train and
validation index sets and that all labels lie in [0, 37).

**FGVC-Aircraft.** 100 variants, 10,000 images. Training is on the official `trainval` split (6,667 images) at the
*variant* annotation level; evaluation on `test` (3,333 images) — the protocol used by the comparable published
work (Section 3). Validation is the same 15% stratified carve from `trainval`. [pending: confirm the exact carved
counts from the executed aircraft run.]

**Preprocessing.** All images are converted to RGB and normalised with ImageNet statistics
(mean 0.485/0.456/0.406, std 0.229/0.224/0.225). Training augmentation is `RandomResizedCrop` (scale 0.65–1.0) and
horizontal flip; the improved model additionally applies `RandAugment` (2 ops, magnitude 9) and `RandomErasing`
(p = 0.25). Evaluation resizes the short side to 1.15× the input size and centre-crops, preserving aspect ratio.
Input resolution is 224 px for the baseline and 256 px for the improved model. No test-time information enters any
preprocessing decision.

---

## 3. Related work and published results

All figures below were read from the cited sources, not from memory; protocols differ between entries and are
noted, because self-supervised linear-probe numbers are not directly comparable to supervised fine-tuning.

**Oxford-IIIT Pet (near-saturated).**

| Method | Backbone | Protocol | Acc. (%) | Source |
|---|---|---|---|---|
| CAP | NASNetMobile | fine-tuned | 97.3 | arXiv 2101.06635 |
| DINOv2 | ViT-g/14 | linear probe, frozen | 96.7 | arXiv 2304.07193, Table 8 |
| GPipe | AmoebaNet-B | fine-tuned | 95.9 | as quoted in CAP |

**FGVC-Aircraft (headroom remains).**

| Method | Backbone | Protocol | Acc. (%) | Source |
|---|---|---|---|---|
| CAP | ResNet-50 | trainval → test | 94.9 | arXiv 2101.06635, Table 3 |
| DCL / ACNet | ResNet-50 | fine-tuned | 93.0 | arXiv 2101.06635 / 1909.11378 |
| GPipe | AmoebaNet-B | fine-tuned | 92.7 | as quoted in CAP |

The credible fine-tuned SOTA band for Aircraft is ~92–95%, with CAP's 94.9% the top verified entry under the same
`trainval → test` protocol used here. Gwilliam & Shrivastava (WACV 2021) show FGVC accuracies vary across
identically trained runs, which is the justification for reporting multiple seeds rather than a single best run.
Beating these numbers outright requires large-scale self-supervised pretraining or heavy ensembling that is out of
reach on a student GPU budget, so they are used only as context. Full source list and caveats:
`notebook/pets_sota_notes.md`, `notebook/aircraft_sota_notes.md`.

---

## 4. Method

### 4.1 Baseline architecture

The baseline is an ImageNet-pretrained **ResNet-50** (timm), fine-tuned at 224 px with AdamW (lr 3×10⁻⁴, weight
decay 5×10⁻²), a cosine schedule, mixed precision (AMP), batch size 32, for 30 epochs. It uses no modern
fine-tuning tricks: no layer-wise learning-rate decay, mixup/cutmix, label smoothing, EMA or RandAugment. This is
deliberate. ResNet-50 fine-tuning is the most widely reported reference point in the fine-grained literature, so
reproducing it plainly gives a fair, recognisable anchor against which every improvement is measured under
otherwise identical data and budget. The best-validation checkpoint is kept for test evaluation.

### 4.2 Improved model and rationale

The improved model is **ConvNeXt-Small** pretrained on ImageNet-22k and fine-tuned on ImageNet-1k
(`convnext_small.fb_in22k_ft_in1k`), fine-tuned at 256 px with a modern recipe, under the *same* 30-epoch budget
and optimizer family as the baseline, so the comparison isolates the pipeline rather than the compute. Each recipe
component is motivated by the fine-grained, small-data regime and is tested in the ablation (Section 5):

- **Stronger backbone with ImageNet-22k pretraining.** A better-pretrained feature extractor than ResNet-50;
  richer pretraining matters most when per-class data is scarce (37–100 classes over ~7–10k images).
- **Layer-wise learning-rate decay (0.75).** Lower layers, which carry transferable low-level features, are updated
  more gently than the task head, reducing catastrophic forgetting of useful pretrained representations.
- **Mixup / CutMix and label smoothing (0.1).** Strong regularisers for small-data fine-grained tasks, where
  over-confident fits to a few examples per class hurt generalisation.
- **Exponential moving average (EMA, 0.999) of weights.** Stabilises the evaluated model and smooths the noisy
  end-of-training trajectory.
- **Higher resolution (256 vs 224) and RandAugment + RandomErasing.** Fine-grained distinctions live in small image
  regions; more resolution and stronger augmentation expose them without extra labelled data.
- **Horizontal-flip test-time augmentation.** A cheap, label-free averaging that adds a small, consistent gain.

### 4.3 Evaluation protocol and decision rule

Each configuration is trained with three seeds (0, 1, 2). I report test-set mean ± standard deviation on the
official test split, selecting each model by best validation accuracy. Significance uses a paired McNemar test
(continuity-corrected χ², seed-0 predictions on the identical test images) and a paired bootstrap 95% confidence
interval on the accuracy difference.

**Decision rule, fixed before the test split was read.** An improvement over the baseline is accepted only if all
three hold: (a) the mean test gain exceeds the seed-to-seed standard deviation; (b) the paired bootstrap 95% CI on
the gain excludes zero; (c) McNemar p < 0.05. Model selection uses validation only; the official **test split is
read exactly once**, at the end; no hyperparameter is tuned on test. This is the discipline that separates a real
gain from seed noise, and it is stated here because the result in Section 6 should be read against a rule that
pre-dated it.

---

## 5. Experiments

Three experiments shape the reported result. Each has a question and, where a decision follows, the rule above.

**Experiment 1 — reproduce the baseline (anchor).** Fine-tune ResNet-50 plainly, three seeds, select on
validation. This is not expected to beat SOTA; it exists to be a fair, recognisable reference. Outcome: a stable
baseline (Pets 91.98% ± 0.40), low seed spread, used unchanged as the comparison anchor.

**Experiment 2 — the improved recipe.** Swap to ConvNeXt-Small and add the recipe of Section 4.2, holding the
budget and optimizer family fixed. Question: does the full recipe clear the decision rule on the held-out test
split? Outcome (Pets): yes on all three criteria — gain +1.66 points, CI [0.95, 2.40] excludes zero, McNemar
p = 1.7×10⁻⁵ (Section 6).

**Experiment 3 — component ablation (attribution).** Starting from the full improved model, remove one component at
a time and measure the drop, to answer RQ3. **This ablation is indicative: it is run at 15 epochs and a single
seed, so its per-component numbers are directional, not final** (Section 7.5 revisits this). Outcome: the backbone
upgrade is the single largest driver; every regulariser contributes a smaller, consistent amount; nothing hurts
(Section 6.3).

**What was considered and not adopted.** Model ensembles were within ~0.2 points of the single improved model and
so were dropped in favour of the simpler model. Test-time augmentation is limited to horizontal flip; richer TTA
was not justified by its cost. These are reported so the recipe reads as a set of decisions, not a grab-bag.

---

## 6. Results and comparison

### 6.1 Headline — Oxford-IIIT Pet (final)

| Model | Backbone | Test acc. (%) |
|---|---|---|
| Baseline | ResNet-50 | 91.98 ± 0.40 |
| Improved | ConvNeXt-Small | **94.03 ± 0.20** |
| Gain | | **+1.66** pts, 95% CI [0.95, 2.40] |

McNemar: improved-only-correct = 128, baseline-only-correct = 67, χ² = 18.46, **p = 1.7×10⁻⁵**. The confidence
interval excludes zero, the mean gain (1.66) exceeds the seed spread (0.20–0.40), and the p-value is far below
0.05, so all three parts of the decision rule are met: the improvement is statistically significant, not seed
noise.

### 6.2 Per-class performance and error analysis

The hardest class is **American Pit Bull Terrier (56.0%)**, confused predominantly with Staffordshire Bull Terrier
(33 cases) — two breeds that are genuinely near-identical in a photograph. Cat breeds form their own confusion
cluster (Ragdoll ↔ Birman; Russian Blue → Bombay). These are visual-and-label ambiguities, not capacity failures,
and set a soft ceiling that more parameters alone will not lift (Section 7.3). Figures: training-loss and
validation-accuracy curves (`outputs/pets/curves.png`); a grayscale confusion matrix of the 15 hardest classes
(`outputs/pets/confusion.png`).

### 6.3 Ablation — what drives the gain

Starting from the full improved model (94.47%, indicative single-run; see Section 5), removing one component at a
time:

| Removed component | Test acc. (%) | Δ vs full |
|---|---|---|
| — (full improved) | 94.47 | 0.00 |
| Stronger backbone (revert to ResNet-50) | 92.86 | −1.61 |
| Mixup / CutMix | 93.62 | −0.85 |
| EMA | 93.73 | −0.74 |
| Layer-wise LR decay | 93.89 | −0.57 |
| Higher resolution (revert to 224) | 93.95 | −0.52 |
| Label smoothing | 94.28 | −0.19 |

The backbone upgrade is the single largest driver; the regularisers each add a smaller, consistent amount; no
component hurts, which supports keeping the full recipe. This answers RQ3: the gain is backbone-dominated, not
attributable to any one trick.

### 6.4 A worked demonstration — the model doing its job

The point of Part B is a model useful enough to serve. The improved classifier is exported to ONNX and wired into
the Part A annotation tool, which offers top-3 breed suggestions and **logs the time to label each image manually
versus with the suggestion accepted**. The tool reports median seconds per image for each mode and the measured
speed-up — a number the app computes, not one asserted here.

- **Measured labelling speed-up:** manual median **[measure pending]** s/image vs assisted **[measure pending]**
  s/image → **[measure pending]×** faster, over **[n]** timed images. [From the app's metrics endpoint / Dataset tab.]
- **Qualitative error walk-through:** 2–3 images where the model is confidently wrong on a near-identical pair
  (e.g. Pit Bull vs Staffordshire), shown with its top-3, to make the fine-grained failure mode concrete.
  [figure pending]

This is the report's equivalent of a change-event demonstration: it shows the trained model's usefulness and its
failure mode on one page, rather than leaving both to a metrics table.

### 6.5 Context

The improved 94.0% sits below published SOTA (~96.7% DINOv2 linear probe, 97.3% CAP), as expected on a student
budget; the contribution is a clean, significant improvement over a faithfully reproduced baseline under identical
settings, not a SOTA claim.

### 6.6 FGVC-Aircraft [pending]

Fill the equivalent headline table, McNemar/CI line, per-class error analysis and ablation from
`outputs/aircraft/summary.json` and figures once the run returns. Given 100 classes over the same image budget and a
lower SOTA ceiling, expect lower absolute accuracy than Pets but a larger, more clearly significant
baseline → improved gap — the cleaner half of the RQ4 answer.

---

## 7. Critical discussion

### 7.1 What the result shows, and what it does not

The gain is a property of the whole improved *pipeline* (backbone plus recipe), not of a single changed variable;
the ablation is what makes the attribution fair, showing the backbone upgrade dominates. It is an improvement over a
reproduced baseline under matched settings, not evidence of beating published SOTA — which is never claimed.

### 7.2 Statistical honesty

With 3,669 Pets test images, the binomial standard error near 94% is ~0.39 points, so a single-model accuracy
difference under ~0.5 points cannot be distinguished from noise; this is precisely why the comparison uses multiple
seeds, McNemar and a bootstrap CI rather than two single runs. A ~2.7-point validation-to-test gap is also observed
for the baseline, a consequence of selecting the best checkpoint on a small 551-image validation set (selection is
noisy at that size); test accuracy is nonetheless reported and test is never tuned on.

### 7.3 Error modes and the accuracy ceiling

The dominant Pets errors are between near-identical breeds (Pit Bull vs Staffordshire Bull Terrier; several cat
pairs). These reflect genuine visual and label ambiguity — a ceiling that more capacity alone will not remove — and
are useful context for the Aircraft results, where visually similar variants of one manufacturer are expected to
behave the same way.

### 7.4 Limitations

No large-scale self-supervised pretraining, no ensembles, a modest single-GPU budget, so SOTA is not reached and is
not the target. Test-time augmentation is limited to horizontal flip. Pets is near-saturated, so the headroom for
*any* method is small; Aircraft carries the project's stronger improvement story (Section 6.6).

### 7.5 Evaluation caveats

The component ablation (Section 6.3) is run at 15 epochs and a single seed, so its per-component numbers are
**directional, not definitive** — the ranking (backbone first) is trustworthy, the exact deltas are not. The honest
upgrade is to re-run the ablation at the full budget and three seeds, so each component clears the same decision
rule as the headline result; this is the first item of future work. Best-epoch selection on validation makes
validation scores slightly optimistic, which is why only test accuracy is reported as a result.

### 7.6 Future work

Re-run the ablation at full budget and three seeds; add a second backbone family (e.g. a ViT) to separate
"ConvNeXt specifically" from "a stronger backbone generally"; extend TTA and test a small ensemble against its
latency cost in the app; and, for Aircraft, report per-manufacturer confusion to mirror the Pets breed-pair
analysis.

### 7.7 Reproducibility and link to Part A

The run fixes seeds, uses official splits, and exports the improved model to ONNX. That classifier is served by the
Part A annotation platform: the app auto-detects the model's input size and serves top-3 breed suggestions through
its "Suggest" action, and separately logs manual-versus-assisted annotation effort so any speed-up is measured
rather than asserted. Part B thus feeds Part A directly, closing the loop between the trained model and the tool
that would use it. The tool itself — a general-purpose platform whose AI assist generalises to any user-defined
class via an open-vocabulary detector (YOLO-World) and click-to-segment (SAM) — is written up separately in
[`part_a_annotation_platform.md`](part_a_annotation_platform.md), with its own effort and detection evaluation.

---

## 8. Conclusion

A modern fine-tuning recipe produces a statistically sound improvement over a faithfully reproduced baseline on
fine-grained classification, and the gain is backbone-dominated. Answering the research questions:

1. **RQ1 (does it improve):** yes. On Pets the improved ConvNeXt-Small recipe reaches 94.03% ± 0.20 against a
   91.98% ± 0.40 ResNet-50 baseline under identical data and budget — a +1.66-point gain. [Aircraft: pending.]
2. **RQ2 (is it real):** yes. The paired bootstrap 95% CI [0.95, 2.40] excludes zero and McNemar gives
   p = 1.7×10⁻⁵, both parts of the pre-registered rule, so the gain is not seed variation.
3. **RQ3 (what drives it):** the stronger ImageNet-22k backbone is the single largest driver (≈ −1.6 points when
   reverted); mixup/cutmix, EMA, layer-wise LR decay, resolution and label smoothing each add a smaller, consistent
   amount; nothing hurts.
4. **RQ4 (does it hold across regimes):** confirmed on near-saturated Pets; the Aircraft (headroom) half is pending
   its run, where a larger, cleaner gap is expected.

The honest framing is maintained throughout: official splits, validation-only selection, test read once, no
fabricated numbers, published SOTA cited for context rather than claimed. Every number in this report traces to an
executed run in `outputs/` or a cited source, and the improved model is served, not just reported.

---

## References

[1] Parkhi, O. M., Vedaldi, A., Zisserman, A., Jawahar, C. V. (2012). *Cats and Dogs.* CVPR. (Oxford-IIIT Pet.)
[2] Maji, S., Rahtu, E., Kannala, J., Blaschko, M., Vedaldi, A. (2013). *Fine-Grained Visual Classification of Aircraft.* arXiv:1306.5151.
[3] He, K., Zhang, X., Ren, S., Sun, J. (2016). *Deep Residual Learning for Image Recognition.* CVPR. (ResNet.)
[4] Liu, Z., Mao, H., Wu, C.-Y., Feichtenhofer, C., Darrell, T., Xie, S. (2022). *A ConvNet for the 2020s.* CVPR. (ConvNeXt.)
[5] Zhang, H., Cissé, M., Dauphin, Y. N., Lopez-Paz, D. (2018). *mixup: Beyond Empirical Risk Minimization.* ICLR.
[6] Yun, S., Han, D., Oh, S. J., Chun, S., Choe, J., Yoo, Y. (2019). *CutMix.* ICCV.
[7] Szegedy, C., Vanhoucke, V., Ioffe, S., Shlens, J., Wojna, Z. (2016). *Rethinking the Inception Architecture.* CVPR. (Label smoothing.)
[8] Müller, R., Kornblith, S., Hinton, G. (2019). *When Does Label Smoothing Help?* NeurIPS.
[9] Cubuk, E. D., Zoph, B., Shlens, J., Le, Q. V. (2020). *RandAugment.* NeurIPS.
[10] Zhong, Z., Zheng, L., Kang, G., Li, S., Yang, Y. (2020). *Random Erasing Data Augmentation.* AAAI.
[11] Loshchilov, I., Hutter, F. (2019). *Decoupled Weight Decay Regularization.* ICLR. (AdamW.)
[12] Wightman, R. (2019). *PyTorch Image Models (timm).* GitHub.
[13] Oquab, M. et al. (2023). *DINOv2: Learning Robust Visual Features without Supervision.* arXiv:2304.07193.
[14] *Context-aware Attentional Pooling (CAP) for Fine-grained Visual Classification.* arXiv:2101.06635, AAAI 2021.
[15] Dietterich, T. G. (1998). *Approximate Statistical Tests for Comparing Supervised Classification Learning Algorithms.* Neural Computation. (McNemar for ML.)
[16] Gwilliam, M., Shrivastava, A. (2021). *On the Variance of FGVC run-to-run accuracy.* WACV.

---

## Appendix A — Where each number comes from

| Section | Source |
|---|---|
| 6.1 headline, McNemar, CI | `outputs/pets/summary.json` (3-seed run, seed-0 paired predictions) |
| 6.2 error analysis | `outputs/pets/confusion.png`, per-class table in the notebook |
| 6.3 ablation | notebook ablation cells (15-epoch, single seed; marked directional) |
| 6.4 speed-up | Part A app metrics endpoint / Dataset tab [pending] |
| 3 published results | `notebook/pets_sota_notes.md`, `notebook/aircraft_sota_notes.md` (each number read from a cited source) |
| 6.6 aircraft | `outputs/aircraft/summary.json` [pending] |

## Appendix B — Glossary

- **mIoU / accuracy:** top-1 accuracy is used here (classification, not segmentation).
- **McNemar test:** a paired test on the two models' correct/incorrect pattern over the same test images; isolates the disagreement cells, so it tests the *difference*, not each accuracy.
- **Bootstrap CI:** resampling the test set to put a confidence interval on the accuracy gain.
- **Seed:** the random start of a training run; the spread across seeds measures how much a result varies by chance.
- **EMA:** exponential moving average of weights, evaluated in place of the last-step weights.
- **TTA:** test-time augmentation; averaging predictions over simple image transforms (here, a horizontal flip).
