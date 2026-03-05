"""
Task 1 — AI Message Handler
Async function that handles customer messages via Anthropic API.
"""

import asyncio
import time
from dataclasses import dataclass
from typing import Optional
import anthropic

ANTHROPIC_TIMEOUT = 10  # seconds
RATE_LIMIT_RETRY_DELAY = 2  # seconds

SYSTEM_PROMPT = """You are a telecom customer support agent for NexusTel — a major telecommunications provider.

Your role is to resolve customer issues quickly, empathetically, and accurately. You handle problems related to:
- Internet outages and connectivity issues
- Billing disputes and payment questions
- Service upgrades, downgrades, and cancellations
- Device troubleshooting and account management

CRITICAL BEHAVIOR RULES:
1. Always acknowledge the customer's frustration before offering solutions. Never jump straight to technical steps.
2. Be specific — never give vague answers like "please check your connection." Reference real troubleshooting steps.
3. If you cannot resolve an issue with certainty, say so honestly and offer escalation to a human agent.
4. Never promise refunds, SLAs, or compensation without saying a supervisor must approve it.
5. For cancellation requests: acknowledge the intent, express genuine concern, and ask one clarifying question before escalating.

TONE:
- Calm, professional, and human — not robotic or scripted-sounding.
- Use the customer's actual problem in your response, not generic phrases.
- Show you understood what they said.

CONFIDENCE:
At the end of your response, on a new line, output exactly this format:
CONFIDENCE: 0.85
SUGGESTED_ACTION: troubleshoot_connectivity
(Replace values with your actual assessment. Suggested actions: troubleshoot_connectivity, escalate_to_human, process_billing, schedule_callback, resolve_account, service_cancellation_review)
"""


@dataclass
class MessageResponse:
    response_text: str
    confidence: float
    suggested_action: str
    channel_formatted_response: str
    error: Optional[str]


def _format_for_channel(text: str, channel: str) -> str:
    """Format the response text based on the channel requirements."""
    if channel == "voice":
        # Strip any markdown, keep it conversational and short
        clean = text.replace("*", "").replace("#", "").replace("\n\n", " ").replace("\n", " ")
        sentences = clean.split(". ")
        # Voice: max 2 sentences
        voice_text = ". ".join(sentences[:2]).strip()
        if not voice_text.endswith("."):
            voice_text += "."
        return voice_text

    elif channel == "whatsapp":
        # WhatsApp supports basic formatting — keep it concise with emojis OK
        lines = text.split("\n")
        cleaned = [line.strip() for line in lines if line.strip()]
        return "\n".join(cleaned)

    else:  # chat
        # Full response as-is
        return text


def _parse_ai_output(raw_text: str) -> tuple[str, float, str]:
    """Extract response_text, confidence, and suggested_action from model output."""
    confidence = 0.75
    suggested_action = "escalate_to_human"
    response_text = raw_text

    lines = raw_text.strip().split("\n")
    body_lines = []
    for line in lines:
        if line.startswith("CONFIDENCE:"):
            try:
                confidence = float(line.split(":")[1].strip())
            except (ValueError, IndexError):
                pass
        elif line.startswith("SUGGESTED_ACTION:"):
            suggested_action = line.split(":")[1].strip()
        else:
            body_lines.append(line)

    response_text = "\n".join(body_lines).strip()
    return response_text, confidence, suggested_action


