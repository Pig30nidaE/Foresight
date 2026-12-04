"""Support-only Maia4All embedding adaptation; diagnostic model remains frozen."""
from __future__ import annotations

import copy
import time

import chess
import torch
from torch import nn

from ..learning_contract import validate_rows
from .pretrained import _encode, _represent


def _policy_batch(model, rows):
    utils = model["utils"]
    boards, ratings, _ = _encode(rows, utils, model["device"])
    vocabulary = {move: index for index, move in enumerate(utils.get_all_possible_moves())}
    masks, targets = [], []
    for row in rows:
        board = chess.Board(row["before_fen"])
        move = chess.Move.from_uci(row["actual_uci"])
        if move not in board.legal_moves:
            raise ValueError("Support move is not legal in the pre-decision position")
        if board.turn == chess.BLACK:
            board = board.mirror()
            move = chess.Move(chess.square_mirror(move.from_square), chess.square_mirror(move.to_square), promotion=move.promotion)
        masks.append(utils.legal_move_mask(board, vocabulary))
        targets.append(vocabulary[move.uci()])
    return boards, ratings, torch.stack(masks).to(model["device"]), torch.tensor(targets, device=model["device"])


def _imitation_loss(backbone, embedding, boards, masks, targets):
    expanded = embedding.expand(len(boards), -1)
    logits = backbone.fc_1(_represent(backbone, boards, expanded, expanded))
    return nn.functional.cross_entropy(logits.masked_fill(~masks, float("-inf")), targets)


def _optimize_embedding(backbone, initial, boards, masks, targets, *, updates, batch_size, lr, seed):
    embedding = nn.Parameter(initial.detach().clone())
    optimizer = torch.optim.Adam([embedding], lr=lr)
    generator = torch.Generator(device="cpu").manual_seed(seed)
    losses = []
    for _ in range(updates):
        idx = torch.randperm(len(targets), generator=generator)[:batch_size].to(targets.device)
        loss = _imitation_loss(backbone, embedding, boards[idx], masks[idx], targets[idx])
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        losses.append(float(loss.detach().cpu()))
    return embedding.detach(), losses


def adapt_neural(model, support_rows, config):
    if model["candidate_id"] != "B5":
        raise ValueError("Only B5 supports embedding adaptation")
    validate_rows(support_rows)
    if not support_rows or any(row["partition"] not in {"calibration_support", "development_support"} for row in support_rows):
        raise ValueError("Adaptation requires nonempty allowed support rows")
    if len({row["actor"].casefold() for row in support_rows}) != 1:
        raise ValueError("Personal adaptation requires exactly one actor")
    cfg = config.get("neural", config)
    start = time.perf_counter()
    boards, ratings, masks, targets = _policy_batch(model, support_rows)
    initial = model["strength_table"][ratings[0]].unsqueeze(0)
    with torch.no_grad():
        initial_loss = float(_imitation_loss(model["backbone"], initial, boards, masks, targets).cpu())
    updates, batch = int(cfg.get("embedding_updates", 8)), int(cfg.get("batch_size", 16))
    lr = float(cfg.get("learning_rate", .001))
    embedding, losses = _optimize_embedding(model["backbone"], initial, boards, masks, targets,
                                             updates=updates, batch_size=batch, lr=lr, seed=model["seed"])
    with torch.no_grad():
        final_loss = float(_imitation_loss(model["backbone"], embedding, boards, masks, targets).cpu())
    adapted = copy.copy(model)
    adapted["embedding"] = embedding
    adapted["adaptation"] = {"actor": support_rows[0]["actor"], "optimizer": "Adam", "learning_rate": lr,
        "batch_size": batch, "updates": updates, "seed": model["seed"], "trainable_parameters": embedding.numel(),
        "backbone_trainable_parameters": 0, "head_trainable_parameters": 0, "loss": "legal_move_cross_entropy",
        "imitation_loss_initial": initial_loss, "imitation_loss_final": final_loss, "loss_curve": losses,
        "elapsed_seconds": time.perf_counter() - start, "purpose": "feasibility, not production convergence; imitation is not diagnosis",
        "failure": None}
    return adapted
