"""Isolated, history-aware engine labels for the pilot, not a validated reference."""
from __future__ import annotations

from dataclasses import asdict, replace
import hashlib
import json
import math
from pathlib import Path

import chess
import chess.engine

from .contracts import Assessment, DecisionRecord, GameRevision, stable_hash, write_json

EVALUATOR_VERSION = "engine-evaluator-v2"
EVALUATOR_SOURCE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _validate_cache(cached, key, policy, actual_uci, board):
    """Reject corrupt or incompatible labels rather than treating them as measured."""
    try:
        if (not isinstance(cached, dict) or cached["cache_key"] != key
                or cached["policy_id"] != policy["policy_id"]
                or cached["status"] not in ("ok", "unstable")
                or not isinstance(cached["issues"], list)
                or not all(isinstance(issue, str) for issue in cached["issues"])):
            raise ValueError("identity or status mismatch")
        for name in ("best", "actual"):
            result = cached[name]
            cp, mate = result["cp"], result["mate"]
            if ((cp is None) == (mate is None)
                    or (cp is not None and type(cp) is not int)
                    or (mate is not None and type(mate) is not int)):
                raise ValueError("invalid score")
            pv = result["pv"]
            if (not isinstance(pv, list) or not pv or pv[0] != result["uci"]
                    or chess.Move.from_uci(pv[0]) not in board.legal_moves
                    or not all(isinstance(move, str) for move in pv)):
                raise ValueError("invalid principal variation")
            wdl = result["wdl"]
            wins, draws, losses = (wdl[k] for k in ("wins", "draws", "losses"))
            if (any(type(n) is not int or n < 0 for n in (wins, draws, losses))
                    or wins + draws + losses != 1000):
                raise ValueError("invalid WDL")
            expected = result["expected_score"]
            if (type(expected) not in (int, float) or not math.isfinite(expected)
                    or not math.isclose(expected, (wins + draws / 2) / 1000, abs_tol=1e-12)):
                raise ValueError("invalid expected score")
        if cached["actual"]["uci"] != actual_uci:
            raise ValueError("actual move mismatch")
        delta = cached["best"]["expected_score"] - cached["actual"]["expected_score"]
        best_cp, actual_cp = cached["best"]["cp"], cached["actual"]["cp"]
        cp_loss = best_cp - actual_cp if best_cp is not None and actual_cp is not None else None
        def score(result):
            return chess.engine.Mate(result["mate"]) if result["mate"] is not None else chess.engine.Cp(result["cp"])
        unstable = delta < -1e-12 or score(cached["actual"]) > score(cached["best"])
        if (cached["status"] == "unstable") != unstable:
            raise ValueError("score stability mismatch")
        if cached["status"] == "ok":
            loss = cached["expected_score_loss"]
            if (type(loss) not in (int, float) or not math.isfinite(loss) or loss < 0
                    or not math.isclose(loss, delta, abs_tol=1e-12)
                    or cached["cp_loss"] != cp_loss
                    or type(cached["mistake"]) is not bool
                    or cached["mistake"] != (loss >= policy["mistake_threshold"])):
                raise ValueError("invalid loss or mistake")
        elif any(cached[k] is not None for k in ("expected_score_loss", "cp_loss", "mistake")):
            raise ValueError("unstable label has loss or mistake")
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"invalid cached assessment: {exc}") from exc



