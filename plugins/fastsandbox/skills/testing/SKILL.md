---
name: testing
description: Testing code that uses fastsandbox without Docker Sandboxes - `FakeDaemon` (a fake sandboxd on a Unix socket, `on_exec`, `route`, `requests_to`, `sandboxes`, `rules`, `files`, `requests`), the published kits it serves so that kits are forged against it (`kits`, `PublishedKit`), `fake_package` kit packages that need no sbx CLI, `Request` and `Response`, pointing a FastSandbox application or a client at the fake, testing agent tasks, and what the fake cannot do. Load before writing or fixing tests (pytest, pytest-asyncio) for tasks, agent tasks or client code, or a CI that has no daemon.
---

# Testing without a daemon

Code that creates sandboxes needs Docker Sandboxes; its tests do not. The
testing module of fastsandbox serves the socket API of the daemon in memory
(`FakeDaemon`) and writes kit packages that need neither the `sbx` CLI nor an
image (`fake_package`), so tasks and client code run in any CI.

Full documentation: https://aartintelligent.github.io/fastsandbox/guides/testing/

## Setup

```toml
# pyproject.toml of the project under test
[dependency-groups]
dev = ["pytest", "pytest-asyncio"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
```

Without `asyncio_mode = "auto"`, mark each async test with
`@pytest.mark.asyncio`.

## FakeDaemon

```python
from fastsandbox.testing import FakeDaemon, Request, Response, fake_package
```

| API | What it does |
|---|---|
| `FakeDaemon(*, version="v0.54.1", api_version="0.52.0")` | the fake; `async with FakeDaemon() as daemon:` starts it on a socket of a temporary directory and stops it at the end of the block (`await daemon.start()` / `await daemon.stop()` otherwise) |
| `daemon.socket_path` | the `Path` of its socket; `RuntimeError` before it is started |
| `daemon.on_exec(handler)` | decides what commands print and exit with: `handler(sandbox_name: str, cmd: list[str])`, plain or async, returns an `ExecOutput`; a string command arrives as `["sh", "-c", script]`; usable as a decorator. It also answers attached commands (`Sandbox.attach`, which `ctx.agent.prompt` and `stream` run the agent with) and agent sessions (`Sandbox.agent_session`, `ctx.agent.session`), given `[agent, *args]`. Default: exit code 0, no output |
| `daemon.route(method, pattern)` | decorator adding or replacing a route, ahead of the built-in ones: `handler(request: Request) -> Response` (plain or async); `pattern` like `/sandbox/{name}/ports` |
| `daemon.requests_to(method, pattern)` | the recorded `Request` objects of a route |
| `daemon.sandboxes` | sandboxes that exist, by name, in the shape of `GET /sandbox/{name}`; `sandboxes[name]["request"]` is the creation request; empty again after a task run |
| `daemon.rules` | the network rules applied through `POST /policy/network/rules`: those of a client (`allow_hosts`…) and the HTTP rules of a task or a spec. The host rules of a task or a spec are not there: they are a mixin of its kit, `/kits/docker-sandbox-network` in the `kits` of the creation request, its hosts in the matching `kit_artifacts` entry |
| `daemon.kits` | the published kits it pulls and exports for the forge, by repository: `docker.io/sbx/shell` and `docker.io/sbx/claude` at first; add a `PublishedKit(descriptor, entrypoint, cmd)` for another |
| `daemon.settings` | the daemon settings it knows: `kit.allowLocalKits`, `kit.requireSignature` (change them to see the kit policy refuse a forge) |
| `daemon.files` | files written into sandboxes, by `(sandbox, absolute path)` |
| `daemon.requests` | every request received, in order |

`Request`: `method`, `path` (no query string), `query`, `headers` (lowercase
names), `body` (bytes), `params` (route parameters, e.g. `{"name": "job-42"}`),
and `json()`.

`Response(status=200, body=None, lines=None, hold=False, raw=None,
content_type="application/octet-stream")`: `body` is sent as JSON, `lines` as
an NDJSON stream instead, `raw` as bytes; `hold` keeps a streamed body open.

Built-in routes: daemon health; list, create, inspect, delete (only the
sandbox of `expected_id`, 409 otherwise, as the daemon does), start and stop
of sandboxes; held sessions; `exec`; file upload and download; credentials
(nothing withheld); the ports of a sandbox; network rules (list, apply); image
load and list; the pull and export of its published kits and the kit settings,
for the forge. Any other route answers 404.

## fake_package

`fake_package(directory, *, agent="shell", sbx_version="v0.54.1",
artifact=None)` writes a kit package into `directory`, with no image, and
returns the `KitPackage`; a task launches its sandbox from that directory. For
an agent kit, `artifact` describes it (it declares no service, so the key of
an agent task on it is left out):

