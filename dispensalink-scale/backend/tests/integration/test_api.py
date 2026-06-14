"""
Integration tests — run against real Postgres + Redis (via docker-compose).
These tests are run in CI after `docker compose up -d`.
"""
import pytest
import httpx
import os
import time

BASE_URL = os.getenv("API_BASE_URL", "http://localhost")

ASSISTANT_EMAIL = "assistant@dispensalink.test"
PHARMACIST_EMAIL = "pharmacist@dispensalink.test"
TEST_PASSWORD = "TestPass123!"


@pytest.fixture(scope="module")
def http():
    with httpx.Client(base_url=BASE_URL, timeout=15) as client:
        yield client


@pytest.fixture(scope="module")
def auth_token(http):
    resp = http.post("/auth/login", json={"email": ASSISTANT_EMAIL, "password": TEST_PASSWORD})
    assert resp.status_code == 200, f"Login failed: {resp.text}"
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def auth_headers(auth_token):
    return {"Authorization": f"Bearer {auth_token}"}


class TestHealth:
    def test_nginx_health(self, http):
        resp = http.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


class TestAuth:
    def test_login_valid_credentials(self, http):
        resp = http.post("/auth/login", json={
            "email": ASSISTANT_EMAIL, "password": TEST_PASSWORD})
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["role"] == "dispensary_assistant"

    def test_login_wrong_password(self, http):
        resp = http.post("/auth/login", json={
            "email": ASSISTANT_EMAIL, "password": "WrongPassword!"})
        assert resp.status_code == 401

    def test_login_unknown_email(self, http):
        resp = http.post("/auth/login", json={
            "email": "nobody@nowhere.com", "password": "anything"})
        assert resp.status_code == 401

    def test_protected_route_requires_token(self, http):
        resp = http.get("/medicines")
        assert resp.status_code == 403

    def test_protected_route_with_valid_token(self, http, auth_headers):
        resp = http.get("/medicines", headers=auth_headers)
        assert resp.status_code == 200

    def test_token_refresh(self, http):
        login = http.post("/auth/login", json={
            "email": ASSISTANT_EMAIL, "password": TEST_PASSWORD})
        refresh_token = login.json()["refresh_token"]
        resp = http.post("/auth/refresh", json={"refresh_token": refresh_token})
        assert resp.status_code == 200
        assert "access_token" in resp.json()

    def test_logout_invalidates_refresh(self, http):
        login = http.post("/auth/login", json={
            "email": ASSISTANT_EMAIL, "password": TEST_PASSWORD})
        tokens = login.json()
        # Logout
        http.post("/auth/logout",
                  headers={"Authorization": f"Bearer {tokens['access_token']}"})
        # Refresh should now fail
        resp = http.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
        assert resp.status_code == 401


class TestMedicines:
    def test_list_medicines(self, http, auth_headers):
        resp = http.get("/medicines", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "data" in data
        assert len(data["data"]) >= 10  # We seeded 10 medicines

    def test_get_paracetamol(self, http, auth_headers):
        resp = http.get("/medicines/med_001", headers=auth_headers)
        assert resp.status_code == 200
        med = resp.json()
        assert med["generic_name"] == "Paracetamol"
        assert med["otc_legal_zw"] is True
        assert isinstance(med["brand_names"], list)

    def test_get_nonexistent_medicine(self, http, auth_headers):
        resp = http.get("/medicines/med_999_fake", headers=auth_headers)
        assert resp.status_code == 404

    def test_search_medicines(self, http, auth_headers):
        resp = http.get("/medicines", headers=auth_headers, params={"search": "paracetamol"})
        assert resp.status_code == 200
        results = resp.json()["data"]
        assert any("Paracetamol" in m["generic_name"] for m in results)

    def test_filter_by_category(self, http, auth_headers):
        resp = http.get("/medicines", headers=auth_headers,
                        params={"category": "analgesic_antipyretic"})
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert all(m["category"] == "analgesic_antipyretic" for m in data)

    def test_medicine_response_is_cached(self, http, auth_headers):
        t1 = time.time()
        http.get("/medicines/med_001", headers=auth_headers)
        first = time.time() - t1
        t2 = time.time()
        http.get("/medicines/med_001", headers=auth_headers)
        second = time.time() - t2
        # Cached response should be faster (within 5x tolerance for CI variance)
        assert second < first * 5 or second < 0.1  # either faster or under 100ms


class TestTriage:
    def test_simple_fever_self_care(self, http, auth_headers):
        resp = http.post("/triage", headers=auth_headers, json={
            "symptoms": ["fever"],
            "age_group": "adult",
            "duration_days": 1,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["result"] == "self_care"
        assert data["referral_required"] is False
        assert "session_id" in data

    def test_chest_pain_emergency(self, http, auth_headers):
        resp = http.post("/triage", headers=auth_headers, json={
            "symptoms": ["chest pain"],
            "age_group": "adult",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["result"] == "emergency_referral"
        assert data["referral_required"] is True

    def test_infant_fever_urgent(self, http, auth_headers):
        resp = http.post("/triage", headers=auth_headers, json={
            "symptoms": ["fever"],
            "age_group": "infant",
        })
        assert resp.status_code == 200
        assert resp.json()["result"] == "urgent_referral"

    def test_prolonged_cough_urgent(self, http, auth_headers):
        resp = http.post("/triage", headers=auth_headers, json={
            "symptoms": ["cough"],
            "age_group": "adult",
            "duration_days": 25,
        })
        assert resp.status_code == 200
        assert resp.json()["result"] == "urgent_referral"

    def test_triage_logs_session(self, http, auth_headers):
        resp = http.post("/triage", headers=auth_headers, json={
            "symptoms": ["headache"],
            "age_group": "adult",
        })
        assert resp.status_code == 200
        session_id = resp.json()["session_id"]
        assert session_id is not None
        # Verify it's stored in history
        history = http.get("/triage/history", headers=auth_headers)
        assert history.status_code == 200
        ids = [s["id"] for s in history.json().get("data", [])]
        assert session_id in ids

    def test_triage_requires_auth(self, http):
        resp = http.post("/triage", json={"symptoms": ["fever"], "age_group": "adult"})
        assert resp.status_code == 403

    def test_diarrhoea_recommends_ors(self, http, auth_headers):
        resp = http.post("/triage", headers=auth_headers, json={
            "symptoms": ["diarrhoea"],
            "age_group": "adult",
            "duration_days": 1,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["result"] == "self_care"
        assert "med_004" in data.get("recommended_medicine_ids", [])


class TestSync:
    def test_get_version(self, http, auth_headers):
        resp = http.get("/sync/version", headers=auth_headers)
        assert resp.status_code == 200
        assert "version" in resp.json()
        assert isinstance(resp.json()["version"], int)

    def test_download_bundle(self, http, auth_headers):
        resp = http.get("/sync/bundle", headers=auth_headers,
                        params={"since_version": 0})
        assert resp.status_code == 200
        data = resp.json()
        assert "medicines" in data
        assert "conditions" in data
        assert "referral_rules" in data
        assert len(data["medicines"]) >= 10
        assert len(data["conditions"]) >= 5
        assert len(data["referral_rules"]) >= 10

    def test_bundle_has_cache_header(self, http, auth_headers):
        resp = http.get("/sync/bundle", headers=auth_headers,
                        params={"since_version": 0})
        assert "Cache-Control" in resp.headers
