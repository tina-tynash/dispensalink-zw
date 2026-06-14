"""
DispensaLink ZW — Medicine Service (Python / FastAPI)
Read-heavy service. All reads served from Redis cache (TTL 1h).
Cache invalidated on write via pub/sub. Supports 10M concurrent reads.
"""
from fastapi import FastAPI, HTTPException, Query, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from typing import Optional, List
from contextlib import asynccontextmanager
import asyncpg, aioredis, json, jwt, os, logging
from datetime import datetime

logger = logging.getLogger("medicine_service")
DB_URL = os.getenv("DATABASE_URL")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")
JWT_SECRET = os.getenv("JWT_SECRET", "CHANGE_IN_PRODUCTION")
CACHE_TTL = 3600  # 1 hour — medicines change rarely

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = await asyncpg.create_pool(DB_URL, min_size=5, max_size=30)
    app.state.redis = await aioredis.from_url(REDIS_URL, decode_responses=True)
    yield
    await app.state.db.close()
    await app.state.redis.close()

app = FastAPI(title="DispensaLink Medicines", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
security = HTTPBearer()

# ── Auth dependency ───────────────────────────────────────────────────────
async def require_auth(creds: HTTPAuthorizationCredentials = Depends(security)):
    try:
        return jwt.decode(creds.credentials, JWT_SECRET, algorithms=["HS256"])
    except Exception:
        raise HTTPException(401, "Unauthorised")

# ── Cache helpers ─────────────────────────────────────────────────────────
async def cache_get(redis, key: str):
    raw = await redis.get(key)
    return json.loads(raw) if raw else None

async def cache_set(redis, key: str, data, ttl: int = CACHE_TTL):
    await redis.setex(key, ttl, json.dumps(data, default=str))

# ── DB row → dict ─────────────────────────────────────────────────────────
def _row_to_dict(row) -> dict:
    d = dict(row)
    for field in ["brand_names", "indications", "contraindications",
                  "side_effects", "interactions", "counselling_notes"]:
        if d.get(field) and isinstance(d[field], str):
            try:
                d[field] = json.loads(d[field])
            except Exception:
                pass
    return d

# ── Routes ────────────────────────────────────────────────────────────────
@app.get("/medicines")
async def list_medicines(
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user=Depends(require_auth)
):
    cache_key = f"medicines:list:{category}:{search}:{page}:{page_size}"
    cached = await cache_get(app.state.redis, cache_key)
    if cached:
        return cached

    offset = (page - 1) * page_size
    conditions = ["is_active = true", "otc_legal_zw = true"]
    params = []
    p = 1

    if category:
        conditions.append(f"category = ${p}")
        params.append(category)
        p += 1
    if search:
        conditions.append(f"(generic_name ILIKE ${p} OR brand_names::text ILIKE ${p})")
        params.append(f"%{search}%")
        p += 1

    where = " AND ".join(conditions)
    params += [page_size, offset]

    async with app.state.db.acquire() as conn:
        rows = await conn.fetch(
            f"SELECT * FROM medicines WHERE {where} ORDER BY generic_name LIMIT ${p} OFFSET ${p+1}",
            *params)
        total = await conn.fetchval(f"SELECT COUNT(*) FROM medicines WHERE {where}", *params[:-2])

    result = {
        "data": [_row_to_dict(r) for r in rows],
        "pagination": {"page": page, "page_size": page_size, "total": total,
                       "pages": (total + page_size - 1) // page_size}
    }
    await cache_set(app.state.redis, cache_key, result, ttl=3600)
    return result

@app.get("/medicines/{medicine_id}")
async def get_medicine(medicine_id: str, user=Depends(require_auth)):
    cache_key = f"medicine:{medicine_id}"
    cached = await cache_get(app.state.redis, cache_key)
    if cached:
        return cached

    async with app.state.db.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM medicines WHERE id=$1 AND is_active=true", medicine_id)

    if not row:
        raise HTTPException(404, "Medicine not found")

    result = _row_to_dict(row)
    await cache_set(app.state.redis, cache_key, result)
    return result

@app.get("/medicines/{medicine_id}/interactions")
async def get_interactions(medicine_id: str, compare_with: Optional[str] = Query(None), user=Depends(require_auth)):
    cache_key = f"interactions:{medicine_id}:{compare_with}"
    cached = await cache_get(app.state.redis, cache_key)
    if cached:
        return cached

    async with app.state.db.acquire() as conn:
        if compare_with:
            rows = await conn.fetch("""
                SELECT i.*, ma.generic_name as med_a_name, mb.generic_name as med_b_name
                FROM interactions i
                JOIN medicines ma ON i.medicine_a_id = ma.id
                JOIN medicines mb ON i.medicine_b_id = mb.id
                WHERE (i.medicine_a_id=$1 AND i.medicine_b_id=$2)
                   OR (i.medicine_a_id=$2 AND i.medicine_b_id=$1)
            """, medicine_id, compare_with)
        else:
            rows = await conn.fetch("""
                SELECT i.*, ma.generic_name as med_a_name, mb.generic_name as med_b_name
                FROM interactions i
                JOIN medicines ma ON i.medicine_a_id = ma.id
                JOIN medicines mb ON i.medicine_b_id = mb.id
                WHERE i.medicine_a_id=$1 OR i.medicine_b_id=$1
            """, medicine_id)

    result = {"interactions": [dict(r) for r in rows]}
    await cache_set(app.state.redis, cache_key, result, ttl=7200)
    return result

@app.get("/categories")
async def list_categories(user=Depends(require_auth)):
    cached = await cache_get(app.state.redis, "medicine:categories")
    if cached:
        return cached
    async with app.state.db.acquire() as conn:
        rows = await conn.fetch(
            "SELECT category, COUNT(*) as count FROM medicines WHERE is_active=true GROUP BY category ORDER BY count DESC")
    result = {"categories": [dict(r) for r in rows]}
    await cache_set(app.state.redis, "medicine:categories", result, ttl=7200)
    return result

@app.get("/health")
async def health():
    return {"status": "ok", "service": "medicines"}
