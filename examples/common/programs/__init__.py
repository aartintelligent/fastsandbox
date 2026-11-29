"""The programs the examples run inside a sandbox.

Each one is a script copied into the sandbox by the example that runs it
(`Sandbox.write_file`, executable), and imports nothing of the examples or of
fastsandbox. `tools.py` is of the Python standard library alone, run with the
`python3` of the sandbox, and keeps to Python 3.11. `mcp_client.py` is the
client of the official MCP Python SDK, which it declares as inline script
metadata: `uv run`, which the kits of `sbx` hold, installs the SDK in the
sandbox on first use.
"""
