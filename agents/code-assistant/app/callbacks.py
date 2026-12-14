"""Map remote responses to named state fields without carrying evidence across turns."""

import re

from google.genai import types

FINDINGS = (
    "github_findings",
    "stackexchange_findings",
    "bug_findings",
    "manual_findings",
    "salesforce_findings",
)


def start_turn(callback_context):
    for key in ("clean_query", *FINDINGS):
        callback_context.state[key] = ""


def capture_response_to_state(state_key: str):
    if state_key not in FINDINGS:
        raise ValueError("Unknown source")

    def capture(callback_context):
        ctx = callback_context
        ctx.state[state_key] = "No evidence returned by this source."
        for event in reversed(ctx.session.events):
            if event.author != ctx.agent_name or event.invocation_id != ctx.invocation_id:
                continue
            if event.error_message:
                ctx.state[state_key] = "Source unavailable."
                break
            if not event.content or event.partial:
                continue
            text = "\n".join(p.text for p in event.content.parts or [] if p.text and not p.thought)
            if text.strip():
                ctx.state[state_key] = text.strip()[:8000]
                break

    return capture


# This reduces accidental disclosure. Treat model output as untrusted and use
# only approved incident text in deployments connected to external search.
_PRIVATE = re.compile(
    r"(?i)\b(?:password|secret|token|bearer|api[_-]?key)\b|"
    r"[\w.+-]+@[\w.-]+|\b(?:\d{1,3}\.){3}\d{1,3}\b|https?://|"
    r"\b(?:ADR|BUG)-\d+\b|\b[A-Za-z0-9_-]{36,}\b"
)


def public_query(value: str) -> str:
    text = " ".join(value.split())
    if not text or text == "PREFERENCES_ONLY" or _PRIVATE.search(text):
        return ""
    return text[:200]


def clean_query_context(ctx, _agent_name, convert):
    """Never replay the ADK session history or attachments to a public source."""
    text = public_query(ctx.session.state.get("clean_query", ""))
    if not text:
        return [], None
    return [convert(types.Part.from_text(text=text))], None


def current_question(ctx, _agent_name, convert):
    """Forward only the current user text to the two trusted internal specialists."""
    parts = ctx.user_content.parts if ctx.user_content else []
    text = "\n".join(p.text for p in parts if p.text and not p.thought)[:3000]
    return ([convert(types.Part.from_text(text=text))] if text else []), None


def skip_unsearchable(callback_context):
    """Skip external lookups for unsafe terms and preference-only turns."""
    query = callback_context.state.get("clean_query", "")
    if not public_query(query):
        return types.Content(
            role="model",
            parts=[types.Part.from_text(text="No shareable technical terms. Search skipped.")],
        )
    return None
