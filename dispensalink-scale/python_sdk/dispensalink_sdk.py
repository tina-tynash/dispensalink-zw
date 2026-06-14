"""
DispensaLink ZW — Python SDK
Allows Python developers to integrate with the DispensaLink API.
Handles auth, token refresh, retry logic, and offline caching.

Usage:
    from dispensalink_sdk import DispensaLinkClient

    client = DispensaLinkClient("https://api.dispensalink.co.zw")
    await client.login("user@pharmacy.co.zw", "password")

    result = await client.run_triage(
        symptoms=["fever", "headache"],
        age_group="adult",
        duration_days=2
    )
    print(result.result)  # "self_care" | "urgent_referral" etc.
"""

import aiohttp
import asyncio
import json
import time
import logging
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger("dispensalink_sdk")


class TriageResult(str, Enum):
    SELF_CARE  = "self_care"
    PHARMACIST = "pharmacist_review"
    URGENT     = "urgent_referral"
    EMERGENCY  = "emergency_referral"


@dataclass
class AuthToken:
    access_token: str
    refresh_token: str
    user_id: str
    role: str
    expires_at: float = field(default_factory=lambda: time.time() + 3600)

    @property
    def is_expired(self) -> bool:
        return time.time() >= self.expires_at - 60  # 60s buffer


@dataclass
class TriageResponse:
    session_id: str
    result: TriageResult
    safety_flags: List[str]
    reason: Optional[str]
    referral_required: bool
    recommended_medicine_ids: List[str]
    matched_condition_ids: List[str]
    timestamp: str


@dataclass
class Medicine:
    id: str
    generic_name: str
    brand_names: List[str]
    category: str
    indications: List[str]
    adult_dose: Optional[str]
    child_dose: Optional[str]
    contraindications: List[str]
    counselling_notes: List[str]
    otc_legal_zw: bool


class DispensaLinkError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


