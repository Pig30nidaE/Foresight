"""CPU CatBoost risk candidate, kept separate from the statistical models."""
from __future__ import annotations


def fit_catboost(x, y, weights, config, seed):
    from catboost import CatBoostClassifier, Pool
    from ..learning_contract import FEATURE_NAMES

    model = CatBoostClassifier(
        iterations=int(config.get("catboost_iterations", 100)),
        depth=int(config.get("catboost_depth", 4)),
        learning_rate=float(config.get("learning_rate", 0.05)),
        random_seed=seed, thread_count=int(config.get("catboost_threads", 1)),
        verbose=False, allow_writing_files=False, loss_function="Logloss",
    )
    model.fit(Pool(x, y, weight=weights, feature_names=list(FEATURE_NAMES)))
    return model
