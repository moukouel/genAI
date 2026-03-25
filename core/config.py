"""
Centralized Configuration
===========================
Claude LLM models are the primary backend.
Ollama is the fallback when no API key is available.

Model resolution:
  1. BEEAI_LLM_MODEL env var (explicit override)
  2. ANTHROPIC_API_KEY set → use Claude (anthropic:claude-4.6-sonnet)
  3. Fallback → Ollama (ollama:granite3.3:8b)

Per-agent overrides:
  - SKILL.md frontmatter `llm_model:` field
  - Env var BEEAI_LLM_MODEL_<AGENT_NAME>
"""

import os


# ---------------------------------------------------------------------------
# Model Catalog
# ---------------------------------------------------------------------------

# Claude models (primary) — requires ANTHROPIC_API_KEY
CLAUDE_MODELS = {
    "claude-sonnet": "anthropic:claude-4.6-sonnet",
    "claude-opus": "anthropic:claude-opus-4",
    "claude-haiku": "anthropic:claude-haiku-4",
}

# Ollama models (fallback) — local, no API key needed
OLLAMA_MODELS = {
    "granite": "ollama:granite3.3:8b",
    "granite4-micro": "ollama:granite4:micro",
    "llama3": "ollama:llama3.3",
}

# Default models per tier
PRIMARY_MODEL = "anthropic:claude-4.6-sonnet"     # Best balance of quality + cost
FALLBACK_MODEL = "ollama:granite3.3:8b"         # Local, free, no API key

# Recommended per-agent assignments (used by docs/examples)
RECOMMENDED_AGENT_MODELS = {
    "orchestrator":     "anthropic:claude-4.6-sonnet",   # Routing needs strong reasoning
    "research_agent":   "anthropic:claude-4.6-sonnet",   # Search synthesis needs quality
    "comms_agent":      "anthropic:claude-4.6-sonnet",   # Writing quality matters
    "devops_agent":     "anthropic:claude-haiku-4",    # IaC generation, cost-efficient
    "analyst_agent":    "anthropic:claude-haiku-4",    # Classification, structured output
    "code_agent":       "anthropic:claude-4.6-sonnet",   # Code review needs strong reasoning
    "database_agent":   "anthropic:claude-haiku-4",    # SQL generation, structured
    "security_agent":   "anthropic:claude-4.6-sonnet",   # Security audits need thoroughness
    "rag_agent":        "anthropic:claude-haiku-4",    # Extraction, summarization
}


# ---------------------------------------------------------------------------
# Resolution Logic
# ---------------------------------------------------------------------------

def is_anthropic_available() -> bool:
    """Check if Anthropic API key is configured."""
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def is_ollama_available() -> bool:
    """
    Check if Ollama is likely available.
    Simple heuristic: check if OLLAMA_HOST is set or assume localhost.
    """
    # If user explicitly set an Ollama model, assume it's available
    model = os.getenv("BEEAI_LLM_MODEL", "")
    if model.startswith("ollama:"):
        return True
    # Otherwise, it's a fallback — we'll try it and let BeeAI handle errors
    return True


def get_llm_model() -> str:
    """
    Resolve the global LLM model.

    Priority:
      1. BEEAI_LLM_MODEL env var (explicit user choice)
      2. ANTHROPIC_API_KEY is set → Claude Sonnet 4
      3. Fallback → Ollama Granite 3.3
    """
    # 1. Explicit override
    explicit = os.getenv("BEEAI_LLM_MODEL")
    if explicit:
        return explicit

    # 2. Claude available → use it
    if is_anthropic_available():
        return PRIMARY_MODEL

    # 3. Fallback to Ollama
    return FALLBACK_MODEL


def get_llm_provider() -> str:
    """Return the active provider name for display."""
    model = get_llm_model()
    if model.startswith("anthropic:"):
        return "Anthropic Claude"
    elif model.startswith("ollama:"):
        return "Ollama (local)"
    elif model.startswith("openai:"):
        return "OpenAI"
    elif model.startswith("watsonx:"):
        return "IBM watsonx"
    return "Unknown"


def get_env(key: str, default: str = "") -> str:
    """Get an environment variable with a default."""
    return os.getenv(key, default)
