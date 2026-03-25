import pytest
from unittest.mock import AsyncMock, patch, MagicMock, PropertyMock

@pytest.mark.asyncio
async def test_orchestrator_routing_tools():
    """Test that the orchestrator properly loads HandoffTools for each agent."""

    # We must patch at the right location depending on how main imports things
    with patch("main.discover_skills", return_value=["skills/dummy-agent"]), \
         patch("main.load_skill", new_callable=AsyncMock) as mock_load_skill, \
         patch("main.ChatModel.from_name", return_value=MagicMock()):

        from beeai_framework.agents.requirement import RequirementAgent
        from beeai_framework.tools.handoff import HandoffTool
        from main import build_orchestrator

        # Build a mock meta object with the expected attributes
        mock_meta = MagicMock()
        mock_meta.name = "dummy_agent"
        mock_meta.role = "Dummy Agent"
        mock_meta.description = "Dummy description"

        # Setup dummy RequirementAgent with meta patched via PropertyMock
        dummy_agent = RequirementAgent(
            llm=MagicMock(),
            role="Dummy Agent",
            name="dummy_agent",
            instructions="Test instructions",
        )
        with patch.object(type(dummy_agent), "meta", new_callable=PropertyMock, return_value=mock_meta):
            mock_load_skill.return_value = dummy_agent

            orchestrator = await build_orchestrator()

        # Verify that HandoffTools map over properly
        handoff_tools = [t for t in orchestrator._tools if isinstance(t, HandoffTool)]
        assert len(handoff_tools) == 1
        assert handoff_tools[0]._target.meta.name == "dummy_agent"
        sys_instructions = orchestrator._templates.system._config.defaults["instructions"]
        assert "dummy_agent" in sys_instructions
        assert "Dummy description" in sys_instructions

