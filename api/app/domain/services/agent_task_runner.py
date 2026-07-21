import asyncio
from contextlib import suppress
import io
import logging
import socket
import uuid
from datetime import datetime, timedelta
from typing import List, AsyncGenerator, Callable, BinaryIO

from fastapi import UploadFile
from pydantic import TypeAdapter

from app.domain.external.browser import Browser
from app.domain.external.embedding import EmbeddingProvider
from app.domain.external.file_storage import FileStorage
from app.domain.external.json_parser import JSONParser
from app.domain.external.llm import LLM
from app.domain.external.query_rewriter import QueryRewriter
from app.domain.external.reranker import Reranker
from app.domain.external.sandbox import Sandbox
from app.domain.external.search import SearchEngine
from app.domain.external.task import TaskRunner, Task
from app.domain.external.vector_store import VectorStore
from app.domain.models.app_config import AgentConfig, MCPConfig, A2AConfig
from app.domain.models.audit_log import AuditLog
from app.domain.models.event import ErrorEvent, Event, MessageEvent, BaseEvent, ToolEvent, ToolEventStatus, \
    BrowserToolContent, SearchToolContent, ShellToolContent, FileToolContent, MCPToolContent, A2AToolContent, \
    KnowledgeToolContent, TitleEvent, WaitEvent, DoneEvent
from app.domain.models.file import File
from app.domain.models.message import Message
from app.domain.models.search import SearchResults
from app.domain.models.session import SessionStatus
from app.domain.models.task_run import TaskRunStatus
from app.domain.models.tool_result import ToolResult
from app.domain.repositories.uow import IUnitOfWork
from app.domain.services.flows.planner_react import PlannerReActFlow
from app.domain.services.harness import HarnessViolation
from app.domain.services.tools.a2a import A2ATool
from app.domain.services.tools.mcp import MCPTool
from core.config import get_settings

logger = logging.getLogger(__name__)


