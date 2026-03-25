# BeeAI Multi-Agent System — Architecture & Setup Guide

> Version 1.0 · March 2026
> Template for production-grade multi-agent systems

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Architecture](#2-architecture)
3. [Component Deep Dive](#3-component-deep-dive)
4. [Security & Guardrails](#4-security--guardrails)
5. [Observability](#5-observability)
6. [Evaluation Framework](#6-evaluation-framework)
7. [Setup Guide](#7-setup-guide)
8. [Configuration Reference](#8-configuration-reference)
9. [Extending the System](#9-extending-the-system)
10. [Scaffold Generator](#10-scaffold-generator)
11. [Troubleshooting](#11-troubleshooting)

---

## 1. System Overview

This template implements a **multi-agent orchestration system** using the BeeAI Framework (Linux Foundation, open-source). Four specialized agents collaborate through a central orchestrator, each defined as a declarative **Claude Skill** (SKILL.md) and loaded dynamically at runtime.

### Design Principles

- **Declarative agents** — Defined in SKILL.md files (YAML + markdown), not Python classes
- **Dynamic loading** — Agents discovered and built at startup from the skills/ directory
- **Lazy MCP** — External tool connections deferred until the agent actually needs them
- **Per-agent LLMs** — Each agent can run on a different model (Granite local, Claude remote, etc.)
- **Guardrails by default** — Input validation, output sanitization, PII redaction, and destructive-action confirmation built into every agent
- **Observable** — OpenTelemetry tracing with Arize Phoenix, Jaeger, LangFuse, or any OTLP backend
- **Testable** — Per-skill evaluations with expectations, heuristic and LLM-as-judge grading

### Technology Stack

| Layer | Technology |
|-------|-----------|
| Agent Framework | BeeAI Framework 0.1.x (Python) |
| Agent Pattern | RequirementAgent + HandoffTool |
| Default LLM | Ollama + IBM Granite 3.3 (8B, local) |
| MCP Protocol | Model Context Protocol (Anthropic) |
| Observability | OpenTelemetry + OpenInference |
| Trace Viewer | Arize Phoenix (Docker) |
| Skill Format | Claude Skill (SKILL.md + tools.py) |

---

## 2. Architecture

### High-Level Flow

```
                          ┌─────────────────┐
                          │   User Request    │
                          └────────┬─────────┘
                                   │
                    ┌──────────────▼──────────────┐
                    │    core/observability.py      │
                    │  OpenTelemetry + BeeAI        │
                    │  Instrumentor (if enabled)    │
                    └──────────────┬──────────────┘
                                   │
                    ┌──────────────▼──────────────┐
                    │    Orchestrator Agent         │
                    │                              │
                    │  • ThinkTool (forced step 1)  │
                    │  • HandoffTool × N agents     │
                    │  • GlobalTrajectoryMiddleware  │
                    │  • LLM: ollama:granite3.3:8b  │
                    └──────────────┬──────────────┘
                                   │
              ┌────────────────────┼────────────────────┐
              │                    │                     │
    ┌─────────▼─────────┐ ┌──────▼───────┐ ┌──────────▼─────────┐
    │  core/skill_loader │ │              │ │                    │
    │                    │ │   ...more    │ │   ...more          │
    │  1. parse_skill_md │ │   agents     │ │   agents           │
    │  2. load_tools     │ │              │ │                    │
    │  3. lazy_mcp       │ └──────────────┘ └────────────────────┘
    │  4. guardrails     │
    │  5. resolve_llm    │
    │  6. build agent    │
    └────────────────────┘
```

### Agent Anatomy

Each agent is assembled from its skill folder:

```
skills/research-agent/
├── SKILL.md              → parse_skill_md()        → {name, role, instructions, guardrails}
├── tools.py              → load_tools_from_skill()  → [@tool functions]
└── evals/evals.json      → discover_evals()         → [test cases]
                            │
                            ▼
                       ┌─────────────────────────────────┐
                       │  RequirementAgent                │
                       │                                  │
                       │  LLM: resolve_llm_model()        │
                       │  Tools:                          │
                       │    [0] ThinkTool (forced step 1)  │
                       │    [1] summarize_search_results   │
                       │    [2] extract_document_facts     │
                       │    [3] verify_claim               │
                       │    [4] LazyMCPTool(brave_search)  │ ← no connection yet
                       │    [5] confirm_action             │ ← if confirm_destructive
                       │                                  │
                       │  Requirements (from guardrails):  │
                       │    • ThinkTool forced at step 1   │
                       │    • max_invocations per tool     │
                       │    • confirm_action after sends   │
                       │                                  │
                       │  Guardrails:                      │
                       │    • InputGuard (pattern filter)  │
                       │    • OutputGuard (PII redaction)  │
                       │    • ToolCallRateLimiter          │
                       └─────────────────────────────────┘
```

### Data Flow (Single Request)

```
1. User: "Search for latest BeeAI release"
2. Orchestrator.ThinkTool → "This is a research task → hand off to research_agent"
3. HandoffTool(research_agent) →
   a. InputGuard.validate(query) → OK
   b. research_agent.ThinkTool → "I should search the web first"
   c. research_agent.LazyMCPTool(brave_search) →
      i.  First call: connect to MCP server (npx brave-search-mcp)
      ii. Discover brave_web_search tool
      iii. Delegate search query
      iv. Cache connection for next call
   d. research_agent.summarize_search_results(results)
   e. OutputGuard.sanitize(response) → redact any PII/credentials
4. Response flows back through orchestrator to user

All steps emit OpenTelemetry spans if OTEL_ENABLED=true
```

---

## 3. Component Deep Dive

### 3.1 Dynamic Skill Loader (`core/skill_loader.py`)

The skill loader is the core engine. It transforms declarative SKILL.md files into live RequirementAgent instances.

**Pipeline:**

| Step | Function | Input | Output |
|------|----------|-------|--------|
| 1 | `discover_skills()` | `skills/` directory | List of skill paths |
| 2 | `parse_skill_md()` | SKILL.md file | Metadata dict (name, role, instructions, llm_model, guardrails) |
| 3 | `resolve_llm_model()` | Metadata | LLM model string |
| 4 | `load_tools_from_skill()` | tools.py | List of @tool functions |
| 5 | `create_lazy_mcp_tools()` | MCP table from body | List of LazyMCPTool proxies |
| 6 | `parse_guardrails_from_skill()` | Guardrails section | GuardrailConfig |
| 7 | `build_requirements_from_guardrails()` | Config + tools | ConditionalRequirements |
| 8 | `RequirementAgent(...)` | All of the above | Live agent |

### 3.2 Lazy MCP (`core/lazy_mcp.py`)

LazyMCPTool implements BeeAI's `Tool` base class as a lightweight proxy:

- **At build time:** Only stores server config, name, and description (zero I/O)
- **At first invocation:** Connects to MCP server, discovers tools, caches connection
- **Thread-safe:** Uses `asyncio.Lock` for concurrent first-call scenarios
- **Fault-tolerant:** Failed connections produce a graceful error message, don't crash

Supported transports: `stdio` (npx processes), `streamable-http`, `sse`.

### 3.3 Custom Tools vs. MCP (Hybrid I/O Paradigm)

A critical distinction in this framework is how tools are utilized for execution versus context modification:

- **Custom Python Tools (`tools.py`)**: These tools function primarily as **Prompt Injectors** rather than I/O execution engines. When an agent calls a Python `@tool` (like `review_code` or `summarize_search_results`), the function returns a highly structured instruction string that is injected back into the LLM's memory. This instructs the LLM on *how* to process the data it already holds.
- **MCP Proxies (`LazyMCPTool`)**: For actual side effects (e.g., executing a web search, querying a database, interacting with Git, or sending a Slack message), agents rely entirely on connected Model Context Protocol servers. The MCP handles the strict I/O boundary.

### 3.4 Per-Agent LLM Resolution

Resolution priority (highest to lowest):

| Priority | Source | Example |
|----------|--------|---------|
| 1 | SKILL.md `llm_model` frontmatter | `llm_model: "anthropic:claude-4.6-sonnet"` |
| 2 | Env var `BEEAI_LLM_MODEL_<AGENT>` | `BEEAI_LLM_MODEL_COMMS_AGENT=anthropic:claude-4.6-sonnet` |
| 3 | Global env var `BEEAI_LLM_MODEL` | `BEEAI_LLM_MODEL=ollama:granite3.3:8b` |
| 4 | Default | `ollama:granite3.3:8b` |

This allows a cost-optimized setup: cheap local Granite for most agents, remote Claude for agents that need stronger writing or reasoning.

---

## 4. Security & Guardrails

The system uses two complementary security layers:

1. **`core/guardrails.py`** — lightweight per-skill imperative guards (input validation, PII redaction, BeeAI `ConditionalRequirement` rules)
2. **`beeai_security/`** — full OWASP-aligned BeeAI middleware package (12 composable guards)

### 4.1 `beeai_security` Package — OWASP Coverage

```
User input
    ↓  PromptInjectionGuard     — LLM01/ASI01 — scans before agent sees it
Orchestrator (RequirementAgent)
    ↓  HandoffTrustGuard        — ASI02       — validates HandoffTool payloads + agent allowlist
    ↓  HmacHandoffGuard         — ASI02       — HMAC-signed payloads + replay prevention
    ↓  ExcessiveAgencyGuard     — LLM06/ASI03 — tool allowlist + action depth limits
    ↓  HumanApprovalGuard       — ASI04       — suspends irreversible actions for approval
    ↓  ToolTimeoutGuard         — ASI05       — per-tool timeout + bulkhead error isolation
Claude skill tool
    ↓  SkillIntegrityGuard      — ASI06       — SKILL.md checksum verified at startup
    ↓  MemoryGuard              — ASI07       — validates memory writes + provenance tagging
    ↓  GoalDriftGuard           — ASI08       — Jaccard-similarity alignment check
    ↓  AgentIdentityGuard       — ASI09       — per-skill scoped API key injection
    ↓  TokenBudgetGuard         — LLM10/ASI10 — session + per-call token caps
    ↓  SystemPromptLeakageGuard — LLM07       — redacts prompt leakage from output
Response to user
```

**OWASP Reference Table**

| Guard | OWASP Risk ID | Risk Name |
|-------|:---:|-------|
| `PromptInjectionGuard` | LLM01 / ASI01 | Prompt Injection |
| `HandoffTrustGuard` | ASI02 | Trust Exploitation in Multi-Agent Systems |
| `HmacHandoffGuard` | ASI02 | Trust Exploitation (payload signing) |
| `ExcessiveAgencyGuard` | LLM06 / ASI03 | Excessive Agency |
| `HumanApprovalGuard` | ASI04 | Inadequate Human Oversight |
| `ToolTimeoutGuard` | ASI05 | Agent Impact without Recovery |
| `SkillIntegrityGuard` | ASI06 | Supply Chain Compromise |
| `MemoryGuard` | ASI07 | Memory Poisoning |
| `GoalDriftGuard` | ASI08 | Emergent Agent Behavior |
| `AgentIdentityGuard` | ASI09 | Privilege Escalation |
| `TokenBudgetGuard` | LLM10 / ASI10 | Unbounded Consumption / Resource Exhaustion |
| `SystemPromptLeakageGuard` | LLM07 | System Prompt Leakage |

### 4.2 Guard Integration Points

| Guard | Where it runs |
|-------|--------------|
| `SkillIntegrityGuard` | `core/skill_loader.py` → `load_skill()` at startup |
| All others | `main.py` → `_build_security_middleware()` → attached to each `orchestrator.run()` call |

### 4.3 Configuration

**Enable HMAC signing** (optional, recommended in production):
```bash
export HANDOFF_HMAC_SECRET="your-secret-32-chars-minimum"
```

**Per-agent scoped keys** (optional, prevents privilege escalation):
```bash
export BEEAI_API_KEY_RESEARCH_AGENT="sk-ant-research-..."
export BEEAI_API_KEY_DEVOPS_AGENT="sk-ant-devops-..."
```

**Generate the skill integrity manifest** (run once after adding/modifying skills):
```bash
uv run python -c "from beeai_security import SkillIntegrityGuard; SkillIntegrityGuard.generate_manifest('skills')"
```

### 4.4 Legacy Guardrails (`core/guardrails.py`)

The original three-layer imperative model remains active alongside `beeai_security`:

```
Layer 1: InputGuard        — blocked input patterns, length limits
Layer 2: ConditionalReqs   — ThinkTool forced step 1, max_invocations, confirm_action
Layer 3: OutputGuard       — PII redaction, credential blocking, length truncation
```

These are configured per-skill in the `## Guardrails` section of SKILL.md:

```markdown
## Guardrails

- **redact_pii**: true
- **max_tool_calls**: 10
- **confirm_destructive**: true
- **blocked_input_pattern**: `(?i)send\s+(spam|phishing)`
```

### 4.5 Testing Security Guards

```bash
# Run beeai_security test suite
uv run pytest beeai_security/tests/ -v

# Run specific guard test
uv run pytest beeai_security/tests/test_prompt_injection.py -v

# Run with coverage
uv run pytest beeai_security/tests/ --cov=beeai_security --cov-report=term-missing
```

---

## 5. Observability

### 5.1 Instrumentation Stack

```
┌───────────────────────────────────────┐
│  BeeAI Framework                       │
│  (agents, tools, models, workflows)    │
└───────────────┬───────────────────────┘
                │  auto-instrumented by
                ▼
┌───────────────────────────────────────┐
│  openinference-instrumentation-beeai   │
│  (patches BeeAI at import time)        │
└───────────────┬───────────────────────┘
                │  emits spans via
                ▼
┌───────────────────────────────────────┐
│  OpenTelemetry SDK                     │
│  TracerProvider + SpanProcessor        │
└───────────────┬───────────────────────┘
                │  exports to
                ▼
┌───────────────────────────────────────┐
│  OTLP Collector                        │
│  (Phoenix / Jaeger / LangFuse / etc.)  │
└───────────────────────────────────────┘
```

### 5.2 What Gets Traced

| Component | Span Attributes |
|-----------|----------------|
| Agent runs | Start/stop time, input prompt, output response, agent name |
| Tool calls | Tool name, input params, return values, duration, errors |
| LLM inference | Model name, token usage, temperature, latency |
| HandoffTool | Source agent, target agent, delegation context |
| LazyMCPTool | First-connection timing, tool discovery, delegation |
| Guardrails | Input validation pass/fail, output redaction count |

### 5.3 Critical: Initialization Order

```python
# main.py — MUST be this order
from core.observability import setup_observability, is_otel_enabled
if is_otel_enabled():
    setup_observability()     # ← patches BEFORE BeeAI import

from beeai_framework...       # ← now fully instrumented
```

### 5.4 Supported Backends

| Backend | Endpoint | Docker Compose |
|---------|----------|:---:|
| Arize Phoenix | `http://localhost:6006/v1/traces` | Included |
| Jaeger | `http://localhost:4318/v1/traces` | — |
| LangFuse | `https://cloud.langfuse.com/api/public/otel/v1/traces` | — |
| LangSmith | See LangSmith docs | — |

### 5.5 Console Trajectory

Independently of OTLP export, `GlobalTrajectoryMiddleware` prints real-time execution traces to the console showing tool calls, LLM inferences, and handoffs with indentation for the call stack.

---

## 6. Evaluation Framework

### 6.1 Structure

```
skills/research-agent/evals/
└── evals.json      ← test cases with expectations

eval_output/
└── eval_results.json  ← generated by run_evals.py
```

### 6.2 evals.json Schema

```json
{
  "skill_name": "research-agent",
  "evals": [
    {
      "id": 1,
      "prompt": "Search for the latest BeeAI release notes",
      "expected_output": "Summary with version numbers",
      "expectations": [
        "Agent uses ThinkTool before searching",
        "Response cites at least one source"
      ]
    }
  ]
}
```

### 6.3 Grading Modes

| Mode | Command | How It Works |
|------|---------|-------------|
| Heuristic | `python run_evals.py` | Keyword matching (fast, no extra LLM) |
| LLM-as-judge | `python run_evals.py --judge ollama:granite3.3:8b` | Sends prompt+output+expectation to judge model |

### 6.4 Coverage

4 skills × 3 eval cases × 4-6 expectations = **44 total expectations**.

---

## 7. Setup Guide

### 7.1 Prerequisites

| Tool | Purpose | Install |
|------|---------|---------|
| Python 3.11+ | Runtime | System package manager |
| Ollama | Local LLM inference | `curl -fsSL https://ollama.ai/install.sh \| sh` |
| Docker (optional) | Arize Phoenix for traces | Docker Desktop |
| Node.js (optional) | MCP servers via npx | System package manager |

### 7.2 Step-by-Step Installation

```bash
# 1. Clone the template
git clone <repo-url> my-agent-system
cd my-agent-system

# 2. Pull the LLM model
ollama pull granite3.3:8b
ollama serve  # if not already running

# 3. Create Python virtual environment
python -m venv .venv
source .venv/bin/activate

# 4. Install dependencies
pip install -r requirements.txt

# 5. Configure environment
cp .env.example .env
# Edit .env with any MCP API keys you need

# 6. Run
python main.py

# 7. (Optional) Enable observability
docker compose up -d                   # Start Phoenix
OTEL_ENABLED=true python main.py       # Run with tracing
open http://localhost:6006             # View traces

# 8. (Optional) Run evaluations
python run_evals.py                    # Heuristic grading
python run_evals.py --judge ollama:granite3.3:8b  # LLM grading
```

### 7.3 Verification Checklist

```
[ ] ollama list shows granite3.3:8b
[ ] python main.py starts without errors
[ ] "agents" command lists 4 agents
[ ] Simple query routes to correct agent
[ ] run_evals.py --dry-run shows all test cases
[ ] (Optional) docker compose up -d → Phoenix at :6006
[ ] (Optional) OTEL_ENABLED=true shows "📡 OpenTelemetry enabled" at startup
```

---

## 8. Configuration Reference

### 8.1 Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `BEEAI_LLM_MODEL` | `ollama:granite3.3:8b` | Global LLM model |
| `BEEAI_LLM_MODEL_<AGENT>` | — | Per-agent LLM override |
| `BRAVE_API_KEY` | — | Brave Search MCP |
| `GMAIL_MCP_URL` | — | Gmail MCP |
| `GCAL_MCP_URL` | — | Google Calendar MCP |
| `SLACK_MCP_URL` | — | Slack MCP |
| `AWS_ACCESS_KEY_ID` | — | AWS IAC MCP |
| `AWS_SECRET_ACCESS_KEY` | — | AWS IAC MCP |
| `AWS_DEFAULT_REGION` | `us-east-1` | AWS region |
| `OTEL_ENABLED` | `false` | Enable OpenTelemetry |
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` | `http://localhost:6006/v1/traces` | OTLP endpoint |
| `OTEL_SERVICE_NAME` | `masbeeaifrmwork` | Service name in traces |
| `OTEL_BATCH_EXPORT` | `true` | Batch (prod) vs simple (dev) export |

### 8.2 SKILL.md Frontmatter Fields

| Field | Required | Description |
|-------|:---:|-------------|
| `name` | Yes | Skill identifier (kebab-case) |
| `description` | Yes | When to trigger (used for routing) |
| `llm_model` | No | Per-agent LLM override |

### 8.3 SKILL.md Body Conventions

| Section | Purpose | Parsed By |
|---------|---------|-----------|
| `## Agent Identity` | Role and Name | `parse_skill_md()` |
| `## Instructions for the Agent` | System prompt | `parse_skill_md()` |
| `## Custom Tools` | Documentation | Human reference |
| `## MCP Tools` | Server config table | `create_lazy_mcp_tools()` |
| `## Guardrails` | Security config | `parse_guardrails_from_skill()` |

---

## 9. Extending the System

### 9.1 Adding a New Agent

1. Create `skills/my-agent/SKILL.md` with YAML frontmatter
2. Add `skills/my-agent/tools.py` with `@tool` functions
3. Add `skills/my-agent/evals/evals.json` with test cases
4. Restart — auto-discovered

### 9.2 Adding an MCP Server to an Agent

1. Add a row to the `## MCP Tools` table in the skill's SKILL.md
2. Add the env var to `.env`
3. Restart — lazy proxy is created, connects on first use

### 9.3 Changing an Agent's LLM

Option A: SKILL.md frontmatter `llm_model: "anthropic:claude-4.6-sonnet"`
Option B: Env var `BEEAI_LLM_MODEL_MY_AGENT=ollama:granite4:micro`

### 9.4 Adding Custom Guardrails

Add or modify the `## Guardrails` section in the skill's SKILL.md, or edit defaults in `core/guardrails.py` → `DEFAULT_GUARDRAILS`.

---

## 10. Scaffold Generator

Generate entirely new MAS projects from a YAML spec:

```bash
python skills/scaffold-generator/scripts/generate.py \
    --spec example-spec.yaml --output ./new-project
```

The generator produces a complete project with: main.py, core/, skills/ (with SKILL.md + tools.py for each agent), requirements.txt, .env.example, and README.md.

See `example-spec.yaml` for the specification format.

---

## 11. Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| "No agents loaded" | skills/ empty or SKILL.md missing | Check `ls skills/*/SKILL.md` |
| "Connection refused" on Ollama | Ollama not running | `ollama serve` |
| MCP tool returns "unavailable" | Env var not set | Check `.env`, set API key |
| Agent loops forever | Missing ConditionalRequirement | Check guardrails, add max_invocations |
| No traces in Phoenix | OTEL_ENABLED not set | `export OTEL_ENABLED=true` |
| "BeeAIInstrumentor not found" | Package not installed | `pip install openinference-instrumentation-beeai` |
| Per-agent LLM not working | Typo in env var name | Must be `BEEAI_LLM_MODEL_<AGENT_NAME>` (uppercase, underscores) |

---

## File Inventory (28 files)

```
masbeeaifrmwork-template/
├── main.py                                    # Orchestrator entry point
├── run_evals.py                               # Evaluation runner
├── requirements.txt                           # Python dependencies
├── .env.example                               # Environment template
├── docker-compose.yaml                        # Arize Phoenix for traces
├── example-spec.yaml                          # Scaffold generator spec
├── README.md                                  # Project README
├── ARCHITECTURE.md                            # This document
├── architecture.html                          # Visual architecture diagram
│
├── core/
│   ├── __init__.py
│   ├── config.py                              # Configuration
│   ├── skill_loader.py                        # Dynamic SKILL.md → Agent
│   ├── lazy_mcp.py                            # Lazy MCP proxy tool
│   ├── guardrails.py                          # Security & input/output guards
│   └── observability.py                       # OpenTelemetry setup
│
└── skills/
    ├── research-agent/
    │   ├── SKILL.md, tools.py, evals/
    ├── comms-agent/
    │   ├── SKILL.md, tools.py, evals/
    ├── devops-agent/
    │   ├── SKILL.md, tools.py, evals/
    ├── analyst-agent/
    │   ├── SKILL.md, tools.py, evals/
    └── scaffold-generator/
        ├── SKILL.md, scripts/, references/
```
