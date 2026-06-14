"""
Kafka producer for audit events.
Fire-and-forget — never blocks the API response.
aiokafka sends async; falls back to no-op if Kafka unavailable.
"""
import json, logging
from typing import Optional
try:
    from aiokafka import AIOKafkaProducer
    HAS_KAFKA = True
except ImportError:
    HAS_KAFKA = False

from ..core.config import settings

logger = logging.getLogger(__name__)
_producer: Optional[object] = None


async def get_producer():
    global _producer
    if not HAS_KAFKA:
        return None
    if _producer is None:
        _producer = AIOKafkaProducer(
            bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
            value_serializer=lambda v: json.dumps(v).encode(),
            compression_type="gzip",
            acks="1",              # Leader ack — balance durability vs speed
            linger_ms=5,           # Batch for 5ms — improves throughput
            batch_size=65536,      # 64KB batches
        )
        await _producer.start()
    return _producer


async def publish_triage_event(event: dict) -> None:
    try:
        producer = await get_producer()
        if producer:
            await producer.send(settings.KAFKA_TOPIC_TRIAGE, event)
    except Exception as e:
        logger.warning(f"Kafka publish failed (non-fatal): {e}")


async def publish_audit_log(log: dict) -> None:
    try:
        producer = await get_producer()
        if producer:
            await producer.send(settings.KAFKA_TOPIC_AUDIT, log)
    except Exception as e:
        logger.warning(f"Kafka audit log failed (non-fatal): {e}")
