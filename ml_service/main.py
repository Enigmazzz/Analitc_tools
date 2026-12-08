"""Вариант Б: модуль обнаружения аномалий как отдельный сервис."""
import os
import joblib
import numpy as np
from fastapi import FastAPI
from pydantic import BaseModel

MODEL_PATH = os.getenv("MODEL_PATH", "data/models/model.joblib")
app = FastAPI(title="Anomaly service")
_model = None


def model():
    global _model
    if _model is None:
        _model = joblib.load(MODEL_PATH)
    return _model


class Req(BaseModel):
    features: list[float]


@app.post("/score")
def score(r: Req):
    m = model()
    ss = float(m.score_samples(np.array([r.features]))[0])
    return {"score": -ss, "is_anomaly": bool(ss < m.offset_)}


@app.get("/health")
def health():
    return {"ok": True}
