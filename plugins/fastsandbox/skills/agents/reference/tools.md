# MCP tools for an agent

Full page: https://aartintelligent.github.io/fastsandbox/agents/tools/

An agent reaches MCP servers in one of two ways:

- **Registered in the agent** (Claude Code, Copilot and OpenCode, for now):
  `@app.agent("claude", mcp=[server, ...])` registers the servers in the
  configuration of the agent when the sandbox of each run is created
  (`claude mcp add`, inside the sandbox) and allows their hosts;
  `ctx.mcp_token(name)` is the token of a server of the host, drawn for that
  run, which the server is to check. Nothing is registered with the daemon or
  written on the host; the `sbx` CLI is not needed. Prefer it.
- **Through the MCP gateway** of the sandbox, at
  `http://mcp-gateway.docker.internal/mcp`: servers registered on the host with
  `sbx mcp add`, which a task loads into the gateway of its sandbox.

## API

- `@app.agent(agent, *, mcp=[...], ...)`: the servers of the task; a server of
  the host gets a token of 32 random bytes per run, in the variable
  `DOCKER_SANDBOX_MCP_<NAME>_TOKEN` of the sandbox. `ctx.mcp_token(name) -> str`
  gives it to the task (`TaskError` for a server the task does not register);
  the server of the host accepts the tokens of the runs, and no other.

- `McpServer.host(name, port)`: a server a program of the host serves on
  `127.0.0.1:<port>`, in any language, over streamable HTTP; the sandbox
  reaches it at `http://host.docker.internal:<port>/mcp`. Its bearer token is
  read from the variable `token_env`, `DOCKER_SANDBOX_MCP_<NAME>_TOKEN`.
- `McpServer.remote(name, url)`: a remote server the agent calls itself;
  `.with_bearer_env(env)` sends the content of the variable `env` of the
  sandbox as its bearer.
- `McpServer.stdio(name, program)`: a program the agent starts in the
  sandbox, as `agent`, over its standard input and output; `.with_args(*args)`
  gives it arguments. No token, no host; its program is installed by another
  mixin or the image of the kit.
- `server.kind` (`host`, `remote`, `stdio`), `name`, `url`, `token_env`,
  `port`, `command`; `server.to_json()` is its JSON form in the crate,
  `McpServer.from_json(form)` reads one.
- `server.env(token) -> dict[str, str]`: the variable of the creation request
  that gives the server its token; `ValueError` for a server without one.
- What `mcp=` does, the launch builds: the mixin `/kits/docker-sandbox-mcp-<agent>`
  (`Mixin.mcp(agent, *servers)`, for the client), whose install commands
  register the servers. An agent other than `claude`, `copilot` or `opencode`,
  two servers of the same name, a name, URL or variable it cannot register, a
  stdio server given a token or a server at a URL given arguments fail the run
  before anything is created (`InvalidKitError` or `InvalidSpecError`). Do not
  compose `Mixin.mcp` and draw a token by hand in a task: `mcp=` does both,
  per run.
- `await ctx.sandbox.load_mcp_server(server)`: loads a server registered with
  `sbx mcp add` into the gateway of the run's sandbox; raises `NotFoundError`
  when the server is not registered. Returns the loaded server.
- `await ctx.sandbox.unload_mcp_server(server)`: unloads it; `NotFoundError`
  when it is not loaded.
- `await ctx.sandbox.mcp_gateway()`: the gateway (`url`, `servers`, whether
  they are static, ...).
- `await client.mcp.check_registration(McpServerCheck.local(name, command))` or
  `McpServerCheck.remote(name, url)`: whether the MCP policy lets `sbx mcp add`
  register a server; nothing is registered.

## Example

```python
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
```

A remote server: `mcp=[McpServer.remote("search", "https://mcp.example.com/mcp")]`
(its host is allowed by the mixin); a program in the sandbox:
`mcp=[McpServer.stdio("lint", "ruff-mcp").with_args("--stdio")]`.

Through the gateway instead, for a server registered with
`sbx mcp add docs-tools ...`: keep the agent's own kit and call
`await ctx.sandbox.load_mcp_server("docs-tools")` before prompting.

## Gotchas

- A server of the host listens on `127.0.0.1:<port>`: the proxy forwards the
  requests of the sandbox there as `localhost:<port>`, which the MCP Python
  SDK, guarded against DNS rebinding, accepts as it is.
- The proxy writes no secret into requests to the host: the sandbox holds the
  token of a server of the host, and only that token tells it apart from the
  other processes of the host. The run draws it; have the server accept the
  tokens `ctx.mcp_token` gives, while their runs last, and refuse any other.
- Never put a real key in `env`, which is in clear in the sandbox. An agent
  task has no key of its own beside those of its agent: a remote server behind
  a key needs a sandbox launched with the client, whose spec gives the key
  (`KeySpec.for_hosts(env, [host])`) for the variable of `with_bearer_env`, so
  that the sandbox sees a placeholder.
- The token is not part of the mixin: one forged package serves sandboxes with
  tokens of their own. A new port is a new mixin, and a new composition, whose
  kit images the daemon keeps beside the others: serve on the same port from
  one run to the next, not on a free one each time.
- Name the server in the prompt so the agent reaches for its tools.
- The gateway is dynamic by default: besides the loaded servers it offers
  `mcp-find` and `mcp-add`, so the agent can load any server registered on the
  host by itself. Loading from the task guarantees a server, it does not keep
  the others out. A static set of servers is created through the client
  (`request.with_static_mcp_servers(...)` on a kit package's request).
- Tool names are not prefixed by server: two servers with a tool of the same
  name cannot be loaded together.
- A remote server of the gateway behind a token is registered with a
  placeholder in its header; the token is stored as the `sbx` secret
  `mcp:<server>:<placeholder>`, filled in by the gateway: the sandbox never
  holds it. Never put the token in the task or the prompt.
