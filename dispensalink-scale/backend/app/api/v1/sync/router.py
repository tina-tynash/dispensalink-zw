"""
Content sync endpoints.
The CDN serves pre-built sync bundles — DB is only hit to check version.
At 10M users: 95% of sync checks hit CDN, < 5% reach the API.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from ....core.database import get_read_db
from ....core.redis_client import Cache
from ....core.config import settings
from ....models.medicine import Medicine
from ....models.condition import Condition
from ....models.triage import ReferralRule

router = APIRouter(prefix="/sync", tags=["sync"])


@router.get("/check")
async def check_version(client_version: int = 0, db: AsyncSession = Depends(get_read_db)):
    """Check if client content is outdated. Cached 5 min — reduces DB load."""
    cached = await Cache.get("sync:current_version")
    if not cached:
        med_v = (await db.execute(select(func.max(Medicine.content_version)))).scalar_one() or 1
        cond_v = (await db.execute(select(func.max(Condition.content_version)))).scalar_one() or 1
        rule_v = (await db.execute(select(func.max(ReferralRule.content_version)))).scalar_one() or 1
        server_version = max(med_v, cond_v, rule_v)
        await Cache.set("sync:current_version", server_version, ttl=300)
        cached = server_version

    return {
        "server_version": cached,
        "client_version": client_version,
        "update_available": client_version < cached,
        "bundle_url": f"{settings.CDN_BASE_URL}/bundles/v{cached}/bundle.json.gz",
    }


@router.get("/bundle/{version}")
async def get_bundle_redirect(version: int):
    """Redirect to CDN — never serves bundle from API directly."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse(
        url=f"{settings.CDN_BASE_URL}/bundles/v{version}/bundle.json.gz",
        status_code=301,
    )
