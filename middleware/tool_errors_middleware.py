from typing import Any

from langchain.agents.middleware import wrap_tool_call
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from tools.errors import ToolError


GENERIC_TOOL_ERROR = (
    "Something went wrong with this tool. Tell the patient we could not do it "
    "right now and offer to try again."
)


@wrap_tool_call
def handle_tool_errors(request, handler) -> ToolMessage | Command[Any]:
    tool_call_id = request.tool_call["id"]
    tool_name = request.tool_call["name"]
    try:
        result = handler(request)
    except ToolError as exc:
        return ToolMessage(
            content=str(exc),
            tool_call_id=tool_call_id,
            name=tool_name,
            status="error",
        )
    except Exception as exc:
        print(f"Tool {tool_name} failed: {exc}")
        return ToolMessage(
            content=GENERIC_TOOL_ERROR,
            tool_call_id=tool_call_id,
            name=tool_name,
            status="error",
        )

    if isinstance(result, ToolMessage):
        return result.model_copy(update={"status": "success"})
    return result
