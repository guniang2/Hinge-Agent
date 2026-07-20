import logging
from typing import Optional, AsyncGenerator, Any

from app.domain.models.event import BaseEvent, MessageEvent, PlanEvent, PlanEventStatus
from app.domain.models.message import Message
from app.domain.models.plan import Plan, Step
from app.domain.services.prompts.planner import (
    PLANNER_SYSTEM_PROMPT,
    CREATE_PLAN_PROMPT,
    UPDATE_PLAN_PROMPT,
)
from app.domain.services.prompts.system import SYSTEM_PROMPT
from .base import BaseAgent

"""
多Agent系统/flow=PlannerAgent+ReActAgent

顺序:
1. PlannerAgent生成规划;
2. 循环取出规划中的子步骤，让ReActAgent执行，依次迭代;
3. ReActAgent执行完每一个子步骤之后，需要将子步骤结果+Plan传递给PlannerAgent让其更新计划/Plan；
4. 循环取出规划中的子步骤，让ReActAgent执行，依次迭代;
5. ...
6. 直到所有子任务/步骤都完成，这时候将子步骤的所有结果汇总进行总结(ReActAgent);

PlannerAgent:
- 功能: 将用户的需求拆解成多个子任务+根据已完成的子任务更新规划
- 提示词: 创建规划的prompt、更新规划的prompt

ReActAgent:
- 功能: 迭代执行完每一个子任务、汇总所有的子任务进行总结
- 提示词: 执行任务的prompt、汇总总结prompt
"""

logger = logging.getLogger(__name__)


class PlannerAgent(BaseAgent):
    """规划Agent，用于将用户的任务/需求拆解成多个子步骤"""
    name: str = "planner"
    _system_prompt: str = SYSTEM_PROMPT + PLANNER_SYSTEM_PROMPT
    _format: Optional[str] = "json_object"
    _tool_choice: Optional[str] = "none"

    @classmethod
    def _validate_created_plan_output(cls, parsed_obj: Any, plan: Plan) -> None:
        """Validate that the planner produced a usable plan, not just valid JSON."""
        if not isinstance(parsed_obj, dict):
            raise ValueError("创建计划输出必须是JSON对象")
        for field in ["message", "language", "steps", "goal", "title"]:
            if field not in parsed_obj:
                raise ValueError(f"创建计划缺少必填字段: {field}")
        if not plan.message.strip():
            raise ValueError("创建计划字段message不能为空")
        if not plan.language.strip():
            raise ValueError("创建计划字段language不能为空")
        if not plan.title.strip():
            raise ValueError("创建计划字段title不能为空")
        if plan.goal.strip() and not plan.steps:
            raise ValueError("创建计划字段steps不能为空，除非任务不可行且goal为空")
        for idx, step in enumerate(plan.steps, start=1):
            if not step.description.strip():
                raise ValueError(f"创建计划第{idx}个step缺少description")

    @classmethod
    def _validate_updated_plan_output(cls, parsed_obj: Any, plan: Plan) -> None:
        """Validate the planner update payload."""
        if not isinstance(parsed_obj, dict):
            raise ValueError("更新计划输出必须是JSON对象")
        if "steps" not in parsed_obj:
            raise ValueError("更新计划缺少必填字段: steps")
        for idx, step in enumerate(plan.steps, start=1):
            if not step.description.strip():
                raise ValueError(f"更新计划第{idx}个step缺少description")

    async def create_plan(self, message: Message) -> AsyncGenerator[BaseEvent, None]:
        """根据用户传递的消息创建计划/规划，迭代返回对应的事件"""
        # 1.根据用户传递的消息生成创建plan的提示词
        query = CREATE_PLAN_PROMPT.format(
            message=message.message,
            attachments="\n".join(message.attachments),
        )

        # 2.调用invoke函数返回迭代事件
        async for event in self.invoke(query):
            # 3.规划智能体因为使用json_object，正常情况下会返回MessageEvent
            if isinstance(event, MessageEvent):
                # 4.记录日志并使用json解析器解析得到对应的数据
                logger.info(f"PlannerAgent生成消息: {event.message}")
                logger.debug("[PLANNER_RAW_CREATE_JSON] %s", event.message)
                plan = await self._parse_structured_output(
                    content=event.message,
                    model_type=Plan,
                    output_name="创建计划",
                    validate=self._validate_created_plan_output,
                )
                logger.debug("[PLANNER_CREATED_PLAN] %s", plan.model_dump_json(exclude_none=False))

                # 5.返回PlanEvent表示规划创建成功
                yield PlanEvent(plan=plan, status=PlanEventStatus.CREATED)
            else:
                # 返回不是消息事件的事件
                yield event

    async def update_plan(self, plan: Plan, step: Step) -> AsyncGenerator[BaseEvent, None]:
        """根据传递的原始规划+子步骤更新事件"""
        # 1.使用plan+step创建更新Plan提示词
        query = UPDATE_PLAN_PROMPT.format(
            plan=plan.model_dump_json(),
            step=step.model_dump_json(),
        )

        # 2.调用invoke获取对应的事件
        async for event in self.invoke(query):
            # 3.判断规划Agent生成的事件是不是消息事件
            if isinstance(event, MessageEvent):
                # 4.记录日志并解析json
                logger.info(f"PlannerAgent生成消息: {event.message}")
                logger.debug("[PLANNER_RAW_UPDATE_JSON] %s", event.message)
                updated_plan = await self._parse_structured_output(
                    content=event.message,
                    model_type=Plan,
                    output_name="更新计划",
                    validate=self._validate_updated_plan_output,
                )

                # 5.拷贝更新计划中的steps，避免造成数据污染
                new_steps = [Step.model_validate(step) for step in updated_plan.steps]

                # 7.查询旧计划中第一个未完成的计划
                first_pending_index = None
                for idx, step in enumerate(plan.steps):
                    if not step.done:
                        first_pending_index = idx
                        break

                # 8.判断是否有未完成的步骤，如果有则执行更新
                if first_pending_index is not None:
                    # 9.获取历史已完成的子步骤并更新
                    updated_steps = plan.steps[:first_pending_index]
                    updated_steps.extend(new_steps)

                    # 10.更新plan规划
                    plan.steps = updated_steps
                logger.debug("[PLANNER_UPDATED_PLAN] %s", plan.model_dump_json(exclude_none=False))

                # 11.返回规划更新事件
                yield PlanEvent(plan=plan, status=PlanEventStatus.UPDATED)
            else:
                # 其他事件则直接返回
                yield event
