"""Модель обнаружения аномалий (Isolation Forest): первичное обучение, дообучение на данных сайта."""
import json
import os
import threading
import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score
from .config import MODELS_DIR
from .features import FEATURES, session_features
from . import synth

MODEL_PATH = os.getenv("MODEL_PATH", str(MODELS_DIR / "model.joblib"))
REPORT_PATH = MODELS_DIR / "report.json"
_lock = threading.Lock()


def _fit(X, contamination=0.1):
    return IsolationForest(n_estimators=150, contamination=contamination, random_state=42).fit(X)


def ensure_model():
    """Если модели ещё нет, обучает её на синтетическом трафике (около секунды)."""
    with _lock:
        if os.path.exists(MODEL_PATH):
            return MODEL_PATH
        sessions, labels = synth.training_set()
        X = np.array([session_features(s)["vector"] for s in sessions])
        y = np.array(labels)
        model = _fit(X, 0.1)
        pred = (model.predict(X) == -1).astype(int)
        report = {
            "trained_on": "synthetic", "sessions": int(len(y)), "bots": int(y.sum()),
            "precision": round(float(precision_score(y, pred)), 3),
            "recall": round(float(recall_score(y, pred)), 3),
            "f1": round(float(f1_score(y, pred)), 3),
            "roc_auc": round(float(roc_auc_score(y, -model.score_samples(X))), 3),
            "features": FEATURES,
        }
        os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
        joblib.dump(model, MODEL_PATH)
        REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return MODEL_PATH


def retrain(vectors, contamination=0.1):
    """Дообучение «без учителя» на реальных сессиях сайта."""
    X = np.array(vectors)
    model = _fit(X, contamination)
    with _lock:
        joblib.dump(model, MODEL_PATH)
        REPORT_PATH.write_text(json.dumps({
            "trained_on": "site data", "sessions": int(len(X)), "contamination": contamination,
            "features": FEATURES}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"sessions": int(len(X))}


def info():
    ensure_model()
    try:
        return json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