```python
from pathlib import Path

from fastsandbox import KitPackage
from fastsandbox.testing import fake_package


def claude_package(tmp_path: Path) -> KitPackage:
    return fake_package(
        tmp_path / "claude",
        agent="claude",
        artifact={
            "manifest": {"name": "claude", "binary": "claude", "runOptions": ["--yolo"]},
            "caps": {"network": {"allow": ["api.anthropic.com:443"]}},
        },
    )
```

## Pointing code at the fake

Two ways:

1. **Explicitly**, for an application or a client built in the test:
   `FastSandbox(socket=str(daemon.socket_path), kit=fake_package(tmp_path / "kit"))`,
   or `await fastsandbox.connect(daemon.socket_path)` for client code.
2. **Through the environment**, for an application declared as in production
   (`FastSandbox("ci")`, kits of `sbx`): set `DOCKER_SANDBOXES_API`
   (`fastsandbox.SOCKET_ENV`) to the socket of the fake, and
   let the kits be forged against the fake, which serves the published `shell`
   and `claude` kits (`daemon.kits`, a `PublishedKit` each, extended with a kit
   of one's own); set `FASTSANDBOX_KIT_CACHE` to a directory of the test, so
   that the kit cache of the process keeps the packages of that test apart. A
   package of `fake_package` is given to the task or the application itself,
   `kit=fake_package(...)`: the cache names its directories itself.

## A complete test

```python
from pathlib import Path

import pytest

import fastsandbox
from fastsandbox import Context, FastSandbox, Network
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon

app = FastSandbox("ci")


@app.task(kit="shell", network=Network.allow("pypi.org"))
async def python_version(ctx: Context) -> str:
    output = await ctx.sandbox.exec(["python3", "--version"], check=True)
    return output.stdout.strip()


async def test_python_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async with FakeDaemon() as daemon:
        monkeypatch.setenv(fastsandbox.SOCKET_ENV, str(daemon.socket_path))
        monkeypatch.setenv("FASTSANDBOX_KIT_CACHE", str(tmp_path / "kits"))
        daemon.on_exec(lambda sandbox, cmd: ExecOutput(exit_code=0, stdout="Python 3.14.0\n"))

        assert await app.run("python_version") == "Python 3.14.0"

        commands = [r.json()["cmd"] for r in daemon.requests_to("POST", "/sandbox/{name}/exec")]
        assert ["python3", "--version"] in commands
        # The host rules of the task are a mixin of its kit, from the creation.
        create = daemon.requests_to("POST", "/sandbox")[0].json()
        assert "/kits/docker-sandbox-network" in create["kits"]
        assert daemon.sandboxes == {}  # the run removed its sandbox
```

## Agent tasks

A task declared with `@app.agent("claude")` runs against the fake daemon, its
kit forged from the published `claude` kit the fake serves, which declares the
service `anthropic` and its host: set a dummy key in the environment
(`monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-key")`), and the run gives it to
the proxy as a custom secret for `api.anthropic.com`, in the update of the
credentials that carries it (`[r.json() for r in requests_to("POST",
"/sandbox/{name}/credentials") if r.json().get("custom_secrets")]`: the launch
pushes it before the start, whose own update is empty), the sandbox
holding its placeholder (`requests_to("POST", "/sandbox")[0].json()["environment"]`).
`ctx.lease.report` says what the launch did: `keys`, `keys_left_out`, `kits`,
`mcp`. The fake serves only the `shell` and `claude` kits: another agent
(`codex`…) needs its `PublishedKit` in `daemon.kits`. Test:

- the declaration: `task = app.get_task("fix_bug")`, `task.agent` (an `Agent`,
  equal to `"claude"`), `task.mcp`, `task.network`, `task.input_schema`, the
  markers of `task.parameters`, `task.timeout`;
- the command a prompt would run, from inside a task:
  `agent.command("prompt")` (an `AgentRunner` parameter) does not run it;
- the MCP servers of a task: the creation request lists
  `/kits/docker-sandbox-mcp-claude` in its `kits`, and `ctx.mcp_token(name)`
  gives the token of a server of the host for the run;
- the run of the agent itself: `ctx.agent.prompt`, `stream` and `session` run
  on the fake, whose `on_exec` handler answers the command of the agent (branch
  on `cmd[0]`, its program); what a test asserts about the agent is what that
  handler answered.

## Limits

- SSH tunnels are not faked: the fake answers them with 501. Code using
  `ssh_tunnel` is tested against the real daemon (mark those tests and run
  them on a machine with Docker Sandboxes).
- Attached commands and agent sessions end as soon as the handler answers: a
  resize afterwards is a `409` (`exec_not_running`), and the standard input
  they are given is read and left aside.
- Commands are not run: what a test asserts about one is what the `on_exec`
  handler answered. Make the handler branch on `cmd` when a task runs several
  commands.
- Routes it does not serve answer 404: add them with `daemon.route(...)`
  returning a `Response`.
- Use dummy secret values only; never read the real environment's keys in a
  test.
