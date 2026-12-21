"""Two-stage MobileNetV2 transfer learning trainer for MobiLoop damage detection."""
import json
import random
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader
from torchvision import datasets, models, transforms

from dataset_utils import build_stratified_split, load_config


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def get_transforms(input_size: int):
    mean = [0.485, 0.456, 0.406]
    std = [0.229, 0.224, 0.225]
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(input_size, scale=(0.75, 1.0)),
        transforms.RandomHorizontalFlip(),
        transforms.RandomRotation(15),
        transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.2, hue=0.05),
        transforms.ToTensor(),
        transforms.Normalize(mean=mean, std=std),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize(int(round(input_size * 256 / 224))),
        transforms.CenterCrop(input_size),
        transforms.ToTensor(),
        transforms.Normalize(mean=mean, std=std),
    ])
    return train_tf, eval_tf


def build_model(num_classes: int, pretrained: bool = True) -> nn.Module:
    weights = models.MobileNet_V2_Weights.DEFAULT if pretrained else None
    model = models.mobilenet_v2(weights=weights)
    in_features = model.classifier[1].in_features
    model.classifier = nn.Sequential(
        nn.Dropout(p=0.3),
        nn.Linear(in_features, num_classes),
    )
    return model


def compute_class_weights(dataset: datasets.ImageFolder, class_order: list[str], device) -> torch.Tensor:
    counts = np.zeros(len(class_order), dtype=np.float32)
    for _, target in dataset.samples:
        counts[target] += 1
    total = np.sum(counts)
    weights = total / (len(counts) * np.maximum(counts, 1.0))
    return torch.tensor(weights, dtype=torch.float32, device=device)


def run_epoch(model, loader, criterion, optimizer, device, train: bool = True):
    model.train() if train else model.eval()
    total_loss = 0.0
    correct = 0
    total = 0

    with torch.set_grad_enabled(train):
        for x, y in loader:
            x, y = x.to(device), y.to(device)
            if train:
                optimizer.zero_grad()
            logits = model(x)
            loss = criterion(logits, y)
            if train:
                loss.backward()
                optimizer.step()
            total_loss += loss.item() * x.size(0)
            preds = logits.argmax(dim=1)
            correct += (preds == y).sum().item()
            total += x.size(0)
    return total_loss / max(total, 1), correct / max(total, 1)


def main():
    cfg = load_config("ml/config.json")
    set_seed(int(cfg["seed"]))
    build_stratified_split(cfg, overwrite=False)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Training on device: {device}")

    input_size = int(cfg["input_size"])
    train_tf, eval_tf = get_transforms(input_size)
    processed = Path(cfg["processed_dir"])

    train_ds = datasets.ImageFolder(processed / "train", transform=train_tf)
    val_ds = datasets.ImageFolder(processed / "valid", transform=eval_tf)
    # Enforce canonical class order ['GOOD', 'DAMAGED'] (or configured list)
    classes = cfg["classes"]
    expected_map = {cls: idx for idx, cls in enumerate(classes)}
    if train_ds.class_to_idx != expected_map:
        # Remap ImageFolder indices deterministically to match cfg["classes"]
        old_to_new = {old_idx: expected_map[cls_name] for cls_name, old_idx in train_ds.class_to_idx.items()}
        for ds in (train_ds, val_ds):
            ds.samples = [(p, old_to_new[t]) for p, t in ds.samples]
            ds.targets = [t for _, t in ds.samples]
            ds.class_to_idx = expected_map
            ds.classes = classes

    train_loader = DataLoader(train_ds, batch_size=int(cfg["batch_size"]), shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=int(cfg["batch_size"]), shuffle=False, num_workers=0)

    class_weights = compute_class_weights(train_ds, classes, device)
    criterion = nn.CrossEntropyLoss(weight=class_weights)

    model = build_model(len(classes), pretrained=True).to(device)
    ckpt_dir = Path(cfg["checkpoint_dir"])
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    best_path = ckpt_dir / "best_mobilenetv2.pt"

    best_val_loss = float("inf")
    patience = int(cfg["patience"])
    no_improve = 0
    history = []

    # Stage 1: Freeze backbone, train classifier head only
    for param in model.features.parameters():
        param.requires_grad = False
    optimizer = torch.optim.AdamW(model.classifier.parameters(), lr=float(cfg["head_lr"]), weight_decay=float(cfg["weight_decay"]))

    print("=== Stage 1: Training classifier head ===")
    for epoch in range(1, int(cfg["head_epochs"]) + 1):
        tr_loss, tr_acc = run_epoch(model, train_loader, criterion, optimizer, device, train=True)
        va_loss, va_acc = run_epoch(model, val_loader, criterion, optimizer, device, train=False)
        history.append({"stage": 1, "epoch": epoch, "train_loss": tr_loss, "train_acc": tr_acc, "val_loss": va_loss, "val_acc": va_acc})
        print(f"Stage1 Epoch {epoch}: tr_loss={tr_loss:.4f} tr_acc={tr_acc:.3f} | val_loss={va_loss:.4f} val_acc={va_acc:.3f}")
        if va_loss < best_val_loss:
            best_val_loss = va_loss
            no_improve = 0
            torch.save({"model_state": model.state_dict(), "classes": classes, "config": cfg}, best_path)

    # Stage 2: Unfreeze last 4 inverted residual blocks + conv head, low LR fine-tune
    for param in model.features[-4:].parameters():
        param.requires_grad = True
    optimizer = torch.optim.AdamW(
        [
            {"params": model.features[-4:].parameters(), "lr": float(cfg["finetune_lr"])},
            {"params": model.classifier.parameters(), "lr": float(cfg["finetune_lr"]) * 3},
        ],
        weight_decay=float(cfg["weight_decay"]),
    )

    print("=== Stage 2: Fine-tuning last MobileNetV2 blocks ===")
    for epoch in range(1, int(cfg["finetune_epochs"]) + 1):
        tr_loss, tr_acc = run_epoch(model, train_loader, criterion, optimizer, device, train=True)
        va_loss, va_acc = run_epoch(model, val_loader, criterion, optimizer, device, train=False)
        history.append({"stage": 2, "epoch": epoch, "train_loss": tr_loss, "train_acc": tr_acc, "val_loss": va_loss, "val_acc": va_acc})
        print(f"Stage2 Epoch {epoch}: tr_loss={tr_loss:.4f} tr_acc={tr_acc:.3f} | val_loss={va_loss:.4f} val_acc={va_acc:.3f}")
        if va_loss < best_val_loss:
            best_val_loss = va_loss
            no_improve = 0
            torch.save({"model_state": model.state_dict(), "classes": classes, "config": cfg}, best_path)
        else:
            no_improve += 1
            if no_improve >= patience:
                print(f"Early stopping triggered after {epoch} fine-tune epochs.")
                break

    with open(ckpt_dir / "history.json", "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)
    print(f"Best checkpoint saved to {best_path} (best val_loss={best_val_loss:.4f})")


if __name__ == "__main__":
    main()
