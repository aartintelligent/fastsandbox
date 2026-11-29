"""A sandbox spec written by another program, as JSON, checked, then launched twice from Python.

A `SandboxSpec` describes a whole sandbox as data, and its JSON form is the one of
`docker-sandbox-blueprint`: the same fields, an unknown one refused. A program in any language
writes it, a scheduler or a web service for instance, and a Python program launches it, as many
times as a job needs: the spec holds everything but the name of a sandbox and the values of its
keys, which come at launch, so it holds nothing secret and serves every sandbox of the job.

What the example does:

1. It connects to the daemon.
2. It writes a spec as another program would, a JSON file: a shell sandbox, a directory of the
   host as its workspace, host and HTTP rules, an API key for one host, variables, resources.
3. It reads it with `SandboxSpec.from_json`, and shows what is refused, each time with an
   `InvalidSpecError` that names the rule and its field: an unknown field when the form is read,
   a refusal that would keep the key from its host, and a further mount without a workspace,
   when the spec is checked.
4. It checks the spec against the daemon with `check`, without pulling or writing anything.
5. It gives the key its value with `Keys`, and checks it with `check_keys`: a key without a
   value is refused, and so is a value for a variable no key reads, a misspelt one.
6. It launches two sandboxes from the one spec with one `KitCache`, so that the kit is forged
   once, and checks what each holds: a placeholder of its own in place of the key, the
   variables, the workspace, the resources. It prints the report of the launch as JSON.
7. It writes the spec back as JSON (`to_json`), which reads back as the same spec, writes the
   keys of an agent into the form of a spec of a package (`with_keys_of`), and explains a launch
   that keeps its sandbox when it fails.

No agent runs. It needs Docker Sandboxes running for the current user; the key is a dummy
value, which the proxy would write in requests to `api.example.com`, a reserved domain the
example never calls. Both sandboxes are removed at the end, with their network rules and their
keys; the spec and the workspace stay under `examples/target/blueprint-json/`, replaced at every
run, and the kit images (the `shell` kit, the mixin of the host rules) stay on the daemon, as the
kit images of the other examples do.

Run it with:

    just example blueprint-json
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import fastsandbox
from fastsandbox import Agent, InvalidSpecError, Keys, KitCache, SandboxSpec
from fastsandbox.models import Workspace

if TYPE_CHECKING:
    from fastsandbox import Client, Lease

EXAMPLES = Path(__file__).resolve().parent
"""The directory of the examples."""

TARGET = EXAMPLES / "target" / "blueprint-json"
"""What the example writes: the spec, and the workspace of the sandboxes."""

SPEC_FILE = TARGET / "spec.json"
"""The spec, as the other program hands it over."""

WORKSPACE = TARGET / "workspace"
"""The directory of the host the sandboxes get as their workspace."""

NOTE = "note.txt"
"""A file of the workspace, written on the host, read from inside the sandboxes."""

NOTE_TEXT = "written on the host"
"""What `NOTE` holds."""

API = "api.example.com"
"""The host the key is for, in a reserved domain: the example never calls it."""

DENIED = "*.pastebin.com"
"""Hosts the sandboxes may not reach, whatever else allows them."""

KEY_ENV = "EXAMPLE_API_KEY"
"""The variable a program of the sandbox reads the key from."""

DUMMY_KEY = "dummy-example-key"
"""The value of the key: a dummy one, which no service accepts."""

VARIABLES = {"EXAMPLE_MODE": "tutorial", "EXAMPLE_JOB": "nightly-report"}
"""The variables of the sandboxes, in clear: a secret is a key, never a variable."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Write the spec as another program would: plain JSON, in a file.
    # The workspace is a directory of the host, written as an absolute path: a mount needs one.
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    (WORKSPACE / NOTE).write_text(NOTE_TEXT)
    SPEC_FILE.write_text(json.dumps(written_by_another_program(), indent=2))
    print(f"the spec written into {SPEC_FILE.relative_to(EXAMPLES)}:")
    print(SPEC_FILE.read_text())

    # 3. Read the spec, and see what is refused.
    # `from_json` reads the form of the crate: every field it does not know is refused, rather
    # than left out, so that a misspelt field never goes unnoticed.
    form = json.loads(SPEC_FILE.read_text())
    spec = SandboxSpec.from_json(form)
    print(f"read as a spec of the {form['agent']} kit, its keys {[k['env'] for k in form['keys']]}")
    refusals(form)
    await broken_rule(client, form)
    await mounts_alone(client, form)

    # 4. Check the spec against the daemon.
    # `check` applies the rules of a launch (one base kit, host patterns, absolute paths,
    # variables set once, no refusal covering the host of a key), then checks the kit as the
    # forge will, the kit policy of the daemon included. Nothing is pulled or written.
    await spec.check(client)
    print("checked against the daemon: the spec can be launched")

    # 5. Give the key its value.
    keys = keys_of(spec)

    # 6. Launch two sandboxes from the one spec, with one kit cache.
    # `launch` checks the spec and the keys again, takes the kit from the cache (forged by the
    # first launch, from the published image of the `shell` kit and the mixin of the host
    # rules, then taken as it is by the second), creates the sandbox, starts it, applies its
    # HTTP rules and gives its key to the proxy. Each `async with` block shuts its lease down
    # on the way out, which removes the sandbox, its network rules and its key.
    cache = KitCache()
    names = [fastsandbox.unique_name("example-blueprint-json") for _ in range(2)]
    began = time.perf_counter()
    async with spec.launch(client, names[0], keys, cache=cache) as first:
        print(f"launched {names[0]} in {time.perf_counter() - began:.1f} s, its kit forged")
        began = time.perf_counter()
        async with spec.launch(client, names[1], keys, cache=cache) as second:
            print(
                f"launched {names[1]} in {time.perf_counter() - began:.1f} s, its kit taken "
                "from the cache"
            )
            placeholders = [await inside(first), await inside(second)]
            # One spec, and still a placeholder per sandbox: each launch prepares a proxied key
            # of its own, whose placeholder it generates, and pushes it to that sandbox alone.
            if placeholders[0] == placeholders[1]:
                raise SystemExit("error: both sandboxes hold the same placeholder")
            print("each sandbox holds a placeholder of its own")
            report(first)
    for name in names:
        if await client.sandbox(name).exists():
            raise SystemExit(f"error: the sandbox {name} outlived its lease")
    print("both leases shut down: the sandboxes are gone, with their rules and their keys")

    # 7. Write the spec back as JSON, and see how a failed launch keeps its sandbox.
    round_trip(spec)
    kept_on_failure(spec)


