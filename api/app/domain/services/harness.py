import json
from dataclasses import dataclass
from typing import Any, Dict, Optional

from app.domain.models.app_config import AgentConfig


STRUCTURED_OUTPUT_RETRY_PROMPT = """
你上一次输出的结构化 JSON 没有通过后端校验。

输出类型:
{output_name}

错误信息:
{error}

上一次输出:
```json
{invalid_output}
```

请只重新输出一个完整、合法、满足 schema 的 JSON 对象。
不要解释，不要输出 Markdown，不要添加 JSON 以外的内容。
"""


@dataclass
class ToolCallHarnessState:
    """State used to detect tool-call loops inside one agent invoke."""
    tool_call_count: int = 0
    repeated_tool_signature: Optional[str] = None
    repeated_tool_count: int = 0


class HarnessViolation(RuntimeError):
    """Raised when deterministic harness rules reject an agent action."""


class AgentHarness:
    """Policy, validation and feedback layer outside the LLM."""

    def __init__(self, agent_name: str, agent_config: AgentConfig) -> None:
        self.agent_name = agent_name
        self.agent_config = agent_config

    @classmethod
    def _tool_signature(cls, function_name: str, function_args: Dict[str, Any]) -> str:
        try:
            signature_args = json.dumps(function_args, sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            signature_args = str(function_args)
        return f"{function_name}:{signature_args}"

    def check_tool_call(
            self,
            state: ToolCallHarnessState,
            function_name: str,
            function_args: Dict[str, Any],
    ) -> None:
        """Apply deterministic guardrails before a tool call is executed."""
        state.tool_call_count += 1
        if state.tool_call_count > self.agent_config.max_step_tool_calls:
            raise HarnessViolation(
                f"Agent单次步骤工具调用超过上限: "
                f"{self.agent_config.max_step_tool_calls}, 已停止以避免死循环"
            )

        tool_signature = self._tool_signature(function_name, function_args)
        if tool_signature == state.repeated_tool_signature:
            state.repeated_tool_count += 1
        else:
            state.repeated_tool_signature = tool_signature
            state.repeated_tool_count = 1

        if state.repeated_tool_count >= self.agent_config.repeated_tool_call_threshold:
            raise HarnessViolation(
                f"检测到Agent连续{state.repeated_tool_count}次重复调用工具"
                f"[{function_name}]且参数相同，已停止以避免死循环"
            )

    def build_structured_retry_prompt(
            self,
            output_name: str,
            error: str,
            invalid_output: str,
    ) -> str:
        """Build a correction prompt when structured output validation fails."""
        return STRUCTURED_OUTPUT_RETRY_PROMPT.format(
            output_name=output_name,
            error=error[:2000],
            invalid_output=(invalid_output or "")[:8000],
        )
