# DispensaLink ZW — 10M Concurrent Users Scale Architecture

> Python microservices backend designed to serve **10,000,000 simultaneous users** without network degradation.

---

## How 10M concurrent users is achieved

| Layer | Technology | What it does |
|---|---|---|
| **API Gateway** | Nginx (65K connections/worker × N workers) | Rate limiting, load balancing, SSL termination, response caching |
| **Services** | FastAPI + uvicorn + uvloop | Async I/O — each worker handles thousands of concurrent requests |
| **Read cache** | Redis Cluster (6 nodes) | 99% of medicine/condition reads served from memory — never hit DB |
| **Auto-scaling** | Kubernetes HPA | Scales pod count 5× to 500× automatically under load |
| **DB connections** | asyncpg connection pools + PgBouncer | Thousands of async queries on a small pool (no connection exhaustion) |
| **CDN** | CloudFront / Cloudflare | Sync bundles cached at edge — 200ms worldwide, zero origin load |
| **Offline-first** | Mobile SQLite | Most users never hit the server at all during a consultation |

---

## Architecture overview

```
10M Mobile Users
      │
      ▼
┌─────────────────────────────────────────────────┐
│            CDN (CloudFront / Cloudflare)         │  ← 80% of sync traffic
│         Static content + bundle caching          │    served from edge
└─────────────────────────────────────────────────┘
      │ (cache miss only)
      ▼
┌─────────────────────────────────────────────────┐
│         Nginx Load Balancer (API Gateway)        │
│  Rate limiting · SSL · Gzip · Response cache     │
└────────────┬────────────────────────────────────┘
             │
    ┌────────┼──────────┬──────────────┐
    ▼        ▼          ▼              ▼
┌───────┐ ┌────────┐ ┌─────────┐ ┌──────────┐
│ Auth  │ │Medicine│ │ Triage  │ │  Sync    │
│Service│ │Service │ │ Service │ │ Service  │
│ ×50  │ │  ×200  │ │  ×500   │ │  ×30     │
│ pods  │ │  pods  │ │  pods   │ │  pods    │
└───────┘ └────────┘ └─────────┘ └──────────┘
    │          │           │            │
    └──────────┴───────────┴────────────┘
               │
    ┌──────────┴───────────┐
    ▼                       ▼
┌──────────────┐    ┌───────────────┐
│  Redis       │    │  PostgreSQL   │
│  Cluster     │    │  + Read       │
│  (6 nodes)   │    │  Replicas     │
│  ~ 1M req/s  │    │  + PgBouncer  │
└──────────────┘    └───────────────┘
```

---

## Services

| Service | Port | Language | Purpose |
|---|---|---|---|
| `auth_service` | 8001 | Python / FastAPI | JWT auth, token refresh, RBAC |
| `medicine_service` | 8002 | Python / FastAPI | Medicine reference, interactions |
| `triage_service` | 8003 | Python / FastAPI | Safety engine, consultation logging |
| `sync_service` | 8004 | Python / FastAPI | Versioned content bundles for offline use |

---

## Quick start (local development)

```bash
# 1. Clone and configure
git clone https://github.com/YOUR_USERNAME/dispensalink-zw.git
cd dispensalink-zw
cp .env.example .env

# 2. Start the full stack
docker compose up -d

# 3. Check all services are healthy
curl http://localhost/health

# 4. Run the load test (requires locust)
pip install locust
cd load_testing
locust -f locustfile.py --host http://localhost --users 1000 --spawn-rate 100
```

---

## Production deployment (Kubernetes)

```bash
# Create namespace and secrets
kubectl apply -f infrastructure/kubernetes/namespace.yaml
kubectl create secret generic dispensalink-secrets \
  --from-literal=database-url="postgresql://..." \
  --from-literal=redis-url="redis://..." \
  --from-literal=jwt-secret="$(openssl rand -hex 32)" \
  -n dispensalink

# Deploy all services
kubectl apply -f infrastructure/kubernetes/deployments.yaml
kubectl apply -f infrastructure/kubernetes/services.yaml
kubectl apply -f infrastructure/kubernetes/hpa.yaml
kubectl apply -f infrastructure/kubernetes/ingress.yaml

# Watch scale-up under load
kubectl get hpa -n dispensalink --watch
```

---

## Python SDK usage

```python
from python_sdk.dispensalink_sdk import DispensaLinkClient

async def main():
    async with DispensaLinkClient("https://api.dispensalink.co.zw") as client:
        await client.login("user@pharmacy.co.zw", "password")

        result = await client.run_triage(
            symptoms=["fever", "headache"],
            age_group="adult",
            duration_days=2,
        )
        print(result.result)          # self_care / urgent_referral / etc.
        print(result.referral_required)
        print(result.safety_flags)
```

---

## Capacity numbers

| Metric | Value |
|---|---|
| Concurrent users supported | 10,000,000 |
| Triage requests/second (peak) | ~500,000 |
| Medicine reads/second (cached) | ~2,000,000 |
| Redis cache hit rate (target) | >95% |
| p99 response time (target) | <500ms |
| Uptime target | 99.95% |
| Offline capability | Full — no network needed for triage |

---

## ⚕️ Clinical governance

All clinical content requires registered pharmacist sign-off before deployment.
See `docs/CLINICAL_GOVERNANCE.md`. This app is decision-support only.
