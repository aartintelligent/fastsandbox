"""Claude Code in a throw-away sandbox, through the socket alone.

The kit of the agent is forged without the `sbx` CLI, a sandbox is created
from it, the credentials found in the environment are given to that sandbox
only, and the terminal is plugged into the agent session, opened as `sbx run`
opens it. The sandbox is deleted when the session ends.

Like `sbx run claude [PATH] [-- AGENT_ARGS...]`, the example takes the
directory the agent works on, mounted read-write at the same path, and
arguments for the agent after `--`: options added to its default command, or a
prompt in its place. Without a directory, nothing of the host is mounted: the
agent works in the filesystem of the sandbox.

Credentials: an Anthropic key in `ANTHROPIC_API_KEY`: it reaches the agent as a
placeholder the proxy of the sandbox replaces in the requests to the hosts of
its service, and the agent never sees it. A secret stored with `sbx secret set`
serves as well; without any, log in inside the session with `/login`.

Run it with:

    just example agent-claude
    just example agent-claude ~/my-project
    just example agent-claude ~/my-project -- "explain this project"
"""

from __future__ import annotations

from common import agent

if __name__ == "__main__":
    agent.main("claude")
