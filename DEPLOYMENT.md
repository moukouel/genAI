# Deployment Guide

This guide covers deploying the BeeAI multi-agent system in production environments.

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Docker Deployment](#2-docker-deployment)
3. [Systemd Service (Bare Metal / VM)](#3-systemd-service)
4. [AWS Deployment](#4-aws-deployment)
5. [Environment Configuration](#5-environment-configuration)
6. [Health Checks](#6-health-checks)
7. [Monitoring & Alerting](#7-monitoring--alerting)
8. [Security Hardening](#8-security-hardening)
9. [Scaling](#9-scaling)
10. [Rollback](#10-rollback)

---

## 1. Prerequisites

| Component | Required | Notes |
|-----------|:---:|-------|
| Python 3.11+ | Yes | Runtime |
| Ollama | Yes (if using local LLM) | `ollama pull granite3.3:8b` |
| Docker + Compose | Recommended | For containerized deployment + Phoenix |
| Node.js 18+ | If using MCP | MCP servers run via `npx` |
| AWS CLI | If deploying to AWS | For ECS/Fargate |

## 2. Docker Deployment

### 2.1 Dockerfile

Create this at the project root:

```dockerfile
FROM python:3.12-slim

WORKDIR /app

# System deps for MCP (npx)
RUN apt-get update && apt-get install -y --no-install-recommends \
    nodejs npm curl && rm -rf /var/lib/apt/lists/*

# Python deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Application code
COPY . .

# Non-root user
RUN useradd -m agent && chown -R agent:agent /app
USER agent

# Health check
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD python -c "from core.config import get_llm_model; print(get_llm_model())"

ENTRYPOINT ["python", "main.py"]
```

### 2.2 Docker Compose (Full Stack)

```yaml
# docker-compose.prod.yaml
services:
  agent:
    build: .
    env_file: .env
    environment:
      - OTEL_ENABLED=true
      - OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://phoenix:6006/v1/traces
      - OTEL_BATCH_EXPORT=true
      - OTEL_SERVICE_NAME=masbeeaifrmwork-prod
    depends_on:
      - phoenix
      - ollama
    restart: unless-stopped

  ollama:
    image: ollama/ollama:latest
    ports:
      - "11434:11434"
    volumes:
      - ollama-data:/root/.ollama
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
    restart: unless-stopped

  phoenix:
    image: arizephoenix/phoenix:latest
    ports:
      - "6006:6006"
      - "4318:4318"
    volumes:
      - phoenix-data:/data
    restart: unless-stopped

volumes:
  ollama-data:
  phoenix-data:
```

### 2.3 Deploy

```bash
# Build and start
docker compose -f docker-compose.prod.yaml up -d --build

# Pull Ollama model (first time only)
docker exec -it $(docker compose ps -q ollama) ollama pull granite3.3:8b

# View logs
docker compose -f docker-compose.prod.yaml logs -f agent

# Stop
docker compose -f docker-compose.prod.yaml down
```

## 3. Systemd Service

For bare-metal or VM deployments (Ubuntu/Debian):

### 3.1 Install

```bash
# Clone and setup
cd /opt
git clone <repo-url> masbeeaifrmwork
cd masbeeaifrmwork

python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env with production values
```

### 3.2 Systemd Unit File

```ini
# /etc/systemd/system/masbeeaifrmwork.service
[Unit]
Description=BeeAI Multi-Agent System
After=network.target ollama.service
Wants=ollama.service

[Service]
Type=simple
User=beeai
Group=beeai
WorkingDirectory=/opt/masbeeaifrmwork
EnvironmentFile=/opt/masbeeaifrmwork/.env
ExecStart=/opt/masbeeaifrmwork/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal

# Security hardening
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/masbeeaifrmwork/eval_output
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

### 3.3 Enable and Start

```bash
# Create service user
sudo useradd -r -s /bin/false beeai
sudo chown -R beeai:beeai /opt/masbeeaifrmwork

# Enable and start
sudo systemctl daemon-reload
sudo systemctl enable masbeeaifrmwork
sudo systemctl start masbeeaifrmwork

# Check status
sudo systemctl status masbeeaifrmwork
sudo journalctl -u masbeeaifrmwork -f
```

## 4. AWS Deployment

### 4.1 ECS Fargate

```bash
# Build and push container
aws ecr create-repository --repository-name masbeeaifrmwork
aws ecr get-login-password | docker login --username AWS --password-stdin <account>.dkr.ecr.<region>.amazonaws.com

docker build -t masbeeaifrmwork .
docker tag masbeeaifrmwork:latest <account>.dkr.ecr.<region>.amazonaws.com/masbeeaifrmwork:latest
docker push <account>.dkr.ecr.<region>.amazonaws.com/masbeeaifrmwork:latest
```

ECS Task Definition (key settings):

```json
{
  "family": "masbeeaifrmwork",
  "cpu": "1024",
  "memory": "4096",
  "networkMode": "awsvpc",
  "containerDefinitions": [
    {
      "name": "agent",
      "image": "<account>.dkr.ecr.<region>.amazonaws.com/masbeeaifrmwork:latest",
      "essential": true,
      "environment": [
        {"name": "BEEAI_LLM_MODEL", "value": "ollama:granite3.3:8b"},
        {"name": "OTEL_ENABLED", "value": "true"}
      ],
      "secrets": [
        {"name": "BRAVE_API_KEY", "valueFrom": "arn:aws:secretsmanager:..."},
        {"name": "AWS_ACCESS_KEY_ID", "valueFrom": "arn:aws:secretsmanager:..."}
      ],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/masbeeaifrmwork",
          "awslogs-region": "<region>",
          "awslogs-stream-prefix": "agent"
        }
      }
    }
  ]
}
```

### 4.2 EC2 with Ollama (GPU)

For local LLM inference on AWS:

```bash
# Launch g5.xlarge (NVIDIA A10G) with Ubuntu 22.04 Deep Learning AMI
# Install Ollama
curl -fsSL https://ollama.ai/install.sh | sh
ollama pull granite3.3:8b

# Clone and run
git clone <repo-url> /opt/masbeeaifrmwork
cd /opt/masbeeaifrmwork
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# Run as systemd service (see Section 3)
```

### 4.3 Using Bedrock Instead of Ollama

To use AWS Bedrock instead of local Ollama, no GPU instance needed:

```bash
# .env
BEEAI_LLM_MODEL=watsonx:ibm/granite-3-8b-instruct
# or use Anthropic via Bedrock:
# BEEAI_LLM_MODEL=anthropic:claude-4.6-sonnet
```

## 5. Environment Configuration

### 5.1 Production .env

```bash
# === LLM ===
BEEAI_LLM_MODEL=ollama:granite3.3:8b

# === Per-agent LLM overrides (optional) ===
# BEEAI_LLM_MODEL_COMMS_AGENT=anthropic:claude-4.6-sonnet
# ANTHROPIC_API_KEY=sk-ant-xxx

# === MCP Keys ===
BRAVE_API_KEY=BSA-xxx
# GMAIL_MCP_URL=https://gmail.mcp.claude.com/mcp
# AWS_ACCESS_KEY_ID=AKIAxxx
# AWS_SECRET_ACCESS_KEY=xxx
# AWS_DEFAULT_REGION=us-east-1

# === beeai_security — HMAC handoff signing (ASI02) ===
# Generate with: python3 -c "import secrets; print(secrets.token_hex(32))"
HANDOFF_HMAC_SECRET=<generate-32-byte-hex-secret>

# === beeai_security — Per-agent scoped API keys (ASI09) ===
# Each agent gets its own key to prevent privilege escalation.
# Key format: BEEAI_API_KEY_<AGENT_NAME_UPPER>
# BEEAI_API_KEY_RESEARCH_AGENT=sk-ant-research-xxx
# BEEAI_API_KEY_DEVOPS_AGENT=sk-ant-devops-xxx
# BEEAI_API_KEY_COMMS_AGENT=sk-ant-comms-xxx
# BEEAI_API_KEY_ANALYST_AGENT=sk-ant-analyst-xxx

# === Observability ===
OTEL_ENABLED=true
OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://phoenix:6006/v1/traces
OTEL_SERVICE_NAME=masbeeaifrmwork-prod
OTEL_ENVIRONMENT=production
OTEL_BATCH_EXPORT=true
```

### 5.2 Secrets Management

Never commit `.env` to git. Use:

| Platform | Method |
|----------|--------|
| AWS | Secrets Manager + ECS secrets |
| Docker | Docker secrets or env_file |
| Kubernetes | K8s Secrets + env injection |
| Bare metal | File permissions (chmod 600 .env) |

## 6. Health Checks

```python
# Simple health check script: healthcheck.py
import sys
try:
    from core.config import get_llm_model
    from core.skill_loader import discover_skills
    model = get_llm_model()
    skills = discover_skills("skills")
    assert len(skills) >= 4, f"Expected 4+ skills, found {len(skills)}"
    print(f"OK: model={model}, skills={len(skills)}")
    sys.exit(0)
except Exception as e:
    print(f"FAIL: {e}")
    sys.exit(1)
```

## 7. Monitoring & Alerting

### 7.1 OpenTelemetry Metrics to Watch

| Metric | Alert Threshold | Meaning |
|--------|----------------|---------|
| Agent run duration | > 60s | Agent stuck or LLM slow |
| Tool error rate | > 10% | MCP server or tool issues |
| LLM token usage | > 16K/request | Context window pressure |
| MCP connection failures | > 3 consecutive | External service down |
| Guardrail blocks | > 5/hour | Possible abuse or misconfiguration |

### 7.2 `beeai_security` Guard Alerts

All guards raise `beeai_security.SecurityError` with structured fields (`guard`, `reason`, `owasp_ref`) — log these for SIEM ingestion.

| Guard | Event to Alert On | Severity |
|-------|------------------|----------|
| `PromptInjectionGuard` | Any `SecurityError` raised | **High** — possible attack |
| `HandoffTrustGuard` | Handoff to unknown agent rejected | **High** — misconfiguration or intrusion |
| `HmacHandoffGuard` | Signature mismatch or replay detected | **Critical** — active tampering |
| `ExcessiveAgencyGuard` | Call count or depth limit exceeded | **Medium** — runaway agent |
| `HumanApprovalGuard` | Action denied / approval timeout | Info — expected in normal ops |
| `ToolTimeoutGuard` | Timeout on same tool > 3×/hour | **Medium** — tool performance issue |
| `SkillIntegrityGuard` | Checksum mismatch at startup | **Critical** — supply chain tampering |
| `MemoryGuard` | Write blocked by injection pattern | **High** — possible memory poisoning |
| `GoalDriftGuard` | Drift detected mid-run | **High** — emergent misalignment |
| `AgentIdentityGuard` | Shared global key detected | **High** — privilege escalation risk |
| `TokenBudgetGuard` | Session > 80% of limit (warn) · > 100% | Warn / **Critical** |
| `SystemPromptLeakageGuard` | Leakage pattern found in output | **Medium** — review system prompts |

### 7.2 Log Monitoring

```bash
# Systemd
journalctl -u masbeeaifrmwork -f --grep="ERROR\|WARN\|⚠️\|❌"

# Docker
docker compose logs -f agent | grep -E "ERROR|WARN|⚠️|❌"
```

## 8. Security Hardening

### 8.1 Checklist

**Infrastructure**
```
[ ] .env has chmod 600, not committed to git
[ ] API keys stored in secrets manager (not env file) in production
[ ] Non-root user in Docker container
[ ] Network egress restricted to known MCP server domains
[ ] OTEL endpoint is internal (not exposed to internet)
```

**Legacy Guardrails (`core/guardrails.py`)**
```
[ ] PII redaction ON for customer-facing agents (check SKILL.md ## Guardrails)
[ ] confirm_destructive ON for agents that send/deploy
[ ] Input and output length limits configured per skill
[ ] Run: uv run pytest tests/test_guardrails.py before every deploy
```

**`beeai_security` Middleware (run before every deploy)**
```
[ ] HANDOFF_HMAC_SECRET set in production secrets (min 32 bytes, not default)
[ ] Per-agent BEEAI_API_KEY_<AGENT> keys configured (AgentIdentityGuard, ASI09)
[ ] Skill integrity manifest generated after any SKILL.md / tools.py change:
      uv run python -c "from beeai_security import SkillIntegrityGuard; SkillIntegrityGuard.generate_manifest('skills')"
[ ] Manifest file committed to repo: skills/.integrity/checksums.json
[ ] HumanApprovalGuard.irreversible_tools reviewed — confirm list matches prod tools
[ ] TokenBudgetGuard session/per-call limits tuned to production workload
[ ] Run full guard test suite: uv run pytest beeai_security/tests/ -v
[ ] Run full test suite: uv run pytest tests/ beeai_security/tests/ -v
```

### 8.2 Network Policies (Docker)

```yaml
# Restrict agent container to only reach Ollama, Phoenix, and MCP servers
networks:
  internal:
    driver: bridge
    internal: true   # No internet access
  mcp:
    driver: bridge   # Internet for MCP npx
```

## 9. Scaling

### 9.1 Horizontal Scaling

The orchestrator is stateless (memory is per-request). Scale horizontally by running multiple instances behind a load balancer.

### 9.2 LLM Scaling

| Strategy | When |
|----------|------|
| Ollama on GPU VM | Low latency, full control |
| Multiple Ollama replicas | Higher throughput |
| Bedrock / Anthropic API | No GPU management, pay-per-token |
| Mixed (Ollama + API) | Use per-agent LLM overrides |

## 10. Rollback

```bash
# Docker
docker compose -f docker-compose.prod.yaml down
docker tag masbeeaifrmwork:previous masbeeaifrmwork:latest
docker compose -f docker-compose.prod.yaml up -d

# Systemd
cd /opt/masbeeaifrmwork
git checkout <previous-tag>
sudo systemctl restart masbeeaifrmwork
```

Always run `python run_evals.py` after deployment to verify agent behavior hasn't regressed.
