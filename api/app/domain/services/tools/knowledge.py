from copy import deepcopy
from typing import Any, Dict, List, Optional

from app.domain.models.tool_result import ToolResult
from app.domain.services.skills.knowledge import KnowledgeSkill
from .base import BaseTool, tool


class KnowledgeTool(BaseTool):
    """RAG retrieval tool backed by KnowledgeSkill."""

    name: str = "knowledge"

    def __init__(self, knowledge_skill: KnowledgeSkill, session_id: str) -> None:
        super().__init__()
        self._knowledge_skill = knowledge_skill
        self._session_id = session_id

    def get_tools(self) -> List[Dict[str, Any]]:
        """Return tool schemas with compact guidance loaded from SKILL.md."""
        tools = deepcopy(super().get_tools())
        guidance = self._knowledge_skill.runtime_guidance()
        if not guidance:
            return tools
        for tool_schema in tools:
            function_schema = tool_schema.get("function", {})
            description = function_schema.get("description", "")
            if "Skill guidance:" not in description:
                function_schema["description"] = f"{description}\n\nSkill guidance: {guidance}"
        return tools

    @tool(
        name="knowledge_search",
        description=(
            "内部知识库检索工具。当问题涉及项目文档、业务知识、用户上传的长期资料、"
            "或需要优先使用私有知识时，必须先调用该工具。返回的 results 是证据片段，"
            "citations 是可引用来源；如果没有命中，再考虑使用 search_web 做外部搜索。"
        ),
        parameters={
            "query": {
                "type": "string",
                "description": "面向知识库检索的查询语句，提取用户问题中的核心实体、模块名和关键词。"
            },
            "knowledge_base_id": {
                "type": "string",
                "description": "知识库标识，默认 default。"
            },
            "top_k": {
                "type": "integer",
                "description": "返回片段数量，默认 5，系统会限制最大值。"
            },
            "include_session": {
                "type": "boolean",
                "description": "是否同时检索当前会话绑定的临时知识，默认 true。"
            },
        },
        required=["query"],
    )
    async def knowledge_search(
            self,
            query: str,
            knowledge_base_id: Optional[str] = "default",
            top_k: Optional[int] = None,
            include_session: bool = True,
    ) -> ToolResult[Dict[str, Any]]:
        """Search internal knowledge and return evidence with citations."""
        results = await self._knowledge_skill.search_for_session(
            session_id=self._session_id,
            query=query,
            knowledge_base_id=knowledge_base_id or "default",
            include_session=include_session,
            top_k=top_k,
        )
        payload = self._knowledge_skill.format_search_payload(results)
        return ToolResult(
            success=True,
            message=f"内部知识库命中 {len(results)} 条片段",
            data=payload,
        )
