"""
Task 3 — Parallel Data Fetcher
Demonstrates async parallelism for fetching customer data from multiple systems.
Sequential vs parallel comparison with real timing measurements.
"""

import asyncio
import logging
import random
import time
from dataclasses import dataclass
from typing import Optional

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)


# ==============================================================================
# Mock Data Fetchers (simulate real service latency)
# ==============================================================================

async def fetch_crm(phone: str) -> dict:
    """
    Simulates a CRM system lookup (200–400ms latency).
    Returns account info for the customer.
    """
    delay = random.uniform(0.200, 0.400)
    await asyncio.sleep(delay)
    return {
        "source": "crm",
        "phone": phone,
        "customer_id": f"CUST-{abs(hash(phone)) % 100000:05d}",
        "name": "Jordan Ellis",
        "account_status": "active",
        "plan": "NexusFiber 500Mbps",
        "is_vip": random.choice([True, False]),
        "account_age_days": random.randint(30, 2000),
        "fetch_time_ms": round(delay * 1000, 1),
    }


async def fetch_billing(phone: str) -> dict:
    """
    Simulates a billing system lookup (150–350ms latency).
    Has a 10% chance of raising TimeoutError.
    Returns payment status.
    """
    # 10% chance of timeout
    if random.random() < 0.10:
        await asyncio.sleep(0.150)
        raise TimeoutError(f"Billing system timed out for {phone}")

    delay = random.uniform(0.150, 0.350)
    await asyncio.sleep(delay)
    return {
        "source": "billing",
        "phone": phone,
        "balance_due": round(random.uniform(0, 450), 2),
        "is_overdue": random.choice([True, False]),
        "last_payment_date": "2026-02-01",
        "payment_method": "credit_card",
        "autopay_enabled": True,
        "fetch_time_ms": round(delay * 1000, 1),
    }


async def fetch_ticket_history(phone: str) -> dict:
    """
    Simulates a ticket/complaint history lookup (100–300ms latency).
    Returns the last 5 complaints.
    """
    delay = random.uniform(0.100, 0.300)
    await asyncio.sleep(delay)
    intents = [
        "troubleshoot_connectivity",
        "billing_dispute",
        "service_cancellation",
        "slow_speeds",
        "billing_dispute",
    ]
    tickets = [
        {
            "ticket_id": f"TKT-{random.randint(10000, 99999)}",
            "intent": intents[i],
            "status": random.choice(["resolved", "escalated"]),
            "created_at": f"2026-0{i+1}-{random.randint(1,28):02d}",
        }
        for i in range(5)
    ]
    return {
        "source": "ticket_history",
        "phone": phone,
        "tickets": tickets,
        "fetch_time_ms": round(delay * 1000, 1),
    }


# ==============================================================================
# CustomerContext Dataclass
# ==============================================================================

@dataclass
class CustomerContext:
    phone: str
    crm_data: Optional[dict]
    billing_data: Optional[dict]
    ticket_data: Optional[dict]
    data_complete: bool       # False if any source failed
    fetch_time_ms: float


# ==============================================================================
# Sequential Fetch
# ==============================================================================

async def fetch_sequential(phone: str) -> CustomerContext:
    """
    Fetch CRM, billing, and ticket data one at a time (sequential).
    Slow — total time ≈ sum of all three latencies.
    """
    start = time.perf_counter()
    logger.info("[SEQUENTIAL] Starting sequential fetch for %s", phone)

    crm_data = None
    billing_data = None
    ticket_data = None

    try:
        crm_data = await fetch_crm(phone)
    except Exception as e:
        logger.warning("[SEQUENTIAL] CRM fetch failed: %s", e)

    try:
        billing_data = await fetch_billing(phone)
    except TimeoutError as e:
        logger.warning("[SEQUENTIAL] Billing fetch failed: %s", e)

    try:
        ticket_data = await fetch_ticket_history(phone)
    except Exception as e:
        logger.warning("[SEQUENTIAL] Ticket fetch failed: %s", e)

    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
    data_complete = all(x is not None for x in [crm_data, billing_data, ticket_data])
    logger.info("[SEQUENTIAL] Done in %.1fms | complete=%s", elapsed_ms, data_complete)

    return CustomerContext(
        phone=phone,
        crm_data=crm_data,
        billing_data=billing_data,
        ticket_data=ticket_data,
        data_complete=data_complete,
        fetch_time_ms=elapsed_ms,
    )


# ==============================================================================
# Parallel Fetch
# ==============================================================================

async def fetch_parallel(phone: str) -> CustomerContext:
    """
    Fetch CRM, billing, and ticket data simultaneously using asyncio.gather().
    Fast — total time ≈ slowest single request.
    Billing TimeoutError is caught gracefully; partial data is still returned.
    """
    start = time.perf_counter()
    logger.info("[PARALLEL] Starting parallel fetch for %s", phone)

    results = await asyncio.gather(
        fetch_crm(phone),
        fetch_billing(phone),
        fetch_ticket_history(phone),
        return_exceptions=True,  # Prevents one failure from crashing all
    )

    crm_data, billing_data, ticket_data = None, None, None

    # Process CRM result
    if isinstance(results[0], Exception):
        logger.warning("[PARALLEL] CRM fetch failed: %s", results[0])
    else:
        crm_data = results[0]

    # Process Billing result
    if isinstance(results[1], Exception):
        logger.warning("[PARALLEL] Billing fetch failed: %s", results[1])
    else:
        billing_data = results[1]

    # Process Ticket result
    if isinstance(results[2], Exception):
        logger.warning("[PARALLEL] Ticket fetch failed: %s", results[2])
    else:
        ticket_data = results[2]

    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
    data_complete = all(x is not None for x in [crm_data, billing_data, ticket_data])
    logger.info("[PARALLEL] Done in %.1fms | complete=%s", elapsed_ms, data_complete)

    return CustomerContext(
        phone=phone,
        crm_data=crm_data,
        billing_data=billing_data,
        ticket_data=ticket_data,
        data_complete=data_complete,
        fetch_time_ms=elapsed_ms,
    )


# ==============================================================================
# Demo: Compare sequential vs parallel timing
# ==============================================================================

async def main():
    phone = "+1-555-123-4567"

    print("\n" + "="*60)
    print("SEQUENTIAL FETCH")
    print("="*60)
    seq_ctx = await fetch_sequential(phone)
    print(f"  fetch_time_ms : {seq_ctx.fetch_time_ms}")
    print(f"  data_complete : {seq_ctx.data_complete}")
    print(f"  crm_data      : {seq_ctx.crm_data}")
    print(f"  billing_data  : {seq_ctx.billing_data}")

    print("\n" + "="*60)
    print("PARALLEL FETCH")
    print("="*60)
    par_ctx = await fetch_parallel(phone)
    print(f"  fetch_time_ms : {par_ctx.fetch_time_ms}")
    print(f"  data_complete : {par_ctx.data_complete}")
    print(f"  crm_data      : {par_ctx.crm_data}")
    print(f"  billing_data  : {par_ctx.billing_data}")

    speedup = seq_ctx.fetch_time_ms / par_ctx.fetch_time_ms if par_ctx.fetch_time_ms else 0
    print("\n" + "="*60)
    print(f"  Sequential : {seq_ctx.fetch_time_ms:.1f}ms")
    print(f"  Parallel   : {par_ctx.fetch_time_ms:.1f}ms")
    print(f"  Speedup    : {speedup:.2f}x")
    print("="*60)


if __name__ == "__main__":
    asyncio.run(main())
