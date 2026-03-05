"""
Task 4 — Escalation Decision Engine
Determines whether an AI can handle a customer interaction or a human must take over.
"""

from typing import Optional
import sys
import os

# Allow running from task3 directory directly
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from task3.fetcher import CustomerContext


def should_escalate(
    context: CustomerContext,
    confidence_score: float,
    sentiment_score: float,
    intent: str,
) -> tuple[bool, str]:
    """
    Decide whether a customer interaction should be escalated to a human agent.

    Rules are evaluated in order of priority. The first matching rule wins.
    This is intentional: some rules (e.g., service_cancellation) must be absolute
    regardless of how confident the AI is. See README for conflict reasoning.

    Args:
        context:          CustomerContext from the parallel fetcher.
        confidence_score: Float 0–1. AI certainty in its response.
        sentiment_score:  Float -1 to 1. Customer emotional tone.
        intent:           Detected intent string (e.g., "service_cancellation").

    Returns:
        (should_escalate: bool, reason: str)
        reason is empty string if no escalation.
    """

    # Rule 4: service_cancellation — always escalate, no exceptions
    # Evaluated FIRST because it's an absolute business rule. Confidence
    # and sentiment are irrelevant — a cancellation request must always
    # reach a retention-trained human agent.
    if intent == "service_cancellation":
        return True, "service_cancellation"

    # Rule 1: Low confidence
    if confidence_score < 0.65:
        return True, "low_confidence"

    # Rule 2: Angry customer (very negative sentiment)
    if sentiment_score < -0.6:
        return True, "angry_customer"

    # Rule 3: Repeat complaint — same intent 3+ times in ticket history
    if context.ticket_data:
        tickets = context.ticket_data.get("tickets", [])
        intent_count = sum(1 for t in tickets if t.get("intent") == intent)
        if intent_count >= 3:
            return True, "repeat_complaint"

    # Rule 5: VIP customer with overdue billing
    if context.crm_data and context.billing_data:
        is_vip = context.crm_data.get("is_vip", False)
        is_overdue = context.billing_data.get("is_overdue", False)
        if is_vip and is_overdue:
            return True, "vip_billing_overdue"

    # Rule 6: Incomplete data AND low-ish confidence
    if not context.data_complete and confidence_score < 0.80:
        return True, "incomplete_data_low_confidence"

    return False, ""
