# Ledger: an AI-assisted image annotation tool

### Vision models pre-label any image domain; the person reviews and corrects

**Anushka Sawant**
MSc Applied Data Science and Artificial Intelligence, AI Vision course project (solo)
SRH Hochschule Heidelberg
November 2026

## Abstract

I built an image annotation tool. The person uploads images, defines their own classes, and the AI draws the first boxes and masks. The person then reviews and corrects them. The tool is general-purpose. It makes no assumption about the kind of image or the label set, and the AI assistance works on classes the person invents at project time.

The AI is a hybrid of two detectors. A trained COCO model handles the eighty common object classes. An open-vocabulary model handles any other class name the person types. The two sets of boxes are merged and de-duplicated. A segmentation model turns a single click into a polygon mask. The person can also fine-tune a detector on their own corrected boxes, and plug in an image-level classifier that was trained separately.

The tool measures itself. It scores the AI boxes against the person's own boxes and reports precision, recall and F1 at IoU 0.5, per class and overall. On a mixed street set of thirty-one reviewed images the hybrid detector reaches precision 0.851, recall 0.937 and F1 0.892. It also logs time per image, so manual labelling can be compared against AI-assisted labelling rather than claimed. The whole thing runs as one process, with no build step, and the AI buttons report "unavailable" instead of faking a result when a model is missing.

## 1. Introduction

Labelling images by hand is slow. A person draws a box around every object, types a class, and repeats this for thousands of images. Most of the time is spent on objects a model already recognises. My goal was a tool where the model does the first pass and the person only fixes what is wrong.

The brief set three requirements for the tool, and each one shaped a design choice.

The tool must work on any image domain. It cannot assume street scenes, or medical scans, or documents. So nothing in the code refers to a fixed dataset. Upload accepts any image, and the same features work the same way on every kind of image.

The labels must be defined by the person, not hard-coded. So classes are a per-project list that the person edits in the interface. They are stored in the database, never in the source. Export category identifiers come from this list.

The AI assistance must generalise to new image types and new classes. This is the hard part, and the easy one to get wrong. A detector trained on a fixed list of eighty classes does not generalise to a class the person invents. So the main AI assist is open-vocabulary. The person's own class names become the detector's vocabulary, and the detector proposes those labels on any image.

The intended user is someone building a small dataset for their own computer-vision project. A student, a researcher, or a practitioner who needs a few hundred labelled images and does not want to pay for a commercial annotation service. The tool is self-hosted and runs on a single machine.

I report precision, recall and F1, not accuracy. Accuracy on a detection task is dominated by the easy, common objects. Precision and recall show where the AI is weak, which is the part that actually costs the person time.

![The landing page. The tool is a general-purpose, AI-assisted annotator.](../docs/images/01-landing.png)

## 2. What the tool does

The person creates a project, adds a class list, uploads images, and labels them with help from the AI. The screen has three parts. A list of images on the left, the canvas in the middle, and the classes and AI controls on the right. A small tool rail on the far left switches between select, magic select, erase and pan.

![The annotation editor. The AI has proposed boxes with confidence scores on a street scene, and the person reviews them.](../docs/images/02-editor.png)

The main features are these.

Drawing and editing. The person drags to make a box, clicks to select one, and drags the handles to resize it. Arrow keys nudge a box. A number key sets its class. Backspace deletes it. The canvas zooms and pans, and a fit key returns to the whole image. These are the actions a person repeats thousands of times, so they are all on the keyboard.

Auto-label. One button runs the AI on the current image and draws the boxes it finds. The engine behind the button is chosen from a dropdown, covered in Section 4. A confidence slider sets how sure the model must be before it proposes a box. The person then deletes the wrong boxes and keeps the rest.

Magic select. With the magic tool active, a single click on an object traces its outline as a polygon. This turns box labelling into polygon segmentation without extra effort.

Also detected. When the AI finds a common object that is not in the person's class list, it offers it as a chip. One click adds that class and its boxes. This is how the person discovers labels they had not thought of.

Label next. The tool ranks the unlabelled images by how unsure the detector is, and jumps to the most uncertain one. Labelling effort then goes where it teaches the most.

Fine-tune. After a few images are corrected, a background job trains a detector on the person's own boxes. Once it is done, Auto-label uses that model, so it proposes the project's own classes.

Run check. The tool scores the AI against the person's boxes and shows precision, recall and F1. The person sees the quality of the assistance without leaving the tool.

Export. The labels export to COCO with boxes and polygons, YOLO, YOLO segmentation, Pascal VOC, folders by label, and an effort log as a CSV. These are the formats standard training pipelines read.

![The export tab. Six standard formats, so the output drops straight into a training pipeline.](../docs/images/10-export.png)

## 3. System architecture

### 3.1 One process

