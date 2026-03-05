"""
Task 2 — Database Schema & CallRecordRepository
PostgreSQL schema + async Python class for reading/writing call records.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Optional
import asyncpg


# ==============================================================================
# SQL: CREATE TABLE
# ==============================================================================

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS call_records (
    id              BIGSERIAL PRIMARY KEY,
    customer_phone  VARCHAR(20)     NOT NULL,
    channel         VARCHAR(20)     NOT NULL CHECK (channel IN ('voice', 'whatsapp', 'chat')),
    transcript      TEXT            NOT NULL,
    ai_response     TEXT            NOT NULL,
    outcome         VARCHAR(20)     NOT NULL CHECK (outcome IN ('resolved', 'escalated', 'failed')),
    confidence      NUMERIC(4, 3)   NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    csat_score      SMALLINT        CHECK (csat_score >= 1 AND csat_score <= 5),  -- nullable: collected post-call
    intent          VARCHAR(100),
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    duration_secs   INTEGER         NOT NULL CHECK (duration_secs >= 0)
);

-- Index 1: customer_phone + created_at (DESC)
-- WHY: The most common query is "get recent interactions for this phone number."
-- Without this index, every lookup would full-scan the entire table. The composite
-- index serves both the WHERE clause on phone and the ORDER BY created_at DESC.
CREATE INDEX IF NOT EXISTS idx_call_records_phone_time
    ON call_records (customer_phone, created_at DESC);

-- Index 2: created_at (DESC)
-- WHY: Analytical queries (e.g., "worst-performing intents in last 7 days") always
-- filter by time window first. A standalone time index lets Postgres do an index scan
-- instead of a full-table sequential scan when grouping across all customers.
CREATE INDEX IF NOT EXISTS idx_call_records_created_at
    ON call_records (created_at DESC);

-- Index 3: intent + outcome
-- WHY: The resolution-rate analytics query (get_low_resolution_intents) groups by intent
-- and filters/counts by outcome. This covering index lets Postgres satisfy that query
-- from the index alone without touching the heap (index-only scan).
CREATE INDEX IF NOT EXISTS idx_call_records_intent_outcome
    ON call_records (intent, outcome);
"""


# ==============================================================================
# Python Repository Class
# ==============================================================================

class CallRecordRepository:
    """
    Async repository for reading and writing call_records rows.
    Uses asyncpg with parameterized queries only — no f-string SQL injection risks.
    """

    def __init__(self, dsn: str):
        """
        Args:
            dsn: PostgreSQL connection string, e.g.
                 "postgresql://user:pass@localhost:5432/nexusai"
        """
        self.dsn = dsn
        self._pool: Optional[asyncpg.Pool] = None

    async def connect(self):
        """Initialize the connection pool."""
        self._pool = await asyncpg.create_pool(self.dsn, min_size=2, max_size=10)

    async def close(self):
        """Close the connection pool."""
        if self._pool:
            await self._pool.close()

    async def _ensure_pool(self):
        if not self._pool:
            raise RuntimeError("Repository not connected. Call await repo.connect() first.")

    async def save(self, call_data: dict) -> int:
        """
        Insert a new call record into the database.

        Args:
            call_data: dict with keys matching call_records columns:
                - customer_phone (str)
                - channel (str): 'voice' | 'whatsapp' | 'chat'
                - transcript (str)
                - ai_response (str)
                - outcome (str): 'resolved' | 'escalated' | 'failed'
                - confidence (float)
                - duration_secs (int)
                - csat_score (int|None, optional)
                - intent (str|None, optional)

        Returns:
            The new record's id (int).
        """
        await self._ensure_pool()
        sql = """
            INSERT INTO call_records (
                customer_phone, channel, transcript, ai_response,
                outcome, confidence, csat_score, intent, duration_secs
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            RETURNING id
        """
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                sql,
                call_data["customer_phone"],
                call_data["channel"],
                call_data["transcript"],
                call_data["ai_response"],
                call_data["outcome"],
                float(call_data["confidence"]),
                call_data.get("csat_score"),
                call_data.get("intent"),
                int(call_data["duration_secs"]),
            )
        return row["id"]

    async def get_recent(self, phone: str, limit: int = 5) -> list:
        """
        Fetch the most recent call records for a given phone number.

        Args:
            phone: Customer phone number.
            limit: Max number of records to return (default 5).

        Returns:
            List of dicts representing call_records rows.
        """
        await self._ensure_pool()
        sql = """
            SELECT
                id, customer_phone, channel, transcript, ai_response,
                outcome, confidence, csat_score, intent, created_at, duration_secs
            FROM call_records
            WHERE customer_phone = $1
            ORDER BY created_at DESC
            LIMIT $2
        """
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(sql, phone, limit)
        return [dict(row) for row in rows]


# ==============================================================================
# Analytics Query: Lowest Resolution Rate by Intent (last 7 days)
# ==============================================================================

LOW_RESOLUTION_QUERY = """
SELECT
    intent,
    COUNT(*)                                                        AS total_interactions,
    ROUND(
        SUM(CASE WHEN outcome = 'resolved' THEN 1 ELSE 0 END)::NUMERIC
        / NULLIF(COUNT(*), 0), 3
    )                                                               AS resolution_rate,
    ROUND(AVG(csat_score)::NUMERIC, 2)                             AS avg_csat
FROM call_records
WHERE
    intent IS NOT NULL
    AND created_at >= NOW() - INTERVAL '7 days'
GROUP BY intent
HAVING COUNT(*) >= 5          -- ignore intents with fewer than 5 samples (statistically weak)
ORDER BY resolution_rate ASC  -- worst performers first
LIMIT 5;
"""


async def get_low_resolution_intents(pool: asyncpg.Pool) -> list[dict]:
    """
    Return the top 5 intent types with the lowest resolution rate in the last 7 days,
    along with their average CSAT score.

    Args:
        pool: An active asyncpg connection pool.

    Returns:
        List of dicts with keys: intent, total_interactions, resolution_rate, avg_csat.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(LOW_RESOLUTION_QUERY)
    return [dict(row) for row in rows]


# ==============================================================================
# Demo usage
# ==============================================================================

if __name__ == "__main__":
    import os

    async def demo():
        dsn = os.environ.get(
            "DATABASE_URL",
            "postgresql://postgres:password@localhost:5432/nexusai"
        )

        repo = CallRecordRepository(dsn)
        await repo.connect()

        # Save a sample call
        record_id = await repo.save({
            "customer_phone": "+1-555-000-1234",
            "channel": "chat",
            "transcript": "My internet is down since yesterday.",
            "ai_response": "I'm sorry to hear that. Let me check your line status...",
            "outcome": "resolved",
            "confidence": 0.87,
            "duration_secs": 142,
            "csat_score": 4,
            "intent": "troubleshoot_connectivity",
        })
        print(f"Saved record id={record_id}")

        # Fetch recent records
        records = await repo.get_recent("+1-555-000-1234", limit=3)
        print(f"Recent records: {records}")

        await repo.close()

    asyncio.run(demo())
