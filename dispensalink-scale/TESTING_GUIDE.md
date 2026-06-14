# DispensaLink ZW — Step-by-Step Testing Guide

This guide walks you through testing the app from zero to running load test,
following the exact same steps GitHub Actions CI runs automatically.

---

## Prerequisites (install these first)

```bash
# macOS
brew install git docker python3

# Ubuntu / WSL
sudo apt update && sudo apt install -y git docker.io docker-compose python3 python3-pip curl

# Verify
docker --version        # Docker 24+
python3 --version       # Python 3.10+
docker compose version  # Compose v2+
```

---

## Step 1 — Clone and configure

```bash
git clone https://github.com/YOUR_USERNAME/dispensalink-scale.git
cd dispensalink-scale

# Copy environment file
cp .env.example .env
# No changes needed for local testing — defaults work
```

---

## Step 2 — Start the full stack

```bash
docker compose up -d --build
```

This starts: PostgreSQL, Redis, auth_service, medicine_service, triage_service, sync_service.

Watch it come up:
```bash
docker compose logs -f
# Press Ctrl+C when you see "Application startup complete" from all 4 services
```

---

## Step 3 — Health check all services

```bash
curl http://localhost:8001/health   # auth_service
curl http://localhost:8002/health   # medicine_service
curl http://localhost:8003/health   # triage_service
curl http://localhost:8004/health   # sync_service
```

Each should return `{"status":"ok","service":"..."}`.

---

## Step 4 — Test authentication

```bash
# Login (use the test user seeded in the database)
curl -s -X POST http://localhost:8001/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"test@dispensary.co.zw","password":"test_password_123"}' \
  | python3 -m json.tool

# Save your token
TOKEN=$(curl -s -X POST http://localhost:8001/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"test@dispensary.co.zw","password":"test_password_123"}' \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['access_token'])")

echo "Token: ${TOKEN:0:40}..."
```

Expected: JSON with `access_token`, `refresh_token`, `user_id`, `role`.

---

## Step 5 — Test the medicine API

```bash
# List all medicines
curl -s http://localhost:8002/medicines \
  -H "Authorization: Bearer $TOKEN" \
  | python3 -m json.tool

# Search for paracetamol
curl -s "http://localhost:8002/medicines?search=paracetamol" \
  -H "Authorization: Bearer $TOKEN" \
  | python3 -m json.tool

# Get a specific medicine
curl -s http://localhost:8002/medicines/med_001 \
  -H "Authorization: Bearer $TOKEN" \
  | python3 -m json.tool

# Check interactions
curl -s "http://localhost:8002/medicines/med_001/interactions" \
  -H "Authorization: Bearer $TOKEN" \
  | python3 -m json.tool
```

---

## Step 6 — Test the triage safety engine

```bash
# Safe scenario — mild fever in adult
curl -s -X POST http://localhost:8003/triage \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "symptoms": ["fever", "headache"],
    "age_group": "adult",
    "duration_days": 2
  }' | python3 -m json.tool

# Should return: "result": "self_care"

# ─────────────────────────────────────────────────

# EMERGENCY scenario — chest pain
curl -s -X POST http://localhost:8003/triage \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "symptoms": ["chest pain", "sweating"],
    "age_group": "adult"
  }' | python3 -m json.tool

# Should return: "result": "emergency_referral"

# ─────────────────────────────────────────────────

# URGENT scenario — infant with fever
curl -s -X POST http://localhost:8003/triage \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "symptoms": ["fever"],
    "age_group": "infant"
  }' | python3 -m json.tool

# Should return: "result": "urgent_referral"

# ─────────────────────────────────────────────────

# PHARMACIST scenario — pregnant + ibuprofen
curl -s -X POST http://localhost:8003/triage \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "symptoms": ["period pain"],
    "age_group": "adult",
    "is_pregnant": true,
    "current_medicines": ["ibuprofen"]
  }' | python3 -m json.tool

# Should return: "result": "pharmacist_review" with pregnancy_caution flag

# ─────────────────────────────────────────────────

# Duration escalation — cough for 25 days
curl -s -X POST http://localhost:8003/triage \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "symptoms": ["cough"],
    "age_group": "adult",
    "duration_days": 25
  }' | python3 -m json.tool

# Should return: "result": "urgent_referral" (TB risk)
```

---

## Step 7 — Test sync service

