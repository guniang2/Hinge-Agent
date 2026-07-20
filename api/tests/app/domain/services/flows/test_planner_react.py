import pytest

from app.domain.models.app_config import AgentConfig
from app.domain.models.event import (
    DoneEvent,
    MessageEvent,
    PlanEvent,
    PlanEventStatus,
    StepEvent,
    StepEventStatus,
    TitleEvent,
)
from app.domain.models.message import Message
from app.domain.models.plan import ExecutionStatus, Plan, Step
from app.domain.models.session import Session, SessionStatus
from app.domain.services.flows import planner_react


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class FakeSessionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.status_updates: list[SessionStatus] = []

    async def get_by_id(self, session_id: str) -> Session | None:
        if session_id == self.session.id:
            return self.session
        return None

    async def update_status(self, session_id: str, status: SessionStatus) -> None:
        assert session_id == self.session.id
        self.status_updates.append(status)
        self.session.status = status


class FakeUnitOfWork:
    def __init__(self, session: Session) -> None:
        self.session = FakeSessionRepository(session)

    async def __aenter__(self) -> "FakeUnitOfWork":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None


class FakePlannerAgent:
    def __init__(self, *args, **kwargs) -> None:
        self.rollback_messages: list[Message] = []

    async def roll_back(self, message: Message) -> None:
        self.rollback_messages.append(message)

    async def create_plan(self, message: Message):
        plan = Plan(
            title="测试标题",
            goal=message.message,
            language="zh-CN",
            message="开始执行测试任务",
            steps=[Step(id="step-1", description="执行第一步")],
        )
        yield PlanEvent(plan=plan, status=PlanEventStatus.CREATED)

    async def update_plan(self, plan: Plan, step: Step):
        yield PlanEvent(plan=plan, status=PlanEventStatus.UPDATED)


class FakeReActAgent:
    name = "react"

    def __init__(self, *args, **kwargs) -> None:
        self.compact_memory_calls = 0
        self.rollback_messages: list[Message] = []

    async def roll_back(self, message: Message) -> None:
        self.rollback_messages.append(message)

    async def execute_step(self, plan: Plan, step: Step, message: Message):
        step.status = ExecutionStatus.RUNNING
        yield StepEvent(step=step, status=StepEventStatus.STARTED)

        step.status = ExecutionStatus.COMPLETED
        step.success = True
        step.result = "步骤完成"
        yield StepEvent(step=step, status=StepEventStatus.COMPLETED)

    async def compact_memory(self) -> None:
        self.compact_memory_calls += 1

    async def summarize(self):
        yield MessageEvent(role="assistant", message="最终总结")


@pytest.mark.anyio
async def test_planner_react_flow_runs_plan_execute_update_and_summary(monkeypatch) -> None:
    monkeypatch.setattr(planner_react, "PlannerAgent", FakePlannerAgent)
    monkeypatch.setattr(planner_react, "ReActAgent", FakeReActAgent)

    session = Session(id="session-1", status=SessionStatus.PENDING)
    uow = FakeUnitOfWork(session)

    flow = planner_react.PlannerReActFlow(
        uow_factory=lambda: uow,
        llm=None,
        agent_config=AgentConfig(),
        session_id=session.id,
        json_parser=None,
        browser=None,
        sandbox=None,
        search_engine=None,
        mcp_tool=None,
        a2a_tool=None,
    )

    events = [
        event
        async for event in flow.invoke(Message(message="帮我测试 planner_react"))
    ]

    assert uow.session.status_updates == [SessionStatus.RUNNING]
    assert isinstance(events[0], TitleEvent)
    assert events[0].title == "测试标题"
    assert isinstance(events[1], MessageEvent)
    assert events[1].message == "开始执行测试任务"
    assert isinstance(events[2], PlanEvent)
    assert events[2].status == PlanEventStatus.CREATED
    assert isinstance(events[3], StepEvent)
    assert events[3].status == StepEventStatus.STARTED
    assert isinstance(events[4], StepEvent)
    assert events[4].status == StepEventStatus.COMPLETED
    assert isinstance(events[5], PlanEvent)
    assert events[5].status == PlanEventStatus.UPDATED
    assert isinstance(events[6], MessageEvent)
    assert events[6].message == "最终总结"
    assert isinstance(events[7], PlanEvent)
    assert events[7].status == PlanEventStatus.COMPLETED
    assert isinstance(events[8], DoneEvent)

    assert flow.done is True
    assert flow.plan.status == ExecutionStatus.COMPLETED
    assert flow.react.compact_memory_calls == 1
