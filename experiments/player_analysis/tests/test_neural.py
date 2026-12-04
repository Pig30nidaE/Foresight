from types import SimpleNamespace

import chess
import torch
from torch import nn

from experiments.player_analysis.models.adaptation import _optimize_embedding, _policy_batch
from experiments.player_analysis.models.pretrained import ResidualAdapter, _freeze, _train_head
from experiments.player_analysis.models import pretrained
from experiments.player_analysis.learning_contract import FEATURE_NAMES


class TinyTransformer(nn.Module):
    def __init__(self):
        super().__init__()
        self.condition = nn.Linear(4, 4, bias=False)

    def forward(self, tokens, conditioning):
        return tokens + self.condition(conditioning).unsqueeze(1)


class TinyBackbone(nn.Module):
    def __init__(self):
        super().__init__()
        self.chess_cnn = nn.Identity()
        self.to_patch_embedding = nn.Linear(64, 4)
        self.pos_embedding = nn.Parameter(torch.zeros(1, 1, 4))
        self.dropout = nn.Identity()
        self.transformer = TinyTransformer()
        self.last_ln = nn.Identity()
        self.fc_1 = nn.Linear(4, 3)


def test_embedding_adaptation_only_updates_personal_vector():
    torch.manual_seed(4)
    backbone = _freeze(TinyBackbone())
    before = {k: v.clone() for k, v in backbone.state_dict().items()}
    initial = torch.zeros(1, 2)
    boards = torch.randn(3, 1, 8, 8)
    masks = torch.tensor([[True, True, False]] * 3)
    targets = torch.tensor([1, 1, 1])
    result, losses = _optimize_embedding(backbone, initial, boards, masks, targets,
        updates=3, batch_size=3, lr=.1, seed=7)
    assert not torch.equal(result, initial)
    assert len(losses) == 3
    assert all(torch.equal(before[k], v) for k, v in backbone.state_dict().items())
    assert all(p.grad is None for p in backbone.parameters())


def test_shared_residual_adapter_and_head_actually_update():
    torch.manual_seed(3)
    adapter = ResidualAdapter(4, 2)
    head = nn.Linear(5, 1)
    before_head = head.weight.detach().clone()
    before_up = adapter.up.weight.detach().clone()
    reps = torch.tensor([[1., 0., 1., 2.], [0., 2., 1., -1.], [1., 3., -1., 1.]])
    numeric = torch.ones(3, 1)
    labels = torch.tensor([0., 1., 0.])
    _train_head(head, adapter, reps, numeric, labels, updates=4, batch_size=3, lr=.05, seed=5)
    assert not torch.equal(before_up, adapter.up.weight)
    assert not torch.equal(before_head, head.weight)
    assert not torch.equal(adapter(reps), reps)


def test_black_support_move_and_legal_mask_are_mirrored():
    board = chess.Board()
    board.push_uci("e2e4")
    mirrored = board.mirror()
    vocabulary = sorted(move.uci() for move in mirrored.legal_moves)

    def mask(position, indices):
        result = torch.zeros(len(indices), dtype=torch.bool)
        for move in position.legal_moves:
            result[indices[move.uci()]] = True
        return result

    utils = SimpleNamespace(board_to_tensor=lambda _: torch.zeros(18, 8, 8),
                            map_to_category=lambda _: 0,
                            get_all_possible_moves=lambda: vocabulary,
                            legal_move_mask=mask)
    row = {"before_fen": board.fen(), "actual_uci": "e7e5",
           "features": {"actor_rating": 1500, "opponent_rating": 1500,
                        "actor_rating_missing": 0, "opponent_rating_missing": 0}}
    _, _, masks, targets = _policy_batch({"utils": utils, "device": "cpu"}, [row])
    assert targets.item() == vocabulary.index("e2e4")
    assert masks[0, targets.item()]


def test_saved_adapter_restores_same_predictions(tmp_path, monkeypatch):
    backbone = TinyBackbone()
    backbone.cfg = SimpleNamespace(dim_vit=4, elo_dim=2)
    monkeypatch.setattr(pretrained, "_load_backbone", lambda *_: (backbone, None))
    monkeypatch.setattr(pretrained, "validate_rows", lambda rows: None)
    monkeypatch.setattr(pretrained, "_represent_rows", lambda model, rows: torch.ones(len(rows), 4))
    assets = {"asset_dir": str(tmp_path), "source_commit": pretrained.COMMIT,
              "source_sha256": pretrained.SOURCE_HASHES, "weights_sha256": pretrained.WEIGHTS}
    model = pretrained.NeuralModel(candidate_id="B6", backbone=backbone, utils=None, assets=assets,
        device="cpu", batch_size=2, seed=7, embedding=None,
        head=nn.Linear(4 + len(FEATURE_NAMES), 1), adapter=ResidualAdapter(4, 2),
        mean=torch.zeros(len(FEATURE_NAMES)), scale=torch.ones(len(FEATURE_NAMES)),
        training={"batch_size": 2})
    with torch.no_grad():
        model["adapter"].up.weight.fill_(.2)
    rows = [{"features": dict.fromkeys(FEATURE_NAMES, 1.)}]
    expected = pretrained.predict_neural(model, rows)
    path = tmp_path / "model.pt"
    pretrained.save_neural(model, path)
    restored = pretrained.load_neural(path)
    assert pretrained.predict_neural(restored, rows) == expected
