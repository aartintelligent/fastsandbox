"""Code of the library tested without Docker Sandboxes, against the fake daemon it ships.

Code that creates sandboxes needs a daemon; its tests should not. `fastsandbox.testing` holds a
fake daemon, `FakeDaemon`, which serves the socket API in memory and records every request, and
`fake_package`, which writes kit packages that need neither the `sbx` CLI nor an image. The
example tests what a project would: a small FastSandbox application, declared as it ships, and
client code, each run against the fake unchanged. What it does:

1. It starts the fake daemon on a socket of its own, and points the environment of the process
   at it, as a test does: `connect()` and the application then reach the fake.
2. It decides what commands print with `on_exec`: the fake runs nothing.
3. It runs the client code on the `shell` kit, forged against the published kits the fake
   serves, and checks the requests the fake recorded.
4. It runs the client code on a package of `fake_package`, which needs no forge, and answers a
   route of the daemon itself with a `Response`; it reads the files and the sandboxes the fake
   holds.
5. It adds a published kit of its own to the fake, forges from it, and has the kit policy of the
   fake refuse a forge.
6. It runs a task of the application: its result, its network rules, its sandbox removed.
7. It runs an agent task: the command a prompt would run, and the key of the agent given to the
   proxy as a custom secret, its dummy value never in the sandbox. Then the agent itself, played
   by `on_exec`: its command is attached as against the daemon, and its events read back.
8. It shows what the fake cannot do: SSH tunnels are answered 501, the event stream 404.

Each check is a plain `assert` with its message, printed as it passes; in a test suite, each step
would be a test function, the environment set with `monkeypatch.setenv`.

It runs anywhere: no Docker Sandboxes, no `sbx` CLI, no network, no key. The key of the agent
is a dummy value. Nothing is left behind: the fake listens in a temporary directory, the kit
cache lives in another one, and both go when the example ends.

Run it with:

    just example testing-fake-daemon
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import fastsandbox
from fastsandbox import (
    AgentRunner,
    ApiError,
    Client,
    Context,
    FastSandbox,
    Kit,
    KitForge,
    KitPackage,
    Network,
    NotFoundError,
)
from fastsandbox.exceptions import KitForgeError
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon, PublishedKit, Request, Response, fake_package

WORDS = "/tmp/words.txt"
"""The file the code under test writes the text into, inside the sandbox."""

TEXT = "one sandbox per run"
"""The text whose words are counted."""

API = "api.example.com"
"""A host the task refuses `DELETE` requests to, in a reserved domain."""

DENIED = "ads.example.com"
"""A host the task may not reach at all."""

DUMMY_KEY = "dummy-anthropic-key"
"""The value of the API key of the agent: a dummy one, which no service accepts."""

PROMPT = "Explain this project"
"""The prompt the agent tasks are given."""

ANSWER = "A word counter, run in a sandbox."
"""The final answer of the agent the example plays."""

TOOLS = "docker.io/acme/tools"
"""The repository of the published kit the example adds to the fake."""

app = FastSandbox("tutorial")
"""The application under test, declared as a project ships it: nothing in it names the fake.

