import logging
from typing import AsyncGenerator, Any

from app.domain.models.event import (
    StepEventStatus,
    StepEvent,
    ToolEvent,
    MessageEvent,
    ErrorEvent,
    ToolEventStatus,
    WaitEvent,
    BaseEvent
)
from app.domain.models.file import File
from app.domain.models.message import Message
from app.domain.models.plan import Plan, Step, ExecutionStatus
from app.domain.services.prompts.react import REACT_SYSTEM_PROMPT, EXECUTION_PROMPT, SUMMARIZE_PROMPT
from app.domain.services.prompts.system import SYSTEM_PROMPT
from app.domain.services.harness import HarnessViolation
from .base import BaseAgent

logger = logging.getLogger(__name__)


class ReActAgent(BaseAgent):
    """基于ReAct架构的执行Agent"""
    name: str = "react"
    _system_prompt: str = SYSTEM_PROMPT + REACT_SYSTEM_PROMPT
    _format: str = "json_object"  # format控制的是content、工具调用控制的是tool_calls两者不冲突

    @classmethod
    def _validate_step_output(cls, parsed_obj: Any, step: Step) -> None:
        """Validate ReAct step output beyond JSON syntax."""
        if not isinstance(parsed_obj, dict):
            raise ValueError("步骤结果输出必须是JSON对象")
        for field in ["success", "result", "attachments"]:
            if field not in parsed_obj:
                raise ValueError(f"步骤结果缺少必填字段: {field}")
        if not isinstance(parsed_obj.get("attachments"), list):
            raise ValueError("步骤结果字段attachments必须是数组")
        if step.success and not step.result and not step.attachments:
            raise ValueError("步骤成功时result或attachments至少需要有一个非空")
        if not step.success and not step.result:
            raise ValueError("步骤失败时result需要说明失败原因")

    @classmethod
    def _validate_summary_output(cls, parsed_obj: Any, message: Message) -> None:
        """Validate final summary output."""
        if not isinstance(parsed_obj, dict):
            raise ValueError("最终总结输出必须是JSON对象")
        for field in ["message", "attachments"]:
            if field not in parsed_obj:
                raise ValueError(f"最终总结缺少必填字段: {field}")
        if not message.message.strip():
            raise ValueError("最终总结字段message不能为空")
        if not isinstance(parsed_obj.get("attachments"), list):
            raise ValueError("最终总结字段attachments必须是数组")

    async def execute_step(self, plan: Plan, step: Step, message: Message) -> AsyncGenerator[BaseEvent, None]:
        """根据传递的消息+规划+子步骤，执行相应的子步骤"""
        # 1.根据传递的内容生成执行消息
        query = EXECUTION_PROMPT.format(
            message=message.message,
            attachments="\n".join(message.attachments),
            language=plan.language,
            step=step.description,
        )

        # 2.更新步骤的执行状态为运行中并返回Step事件
        step.status = ExecutionStatus.RUNNING
        yield StepEvent(step=step, status=StepEventStatus.STARTED)

        # 3.调用invoke获取agent返回的事件内容
        try:
            async for event in self.invoke(query):
                # 4.判断事件类型执行不同操作
                if isinstance(event, ToolEvent):
                    logger.debug(
                        "[REACT_TOOL_EVENT] tool=%s function=%s status=%s args=%s result=%s",
                        event.tool_name,
                        event.function_name,
                        event.status,
                        event.function_args,
                        event.function_result.model_dump(mode="json") if event.function_result else None,
                    )
                    # 5.工具事件需要判断工具的名称是否为message_ask_user
                    if event.function_name == "message_ask_user":
                        # 6.工具如果在调用中，我们需要返回一条消息告知用户需要让用户处理什么
                        if event.status == ToolEventStatus.CALLING:
                            yield MessageEvent(
                                role="assistant",
                                message=event.function_args.get("text", "")
                            )
                        elif event.status == ToolEventStatus.CALLED:
                            # 7.工具事件为已调用，则需要返回等待事件并中断程序
                            yield WaitEvent()
                            return
                        continue
                elif isinstance(event, MessageEvent):
                    # 8.返回消息事件，意味着content有内容，content有内容则代表执行Agent已运行完毕
                    logger.debug("[REACT_RAW_STEP_JSON] %s", event.message)
                    step.status = ExecutionStatus.COMPLETED

                    # 9.message中输出的数据结构为json，需要提取并解析
                    new_step = await self._parse_structured_output(
                        content=event.message,
                        model_type=Step,
                        output_name="步骤结果",
                        validate=self._validate_step_output,
                    )

                    # 10.更新子步骤的数据
                    step.success = new_step.success
                    step.result = new_step.result
                    step.attachments = new_step.attachments
                    logger.debug("[REACT_STEP_UPDATED] %s", step.model_dump_json(exclude_none=False))

                    # 11.返回步骤完成事件
                    yield StepEvent(step=step, status=StepEventStatus.COMPLETED)

                    # 12.如果子步骤拿到了结果，还需要返回一段消息给用户(将结果返回给用户)
                    if step.result:
                        yield MessageEvent(role="assistant", message=step.result)
                    continue
                elif isinstance(event, ErrorEvent):
                    # 13.错误事件更新步骤的状态
                    step.status = ExecutionStatus.FAILED
                    step.error = event.error

                    # 14.返回子步骤对应事件
                    yield StepEvent(step=step, status=StepEventStatus.FAILED)

                # 15.其他场景将事件直接返回
                yield event
        except HarnessViolation as e:
            step.status = ExecutionStatus.FAILED
            step.error = str(e)
            yield StepEvent(step=step, status=StepEventStatus.FAILED)
            raise

        # 16.循环迭代完成后代表子步骤已实现，需要更新状态
        step.status = ExecutionStatus.COMPLETED

    async def summarize(self) -> AsyncGenerator[BaseEvent, None]:
        """调用Agent汇总历史的消息并生成最终回复+附件"""
        # 1.构建请求query
        query = SUMMARIZE_PROMPT

        # 2.调用invoke方法获取Agent生成的事件
        async for event in self.invoke(query):
            # 3.判断事件类型是否为消息事件，如果是则表示Agent结构化生成汇总内容
            if isinstance(event, MessageEvent):
                # 4.记录日志并解析输出内容
                logger.info(f"执行Agent生成汇总内容: {event.message}")
                logger.debug("[REACT_RAW_SUMMARY_JSON] %s", event.message)
                message = await self._parse_structured_output(
                    content=event.message,
                    model_type=Message,
                    output_name="最终总结",
                    validate=self._validate_summary_output,
                )
                logger.debug("[REACT_SUMMARY_MESSAGE] %s", message.model_dump_json(exclude_none=False))

                # 5.提取消息中的附件信息
                attachments = [File(filepath=filepath) for filepath in message.attachments]

                # 6.返回消息事件并将消息+附件进行相应
                yield MessageEvent(
                    role="assistant",
                    message=message.message,
                    attachments=attachments,
                )
            else:
                # 8.其他事件则直接返回
                yield event
