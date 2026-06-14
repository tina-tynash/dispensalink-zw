"""
DispensaLink ZW — Auth Service (Python / FastAPI)
Stateless JWT + Redis. Scales horizontally to handle 10M concurrent users.
"""
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr
from contextlib import asynccontextmanager
import asyncpg, aioredis, jwt, bcrypt, uuid, os, logging
from datetime import datetime, timedelta

logger = logging.getLogger("auth")
JWT_SECRET = os.getenv("JWT_SECRET", "CHANGE_IN_PRODUCTION")
JWT_ALG = "HS256"
DB_URL = os.getenv("DATABASE_URL")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = await asyncpg.create_pool(DB_URL, min_size=10, max_size=50)
    app.state.redis = await aioredis.from_url(REDIS_URL, decode_responses=True)
    yield
    await app.state.db.close()
    await app.state.redis.close()

app = FastAPI(title="DispensaLink Auth", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
security = HTTPBearer()

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_id: str
    role: str

class RefreshRequest(BaseModel):
    refresh_token: str

def _make_access(uid, role, fid):
    return jwt.encode({"sub": uid, "role": role, "fid": fid, "type": "access",
        "jti": str(uuid.uuid4()), "exp": datetime.utcnow() + timedelta(hours=1)},
        JWT_SECRET, algorithm=JWT_ALG)

def _make_refresh(uid):
    return jwt.encode({"sub": uid, "type": "refresh", "jti": str(uuid.uuid4()),
        "exp": datetime.utcnow() + timedelta(days=30)}, JWT_SECRET, algorithm=JWT_ALG)

def _verify(token):
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")

async def get_user(creds: HTTPAuthorizationCredentials = Depends(security)):
    p = _verify(creds.credentials)
    if p.get("type") != "access":
        raise HTTPException(401, "Wrong token type")
    return p

@app.post("/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest):
    async with app.state.db.acquire() as conn:
        u = await conn.fetchrow(
            "SELECT id,password_hash,role,facility_id,full_name,is_active FROM users WHERE email=$1",
            body.email)
    if not u or not u["is_active"]:
        raise HTTPException(401, "Invalid credentials")
    if not bcrypt.checkpw(body.password.encode(), u["password_hash"].encode()):
        raise HTTPException(401, "Invalid credentials")
    access = _make_access(str(u["id"]), u["role"], str(u["facility_id"] or ""))
    refresh = _make_refresh(str(u["id"]))
    rp = _verify(refresh)
    await app.state.redis.setex(f"refresh:{u['id']}", 30 * 86400, rp["jti"])
    async with app.state.db.acquire() as conn:
        await conn.execute("UPDATE users SET last_login=NOW() WHERE id=$1", u["id"])
    return TokenResponse(access_token=access, refresh_token=refresh,
                         user_id=str(u["id"]), role=u["role"])

@app.post("/auth/refresh", response_model=TokenResponse)
async def do_refresh(body: RefreshRequest):
    p = _verify(body.refresh_token)
    if p.get("type") != "refresh":
        raise HTTPException(401, "Wrong token type")
    stored = await app.state.redis.get(f"refresh:{p['sub']}")
    if stored != p["jti"]:
        raise HTTPException(401, "Token revoked")
    async with app.state.db.acquire() as conn:
        u = await conn.fetchrow("SELECT id,role,facility_id FROM users WHERE id=$1", p["sub"])
    if not u:
        raise HTTPException(401, "User not found")
    access = _make_access(str(u["id"]), u["role"], str(u["facility_id"] or ""))
    refresh = _make_refresh(str(u["id"]))
    rp = _verify(refresh)
    await app.state.redis.setex(f"refresh:{u['id']}", 30 * 86400, rp["jti"])
    return TokenResponse(access_token=access, refresh_token=refresh,
                         user_id=str(u["id"]), role=u["role"])

@app.post("/auth/logout")
async def logout(user=Depends(get_user)):
    await app.state.redis.delete(f"refresh:{user['sub']}")
    return {"message": "Logged out"}

@app.get("/health")
async def health():
    return {"status": "ok", "service": "auth"}
