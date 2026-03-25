"""Tests for core/guardrails.py"""

import pytest
from core.guardrails import (
    GuardrailConfig,
    InputGuard,
    OutputGuard,
    ToolCallRateLimiter,
    parse_guardrails_from_skill,
    DEFAULT_GUARDRAILS,
)


class TestInputGuard:
    def test_accepts_normal_input(self):
        guard = InputGuard(GuardrailConfig())
        valid, reason = guard.validate("What is the weather today?")
        assert valid is True

    def test_blocks_matching_pattern(self):
        config = GuardrailConfig(
            blocked_input_patterns=[r"(?i)send\s+spam"]
        )
        guard = InputGuard(config)
        valid, reason = guard.validate("send spam to everyone")
        assert valid is False
        assert "blocked" in reason.lower()

    def test_blocks_extremely_long_input(self):
        guard = InputGuard(GuardrailConfig())
        valid, reason = guard.validate("x" * 60000)
        assert valid is False
        assert "too long" in reason.lower()

    def test_allows_just_under_limit(self):
        guard = InputGuard(GuardrailConfig())
        valid, _ = guard.validate("x" * 49999)
        assert valid is True

    def test_blocks_destructive_devops_pattern(self):
        config = DEFAULT_GUARDRAILS["devops_agent"]
        guard = InputGuard(config)
        valid, _ = guard.validate("please delete all production data")
        assert valid is False

    def test_allows_safe_devops_query(self):
        config = DEFAULT_GUARDRAILS["devops_agent"]
        guard = InputGuard(config)
        valid, _ = guard.validate("Generate a CloudFormation template for S3")
        assert valid is True


class TestOutputGuard:
    def test_redacts_email_when_pii_enabled(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("Contact john@example.com for details")
        assert "john@example.com" not in result
        assert "EMAIL_REDACTED" in result

    def test_redacts_phone_number(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("Call me at 555-123-4567")
        assert "555-123-4567" not in result
        assert "PHONE_US_REDACTED" in result

    def test_redacts_ssn(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("SSN: 123-45-6789")
        assert "123-45-6789" not in result
        assert "SSN_REDACTED" in result

    def test_redacts_credit_card(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("Card: 4111 1111 1111 1111")
        assert "4111 1111 1111 1111" not in result
        assert "CREDIT_CARD_REDACTED" in result

    def test_redacts_aws_key(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("Key: AKIAIOSFODNN7EXAMPLE")
        assert "AKIAIOSFODNN7EXAMPLE" not in result
        assert "AWS_KEY_REDACTED" in result

    def test_no_redaction_when_disabled(self):
        config = GuardrailConfig(redact_pii=False)
        guard = OutputGuard(config)
        result = guard.sanitize("Contact john@example.com")
        assert "john@example.com" in result

    def test_blocks_credential_patterns(self):
        config = GuardrailConfig(
            blocked_output_patterns=[r"(?i)password\s*[:=]\s*\S+"]
        )
        guard = OutputGuard(config)
        result = guard.sanitize("Your password = hunter2")
        assert "hunter2" not in result
        assert "[REDACTED]" in result

    def test_truncates_long_output(self):
        config = GuardrailConfig(max_output_length=100)
        guard = OutputGuard(config)
        result = guard.sanitize("x" * 200)
        assert len(result) < 200
        assert "[Output truncated]" in result

    def test_multiple_pii_types(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        text = "Email john@test.com, call 555-123-4567, SSN 123-45-6789"
        result = guard.sanitize(text)
        assert "EMAIL_REDACTED" in result
        assert "PHONE_US_REDACTED" in result
        assert "SSN_REDACTED" in result

    def test_redacts_github_token(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("Token: ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklm")
        assert "ghp_" not in result
        assert "GITHUB_TOKEN_REDACTED" in result

    def test_redacts_bearer_token(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.abc123")
        assert "eyJhbG" not in result
        assert "BEARER_TOKEN_REDACTED" in result

    def test_redacts_iban(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("IBAN: GB29 NWBK 6016 1331 9268 19")
        assert "GB29" not in result
        assert "IBAN_REDACTED" in result

    def test_redacts_private_key_header(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("-----BEGIN RSA PRIVATE KEY-----\nMIIEow...")
        assert "BEGIN RSA PRIVATE KEY" not in result
        assert "PRIVATE_KEY_REDACTED" in result

    def test_redacts_ipv4(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize("Server IP: 192.168.1.100")
        assert "192.168.1.100" not in result
        assert "IPV4_REDACTED" in result

    def test_redacts_generic_api_key(self):
        config = GuardrailConfig(redact_pii=True)
        guard = OutputGuard(config)
        result = guard.sanitize('api_key = "testkey_abcdefghijklmnopqrstuvwxyz1234"')
        assert "testkey_abcdefghijklmnopqrstuvwxyz1234" not in result
        assert "API_KEY_GENERIC_REDACTED" in result


class TestToolCallRateLimiter:
    def test_allows_under_limit(self):
        limiter = ToolCallRateLimiter(max_calls=5)
        for i in range(5):
            assert limiter.record_call("tool") is True
        assert not limiter.is_exceeded()

    def test_detects_exceeded(self):
        limiter = ToolCallRateLimiter(max_calls=3)
        for i in range(4):
            limiter.record_call("tool")
        assert limiter.is_exceeded()

    def test_stats_tracking(self):
        limiter = ToolCallRateLimiter(max_calls=10)
        limiter.record_call("search")
        limiter.record_call("analyze")
        stats = limiter.get_stats()
        assert stats["total_calls"] == 2
        assert stats["exceeded"] is False
        assert len(stats["log"]) == 2


class TestParseGuardrailsFromSkill:
    def test_parses_redact_pii(self):
        body = "## Guardrails\n\n- **redact_pii**: true\n"
        config = parse_guardrails_from_skill(body, "unknown_agent")
        assert config.redact_pii is True

    def test_parses_max_tool_calls(self):
        body = "## Guardrails\n\n- **max_tool_calls**: 8\n"
        config = parse_guardrails_from_skill(body, "unknown_agent")
        assert config.max_tool_calls == 8

    def test_parses_confirm_destructive(self):
        body = "## Guardrails\n\n- **confirm_destructive**: true\n"
        config = parse_guardrails_from_skill(body, "unknown_agent")
        assert config.confirm_destructive is True

    def test_falls_back_to_defaults(self):
        body = "## No guardrails section here\n"
        config = parse_guardrails_from_skill(body, "research_agent")
        # Should get research_agent defaults
        assert config.redact_pii is True
        assert config.max_tool_calls == 15

    def test_unknown_agent_gets_base_defaults(self):
        body = "## No guardrails\n"
        config = parse_guardrails_from_skill(body, "unknown_agent")
        assert config.max_tool_calls == 20  # Base default


class TestDefaultGuardrails:
    def test_research_agent_defaults(self):
        config = DEFAULT_GUARDRAILS["research_agent"]
        assert config.redact_pii is True
        assert config.confirm_destructive is False
        assert config.max_tool_calls == 15

    def test_comms_agent_defaults(self):
        config = DEFAULT_GUARDRAILS["comms_agent"]
        assert config.confirm_destructive is True
        assert config.redact_pii is True

    def test_devops_agent_defaults(self):
        config = DEFAULT_GUARDRAILS["devops_agent"]
        assert config.confirm_destructive is True
        assert len(config.blocked_input_patterns) > 0

    def test_analyst_agent_defaults(self):
        config = DEFAULT_GUARDRAILS["analyst_agent"]
        assert config.redact_pii is True
        assert config.max_tool_calls == 12
