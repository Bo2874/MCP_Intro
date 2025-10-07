from mcp.server.fastmcp import FastMCP

# Mặc định ở cổng 8000
mcp = FastMCP(
    name='mcp-server'
)

@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two numbers"""
    return a+b

@mcp.tool()
def get_current_temperature_by_city(city_name: str) -> str:
    """Get current temperature of a city"""
    # Hanh dong o day
    return "20 degrees celsius"

# Resource: Cung cap tai nguyen nao do
# Prompt: Query len de lay 1 prompt cho 1 tinh huong nao do

@mcp.resource("resource://ma_so_thue")
def get_ma_so_thue() -> str:
    "Get tax code"
    return "28072004"

@mcp.resource("resource://say_hi/{name}")
def say_hi(name: str) -> str:
    """Say hi to people with name"""
    return "Hello {}".format(name)

@mcp.prompt()
def review_sentence(sentence: str) -> str:
    """"""
    return "Review this sentence, remove any personal information: {}".format(sentence)


if __name__ == "__main__":
    #Initialize and run the server
    print("Listening....")
    mcp.run(transport='sse')