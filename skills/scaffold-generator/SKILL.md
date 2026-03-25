---
name: scaffold-generator
description: Generate a complete BeeAI multi-agent system project from a specification. Use this skill whenever someone wants to scaffold, bootstrap, or create a new multi-agent project. Triggers on "create a multi-agent system", "scaffold agents", "generate project", "new BeeAI project", "bootstrap agent system", or any request to create a starting-point project with a specified number of agents, their names, descriptions, and MCP tools. Always use this skill when the user provides agent specs and wants a ready-to-run project generated.
---

# Scaffold Generator Skill

Generates a complete, ready-to-run BeeAI multi-agent system project from a specification. This is the meta-skill — it creates new projects using the same template structure as this repository.

## When to Use

Use when a user provides:
- Number of agents
- Name and short description for each agent
- MCP tools each agent should use

And wants a complete project structure generated.

## Input Specification Format

The user provides a spec either conversationally or as structured input. Normalize it to this format before generating:

```yaml
project_name: "my-agent-system"
llm_model: "ollama:granite3.3:8b"
agents:
  - name: "agent-name"
    role: "Short Role Title"
    description: "What this agent does"
    custom_tools:
      - name: "tool_name"
        description: "What the tool does"
        parameters:
          - name: "param1"
            type: "str"
            description: "What this param is"
    mcp_servers:
      - name: "Server Name"
        transport: "stdio"
        command: "npx -y @org/mcp-server"
        env_var: "API_KEY_NAME"
```

## Generation Process

Run the generator script, passing the spec:

```bash
python scripts/generate.py --spec spec.yaml --output /path/to/output
```

Or, if calling programmatically from the orchestrator:

```python
from skills.scaffold_generator.scripts.generate import generate_project

generate_project(spec_dict, output_dir="/path/to/output")
```

## What Gets Generated

The script produces a complete project directory:

```
{project_name}/
├── README.md                    # Full documentation
├── requirements.txt             # Python dependencies
├── .env.example                 # All required env vars
├── main.py                      # Orchestrator with dynamic skill loading
├── core/
│   ├── __init__.py
│   ├── skill_loader.py          # Dynamic SKILL.md parser + agent builder
│   └── config.py                # Centralized configuration
└── skills/
    ├── {agent-1-name}/
    │   └── SKILL.md             # Claude Skill format
    ├── {agent-2-name}/
    │   └── SKILL.md
    └── ...
```

Each generated SKILL.md follows the Claude Skill format:
- YAML frontmatter with `name` and `description`
- Markdown body with agent identity, instructions, custom tools, MCP tools, requirements, examples

## Key Design Decisions

1. **Skills as SKILL.md** — Not Python files. Each agent is defined declaratively in a Claude Skill. The `skill_loader.py` reads and parses these at runtime.
2. **Dynamic loading** — The orchestrator scans `skills/` at startup, parses every SKILL.md, and builds RequirementAgents automatically.
3. **Ollama by default** — All generated projects default to `ollama:granite3.3:8b`. Change via `BEEAI_LLM_MODEL` env var.
4. **MCP optional** — MCP servers are configured but gracefully skipped if env vars are missing.

## Validation

After generation, the script validates:
- Every skill has a valid SKILL.md with required frontmatter (name, description)
- The orchestrator can parse all skills without errors
- requirements.txt includes all needed packages

## Example Usage

User says: "Create a 3-agent system with a Coder agent that uses GitHub MCP, a Reviewer agent with no MCP tools, and a PM agent that uses Slack MCP."

The skill normalizes this to a spec and generates the full project.

## Reference: Supported MCP Servers

See `references/mcp_servers.md` for the full list of known MCP servers with their transport, command, and required env vars.
