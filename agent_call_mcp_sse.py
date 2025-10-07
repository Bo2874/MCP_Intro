import asyncio
import os
import shutil
from openai import AsyncOpenAI
from agents import Agent, Runner, set_default_openai_client, set_default_openai_api
from agents.mcp import MCPServer, MCPServerSse
from agents.model_settings import ModelSettings
from dotenv import load_dotenv

# ------------------------------------------
# ⚙️ Cấu hình OpenAI API chính thức
# ------------------------------------------
# Bạn cần đặt biến môi trường OPENAI_API_KEY
load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise RuntimeError("❗ Thiếu OPENAI_API_KEY trong môi trường.")

# Tạo client OpenAI chính thức (dùng API gốc, không phải server local)
openai_client = AsyncOpenAI(api_key=OPENAI_API_KEY)
set_default_openai_client(openai_client)

# Dùng Chat Completions API
set_default_openai_api("chat_completions")

# Model dùng GPT-5 (API chính thức)
MODEL = "gpt-5"


# ------------------------------------------
# 🚀 Hàm chạy Agent với MCP Server
# ------------------------------------------
async def run(mcp_server: MCPServer):
    """
    Tạo Agent kết nối với MCP Server và dùng GPT-5 để gọi tool qua SSE.
    """
    agent = Agent(
        name="Assistant",
        model=MODEL,
        instructions="Use the tools to answer user questions accurately.",
        mcp_servers=[mcp_server],
        model_settings=ModelSettings(tool_choice="auto"),
    )

    message = "What is the temperature in Hanoi?"
    print(f"\n🌤️ Running test message: {message}\n")

    try:
        # Lần chạy đầu
        result = await Runner.run(
            starting_agent=agent,
            input=[{"role": "user", "content": message}],
            max_turns=10,
        )

        print("\n🧠 GPT-5 Output:")
        print(result)
        print("\n📜 Raw responses:")
        print(result.raw_responses)

        # Lần chạy cuối để hoàn thiện hội thoại
        new_input = result.to_input_list() + [{"role": "user", "content": message}]
        final_result = await Runner.run(agent, new_input)
        print("\n✅ Final Answer:")
        print(final_result.final_output)

    except Exception as e:
        print(f"❌ Error during run: {e}")


# ------------------------------------------
# 🔌 Khởi tạo và chạy MCP Server SSE
# ------------------------------------------
async def main():
    async with MCPServerSse(
        name="SSE Python Server",
        params={"url": "http://localhost:8000/sse"},
    ) as server:
        await run(server)


# ------------------------------------------
# 🏁 Entry Point
# ------------------------------------------
if __name__ == "__main__":
    # if not shutil.which("uv"):
    #     raise RuntimeError(
    #         "❗ 'uv' chưa được cài đặt. Vui lòng cài: https://docs.astral.sh/uv/getting-started/installation/"
    #     )

    asyncio.run(main())
