"""
DispensaLink ZW — Load Testing Suite (Locust)
Simulates 10M concurrent users across all service endpoints.

Run:
    locust -f locustfile.py --host https://api.dispensalink.co.zw \
           --users 10000000 --spawn-rate 5000 --headless \
           --run-time 10m --html report.html
"""

from locust import HttpUser, TaskSet, task, between, events
from locust.contrib.fasthttp import FastHttpUser
import random
import json
import logging

logger = logging.getLogger("dispensalink_load_test")

# ── Test data ─────────────────────────────────────────────────────────────
SYMPTOM_CLUSTERS = [
    ["fever", "headache"],
    ["cough"],
    ["diarrhoea"],
    ["sore throat", "fever"],
    ["heartburn", "bloating"],
    ["skin rash", "itching"],
    ["nasal congestion", "runny nose"],
    ["period pain"],
    ["fever", "cough", "body aches"],
    ["fungal skin", "itching"],
]

AGE_GROUPS = ["adult", "adult", "adult", "child", "elderly", "infant"]  # weighted
CATEGORIES = ["analgesic_antipyretic", "antihistamine", "GI", "antifungal", "respiratory"]


class DispensaLinkTasks(TaskSet):
    """Represents a typical dispensary assistant session."""

    token = None

    def on_start(self):
        """Login at the start of each simulated user session."""
        resp = self.client.post("/auth/login", json={
            "email": f"user_{random.randint(1, 1000000)}@dispensary.co.zw",
            "password": "test_password_123"
        })
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")

    def on_stop(self):
        if self.token:
            self.client.post("/auth/logout",
                headers={"Authorization": f"Bearer {self.token}"})

    def _auth_headers(self):
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @task(40)  # Most common action — running a triage
    def run_triage(self):
        symptoms = random.choice(SYMPTOM_CLUSTERS)
        payload = {
            "symptoms": symptoms,
            "age_group": random.choice(AGE_GROUPS),
            "is_pregnant": random.random() < 0.05,
            "duration_days": random.choice([1, 2, 3, 7, None]),
        }
        with self.client.post("/triage", json=payload,
                              headers=self._auth_headers(),
                              catch_response=True, name="/triage") as resp:
            if resp.status_code == 200:
                data = resp.json()
                if "result" not in data:
                    resp.failure("Missing result in triage response")
            elif resp.status_code == 429:
                resp.failure("Rate limited")
            else:
                resp.failure(f"Triage failed: {resp.status_code}")

    @task(30)  # Very common — browsing medicines
    def browse_medicines(self):
        params = {}
        if random.random() < 0.5:
            params["category"] = random.choice(CATEGORIES)
        if random.random() < 0.3:
            params["search"] = random.choice(["paracetamol", "ibuprofen", "ors", "cetirizine"])
        self.client.get("/medicines", params=params,
                        headers=self._auth_headers(), name="/medicines")

    @task(15)  # Medicine detail view
    def view_medicine(self):
        med_id = random.choice([f"med_{i:03d}" for i in range(1, 12)])
        self.client.get(f"/medicines/{med_id}",
                        headers=self._auth_headers(), name="/medicines/[id]")

    @task(10)  # Check sync version on app launch
    def check_sync_version(self):
        self.client.get("/sync/version",
                        headers=self._auth_headers(), name="/sync/version")

    @task(3)   # Infrequent — full sync bundle download
    def download_sync_bundle(self):
        self.client.get("/sync/bundle",
                        params={"since_version": 0},
                        headers=self._auth_headers(), name="/sync/bundle")

    @task(2)   # Triage history view
    def view_history(self):
        self.client.get("/triage/history",
                        headers=self._auth_headers(), name="/triage/history")


class DispensaLinkUser(FastHttpUser):
    """FastHttpUser for maximum throughput — uses httpx under the hood."""
    tasks = [DispensaLinkTasks]
    wait_time = between(1, 8)  # Think time between requests (realistic dispensary)

    # Simulate different network conditions common in Zimbabwe
    @staticmethod
    def network_delay():
        # 80% mobile data (50-200ms), 15% WiFi (10-50ms), 5% slow 2G (500-2000ms)
        r = random.random()
        if r < 0.05:
            return random.uniform(0.5, 2.0)
        elif r < 0.20:
            return random.uniform(0.01, 0.05)
        return random.uniform(0.05, 0.2)


# ── Event hooks for custom reporting ─────────────────────────────────────

@events.request.add_listener
def on_request(request_type, name, response_time, response_length, exception, **kwargs):
    if exception:
        logger.error(f"Request failed: {name} — {exception}")
    elif response_time > 2000:
        logger.warning(f"Slow response: {name} took {response_time:.0f}ms")


@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    logger.info(f"Load test started. Target: {environment.host}")
    logger.info("Simulating 10,000,000 concurrent dispensary assistant users")


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs):
    stats = environment.runner.stats
    logger.info(f"Test complete. Total requests: {stats.total.num_requests}")
    logger.info(f"Failures: {stats.total.num_failures}")
    logger.info(f"Avg response time: {stats.total.avg_response_time:.0f}ms")
    logger.info(f"Requests/sec: {stats.total.current_rps:.0f}")
