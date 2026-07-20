import pytest

from app.domain.models.app_config import AgentConfig
from app.domain.services.harness import AgentHarness, HarnessViolation, ToolCallHarnessState


def test_harness_rejects_tool_call_over_budget() -> None:
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(max_step_tool_calls=1),
    )
    state = ToolCallHarnessState()

    harness.check_tool_call(state, "search", {"query": "a"})
    with pytest.raises(HarnessViolation, match="工具调用超过上限"):
        harness.check_tool_call(state, "search", {"query": "b"})


def test_harness_rejects_repeated_tool_call_signature() -> None:
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(repeated_tool_call_threshold=2),
    )
    state = ToolCallHarnessState()

    harness.check_tool_call(state, "browser_view", {"index": 1})
    with pytest.raises(HarnessViolation, match="重复调用工具"):
        harness.check_tool_call(state, "browser_view", {"index": 1})


def test_harness_allows_same_tool_with_different_arguments() -> None:
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(repeated_tool_call_threshold=2),
    )
    state = ToolCallHarnessState()

    harness.check_tool_call(state, "browser_view", {"index": 1})
    harness.check_tool_call(state, "browser_view", {"index": 2})

    assert state.repeated_tool_count == 1


def test_harness_builds_structured_retry_prompt() -> None:
    harness = AgentHarness(agent_name="planner", agent_config=AgentConfig())

    prompt = harness.build_structured_retry_prompt(
        output_name="创建计划",
        error="steps is required",
        invalid_output='{"title":"bad"}',
    )

    assert "创建计划" in prompt
    assert "steps is required" in prompt
    assert '{"title":"bad"}' in prompt
    assert "只重新输出" in prompt