The whole tool is one process. A FastAPI server serves both the web interface and the REST API on one port. The interface is a single-page app written in plain JavaScript over an HTML canvas. There is no build step, no second server, and no Node runtime. The person runs one command and opens one URL.

I chose this on purpose. A two-process setup, with a separate front-end server, is one more thing to install, keep running, and version. For a self-hosted tool that a single person runs on their own machine, one process is simpler and harder to break.

Data lives in SQLite and a folder of image files, both under a data directory that the person can point at persistent storage. On a container that wipes its disk on restart, pointing the data directory at a mounted volume keeps the projects.

### 3.2 Data model

A project has a name and a class list. An image belongs to a project and stores its width, height, split, a done flag, and a no-objects flag. Annotations are boxes and polygons. A box is four numbers and a class index, in the pixels of the original image. A polygon is a list of points and a class index. Each image also stores an effort record, which is the time spent on it and counts of how many boxes were drawn, edited and deleted, and whether the AI was used.

Everything is in original-image pixels. The canvas scales for display, but the stored numbers never depend on zoom or screen size, so an export is exact.

### 3.3 How the AI is integrated

The AI models are optional and lazy-loaded. The first time a feature is used, its model is loaded. If the library or the weights are missing, the button reports "unavailable" and the tool keeps working. A model is never faked, and a missing model never crashes the tool.

Each assist is a server endpoint. The interface calls it, receives boxes or a polygon as plain numbers, and draws them. The detectors run through Ultralytics. The segmentation model is MobileSAM. The image-level classifier runs through ONNX Runtime. All of these are standard libraries, pinned in one requirements file.

The models adapt to the hardware. On a machine with a GPU the tool loads the large, accurate detectors. On a CPU-only machine it loads smaller ones, so a person checking the tool is not left waiting. The interface shows which device the AI runs on.

## 4. The AI models and how each one helps

This section covers each model, what it is good at, and where its help ends. I am honest about the limits because the person needs to know when to trust the AI and when to draw by hand.

### 4.1 Auto-label: a hybrid detector

The default engine is a hybrid of two detectors.

The first is a COCO detector, YOLO11. It is trained on eighty common object classes, such as person, car, bus, dog and chair. It is accurate on those classes and fast.

The second is an open-vocabulary detector, YOLO-World version 2. It takes text as its vocabulary. I give it the person's own class names, so it proposes those labels. This is the part that answers the general-purpose requirement. The person can type "pothole" or "scratch" and get boxes, with no retraining.

The hybrid runs both. For a class that COCO already knows, I use the COCO box, because a trained detector is stronger than open-vocabulary on its own classes. For a class COCO does not know, I use the open-vocabulary box. Then I merge the two sets and drop duplicate boxes of the same class that overlap too much. The result is strong on common objects and still open to any class name.

When the COCO detector finds an object that is not in the person's list, I do not throw it away. I offer it as a chip. The person adds it with one click, with its boxes. This is useful because people forget classes, and the detector reminds them.

![An indoor scene. The hybrid detector labelled chairs, a television and a couch, and offers vase, potted plant and clock as one-click chips because they are not yet in the class list.](../docs/images/05-chips.png)

The engine is a dropdown, so the person can override the default. They can force the COCO detector, force open-vocabulary, or use their fine-tuned model.

![The engine dropdown. Hybrid is the default. The person can also pick COCO, open-vocabulary, or their own fine-tuned model.](../docs/images/07-engine.png)

### 4.2 Point to mask

The segmentation model is MobileSAM, a small version of Segment Anything. With the magic tool active, a click on an object returns its outline. I thin the outline to about sixty points, so it stays light and editable. This is class-agnostic. It traces any object, whatever its class, from one click.

![Magic select. One click on the lamp traced its outline as a polygon.](../docs/images/06-sam.png)

### 4.3 Active learning

The Label next button ranks the unlabelled images by uncertainty. I run the open-vocabulary detector and count how many of its boxes sit in an ambiguous confidence band, where the model is neither sure nor sure it is wrong. The image with the most ambiguous boxes goes first. Labelling the uncertain images first is worth more than labelling easy ones, because the uncertain ones are where the model learns.

### 4.4 Fine-tuning on the person's labels

The open-vocabulary detector is general but noisier than a detector trained on the exact class. So the tool can fine-tune. After the person has corrected a set of images, a background job trains a small YOLO detector on their boxes. Once it is done, Auto-label switches to that model, so it proposes the project's own classes and gets steadier at them.

