"""Замер задержки (p50, p95) и пропускной способности модуля аномалий для выбранного варианта встраивания.
Пример:  python tools/loadtest.py --url http://localhost:8000 -n 1000 -c 10"""
import argparse
import random
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("-n", type=int, default=1000, help="число запросов")
    ap.add_argument("-c", type=int, default=10, help="параллельных клиентов")
    a = ap.parse_args()
    rng = random.Random(1)
    vectors = [[rng.randint(1, 40), rng.uniform(0, 300), rng.uniform(1, 200), rng.uniform(0, 1.5),
                rng.uniform(0, 3), rng.uniform(0.2, 1)] for _ in range(200)]
    mode = httpx.get(a.url + "/health", timeout=10).json()["scorer"]
    local, lat, errors = threading.local(), [], [0]

    def one(i):
        t0 = time.perf_counter()
        try:
            if not hasattr(local, "c"):
                local.c = httpx.Client(base_url=a.url, timeout=30)
            r = local.c.post("/api/benchmark/score", json={"features": vectors[i % len(vectors)]})
            r.raise_for_status()
        except Exception:
            errors[0] += 1
            return
        lat.append((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    with ThreadPoolExecutor(a.c) as ex:
        list(ex.map(one, range(a.n)))
    total = time.perf_counter() - t0
    lat.sort()
    p = lambda q: lat[min(int(len(lat) * q), len(lat) - 1)]
    print(f"вариант: {mode}; запросов: {a.n}; ошибок: {errors[0]}")
    print(f"p50 = {p(0.5):.1f} мс; p95 = {p(0.95):.1f} мс; среднее = {statistics.mean(lat):.1f} мс")
    print(f"X = {len(lat) / total:.1f} запросов/с (N={len(lat)}, T={total:.1f} с)")


if __name__ == "__main__":
    main()
