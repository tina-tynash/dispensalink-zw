"""
DispensaLink ZW — Sync Service
Serves versioned content bundles (medicines, conditions, rules) to
offline-first mobile clients. CDN-cacheable, gzip-compressed.
Handles 10M downloads via CDN edge caching — almost zero direct hits.
"""
from fastapi import FastAPI, HTTPException, Depends, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from contextlib import asynccontextmanager
import asyncpg, aioredis, json, gzip, jwt, os, logging
from datetime import datetime

logger = logging.getLogger("sync_service")
DB_URL = os.getenv("DATABASE_URL")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")
JWT_SECRET = os.getenv("JWT_SECRET", "CHANGE_IN_PRODUCTION")

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = await asyncpg.create_pool(DB_URL, min_size=3, max_size=15)
    app.state.redis = await aioredis.from_url(REDIS_URL, decode_responses=False)
    yield
    await app.state.db.close()
    await app.state.redis.close()

app = FastAPI(title="DispensaLink Sync", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
security = HTTPBearer()

async def require_auth(creds: HTTPAuthorizationCredentials = Depends(security)):
    try:
        return jwt.decode(creds.credentials, JWT_SECRET, algorithms=["HS256"])
    except Exception:
        raise HTTPException(401, "Unauthorised")

@app.get("/sync/version")
async def get_version(user=Depends(require_auth)):
    """Client polls this on app launch. Returns max content version across all tables."""
    cached = await app.state.redis.get(b"sync:max_version")
    if cached:
        return {"version": int(cached)}
    async with app.state.db.acquire() as conn:
        med_v   = await conn.fetchval("SELECT MAX(content_version) FROM medicines")
        cond_v  = await conn.fetchval("SELECT MAX(content_version) FROM conditions")
        rules_v = await conn.fetchval("SELECT MAX(content_version) FROM referral_rules")
    max_v = max(med_v or 0, cond_v or 0, rules_v or 0)
    await app.state.redis.setex(b"sync:max_version", 300, str(max_v).encode())
    return {"version": max_v, "checked_at": datetime.utcnow().isoformat()}

@app.get("/sync/bundle")
async def get_bundle(since_version: int = 0, user=Depends(require_auth)):
    """
    Returns gzip-compressed JSON bundle of all content newer than since_version.
    CDN caches this aggressively. Key insight: 99% of requests hit the CDN, not this service.
    """
    cache_key = f"sync:bundle:{since_version}".encode()
    cached_bundle = await app.state.redis.get(cache_key)
    if cached_bundle:
        return Response(
            content=cached_bundle,
            media_type="application/json",
            headers={
                "Content-Encoding": "gzip",
                "Cache-Control": "public, max-age=3600",
                "X-Cache": "HIT",
            }
        )

    async with app.state.db.acquire() as conn:
        medicines = await conn.fetch(
            "SELECT * FROM medicines WHERE content_version > $1 AND is_active=true ORDER BY generic_name",
            since_version)
        conditions = await conn.fetch(
            "SELECT * FROM conditions WHERE content_version > $1 ORDER BY name",
            since_version)
        rules = await conn.fetch(
            "SELECT * FROM referral_rules WHERE content_version > $1 AND is_active=true ORDER BY priority DESC",
            since_version)
        interactions = await conn.fetch(
            "SELECT * FROM interactions WHERE content_version > $1",
            since_version)
        alerts = await conn.fetch(
            "SELECT * FROM alerts WHERE is_active=true ORDER BY created_at DESC LIMIT 5")

    def _parse_json_fields(row, fields):
        d = dict(row)
        for f in fields:
            if d.get(f) and isinstance(d[f], str):
                try:
                    d[f] = json.loads(d[f])
                except Exception:
                    pass
        return d

    med_fields = ["brand_names","indications","contraindications","side_effects","interactions","counselling_notes"]
    cond_fields = ["symptoms","red_flags","recommended_meds","counselling_points","referral_criteria"]

    bundle = {
        "version": since_version,
        "generated_at": datetime.utcnow().isoformat(),
        "medicines": [_parse_json_fields(r, med_fields) for r in medicines],
        "conditions": [_parse_json_fields(r, cond_fields) for r in conditions],
        "referral_rules": [dict(r) for r in rules],
        "interactions": [dict(r) for r in interactions],
        "alerts": [dict(r) for r in alerts],
        "counts": {
            "medicines": len(medicines),
            "conditions": len(conditions),
            "rules": len(rules),
        }
    }

    raw = json.dumps(bundle, default=str).encode()
    compressed = gzip.compress(raw, compresslevel=6)

    await app.state.redis.setex(cache_key, 3600, compressed)

    return Response(
        content=compressed,
        media_type="application/json",
        headers={
            "Content-Encoding": "gzip",
            "Cache-Control": "public, max-age=3600",
            "X-Bundle-Size": str(len(medicines) + len(conditions) + len(rules)),
            "X-Cache": "MISS",
        }
    )

@app.get("/health")
async def health():
    return {"status": "ok", "service": "sync"}
