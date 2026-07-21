import pytest
from pydantic import TypeAdapter

from app.domain.models.app_config import AgentConfig
from app.domain.models.event import ErrorEvent, Event
from app.domain.models.tool_result import ToolResult
from app.domain.services.harness import (
    AgentHarness,
    HarnessBudgetExceeded,
    HarnessViolation,
    StructuredOutputHarnessState,
    TaskHarnessState,
    ToolCallHarnessState,
)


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
    assert r'{\"title\":\"bad\"}' in prompt
    assert "不可信数据" in prompt
    assert "只重新输出" in prompt


def test_harness_enforces_shared_task_tool_budget_across_invokes() -> None:
    task_state = TaskHarnessState()
    config = AgentConfig(max_task_tool_calls=2)
    planner_harness = AgentHarness("planner", config, task_state)
    react_harness = AgentHarness("react", config, task_state)

    planner_harness.check_tool_call(ToolCallHarnessState(), "search", {"query": "a"})
    react_harness.check_tool_call(ToolCallHarnessState(), "search", {"query": "b"})

    with pytest.raises(HarnessBudgetExceeded) as exc_info:
        react_harness.check_tool_call(ToolCallHarnessState(), "search", {"query": "c"})

    assert exc_info.value.policy == "task_tool_budget"
    assert task_state.tool_call_count == 3


def test_harness_detects_non_consecutive_tool_cycle() -> None:
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(
            max_tool_cycle_length=2,
            tool_cycle_repeat_threshold=2,
            repeated_tool_call_threshold=5,
        ),
    )
    state = ToolCallHarnessState()

    harness.check_tool_call(state, "search", {"query": "a"})
    harness.check_tool_call(state, "browser_view", {"index": 1})
    harness.check_tool_call(state, "search", {"query": "a"})
    with pytest.raises(HarnessViolation) as exc_info:
        harness.check_tool_call(state, "browser_view", {"index": 1})

    assert exc_info.value.policy == "tool_call_cycle"


def test_harness_detects_repeated_tool_result() -> None:
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(repeated_tool_result_threshold=2),
    )
    result = ToolResult(success=True, data={"value": "unchanged"})

    harness.record_tool_result("search", result)
    with pytest.raises(HarnessViolation) as exc_info:
        harness.record_tool_result("search", result)

    assert exc_info.value.policy == "repeated_tool_result"


def test_harness_detects_consecutive_tool_failures_and_success_resets_counter() -> None:
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(max_consecutive_tool_failures=2),
    )

    harness.record_tool_result("search", ToolResult(success=False, message="first"))
    harness.record_tool_result("search", ToolResult(success=True, message="recovered"))
    harness.record_tool_result("browser", ToolResult(success=False, message="second"))
    with pytest.raises(HarnessViolation) as exc_info:
        harness.record_tool_result("browser", ToolResult(success=False, message="third"))

    assert exc_info.value.policy == "consecutive_tool_failures"


def test_harness_enforces_task_token_budget() -> None:
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(max_task_llm_tokens=100),
    )

    assert harness.record_llm_tokens(60) == 60
    with pytest.raises(HarnessBudgetExceeded) as exc_info:
        harness.record_llm_tokens(50)

    assert exc_info.value.policy == "llm_token_budget"
    assert harness.task_state.llm_token_usage == 110


def test_harness_excludes_paused_time_and_enforces_active_time_budget() -> None:
    task_state = TaskHarnessState(active_started_at=None, active_elapsed_seconds=2.0)
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(max_task_seconds=1),
        task_state=task_state,
    )

    with pytest.raises(HarnessBudgetExceeded) as exc_info:
        harness.ensure_task_active()

    assert exc_info.value.policy == "task_timeout"


def test_harness_stops_repeated_invalid_structured_output() -> None:
    harness = AgentHarness(
        agent_name="planner",
        agent_config=AgentConfig(structured_output_repeat_threshold=2),
    )
    state = StructuredOutputHarnessState()

    harness.check_structured_output_retry(state, '{"invalid":true}')
    with pytest.raises(HarnessViolation) as exc_info:
        harness.check_structured_output_retry(state, '{"invalid":true}')

    assert exc_info.value.policy == "structured_output_stagnation"


def test_harness_truncates_large_tool_result_for_llm_context() -> None:
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(max_tool_result_chars=1024),
    )

    serialized = harness.serialize_tool_result(ToolResult(data="x" * 2000))

    assert '"truncated": true' in serialized
    assert '"original_chars"' in serialized


def test_harness_treats_human_input_as_a_cycle_boundary() -> None:
    harness = AgentHarness(
        agent_name="react",
        agent_config=AgentConfig(repeated_tool_result_threshold=2),
    )
    state = ToolCallHarnessState()

    harness.check_tool_call(state, "search", {"query": "a"})
    harness.check_tool_call(state, "message_ask_user", {"text": "continue?"})
    harness.record_tool_result("message_ask_user", ToolResult(success=True))
    harness.record_tool_result("message_ask_user", ToolResult(success=True))

    assert harness.task_state.recent_tool_signatures == []
    assert harness.task_state.repeated_tool_result_count == 0


def test_harness_error_metadata_round_trips_through_event_union() -> None:
    event = ErrorEvent(
        error="tool budget exceeded",
        code="task_tool_budget",
        details={"agent": "react", "task_tool_call_count": 101},
    )

    parsed = TypeAdapter(Event).validate_json(event.model_dump_json())

    assert isinstance(parsed, ErrorEvent)
    assert parsed.code == "task_tool_budget"
    assert parsed.details["agent"] == "react"
