# NexusAI Intern Challenge

A telecom AI support system across four tasks: async message handling, database design, parallel data fetching, and escalation logic.

---

## Project Structure

```
nexusai-intern-challenge/
├── task1/        handler.py          — AI Message Handler
├── task2/        db.py               — Database Schema & Repository
├── task3/        fetcher.py          — Parallel Data Fetcher
├── task4/        escalation.py       — Escalation Decision Engine
│                 test_escalation.py  — pytest test suite
├── ANSWERS.md                        — Written design questions
├── requirements.txt
└── README.md
```

---

## Setup

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

---

## Running Each Task

### Task 1 — AI Message Handler
```bash
export ANTHROPIC_API_KEY=your_key_here
python task1/handler.py
```
Runs three demo messages across voice, chat, and whatsapp channels (including an empty-input error case).

### Task 2 — Database Schema & Repository
```bash
# View the SQL schema:
python -c "from task2.db import CREATE_TABLE_SQL; print(CREATE_TABLE_SQL)"

# Run the demo (requires PostgreSQL):
export DATABASE_URL=postgresql://user:pass@localhost:5432/nexusai
python task2/db.py
```
The `CREATE_TABLE_SQL` string at the top of `db.py` is the full schema. Run it against your PostgreSQL database to create the `call_records` table.

### Task 3 — Parallel Data Fetcher

```bash
python task3/fetcher.py
```

**Sample timing output** (actual values vary due to randomized latency):

```
============================================================
SEQUENTIAL FETCH
============================================================
2026-03-05 10:00:01 [INFO] [SEQUENTIAL] Starting sequential fetch for +1-555-123-4567
2026-03-05 10:00:01 [WARNING] [SEQUENTIAL] Billing fetch failed: Billing system timed out   ← (10% chance)
2026-03-05 10:00:01 [INFO] [SEQUENTIAL] Done in 847.3ms | complete=False

============================================================
PARALLEL FETCH
============================================================
2026-03-05 10:00:02 [INFO] [PARALLEL] Starting parallel fetch for +1-555-123-4567
2026-03-05 10:00:02 [INFO] [PARALLEL] Done in 374.1ms | complete=True

============================================================
  Sequential : 847.3ms
  Parallel   : 374.1ms
  Speedup    : 2.27x
============================================================
```

**Why this matters:** Sequential fetch blocks each call until the previous one completes — total time is the sum of all latencies (~450–1050ms). Parallel fetch using `asyncio.gather()` fires all three requests simultaneously — total time collapses to the slowest single request (~100–400ms). In a real call center handling thousands of concurrent calls, this difference directly translates to customer wait time and infrastructure cost.

The billing fetch has a **10% random chance of raising `TimeoutError`**. `return_exceptions=True` in `gather()` ensures one failed fetch doesn't crash the others. The result is a `CustomerContext` with `data_complete=False` and `billing_data=None` — handled gracefully downstream by the escalation engine.

### Task 4 — Escalation Decision Engine

```bash
pytest task4/ -v
```

**Expected output:**
```
task4/test_escalation.py::test_rule1_low_confidence             PASSED
task4/test_escalation.py::test_rule2_angry_customer             PASSED
task4/test_escalation.py::test_rule3_repeat_complaint           PASSED
task4/test_escalation.py::test_rule4_service_cancellation       PASSED
task4/test_escalation.py::test_rule5_vip_overdue_billing        PASSED
task4/test_escalation.py::test_rule6_incomplete_data_low_confidence PASSED
task4/test_escalation.py::test_edge_no_escalation_all_clear     PASSED
task4/test_escalation.py::test_edge_rule4_overrides_high_confidence PASSED
task4/test_escalation.py::test_edge_vip_not_overdue_no_escalation PASSED

9 passed in 0.12s
```

---

## Conflict Resolution — When Rules Conflict

**What happens when two rules produce contradictory signals?** For example: confidence is 0.90 (well above the 0.65 threshold) but intent is `service_cancellation`.

In this system, **Rule 4 wins unconditionally.** The rules are evaluated in strict priority order, and `service_cancellation` is checked first — before confidence, sentiment, or anything else. This is a deliberate design choice, not an oversight.

The reasoning: confidence and sentiment scores are probabilistic estimates from ML models. They can be wrong. Cancellation intent is a binary, high-stakes business event where the cost of a false negative (AI tries to handle it, customer churns) vastly outweighs the cost of a false positive (human takes over, call takes 2 minutes longer). Rule 4 is a hard business rule, not an inference — it encodes a policy decision that belongs to the product team, not the model.

More broadly, the rule priority order reflects a deliberate hierarchy: **absolute business rules > safety thresholds > behavioral signals > contextual data quality**. If two rules at the same tier conflict (e.g., Rule 1 and Rule 6 both fire), the first matching rule's reason is returned — but both conditions are logged so downstream analysis can detect compounding risk patterns.