It connects to the daemon `connect()` finds, and forges its kits with the kit cache of the
process: the environment points both at the fake.
"""


@app.task(kit="shell", network=Network.deny(DENIED) | Network.deny_http(API, methods=["DELETE"]))
async def count_words(ctx: Context, text: str) -> int:
    """Counts the words of `text` in the sandbox of the run."""
    await ctx.sandbox.write_file(WORDS, text)
    output = await ctx.sandbox.exec(["wc", "-w", WORDS], check=True)
    return int(output.stdout.split()[0])


@app.agent("claude")
async def show_command(agent: AgentRunner, prompt: str) -> list[str]:
    """The command `agent.prompt(prompt)` would run, without running the agent."""
    return agent.command(prompt)


@app.agent("claude")
async def explain(agent: AgentRunner, prompt: str) -> str:
    """Runs the agent once on `prompt`, and gives its final answer."""
    run = await agent.prompt(prompt, timeout="5m")
    if not run.ok:
        raise RuntimeError(f"the agent exited with {run.exit_code}: {run.stderr}")
    # Claude Code reports JSON lines; the last, of type `result`, holds its answer.
    return str(next(event["result"] for event in run.events if event.get("type") == "result"))


async def word_count(client: Client, kit: Kit | KitPackage | str, text: str) -> int:
    """Client code under test: counts the words of `text` in a sandbox of `kit`."""
    async with client.create(kit=kit) as sandbox, sandbox.running():
        await sandbox.write_file(WORDS, text)
        output = await sandbox.exec(["wc", "-w", WORDS], check=True)
        return int(output.stdout.split()[0])


async def main() -> None:
    """Runs the example."""
    with tempfile.TemporaryDirectory(prefix="fastsandbox-example-") as scratch:
        # 1. Start the fake daemon, and point the environment of the process at it.
        # `async with FakeDaemon()` listens on a Unix socket of a temporary directory until the
        # block ends. `DOCKER_SANDBOXES_API` (`fastsandbox.SOCKET_ENV`) names the socket
        # `connect()` uses when given none, and `FASTSANDBOX_KIT_CACHE` gives the kit cache of
        # the process a directory of its own, so that no package forged against the fake lands
        # in a cache that programs of the real daemon read. The key of the agent is a dummy
        # value, so that no real key of the environment reaches even the fake.
        async with FakeDaemon() as daemon:
            os.environ[fastsandbox.SOCKET_ENV] = str(daemon.socket_path)
            os.environ["FASTSANDBOX_KIT_CACHE"] = str(Path(scratch) / "kits")
            os.environ["ANTHROPIC_API_KEY"] = DUMMY_KEY
            client = await fastsandbox.connect()
            assert client.socket_path == daemon.socket_path, "connect() found another socket"
            assert client.health.version == daemon.version, "the client reached another daemon"
            print(f"checked: connect() reached the fake daemon, sbx {daemon.version}")

            # 2. Decide what commands print.
            commands(daemon)

            # 3. Run the client code on the `shell` kit, forged against the fake.
            await client_code(daemon, client)

            # 4. Run it on a package of `fake_package`, a route of the fake answered by the test.
            await packaged(daemon, client, Path(scratch) / "shell-package")

            # 5. Publish a kit of the test in the fake, and have its kit policy refuse a forge.
            await published(daemon, client)

            # 6. Run a task of the application.
            await application(daemon)

            # 7. Run an agent task: its command and its key, then the agent, played by the test.
            await agent_task(daemon)

            # 8. See what the fake cannot do.
            await limits(client, Path(scratch) / "limits-package")
            # `daemon.requests` holds every request the fake received, in order.
            print(f"the fake daemon answered {len(daemon.requests)} requests, all recorded")


def commands(daemon: FakeDaemon) -> None:
    """Step 2: what the commands of the sandboxes print, decided by the test."""
    # The fake runs no command: `on_exec` decides what each prints and exits with, from the
    # name of the sandbox and the command as a list (a string command arrives as
    # `["sh", "-c", script]`). Without a handler, every command exits with 0 and prints
    # nothing. This one counts the words of a file the code wrote into the sandbox, which the
    # fake keeps in `daemon.files`, and answers any other command as a shell would a program it
    # does not find.

    @daemon.on_exec
    def answer(sandbox: str, command: list[str]) -> ExecOutput:
        written = daemon.files.get((sandbox, command[-1]))
        if command[:2] == ["wc", "-w"] and written is not None:
            return ExecOutput(exit_code=0, stdout=f"{len(written.split())} {command[-1]}\n")
        return ExecOutput(exit_code=127, stderr=f"{command[0]}: command not found\n")

    print("the fake answers `wc -w` from the files written into its sandboxes")


async def client_code(daemon: FakeDaemon, client: Client) -> None:
    """Step 3: the client code on the `shell` kit, forged against the published kits of the fake."""
    # The fake serves the published kits `shell` and `claude` (`daemon.kits`): their pull and
    # their export, from which the forge rebuilds the kit, as it does against the daemon.
    count = await word_count(client, "shell", TEXT)
    assert count == len(TEXT.split()), f"the client code counted {count} words"
    print(f"checked: the client code counted {count} words")

    # `requests_to(method, pattern)` selects the requests the fake recorded, the parameters of
    # the route in braces; `json()` decodes a body, `query` holds the parameters of the URL.
    pulled = [r.query["fromImage"] for r in daemon.requests_to("POST", "/docker/images/create")]
    assert pulled == ["docker.io/sbx/shell:latest"], f"the forge pulled {pulled}"
    print("checked: the kit was forged from the published image docker.io/sbx/shell:latest")
    created = daemon.requests_to("POST", "/sandbox")[-1].json()
    assert created["kits"][0].startswith("docker.io/sbx/shell@sha256:"), "another base kit"
    print(f"checked: the sandbox was created from {created['kits'][0]}")
    ran = [r.json()["cmd"] for r in daemon.requests_to("POST", "/sandbox/{name}/exec")]
    assert ran == [["wc", "-w", WORDS]], f"the client code ran {ran}"
    print(f"checked: the client code ran {ran[0]}")
    # `daemon.sandboxes` holds the sandboxes that exist: none, once the code deleted its own.
    assert daemon.sandboxes == {}, f"the client code left {list(daemon.sandboxes)}"
    print("checked: the client code deleted its sandbox")


async def packaged(daemon: FakeDaemon, client: Client, directory: Path) -> None:
    """Step 4: a package of `fake_package`, a route answered by the test, the state of the fake."""
    # `fake_package` writes a package that holds no image and claims an `sbx` version, which the
    # fake suits: given to the code as its kit, it creates sandboxes without forging anything.
    # `fake_package(directory, agent="claude", artifact=...)` writes one of an agent kit.
    package = fake_package(directory)
    assert package.images == [], "the fake package holds images"
    assert package.suits(client), "the fake package does not suit the fake daemon"
    print(f"checked: fake_package wrote a package of no image, sbx {package.compiled_with}")

    # `route(method, pattern)` answers a route in place of the fake, or adds one it does not
    # serve: the handler receives the `Request` and returns a `Response`, a status and a JSON
    # body (or `lines` of an NDJSON stream, or `raw` bytes).
    @daemon.route("GET", "/sandbox/{name}/ports")
    def ports(request: Request) -> Response:
        return Response(200, [{"host_port": 8080, "sandbox_port": 80, "protocol": "tcp"}])

    pulls = len(daemon.requests_to("POST", "/docker/images/create"))
    async with client.create(kit=package) as sandbox, sandbox.running():
        await sandbox.write_file(WORDS, TEXT)
        # The state of the fake is plain data: the sandboxes in the shape of
        # `GET /sandbox/{name}`, their creation request included, and the files written into
        # them, by sandbox and path.
        assert daemon.sandboxes[sandbox.name]["status"] == "running", "the sandbox is not running"
        assert daemon.files[(sandbox.name, WORDS)] == TEXT.encode(), "the file was not written"
        print(f"checked: the fake holds {sandbox.name}, running, and its file {WORDS}")
        bindings = await sandbox.ports()
        assert [(b.host_port, b.sandbox_port) for b in bindings] == [(8080, 80)], "other ports"
        print("checked: the code read the ports the route of the test answered")
        name = sandbox.name
    after = len(daemon.requests_to("POST", "/docker/images/create"))
    assert after == pulls, "a sandbox of the fake package forged a kit"
    assert not [key for key in daemon.files if key[0] == name], "the files outlived the sandbox"
    print("checked: nothing was forged, and the files went with the sandbox")


async def published(daemon: FakeDaemon, client: Client) -> None:
    """Step 5: a published kit added to the fake, forged from, and the kit policy of the fake."""
    # `daemon.kits` maps a repository to the `PublishedKit` the fake pulls and exports: its
    # descriptor, the `spec.yaml` its image carries as JSON, and the entrypoint and command of
    # its image. A test adds a kit of its own, here a workload kit built on the shell.
    daemon.kits[TOOLS] = PublishedKit(
        {
            "schemaVersion": "3",
            "kind": "workload",
            "displayName": "Acme tools",
            "capabilities": [{"type": "com.docker.sandbox/sbx@1"}],
        },
        entrypoint=["bash", "-c", 'exec "$@"', "bash"],
        cmd=["bash", "-l"],
    )
    # A name with a slash is a published image: the forge rebuilds the kit from it.
    count = await word_count(client, f"{TOOLS}:1", TEXT)
    created = daemon.requests_to("POST", "/sandbox")[-1].json()
    assert created["kits"][0].startswith(f"{TOOLS}@sha256:"), f"another kit: {created['kits']}"
    assert count == len(TEXT.split()), f"the client code counted {count} words"
    print(f"checked: the code ran on {TOOLS}:1, forged from the kit the test published")

    # `daemon.settings` holds the kit settings of the fake, which allow local, unsigned kits at
    # first: a test changes them to see the kit policy refuse a forge.
    daemon.settings["kit.requireSignature"] = True
    try:
        await KitForge(client).check("shell")
    except KitForgeError as error:
        print(f"checked: the kit policy refused the forge: {error}")
    else:
        raise AssertionError("the forge ignored the kit policy of the fake")
    finally:
        daemon.settings["kit.requireSignature"] = False


async def application(daemon: FakeDaemon) -> None:
    """Step 6: a task of the application, run against the fake."""
    # `app.run` connects through the environment, launches the sandbox of the run from the
    # spec of the task, forges its kit, and removes the sandbox afterwards. An application
    # can also be pointed at the fake explicitly: `FastSandbox(socket=str(daemon.socket_path))`.
    count = await app.run("count_words", text=TEXT)
    assert count == len(TEXT.split()), f"the task counted {count} words"
    print(f"checked: the task counted {count} words")
    # The host rule is a mixin of the kit, applied from the creation of the sandbox; the HTTP
    # rule is applied once it runs, through the policy API, which `daemon.rules` records.
    created = daemon.requests_to("POST", "/sandbox")[-1].json()
    assert "/kits/docker-sandbox-network" in created["kits"], "the host rule is not in the kit"
    print("checked: the refusal of the host is the mixin /kits/docker-sandbox-network")
    refusals = [r for r in daemon.rules if r["decision"] == "deny" and r["resources"] == [API]]
    assert refusals, f"the HTTP rule was not applied: {daemon.rules}"
    print(f"checked: the HTTP refusal on {API} was applied, scoped to the sandbox of the run")
    assert daemon.sandboxes == {}, f"the run left {list(daemon.sandboxes)}"
    print("checked: the run removed its sandbox")


async def agent_task(daemon: FakeDaemon) -> None:
    """Step 7: an agent task, its command and its key checked, then the agent run, played."""
    # The kit of the agent is forged from the published `claude` kit of the fake, which declares
    # the program of the agent, the options of its sessions, and the credential of the service
    # `anthropic`. The key of the environment goes to the proxy as a custom secret.
    command = await app.run("show_command", prompt=PROMPT)
    assert command[:4] == ["claude", "--dangerously-skip-permissions", "-p", PROMPT], command
    print(f"checked: the prompt would run {command}")
    # The sandbox holds a placeholder in the variable of the key, never the key.
    created = daemon.requests_to("POST", "/sandbox")[-1].json()
    placeholder = created["environment"]["ANTHROPIC_API_KEY"]
    assert placeholder.startswith("sbx-cs-"), f"the sandbox holds {placeholder!r}"
    assert DUMMY_KEY not in json.dumps(created), "the creation request holds the key"
    print(f"checked: the sandbox holds the placeholder {placeholder}")
    # The key goes over the socket only, in the custom secret the proxy writes for the hosts
    # the kit declares for its service, in place of the placeholder.
    # The launch pushes it before the start, whose own update of the credentials is empty.
    [pushed] = [
        update.json()
        for update in daemon.requests_to("POST", "/sandbox/{name}/credentials")
        if update.json().get("custom_secrets")
    ]
    [secret] = pushed["custom_secrets"]
    assert secret["sentinel"] == placeholder, "the secret replaces another placeholder"
    assert secret["value"] == DUMMY_KEY, "the proxy was given another value"
    assert secret["targets"] == ["api.anthropic.com"], f"the key goes to {secret['targets']}"
    print("checked: the proxy was given the key for api.anthropic.com, as a custom secret")
    # The agent itself runs on the fake too. `agent.prompt` attaches the command of the agent,
    # as against the daemon: the fake switches the connection, has `on_exec` answer the command,
    # and sends its output in the shape of the daemon. The handler then plays the agent: for
    # the program of the agent it answers what Claude Code reports, JSON lines whose last is
    # of type `result`; any other command is not found, as before.

    @daemon.on_exec
    def play_claude(sandbox: str, command: list[str]) -> ExecOutput:
        if command[0] != "claude":
            return ExecOutput(exit_code=127, stderr=f"{command[0]}: command not found\n")
        events = [{"type": "system", "subtype": "init"}, {"type": "result", "result": ANSWER}]
        return ExecOutput(exit_code=0, stdout="".join(json.dumps(e) + "\n" for e in events))

    answer = await app.run("explain", prompt=PROMPT)
    assert answer == ANSWER, f"the agent answered {answer!r}"
    [attached] = daemon.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert attached.json()["cmd"] == command, "the agent ran another command"
    print(f"checked: the agent ran {command[0]} on the prompt, and answered {answer!r}")


async def limits(client: Client, directory: Path) -> None:
    """Step 8: what the fake cannot do, which a test leaves to the real daemon."""
    # An SSH tunnel upgrades the connection of the socket to an SSH server, which the fake does
    # not play: it answers it with 501. A route it does not serve, the event and prompt streams
    # or the MCP gateway among them, answers 404. Code that uses them is tested against the
    # real daemon. Each error is an `ApiError` of the status the fake answered, kept to be
    # checked after.
    async with client.create(kit=fake_package(directory)) as sandbox, sandbox.running():
        try:
            await sandbox.ssh_tunnel()
        except ApiError as error:
            ssh = error
        else:
            raise AssertionError("the fake opened an SSH tunnel")
        assert ssh.status == 501, f"the SSH tunnel answered {ssh.status}"
        print(f"checked: an SSH tunnel is answered {ssh.status}: {ssh.detail}")
    try:
        await client.events.subscribe()
    except NotFoundError as error:
        events = error
    else:
        raise AssertionError("the fake streamed events")
    assert events.status == 404, f"the event stream answered {events.status}"
    print(f"checked: the event stream is answered {events.status}: {events.detail}")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own. The fake daemon and the
    # temporary directories go when `main` returns: nothing reaches Docker Sandboxes.
    fastsandbox.run(main())
