from typing import Any

import pytest

from app.domain.models.app_config import AgentConfig
from app.domain.models.memory import Memory
from app.domain.models.plan import Plan
from app.domain.services.agents.base import BaseAgent
from app.infrastructure.external.json_parser.repair_json_parser import RepairJSONParser


class DummySessionRepository:
    async def save_memory(self, session_id: str, agent_name: str, memory: Memory) -> None:
        return None


class DummyUOW:
    def __init__(self):
        self.session = DummySessionRepository()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return None


class DummyLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    @property
    def model_name(self) -> str:
        return "dummy"

    @property
    def temperature(self) -> float:
        return 0.0

    @property
    def max_tokens(self) -> int:
        return 1024

    async def invoke(self, messages, tools=None, response_format=None, tool_choice=None):
        self.calls += 1
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class DummyAgent(BaseAgent):
    name = "test"
    _system_prompt = "system"


def make_agent(llm: DummyLLM) -> DummyAgent:
    agent = DummyAgent(
        uow_factory=DummyUOW,
        session_id="session-1",
        agent_config=AgentConfig(max_retries=3),
        llm=llm,
        json_parser=RepairJSONParser(),
        tools=[],
    )
    agent._retry_interval = 0
    agent._memory = Memory(messages=[
        {"role": "system", "content": "system"},
        {"role": "user", "content": "finish the task"},
    ])
    return agent


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_memory_summary_retries_until_success() -> None:
    llm = DummyLLM([
        RuntimeError("transient failure"),
        {"role": "assistant", "content": ""},
        {"role": "assistant", "content": "compact summary"},
    ])
    agent = make_agent(llm)

    summary = await agent._build_memory_summary()

    assert summary == "compact summary"
    assert llm.calls == 3


@pytest.mark.anyio
async def test_memory_summary_returns_none_after_retry_exhausted() -> None:
    llm = DummyLLM([
        RuntimeError("failure 1"),
        RuntimeError("failure 2"),
        RuntimeError("failure 3"),
    ])
    agent = make_agent(llm)

    summary = await agent._build_memory_summary()

    assert summary is None
    assert llm.calls == 3


def validate_plan(parsed_obj: Any, plan: Plan) -> None:
    if not isinstance(parsed_obj, dict):
        raise ValueError("plan must be an object")
    if "steps" not in parsed_obj:
        raise ValueError("steps is required")
    if not plan.steps:
        raise ValueError("steps cannot be empty")


@pytest.mark.anyio
async def test_structured_output_retries_until_valid_json() -> None:
    invalid_content = '{"title":"missing required fields"}'
    llm = DummyLLM([
        {
            "role": "assistant",
            "content": (
                '{"message":"ok","language":"zh","goal":"g","title":"t",'
                '"steps":[{"id":"1","description":"do work"}]}'
            ),
        },
    ])
    agent = make_agent(llm)
    agent._memory.add_message({"role": "assistant", "content": invalid_content})

    plan = await agent._parse_structured_output(
        content=invalid_content,
        model_type=Plan,
        output_name="创建计划",
        validate=validate_plan,
    )

    assert plan.steps[0].description == "do work"
    assert llm.calls == 1


@pytest.mark.anyio
async def test_structured_output_raises_after_retry_exhausted() -> None:
    invalid_content = '{"title":"missing steps"}'
    llm = DummyLLM([
        {"role": "assistant", "content": '{"message":"still missing steps"}'},
        {"role": "assistant", "content": '{"message":"still missing steps again"}'},
    ])
    agent = make_agent(llm)

    with pytest.raises(ValueError, match="结构化输出校验失败"):
        await agent._parse_structured_output(
            content=invalid_content,
            model_type=Plan,
            output_name="创建计划",
            validate=validate_plan,
        )

    assert llm.calls == 2