def written_by_another_program() -> dict[str, Any]:
    """The spec as another program writes it: the JSON form of the crate, field for field."""
    return {
        # The base kit: an agent `sbx` knows, here the plain shell.
        "agent": "shell",
        # A directory of the host, mounted read-write at its own path.
        "workspace": {"mount": str(WORKSPACE)},
        "network": {
            # Host rules become a mixin of the kit, which the daemon applies from the creation
            # of the sandbox, its install commands included, and removes with it.
            "allow": [API],
            "deny": [DENIED],
            # HTTP rules, on methods and paths, are applied once the sandbox runs, scoped to it.
            # The refusal names no path: it covers every path, `/**`.
            "http_allow": [{"hosts": [API], "methods": ["GET"], "path": "/v1/**"}],
            "http_deny": [{"hosts": [API], "methods": ["DELETE"]}],
        },
        # Where the key goes: the variable that holds its placeholder, and the hosts the proxy
        # writes it for. Its value is not part of the spec.
        "keys": [{"env": KEY_ENV, "hosts": [API]}],
        "env": VARIABLES,
        "resources": {"cpus": 2, "memory": "2g"},
    }


def refusals(form: dict[str, Any]) -> None:
    """Step 3a: an unknown field, refused when the form is read."""
    # The name of a sandbox is not part of its spec: it comes at launch, one per sandbox.
    try:
        SandboxSpec.from_json({**form, "name": "job-42"})
    except InvalidSpecError as error:
        print(f"refused, a field the spec does not have: {error}")
    else:
        raise SystemExit("error: a spec with a name was read")


