# Model Card: MobiLoop Damage Detection (`mobilenetv2-rust-v1`)

## Model Details
- **Model Version**: `mobilenetv2-rust-v1`
- **Architecture**: MobileNetV2 (ImageNet-pretrained backbone, fine-tuned two-stage classifier head)
- **Format**: ONNX (`models_store/damage_model.onnx`)
- **Input Size**: `224 x 224` RGB image
- **Classes**: `GOOD`, `DAMAGED`
- **Decision Threshold (`DAMAGED`)**: `0.4876` (selected to prioritize recall on the `DAMAGED` class)

## Intended Use
- **Primary Use**: Assistive-device photo damage screening during donation, return, handover, and inspection workflows in MobiLoop.
- **Suggestion Only**: The model outputs a **suggestion only** (`GOOD` / `DAMAGED` with confidence and class probabilities). It **never** changes device status automatically; the volunteer technician's decision (`CONFIRMED` or `OVERRIDDEN`) is always final.
- **Low-Confidence Handling**: Predictions below `AI_MIN_CONFIDENCE` (default `0.60`) are flagged as *"Uncertain, manual inspection needed"*.

## Evaluation Metrics (Test Split)
Evaluated once on the held-out test split (`111` images: `60` `GOOD`, `51` `DAMAGED`):

| Metric | Value |
| --- | --- |
| Accuracy | `0.9369` (93.69%) |
| ROC AUC | `0.9788` |
| PR AUC | `0.9755` |

### Per-Class Metrics
| Class | Precision | Recall | F1-Score | Support |
| --- | --- | --- | --- | --- |
| `GOOD` | `0.9492` | `0.9333` | `0.9412` | `60` |
| `DAMAGED` | `0.9231` | `0.9412` | `0.9320` | `51` |

### Confusion Matrix
- `GOOD` predicted `GOOD`: `56` | `GOOD` predicted `DAMAGED`: `4`
- `DAMAGED` predicted `GOOD`: `3` | `DAMAGED` predicted `DAMAGED`: `48`

Visualizations: `models_store/confusion_matrix.png`, `models_store/roc_pr_curves.png`, `models_store/gradcam_samples.png`.

## Known Limitations
- **Domain & Device Coverage**: Trained on the provided `datasets/damage/` dataset; assistive device types, materials, or damage patterns not represented in the training data may have lower accuracy.
- **Lighting & Angles**: Poor lighting, motion blur, extreme angles, or occluded damage can reduce confidence or cause misclassifications.
- **Not a Safety Certification**: Passing the AI check does not guarantee mechanical safety (e.g., brakes, frame integrity, weight capacity); physical inspection by a technician is required.