class DispensaLinkClient:
    """
    Async Python client for the DispensaLink ZW API.
    Thread-safe, handles token refresh automatically.
    """

    def __init__(
        self,
        base_url: str,
        timeout: int = 30,
        max_retries: int = 3,
        retry_delay: float = 1.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = aiohttp.ClientTimeout(total=timeout)
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self._token: Optional[AuthToken] = None
        self._session: Optional[aiohttp.ClientSession] = None
        self._refresh_lock = asyncio.Lock()

    async def __aenter__(self):
        self._session = aiohttp.ClientSession(timeout=self.timeout)
        return self

    async def __aexit__(self, *args):
        if self._session:
            await self._session.close()

    def _get_session(self) -> aiohttp.ClientSession:
        if not self._session:
            self._session = aiohttp.ClientSession(timeout=self.timeout)
        return self._session

    # ── Authentication ────────────────────────────────────────────────────

    async def login(self, email: str, password: str) -> AuthToken:
        """Authenticate and store tokens."""
        data = await self._post("/auth/login", {"email": email, "password": password}, auth=False)
        self._token = AuthToken(
            access_token=data["access_token"],
            refresh_token=data["refresh_token"],
            user_id=data["user_id"],
            role=data["role"],
        )
        logger.info(f"Logged in as {email} (role: {self._token.role})")
        return self._token

    async def logout(self):
        """Invalidate tokens server-side."""
        if self._token:
            await self._post("/auth/logout", {})
            self._token = None

    async def _ensure_token(self):
        """Auto-refresh access token if expired."""
        if not self._token:
            raise DispensaLinkError("Not authenticated. Call login() first.")
        if self._token.is_expired:
            async with self._refresh_lock:
                if self._token.is_expired:  # double-check after lock
                    await self._do_refresh()

    async def _do_refresh(self):
        data = await self._post(
            "/auth/refresh",
            {"refresh_token": self._token.refresh_token},
            auth=False
        )
        self._token = AuthToken(
            access_token=data["access_token"],
            refresh_token=data["refresh_token"],
            user_id=data["user_id"],
            role=data["role"],
        )

    # ── Triage ────────────────────────────────────────────────────────────

    async def run_triage(
        self,
        symptoms: List[str],
        age_group: str = "adult",
        is_pregnant: bool = False,
        is_breastfeeding: bool = False,
        current_medicines: Optional[List[str]] = None,
        chronic_diseases: Optional[List[str]] = None,
        allergies: Optional[List[str]] = None,
        duration_days: Optional[int] = None,
    ) -> TriageResponse:
        """
        Run the safety engine triage. Core function for the dispensary assistant.

        Args:
            symptoms: List of symptom strings e.g. ["fever", "headache"]
            age_group: "infant" | "child" | "adult" | "elderly"
            is_pregnant: Whether patient is pregnant
            is_breastfeeding: Whether patient is breastfeeding
            current_medicines: List of current medicine names (for interaction check)
            chronic_diseases: List of chronic conditions e.g. ["asthma", "hypertension"]
            allergies: List of known allergies
            duration_days: How long symptoms have been present

        Returns:
            TriageResponse with result, safety_flags, and recommendations
        """
        payload = {
            "symptoms": symptoms,
            "age_group": age_group,
            "is_pregnant": is_pregnant,
            "is_breastfeeding": is_breastfeeding,
            "current_medicines": current_medicines or [],
            "chronic_diseases": chronic_diseases or [],
            "allergies": allergies or [],
            "duration_days": duration_days,
        }
        data = await self._post("/triage", payload)
        return TriageResponse(
            session_id=data["session_id"],
            result=TriageResult(data["result"]),
            safety_flags=data.get("safety_flags", []),
            reason=data.get("reason"),
            referral_required=data["referral_required"],
            recommended_medicine_ids=data.get("recommended_medicine_ids", []),
            matched_condition_ids=data.get("matched_condition_ids", []),
            timestamp=data["timestamp"],
        )

    # ── Medicines ─────────────────────────────────────────────────────────

    async def search_medicines(
        self,
        query: Optional[str] = None,
        category: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        """Search or list OTC medicines."""
        params = {"page": page, "page_size": page_size}
        if query:
            params["search"] = query
        if category:
            params["category"] = category
        return await self._get("/medicines", params=params)

    async def get_medicine(self, medicine_id: str) -> Medicine:
        """Fetch full medicine record by ID."""
        data = await self._get(f"/medicines/{medicine_id}")
        return Medicine(
            id=data["id"],
            generic_name=data["generic_name"],
            brand_names=data.get("brand_names", []),
            category=data["category"],
            indications=data.get("indications", []),
            adult_dose=data.get("adult_dose"),
            child_dose=data.get("child_dose"),
            contraindications=data.get("contraindications", []),
            counselling_notes=data.get("counselling_notes", []),
            otc_legal_zw=data.get("otc_legal_zw", True),
        )

    async def check_interaction(self, medicine_a: str, medicine_b: str) -> Dict:
        """Check for known interaction between two medicines."""
        return await self._get(f"/medicines/{medicine_a}/interactions", params={"compare_with": medicine_b})

    # ── Sync ──────────────────────────────────────────────────────────────

    async def check_version(self) -> int:
        """Check if the server content version is newer than the local version."""
        data = await self._get("/sync/version")
        return data["version"]

    async def download_bundle(self, since_version: int = 0) -> Dict:
        """Download content bundle for offline use."""
        return await self._get("/sync/bundle", params={"since_version": since_version})

    # ── HTTP helpers ──────────────────────────────────────────────────────

    async def _get(self, path: str, params: Optional[Dict] = None) -> Dict:
        return await self._request("GET", path, params=params)

    async def _post(self, path: str, body: Dict, auth: bool = True) -> Dict:
        return await self._request("POST", path, body=body, auth=auth)

    async def _request(
        self, method: str, path: str,
        body: Optional[Dict] = None,
        params: Optional[Dict] = None,
        auth: bool = True,
    ) -> Dict:
        if auth:
            await self._ensure_token()

        headers = {"Content-Type": "application/json"}
        if auth and self._token:
            headers["Authorization"] = f"Bearer {self._token.access_token}"

        url = f"{self.base_url}{path}"
        session = self._get_session()

        for attempt in range(self.max_retries):
            try:
                async with session.request(
                    method, url, json=body, params=params, headers=headers
                ) as resp:
                    if resp.status == 429:
                        retry_after = float(resp.headers.get("Retry-After", self.retry_delay * (attempt + 1)))
                        logger.warning(f"Rate limited. Retrying in {retry_after}s")
                        await asyncio.sleep(retry_after)
                        continue
                    if resp.status == 401 and auth and attempt == 0:
                        await self._do_refresh()
                        headers["Authorization"] = f"Bearer {self._token.access_token}"
                        continue
                    if not resp.ok:
                        text = await resp.text()
                        raise DispensaLinkError(f"API error {resp.status}: {text}", resp.status)
                    return await resp.json()
            except aiohttp.ClientConnectionError as e:
                if attempt == self.max_retries - 1:
                    raise DispensaLinkError(f"Connection failed: {e}")
                await asyncio.sleep(self.retry_delay * (2 ** attempt))

        raise DispensaLinkError("Max retries exceeded")


# ── Example usage ─────────────────────────────────────────────────────────

async def example():
    async with DispensaLinkClient("https://api.dispensalink.co.zw") as client:
        # Authenticate
        await client.login("assistant@pharmacy.co.zw", "secure_password")

        # Run a triage
        result = await client.run_triage(
            symptoms=["fever", "headache"],
            age_group="adult",
            duration_days=2,
        )
        print(f"Triage result: {result.result.value}")
        print(f"Safety flags: {result.safety_flags}")
        print(f"Referral required: {result.referral_required}")

        # Get a medicine
        paracetamol = await client.get_medicine("med_001")
        print(f"\n{paracetamol.generic_name}: {paracetamol.adult_dose}")

        # Check interaction
        interaction = await client.check_interaction("med_002", "med_warfarin")
        print(f"\nInteractions found: {len(interaction['interactions'])}")

        await client.logout()


if __name__ == "__main__":
    asyncio.run(example())