async def broken_rule(client: Client, form: dict[str, Any]) -> None:
    """Step 3b: a rule of a launch broken, refused when the spec is checked."""
    # A spec is plain data until it is checked: refusing the host of the key reads as a spec,
    # and `check` refuses it, as a refusal wins over any allowance and would keep the key from
    # its host. The message names the rule and its field, `network.deny`.
    network = {**form["network"], "deny": [*form["network"]["deny"], API]}
    broken = SandboxSpec.from_json({**form, "network": network})
    try:
        await broken.check(client)
    except InvalidSpecError as error:
        if "network.deny" not in str(error):
            raise SystemExit(f"error: the refusal names another field: {error}") from None
        print(f"refused, a refusal of the host of the key: {error}")
    else:
        raise SystemExit("error: a spec refusing the host of its key was accepted")


async def mounts_alone(client: Client, form: dict[str, Any]) -> None:
    """Step 3c: a further mount without a workspace, refused when the spec is checked."""
    # The daemon mounts further directories only beside a primary workspace, which is
    # read-write, and refuses the creation otherwise: `check` refuses such a spec first, under
    # its `mounts` field, before anything is forged or created. A program that only reads data
    # gives the sandbox a workspace for what it writes.
    alone = {key: value for key, value in form.items() if key != "workspace"}
    mount = Workspace(dir=str(WORKSPACE), read_only=True, target="/data")
    try:
        await SandboxSpec.from_json(alone).with_mount(mount).check(client)
    except InvalidSpecError as error:
        if "mounts" not in str(error):
            raise SystemExit(f"error: the refusal names another field: {error}") from None
        print(f"refused, a further mount without a workspace: {error}")
    else:
        raise SystemExit("error: a spec with a mount and no workspace was accepted")


def keys_of(spec: SandboxSpec) -> Keys:
    """Step 5: the value of the key of `spec`, checked against the keys it declares."""
    # `Keys` carries the values to the launch, by variable. They stay in the native extension:
    # `envs` names the variables given one, and no method reads a value back, nor does `repr`.
    keys = Keys({KEY_ENV: DUMMY_KEY})
    print(f"the values of the keys: {keys!r}")
    spec.check_keys(keys)
    print("checked: every key of the spec has a value")
    # A key without a value fails the launch before anything is created, unless the key is
    # optional (`"optional": true`), and a value for a variable no key reads is most likely a
    # misspelt one.
    for what, wrong in (
        ("no value", Keys()),
        ("a misspelt variable", keys.with_key("EXAMPLE_APIKEY", DUMMY_KEY)),
    ):
        try:
            spec.check_keys(wrong)
        except InvalidSpecError as error:
            print(f"refused, {what}: {error}")
        else:
            raise SystemExit(f"error: the keys with {what} were accepted")
    # A program usually reads the values from its own environment, each from the variable of
    # its key: `Keys.from_env(spec)`. The example gives its dummy value instead.
    print(f"the environment of this process holds values for {Keys.from_env(spec).envs}")
    return keys


async def inside(lease: Lease) -> str:
    """Step 6: what the sandbox of `lease` holds; returns the placeholder of its key."""
    sandbox = lease.sandbox
    # The sandbox holds a placeholder in the variable of the key, never the key: the proxy
    # writes the key in its place in the requests to `api.example.com`, and nowhere else.
    placeholder = (await sandbox.exec(["printenv", KEY_ENV], check=True)).stdout.strip()
    if not placeholder.startswith("sbx-cs-") or placeholder == DUMMY_KEY:
        raise SystemExit(f"error: {KEY_ENV} holds {placeholder!r}, not a placeholder")
    print(f"{sandbox.name}: {KEY_ENV} holds the placeholder {placeholder}")
    # The variables are in clear, as the spec gives them.
    for name, value in VARIABLES.items():
        held = (await sandbox.exec(["printenv", name], check=True)).stdout.strip()
        if held != value:
            raise SystemExit(f"error: {name} holds {held!r}, not {value!r}")
    print(f"  the variables: {', '.join(f'{k}={v}' for k, v in VARIABLES.items())}")
    # The workspace is the directory of the host, at its own path.
    note = (await sandbox.exec(["cat", str(WORKSPACE / NOTE)], check=True)).stdout
    if note != NOTE_TEXT:
        raise SystemExit(f"error: the workspace holds {note!r}")
    print(f"  the workspace {WORKSPACE.relative_to(EXAMPLES)}, its {NOTE} reads {note!r}")
    # The resources, as the daemon records them.
    info = await sandbox.inspect()
    print(f"  the daemon records {info.cpus} CPUs and {info.memory} of memory")
    return placeholder


