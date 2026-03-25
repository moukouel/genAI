# Known MCP Servers Reference

Common MCP servers for use in BeeAI agent skills.

## Search & Web

| Name | Transport | Command / URL | Env Var |
|------|-----------|---------------|---------|
| Brave Search | stdio | `npx -y @anthropic-ai/brave-search-mcp-server` | `BRAVE_API_KEY` |
| DuckDuckGo | built-in | `DuckDuckGoSearchTool()` (BeeAI native) | None |

## Communication

| Name | Transport | URL | Env Var |
|------|-----------|-----|---------|
| Gmail | streamable-http | `https://gmail.mcp.claude.com/mcp` | `GMAIL_MCP_URL` |
| Google Calendar | streamable-http | `https://gcal.mcp.claude.com/mcp` | `GCAL_MCP_URL` |
| Slack | streamable-http | Custom Slack MCP URL | `SLACK_MCP_URL` |

## AWS / Cloud

| Name | Transport | Command | Env Var |
|------|-----------|---------|---------|
| AWS IAC | stdio | `npx -y @anthropic-ai/aws-iac-mcp-server` | `AWS_ACCESS_KEY_ID` |
| AWS CLI | stdio | `npx -y @anthropic-ai/aws-cli-mcp-server` | `AWS_ACCESS_KEY_ID` |
| Bedrock AgentCore | stdio | `npx -y @anthropic-ai/bedrock-agentcore-mcp-server` | `AWS_ACCESS_KEY_ID` |

## Code & Version Control

| Name | Transport | Command | Env Var |
|------|-----------|---------|---------|
| GitHub | stdio | `npx -y @modelcontextprotocol/server-github` | `GITHUB_TOKEN` |
| GitLab | stdio | `npx -y @modelcontextprotocol/server-gitlab` | `GITLAB_TOKEN` |
| Filesystem | stdio | `npx -y @modelcontextprotocol/server-filesystem /path` | None |

## Data & Databases

| Name | Transport | Command | Env Var |
|------|-----------|---------|---------|
| PostgreSQL | stdio | `npx -y @modelcontextprotocol/server-postgres` | `DATABASE_URL` |
| SQLite | stdio | `npx -y @modelcontextprotocol/server-sqlite` | None |

## Monitoring

| Name | Transport | Command | Env Var |
|------|-----------|---------|---------|
| Sentry | stdio | `npx -y @modelcontextprotocol/server-sentry` | `SENTRY_AUTH_TOKEN` |