![The fine-tune panel. The detector has trained on the person's corrected boxes and Auto-label now uses it.](../docs/images/08-finetune.png)

The honest caveat is that fine-tuning needs data. On a few dozen rough boxes across many classes, the trained detector is weak and the hybrid is still the better default. Fine-tuning pays off once the person has many corrected boxes of a few classes. It is the part of the tool that closes the loop, not the part that works on day one.

### 4.5 The image-level classifier

The tool also has a whole-image classifier, exposed as a Suggest button. This is where a separately trained model plugs in. For the AI Vision project I trained a fine-grained classifier on the Oxford-IIIT Pet dataset and exported it to ONNX. The model is a ConvNeXt-Small with a modern fine-tuning recipe. On the Pet test set it reaches 94.03 percent accuracy, against 91.98 percent for a reproduced ResNet-50 baseline, a gain of 1.66 points with a 95 percent bootstrap interval of 0.95 to 2.40 and a McNemar p-value of 1.7 by ten to the minus five. Training was done in a separate notebook, with three seeds, validation carved from train only, and no tuning on the test set.

The classifier is the one model trained and statistically validated in this project. The detectors and the segmentation model are pretrained weights, used as assistance. I keep this distinction clear, because the detectors are tools the tool uses, while the classifier is a result I measured.

![Test accuracy of the reproduced ResNet-50 baseline against the improved ConvNeXt-Small model on Oxford-IIIT Pet. Error bars are over three seeds.](../docs/images/nb-comparison.png)

![Training loss and validation accuracy per epoch for the improved classifier. The loss falls steadily and validation accuracy settles above 94 percent.](../docs/images/nb-curves.png)

![Confusion matrix for the fifteen hardest breeds. The diagonal is strong, and the few errors are between visually close breeds.](../docs/images/nb-confusion.png)

## 5. How the tool is evaluated

The tool is evaluated on a project the person has labelled, so the person's reviewed boxes are the ground truth. Two things are reported. The same code runs in a script and inside the tool, under the Run check button, so the number the person sees is the number the report uses.

Detection quality. The hybrid detector runs on each reviewed image. Its boxes are matched to the person's boxes at IoU 0.5, greedily, highest-confidence first, one match per box. Precision, recall and F1 are reported per class and overall. This measures how close the raw AI suggestion is to what a person accepts. I fixed the confidence at 0.25 for the score, which is the point where false positives are cut without losing many true boxes.

Effort. The tool logs the time spent on each image and whether the AI was used. From this it reports the median time for manual images, the median time for AI-assisted images, and the speed-up. This is measured, not asserted. Commercial tools often claim a speed-up with no method. This one reports one, with the method fixed.

## 6. Results

### 6.1 Detection quality

I measured the hybrid detector on a street project of thirty-one reviewed images, at IoU 0.5 and confidence 0.25. The overall numbers are precision 0.851, recall 0.937 and F1 0.892.

![The Run check inside the tool. Precision 0.851, recall 0.937, F1 0.892, with a per-class breakdown.](../docs/images/09-runcheck.png)

The per-class numbers show where radar-free object detection is strong and where it is not. The common objects score well. The rare ones and the background regions do not.

| Class | Precision | Recall | F1 |
|---|---|---|---|
| bus | 1.00 | 1.00 | 1.00 |
| dog | 1.00 | 1.00 | 1.00 |
| train | 1.00 | 1.00 | 1.00 |
| clock | 1.00 | 1.00 | 1.00 |
| backpack | 1.00 | 1.00 | 1.00 |
| car | 0.86 | 0.98 | 0.92 |
| handbag | 0.86 | 1.00 | 0.92 |
| bicycle | 0.92 | 1.00 | 0.96 |
| person | 0.85 | 0.96 | 0.90 |
| traffic light | 0.82 | 1.00 | 0.90 |
| suitcase | 0.75 | 1.00 | 0.86 |
| motorcycle | 0.77 | 0.87 | 0.81 |
| truck | 0.50 | 1.00 | 0.67 |
| shoe | 0.67 | 0.67 | 0.67 |

The strong number is not an accident of one engine. An earlier version scored the open-vocabulary detector alone at confidence 0.1 and reached F1 0.62. Most of the gap is the trained COCO half of the hybrid, and a sensible confidence threshold. The two changes together lifted the F1 from 0.62 to 0.89.

### 6.2 Effort saved

The effort comparison needs both arms. The person labels some images without the AI, which sets the manual baseline, and some with the AI, which sets the assisted number. The tool reports the medians and the speed-up. To keep it fair I warmed the model first, so the first-call wait is not timed, and I used images of similar difficulty for both arms.

On a controlled set of four images, two labelled by hand and two with Auto-label and correction, the median manual time was 87.3 seconds per image and the median assisted time was 13.5 seconds. That is a speed-up of 6.47 times. The raw per-image log is in [`eval/results/effort_log.csv`](../eval/results/effort_log.csv).

| Measure | Value |
|---|---|
| Images timed | 4 (2 manual, 2 AI-assisted) |
| Median seconds per image, manual | 87.3 |
| Median seconds per image, AI-assisted | 13.5 |
| Speed-up | 6.47 times |

The sample is small, so I read this as a clear demonstration, not a large study. The point is the direction, and it is the point of the tool. A first, uncontrolled run showed the opposite, because the assisted images were the dense ones and the model wait was timed. That is why the fair comparison matters, and why the tool reports the method and not only the number.

The dataset tab also shows the class balance, so the person can see which classes are under-labelled before training on them.

![The dataset tab. Image counts, the split, and per-class box counts.](../docs/images/03-dataset.png)

### 6.3 Failure cases

The AI gets things wrong, and the tool is built around that. Two failures are worth showing, because they are the common ones.

The first is a wrong class. On a street sign the open-vocabulary detector proposes "window" at 33 percent, and reads a nearby person as "car" at 73 percent. These are plausible shapes labelled with the wrong word. The person deletes each with one click. Low-confidence proposals like these are the reason the review step exists.

![A wrong class. The detector labelled a street sign as window and a person as car, both at low confidence.](../docs/images/11-failure-window.png)

The second is nothing detected. On a photo of a bridge against sky and water the detector returns zero boxes. The scene is all background. There is no discrete object to box. The tool proposes nothing rather than inventing boxes, and the person draws the bridge by hand or traces it with the magic tool.

![Nothing detected. A bridge scene is all background, so the detector proposes zero boxes.](../docs/images/12-failure-empty.png)

The third pattern is the background classes. Building, road, sky and water, labelled as whole regions, are not objects. An object detector draws boxes around things, not around regions. So these classes score near zero in the detection check, and the person labels them by hand. This is a property of object detection, not a bug in the tool.

## 7. Limitations

The tool has clear limits, and I put them in one place.

The integrated detectors are pretrained. The hybrid detector and the segmentation model are pretrained weights, used as assistance. They are not trained in this project. The one model I trained and validated is the image-level classifier.

Open-vocabulary is noisier than a trained detector. It generalises to any class name, but it proposes more wrong boxes than a detector trained on that exact class. This is why it is a suggestion the person corrects, and why the tool offers fine-tuning once there is enough data.

Background classes are not detectable. Building, road, sky and similar regions are not objects, so the detector cannot box them. The person labels them by hand or with the magic tool.

Fine-tuning needs volume. On a few dozen rough labels the fine-tuned detector is weak. It beats the hybrid only once the person has many corrected boxes of a few classes.

Polygon vertices are not draggable. A box is fully editable on the canvas. A polygon from the magic tool is not, beyond removing the last one and clicking again. A full point editor is the clear next step.

The effort number depends on an honest manual pass. The speed-up is only meaningful if the person labels some images without the AI. If every image is auto-labelled, there is no manual baseline to compare against.

## 8. Conclusion

I built a general-purpose annotation tool where vision models do the first pass and the person corrects it. The AI is a hybrid of a trained detector and an open-vocabulary detector, so it is strong on common objects and open to any class the person invents. A segmentation model turns a click into a mask, active learning orders the work, and the person can fine-tune on their own boxes. The tool measures its own assistance, and on a thirty-one-image street set the hybrid reaches an F1 of 0.892 at IoU 0.5. The model I trained and validated, the image-level classifier, plugs into the same tool through the Suggest path.

The honest reading is that the detection quality is set by the models and the review step, not by anything clever in the tool. The value of the tool is that it puts a strong first pass in front of the person, shows them where it is wrong, and measures how much it helped. With more time I would add a polygon point editor, a pending-review flow where proposals are accepted or rejected before they commit, and a second domain in the default demo set beyond street scenes.

## References

[1] FastAPI. Web framework for the server. https://fastapi.tiangolo.com
[2] Jocher, G. et al. Ultralytics YOLO11 and YOLO-World. Open-source detection models used for auto-label. https://docs.ultralytics.com
[3] Zhang, C. et al. (2023). Faster Segment Anything: MobileSAM. Used for click-to-polygon.
[4] Kirillov, A. et al. (2023). Segment Anything. ICCV.
[5] ONNX Runtime. Inference engine for the image-level classifier. https://onnxruntime.ai
[6] Lin, T. et al. (2014). Microsoft COCO: Common Objects in Context. ECCV. The eighty-class vocabulary of the trained detector.
[7] Liu, Z. et al. (2022). A ConvNet for the 2020s (ConvNeXt). CVPR. Backbone of the trained classifier.
[8] Parkhi, O. et al. (2012). Cats and Dogs (Oxford-IIIT Pet). CVPR. Dataset for the trained classifier.
[9] SQLite. Embedded database for projects and annotations. https://www.sqlite.org
[10] Claude (Anthropic), Claude Code. AI assistant used to help with code, review and drafting this report. 2026. https://claude.ai
