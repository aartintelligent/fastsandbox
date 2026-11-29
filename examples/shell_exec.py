"""Commands in a shell sandbox, from a plain program to the agent of the kit.

The example shows how a program runs commands in a sandbox and reads what they
did: outputs and exit codes, `check`, users, working directory and environment,
the three ways to give a command, per-command deadlines, standard input, an
execution followed by its identifier, and the agent of the kit run without a
terminal. Each failure has its own class (`CommandFailedError`,
`SandboxTimeoutError`, `NotFoundError`), so that a program tells them apart
without reading messages.

It needs the daemon running for the current user. The sandbox is deleted at
the end, and nothing is left behind.

Run it with:

    just example shell-exec
"""

from __future__ import annotations

import sys

import fastsandbox
from fastsandbox import CommandFailedError, ExecSpec, NotFoundError, SandboxTimeoutError

EXIT_TIMEOUT = 10.0
"""How long an interactive execution is given to report its exit code, in seconds."""

GREETING = 'echo "$GREETING from $(pwd) as $(id -un)"'
"""A shell script that tells where, and as whom, it runs."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses and checks the API version of the
    # daemon. Its `long_operation_timeout`, 15 minutes by default, is the deadline of a
    # command that has none of its own.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Take the package of the `shell` kit.
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then it takes a few seconds.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")

    # 3. Create the sandbox, and keep it running while commands run in it.
    # A command sent to a stopped sandbox raises `ConflictError`: `sandbox.running()` holds
    # a session, without which the daemon stops the sandbox about 30 seconds after the last
    # one closed. The `shell` kit declares no credential, so the daemon withholds none. The
    # `async with` block deletes the sandbox on the way out, also when a step fails: a
    # sandbox left behind would stay on the daemon of the user.
    async with (
        client.create(fastsandbox.unique_name("example-exec"), kit=package) as sandbox,
        sandbox.running(),
    ):
        # 4. Run a program and its arguments.
        # A list is not interpreted by a shell: no quoting to get right. The command runs as
        # the user of the kit, `agent`, in the working directory of the kit.
        whoami = await sandbox.exec(["id", "-un"], check=True)
        print(f"default user: {whoami.stdout.strip()}")

        # 5. Run a shell script, as root, in a working directory, with a variable.
        # A string is run with `sh -c`. `user="0"` is root; `env` adds variables to those of
        # the sandbox for this command alone.
        script = await sandbox.exec(
            GREETING, user="0", working_dir="/tmp", env={"GREETING": "hello"}, check=True
        )
        print(script.stdout, end="")
        # The third way to give a command, a full `ExecSpec`, is data a program builds once
        # and keeps; `ExecSpec.shell()` builds one from a script. It runs the same command.
        spec = ExecSpec.shell(GREETING, user="0", working_dir="/tmp", env={"GREETING": "hello"})
        again = await sandbox.exec(spec, check=True)
        if again.stdout != script.stdout:
            raise SystemExit(f"error: the ExecSpec printed {again.stdout!r}")
        print("the same command as an ExecSpec: the same output")

        # 6. A non-zero exit code is an output, not an error.
        # The command ran: `exit_code` says how it ended, and `ok` whether it was 0.
        # `check()`, or `check=True`, turns it into a `CommandFailedError` that keeps the
        # exit code and both outputs.
        failing = await sandbox.exec("echo failing >&2; exit 3")
        print(f"exit code {failing.exit_code}, ok: {failing.ok}")
        try:
            failing.check()
        except CommandFailedError as error:
            print(f"checked: code {error.exit_code}, stderr {error.stderr.strip()!r}")

        # 7. A missing program is not an error either: it exits with 127, as in a shell.
        missing = await sandbox.exec(["no-such-program"])
        print(f"missing program: exit code {missing.exit_code}")

        # 8. Give a command its own deadline, shorter than the one of the client.
        # Past it, the call raises `SandboxTimeoutError`, a `TimeoutError` whose `after` says
        # how long it waited. The deadline is the client's alone: it stops waiting, and the
        # process keeps running in the sandbox until it ends, here nine seconds later.
        try:
            await sandbox.exec(["sleep", "10"], timeout=1)
        except SandboxTimeoutError as error:
            print(f"deadline: {error}")
        else:
            print("unexpected: the command ended before its deadline")

        # 9. Feed a command its standard input.
        # `exec()` sends none: a command that reads it runs as an interactive execution, a
        # connection of its own upgraded to a raw stream, where what the program writes
        # reaches the standard input of the command. `collect()` writes the input, closes it,
        # which ends `wc`, and gathers the outputs, as bytes, until the exit.
        counted = await (await sandbox.attach(["wc", "-l"])).collect(
            "one\ntwo\nthree\n", exit_timeout=EXIT_TIMEOUT
        )
        print(f"wc -l read {counted.stdout.decode().strip()} lines")

        # 10. Follow an execution by its identifier.
        # An interactive execution has an identifier, which a program can hand to another
        # task or poll: `exec_inspect()` gives its state while the daemon remembers it.
        # `wait()` reads the exit code through requests of its own, apart from the
        # connection, whose output is left unread until the end.
        session = await sandbox.attach("sleep 1; exit 3")
        short = session.id[:12]
        state = await sandbox.exec_inspect(session.id)
        print(f"execution {short}: running {state.running}")
        code = await session.wait(EXIT_TIMEOUT)
        print(f"execution {short}: ended with exit code {code}")
        # Once the daemon has reported its end, it forgets the execution: a program that
        # polls an identifier treats not found as the end, not as a failure.
        try:
            state = await sandbox.exec_inspect(session.id)
        except NotFoundError:
            print(f"execution {short}: forgotten by the daemon once ended")
        else:
            print(f"execution {short}: still known, running {state.running}")

        # 11. Run the agent of the kit, bash for `shell`, without a terminal.
        # The daemon starts the agent the kit declares. `agent_session()` passes its
        # arguments as `sbx run AGENT -- ARGS` does: they start with `-`, so they follow the
        # default command of the kit instead of replacing it. Without a terminal, standard
        # output and error come apart, as an unattended program needs them; with one, they
        # would be merged into one stream.
        agent = await (
            await sandbox.agent_session(["-c", "echo out; echo err >&2"], tty=False)
        ).collect("", exit_timeout=EXIT_TIMEOUT)
        print(
            f"agent session without a terminal: stdout {agent.stdout.decode()!r}, "
            f"stderr {agent.stderr.decode()!r}"
        )


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
