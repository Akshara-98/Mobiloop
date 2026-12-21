# MobiLoop Offline ML Training Guide

This folder trains the **advisory photo damage detector** (`MobileNetV2` -> `ONNX`) in a separate environment so PyTorch is **never** added to the Railway web deployment (`requirements.txt`).

## Dataset
- Proxy dataset: `khoaliamle/Corrosion_Rust` (Hugging Face, MIT License)
- 750 RGB JPEG images (`no rust` -> `GOOD`, `rust` -> `DAMAGED`), 0 corrupt, 0 exact duplicates.
- Stratified 70/15/15 split is copied to `datasets/processed/` (originals untouched).

## Option 1: Run Locally
```bash
python -m venv .venv-ml
.venv-ml\Scripts\activate      # Windows (or source .venv-ml/bin/activate on Linux/macOS)
pip install -r ml/requirements-train.txt

python ml/train.py             # two-stage MobileNetV2 training + early stopping
python ml/evaluate.py          # validation threshold tuning, test metrics, plots, Grad-CAM
python ml/export_onnx.py       # exports models_store/damage_model.onnx & verifies parity
```

## Option 2: Run in Google Colab (Free GPU)
1. Open Google Colab and switch runtime to **GPU (T4)**.
2. Upload the `ml/` folder and `datasets/corrosion_rust/`.
3. Install training requirements:
   ```bash
   !pip install -r ml/requirements-train.txt
   ```
4. Run the pipeline:
   ```bash
   !python ml/train.py
   !python ml/evaluate.py
   !python ml/export_onnx.py
   ```
5. Download `models_store/damage_model.onnx`, `labels.json`, `metrics.json`, `confusion_matrix.png`, `roc_pr_curves.png`, and `gradcam_samples.png`, and place them in your repo's `models_store/`.

## Retraining With MobiLoop Technician Feedback
1. Export reviewed predictions from Django:
   ```bash
   python manage.py export_ai_feedback --output feedback.csv
   ```
2. Add confirmed/corrected real assistive-device photos (wheelchairs, walkers, crutches, etc.) into a new dataset folder, update `ml/config.json`, re-run `train.py` -> `evaluate.py` -> `export_onnx.py`.
3. Replace `models_store/damage_model.onnx` and `models_store/labels.json`, then restart web/worker services.
