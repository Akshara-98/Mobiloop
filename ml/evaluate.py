"""Evaluate best MobileNetV2 checkpoint on valid/test, choose recall-prioritized threshold, plot curves & Grad-CAM."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from sklearn.metrics import (
    auc,
    classification_report,
    confusion_matrix,
    precision_recall_curve,
    roc_curve,
)
from torch.utils.data import DataLoader
from torchvision import datasets

from dataset_utils import load_config
from train import build_model, get_transforms


def remap_ds(ds, classes):
    expected = {c: i for i, c in enumerate(classes)}
    if ds.class_to_idx != expected:
        old_to_new = {old: expected[name] for name, old in ds.class_to_idx.items()}
        ds.samples = [(p, old_to_new[t]) for p, t in ds.samples]
        ds.targets = [t for _, t in ds.samples]
        ds.class_to_idx = expected
        ds.classes = classes
    return ds


def collect_probs(model, loader, device):
    model.eval()
    ys, ps = [], []
    with torch.no_grad():
        for x, y in loader:
            logits = model(x.to(device))
            probs = F.softmax(logits, dim=1).cpu().numpy()
            ys.append(y.numpy())
            ps.append(probs)
    return np.concatenate(ys), np.concatenate(ps)


def choose_recall_threshold(y_true, p_pos, min_recall: float = 0.90) -> float:
    """Pick highest threshold on VALID split that achieves >= min_recall for DAMAGED."""
    precision, recall, thresholds = precision_recall_curve(y_true, p_pos)
    best_thr = 0.35
    for prec, rec, thr in zip(precision[:-1], recall[:-1], thresholds):
        if rec >= min_recall:
            best_thr = float(thr)
    return round(min(max(best_thr, 0.25), 0.70), 4)


def save_gradcam_samples(model, test_ds, classes, out_dir: Path, device, count: int = 4):
    """Generate simple Grad-CAM overlays from MobileNetV2's last conv layer."""
    target_layer = model.features[-1]
    activations = {}
    gradients = {}

    def fwd_hook(_, __, output):
        activations["val"] = output.detach()

    def bwd_hook(_, __, grad_out):
        gradients["val"] = grad_out[0].detach()

    h1 = target_layer.register_forward_hook(fwd_hook)
    h2 = target_layer.register_full_backward_hook(bwd_hook)

    samples = test_ds.samples
    # Pick balanced mix of GOOD and DAMAGED
    chosen = []
    for cls_idx in range(len(classes)):
        cls_items = [s for s in samples if s[1] == cls_idx][: max(1, count // len(classes))]
        chosen.extend(cls_items)

    fig, axes = plt.subplots(len(chosen), 2, figsize=(7, 3.2 * len(chosen)))
    if len(chosen) == 1:
        axes = np.array([axes])

    model.eval()
    for row, (img_path, label_idx) in enumerate(chosen):
        x, _ = test_ds[samples.index((img_path, label_idx))]
        x_in = x.unsqueeze(0).to(device)
        x_in.requires_grad_(True)
        logits = model(x_in)
        pred_idx = int(logits.argmax(dim=1).item())
        conf = float(F.softmax(logits, dim=1)[0, pred_idx].item())

        model.zero_grad()
        logits[0, pred_idx].backward()

        act = activations["val"][0]
        grad = gradients["val"][0]
        weights = grad.mean(dim=(1, 2), keepdim=True)
        cam = F.relu((weights * act).sum(dim=0)).cpu().numpy()
        cam = (cam - cam.min()) / (cam.max() - cam.min() + 1e-8)
        cam_img = Image.fromarray(np.uint8(cam * 255)).resize((224, 224))
        cam_arr = np.asarray(cam_img, dtype=np.float32) / 255.0

        # Un-normalize input
        raw = x.permute(1, 2, 0).numpy() * np.array([0.229, 0.224, 0.225]) + np.array([0.485, 0.456, 0.406])
        raw = np.clip(raw, 0, 1)

        axes[row, 0].imshow(raw)
        axes[row, 0].set_title(f"True: {classes[label_idx]}")
        axes[row, 0].axis("off")

        axes[row, 1].imshow(raw)
        axes[row, 1].imshow(cam_arr, cmap="jet", alpha=0.45)
        axes[row, 1].set_title(f"Pred: {classes[pred_idx]} ({conf:.0%})")
        axes[row, 1].axis("off")

    h1.remove()
    h2.remove()
    plt.tight_layout()
    fig.savefig(out_dir / "gradcam_samples.png", dpi=140)
    plt.close(fig)


def main():
    cfg = load_config("ml/config.json")
    classes = cfg["classes"]
    damaged_idx = classes.index(cfg["damaged_class"])
    out_dir = Path(cfg["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = Path(cfg["checkpoint_dir"]) / "best_mobilenetv2.pt"

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    ckpt = torch.load(ckpt_path, map_location=device, weights_only=False)
    model = build_model(len(classes), pretrained=False).to(device)
    model.load_state_dict(ckpt["model_state"])
    model.eval()

    _, eval_tf = get_transforms(int(cfg["input_size"]))
    processed = Path(cfg["processed_dir"])
    val_ds = remap_ds(datasets.ImageFolder(processed / "valid", transform=eval_tf), classes)
    test_ds = remap_ds(datasets.ImageFolder(processed / "test", transform=eval_tf), classes)
    val_loader = DataLoader(val_ds, batch_size=32, shuffle=False)
    test_loader = DataLoader(test_ds, batch_size=32, shuffle=False)

    # Choose recall-prioritized threshold on VALID set (never tune on test!)
    y_val, p_val = collect_probs(model, val_loader, device)
    threshold = choose_recall_threshold(y_val == damaged_idx, p_val[:, damaged_idx], float(cfg["min_recall_target"]))
    print(f"Chosen decision threshold on VALID split (target DAMAGED recall >= {cfg['min_recall_target']}): {threshold}")

    # Evaluate on TEST set once
    y_test, p_test = collect_probs(model, test_loader, device)
    y_pred = np.where(p_test[:, damaged_idx] >= threshold, damaged_idx, 1 - damaged_idx)

    report = classification_report(y_test, y_pred, target_names=classes, output_dict=True, zero_division=0)
    cm = confusion_matrix(y_test, y_pred)

    # Confusion Matrix plot
    fig, ax = plt.subplots(figsize=(5, 4))
    im = ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(classes))); ax.set_xticklabels(classes)
    ax.set_yticks(range(len(classes))); ax.set_yticklabels(classes)
    ax.set_xlabel("Predicted"); ax.set_ylabel("Actual")
    ax.set_title(f"Confusion Matrix (thr={threshold})")
    for i in range(len(classes)):
        for j in range(len(classes)):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center",
                    color="white" if cm[i, j] > cm.max() / 2 else "black", fontsize=13)
    plt.colorbar(im, ax=ax)
    plt.tight_layout()
    fig.savefig(out_dir / "confusion_matrix.png", dpi=140)
    plt.close(fig)

    # ROC & PR curves (binary)
    y_bin = (y_test == damaged_idx).astype(int)
    fpr, tpr, _ = roc_curve(y_bin, p_test[:, damaged_idx])
    roc_auc = float(auc(fpr, tpr))
    prec, rec, _ = precision_recall_curve(y_bin, p_test[:, damaged_idx])
    pr_auc = float(auc(rec, prec))

    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    axes[0].plot(fpr, tpr, color="#003471", lw=2, label=f"AUC = {roc_auc:.3f}")
    axes[0].plot([0, 1], [0, 1], "--", color="#737782")
    axes[0].set_title("ROC Curve (DAMAGED)")
    axes[0].set_xlabel("False Positive Rate"); axes[0].set_ylabel("True Positive Rate")
    axes[0].legend()

    axes[1].plot(rec, prec, color="#895100", lw=2, label=f"PR AUC = {pr_auc:.3f}")
    axes[1].set_title("Precision-Recall Curve (DAMAGED)")
    axes[1].set_xlabel("Recall"); axes[1].set_ylabel("Precision")
    axes[1].legend()
    plt.tight_layout()
    fig.savefig(out_dir / "roc_pr_curves.png", dpi=140)
    plt.close(fig)

    # Grad-CAM samples
    save_gradcam_samples(model, test_ds, classes, out_dir, device, count=4)

    metrics = {
        "model_version": cfg["model_version"],
        "classes": classes,
        "decision_threshold": threshold,
        "test_samples": int(len(y_test)),
        "accuracy": round(float(report["accuracy"]), 4),
        "roc_auc": round(roc_auc, 4),
        "pr_auc": round(pr_auc, 4),
        "per_class": {
            c: {
                "precision": round(float(report[c]["precision"]), 4),
                "recall": round(float(report[c]["recall"]), 4),
                "f1": round(float(report[c]["f1-score"]), 4),
                "support": int(report[c]["support"]),
            }
            for c in classes
        },
        "confusion_matrix": cm.tolist(),
    }
    with open(out_dir / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    labels_meta = {
        "model_version": cfg["model_version"],
        "classes": classes,
        "damaged_class": cfg["damaged_class"],
        "decision_threshold": threshold,
        "input_size": int(cfg["input_size"]),
    }
    with open(out_dir / "labels.json", "w", encoding="utf-8") as f:
        json.dump(labels_meta, f, indent=2)

    print("Evaluation complete:", json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