class AgentTaskRunner(TaskRunner):
    """基于Agent智能体的任务运行器"""

    def __init__(
            self,
            uow_factory: Callable[[], IUnitOfWork],  # uow模块
            llm: LLM,  # 大语言模型
            agent_config: AgentConfig,  # 智能体配置
            mcp_config: MCPConfig,  # mcp配置
            a2a_config: A2AConfig,  # a2a配置
            session_id: str,  # 会话id
            file_storage: FileStorage,  # 文件存储桶
            json_parser: JSONParser,  # json解析器
            browser: Browser,  # 浏览器
            search_engine: SearchEngine,  # 搜索引擎
            sandbox: Sandbox,  # 沙箱
            embedding_provider: EmbeddingProvider | None = None,
            vector_store: VectorStore | None = None,
            reranker: Reranker | None = None,
            query_rewriter: QueryRewriter | None = None,
    ) -> None:
        """构造函数，完成Agent任务运行器的创建"""
        self._uow_factory = uow_factory
        self._uow = uow_factory()
        self._session_id = session_id
        self._current_trace_id: str = str(uuid.uuid4())
        self._sandbox = sandbox
        self._mcp_config = mcp_config
        self._mcp_tool = MCPTool()
        self._a2a_config = a2a_config
        self._a2a_tool = A2ATool()
        self._file_storage = file_storage
        self._browser = browser
        self._flow = PlannerReActFlow(
            uow_factory=uow_factory,
            llm=llm,
            agent_config=agent_config,
            session_id=session_id,
            json_parser=json_parser,
            browser=browser,
            sandbox=sandbox,
            search_engine=search_engine,
            mcp_tool=self._mcp_tool,
            a2a_tool=self._a2a_tool,
            embedding_provider=embedding_provider,
            vector_store=vector_store,
            reranker=reranker,
            query_rewriter=query_rewriter,
        )

    def _lease_owner(self) -> str:
        """Return a stable owner label for the current process."""
        return f"{socket.gethostname()}:{id(self)}"

    @classmethod
    def _lease_expires_at(cls) -> datetime:
        """Calculate task lease expiration time."""
        return datetime.now() + timedelta(seconds=get_settings().task_lease_seconds)

    async def _mark_task_status(
            self,
            task: Task,
            status: TaskRunStatus,
            error: str | None = None,
    ) -> None:
        """Persist task status without breaking the Agent execution path."""
        try:
            lease_owner = self._lease_owner() if status == TaskRunStatus.RUNNING else None
            lease_expires_at = self._lease_expires_at() if status == TaskRunStatus.RUNNING else None
            async with self._uow:
                await self._uow.task_run.mark_status(
                    task.id,
                    status,
                    lease_owner=lease_owner,
                    lease_expires_at=lease_expires_at,
                    error=error,
                )
        except Exception as e:
            logger.warning(f"更新任务运行状态失败: {str(e)}")

    async def _heartbeat_task(self, task: Task) -> None:
        """Extend current task lease."""
        try:
            async with self._uow:
                await self._uow.task_run.heartbeat(
                    task.id,
                    lease_owner=self._lease_owner(),
                    lease_expires_at=self._lease_expires_at(),
                )
        except Exception as e:
            logger.warning(f"刷新任务租约失败: {str(e)}")

    async def _heartbeat_loop(self, task: Task) -> None:
        """Refresh task lease periodically while the runner is alive."""
        interval = max(5, get_settings().task_lease_seconds // 3)
        while True:
            await asyncio.sleep(interval)
            await self._heartbeat_task(task)

    async def _put_and_add_event(self, task: Task, event: Event) -> None:
        """往指定任务的消息队列中添加事件"""
        if not event.trace_id:
            event.trace_id = self._current_trace_id

        # 1.先把事件作为pending outbox持久化，避免Redis/PostgreSQL双写失败不可见
        pending_event_id = event.id
        async with self._uow:
            await self._uow.session.add_event_outbox(self._session_id, event)

        try:
            # 2.往任务的输出消息队列中新增事件
            event_id = await task.output_stream.put(event.model_dump_json())
            event.id = event_id

            # 3.标记事件已经成功投递到Redis Stream
            async with self._uow:
                await self._uow.session.mark_event_published(self._session_id, pending_event_id, event_id)
        except Exception as e:
            async with self._uow:
                retry_delay = max(1, get_settings().outbox_retry_base_seconds)
                await self._uow.session.mark_event_delivery_failed(
                    self._session_id,
                    pending_event_id,
                    str(e),
                    datetime.now() + timedelta(seconds=retry_delay),
                )
            raise

    @classmethod
    async def _pop_event(cls, task: Task) -> Event:
        """从任务的输入流中获取事件信息"""
        # 1.从任务task中读取数据
        event_id, event_str = await task.input_stream.pop()
        if event_str is None:
            logger.warning(f"AgentTaskRunner接收到空消息")
            return

        # 2.使用pydantic+type类型将字符串转换成事件
        event = TypeAdapter(Event).validate_json(event_str)
        event.id = event_id

        return event

    async def _sync_file_to_sandbox(self, file_id: str) -> File:
        """根据文件id将文件同步到沙箱中"""
        try:
            # 1.调用文件存储下载文件信息
            file_data, file = await self._file_storage.download_file(file_id)

            # 2.组装沙箱文件路径
            filepath = f"/home/ubuntu/upload/{file.filename}"

            # 3.调用沙箱将文件上传至沙箱
            tool_result = await self._sandbox.upload_file(
                file_data=file_data,
                filepath=filepath,
                filename=file.filename
            )

            # 4.判断是否上传成功
            if tool_result.success:
                file.filepath = filepath
                async with self._uow:
                    await self._uow.file.save(file)  # 可以更新也可以不更新
                return file
        except Exception as e:
            logger.exception(f"AgentTaskRunner同步文件[{file_id}]失败: {str(e)}")

    async def _get_session_owner_id(self) -> str:
        """获取当前会话资源归属用户。"""
        try:
            async with self._uow:
                session = await self._uow.session.get_by_id(self._session_id)
            return session.owner_id if session else "local-user"
        except Exception:
            logger.warning("获取会话owner_id失败，回退到local-user")
            return "local-user"

    async def _audit_tool_event(self, event: ToolEvent) -> None:
        """Persist a compact audit record for completed tool calls."""
        if event.status != ToolEventStatus.CALLED:
            return

        try:
            result_success = None
            result_message = None
            if event.function_result is not None:
                result_success = event.function_result.success
                result_message = event.function_result.message

            detail = {
                "tool_name": event.tool_name,
                "function_name": event.function_name,
                "function_args": event.function_args,
                "success": result_success,
                "message": result_message,
            }
            owner_id = await self._get_session_owner_id()
            async with self._uow:
                await self._uow.audit.save(AuditLog(
                    owner_id=owner_id,
                    session_id=self._session_id,
                    trace_id=event.trace_id,
                    action=f"tool.{event.tool_name}.{event.function_name}",
                    resource_type="tool",
                    resource_id=event.tool_call_id,
                    status="success" if result_success is not False else "failed",
                    detail=detail,
                ))
        except Exception as e:
            logger.warning(f"写入工具审计日志失败: {str(e)}")

    async def _sync_message_attachments_to_sandbox(self, event: MessageEvent) -> None:
        """将消息事件中的附件同步到沙箱中"""
        # 1.定义附件列表
        attachments: List[str] = []

        try:
            # 2.判断消息中是否存在附件
            if event.attachments:
                # 3.循环遍历所有的消息附件
                for attachment in event.attachments:
                    # 4.根据同步文件的id将数据同步到沙箱中
                    file = await self._sync_file_to_sandbox(attachment.id)

                    # 5.文件是否同步成功
                    if file:
                        attachments.append(file)
                        async with self._uow:
                            await self._uow.session.add_file(self._session_id, file)

            # 6.更新消息事件中的attachments
            event.attachments = attachments
        except Exception as e:
            logger.exception(f"AgentTaskRunner同步消息附件到沙箱失败: {str(e)}")

    @classmethod
    def _get_stream_size(cls, f: BinaryIO) -> int:
        """根据传递的文件流，获取计算文件的大小"""
        # 1.记录当前文件指针位置
        current_pos = f.tell()

        # 2.将指针移动到文件末尾, seek，0: 偏移量、2: 相对文件末尾
        f.seek(0, 2)

        # 3.获取当前位置，也就是文件大小
        size = f.tell()

        # 4.恢复指针到原始位置
        f.seek(current_pos)

        return size

    async def _sync_file_to_storage(self, filepath: str) -> File:
        """将沙箱中指定的文件路径数据同步到存储桶中"""
        try:
            # 1.根据文件路径从会话中查找文件数据
            async with self._uow:
                file = await self._uow.session.get_file_by_path(self._session_id, filepath)

            # 2.从沙箱中下载文件
            file_data = await self._sandbox.download_file(filepath)

            # 3.判断会话中的文件是否存在
            if file:
                async with self._uow:
                    await self._uow.session.remove_file(self._session_id, file.filepath)

            # 4.提取文件名字、文件信息并更新文件路径
            filename = filepath.split("/")[-1]
            upload_file = UploadFile(
                file=file_data,
                filename=filename,
                size=self._get_stream_size(file_data),
            )

            # 5.上传文件到文件存储桶
            file = await self._file_storage.upload_file(
                upload_file,
                owner_id=await self._get_session_owner_id(),
            )
            file.filepath = filepath

            # 6.往会话中新增一个文件信息
            async with self._uow:
                await self._uow.session.add_file(self._session_id, file)
            return file
        except Exception as e:
            logger.exception(f"AgentTaskRunner同步消息附件到文件存储桶失败: {str(e)}")

    async def _sync_message_attachments_to_storage(self, event: MessageEvent) -> None:
        """将消息事件的附件同步到文件存储桶中"""
        # 1.定义附件列表存储数据
        attachments: List[File] = []

        try:
            # 2.判断消息中是否存在附件
            if event.attachments:
                # 3.循环遍历所有附件
                for attachment in event.attachments:
                    # 4.根据文件路径将数据同步到文件存储桶
                    file = await self._sync_file_to_storage(attachment.filepath)
                    if file:
                        attachments.append(file)

            # 5.更新时间中的附件列表资源
            event.attachments = attachments
        except Exception as e:
            logger.exception(f"AgentTaskRunner同步消息附件到存储桶失败: {str(e)}")

    async def _get_browser_screenshot(self) -> str:
        """获取浏览器截图并返回截图文件对应的在线URL"""
        # 1.调用浏览器完成截图
        screenshot = await self._browser.screenshot()

        # 2.将浏览器截图上传到文件存储中
        file = await self._file_storage.upload_file(
            UploadFile(
                file=io.BytesIO(screenshot),
                filename=f"{str(uuid.uuid4())}.png",
                # bugfix:添加size尺寸
                size=self._get_stream_size(io.BytesIO(screenshot)),
            ),
            owner_id=await self._get_session_owner_id(),
        )

        # 3.获取setting并组装完整URL
        settings = get_settings()
        return f"https://{settings.cos_bucket}.cos.{settings.cos_region}.myqcloud.com/{file.key}"

    async def _handle_tool_event(self, event: ToolEvent) -> None:
        """额外处理工具消息，使其前端交互更友好"""
        try:
            # 1.如果事件状态为已调用则执行以下代码
            if event.status == ToolEventStatus.CALLED:
                await self._audit_tool_event(event)
                # 2.工具为浏览器则补全工具浏览器工具内容
                if event.tool_name == "browser":
                    event.tool_content = BrowserToolContent(
                        screenshot=await self._get_browser_screenshot(),
                    )
                elif event.tool_name == "search":
                    # 3.工具为搜索则添加搜索工具内容
                    search_results: ToolResult[SearchResults] = event.function_result
                    logger.info(f"搜索工具结果: {search_results}")
                    event.tool_content = SearchToolContent(results=search_results.data.results)
                elif event.tool_name == "knowledge":
                    # 3.1 工具为内部知识库检索则添加命中片段和引用信息
                    data = event.function_result.data or {}
                    event.tool_content = KnowledgeToolContent(
                        knowledge_results=data.get("results", []),
                        citations=data.get("citations", []),
                    )
                elif event.tool_name == "shell":
                    # 4.工具为shell则生成shell工具内容
                    if "session_id" in event.function_args:
                        shell_result = await self._sandbox.read_shell_output(
                            event.function_args["session_id"],
                            console=True,
                        )
                        event.tool_content = ShellToolContent(
                            console=(shell_result.data or {}).get("console_records", [])
                        )
                    else:
                        event.tool_content = ShellToolContent(console="(No console)")
                elif event.tool_name == "file":
                    # 5.工具为file则将文件同步到对象存储
                    if "filepath" in event.function_args:
                        filepath = event.function_args["filepath"]
                        file_read_result = await self._sandbox.read_file(filepath)
                        file_content: str = (file_read_result.data or {}).get("content", "")
                        event.tool_content = FileToolContent(content=file_content)
                        # bugfix:修改为同步文件到storage
                        await self._sync_file_to_storage(filepath)
                    else:
                        event.tool_content = FileToolContent(content="(No Content)")
                elif event.tool_name in ["mcp", "a2a"]:
                    # 6.工具为mcp/a2a则处理调用结果
                    logger.info(f"处理MCP/A2A工具事件, function_result: {event.function_result}")
                    if event.function_result:
                        # 7.如果结果包含data则提取data
                        if hasattr(event.function_result, "data") and event.function_result.data:
                            logger.info(f"MCP/A2A工具调用结果: {event.function_result.data}")
                            event.tool_content = MCPToolContent(result=event.function_result.data) \
                                if event.tool_name == "mcp" \
                                else A2AToolContent(a2a_result=event.function_result.data)
                        elif hasattr(event.function_result, "success") and event.function_result.success:
                            # 8.mcp/a2a工具调用正常，但是无结果产生
                            logger.info(f"MCP/A2A工具调用成功返回，但无结果: {event.function_result}")
                            result_data = event.function_result.model_dump() \
                                if hasattr(event.function_result, "model_dump") \
                                else str(event.function_result)
                            event.tool_content = MCPToolContent(result=result_data) \
                                if event.tool_name == "mcp" \
                                else A2AToolContent(a2a_result=result_data)
                        else:
                            # 9.其他情况将结果转换成字符串进行传递
                            logger.info(f"MCP/A2A工具额记过: {event.function_result}")
                            event.tool_content = MCPToolContent(result=str(event.function_result)) \
                                if event.tool_name == "mcp" \
                                else A2AToolContent(a2a_result=str(event.function_result))
                    else:
                        logger.warning("MCP/A2A工具调用结果未发现")
                        event.tool_content = MCPToolContent(result="(MCP工具无可用结果)") \
                            if event.tool_name == "mcp" \
                            else A2AToolContent(a2a_result="(A2A智能体无可用结果)")
        except Exception as e:
            logger.exception(f"AgentTaskRunner生成工具内容失败: {str(e)}")

    async def _run_flow(self, message: Message) -> AsyncGenerator[BaseEvent, None]:
        """根据消息对象运行PlannerReActFlow"""
        # 1.判断传递的消息是否为空
        if not message.message:
            logger.warning(f"AgentTaskRunner接收了一条空消息")
            yield ErrorEvent(error="空消息错误")
            return

        # 2.调用流并运行获取事件信息
        async for event in self._flow.invoke(message):
            # 3.判断是否为工具事件，如果是则额外处理
            if isinstance(event, ToolEvent):
                await self._handle_tool_event(event)
            elif isinstance(event, MessageEvent):
                # 4.如果是消息事件则将AI消息事件中的附件同步到存储中
                await self._sync_message_attachments_to_storage(event)

            # 5.将事件直接返回
            yield event

    async def _cleanup_tools(self) -> None:
        """清理MCP和A2A工具资源，确保在同一任务上下文中释放

        注意：该方法必须在初始化MCP/A2A的同一个asyncio Task中调用，
        否则anyio的cancel scope会检测到任务上下文切换并抛出RuntimeError。
        """
        try:
            if self._mcp_tool:
                await self._mcp_tool.cleanup()
        except Exception as e:
            logger.warning(f"清理MCP工具资源时出错: {e}")
        try:
            if self._a2a_tool:
                await self._a2a_tool.manager.cleanup()
        except Exception as e:
            logger.warning(f"清理A2A工具资源时出错: {e}")

    async def invoke(self, task: Task) -> None:
        """根据传递的任务处理agent消息队列并运行agent流"""
        heartbeat_task = None
        try:
            # 1.确保沙箱、mcp、a2a均初始化完成
            self._flow.resume_harness()
            logger.info(f"AgentTaskRunner任务处理开始")
            await self._mark_task_status(task, TaskRunStatus.RUNNING)
            heartbeat_task = asyncio.create_task(self._heartbeat_loop(task))
            async with self._uow:
                await self._uow.session.update_status(self._session_id, SessionStatus.RUNNING)
            await self._sandbox.ensure_sandbox()
            await self._mcp_tool.initialize(self._mcp_config)
            await self._a2a_tool.initialize(self._a2a_config)

            # 2.循环读取任务中的输入消息队列
            while not await task.input_stream.is_empty():
                # 3.从输入流中获取数据
                event = await self._pop_event(task)
                message = ""

                # 4.判断事件类型是否为消息事件，如果是则处理消息并将附件同步到沙箱中
                if isinstance(event, MessageEvent):
                    self._current_trace_id = event.trace_id or str(uuid.uuid4())
                    event.trace_id = self._current_trace_id
                    message = event.message or ""
                    await self._sync_message_attachments_to_sandbox(event)
                    logger.info(f"AgentTaskRunner接收到新消息: {message[:50]}...")

                # 5.将消息事件转换称消息对象
                message_obj = Message(
                    message=message,
                    attachments=[attachment.filepath for attachment in event.attachments]
                )

                # 6.传递消息对象并运行PlannerReActFlow
                async for event in self._run_flow(message_obj):
                    # 7.将得到的事件添加到消息队列中
                    await self._put_and_add_event(task, event)
                    await self._heartbeat_task(task)

                    # 8.如果事件类型为标题事件则更新会话标题
                    if isinstance(event, TitleEvent):
                        async with self._uow:
                            await self._uow.session.update_title(self._session_id, event.title)
                    elif isinstance(event, MessageEvent):
                        # 9.如果事件为消息事件，则更新最新消息并新增未读消息数
                        async with self._uow:
                            await self._uow.session.update_latest_message(
                                self._session_id,
                                event.message,
                                event.created_at,
                            )
                            await self._uow.session.increment_unread_message_count(self._session_id)
                    elif isinstance(event, WaitEvent):
                        # 10.如果事件为等待，则更新会话状态并终止程序
                        async with self._uow:
                            await self._uow.session.update_status(self._session_id, SessionStatus.WAITING)
                        await self._mark_task_status(task, TaskRunStatus.WAITING)
                        return

                    # 11.判断如果输入消息队列为空则跳出循环
                    if not await task.input_stream.is_empty():
                        break

            # 12.更新会话状态为已完成
            async with self._uow:
                await self._uow.session.update_status(self._session_id, SessionStatus.COMPLETED)
            await self._mark_task_status(task, TaskRunStatus.COMPLETED)
        except asyncio.CancelledError:
            # 13.异步任务被取消，推送结束事件并跟新状态
            logger.info(f"AgentTaskRunner任务运行取消")
            await self._put_and_add_event(task, DoneEvent())
            async with self._uow:
                await self._uow.session.update_status(self._session_id, SessionStatus.COMPLETED)
            await self._mark_task_status(task, TaskRunStatus.CANCELLED)
            raise
        except HarnessViolation as e:
            logger.warning(f"Harness策略[{e.policy}]终止任务: {str(e)}")
            try:
                await self._put_and_add_event(
                    task,
                    ErrorEvent(
                        error=str(e),
                        code=e.policy,
                        details=e.details,
                    ),
                )
            except Exception as event_error:
                logger.warning(f"写入Harness错误事件失败: {str(event_error)}")
            async with self._uow:
                await self._uow.session.update_status(self._session_id, SessionStatus.COMPLETED)
            await self._mark_task_status(task, TaskRunStatus.FAILED, error=str(e))
        except Exception as e:
            # 14.记录日志并往任务队列/消息队列中写入异常事件并更新会话状态
            logger.exception(f"AgentTaskRunner运行出错: {str(e)}")
            try:
                await self._put_and_add_event(task, ErrorEvent(error=f"AgentTaskRunner出错: {str(e)}"))
            except Exception as event_error:
                logger.warning(f"写入AgentTaskRunner错误事件失败: {str(event_error)}")
            async with self._uow:
                await self._uow.session.update_status(self._session_id, SessionStatus.COMPLETED)
            await self._mark_task_status(task, TaskRunStatus.FAILED, error=str(e))
        finally:
            self._flow.pause_harness()
            if heartbeat_task:
                heartbeat_task.cancel()
                with suppress(asyncio.CancelledError):
                    await heartbeat_task
            # 15.在同一个asyncio Task上下文中清理MCP/A2A工具资源
            # 这是关键：streamablehttp_client内部使用anyio.create_task_group()，
            # 要求在同一个Task中进入和退出cancel scope，
            # 所以必须在invoke()的finally块（即初始化MCP的同一个Task）中清理
            await self._cleanup_tools()

    async def destroy(self) -> None:
        """销毁任务运行器并释放资源"""
        # 1.清除沙箱
        logger.info(f"开始清除销毁AgentTaskRunner资源")
        if self._sandbox:
            logger.info("销毁AgentTaskRunner中的沙箱环境")
            await self._sandbox.destroy()

        # 2.清除mcp和a2a工具（幂等操作，如果invoke()中已清理则不会重复执行）
        await self._cleanup_tools()

    async def on_done(self, task: Task) -> None:
        """任务结束时执行的回调函数"""
        logger.info(f"AgentTaskRunner任务执行结束")