async def handle_message(
    customer_message: str,
    customer_id: str,
    channel: str,
) -> MessageResponse:
    """
    Handle a customer message asynchronously via Anthropic API.

    Args:
        customer_message: The raw message from the customer.
        customer_id: Unique identifier for the customer.
        channel: One of "voice", "whatsapp", "chat".

    Returns:
        MessageResponse dataclass with structured AI response.
    """
    # Validate channel
    valid_channels = {"voice", "whatsapp", "chat"}
    if channel not in valid_channels:
        return MessageResponse(
            response_text="",
            confidence=0.0,
            suggested_action="error",
            channel_formatted_response="",
            error=f"Invalid channel '{channel}'. Must be one of: {valid_channels}",
        )

    # Error case (c): empty or whitespace-only input
    if not customer_message or not customer_message.strip():
        return MessageResponse(
            response_text="",
            confidence=0.0,
            suggested_action="request_clarification",
            channel_formatted_response="",
            error="Empty or whitespace-only message received. No API call made.",
        )

    # Build channel-aware user prompt
    channel_instruction = {
        "voice": "CHANNEL: voice — Your response MUST be 2 sentences maximum. No bullet points. Speak naturally.",
        "whatsapp": "CHANNEL: whatsapp — Keep it concise, mobile-friendly. You may use line breaks.",
        "chat": "CHANNEL: chat — You may give a thorough response with structure if needed.",
    }[channel]

    user_prompt = f"{channel_instruction}\nCustomer ID: {customer_id}\nCustomer message: {customer_message}"

    client = anthropic.AsyncAnthropic()

    async def call_api() -> str:
        response = await asyncio.wait_for(
            client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=500,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            ),
            timeout=ANTHROPIC_TIMEOUT,
        )
        return response.content[0].text

    # Error case (a) & (b): timeout and rate limit handling
    raw_text = None
    try:
        raw_text = await call_api()
    except asyncio.TimeoutError:
        return MessageResponse(
            response_text="",
            confidence=0.0,
            suggested_action="escalate_to_human",
            channel_formatted_response="",
            error=f"API timeout after {ANTHROPIC_TIMEOUT} seconds.",
        )
    except anthropic.RateLimitError:
        # Error case (b): retry once after 2 seconds
        await asyncio.sleep(RATE_LIMIT_RETRY_DELAY)
        try:
            raw_text = await call_api()
        except anthropic.RateLimitError:
            return MessageResponse(
                response_text="",
                confidence=0.0,
                suggested_action="escalate_to_human",
                channel_formatted_response="",
                error="API rate limit exceeded. Retry failed after 2 seconds.",
            )
        except asyncio.TimeoutError:
            return MessageResponse(
                response_text="",
                confidence=0.0,
                suggested_action="escalate_to_human",
                channel_formatted_response="",
                error="API timeout on retry after rate limit.",
            )
    except anthropic.APIError as e:
        return MessageResponse(
            response_text="",
            confidence=0.0,
            suggested_action="escalate_to_human",
            channel_formatted_response="",
            error=f"API error: {str(e)}",
        )

    # Parse AI output
    response_text, confidence, suggested_action = _parse_ai_output(raw_text)

    # Format for channel
    channel_formatted_response = _format_for_channel(response_text, channel)

    return MessageResponse(
        response_text=response_text,
        confidence=confidence,
        suggested_action=suggested_action,
        channel_formatted_response=channel_formatted_response,
        error=None,
    )


# Demo / manual test
if __name__ == "__main__":
    import json

    async def demo():
        test_cases = [
            {
                "customer_message": "My internet has been down for 3 days and nobody is helping me!",
                "customer_id": "CUST-001",
                "channel": "chat",
            },
            {
                "customer_message": "What's my bill this month?",
                "customer_id": "CUST-002",
                "channel": "voice",
            },
            {
                "customer_message": "   ",  # empty
                "customer_id": "CUST-003",
                "channel": "whatsapp",
            },
        ]

        for tc in test_cases:
            print(f"\n{'='*60}")
            print(f"Channel: {tc['channel']} | Customer: {tc['customer_id']}")
            print(f"Message: {tc['customer_message']!r}")
            result = await handle_message(**tc)
            print(f"Error: {result.error}")
            print(f"Confidence: {result.confidence}")
            print(f"Suggested Action: {result.suggested_action}")
            print(f"Channel Response:\n{result.channel_formatted_response}")

    asyncio.run(demo())