def report(lease: Lease) -> None:
    """Step 6: the report of a launch, printed as JSON."""
    # The report says what the launch did: the kits of the sandbox (the base kit pinned by
    # digest, then `/kits/docker-sandbox-network`, the mixin of the host rules), its rules,
    # where each key goes, the keys left out, and the credentials the daemon withholds. It
    # never holds the value of a key or of a token, so it can go to a log as it is.
    text = lease.report.model_dump_json(indent=2)
    if DUMMY_KEY in text:
        raise SystemExit("error: the report holds the value of the key")
    print(f"the report of the launch of {lease.sandbox.name}:")
    print(text)
    # The global policy of the daemon allows every host by default: the allowances of the spec
    # then restrict nothing, and only its refusals keep the sandbox from a host. The report says
    # so rather than let the program believe otherwise.
    if lease.report.network.warning:
        print(f"warning: {lease.report.network.warning}")


def round_trip(spec: SandboxSpec) -> None:
    """Step 7a: the spec written back as JSON, which reads back as the same spec."""
    # `to_json` writes the form of the crate, the default it filled in included (the path `/**`
    # of the HTTP refusal): what a program hands to another one, or stores with a job.
    written = spec.to_json()
    if SandboxSpec.from_json(written) != spec:
        raise SystemExit("error: the JSON form of the spec reads back as another spec")
    refusal = written["network"]["http_deny"][0]
    print(
        f"written back as JSON, the HTTP refusal given its path {refusal['path']}, and read back "
        "as the same spec"
    )
    # A spec of an agent gives it the keys of its profile with `with_agent_keys`. A spec of a
    # package, compiled by the CLI for Claude Code for instance, names no agent until its kit
    # is forged: `with_keys_of` gives it the keys of the agent named, each optional, so that
    # whichever the environment holds goes to the proxy. They are data of the form, like any
    # key, and a variable the spec already gives a key keeps it.
    packaged = SandboxSpec.package(TARGET / "claude-package").with_keys_of(Agent.CLAUDE)
    keys = packaged.to_json()["keys"]
    if keys != [{"env": "ANTHROPIC_API_KEY", "service": "anthropic", "optional": True}]:
        raise SystemExit(f"error: the keys of claude are {keys}")
    print(f"the keys of claude in the form of a spec of a package: {json.dumps(keys)}")


def kept_on_failure(spec: SandboxSpec) -> None:
    """Step 7b: a spec that keeps its sandbox when a launch fails, explained rather than run."""
    # A launch that fails once the sandbox exists removes it, and raises `LaunchError`: its
    # `sandbox` is the name, its `id` the identifier the daemon gave it, its `step` the one
    # that failed (`start`, its startup commands included; `network`, its HTTP rules; `keys`,
    # pushing its keys), `kept` whether the sandbox stays, and the error of the daemon its
    # `__cause__`. An install command that fails fails the creation itself, and the daemon
    # removes the sandbox.
    #
    # `keep_on_failure()`, `"keep_on_failure": true` in JSON, keeps the sandbox for a look
    # inside; the program then removes it by its identifier, never another sandbox given the
    # same name since:
    #
    #     try:
    #         lease = await spec.keep_on_failure().launch(client, name, keys)
    #     except LaunchError as error:
    #         print(f"{error.sandbox} failed at {error.step}, kept: {error.kept}")
    #         if error.kept:
    #             await client.sandbox(error.sandbox).delete(force=True, expected_id=error.id)
    #
    # A launch abandoned on the way, by a timeout or Ctrl-C, removes its sandbox all the same,
    # kept by the spec or not, as nobody is left to look inside. The example does not run a
    # failing launch: no step of a launch fails on the daemon deterministically without
    # changing its state. A test makes one fail against the fake daemon of
    # `fastsandbox.testing` instead, with a route that refuses the HTTP rules.
    kept = spec.keep_on_failure()
    if kept.to_json().get("keep_on_failure") is not True:
        raise SystemExit("error: the spec does not keep its sandbox on failure")
    print("the same spec, keeping its sandbox when a launch fails: keep_on_failure is true")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
