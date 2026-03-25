# CLAUDE.md

> Project instructions for Claude Code. Read this first.

## Project Overview

This is a **BeeAI multi-agent system template** — 4 specialized agents orchestrated via HandoffTool, each defined as a Claude Skill (SKILL.md + tools.py), dynamically loaded at runtime, with lazy MCP connections, per-agent LLM overrides, security guardrails, OpenTelemetry observability, and evaluations.

## Repository Layout

```
masbeeaifrmwork/
├── main.py                    # Entry point — orchestrator with dynamic skill loading
├── run_evals.py               # Evaluation runner (heuristic + LLM-as-judge)
├── pyproject.toml             # Python deps (beeai-framework, otel, etc.) — managed with uv
├── uv.lock                    # Locked dependency versions
├── .env.example               # Environment variable template
├── docker-compose.yaml        # Arize Phoenix for trace viewing
├── example-spec.yaml          # Example input for scaffold generator
├── CLAUDE.md                  # This file
├── README.md                  # User-facing docs
├── ARCHITECTURE.md            # Detailed architecture & setup guide
├── DEPLOYMENT.md              # Deployment guide (Docker, systemd, AWS)
│
├── core/                      # Framework core modules
│   ├── config.py              # get_llm_model(), get_env()
│   ├── skill_loader.py        # Parses SKILL.md → RequirementAgent at runtime
│   ├── lazy_mcp.py            # LazyMCPTool proxy (defers MCP connection to first use)
│   ├── guardrails.py          # InputGuard, OutputGuard, PII redaction, rate limiting
│   └── observability.py       # OpenTelemetry + BeeAI instrumentor setup
│
├── skills/                    # Agent skills (each is a Claude Skill)
│   ├── research-agent/        # 🔍 Web search, fact verification
│   ├── comms-agent/           # 💬 Email, Slack, calendar
│   ├── devops-agent/          # ⚙️  AWS, IaC, deployments
│   ├── analyst-agent/         # 📊 Data, reports, classification
│   ├── code-agent/            # 💻 PR review, issue triage, code gen (GitHub MCP)
│   ├── database-agent/        # 🗄️  SQL, schema ops, migrations (Filesystem MCP)
│   ├── security-agent/        # 🛡️  Audits, compliance, threat modeling (GitHub + Filesystem MCP)
│   ├── rag-agent/             # 📚 Document Q&A, summarization (Filesystem MCP)
│   └── scaffold-generator/    # Meta-skill: generates new MAS projects
│
└── tests/                     # Test suite
    ├── conftest.py            # Shared fixtures
    ├── test_config.py         # Config module tests
    ├── test_skill_loader.py   # Skill parsing + loading tests
    ├── test_guardrails.py     # Input/output guard + PII redaction tests
    ├── test_lazy_mcp.py       # Lazy proxy tool tests
    └── test_observability.py  # OTel setup tests
```

## Key Commands

```bash
# Setup
uv sync                                 # Install all deps (creates .venv automatically)
uv sync --extra dev                     # Include dev/test deps
cp .env.example .env

# Run
uv run python main.py                          # Interactive mode
uv run python main.py "your query"             # Single query
OTEL_ENABLED=true uv run python main.py        # With tracing

# Test
uv run pytest tests/ -v                        # All tests
uv run pytest tests/test_guardrails.py -v      # Specific module
uv run pytest tests/ -v --tb=short             # Concise output

# Evaluate
uv run python run_evals.py --dry-run           # Preview eval cases
uv run python run_evals.py                     # Heuristic grading
uv run python run_evals.py --judge ollama:granite3.3:8b  # LLM judge

# Scaffold new project
uv run python skills/scaffold-generator/scripts/generate.py --interactive --output ./new-project

# Observability
docker compose up -d                    # Start Phoenix
open http://localhost:6006              # View traces
```

## Architecture Essentials

1. **Claude is the primary LLM** — If `ANTHROPIC_API_KEY` is set, all agents default to `anthropic:claude-4.6-sonnet`. Ollama (`ollama:granite3.3:8b`) is the automatic fallback when no API key is configured.
2. **main.py** calls `setup_observability()` BEFORE any BeeAI imports (instrumentor patches at import time)
3. **skill_loader.py** scans `skills/*/SKILL.md`, parses frontmatter + body, imports `tools.py`, creates lazy MCP proxies, parses guardrails, resolves per-agent LLM (frontmatter > env var > Claude > Ollama fallback), builds RequirementAgent
4. **lazy_mcp.py** wraps MCP servers as lightweight Tool proxies — real connection deferred to first agent invocation
5. **guardrails.py** provides 3-layer security: InputGuard → RequirementAgent constraints → OutputGuard
6. Per-agent LLM override: SKILL.md `llm_model:` > env `BEEAI_LLM_MODEL_<AGENT>` > Claude (if key set) > Ollama fallback

## Conventions

- Skills use **kebab-case** directory names, **snake_case** for Python agent names
- SKILL.md frontmatter requires `name` and `description`; `llm_model` is optional
- Custom tools in `tools.py` use BeeAI's `@tool` decorator returning `StringToolOutput`
- Evals go in `skills/<name>/evals/evals.json` following the schema in ARCHITECTURE.md
- All MCP env vars follow pattern: `SERVICE_NAME_KEY` (e.g. `BRAVE_API_KEY`)
- Tests use pytest-asyncio for async agent tests
- No hardcoded API keys anywhere — always via env vars

## When Making Changes

- After adding a new skill: just create the folder with SKILL.md — orchestrator auto-discovers
- After changing guardrails: run `uv run pytest tests/test_guardrails.py` then `uv run python run_evals.py`
- After changing skill_loader: run `uv run pytest tests/test_skill_loader.py`
- After changing observability: verify with `OTEL_ENABLED=true uv run python main.py` + check Phoenix
- Run full test suite before committing: `uv run pytest tests/ -v`
