# ANSWERS.md — NexusAI Intern Challenge Written Design Questions

---

## Q1: Partial Transcripts — Query on partials or wait?

**Approach: Hybrid — trigger lightweight DB queries at ~1.5s of speech, full query only on utterance end.**

I would not query the database on every 200ms partial. That would fire up to 15–20 queries per second per call, most of them on meaningless fragments like "I've been" or "my inter–". That's noise, not signal.

Instead, I'd implement a debouncing layer: start a lightweight intent-classification pass after the partial transcript has been stable for ~800ms (i.e., the customer paused). This is enough to speculatively prefetch the customer's account record (CRM + billing) into a short-lived cache — data that's needed regardless of the final intent. The full DB query (ticket history, intent-specific knowledge base lookup) fires only once the STT emits an end-of-utterance signal.

The key tradeoff is latency vs. cost. Aggressive partial querying shaves 300–500ms off perceived response time but multiplies DB load by 10x and increases billing for any pay-per-query service. The hybrid approach captures most of the latency benefit (the slow CRM fetch is already warmed) while keeping query volume sane. The one real risk is that the speculative prefetch is wasted if the customer says something completely unexpected — but since CRM data is always relevant, waste rate is low.

---

## Q2: Auto-adding CSAT ≥ 4 Resolutions to the Knowledge Base

**Problem 1: Survivorship bias and gradual drift.**

Only successful interactions get added — failures are never learned from. Over 6 months, the knowledge base will be skewed toward responses that satisfied customers who had simple problems or were already easy-going. Edge cases, angry customers, and complex multi-step issues are systematically excluded. The AI gets better at easy things and worse at hard things, but CSAT averages look fine because hard cases increasingly get escalated (and thus never scored). Prevention: require human review for any resolution that triggered at least one intermediate escalation signal, even if the final CSAT was ≥ 4. Also track resolution diversity metrics — flag if the same few response templates are dominating new additions.

**Problem 2: CSAT score gaming and semantic duplication.**

Customers often give 4–5 stars because the call ended, not because the problem is actually solved. A known bug that causes internet outages might get a CSAT of 5 when the agent says "our engineers are aware and it'll be fixed in 24 hours" — but that answer is only valid for one day. Six months later, that stale resolution is still in the knowledge base being served as authoritative guidance for a problem that no longer exists. Prevention: tag every KB entry with a TTL (time-to-live) based on its category — billing entries expire in 30 days, technical fixes in 7 days, policy answers in 90 days. Require a re-validation pass before expired entries are re-promoted.

---

## Q3: Step-by-Step AI Response to "I've been without internet for 4 days, called 3 times, want to cancel"

**Step 1 — Trigger immediate intent classification.**
The system detects multiple intent signals simultaneously: `troubleshoot_connectivity`, `repeat_complaint`, and `service_cancellation`. It also detects high-magnitude negative sentiment (-0.85 estimated).

**Step 2 — Apply escalation rules before generating any response.**
Rule 4 (service_cancellation) fires immediately. Rule 2 (angry customer) also fires. Rule 3 (repeat complaint — "called 3 times" indicates prior contacts) fires. All three rules independently mandate escalation. No further AI deliberation is needed.

**Step 3 — Generate an acknowledgment response (AI's only spoken output).**
The AI does not attempt to troubleshoot. It does not ask clarifying questions. It says:
> *"I completely understand — four days without internet and multiple calls with no resolution is genuinely unacceptable, and I'm sorry you've had to go through this. I'm connecting you right now to a senior account specialist who has the authority to fix this and discuss your account options. You will not have to repeat your story."*

This response acknowledges the duration, validates the frustration, avoids hollow apologies, and commits to a concrete next step. The "you will not have to repeat your story" line directly addresses one of the most common escalation frustrations.

**Step 4 — Package the handoff payload for the human agent.**
The AI passes to the human agent:
- Full 4-day outage timeline reconstructed from ticket history
- All 3 prior contact IDs and their outcomes
- Detected sentiment score (-0.85) and flag: `HIGH_CHURN_RISK`
- Detected intents: `repeat_complaint`, `service_cancellation`
- Customer account status (VIP flag, billing status, plan type)
- Suggested human actions: `offer_service_credit`, `escalate_outage_ticket`, `retention_flow`

---

## Q4: Most Important System Improvement — Real-Time Confidence Calibration with Outcome Feedback Loop

**The feature:** A confidence score is only useful if it's accurate. Right now, the AI outputs a confidence score at inference time, but there's no mechanism to verify whether that score was well-calibrated after the fact. I'd build a post-call calibration pipeline: after each interaction closes, the system compares the AI's stated confidence against the actual outcome (resolved / escalated / failed) and CSAT score. This data trains a lightweight calibration model (Platt scaling or isotonic regression) that wraps the raw AI confidence and adjusts it based on historical accuracy patterns per intent type and channel.

**How I'd build it:** Add a `calibration_events` table that stores `(raw_confidence, outcome, intent, channel, csat)` for every completed call. A nightly job trains the calibration layer on the last 30 days. The `should_escalate()` function receives the calibrated confidence instead of the raw one.

**How I'd measure it:** Track calibration error (Expected Calibration Error, ECE) week over week. A well-calibrated model should have ECE < 0.05 — meaning when it says 0.80 confidence, it resolves correctly ~80% of the time. Also track whether escalation rate decreases over time without CSAT degrading — that's the real business signal that the AI is getting trusted with more appropriate cases.
