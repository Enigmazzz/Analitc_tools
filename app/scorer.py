"""Два варианта встраивания модуля аномалий за единым интерфейсом.
SCORER=local (по умолчанию) – модель внутри приложения (вариант А);
SCORER=http – вызов отдельного сервиса ml_service (вариант Б)."""
import os
import joblib
import httpx
import numpy as np
from .model import MODEL_PATH, ensure_model


class LocalScorer:
    name = "local"

    def __init__(self):
        self._model, self._mtime = None, 0.0

    def _load(self):
        ensure_model()
        m = os.path.getmtime(MODEL_PATH)
        if self._model is None or m != self._mtime:     # подхватываем дообученную модель
            self._model, self._mtime = joblib.load(MODEL_PATH), m
        return self._model

    def score_many(self, vectors):
        if not vectors:
            return []
        model = self._load()
        ss = model.score_samples(np.array(vectors))
        return [{"score": float(-s), "is_anomaly": bool(s < model.offset_)} for s in ss]


class HttpScorer:
    name = "http"

    def __init__(self, url=None):
        self.url = (url or os.getenv("ML_SERVICE_URL", "http://localhost:8001")).rstrip("/")
        self.client = httpx.Client(timeout=5.0)

    def score_many(self, vectors):
        out = []
        for v in vectors:
            r = self.client.post(self.url + "/score", json={"features": v})
            r.raise_for_status()
            out.append(r.json())
        return out


def get_scorer():
    return HttpScorer() if os.getenv("SCORER", "local") == "http" else LocalScorer()
