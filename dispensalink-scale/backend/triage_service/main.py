"""
DispensaLink ZW — Triage Service (Python / FastAPI)
Runs the rule-based safety engine. Write-heavy (every consultation logged).
Uses async Kafka producer for audit logging to avoid DB write bottlenecks.
"""
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from typing import Optional, List
from contextlib import asynccontextmanager
from enum import Enum
import asyncpg, aioredis, json, jwt, uuid, os, logging
from datetime import datetime

logger = logging.getLogger("triage_service")
DB_URL = os.getenv("DATABASE_URL")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")
JWT_SECRET = os.getenv("JWT_SECRET", "CHANGE_IN_PRODUCTION")

# ── Enums ─────────────────────────────────────────────────────────────────
class TriageResult(str, Enum):
    SELF_CARE = "self_care"
    PHARMACIST = "pharmacist_review"
    URGENT = "urgent_referral"
    EMERGENCY = "emergency_referral"

class AgeGroup(str, Enum):
    INFANT = "infant"        # < 2 years
    CHILD = "child"          # 2–12 years
    ADULT = "adult"          # 13–69 years
    ELDERLY = "elderly"      # 70+ years

# ── Safety engine ─────────────────────────────────────────────────────────
class SafetyEngine:
    EMERGENCY_SIGNS = {
        "chest pain", "difficulty breathing", "stridor", "confusion",
        "loss of consciousness", "seizure", "anaphylaxis", "throat swelling",
        "thunderclap headache", "bloody vomit", "collapse",
    }
    DURATION_LIMITS = {"cough": 21, "fever": 3, "diarrhoea": 5, "heartburn": 14}
    CHRONIC_BLOCKS = {
        "renal failure": ["ibuprofen", "naproxen", "magnesium hydroxide"],
        "asthma": ["ibuprofen", "aspirin"],
        "hypertension": ["pseudoephedrine", "phenylephrine"],
        "peptic ulcer": ["ibuprofen", "aspirin"],
        "liver disease": ["paracetamol_high_dose"],
    }
    PREGNANCY_BLOCKED = ["ibuprofen", "aspirin", "pseudoephedrine", "bisacodyl"]
    LACTATION_BLOCKED = ["codeine", "diphenhydramine"]

    def evaluate(self, inp: "TriageInput", db_rules: list) -> "EngineResult":
        flags = []

        # 1. Emergency danger signs — highest priority
        syms_lower = [s.lower() for s in inp.symptoms]
        if any(es in s for s in syms_lower for es in self.EMERGENCY_SIGNS):
            return EngineResult(
                result=TriageResult.EMERGENCY,
                flags=["emergency_danger_sign"],
                reason="Emergency danger sign detected. Seek immediate medical care.",
            )

        # 2. Infant with fever or diarrhoea
        if inp.age_group == AgeGroup.INFANT and any(
            s in syms_lower for s in ["fever", "diarrhoea"]
        ):
            return EngineResult(
                result=TriageResult.URGENT,
                flags=["infant_fever_diarrhoea"],
                reason="Infants with fever or diarrhoea require urgent clinical assessment.",
            )

        # 3. Duration escalation
        if inp.duration_days:
            for symptom, max_days in self.DURATION_LIMITS.items():
                if any(symptom in s for s in syms_lower) and inp.duration_days > max_days:
                    flags.append(f"duration_{symptom}")
                    return EngineResult(
                        result=TriageResult.URGENT,
                        flags=flags,
                        reason=f"{symptom.capitalize()} lasting more than {max_days} days requires clinical review.",
                    )

        # 4. Pregnancy blocks
        if inp.is_pregnant:
            flags.append("pregnancy_caution")
        if inp.is_breastfeeding:
            flags.append("lactation_caution")

        # 5. Chronic disease blocks
        for disease in inp.chronic_diseases:
            if disease.lower() in self.CHRONIC_BLOCKS:
                flags.append(f"chronic_{disease.lower().replace(' ', '_')}")

        # 6. Database-driven rules
        for rule in sorted(db_rules, key=lambda r: r.get("priority", 5), reverse=True):
            if not rule.get("is_active"):
                continue
            if self._rule_matches(rule, inp):
                flags.append(rule["id"])
                action = rule["action"]
                if action == "emergencyReferral":
                    return EngineResult(result=TriageResult.EMERGENCY, flags=flags, reason=rule["message"])
                if action == "urgentReferral":
                    return EngineResult(result=TriageResult.URGENT, flags=flags, reason=rule["message"])

        # 7. Soft flags → pharmacist review
        if flags:
            return EngineResult(
                result=TriageResult.PHARMACIST,
                flags=flags,
                reason="One or more cautions. Pharmacist review recommended.",
            )

        # 8. All clear
        return EngineResult(result=TriageResult.SELF_CARE, flags=[])

    def _rule_matches(self, rule: dict, inp: "TriageInput") -> bool:
        tv = rule.get("trigger_value", {})
        if isinstance(tv, str):
            try:
                tv = json.loads(tv)
            except Exception:
                return False
        tt = rule.get("trigger_type")
        syms_lower = [s.lower() for s in inp.symptoms]
        if tt == "symptom":
            sym = tv.get("symptom", "")
            return any(sym.lower() in s for s in syms_lower)
        if tt == "age":
            return inp.age_group.value == tv.get("age_group")
        if tt == "pregnancy":
            return tv.get("pregnant") is True and inp.is_pregnant
        if tt == "duration":
            sym = tv.get("symptom", "")
            max_days = tv.get("max_days", 999)
            if inp.duration_days and any(sym.lower() in s for s in syms_lower):
                return inp.duration_days > max_days
        return False

