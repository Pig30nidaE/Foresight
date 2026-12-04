"""Maia2 diagnostic experiments. Upstream code and checkpoints stay in private assets."""
from __future__ import annotations

import copy
import hashlib
import importlib
import json
import subprocess
import sys
import urllib.request
from collections import OrderedDict
from pathlib import Path

import chess
import torch
from torch import nn

from ..learning_contract import FEATURE_NAMES, FEATURE_SCHEMA, row_features, validate_rows

COMMIT = "c20dd04125068394ca03f44b4132ddbe7837a5e3"
REPOSITORY = "https://github.com/CSSLab/maia4all"
WEIGHTS = {
    "maia2.pt": "5090d5d0d49dc29787c08d13febbed5b2da81a18c2ddcd8a90070cd3b43c44b2",
    "enrichment.pt": "3e9e18fb942d13fe9a85e19504a7cfe36eb00bcae3ba8578239c1c9894ddf9a8",
    "enrichment_parent.pt": "62250bc9e5bfcc225c6d36ca79f9eb3cf1d0cf73e962327f735a3123ec278d9f",
}
SOURCE_HASHES = {
    "src/maia4all/__init__.py": "86d6ec53a85319e5a333e72ae6f4e4e2fdb2f75b65630ecd0762eac49bdd2d6c",
    "src/maia4all/model.py": "c653055515f41e40e9b11119a5852dd9e58bb8a12f0429781e8a7fc19b9c4a41",
    "src/maia4all/chess_utils.py": "204e091ba28c0bc5e696c1cc62123af75fc69312041c461ffbaf64f9d87f4f98",
    "src/maia4all/checkpoints.py": "5e025883466b8a17427668986fd6c57f232fb10e1c105acf7784299aeac271ed",
    "src/maia4all/personalization.py": "904a5ea8285d196dd565655da8136ed2564760a83f1ac0fdfdc990a6f6319a73",
    "LICENSE": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
}


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prepare_assets(path: Path) -> dict:
    """Fetch and verify the pinned upstream implementation and public checkpoints."""
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=True)
    source = path / "source"
    if not source.exists():
        subprocess.run(["git", "clone", REPOSITORY, str(source)], check=True)
        subprocess.run(["git", "-C", str(source), "checkout", "--detach", COMMIT], check=True)
    for name, digest in SOURCE_HASHES.items():
        if _sha(source / name) != digest:
            raise ValueError(f"Upstream source digest mismatch: {name}")
    for name, digest in WEIGHTS.items():
        dest = path / name
        if not dest.exists():
            tmp = dest.with_suffix(".download")
            try:
                url = f"https://huggingface.co/datasets/lilvjosephtang/maia4all/resolve/main/checkpoints/{name}"
                with urllib.request.urlopen(url) as response, tmp.open("wb") as out:
                    while chunk := response.read(1024 * 1024):
                        out.write(chunk)
                if _sha(tmp) != digest:
                    raise ValueError(f"Checkpoint digest mismatch: {name}")
                tmp.replace(dest)
            finally:
                tmp.unlink(missing_ok=True)
        if _sha(dest) != digest:
            raise ValueError(f"Checkpoint digest mismatch: {name}")
    manifest = {"asset_dir": str(path), "source_repository": REPOSITORY, "source_commit": COMMIT,
                "source_sha256": SOURCE_HASHES.copy(), "weights_repository": "https://huggingface.co/datasets/lilvjosephtang/maia4all",
                "weights_sha256": WEIGHTS.copy(), "code_license": "GPL-3.0",
                "weights_license": "GPL-3.0 (dataset card; independently recorded)",
                "original_checkpoint": "maia2.pt", "enriched_checkpoint": "enrichment.pt",
                "parent_checkpoint": "enrichment_parent.pt is an enrichment parent, not the original Maia2",
                "pretraining_overlap": "not excluded", "failure": None}
    (path / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def _upstream(assets: dict):
    root = Path(assets["asset_dir"]).resolve()
    for name, digest in SOURCE_HASHES.items():
        if _sha(root / "source" / name) != digest:
            raise ValueError(f"Upstream source digest mismatch: {name}")
    source = str(root / "source" / "src")
    loaded = sys.modules.get("maia4all")
    if loaded is not None and not Path(loaded.__file__).resolve().is_relative_to(Path(source)):
        raise RuntimeError("A different maia4all package is already imported")
    if source not in sys.path:
        sys.path.insert(0, source)
    return importlib.import_module("maia4all.checkpoints"), importlib.import_module("maia4all.chess_utils")


def _load_backbone(assets: dict, name: str, device: str):
    checkpoint, utils = _upstream(assets)
    path = Path(assets["asset_dir"]) / name
    if _sha(path) != WEIGHTS[name]:
        raise ValueError(f"Checkpoint digest mismatch: {name}")
    # Upstream loaders use torch.load(weights_only=True), including for parent format.
    backbone = checkpoint.load_enrichment(path, device).backbone if name == "enrichment.pt" else checkpoint.load_maia2(path, device)
    backbone.eval().requires_grad_(False)
    return backbone, utils


def _represent(backbone, boards, active, opponent):
    n = boards.size(0)
    tokens = backbone.chess_cnn(boards).view(n, -1, 64)
    tokens = backbone.dropout(backbone.to_patch_embedding(tokens) + backbone.pos_embedding)
    return backbone.last_ln(backbone.transformer(tokens, torch.cat((active, opponent), dim=1)).mean(dim=1))


def _encode(rows, utils, device):
    boards, active, opponent = [], [], []
    for row in rows:
        board = chess.Board(row["before_fen"])
        if board.turn == chess.BLACK:
            board = board.mirror()
        boards.append(utils.board_to_tensor(board))
        features = row["features"]
        active.append(utils.map_to_category(int(features["actor_rating"]) if not features["actor_rating_missing"] else 1500))
        opponent.append(utils.map_to_category(int(features["opponent_rating"]) if not features["opponent_rating_missing"] else 1500))
    return (torch.stack(boards).to(device), torch.tensor(active, device=device), torch.tensor(opponent, device=device))


class ResidualAdapter(nn.Module):
    def __init__(self, dim: int, rank: int):
        super().__init__()
        self.down = nn.Linear(dim, rank, bias=False)
        self.up = nn.Linear(rank, dim, bias=False)
        nn.init.zeros_(self.up.weight)

    def forward(self, x):
        return x + self.up(torch.relu(self.down(x)))


def _freeze(module):
    module.eval().requires_grad_(False)
    return module


def _train_head(head, adapter, representations, numeric, labels, *, updates, batch_size, lr, seed, weights=None):
    params = list(head.parameters()) + (list(adapter.parameters()) if adapter is not None else [])
    optimizer = torch.optim.Adam(params, lr=lr)
    generator = torch.Generator(device="cpu").manual_seed(seed)
    losses = []
    if weights is None:
        weights = torch.ones_like(labels)
    for _ in range(updates):
        idx = torch.randperm(len(labels), generator=generator)[:batch_size].to(labels.device)
        x = representations[idx]
        if adapter is not None:
            x = adapter(x)
        logits = head(torch.cat((x, numeric[idx]), dim=1)).squeeze(1)
        loss = (nn.functional.binary_cross_entropy_with_logits(logits, labels[idx], reduction="none") * weights[idx]).mean()
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        losses.append(float(loss.detach().cpu()))
    return losses

class NeuralModel(dict):
    @property
    def metadata(self):
        return {"candidate_id": self["candidate_id"], "training": self["training"],
                "adaptation": self.get("adaptation"), "assets": self["assets"]}


# Frozen pre-decision representations only; never cache labels or trainable outputs.
_REPRESENTATION_CACHE = OrderedDict()
_CACHE_LIMIT = 8192



def _represent_rows(model, rows):
    backbone, utils = model["backbone"], model["utils"]
    embedding = model.get("embedding")
    embedding_hash = hashlib.sha256(embedding.detach().cpu().numpy().tobytes()).hexdigest() if embedding is not None else None
    checkpoint = WEIGHTS["enrichment.pt" if model["candidate_id"] == "B5" else "maia2.pt"]
    keys = [(checkpoint, model["candidate_id"] == "B5", embedding_hash, row["before_fen"],
             *(row["features"][name] for name in ("actor_rating", "opponent_rating", "actor_rating_missing", "opponent_rating_missing")))
            for row in rows]
    cached = {key: _REPRESENTATION_CACHE[key] for key in keys if key in _REPRESENTATION_CACHE}
    missing = {}
    for key, row in zip(keys, rows):
        if key not in cached:
            missing[key] = row
    pending = list(missing.items())
    computed = {}
    with torch.no_grad():
        for start in range(0, len(pending), model["batch_size"]):
            batch = pending[start:start + model["batch_size"]]
            boards, a, o = _encode([row for _, row in batch], utils, model["device"])
            if model["candidate_id"] == "B5":
                personal = model["strength_table"].index_select(0, a) if embedding is None else embedding.expand(len(batch), -1)
                active, opponent = personal, personal
            else:
                active, opponent = backbone.elo_embedding(a), backbone.elo_embedding(o)
            reps = _represent(backbone, boards, active, opponent).cpu()
            for (key, _), rep in zip(batch, reps):
                computed[key] = rep
                _REPRESENTATION_CACHE[key] = rep
                _REPRESENTATION_CACHE.move_to_end(key)
                if len(_REPRESENTATION_CACHE) > _CACHE_LIMIT:
                    _REPRESENTATION_CACHE.popitem(last=False)
    return torch.stack([computed[key] if key in computed else cached[key] for key in keys]).to(model["device"])


def fit_neural(candidate_id, train_rows, assets, config, seed):
    if candidate_id not in {"B4", "B5", "B6"}:
        raise ValueError("Unknown neural candidate")
    validate_rows(train_rows)
    if not train_rows or any(row["partition"] != "train" for row in train_rows):
        raise ValueError("Neural fitting requires nonempty train rows only")
    if len({row["label"] for row in train_rows}) != 2:
        raise ValueError("Neural training requires both error-label classes")
    if any(row["actor"].casefold() == "any_hogs" for row in train_rows):
        raise ValueError("Reserved user cannot train common models")
    cfg = config.get("neural", config)
    device = str(cfg.get("device", "cpu"))
    torch.set_num_threads(int(cfg.get("threads", 2)))
    torch.manual_seed(seed)
    backbone, utils = _load_backbone(assets, "enrichment.pt" if candidate_id == "B5" else "maia2.pt", device)
    model = NeuralModel(candidate_id=candidate_id, backbone=backbone, utils=utils, assets=copy.deepcopy(assets),
                        device=device, batch_size=int(cfg.get("batch_size", 16)), seed=seed, embedding=None)
    if candidate_id == "B5":
        original, _ = _load_backbone(assets, "maia2.pt", device)
        model["strength_table"] = original.elo_embedding.weight.detach().clone()
        del original
    reps = _represent_rows(model, train_rows).detach()
    x = torch.tensor(row_features(train_rows), dtype=torch.float32, device=device)
    weights = torch.tensor([1.0 / row["selection_probability"] for row in train_rows], dtype=torch.float32, device=device)
    weights = weights / weights.mean()
    mean = (x * weights[:, None]).mean(dim=0)
    scale = (((x - mean).square() * weights[:, None]).mean(dim=0)).sqrt().clamp_min(1e-6)
    numeric = (x - mean) / scale
    labels = torch.tensor([r["label"] for r in train_rows], dtype=torch.float32, device=device)
    head = nn.Linear(reps.shape[1] + len(FEATURE_NAMES), 1).to(device)
    adapter = ResidualAdapter(reps.shape[1], int(cfg.get("adapter_rank", 8))).to(device) if candidate_id == "B6" else None
    updates = int(cfg.get("adapter_updates", 12)) if adapter is not None else int(cfg.get("head_updates", 100))
    lr, batch = float(cfg.get("learning_rate", .001)), model["batch_size"]
    losses = _train_head(head, adapter, reps, numeric, labels, updates=updates, batch_size=batch, lr=lr, seed=seed, weights=weights)
    _freeze(head)
    if adapter is not None:
        _freeze(adapter)
    model.update(head=head, adapter=adapter, mean=mean, scale=scale, training={"optimizer": "Adam", "learning_rate": lr,
        "batch_size": batch, "updates": updates, "loss_curve": losses, "loss": "inverse-selection-weighted binary_cross_entropy_with_logits",
        "weighting": "inverse selection probability normalized to train row count; uniform minibatch mean",
        "trainable_parameters": sum(p.numel() for p in head.parameters()) + (sum(p.numel() for p in adapter.parameters()) if adapter is not None else 0),
        "backbone_trainable_parameters": 0, "seed": seed, "purpose": "feasibility, not production convergence", "failure": None})
    return model


def predict_neural(model, rows):
    validate_rows(rows)
    if not rows:
        return []
    if model.get("adaptation") and any(row["actor"].casefold() != model["adaptation"]["actor"].casefold() for row in rows):
        raise ValueError("Personalized embedding belongs to a different actor")
    reps = _represent_rows(model, rows)
    with torch.no_grad():
        if model["adapter"] is not None:
            reps = model["adapter"](reps)
        x = torch.tensor(row_features(rows), dtype=torch.float32, device=model["device"])
        logits = model["head"](torch.cat((reps, (x - model["mean"]) / model["scale"]), dim=1))
        return torch.sigmoid(logits).flatten().cpu().tolist()


def save_neural(model, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"candidate_id": model["candidate_id"], "feature_schema": FEATURE_SCHEMA, "feature_names": FEATURE_NAMES,
        "assets": model["assets"], "head": model["head"].state_dict(),
        "adapter": model["adapter"].state_dict() if model["adapter"] is not None else None,
        "embedding": model["embedding"].detach().cpu() if model["embedding"] is not None else None,
        "mean": model["mean"].cpu(), "scale": model["scale"].cpu(), "training": model["training"],
        "adaptation": model.get("adaptation"), "seed": model["seed"]}, path)


