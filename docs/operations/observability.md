---
description: "The loggers, streams and reports fastsandbox provides, and what is kept out of them."
---

# Logging and observability

What fastsandbox tells you about its work: the loggers it writes to, the
streams a program can read, and what is kept out of them. It installs no
logging handler of its own, except in the command line, and sends nothing
anywhere: no telemetry, no OpenTelemetry.

## Loggers

| Logger | Level | What |
|---|---|---|
| `fastsandbox` | WARNING | A daemon of an API version outside the range, connected with `version_policy="warn"`; a removal that failed after an error, in a block of the client, a launch, a stream or an SSH tunnel |
| `fastsandbox.task.<name>` | WARNING | A credential the daemon withholds from the sandbox of a run; a removal that failed at the end of a run |
| `fastsandbox.task.<name>` | INFO | What the task logs with [`ctx.log()`][fastsandbox.Context.log], as `task [sandbox] message` |
| `fastsandbox.task.<name>` | DEBUG | The progress a task reports with `ctx.report_progress()` |

Configure them as any logger of the standard library:

```python
logging.basicConfig(level=logging.INFO)
```

The command line logs at WARNING, or INFO with `-v`, on standard error.

The crates underneath log through the `tracing` library of Rust, which the
native extension does not bridge: their messages, the reopening of a session
for instance, do not reach Python.

## Streams and reports

| To follow | Read |
|---|---|
| The progress of a run | `on_progress=` of [`app.run()`][fastsandbox.FastSandbox.run], fed by `ctx.report_progress()` |
| The events of the daemon: sandboxes created, stopped, removed, ports, policy changes | [`client.events.subscribe()`][fastsandbox.Events.subscribe] |
| The output of an agent, event by event | [`ctx.agent.stream()`][fastsandbox.AgentRunner.stream] |
| The progress of a creation or an image pull | `client.sandboxes.create_stream()`, `client.images.pull_stream()` |
| The hosts sandboxes reached or were refused | [`client.policy.log()`][fastsandbox.Policy.log] |
| What a launch did | `lease.report`, `ctx.lease.report`: kits, rules, keys left out, never a value |
| The metrics of a sandbox | `sandbox.vm_metrics()`, in the Prometheus format |
| The state of the daemon | `client.daemon.disk_usage()`, `diagnostics()` |

[Events and prompts](../client/events.md) and
[Stream agent events](../agents/follow.md) show them in use.

## Telling runs apart

Each run has an identifier, `ctx.run_id`, a
random hexadecimal string, and its sandbox a name and an identifier, which the
warnings of a failed removal give. fastsandbox does not put the run
identifier in the name of the sandbox or in its logs: log it yourself with
`ctx.log()` to tie a run to what it did.

## What is kept out, and what is not

- The values of keys are kept out of Python: a
  [`ProxiedKey`][fastsandbox.ProxiedKey] and [`Keys`][fastsandbox.Keys] show
  the names of their variables only, and a report never holds a value.
  Secrets in models are Pydantic `SecretStr`.
- Nothing is redacted from what a sandbox prints: the output of a command,
  the message of a
  [`CommandFailedError`][fastsandbox.exceptions.CommandFailedError], which
  holds its last lines, and what an agent writes can hold any value the
  sandbox can read, the variables of `env=` and the token of an MCP server of
  the host included. Do not log them where a secret must not go.

## Next

- [Failures and cleanup](recovery.md): what the warnings mean.
- [Events and prompts](../client/events.md): the event stream.
- [Tasks](../framework/tasks.md#logging-and-progress): logging and progress
  in a task.
