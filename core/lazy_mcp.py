"""
Lazy MCP Tool Proxy
====================
Wraps an MCP server configuration as a lightweight Tool that only establishes
the real MCP connection the first time the agent invokes it.

Why lazy?
  - At startup, the orchestrator loads all skills. If every skill eagerly
    connected to its MCP servers, startup would be slow and fail hard when
    a server is unavailable.
  - With lazy loading, the MCP client/tools are only materialized when the
    agent's reasoning engine actually calls the tool.  This keeps startup
    instant and lets agents without MCP needs run without side-effects.

How it works:
  1. A LazyMCPTool is created with just the server config (command, env, etc.)
     and a lightweight name/description derived from the SKILL.md.
  2. When the agent's LLM decides to call this tool, `_run()` fires.
  3. On first `_run()`, we connect to the MCP server, discover real tools,
     cache them, and delegate the call.
  4. Subsequent calls reuse the cached connection.

Usage:
    proxy = LazyMCPTool(
        server_config={"command": "npx", "args": ["-y", "@anthropic-ai/brave-search-mcp-server"], ...},
        tool_name="brave_web_search",
        tool_description="Search the web using Brave Search API",
    )
    agent = RequirementAgent(tools=[ThinkTool(), proxy, ...])
"""

import asyncio
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

from pydantic import BaseModel, Field

from beeai_framework.context import RunContext
from beeai_framework.emitter import Emitter
from beeai_framework.tools import Tool, ToolRunOptions
from beeai_framework.tools.types import StringToolOutput


class LazyMCPToolInput(BaseModel):
    """Generic input — the agent sends a natural-language request."""
    request: str = Field(description="The request to send to the MCP tool.")


class LazyMCPTool(Tool[LazyMCPToolInput, ToolRunOptions, StringToolOutput]):
    """
    A proxy Tool that defers MCP server connection until first invocation.

    At agent-build time, this is a thin wrapper with a name and description
    so the LLM knows it exists. The actual MCP client is created lazily.
    """

    # Class-level defaults satisfy the ABC requirement; overridden per instance in __init__
    name: str = "lazy_mcp_tool"
    description: str = "MCP tool (connects on first use)"
    input_schema = LazyMCPToolInput

    def __init__(
        self,
        server_config: dict,
        tool_name: str,
        tool_description: str = "MCP tool (connects on first use)",
        options: dict[str, Any] | None = None,
    ):
        super().__init__(options)
        self._server_config = server_config
        self._real_tools: Optional[list] = None
        self._connected = False
        self._lock = asyncio.Lock()

        # Per-instance overrides
        self.name = tool_name
        self.description = tool_description

    def _create_emitter(self) -> Emitter:
        return Emitter.root().child(
            namespace=["tool", "lazy_mcp", self.name],
            creator=self,
        )

    async def _ensure_connected(self) -> list:
        """Connect to the MCP server on first call, cache the tools."""
        if self._connected and self._real_tools is not None:
            return self._real_tools

        async with self._lock:
            # Double-check after acquiring lock
            if self._connected and self._real_tools is not None:
                return self._real_tools

            try:
                from beeai_framework.tools.mcp import MCPTool

                transport = self._server_config.get("transport", "stdio")

                if transport == "stdio":
                    from mcp import StdioServerParameters, stdio_client

                    params = StdioServerParameters(
                        command=self._server_config["command"],
                        args=self._server_config.get("args", []),
                        env=self._server_config.get("env"),
                    )
                    client = stdio_client(params)

                elif transport == "streamable-http":
                    from mcp.client.streamable_http import streamablehttp_client

                    client = streamablehttp_client(self._server_config["url"])

                elif transport == "sse":
                    from mcp.client.sse import sse_client

                    client = sse_client(self._server_config["url"])

                else:
                    raise ValueError(f"Unknown MCP transport: {transport}")

                self._real_tools = await MCPTool.from_client(client)
                self._connected = True
                logger.info("Lazy MCP connected: %s → %d tool(s)", self.name, len(self._real_tools))

            except Exception as e:
                logger.warning("Lazy MCP connection failed for %s: %s", self.name, e)
                self._real_tools = []
                self._connected = True  # Don't retry on every call

        return self._real_tools or []

    async def _run(
        self,
        input: LazyMCPToolInput,
        options: ToolRunOptions | None,
        context: RunContext,
    ) -> StringToolOutput:
        """
        On first call: connect to MCP server, discover tools.
        Then delegate to the best-matching real tool.
        """
        real_tools = await self._ensure_connected()

        if not real_tools:
            return StringToolOutput(
                result=f"MCP server '{self.name}' is unavailable. "
                "Please try an alternative approach."
            )

        # Find the best matching tool by name, or use the first one
        target = real_tools[0]
        for t in real_tools:
            if t.name == self.name:
                target = t
                break

        # Delegate to the real MCP tool
        try:
            result = await target.run({"request": input.request})
            return StringToolOutput(result=result.get_text_content())
        except Exception as e:
            return StringToolOutput(result=f"MCP tool error: {e}")


def create_lazy_mcp_tools(skill_meta: dict) -> list[LazyMCPTool]:
    """
    Parse MCP server configurations from a skill's metadata and create
    LazyMCPTool proxies. No connections are made at this point.

    Returns list of LazyMCPTool instances (lightweight, no I/O).
    """
    import os
    import re

    body = skill_meta.get("body", "")
    mcp_env_vars = skill_meta.get("mcp_env_vars", [])

    # Only create proxies if the required env vars are set
    available_vars = [v for v in mcp_env_vars if os.getenv(v)]
    if not available_vars:
        return []

    proxies = []

    # Parse stdio MCP servers (npx commands)
    for match in re.finditer(r"`(npx -y [^`]+)`", body):
        command_str = match.group(1)
        parts = command_str.split()

        # Derive tool name from the package name
        package = parts[-1] if len(parts) > 2 else "mcp_tool"
        tool_name = package.split("/")[-1].replace("-mcp-server", "").replace("-", "_")

        env_dict = {}
        for var in available_vars:
            val = os.getenv(var)
            if val:
                env_dict[var] = val

        proxy = LazyMCPTool(
            server_config={
                "command": parts[0],
                "args": parts[1:],
                "transport": "stdio",
                "env": env_dict,
            },
            tool_name=tool_name,
            tool_description=f"MCP tool from {package} (connects on first use)",
        )
        proxies.append(proxy)

    # Parse HTTP MCP servers
    for match in re.finditer(r"`(https?://[^`]+mcp[^`]*)`", body):
        url = match.group(1)
        tool_name = url.split("/")[-2].replace(".", "_").replace("-", "_") + "_mcp"

        proxy = LazyMCPTool(
            server_config={
                "url": url,
                "transport": "streamable-http",
            },
            tool_name=tool_name,
            tool_description=f"MCP tool at {url} (connects on first use)",
        )
        proxies.append(proxy)

    return proxies
