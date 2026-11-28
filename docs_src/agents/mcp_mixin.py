import contextlib
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

from fastsandbox import Context, FastSandbox, McpServer, WorkspaceDir

# Served by this program on 127.0.0.1:47813: it accepts the tokens of the runs, and no other.
tools = McpServer.host("docs-tools", 47813)


@contextlib.asynccontextmanager
async def lifespan(app: FastSandbox) -> AsyncIterator[dict[str, Any]]:
    # The tokens the server of the host checks in the `Authorization` header of a request.
    yield {"tokens": set()}


app = FastSandbox("docs-checks", lifespan=lifespan)


@app.agent("claude", mcp=[tools], timeout="20m")
async def check_docs(ctx: Context, repo: Annotated[Path, WorkspaceDir(clone=True)]) -> str:
    """Has Claude Code check a README against the docs, with the tools of an MCP server."""
    token = ctx.mcp_token("docs-tools")
    ctx.state["tokens"].add(token)
    try:
        workdir = str(repo.resolve())
        await ctx.agent.prompt(
            "With the tools of the docs-tools MCP server, check that README.md matches "
            "the documentation, and write what differs to DIFFERENCES.md.",
            working_dir=workdir,
        )
        return await ctx.sandbox.read_text(f"{workdir}/DIFFERENCES.md")
    finally:
        ctx.state["tokens"].discard(token)
