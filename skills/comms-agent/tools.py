"""
Custom tools for comms-agent skill.
Loaded dynamically by core/skill_loader.py at runtime.
"""

from beeai_framework.tools import tool
from beeai_framework.tools.types import StringToolOutput


@tool
def draft_email(recipient: str, subject: str, context: str, tone: str = "professional") -> StringToolOutput:
    """Draft an email based on context and desired tone.
    Tone options: professional, casual, urgent, follow-up, cold-outreach."""
    return StringToolOutput(
        result=(
            f"Draft email to {recipient} with subject '{subject}' "
            f"in a {tone} tone.\n\n"
            f"Context: {context}\n\n"
            "Include: greeting, body with key points, clear call-to-action, sign-off."
        )
    )


@tool
def summarize_thread(messages: str) -> StringToolOutput:
    """Summarize an email or Slack thread into key decisions and action items."""
    return StringToolOutput(
        result=(
            f"Summarize this conversation thread:\n{messages}\n\n"
            "Extract: 1) Key decisions made, 2) Action items with owners, "
            "3) Open questions, 4) Next steps with deadlines."
        )
    )


@tool
def schedule_meeting(
    title: str,
    attendees: str,
    duration_minutes: int = 30,
    preferred_times: str = "this week",
) -> StringToolOutput:
    """Propose a meeting by checking calendar availability and suggesting times."""
    return StringToolOutput(
        result=(
            f"Schedule meeting '{title}' with {attendees} for {duration_minutes} min. "
            f"Preferred window: {preferred_times}. "
            "Check calendar availability and propose 3 time slots."
        )
    )


@tool
def compose_slack_update(channel: str, topic: str, details: str) -> StringToolOutput:
    """Compose a Slack message formatted for a specific channel and topic."""
    return StringToolOutput(
        result=(
            f"Compose a Slack message for #{channel} about '{topic}'.\n"
            f"Details: {details}\n\n"
            "Format with: brief headline, bullet points for key info, "
            "relevant emoji, and @mentions if needed."
        )
    )
