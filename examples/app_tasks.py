"""An application of tasks, each run in a sandbox of its own: options, inputs, results and errors.

FastSandbox is the framework of fastsandbox. An application declares tasks with decorators on
typed functions, and each run of a task gets a throw-away sandbox: launched from a sandbox spec
that the options of the task describe (its kit, its network rules, its variables, its CPUs and
memory), held running while the function runs, and removed afterwards, on an error, a timeout or
a cancellation too. The function itself runs on the host, in this process: what runs in the
sandbox is what it asks through `ctx.sandbox`. Its signature drives the rest: a parameter
annotated `Context` or `Sandbox` is injected, every other one is an input, validated by Pydantic
before anything is created, and the return annotation validates the result.

What the example does:

1. It connects a client of its own, to see what the application leaves on the daemon.
2. It runs `describe` once, the application not started: the run connects to the daemon for
   itself, and the sandbox shows the options of the task, a refused host among them.
3. It starts the application with `async with app:`, so that the next runs share one client.
4. It runs `count`, whose input and result are Pydantic models, by name and by calling the task,
   and prints the JSON schemas the signature gives.
5. It gives `count` invalid inputs: `pydantic.ValidationError`, and no sandbox is created.
6. It runs four `sha256` at once with `asyncio.gather`, at most two at a time.
7. It runs `oversleep`, which goes over its timeout: `SandboxTimeoutError`, and its sandbox goes.

It needs Docker Sandboxes running for the current user. The first run forges the `shell` kit
without the `sbx` CLI: the daemon pulls the image of the kit once, the next runs reuse the
package. The example creates eight sandboxes, one per run, and checks that none is left.

Run it with:

    just example app-tasks
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError

import fastsandbox
from fastsandbox import Context, FastSandbox, Network, Sandbox, SandboxTimeoutError

PREFIX = "app-tasks"
"""The name of the application, which prefixes the names of its sandboxes."""

CPUS = 2
"""The virtual CPUs of the sandbox of `describe`."""

MEMORY = "2g"
"""The memory limit of the sandbox of `describe`, in `sbx` notation."""

STAGE = "tutorial"
"""The value of the variable `STAGE` the sandbox of `describe` is given."""

DENIED = "example.org"
"""A host the sandbox of `describe` may not reach, whatever else allows it."""

NETWORK = (
    Network.allow("pypi.org", "files.pythonhosted.org")
    | Network.allow_http("api.github.com", methods=["GET"])
    | Network.deny(DENIED)
)
"""The network rules of the sandbox of `describe`, combined with `|`.

The host rules become a mixin of the kit of the sandbox, which the daemon applies from its
creation, the install commands of the kit included; the HTTP rule is applied once the sandbox
runs, before the function is called. All of them are scoped to the sandbox and go with it.
"""

TEXTS = ("one", "two", "three", "four")
"""The texts `sha256` digests at once, one sandbox each."""

SHA256_SLOTS = 2
"""How many runs of `sha256` may hold a sandbox at once."""

TIMEOUT = 3.0
"""The deadline of a run of `oversleep`, in seconds."""

app = FastSandbox(PREFIX, kit="shell", max_concurrency=3)
"""The application.

