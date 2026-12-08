"""Демо-данные: 14 дней трафика с суточным ритмом, источниками, ботами и целями."""
import hashlib
import random
import time
import uuid

from sqlalchemy import delete

from .db import Event, SessionScore, Site
from . import synth


def seed_demo(db, site_id="demo", days=14, per_day=40, seed=11):
    rng = random.Random(seed)
    if not db.get(Site, site_id):
        db.add(Site(id=site_id, name="Демо-сайт (шинный центр)", url="http://localhost:8080"))
    old = [r[0] for r in db.execute(__import__("sqlalchemy").select(Event.session_id).where(Event.site_id == site_id).distinct())]
    if old:
        db.execute(delete(SessionScore).where(SessionScore.session_id.in_(old)))
    db.execute(delete(Event).where(Event.site_id == site_id))
    now = time.time()
    total = 0
    for d in range(days, 0, -1):
        weekday = (time.localtime(now - d * 86400).tm_wday)
        n = int(per_day * (0.7 if weekday >= 5 else 1.0) * rng.uniform(0.8, 1.25) * (1 + (days - d) * 0.02))
        for _ in range(n):
            hour = min(23, max(0, int(rng.gauss(14, 4))))
            base = now - d * 86400 + hour * 3600 + rng.uniform(0, 3599)
            r = rng.random()
            gen = synth.human if r < 0.88 else (synth.bot_simple if r < 0.95 else synth.bot_stealth)
            ua, events = gen(rng)
            ref = rng.choice(synth.REFERRERS) if gen is synth.human else None
            sid, vid = uuid.uuid4().hex[:16], uuid.uuid4().hex[:12]
            iph = hashlib.sha256(vid.encode()).hexdigest()[:16]
            for i, (ts, typ, page) in enumerate(events):
                db.add(Event(ts=base + ts, site_id=site_id, visitor_id=vid, session_id=sid, type=typ,
                             url="https://demo.local" + page, referrer=ref if i == 0 else None, ua=ua, ip_hash=iph))
            total += 1
    db.commit()
    return {"site_id": site_id, "sessions": total}
