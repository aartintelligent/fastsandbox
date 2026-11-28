"""Claude Code in a throw-away sandbox, with the MCP server of the examples.

The example registers itself as a local MCP server (`sbx mcp add`), checks it
against the MCP policy of the daemon, loads it into the gateway of the sandbox,
calls its `sum` tool from inside the sandbox, then starts the agent session:
ask the agent to call the `sum`, `echo` or `host_time` tool. The sandbox and
the registration are removed when the session ends. When `sbx` starts this
script as the MCP server, it serves MCP on its standard input and output
instead of running the example.

It takes the arguments of `agent-claude`: the directory the agent works on,
mounted read-write at the same path, and arguments for the agent after `--`.

Credentials: an Anthropic key in `ANTHROPIC_API_KEY`: it reaches the agent as a
placeholder the proxy of the sandbox replaces in the requests to the hosts of
its service, and the agent never sees it. A secret stored with `sbx secret set`
serves as well; without any, log in inside the session with `/login`.

Run it with:

    just example agent-claude-mcp
    just example agent-claude-mcp ~/my-project
    just example agent-claude-mcp ~/my-project -- "explain this project"
"""

from __future__ import annotations

from common import agent

if __name__ == "__main__":
    agent.main("claude", with_mcp=True)
