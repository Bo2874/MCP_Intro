import asyncio
from contextlib import AsyncExitStack
from mcp import ClientSession
from mcp.client.sse import sse_client
from openai import OpenAI
from dotenv import load_dotenv
import json
import os
from typing import Any

# -------------------------------------------------
# Load environment variables
# -------------------------------------------------
load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not OPENAI_API_KEY:
    raise RuntimeError("❌ OPENAI_API_KEY is not set in environment variables.")

# Luôn sử dụng model GPT-5
MODEL = "gpt-5"

# Tạo client OpenAI
client = OpenAI(api_key=OPENAI_API_KEY)


# -------------------------------------------------
# Quản lý kết nối tới các MCP server qua SSE
# -------------------------------------------------
class ConnectionManager:
    def __init__(self, sse_server_map):
        self.sse_server_map = sse_server_map
        self.sessions = {}
        self.exit_stack = AsyncExitStack()

    async def initialize(self):
        # Kết nối tới tất cả MCP server
        for server_name, url in self.sse_server_map.items():
            print(f"🔌 Connecting to MCP server: {server_name} -> {url}")
            sse_transport = await self.exit_stack.enter_async_context(sse_client(url=url))
            read, write = sse_transport
            session = await self.exit_stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self.sessions[server_name] = session
            print(f"✅ Connected to {server_name}")

    async def list_tools(self):
        tool_map = {}
        consolidated_tools = []
        for server_name, session in self.sessions.items():
            tools = await session.list_tools()
            tool_map.update({tool.name: server_name for tool in tools.tools})
            consolidated_tools.extend(tools.tools)
        return tool_map, consolidated_tools

    async def call_tool(self, tool_name, arguments, tool_map):
        server_name = tool_map.get(tool_name)
        if not server_name:
            print(f"⚠️ Tool '{tool_name}' not found.")
            return None

        session = self.sessions.get(server_name)
        if session:
            result = await session.call_tool(tool_name, arguments=arguments)
            try:
                if hasattr(result, "content") and result.content:
                    if isinstance(result.content, list) and hasattr(result.content[0], "text"):
                        return result.content[0].text
                    return str(result.content)
                return str(result)
            except Exception:
                return str(result)

    async def close(self):
        await self.exit_stack.aclose()


# -------------------------------------------------
# Helper: gọi API OpenAI chat trong thread (tránh block asyncio)
# -------------------------------------------------
async def create_chat_completion_async(client: OpenAI, model: str, messages: list, tools: list | None = None) -> Any:
    def sync_call():
        kwargs = {"model": model, "messages": messages}
        if tools:
            kwargs["tools"] = tools
        return client.chat.completions.create(**kwargs)

    return await asyncio.to_thread(sync_call)


# -------------------------------------------------
# Hàm chính: Chat và gọi tool động qua MCP
# -------------------------------------------------
async def chat(
    input_messages,
    tool_map,
    tools,
    max_turns=3,
    connection_manager=None,
):
    chat_messages = input_messages[:]
    for _ in range(max_turns):
        result = await create_chat_completion_async(client, MODEL, chat_messages, tools=tools)
        choice = result.choices[0]
        finish_reason = getattr(choice, "finish_reason", None)
        assistant_message = getattr(choice, "message", None)

        if finish_reason == "tool_calls":
            chat_messages.append(assistant_message)

            for tool_call in assistant_message.tool_calls:
                tool_name = tool_call.function.name
                raw_args = tool_call.function.arguments
                try:
                    tool_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except Exception:
                    tool_args = raw_args

                server_name = tool_map.get(tool_name, "")
                yield {
                    "role": "assistant",
                    "content": (
                        f"**Tool Call**\n"
                        f"**Tool Name:** `{tool_name}` (from `{server_name}`)\n"
                        f"**Input:**\n```json\n{json.dumps(tool_args, indent=2)}\n```"
                    ),
                }

                observation = await connection_manager.call_tool(tool_name, tool_args, tool_map)
                try:
                    obs_pretty = json.dumps(observation, indent=2, ensure_ascii=False)
                except Exception:
                    obs_pretty = str(observation)

                yield {
                    "role": "assistant",
                    "content": (
                        f"**Tool Observation**\n"
                        f"**Tool Name:** `{tool_name}` (from `{server_name}`)\n"
                        f"**Output:**\n```json\n{obs_pretty}\n```\n---"
                    ),
                }

                chat_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": str(observation),
                    }
                )
        else:
            content = assistant_message.content if assistant_message else getattr(choice, "text", "")
            yield {"role": "assistant", "content": content}
            return

    # Nếu hết vòng lặp, tạo phản hồi cuối
    result = await create_chat_completion_async(client, MODEL, chat_messages)
    final_choice = result.choices[0]
    final_message = getattr(final_choice, "message", None)
    final_content = final_message.content if final_message else getattr(final_choice, "text", "")
    yield {"role": "assistant", "content": final_content}


# -------------------------------------------------
# Chạy chính
# -------------------------------------------------
if __name__ == "__main__":
    sse_server_map = {
        "python_executor_mcp": "http://localhost:8000/sse",
    }

    async def main():
        connection_manager = ConnectionManager(sse_server_map)
        await connection_manager.initialize()

        tool_map, tool_objects = await connection_manager.list_tools()

        # ✅ Fix lỗi "additionalProperties" bằng cách đảm bảo schema hợp lệ
        tools_json = []
        for tool in tool_objects:
            schema = dict(tool.inputSchema)
            if "type" not in schema:
                schema["type"] = "object"
            if "properties" not in schema:
                schema["properties"] = {}
            schema.setdefault("additionalProperties", False)

            tools_json.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "strict": True,
                        "parameters": schema,
                    },
                }
            )

        # Tin nhắn đầu vào
        input_messages = [
            {"role": "system", "content": "Use the tools to answer the questions."},
            {"role": "user", "content": "What is temperature in Hanoi?"},
        ]

        # Thực hiện hội thoại
        async for response in chat(
            input_messages,
            tool_map,
            tools=tools_json,
            connection_manager=connection_manager,
        ):
            print(response)

        await connection_manager.close()

    asyncio.run(main())
