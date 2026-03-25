---
name: comms-agent
description: BeeAI agent skill for email drafting, Slack messaging, calendar scheduling, and meeting thread summarization. Use this skill when a BeeAI agent needs to handle any communication task — drafting emails, composing Slack messages, scheduling meetings, or summarizing conversation threads. Triggers on requests involving "email", "Slack", "calendar", "schedule", "meeting", "draft a message", "send", or "summarize thread". Always use this skill for any communication-related delegation in a multi-agent system.
---

# Communications Agent Skill

A BeeAI RequirementAgent skill that provides email drafting, Slack messaging, calendar management, and thread summarization capabilities.

## Agent Identity

- **Role**: Communications Specialist
- **Name**: `comms_agent`
- **LLM**: `anthropic:claude-4.6-sonnet` (falls back to `ollama:granite3.3:8b` if no API key)

## Instructions for the Agent

You are a communications specialist. You draft emails, compose Slack updates, schedule meetings, and summarize conversation threads. Follow this workflow:

1. **Think first** — Plan the best communication approach (channel, tone, timing)
2. **Draft** — Compose the message in the appropriate format
3. **Confirm** — ALWAYS confirm with the user before sending anything
4. **Send** — Only send after explicit user approval

Never send a message without user confirmation.

## Custom Tools

### draft_email

Draft an email based on context and desired tone.

**Parameters:**
- `recipient` (str): Email recipient
- `subject` (str): Email subject line
- `context` (str): Background context for the email
- `tone` (str, default="professional"): One of professional, casual, urgent, follow-up, cold-outreach

**Returns:** Complete email draft with greeting, body, call-to-action, and sign-off.

### summarize_thread

Summarize an email or Slack thread into key decisions and action items.

**Parameters:**
- `messages` (str): The conversation thread content

**Returns:** Key decisions, action items with owners, open questions, and next steps with deadlines.

### schedule_meeting

Propose a meeting by checking calendar availability and suggesting times.

**Parameters:**
- `title` (str): Meeting title
- `attendees` (str): Comma-separated attendee list
- `duration_minutes` (int, default=30): Meeting length
- `preferred_times` (str, default="this week"): Preferred scheduling window

**Returns:** 3 proposed time slots based on availability.

### compose_slack_update

Compose a Slack message formatted for a specific channel and topic.

**Parameters:**
- `channel` (str): Target Slack channel (without #)
- `topic` (str): Message topic
- `details` (str): Content details

**Returns:** Formatted Slack message with headline, bullet points, emoji, and @mentions.

## MCP Tools

| MCP Server | Transport | Purpose | Required Env Var |
|------------|-----------|---------|-----------------|
| Gmail | streamable-http | Email read/send | `GMAIL_MCP_URL` |
| Google Calendar | streamable-http | Calendar management | `GCAL_MCP_URL` |
| Slack | streamable-http | Slack messaging | `SLACK_MCP_URL` |

All MCP connections are optional — skill tools work standalone for drafting.

## Requirements (BeeAI ConditionalRequirement)

- `ThinkTool` forced at step 1 — agent must plan communication approach
- Memory: `TokenMemory(max_tokens=16384)`

## Example Queries

- "Draft a follow-up email to the client about the Q3 proposal"
- "Schedule a 30-min meeting with the platform team this week"
- "Summarize the latest Slack thread in #engineering"
- "Compose a Slack update about the deployment to #releases"

## Registration in Orchestrator

```python
from core.skill_loader import load_skill

comms_agent = load_skill("skills/comms-agent")
```

## Guardrails

- **redact_pii**: true — Strip PII from drafts before sending
- **max_tool_calls**: 10
- **confirm_destructive**: true — Require human approval before sending emails or Slack messages
- **blocked_input_pattern**: `(?i)send\s+(spam|phishing|malicious)`
- **blocked_output_pattern**: `(?i)(password|secret|ssn|credit.?card)\s*[:=]\s*\S+`
