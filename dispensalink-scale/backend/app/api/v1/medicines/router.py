"""Medicine reference endpoints — heavily cached."""
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from ....core.database import get_read_db
from ....core.redis_client import Cache
from ....core.config import settings
from ....models.medicine import Medicine
from ....schemas.medicine import MedicineResponse, MedicineListResponse

router = APIRouter(prefix="/medicines", tags=["medicines"])


@router.get("/", response_model=MedicineListResponse)
async def list_medicines(
    search: Optional[str] = Query(None, max_length=100),
    category: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_read_db),
):
    cache_key = f"medicines:list:{search}:{category}:{page}:{per_page}"
    cached = await Cache.get(cache_key)
    if cached:
        return cached

    query = select(Medicine).where(Medicine.is_active == True, Medicine.otc_legal_zw == True)
    if search:
        term = f"%{search.lower()}%"
        query = query.where(or_(
            func.lower(Medicine.generic_name).like(term),
            Medicine.brand_names.cast("text").ilike(term),
            Medicine.indications.cast("text").ilike(term),
        ))
    if category:
        query = query.where(Medicine.category == category)

    count_q = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_q)).scalar_one()
    items_q = query.offset((page - 1) * per_page).limit(per_page)
    items = (await db.execute(items_q)).scalars().all()

    response = {
        "items": [_med_to_dict(m) for m in items],
        "total": total, "page": page, "per_page": per_page,
    }
    await Cache.set(cache_key, response, ttl=settings.CACHE_TTL_MEDICINES)
    return response


@router.get("/{medicine_id}", response_model=MedicineResponse)
async def get_medicine(medicine_id: str, db: AsyncSession = Depends(get_read_db)):
    cache_key = f"medicines:id:{medicine_id}"
    cached = await Cache.get(cache_key)
    if cached:
        return cached
    result = await db.execute(select(Medicine).where(Medicine.id == medicine_id))
    med = result.scalar_one_or_none()
    if not med:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Medicine not found")
    data = _med_to_dict(med)
    await Cache.set(cache_key, data, ttl=settings.CACHE_TTL_MEDICINES)
    return data


def _med_to_dict(m: Medicine) -> dict:
    return {
        "id": m.id, "generic_name": m.generic_name, "brand_names": m.brand_names,
        "category": m.category, "dosage_form": m.dosage_form, "strength": m.strength,
        "indications": m.indications, "contraindications": m.contraindications,
        "pregnancy_caution": m.pregnancy_caution, "lactation_caution": m.lactation_caution,
        "side_effects": m.side_effects, "adult_dose": m.adult_dose,
        "child_dose": m.child_dose, "counselling_notes": m.counselling_notes,
        "storage": m.storage, "otc_legal_zw": m.otc_legal_zw,
        "content_version": m.content_version,
    }