`kit` is the kit of the tasks that name none, and `max_concurrency` bounds how many runs of any
of its tasks hold a sandbox at once: a run waits for a free slot before it creates its sandbox.
"""


class Described(BaseModel):
    """What the sandbox of `describe` was given, seen from inside and by the daemon.

    Attributes:
        sandbox: The name of the sandbox of the run.
        cpus: The processors the sandbox counts.
        memory: The memory limit the daemon records for it.
        stage: The value of `STAGE` in the sandbox.
        denied: The HTTP status `curl` reports for the refused host.
        kits: The kits of the sandbox, as the launch reports them.
        warning: Why the allowances of the task restrict nothing, if they do not.
    """

    sandbox: str
    cpus: int
    memory: str | None
    stage: str
    denied: str
    kits: list[str]
    warning: str | None


class Document(BaseModel):
    """A text to count, given to `count` as one input.

    Attributes:
        title: What the text is called.
        body: The text, never empty.
    """

    title: str
    body: str = Field(min_length=1)


class Count(BaseModel):
    """The lines and the words of a document, as `wc` counts them in the sandbox.

    Attributes:
        title: The title of the document.
        lines: Its lines.
        words: Its words.
    """

    title: str
    lines: int
    words: int


class Digest(BaseModel):
    """The SHA-256 digest of a text, and when the function of its run ran.

    Attributes:
        text: The text.
        sha256: Its digest, in hexadecimal.
        started: When the function started, by the monotonic clock of the host.
        ended: When it ended, by the same clock.
    """

    text: str
    sha256: str
    started: float
    ended: float


@app.task(
    kit="shell",
    network=NETWORK,
    env={"STAGE": STAGE},
    cpus=CPUS,
    memory=MEMORY,
    timeout="2m",
)
async def describe(ctx: Context) -> Described:
    """Reports the processors, a variable and a refused host, as the sandbox of a run sees them."""
    # Each call runs a command in the sandbox of this run; the function itself runs on the host.
    cpus = await ctx.sandbox.exec("nproc", check=True)
    stage = await ctx.sandbox.exec(["printenv", "STAGE"], check=True)
    # A refused host is answered by the proxy of the sandbox, in place of the host.
    denied = await ctx.sandbox.exec(
        ["curl", "-sS", "-m", "10", "-o", "/dev/null", "-w", "%{http_code}", f"https://{DENIED}"]
    )
    info = await ctx.sandbox.inspect()
    report = ctx.lease.report
    return Described(
        sandbox=ctx.sandbox.name,
        cpus=int(cpus.stdout),
        memory=info.memory,
        stage=stage.stdout.strip(),
        denied=denied.stdout,
        kits=report.kits,
        warning=report.network.warning,
    )


@app.task(timeout="1m")
async def count(
    sandbox: Sandbox, document: Document, repeat: Annotated[int, Field(ge=1, le=10)] = 1
) -> Count:
    """Counts the lines and the words of a document, repeated, with `wc` in the sandbox."""
    # A parameter annotated `Sandbox` receives the sandbox of the run, as `ctx.sandbox` would.
    await sandbox.write_file("/tmp/document.txt", document.body * repeat)
    output = await sandbox.exec(["wc", "-l", "-w", "/tmp/document.txt"], check=True)
    lines, words, _ = output.stdout.split()
    return Count(title=document.title, lines=int(lines), words=int(words))


@app.task(timeout="2m", max_concurrency=SHA256_SLOTS)
async def sha256(ctx: Context, text: str) -> Digest:
    """The SHA-256 digest of a text, computed in a sandbox."""
    started = time.monotonic()
    output = await ctx.sandbox.exec(
        ["sh", "-c", 'printf %s "$1" | sha256sum', "sh", text], check=True
    )
    # A pause, so that the runs overlap as far as their bounds let them.
    await ctx.sandbox.exec(["sleep", "1"], check=True)
    return Digest(
        text=text, sha256=output.stdout.split()[0], started=started, ended=time.monotonic()
    )


@app.task(timeout=TIMEOUT)
async def oversleep(ctx: Context, seconds: int = 30) -> None:
    """Sleeps in the sandbox longer than the timeout of the task allows."""
    await ctx.sandbox.exec(["sleep", str(seconds)])


def peak(digests: list[Digest]) -> int:
    """The most functions of `digests` that ran at the same moment."""
    moments = sorted([(d.started, 1) for d in digests] + [(d.ended, -1) for d in digests])
    running = highest = 0
    for _, change in moments:
        running += change
        highest = max(highest, running)
    return highest


async def own_sandboxes(client: fastsandbox.Client) -> set[str]:
    """The names of the sandboxes of the daemon that the application could have created."""
    return {info.name for info in await client.sandboxes.list() if info.name.startswith(PREFIX)}


async def main() -> None:
    """Runs the example."""
    # 1. Connect a client of the example's own, to watch what the application leaves on the
    # daemon. The application connects by itself: it is given no client.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})")
    before = await own_sandboxes(client)
    print(f"the application declares the tasks {', '.join(app.tasks)}")

    # 2. Run a task, the application not started. `app.run` validates the inputs (none here),
    # connects to the daemon, launches the sandbox from the spec of the task, holds it running
    # while the function runs, then removes it and validates the result, before it disconnects.
    # The spec holds the kit, its network mixin composed in, the variables, CPUs and memory. The
    # kit is forged on first use, without the `sbx` CLI: the daemon pulls the image of the kit
    # the first time, then a forge takes a few seconds, and the package is kept in memory for
    # the next runs of the process. The sandbox is named after the application and the task,
    # with a random suffix. From synchronous code, a script or a notebook cell,
    # `app.run_sync("describe")` and `fastsandbox.run(describe)` make the same run on an event
    # loop of their own, as `asyncio.run` does: they cannot be called from a running loop such
    # as the one of `main`, where `await app.run` is the call.
    described: Described = await app.run("describe")
    print(f"step 2: describe ran in {described.sandbox}")
    print(f"  {described.cpus} CPUs, memory {described.memory}, STAGE={described.stage}")
    print(f"  the kits of the sandbox: {', '.join(described.kits)}")
    print(f"  {DENIED} answers {described.denied}: the proxy answers in place of the refused host")
    if described.warning:
        print(f"  the launch warns: {described.warning}")
    if described.stage != STAGE:
        raise SystemExit(f"error: the sandbox holds STAGE={described.stage!r}, not {STAGE!r}")
    if described.cpus != CPUS:
        raise SystemExit(f"error: the sandbox counts {described.cpus} CPUs, not {CPUS}")
    if described.denied == "200":
        raise SystemExit(f"error: {DENIED} answered 200 to a sandbox that refuses it")

    # 3. Start the application once for the next runs. Inside `async with app:`, every run uses
    # one client and one lifespan (none here); without it, each run connects for itself, as the
    # first one did. Starting it twice at once raises `TaskError`.
    async with app:
        print("step 3: the application is started: the next runs share one client")
        await run_count()
        await refuse_invalid_inputs(client, before)
        await run_at_once()
        await run_over_timeout()

    # The checks that the runs left nothing: each sandbox went at the end of its run.
    left = await own_sandboxes(client) - before
    if left:
        raise SystemExit(f"error: the runs left the sandboxes {', '.join(sorted(left))}")
    print("every sandbox of the runs is removed")


async def run_count() -> None:
    """Step 4: a task whose input and result are Pydantic models, by name and by its `Task`."""
    # 4. Run `count` by name: the keyword arguments are its inputs. `document` is validated into
    # a `Document` from a dictionary, and `repeat="2"` becomes `2`, Pydantic being lax by
    # default. The function returns a `Count`, which the return annotation validates again.
    result: Count = await app.run(
        "count", document={"title": "poem", "body": "one two\nthree\n"}, repeat="2"
    )
    print(f"step 4: count of {result.title!r}: {result.lines} lines, {result.words} words")
    if (result.lines, result.words) != (4, 6):
        raise SystemExit(f"error: wc counted {result.lines} lines and {result.words} words")
    # The decorator returned a `Task`: calling it runs the task through its application, the
    # same call as `app.run("count", ...)`.
    again: Count = await count(document=Document(title="line", body="a b c\n"))
    print(f"  calling the task: {again.lines} line, {again.words} words")
    # The signature is also a JSON schema, for a program that calls tasks on behalf of another.
    task = app.get_task("count")
    print(f"  inputs of count: {', '.join(task.input_schema['properties'])}")
    print(f"  required: {', '.join(task.input_schema['required'])}")
    output = task.output_schema or {}
    print(f"  result of count: {output.get('title')} with {', '.join(output['properties'])}")


async def refuse_invalid_inputs(client: fastsandbox.Client, before: set[str]) -> None:
    """Step 5: inputs the signature refuses, before anything is created."""
    # 5. Give `count` an empty body, a `repeat` under its bound and an input it does not declare.
    # The input model of the task is built from its signature and forbids extra fields: the
    # run raises `pydantic.ValidationError` with every error, before the client is used, so
    # that no sandbox is created for inputs the task cannot take.
    try:
        await app.run("count", document={"title": "empty", "body": ""}, repeat=0, colour="red")
    except ValidationError as error:
        print(f"step 5: count refuses its inputs, {error.error_count()} errors:")
        for detail in error.errors():
            print(f"  {'.'.join(str(part) for part in detail['loc'])}: {detail['msg']}")
        if error.error_count() != 3:
            raise SystemExit(f"error: {error.error_count()} errors, not 3") from None
    else:
        raise SystemExit("error: count took an empty body, repeat=0 and an extra input")
    created = await own_sandboxes(client) - before
    if created:
        raise SystemExit(f"error: invalid inputs created {', '.join(sorted(created))}")
    print("  no sandbox was created")


async def run_at_once() -> None:
    """Step 6: several runs at once, each in its own sandbox, within the bounds of concurrency."""
    # 6. Runs are independent: `asyncio.gather` starts four, and returns their results in order.
    # Two bounds apply, `max_concurrency=3` for every run of the application and
    # `max_concurrency=2` for the runs of `sha256`: a run waits for a free slot of both before
    # it creates its sandbox, so that at most two of these hold one at a time.
    digests: list[Digest] = await asyncio.gather(*(sha256(text=text) for text in TEXTS))
    for digest in digests:
        print(f"step 6: sha256({digest.text!r}) = {digest.sha256[:16]}...")
        expected = hashlib.sha256(digest.text.encode()).hexdigest()
        if digest.sha256 != expected:
            raise SystemExit(f"error: the sandbox digests {digest.text!r} as {digest.sha256}")
    highest = peak(digests)
    print(f"  at most {highest} runs of sha256 were in their function at once")
    if highest > SHA256_SLOTS:
        raise SystemExit(f"error: {highest} runs of sha256 ran at once, over {SHA256_SLOTS}")


async def run_over_timeout() -> None:
    """Step 7: a run that goes over the timeout of its task."""
    # 7. `timeout` bounds the function only: the launch of the sandbox comes before the
    # deadline starts. Over it, the function is cancelled and the run raises
    # `SandboxTimeoutError`, whose `after` is the timeout in seconds; the sandbox is removed as
    # on any other error. A single command has a deadline of its own,
    # `ctx.sandbox.exec(..., timeout=30)`.
    try:
        await app.run("oversleep", seconds=30)
    except SandboxTimeoutError as error:
        print(f"step 7: oversleep raised SandboxTimeoutError after {error.after}s: {error}")
        if error.after != TIMEOUT:
            raise SystemExit(f"error: the run timed out after {error.after}s") from None
    else:
        raise SystemExit("error: oversleep slept 30 s within a 3 s timeout")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and every run
    # under way removes its sandbox on the way out.
    fastsandbox.run(main())
