"""Tests for core/lazy_mcp.py"""

import os
import pytest
from core.lazy_mcp import LazyMCPTool, create_lazy_mcp_tools


class TestLazyMCPTool:
    def test_init_stores_config(self):
        proxy = LazyMCPTool(
            server_config={"command": "npx", "args": ["-y", "test-server"]},
            tool_name="test_search",
            tool_description="A test MCP tool",
        )
        assert proxy.name == "test_search"
        assert proxy.description == "A test MCP tool"
        assert proxy._connected is False
        assert proxy._real_tools is None

    def test_not_connected_at_creation(self):
        proxy = LazyMCPTool(
            server_config={"command": "npx", "args": ["-y", "test"]},
            tool_name="lazy_tool",
        )
        # No connection should have been made
        assert proxy._connected is False

    def test_has_input_schema(self):
        proxy = LazyMCPTool(
            server_config={},
            tool_name="test",
        )
        assert proxy.input_schema is not None
        assert hasattr(proxy.input_schema, "model_fields")


class TestCreateLazyMcpTools:
    def test_creates_proxies_for_stdio_servers(self, monkeypatch):
        monkeypatch.setenv("BRAVE_API_KEY", "test-key")
        meta = {
            "mcp_env_vars": ["BRAVE_API_KEY"],
            "body": "| Brave | stdio | `npx -y @anthropic-ai/brave-search-mcp-server` | `BRAVE_API_KEY` |",
        }
        proxies = create_lazy_mcp_tools(meta)
        assert len(proxies) == 1
        assert "brave" in proxies[0].name

    def test_creates_proxies_for_http_servers(self, monkeypatch):
        monkeypatch.setenv("GMAIL_MCP_URL", "https://gmail.mcp.claude.com/mcp")
        meta = {
            "mcp_env_vars": ["GMAIL_MCP_URL"],
            "body": "| Gmail | streamable-http | `https://gmail.mcp.claude.com/mcp` | `GMAIL_MCP_URL` |",
        }
        proxies = create_lazy_mcp_tools(meta)
        assert len(proxies) >= 1

    def test_returns_empty_when_no_env_vars_set(self, monkeypatch):
        monkeypatch.delenv("BRAVE_API_KEY", raising=False)
        meta = {
            "mcp_env_vars": ["BRAVE_API_KEY"],
            "body": "| Brave | stdio | `npx -y @anthropic-ai/brave-search-mcp-server` | `BRAVE_API_KEY` |",
        }
        proxies = create_lazy_mcp_tools(meta)
        assert proxies == []

    def test_returns_empty_when_no_mcp_in_body(self, monkeypatch):
        meta = {
            "mcp_env_vars": [],
            "body": "No MCP servers configured.",
        }
        proxies = create_lazy_mcp_tools(meta)
        assert proxies == []

    def test_multiple_servers(self, monkeypatch):
        monkeypatch.setenv("BRAVE_API_KEY", "key1")
        monkeypatch.setenv("GMAIL_MCP_URL", "https://gmail.mcp.claude.com/mcp")
        meta = {
            "mcp_env_vars": ["BRAVE_API_KEY", "GMAIL_MCP_URL"],
            "body": (
                "| Brave | stdio | `npx -y @anthropic-ai/brave-search-mcp-server` | `BRAVE_API_KEY` |\n"
                "| Gmail | http | `https://gmail.mcp.claude.com/mcp` | `GMAIL_MCP_URL` |"
            ),
        }
        proxies = create_lazy_mcp_tools(meta)
        assert len(proxies) == 2
