"""
Task 4 — Pytest test suite for should_escalate()
Run: pytest task4/ -v
"""

import sys
import os
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from task3.fetcher import CustomerContext
from task4.escalation import should_escalate


# ==============================================================================
# Helpers: build CustomerContext fixtures
# ==============================================================================

def make_context(
    is_vip: bool = False,
    is_overdue: bool = False,
    data_complete: bool = True,
    ticket_intents: list[str] = None,
) -> CustomerContext:
    """Helper to build a CustomerContext for tests."""
    crm_data = {
        "customer_id": "CUST-TEST",
        "is_vip": is_vip,
        "account_status": "active",
    }
    billing_data = {
        "balance_due": 150.00 if is_overdue else 0.00,
        "is_overdue": is_overdue,
    }
    tickets = [{"intent": i, "status": "resolved"} for i in (ticket_intents or [])]
    ticket_data = {"tickets": tickets}

    return CustomerContext(
        phone="+1-555-000-0000",
        crm_data=crm_data,
        billing_data=billing_data,
        ticket_data=ticket_data,
        data_complete=data_complete,
        fetch_time_ms=200.0,
    )


# ==============================================================================
# Rule tests
# ==============================================================================

def test_rule1_low_confidence():
    """
    Rule 1: Confidence below 0.65 triggers escalation with reason 'low_confidence'.
    This matters because a low-confidence AI response risks giving the customer
    wrong information — a human is always safer when the AI is uncertain.
    """
    ctx = make_context()
    escalate, reason = should_escalate(ctx, confidence_score=0.60, sentiment_score=0.0, intent="billing_inquiry")
    assert escalate is True
    assert reason == "low_confidence"


def test_rule2_angry_customer():
    """
    Rule 2: Sentiment below -0.6 triggers escalation with reason 'angry_customer'.
    A highly distressed customer is unlikely to accept an AI response — escalating
    to a human preserves the relationship and avoids further frustration.
    """
    ctx = make_context()
    escalate, reason = should_escalate(ctx, confidence_score=0.90, sentiment_score=-0.8, intent="billing_inquiry")
    assert escalate is True
    assert reason == "angry_customer"


def test_rule3_repeat_complaint():
    """
    Rule 3: Same intent appearing 3+ times in ticket history triggers escalation
    with reason 'repeat_complaint'. A recurring issue that wasn't resolved by
    previous AI interactions must be reviewed by a human — the AI's approach
    clearly isn't working for this customer.
    """
    ctx = make_context(ticket_intents=["slow_speeds", "slow_speeds", "slow_speeds", "billing_dispute"])
    escalate, reason = should_escalate(ctx, confidence_score=0.90, sentiment_score=0.0, intent="slow_speeds")
    assert escalate is True
    assert reason == "repeat_complaint"


def test_rule4_service_cancellation():
    """
    Rule 4: Intent 'service_cancellation' always escalates, even with high confidence
    and positive sentiment. Cancellation is a retention-critical moment — only a
    trained human agent should handle it. There are no exceptions.
    """
    ctx = make_context()
    escalate, reason = should_escalate(ctx, confidence_score=0.99, sentiment_score=0.9, intent="service_cancellation")
    assert escalate is True
    assert reason == "service_cancellation"


def test_rule5_vip_overdue_billing():
    """
    Rule 5: VIP customer + overdue billing triggers escalation with reason 'vip_billing_overdue'.
    VIP customers have higher churn risk and lifetime value. A billing issue combined
    with VIP status warrants a human touch to prevent losing a high-value account.
    """
    ctx = make_context(is_vip=True, is_overdue=True)
    escalate, reason = should_escalate(ctx, confidence_score=0.90, sentiment_score=0.0, intent="billing_inquiry")
    assert escalate is True
    assert reason == "vip_billing_overdue"


def test_rule6_incomplete_data_low_confidence():
    """
    Rule 6: data_complete=False AND confidence < 0.80 triggers escalation with
    reason 'incomplete_data_low_confidence'. Without full customer context, the AI
    is missing critical data (billing status, account info) needed to respond
    accurately. Below 0.80 confidence makes this a dangerous combination.
    """
    ctx = make_context(data_complete=False)
    escalate, reason = should_escalate(ctx, confidence_score=0.75, sentiment_score=0.0, intent="billing_inquiry")
    assert escalate is True
    assert reason == "incomplete_data_low_confidence"


# ==============================================================================
# Edge case tests
# ==============================================================================

def test_edge_no_escalation_all_clear():
    """
    Edge case: All values are in the safe zone — no rule fires.
    Tests the happy path where the AI should handle the conversation without
    human intervention. All thresholds must be passed cleanly.
    """
    ctx = make_context(is_vip=False, is_overdue=False, data_complete=True)
    escalate, reason = should_escalate(ctx, confidence_score=0.95, sentiment_score=0.2, intent="account_inquiry")
    assert escalate is False
    assert reason == ""


def test_edge_rule4_overrides_high_confidence():
    """
    Edge case: service_cancellation always escalates even when confidence=0.99
    and sentiment=+0.9 (happy customer). Rule 4 is an absolute business rule —
    it must not be bypassable by high confidence or positive sentiment. This
    verifies that Rule 4 is evaluated before all other rules.
    """
    ctx = make_context(is_vip=False, is_overdue=False, data_complete=True)
    escalate, reason = should_escalate(
        ctx,
        confidence_score=0.99,
        sentiment_score=0.9,
        intent="service_cancellation"
    )
    assert escalate is True
    assert reason == "service_cancellation"


def test_edge_vip_not_overdue_no_escalation():
    """
    Edge case: VIP customer but billing is NOT overdue — Rule 5 should NOT fire.
    Both conditions (VIP AND overdue) must be true simultaneously. This verifies
    that VIP status alone does not trigger escalation, preventing unnecessary
    handoffs for high-value customers with clean accounts.
    """
    ctx = make_context(is_vip=True, is_overdue=False)
    escalate, reason = should_escalate(ctx, confidence_score=0.90, sentiment_score=0.1, intent="account_inquiry")
    assert escalate is False
    assert reason == ""