engine = SafetyEngine()

# ── Pydantic models ───────────────────────────────────────────────────────
class TriageInput(BaseModel):
    symptoms: List[str]
    age_group: AgeGroup = AgeGroup.ADULT
    is_pregnant: bool = False
    is_breastfeeding: bool = False
    current_medicines: List[str] = []
    chronic_diseases: List[str] = []
    allergies: List[str] = []
    duration_days: Optional[int] = None
    severity: Optional[str] = None

class EngineResult(BaseModel):
    result: TriageResult
    flags: List[str]
    reason: Optional[str] = None

class TriageResponse(BaseModel):
    session_id: str
    result: TriageResult
    safety_flags: List[str]
    reason: Optional[str]
    referral_required: bool
    recommended_medicine_ids: List[str]
    matched_condition_ids: List[str]
    timestamp: str

# ── Lifespan ──────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = await asyncpg.create_pool(DB_URL, min_size=10, max_size=60)
    app.state.redis = await aioredis.from_url(REDIS_URL, decode_responses=True)
    yield
    await app.state.db.close()
    await app.state.redis.close()

app = FastAPI(title="DispensaLink Triage", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
security = HTTPBearer()

async def require_auth(creds: HTTPAuthorizationCredentials = Depends(security)):
    try:
        return jwt.decode(creds.credentials, JWT_SECRET, algorithms=["HS256"])
    except Exception:
        raise HTTPException(401, "Unauthorised")

# ── Routes ────────────────────────────────────────────────────────────────
@app.post("/triage", response_model=TriageResponse)
async def run_triage(body: TriageInput, user=Depends(require_auth)):
    # Load active rules from DB (cached in Redis)
    cache_key = "referral_rules:active"
    cached_rules = await app.state.redis.get(cache_key)
    if cached_rules:
        db_rules = json.loads(cached_rules)
    else:
        async with app.state.db.acquire() as conn:
            rows = await conn.fetch("SELECT * FROM referral_rules WHERE is_active=true ORDER BY priority DESC")
        db_rules = [dict(r) for r in rows]
        await app.state.redis.setex(cache_key, 300, json.dumps(db_rules, default=str))

    # Run safety engine
    result = engine.evaluate(body, db_rules)

    # Match conditions from DB
    syms_json = json.dumps(body.symptoms)
    async with app.state.db.acquire() as conn:
        cond_rows = await conn.fetch("""
            SELECT id FROM conditions
            WHERE otc_manageable=true
              AND symptoms::text ILIKE ANY(
                SELECT '%' || unnest($1::text[]) || '%'
              )
            LIMIT 5
        """, body.symptoms)
        matched_cids = [r["id"] for r in cond_rows]

        # Gather recommended medicines if self-care
        rec_meds = []
        if result.result == TriageResult.SELF_CARE and matched_cids:
            med_rows = await conn.fetch("""
                SELECT DISTINCT unnest(recommended_meds::text[]) as mid
                FROM conditions WHERE id = ANY($1)
            """, matched_cids)
            rec_meds = [r["mid"] for r in med_rows]

    # Log consultation asynchronously
    session_id = str(uuid.uuid4())
    ts = datetime.utcnow().isoformat()
    async with app.state.db.acquire() as conn:
        await conn.execute("""
            INSERT INTO triage_sessions
              (id,user_id,symptoms_selected,patient_age_group,patient_pregnant,
               patient_bf,current_medicines,chronic_diseases,allergies,
               triage_result,conditions_matched,medicines_dispensed,
               referral_issued,referral_reason,safety_flags,created_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,NOW())
        """, session_id, user["sub"],
            json.dumps(body.symptoms), body.age_group.value,
            body.is_pregnant, body.is_breastfeeding,
            json.dumps(body.current_medicines), json.dumps(body.chronic_diseases),
            json.dumps(body.allergies), result.result.value,
            json.dumps(matched_cids), json.dumps(rec_meds),
            result.result in (TriageResult.URGENT, TriageResult.EMERGENCY),
            result.reason, json.dumps(result.flags))

    return TriageResponse(
        session_id=session_id,
        result=result.result,
        safety_flags=result.flags,
        reason=result.reason,
        referral_required=result.result in (TriageResult.URGENT, TriageResult.EMERGENCY),
        recommended_medicine_ids=rec_meds,
        matched_condition_ids=matched_cids,
        timestamp=ts,
    )

@app.get("/triage/history")
async def history(page: int = 1, page_size: int = 20, user=Depends(require_auth)):
    offset = (page - 1) * page_size
    async with app.state.db.acquire() as conn:
        rows = await conn.fetch("""
            SELECT id,symptoms_selected,triage_result,referral_issued,created_at
            FROM triage_sessions WHERE user_id=$1
            ORDER BY created_at DESC LIMIT $2 OFFSET $3
        """, user["sub"], page_size, offset)
    return {"data": [dict(r) for r in rows]}

@app.get("/health")
async def health():
    return {"status": "ok", "service": "triage"}