def load_neural(path):
    """Restore a saved diagnostic artifact, verifying its schema and pinned assets."""
    state = torch.load(Path(path), map_location="cpu", weights_only=True)
    if not isinstance(state, dict) or state.get("feature_schema") != FEATURE_SCHEMA or tuple(state.get("feature_names", ())) != FEATURE_NAMES:
        raise ValueError("Neural artifact feature schema mismatch")
    candidate = state.get("candidate_id")
    if candidate not in {"B4", "B5", "B6"}:
        raise ValueError("Invalid neural artifact candidate")
    assets = state["assets"]
    if assets.get("source_commit") != COMMIT or assets.get("source_sha256") != SOURCE_HASHES or assets.get("weights_sha256") != WEIGHTS:
        raise ValueError("Neural artifact asset provenance mismatch")
    backbone, utils = _load_backbone(assets, "enrichment.pt" if candidate == "B5" else "maia2.pt", "cpu")
    dim = backbone.cfg.dim_vit
    head = nn.Linear(dim + len(FEATURE_NAMES), 1)
    head.load_state_dict(state["head"], strict=True)
    _freeze(head)
    adapter = None
    if candidate == "B6":
        adapter_state = state["adapter"]
        if not isinstance(adapter_state, dict) or "down.weight" not in adapter_state:
            raise ValueError("Missing adapter state")
        adapter = ResidualAdapter(dim, adapter_state["down.weight"].shape[0])
        adapter.load_state_dict(adapter_state, strict=True)
        _freeze(adapter)
    elif state["adapter"] is not None:
        raise ValueError("Unexpected adapter state")
    mean, scale = state["mean"], state["scale"]
    if mean.shape != (len(FEATURE_NAMES),) or scale.shape != mean.shape or not torch.isfinite(mean).all() or not torch.isfinite(scale).all() or not (scale > 0).all():
        raise ValueError("Invalid feature standardization state")
    embedding = state["embedding"]
    if embedding is not None and (candidate != "B5" or embedding.shape != (1, backbone.cfg.elo_dim)):
        raise ValueError("Invalid personal embedding state")
    model = NeuralModel(candidate_id=candidate, backbone=backbone, utils=utils, assets=assets, device="cpu",
                        batch_size=int(state["training"]["batch_size"]), seed=state["seed"], embedding=embedding,
                        head=head, adapter=adapter, mean=mean, scale=scale, training=state["training"], adaptation=state["adaptation"])
    if candidate == "B5":
        original, _ = _load_backbone(assets, "maia2.pt", "cpu")
        model["strength_table"] = original.elo_embedding.weight.detach().clone()
    return model
