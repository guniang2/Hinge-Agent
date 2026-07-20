import logging
import json
from typing import List, Dict, Any, Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class Memory(BaseModel):
    """记忆类，定义Agent的记忆基础信息"""
    messages: List[Dict[str, Any]] = Field(default_factory=list)
    summary: Optional[str] = None
    summary_revision: int = 0

    @classmethod
    def get_message_role(cls, message: Dict[str, Any]) -> str:
        """根据传递的消息来获取消息的角色信息"""
        return message.get("role")

    def add_message(self, message: Dict[str, Any]) -> None:
        """往记忆中添加一条消息"""
        self.messages.append(message)

    def add_messages(self, messages: List[Dict[str, Any]]) -> None:
        """往记忆中添加多条消息"""
        self.messages.extend(messages)

    def get_messages(self) -> List[Dict[str, Any]]:
        """获取记忆中的所有消息列表"""
        return self.messages

    def get_last_message(self) -> Optional[Dict[str, Any]]:
        """获取记忆中的最后一条消息，如果不存在则返回None"""
        return self.messages[-1] if len(self.messages) > 0 else None

    def roll_back(self) -> None:
        """回滚记忆，删除最后一条消息"""
        self.messages = self.messages[:-1]

    @classmethod
    def estimate_message_tokens(cls, message: Dict[str, Any]) -> int:
        """估算单条消息的token数，用字符数近似，避免引入额外tokenizer依赖"""
        try:
            text = json.dumps(message, ensure_ascii=False, default=str)
        except Exception:
            text = str(message)
        return max(1, len(text) // 4)

    def estimate_tokens(self) -> int:
        """估算当前记忆的总token数"""
        total = sum(self.estimate_message_tokens(message) for message in self.messages)
        if self.summary:
            total += max(1, len(self.summary) // 4)
        return total

    @staticmethod
    def _is_safe_recent_message(message: Dict[str, Any]) -> bool:
        """判断消息是否可以在摘要压缩后原样保留，避免残留不完整tool链"""
        role = message.get("role")
        if role == "tool":
            return False
        if message.get("tool_calls"):
            return False
        return role in ["user", "assistant"]

    def compact_tool_outputs(self) -> None:
        """规则压缩大体积工具输出和推理内容"""
        # 1.循环遍历所有的消息列表
        for message in self.messages:
            # 2.判断消息的角色是否为tool
            if self.get_message_role(message) == "tool":
                if message.get("function_name") in ["browser_view", "browser_navigate"]:
                    message["content"] = "(removed)"
                    logger.debug(f"从记忆中移除对应工具的结果: {message['function_name']}")

            # 3.压缩记忆时reasoning_content内容可以去除压缩上下文
            if "reasoning_content" in message:
                logger.debug(f"从记忆中移除工具思考结果: {message['reasoning_content'][:50]}...")
                del message["reasoning_content"]

    def compact(self, summary: Optional[str] = None, recent_message_count: int = 12) -> None:
        """压缩记忆；传入summary时执行摘要式压缩，否则只做规则压缩"""
        self.compact_tool_outputs()

        if not summary:
            return

        system_message = next(
            (message for message in self.messages if self.get_message_role(message) == "system"),
            None,
        )
        recent_messages = [
            message
            for message in self.messages
            if self._is_safe_recent_message(message)
        ][-recent_message_count:]

        compacted_messages: List[Dict[str, Any]] = []
        if system_message:
            compacted_messages.append(system_message)

        self.summary = summary
        self.summary_revision += 1
        compacted_messages.append({
            "role": "system",
            "content": (
                "以下是已经压缩过的历史上下文摘要。继续执行任务时必须把它当作已发生事实，"
                "但不要把摘要原文直接复述给用户。\n\n"
                f"{summary}"
            ),
        })
        compacted_messages.extend(recent_messages)
        self.messages = compacted_messages

    @property
    def empty(self) -> bool:
        """只读属性，检查记忆是否为空"""
        return len(self.messages) == 0
