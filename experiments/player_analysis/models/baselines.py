"""Pre-decision risk baselines, offline partial pooling, and safe artifacts."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit

from ..learning_contract import (FEATURE_NAMES, FEATURE_SCHEMA, SITUATION_NAMES,
                                 dataset_identity, row_features, validate_rows)
from .tabular import fit_catboost

ARTIFACT_SCHEMA = "player-analysis-risk-model-v1"


def _settings(config):
    return config.get("models", config)


def _weights(rows):
    w = np.array([1.0 / r["selection_probability"] for r in rows], dtype=float)
    return w * (len(w) / w.sum())


def _training(rows):
    validate_rows(rows)
    if not rows:
        raise ValueError("Cannot fit model: training rows are empty")
    if any(r["partition"] != "train" for r in rows):
        raise ValueError("Global fitting accepts only train rows")
    y = np.array([r["label"] for r in rows], dtype=float)
    if len(np.unique(y)) != 2:
        raise ValueError("Cannot fit model: training labels contain only one class")
    return y


def _situations(rows):
    return np.array([[1.0] + [float(r["features"][s]) for s in SITUATION_NAMES]
                     for r in rows], dtype=float).reshape(-1, 1 + len(SITUATION_NAMES))


def _optimize(x, y, w, offset, precision, start=None):
    def objective(beta):
        z = offset + x @ beta
        value = np.sum(w * (np.logaddexp(0, z) - y * z)) + .5 * np.dot(precision * beta, beta)
        grad = x.T @ (w * (expit(z) - y)) + precision * beta
        return value, grad

    def hessian(beta):
        p = expit(offset + x @ beta)
        return x.T @ ((w * p * (1 - p))[:, None] * x) + np.diag(precision)

    # These convex fits have at most 19 coefficients; use their exact curvature
    # instead of a quasi-Newton line search near numerically flat MAP optima.
    result = minimize(objective, np.zeros(x.shape[1]) if start is None else start,
                      jac=True, hess=hessian, method="trust-exact",
                      options={"maxiter": 200, "gtol": 1e-6})
    if not result.success:
        raise RuntimeError(f"trust-exact optimization failed: {result.message}")
    return result, hessian(result.x)


def _logistic(rows, y, weights, settings):
    x = np.asarray(row_features(rows), dtype=float)
    mean = np.average(x, axis=0, weights=weights)
    scale = np.sqrt(np.average((x - mean) ** 2, axis=0, weights=weights))
    scale[scale == 0] = 1.0
    design = np.column_stack((np.ones(len(x)), (x - mean) / scale))
    strength = float(settings.get("logistic_l2", 10.0))
    if strength <= 0:
        raise ValueError("logistic_l2 must be positive")
    result, _ = _optimize(design, y, weights, np.zeros(len(y)),
                          np.array([0.0] + [strength] * len(FEATURE_NAMES)))
    return {"mean": mean.tolist(), "scale": scale.tolist(), "coefficients": result.x.tolist(),
            "optimizer": "scipy trust-exact", "gradient_tolerance": 1e-6, "converged": bool(result.success),
            "iterations": int(result.nit), "objective": float(result.fun), "l2": strength}


def _raw_logit(model, rows):
    if not rows:
        return np.empty(0)
    kind = model["kind"]
    if kind == "B0":
        params = model["parameters"]
        return np.full(len(rows), params["global_logit"]) + _situations(rows)[:, 1:] @ np.array(params["situation_logit_offsets"])
    x = np.asarray(row_features(rows), dtype=float)
    if kind in ("B1", "B2"):
        params = model["parameters"]
        return params["coefficients"][0] + ((x - params["mean"]) / params["scale"]) @ np.asarray(params["coefficients"][1:])
    if kind == "B3":
        return np.asarray(model["_catboost"].predict(x, prediction_type="RawFormulaVal"), dtype=float).reshape(-1)
    raise ValueError(f"Unknown model kind: {kind}")


def _prior(model, rows, y, weights, settings):
    """Laplace empirical Bayes: estimate diagonal variances across train users only."""
    floor = float(settings.get("personal_prior_variance_floor", .05))
    if floor <= 0:
        raise ValueError("personal_prior_variance_floor must be positive")
    actors = sorted({r["actor"] for r in rows})
    if len(actors) < 2:
        raise ValueError("Personal prior estimation needs at least two train users")
    design = _situations(rows)
    base = _raw_logit(model, rows)
    variance = np.full(design.shape[1], max(1.0, floor))
    groups = [np.array([r["actor"] == actor for r in rows]) for actor in actors]
    converged = False
    for iteration in range(100):
        moments = []
        for mask in groups:
            result, hessian = _optimize(design[mask], y[mask], weights[mask], base[mask], 1 / variance)
            moments.append(result.x ** 2 + np.diag(np.linalg.inv(hessian)))
        updated = np.maximum(np.mean(moments, axis=0), floor)
        if np.max(np.abs(updated - variance)) < 1e-5:
            converged = True
            variance = updated
            break
        variance = updated
    return {"variances": variance.tolist(), "names": ["intercept", *SITUATION_NAMES],
            "method": "diagonal Laplace empirical Bayes posterior second moments",
            "optimizer": "scipy trust-exact", "gradient_tolerance": 1e-6, "converged": converged,
            "iterations": iteration + 1, "training_users": len(actors),
            "training_rows": len(rows), "variance_floor": floor}


def fit_models(train_rows: list[dict], config: dict, seed: int) -> dict[str, object]:
    y = _training(train_rows)
    weights = _weights(train_rows)
    settings = _settings(config)
    selected = config.get("candidate", settings.get("candidate"))
    names = [selected] if selected else ["B0", "B1", "B2", "B3"]
    if any(name not in ("B0", "B1", "B2", "B3") for name in names):
        raise ValueError(f"Unknown candidate: {selected}")
    models = {}
    for name in names:
        model = {"kind": name, "candidate": name, "feature_schema": FEATURE_SCHEMA,
                 "feature_order": list(FEATURE_NAMES), "dataset_id": dataset_identity(train_rows),
                 "metadata": {"seed": int(seed), "training_rows": len(train_rows),
                              "training_users": len({r["actor"] for r in train_rows}),
                              "positive_rows": int(y.sum()), "weighting": "inverse-selection-probability-normalized-to-row-count"}}
        if name == "B0":
            global_p = (float(weights @ y) + 1) / (weights.sum() + 2)
            indicators = _situations(train_rows)[:, 1:]
            offsets = []
            for i in range(indicators.shape[1]):
                w = weights * indicators[:, i]
                p = (float(w @ y) + 1) / (w.sum() + 2)
                offsets.append(float(logit(p) - logit(global_p)) if w.sum() else 0.0)
            model["parameters"] = {"global_probability": global_p, "global_logit": float(logit(global_p)),
                                   "situation_logit_offsets": offsets, "situation_names": list(SITUATION_NAMES),
                                   "beta_prior": [1, 1]}
        elif name in ("B1", "B2"):
            model["parameters"] = _logistic(train_rows, y, weights, settings)
        else:
            model["_catboost"] = fit_catboost(np.asarray(row_features(train_rows)), y, weights, settings, seed)
            model["parameters"] = {"iterations": int(settings.get("catboost_iterations", 100)),
                                   "depth": int(settings.get("catboost_depth", 4)),
                                   "learning_rate": float(settings.get("learning_rate", .05)),
                                   "optimizer": "CatBoost Logloss", "converged": None}
        model["metadata"]["fit_status"] = "converged"
        model["metadata"]["fit_status_reason"] = None
        if name in ("B2", "B3"):
            model["personal_prior"] = _prior(model, train_rows, y, weights, settings)
            if not model["personal_prior"]["converged"]:
                model["metadata"]["fit_status"] = "prior_not_converged"
                model["metadata"]["fit_status_reason"] = "Empirical Bayes variance iteration reached its limit"
        models[name] = model
    return models


def personalize_model(model, support_rows, config):
    if model["kind"] not in ("B2", "B3"):
        raise ValueError("Personalization is supported only for B2 and B3")
    validate_rows(support_rows)
    if any(r["partition"] not in ("calibration_support", "development_support") for r in support_rows):
        raise ValueError("Personalization accepts only calibration or development support rows")
    actors = {r["actor"] for r in support_rows}
    if len(actors) > 1:
        raise ValueError("Personalization requires support from one user")
    result = dict(model)
    result["candidate"] = model["kind"] + "-personalized"
    variances = np.asarray(model["personal_prior"]["variances"])
    if support_rows:
        x = _situations(support_rows)
        y = np.asarray([r["label"] for r in support_rows], dtype=float)
        opt, hessian = _optimize(x, y, _weights(support_rows), _raw_logit(model, support_rows), 1 / variances)
        offsets = opt.x
        errors = np.sqrt(np.maximum(np.diag(np.linalg.inv(hessian)), 0))
        details = {"converged": bool(opt.success), "iterations": int(opt.nit), "objective": float(opt.fun)}
    else:
        offsets = np.zeros(len(variances))
        errors = np.sqrt(variances)
        details = {"converged": True, "iterations": 0, "objective": 0.0}
    result["personalization"] = {"actor": next(iter(actors), None), "support_rows": len(support_rows),
                                 "offsets": offsets.tolist(), "approximate_hessian_standard_errors": errors.tolist(),
                                 "interval_status": "approximate diagnostic; not calibrated",
                                 "optimizer": "scipy trust-exact", "gradient_tolerance": 1e-6, **details}
    return result


def predict_model(model, rows) -> list[float]:
    validate_rows(rows)
    personal = model.get("personalization")
    if personal and personal["actor"] is not None and any(r["actor"] != personal["actor"] for r in rows):
        raise ValueError("Personalized model cannot predict for another user")
    logits = _raw_logit(model, rows)
    if personal and rows:
        logits += _situations(rows) @ np.asarray(personal["offsets"])
    return expit(logits).tolist()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def save_model(model, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {key: value for key, value in model.items() if key != "_catboost"}
    native = None
    if model["kind"] == "B3":
        native_path = path.with_suffix(path.suffix + ".cbm")
        model["_catboost"].save_model(str(native_path), format="cbm")
        native = {"file": native_path.name, "sha256": _sha(native_path.read_bytes())}
    manifest = {"artifact_schema": ARTIFACT_SCHEMA, "feature_schema": FEATURE_SCHEMA,
                "feature_order": list(FEATURE_NAMES), "dataset_id": model["dataset_id"],
                "model": payload, "native": native}
    manifest["sha256"] = _sha(_canonical(manifest))
    path.write_bytes(_canonical(manifest) + b"\n")


def load_model(path) -> object:
    path = Path(path)
    manifest = json.loads(path.read_text())
    checksum = manifest.pop("sha256", None)
    if checksum != _sha(_canonical(manifest)):
        raise ValueError("Model manifest checksum mismatch")
    if (manifest.get("artifact_schema") != ARTIFACT_SCHEMA or manifest.get("feature_schema") != FEATURE_SCHEMA
            or manifest.get("feature_order") != list(FEATURE_NAMES)):
        raise ValueError("Model artifact schema or feature order mismatch")
    model = manifest["model"]
    if (model.get("feature_schema") != FEATURE_SCHEMA or model.get("feature_order") != list(FEATURE_NAMES)
            or model.get("dataset_id") != manifest.get("dataset_id") or not model.get("dataset_id")
            or model.get("kind") not in ("B0", "B1", "B2", "B3")):
        raise ValueError("Model type, dataset, or feature schema mismatch")
    native = manifest.get("native")
    if model["kind"] == "B3":
        if not isinstance(native, dict) or native.get("file") != path.name + ".cbm":
            raise ValueError("Invalid CatBoost artifact manifest")
        native_path = path.parent / native["file"]
        if _sha(native_path.read_bytes()) != native.get("sha256"):
            raise ValueError("CatBoost artifact checksum mismatch")
        from catboost import CatBoostClassifier
        cat = CatBoostClassifier()
        cat.load_model(str(native_path), format="cbm")
        if cat.feature_names_ != list(FEATURE_NAMES):
            raise ValueError("CatBoost feature count mismatch")
        model["_catboost"] = cat
    elif native is not None:
        raise ValueError("Unexpected native artifact for model type")
    return model
