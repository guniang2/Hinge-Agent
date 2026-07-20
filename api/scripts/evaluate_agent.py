import argparse
import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx


TERMINAL_EVENTS = {"done", "error", "wait"}


@dataclass
class EvalCase:
    id: str
    input: str
    attachments: List[str] = field(default_factory=list)
    expected_keywords: List[str] = field(default_factory=list)
    required_tools: List[str] = field(default_factory=list)
    timeout_seconds: int = 300


@dataclass
class EvalResult:
    id: str
    success: bool
    status: str
    elapsed_seconds: float
    event_count: int
    step_count: int
    tool_call_count: int
    error: Optional[str] = None
    missing_keywords: List[str] = field(default_factory=list)
    missing_tools: List[str] = field(default_factory=list)


def _unwrap_response(payload: Dict[str, Any]) -> Dict[str, Any]:
    data = payload.get("data")
    return data if isinstance(data, dict) else payload


def _parse_sse_block(block: str) -> Optional[Dict[str, Any]]:
    event_type = "message"
    data_lines = []
    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(":"):
            continue
        if line.startswith("event:"):
            event_type = line[len("event:"):].strip()
        elif line.startswith("data:"):
            data_lines.append(line[len("data:"):].strip())
    if not data_lines:
        return None
    data_text = "\n".join(data_lines)
    try:
        data = json.loads(data_text)
    except json.JSONDecodeError:
        data = {"raw": data_text}
    return {"type": event_type, "data": data}


async def _stream_chat(
        client: httpx.AsyncClient,
        session_id: str,
        case: EvalCase,
) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    buffer = ""
    async with client.stream(
            "POST",
            f"/api/sessions/{session_id}/chat",
            json={"message": case.input, "attachments": case.attachments},
            timeout=case.timeout_seconds,
    ) as response:
        response.raise_for_status()
        async for chunk in response.aiter_text():
            buffer += chunk
            while "\n\n" in buffer:
                block, buffer = buffer.split("\n\n", 1)
                event = _parse_sse_block(block)
                if not event:
                    continue
                events.append(event)
                if event["type"] in TERMINAL_EVENTS:
                    return events
    if buffer.strip():
        event = _parse_sse_block(buffer)
        if event:
            events.append(event)
    return events


def _score_case(case: EvalCase, events: List[Dict[str, Any]], elapsed: float) -> EvalResult:
    final_text_parts = []
    tools_used = []
    error = None
    terminal = "ended"
    step_count = 0
    tool_call_count = 0

    for event in events:
        event_type = event.get("type")
        data = event.get("data") or {}
        if event_type == "message":
            final_text_parts.append(str(data.get("message", "")))
        elif event_type == "tool":
            tool_call_count += 1
            name = data.get("name")
            if name:
                tools_used.append(name)
        elif event_type == "step":
            step_count += 1
        elif event_type == "error":
            terminal = "error"
            error = str(data.get("error", "unknown error"))
        elif event_type == "wait":
            terminal = "wait"
        elif event_type == "done":
            terminal = "done"

    final_text = "\n".join(final_text_parts)
    missing_keywords = [
        keyword for keyword in case.expected_keywords
        if keyword.lower() not in final_text.lower()
    ]
    missing_tools = [
        tool for tool in case.required_tools
        if tool not in tools_used
    ]
    success = terminal == "done" and not missing_keywords and not missing_tools and error is None

    return EvalResult(
        id=case.id,
        success=success,
        status=terminal,
        elapsed_seconds=round(elapsed, 2),
        event_count=len(events),
        step_count=step_count,
        tool_call_count=tool_call_count,
        error=error,
        missing_keywords=missing_keywords,
        missing_tools=missing_tools,
    )


async def run_case(client: httpx.AsyncClient, case: EvalCase) -> EvalResult:
    start = time.perf_counter()
    try:
        create_response = await client.post("/api/sessions", json={})
        create_response.raise_for_status()
        session_data = _unwrap_response(create_response.json())
        session_id = session_data.get("session_id")
        if not session_id:
            raise RuntimeError(f"create session response missing session_id: {session_data}")
        events = await _stream_chat(client, session_id, case)
        return _score_case(case, events, time.perf_counter() - start)
    except Exception as e:
        return EvalResult(
            id=case.id,
            success=False,
            status="runner_error",
            elapsed_seconds=round(time.perf_counter() - start, 2),
            event_count=0,
            step_count=0,
            tool_call_count=0,
            error=str(e),
        )


def load_cases(path: str) -> List[EvalCase]:
    with open(path, "r", encoding="utf-8") as f:
        raw_cases = json.load(f)
    return [EvalCase(**case) for case in raw_cases]


def print_report(results: List[EvalResult]) -> None:
    total = len(results)
    passed = sum(1 for result in results if result.success)
    waiting = sum(1 for result in results if result.status == "wait")
    failed = total - passed
    avg_elapsed = round(sum(result.elapsed_seconds for result in results) / total, 2) if total else 0
    avg_tools = round(sum(result.tool_call_count for result in results) / total, 2) if total else 0

    print(json.dumps({
        "total": total,
        "passed": passed,
        "failed": failed,
        "waiting": waiting,
        "success_rate": round(passed / total, 4) if total else 0,
        "avg_elapsed_seconds": avg_elapsed,
        "avg_tool_calls": avg_tools,
        "results": [result.__dict__ for result in results],
    }, ensure_ascii=False, indent=2))


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run Hinge-Agent agent evaluation cases.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8088", help="Hinge-Agent gateway URL")
    parser.add_argument("--cases", required=True, help="Path to evaluation cases JSON")
    parser.add_argument("--concurrency", type=int, default=1, help="Concurrent cases")
    args = parser.parse_args()

    cases = load_cases(args.cases)
    limits = httpx.Limits(max_connections=max(1, args.concurrency), max_keepalive_connections=args.concurrency)
    async with httpx.AsyncClient(base_url=args.base_url.rstrip("/"), limits=limits) as client:
        semaphore = asyncio.Semaphore(args.concurrency)

        async def guarded(case: EvalCase) -> EvalResult:
            async with semaphore:
                return await run_case(client, case)

        results = await asyncio.gather(*(guarded(case) for case in cases))
    print_report(results)


if __name__ == "__main__":
    asyncio.run(main())
