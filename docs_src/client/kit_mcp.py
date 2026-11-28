import secrets

import fastsandbox
from fastsandbox import Kit, McpServer, Mixin

# A server a process of the host serves on a port of its loopback.
tools = McpServer.host("project-tools", 47813)
# Registered in Claude Code when the sandbox is created, its host allowed.
KIT = Kit(base="claude", mixins=(Mixin.mcp("claude", tools),))


async def main() -> None:
    client = await fastsandbox.connect()
    # The token is the sandbox's own: the server checks it in each request.
    token = secrets.token_urlsafe(32)
    async with client.create(kit=KIT, env=tools.env(token)) as sandbox:
        print(f"{sandbox.name}: {tools.name} at {tools.url}, its token in {tools.token_env}")


if __name__ == "__main__":
    fastsandbox.run(main())