class EngineEvaluator:
    def __init__(self, engine_path: str, policy: dict, cache_dir: Path | None = None):
        self.engine_path = engine_path
        self.policy = dict(policy)
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self.engine = None
        self.startup_error = None
        self.metadata = {"policy": self.policy, "engine_path": str(engine_path),
                         "reference_status": "pilot-budget-not-a-validated-gold-standard",
                         "wdl_conversion": "python-chess sf16.1 model; not native engine WDL",
                         "python_chess_version": chess.__version__,
                         "evaluator_version": EVALUATOR_VERSION,
                         "evaluator_source_sha256": EVALUATOR_SOURCE_SHA256,
                         "cache_hits": 0, "cache_misses": 0}

    def __enter__(self):
        try:
            digest = hashlib.sha256()
            with open(self.engine_path, "rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            self.metadata["binary_sha256"] = digest.hexdigest()
            self.engine = chess.engine.SimpleEngine.popen_uci(self.engine_path)
            self.engine.configure({"Threads": self.policy["threads"], "Hash": self.policy["hash_mb"]})
            self.metadata["engine_id"] = dict(self.engine.id)
            self.metadata["engine_options"] = {
                name: {"type": option.type, "default": option.default, "min": option.min,
                       "max": option.max, "var": option.var}
                for name, option in self.engine.options.items()
            }
            self.metadata["nnue_networks"] = {
                name: option.default for name, option in self.engine.options.items()
                if "evalfile" in name.casefold() or "network" in name.casefold()
            }
            self.metadata["nnue_note"] = "Network option defaults are identifiers; embedded networks may be compiled into the binary."
        except (OSError, chess.engine.EngineError, KeyError) as exc:
            self.startup_error = f"{type(exc).__name__}: {exc}"
            self.metadata["startup_error"] = self.startup_error
            if self.engine is not None:
                self.engine.close()
                self.engine = None
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.engine is not None:
            try:
                self.engine.quit()
            except (OSError, chess.engine.EngineError):
                self.engine.close()
            self.engine = None

    def assess(self, game: GameRevision, decision: DecisionRecord,
               selection_probability: float = 1.0) -> Assessment:
        if not math.isfinite(selection_probability) or not 0 < selection_probability <= 1:
            raise ValueError("selection_probability must be finite and in (0, 1]")
        key = stable_hash({"initial_fen": game.initial_fen, "history": list(game.moves[:decision.ply - 1]),
                           "actual": decision.actual_uci, "policy": self.policy,
                           "binary_sha256": self.metadata.get("binary_sha256"),
                           "conversion": "python-chess-wdl", "chess_version": chess.__version__,
                           "evaluator_version": EVALUATOR_VERSION, "evaluator_source_sha256": EVALUATOR_SOURCE_SHA256})
        base = dict(revision_id=decision.revision_id, ply=decision.ply, actor=decision.actor,
                    policy_id=self.policy["policy_id"], selection_probability=selection_probability,
                    cache_key=key)
        if self.startup_error or self.engine is None:
            return Assessment(**base, status="error", issues=(self.startup_error or "engine not started",))
        try:
            if decision.revision_id != game.revision_id or not 1 <= decision.ply <= len(game.moves):
                raise ValueError("decision does not identify a move in this revision")
            board = chess.Board(game.initial_fen)
            for uci in game.moves[:decision.ply - 1]:
                board.push_uci(uci)
            if board.fen(en_passant="fen") != decision.before_fen or game.moves[decision.ply - 1] != decision.actual_uci:
                raise ValueError("decision does not match reconstructed history")
            if decision.color.casefold() != ("white" if board.turn else "black"):
                raise ValueError("decision color does not match side to move")
            move = chess.Move.from_uci(decision.actual_uci)
            if move not in board.legal_moves:
                raise ValueError("actual move is not legal")
            cache_file = self.cache_dir / (key + ".json") if self.cache_dir is not None else None
            if cache_file is not None and cache_file.exists():
                with cache_file.open() as stream:
                    cached = json.load(stream)
                _validate_cache(cached, key, self.policy, decision.actual_uci, board)
                result = replace(Assessment(**cached), revision_id=decision.revision_id, ply=decision.ply,
                                 actor=decision.actor, selection_probability=selection_probability,
                                 issues=tuple(cached["issues"]))
                self.metadata["cache_hits"] += 1
                return result
            # A fresh UCI game and cleared transposition table isolate each search.
            def search(root_moves=None):
                self.engine.configure({"Clear Hash": None})
                info = self.engine.analyse(board, chess.engine.Limit(nodes=self.policy["nodes"]),
                                           multipv=self.policy["multipv"] if root_moves is None else 1,
                                           root_moves=root_moves, game=object())
                info = info[0] if isinstance(info, list) and info else info
                if not isinstance(info, dict) or not info.get("pv") or "score" not in info:
                    raise ValueError("incomplete engine score or principal variation")
                if info["pv"][0] not in board.legal_moves:
                    raise ValueError("engine returned an illegal root move")
                if root_moves is not None and info["pv"][0] != move:
                    raise ValueError("forced search returned a different root move")
                score = info["score"].pov(board.turn)
                wdl = score.wdl(model=self.policy["wdl_model"], ply=board.ply())
                return {"uci": info["pv"][0].uci(), "cp": score.score(), "mate": score.mate(),
                        "wdl": {"wins": wdl.wins, "draws": wdl.draws, "losses": wdl.losses},
                        "expected_score": wdl.expectation(), "pv": [m.uci() for m in info["pv"]]}
            self.metadata["cache_misses"] += 1
            best = search()
            actual = best if best["uci"] == decision.actual_uci else search([move])
            delta = best["expected_score"] - actual["expected_score"]
            best_score = chess.engine.Mate(best["mate"]) if best["mate"] is not None else chess.engine.Cp(best["cp"])
            actual_score = chess.engine.Mate(actual["mate"]) if actual["mate"] is not None else chess.engine.Cp(actual["cp"])
            if delta < -1e-12 or actual_score > best_score:
                result = Assessment(**base, status="unstable", best=best, actual=actual,
                                    issues=("forced actual scored above unrestricted best",))
            else:
                cp_loss = (best["cp"] - actual["cp"] if best["cp"] is not None and actual["cp"] is not None else None)
                result = Assessment(**base, status="ok", best=best, actual=actual,
                                    expected_score_loss=delta, cp_loss=cp_loss,
                                    mistake=delta >= self.policy["mistake_threshold"])
            if cache_file is not None:
                write_json(cache_file, asdict(result))
            return result
        except (ValueError, KeyError, TypeError, OSError, chess.engine.EngineError) as exc:
            return Assessment(**base, status="error", issues=(f"{type(exc).__name__}: {exc}",))
