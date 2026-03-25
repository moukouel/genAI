# BeeAI Multi-Agent System Template

A production-ready template for building multi-agent systems with [BeeAI Framework](https://github.com/i-am-bee/beeai-framework). Designed for use with **Claude Code** for implementation.

## Features

- **Claude Skill format** — Agents defined in SKILL.md (YAML + markdown), not Python classes
- **Dynamic loading** — Drop a skill folder → restart → auto-discovered
- **Lazy MCP** — External tool connections deferred until first use
- **Per-agent LLM** — Each agent can run a different model
- **OWASP security middleware** — `beeai_security` package covering all 10 OWASP ASI Top 10 + applicable LLM Top 10 risks via 12 composable BeeAI middleware guards
- **OpenTelemetry** — Full tracing with Arize Phoenix, Jaeger, or any OTLP backend
- **Evaluations** — Per-skill test cases with heuristic and LLM-as-judge grading
- **Tests** — pytest suite covering all core modules
- **Scaffold generator** — Generate new MAS projects from a YAML spec

## Quick Start

```bash
# Prerequisites
ollama pull granite3.3:8b

# Setup
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # for tests
cp .env.example .env

# Run
python main.py

# Test
pytest tests/ -v

# Evaluate
python run_evals.py

# Observe (optional)
docker compose up -d                  # Start Phoenix
OTEL_ENABLED=true python main.py      # Run with tracing
open http://localhost:6006            # View traces
```

## Documentation

| Document | Purpose |
|----------|---------|
| [CLAUDE.md](CLAUDE.md) | Claude Code project instructions — read this first |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Detailed architecture, component deep dives, security model |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Deployment guide: Docker, systemd, AWS ECS/EC2/Bedrock |
| [README.md](README.md) | This file — quick start and overview |

## Project Structure

```
masbeeaifrmwork/
├── CLAUDE.md                  # Claude Code instructions
├── README.md                  # Quick start
├── ARCHITECTURE.md            # Architecture deep dive
├── DEPLOYMENT.md              # Deployment guide
├── main.py                    # Orchestrator entry point
├── run_evals.py               # Evaluation runner
├── pytest.ini                 # Test configuration
├── requirements.txt           # Runtime deps
├── requirements-dev.txt       # Test deps
├── .env.example               # Environment template
├── .gitignore                 # Git ignore rules
├── docker-compose.yaml        # Arize Phoenix
├── example-spec.yaml          # Scaffold generator input
│
├── beeai_security/            # OWASP security middleware package
│   ├── __init__.py            # Public API
│   ├── _types.py              # SecurityError, ActionVerdict
│   ├── _utils.py              # redact_text, token_count_estimate
│   ├── guards/                # 12 guard implementations
│   └── tests/                 # Guard-level test suite
│
├── core/
│   ├── config.py              # Configuration
│   ├── skill_loader.py        # SKILL.md → RequirementAgent
│   ├── lazy_mcp.py            # Lazy MCP proxy tool
│   ├── guardrails.py          # Legacy imperative guardrails
│   └── observability.py       # OpenTelemetry setup
│
├── skills/
│   ├── research-agent/        # 🔍 Search, docs, facts
│   ├── comms-agent/           # 💬 Email, Slack, calendar
│   ├── devops-agent/          # ⚙️  AWS, IaC, deployments
│   ├── analyst-agent/         # 📊 Data, reports, tickets
│   └── scaffold-generator/    # 🏗️  Generate new projects
│
└── tests/
    ├── conftest.py            # Fixtures
    ├── test_config.py         # Config tests
    ├── test_skill_loader.py   # Skill parsing tests
    ├── test_guardrails.py     # Security tests
    ├── test_lazy_mcp.py       # Lazy proxy tests
    └── test_observability.py  # OTel tests
```

## Agents

| Agent | Role | MCP Tools | Guardrails |
|-------|------|-----------|-----------|
| research-agent | Web search, fact verification | Brave Search | PII redaction |
| comms-agent | Email, Slack, calendar | Gmail, GCal, Slack | PII redaction, confirm before send |
| devops-agent | AWS infra, IaC, deployments | AWS IAC | Confirm before deploy, block destructive cmds |
| analyst-agent | Data, reports, ticket classification | Filesystem | PII redaction |

## License

MIT