```bash
# Check server content version
curl -s http://localhost:8004/sync/version \
  -H "Authorization: Bearer $TOKEN" \
  | python3 -m json.tool

# Download full content bundle
curl -s "http://localhost:8004/sync/bundle?since_version=0" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Accept-Encoding: gzip" \
  | python3 -c "
import json, sys
d = json.load(sys.stdin)
print(f'Medicines  : {len(d[\"medicines\"])}')
print(f'Conditions : {len(d[\"conditions\"])}')
print(f'Rules      : {len(d[\"referral_rules\"])}')
print(f'Generated  : {d[\"generated_at\"]}')
"
```

---

## Step 8 — Run the unit tests locally

```bash
# Install test dependencies
pip install -r backend/shared/requirements.txt pytest pytest-asyncio

# Run unit tests (no Docker needed — pure Python)
cd backend
pytest tests/unit/ -v

# Expected output:
# tests/unit/test_safety_engine.py::TestEmergencyDangerSigns::test_chest_pain_triggers_emergency PASSED
# tests/unit/test_safety_engine.py::TestEmergencyDangerSigns::test_difficulty_breathing_triggers_emergency PASSED
# ... (25+ tests)
# ===== 25 passed in 0.12s =====
```

---

## Step 9 — Run the Python SDK

```bash
pip install aiohttp
python3 python_sdk/dispensalink_sdk.py
```

Expected output:
```
Triage result: self_care
Safety flags: []
Referral required: False

Paracetamol: 500mg-1g every 4-6 hours. Max 4g per day.

Interactions found: 0
```

---

## Step 10 — Light load test (1000 users)

```bash
pip install locust

# Run for 60 seconds with 1000 users
locust -f load_testing/locustfile.py \
  --host http://localhost \
  --users 1000 \
  --spawn-rate 100 \
  --run-time 60s \
  --headless \
  --html load_testing/report.html

# Open the report
open load_testing/report.html    # macOS
xdg-open load_testing/report.html  # Linux

# Check pass/fail thresholds
python3 -c "
import csv
with open('load_testing/results_stats.csv') as f:
    for row in csv.DictReader(f):
        if row['Name'] == 'Aggregated':
            total = int(row.get('Request Count',0))
            fails = int(row.get('Failure Count',0))
            p99   = float(row.get('99%',0))
            rps   = float(row.get('Requests/s',0))
            print(f'Requests   : {total}')
            print(f'Failures   : {fails} ({fails/total*100:.2f}%)')
            print(f'p99 latency: {p99:.0f}ms')
            print(f'RPS        : {rps:.0f}')
"
```

**Pass criteria:** failure rate < 1%, p99 < 2000ms.

---

## Step 11 — Push to GitHub and watch CI

```bash
# Add your remote if not already done
git remote add origin https://github.com/YOUR_USERNAME/dispensalink-scale.git

# Push
git add .
git commit -m "feat: initial scale architecture with CI/CD"
git push -u origin main
```

Then go to:
```
https://github.com/YOUR_USERNAME/dispensalink-scale/actions
```

You will see 3 workflows running simultaneously:
- **CI** — lint → unit tests → integration tests → Docker build → smoke test
- **Security** — Bandit Python SAST + Trivy container scan
- No CD on first push (requires staging/production secrets to be configured)

Each job shows live logs. Green checkmarks = passing. Click any step to see output.

---

## GitHub Actions secrets to configure (for CD)

Go to `Settings → Secrets and variables → Actions` and add:

| Secret name | Value |
|---|---|
| `STAGING_HOST` | Your staging server IP or hostname |
| `STAGING_USER` | SSH username (e.g. `ubuntu`) |
| `STAGING_SSH_KEY` | Private key for SSH access |
| `KUBECONFIG` | Base64-encoded kubeconfig for production K8s cluster |

---

## Tear down

```bash
docker compose down -v    # Stops all containers and removes volumes
```

---

## Summary of what each test validates

| Test | What it proves |
|---|---|
| Unit tests | Safety engine rules fire correctly for all 25+ cases |
| Integration tests | API endpoints return correct responses against real DB + Redis |
| Smoke test | Full stack boots and all 4 services respond correctly |
| Load test | System handles 1000+ concurrent users without failure |
| Security scan | No HIGH severity Python or container vulnerabilities |
| CI pipeline | Every push is automatically validated end-to-end on GitHub |
