"""Признаки сессии для модуля обнаружения аномалий."""
import statistics

FEATURES = ["pv", "duration", "req_rate", "interval_cv", "interaction_share", "unique_ratio"]


def session_features(rows):
    """rows: список (ts, type, url) одной сессии, отсортированный по времени."""
    ts = [r[0] for r in rows]
    types = [r[1] for r in rows]
    urls = [r[2] for r in rows if r[1] == "pageview"]
    pv = max(types.count("pageview"), 1)
    interactions = types.count("click") + types.count("scroll")
    goals = types.count("goal")
    duration = (max(ts) - min(ts)) if len(ts) > 1 else 0.0
    req_rate = len(rows) / (max(duration, 1.0) / 60.0)
    diffs = [b - a for a, b in zip(ts, ts[1:])]
    if len(diffs) >= 2 and statistics.mean(diffs) > 0:
        cv = statistics.pstdev(diffs) / statistics.mean(diffs)
    else:
        cv = 1.0
    vec = [float(pv), float(duration), float(req_rate), float(cv), interactions / pv,
           len(set(urls)) / pv if urls else 1.0]
    return {"vector": vec, "pv": pv, "interactions": interactions, "goals": goals,
            "events": len(rows), "duration": float(duration)}
