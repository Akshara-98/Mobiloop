"""Export best PyTorch MobileNetV2 checkpoint to ONNX and verify numerical parity."""
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch

from dataset_utils import load_config
from train import build_model


def main():
    cfg = load_config("ml/config.json")
    classes = cfg["classes"]
    input_size = int(cfg["input_size"])
    out_dir = Path(cfg["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    onnx_path = out_dir / "damage_model.onnx"
    ckpt_path = Path(cfg["checkpoint_dir"]) / "best_mobilenetv2.pt"

    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    model = build_model(len(classes), pretrained=False)
    model.load_state_dict(ckpt["model_state"])
    model.eval()

    dummy = torch.randn(1, 3, input_size, input_size)
    torch.onnx.export(
        model,
        dummy,
        str(onnx_path),
        input_names=["input"],
        output_names=["logits"],
        dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )

    # Verify ONNX output matches PyTorch output across 3 random samples
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    max_diffs = []
    for _ in range(3):
        sample = torch.randn(1, 3, input_size, input_size)
        with torch.no_grad():
            pt_out = model(sample).numpy()
        ort_out = sess.run(None, {"input": sample.numpy()})[0]
        max_diffs.append(float(np.max(np.abs(pt_out - ort_out))))

    size_mb = onnx_path.stat().st_size / (1024 * 1024)
    print(f"Exported ONNX model: {onnx_path} ({size_mb:.2f} MB)")
    print(f"Max absolute difference (PyTorch vs ONNX): {max(max_diffs):.6e}")
    assert max(max_diffs) < 1e-4, f"ONNX parity check failed: {max_diffs}"

    # Ensure labels.json exists even if evaluate hasn't written it yet
    labels_path = out_dir / "labels.json"
    if not labels_path.exists():
        with open(labels_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "model_version": cfg["model_version"],
                    "classes": classes,
                    "damaged_class": cfg["damaged_class"],
                    "decision_threshold": 0.5,
                    "input_size": input_size,
                },
                f,
                indent=2,
            )


if __name__ == "__main__":
    main()
