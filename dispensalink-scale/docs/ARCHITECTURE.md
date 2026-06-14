# DispensaLink ZW — Scale Architecture Decision Record

## How we serve 10 million concurrent users

### The problem

10M concurrent users at ~20 requests/session = 200M active requests/day = ~2,300 RPS average, ~500,000 RPS peak (morning rush).

### Solution: 5-layer scale strategy

---

#### Layer 1 — Cloudflare CDN + WAF (handles ~60% of all traffic)

Content bundles (medicines, conditions, rules) are pre-built JSON files served from Cloudflare's 300+ global PoPs.
- Zimbabwe users hit the Johannesburg PoP (~20ms latency)
- Cache hit rate target: 95% for content bundle requests
- Zero API load for content sync after first download

#### Layer 2 — Horizontal pod autoscaling on Kubernetes

- Base: 20 FastAPI pods × 4 Uvicorn workers = 80 async processes
- Peak: HPA scales to 200 pods × 4 workers = 800 processes
- Each worker handles ~1,000 concurrent connections via async I/O
- 800 workers × 1,000 connections = 800,000 concurrent connections theoretical

#### Layer 3 — Two-level application cache

```
Request → L1 (in-process dict, 5,000 items) → L1 hit (~1ms) → Return
        → L2 (Redis Cluster, 6 nodes)       → L2 hit (~3ms) → Return + populate L1
        → L3 (PostgreSQL read replica)       → DB hit (~20ms) → Return + populate L1+L2
```

- Medicines/conditions change at most once per week → 3600s TTL
- Referral rules change at most daily → 1800s TTL
- ~95% of medicine lookups never reach the database

#### Layer 4 — PgBouncer connection pooling

PostgreSQL max connections = 1,000 (memory-limited).
800 pods × 20 pool_size = 16,000 attempted connections → crashes Postgres.

PgBouncer transaction-mode pooling:
- Pods connect to PgBouncer (supports 10,000+ connections)
- PgBouncer maintains 100 real PG connections
- A transaction takes ~5ms → each real connection serves 200 transactions/sec
- 100 connections × 200 tx/s = 20,000 transactions/second capacity

#### Layer 5 — Kafka for non-blocking audit logging

Writing audit logs synchronously adds ~20ms to every response.
Instead, the API publishes to Kafka (< 1ms) and returns.
Kafka consumers write to PostgreSQL asynchronously in batches.
- Kafka cluster: 3 brokers × 10M msgs/day = sustainable
- Consumer lag acceptable: up to 30 seconds for audit logs

---

### Database scaling

| Tier | Instance | Role |
|------|----------|------|
| Primary | db.r6g.2xlarge (8 vCPU, 64GB) | Writes only (< 5% of traffic) |
| Replica 1 | db.r6g.xlarge | API read queries |
| Replica 2 | db.r6g.xlarge | Analytics / export queries |
| PgBouncer | 2× c6g.xlarge | Connection multiplexing |

### Redis cluster sizing

6 nodes (3 primary + 3 replica), cache.r7g.xlarge (4 vCPU, 26GB each):
- ~156GB total RAM across cluster
- Estimated data size: 5GB (medicines cache + sessions + rate limit keys)
- Headroom: 30× — Redis will not be the bottleneck

### Estimated cost (AWS af-south-1, production)

| Component | Monthly USD |
|-----------|------------|
| EKS nodes (20 m6i.2xlarge) | ~$3,200 |
| RDS primary + 2 replicas | ~$2,800 |
| ElastiCache Redis (6 nodes) | ~$1,600 |
| MSK Kafka (3 brokers) | ~$900 |
| CloudFront CDN | ~$300 |
| Data transfer | ~$500 |
| **Total** | **~$9,300/month** |

Scales to $45,000/month at full 200-pod peak — cost scales with load.
