"""What the fastsandbox examples share, and that is not a use of the library.

Each example is a tutorial in a file: every call to the library is written in the example
itself, even when several examples make the same calls. This package holds only the plumbing
that would hide what an example shows if it were written there:

- `terminal` relays the local terminal to an interactive session: raw mode, window size, the end
  of input;
- `host` gathers what `sbx run` passes from the host to an agent session: the SSH agent of the
  sandbox, the terminal, the time zone and the desktop session;
- `mcp` is the MCP server of the examples (served on the host over HTTP, or on standard input and
  output when `sbx` starts the script), its registration with the `sbx` CLI, and the MCP client
  the examples run inside a sandbox;
- `summary` turns the JSON events an agent writes into one readable line each;
- `project` writes the task of the unattended agents, a calculator whose test suite fails;
- `programs/` holds the scripts run inside sandboxes, the MCP client of the official SDK among
  them, and `task/` the files of the task.

The examples run from the repository root with `just example <name>`, which puts `examples/`
first on the module path: they import this package as `common`.
"""
