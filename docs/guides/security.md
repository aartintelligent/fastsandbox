# Security

A sandbox isolates what runs in it from the host; fastsandbox decides what
crosses that boundary: the directories of the host, the network, the
credentials. This page lists where the boundaries are and the defaults to
change for unattended code.

## The socket is the boundary

Whoever can reach the socket of the daemon controls every sandbox of the user:
creates them, runs commands, reads files, changes the network policy. Keep the
socket, and the programs that use fastsandbox, to trusted code.

An [SSH tunnel](../client/ssh.md) is `root` in its sandbox, without credentials:
the SSH server of a sandbox accepts any user, since reaching the socket is
already the authorization.

## Network

The default network policy of `sbx` may allow every host, depending on how it
was set up. Rules added by
fastsandbox are added to that policy, they do not replace it:
[`Network.allow("pypi.org")`][fastsandbox.Network.allow] allows `pypi.org`, it
does not deny the rest. To confine a sandbox, check the policy the daemon
applies by default, deny what must stay out, and read the activity log after a
run:

- [`Network`][fastsandbox.Network] on a task, the rules of a
  [`SandboxSpec`][fastsandbox.SandboxSpec], or
  [`allow_hosts()`][fastsandbox.Sandbox.allow_hosts] and
  [`deny_hosts()`][fastsandbox.Sandbox.deny_hosts] on a sandbox: rules scoped
  to that sandbox, which go with it. The host rules of a task or a spec are a
  mixin of its kit, in force from the creation of the sandbox, its install
  commands included; its HTTP rules apply once it runs, and the
  [report](../client/blueprint.md) of the launch says when its allowances
  restrict nothing.
- [`client.policy`][fastsandbox.Policy]: the global rules, checks of a host
  against the policy, and the log of what sandboxes reached.

The kit of an agent declares the hosts its agent needs, and the daemon allows
them for its sandbox; a refusal that covers the host of a key or of an MCP server fails the
launch before anything is created. See [Network rules](../framework/network.md).

## Credentials

- **Scoped keys.** The keys of an agent are read from the environment of the
  host and given to the proxy of its sandbox only: the proxy writes them into
  the requests to the hosts the kit declares for their service, the sandbox
  only holds a placeholder, and they go with the sandbox. See
  [Proxied keys](../client/credentials.md#proxied-keys).
- **Keys in clear.** A variable that `sbx` knows no service for goes into the
  sandbox as it is, visible inside it: `KIRO_API_KEY` for `kiro`, and whatever
  a task or a spec sets with `env`. A secret belongs in a key, not a variable.
- **Tokens of MCP servers.** The token of an MCP server of the host is drawn
  for each run, the sandbox's own: the server checks it, and so tells that
  sandbox apart from every other process of the host. Unlike the keys the
  proxy holds, the sandbox holds this token in clear, in the variable
  `DOCKER_SANDBOX_MCP_<NAME>_TOKEN`, where whatever runs in it can read it; it
  gives access to that server alone.
- **Global secrets.** Secrets stored with `sbx secret set <service>` are
  injected into every sandbox, those of fastsandbox included; a secret pushed
  for one sandbox takes precedence there.
- Push only the credentials a sandbox needs.

## Host paths

What a task sees of the host is what its parameters say:

| Marker | What the sandbox gets |
|---|---|
| [`WorkspaceDir()`][fastsandbox.WorkspaceDir] | The directory, mounted read-write at its own path: changes reach the host |
| `WorkspaceDir(clone=True)` | A private clone of the Git repository of the directory; the source stays read-only |
| [`Mounted(target, read_only)`][fastsandbox.Mounted] | The directory or file, mounted at `target` (its own path by default), read-write unless `read_only=True` |
| [`Uploaded(target)`][fastsandbox.Uploaded] | A copy of the contents, the sandbox's own |

An unattended agent runs with its approvals turned off (`--yolo` and the like):
the sandbox, its mounts and its network are then the only limits. Prefer a
clone or an upload to a read-write workspace when the result is checked before
it reaches the host.

## The API of the daemon

The `sandboxd` socket API is private to Docker Sandboxes and changes with `sbx`
releases. fastsandbox checks the API version of the daemon when it connects and
refuses one it has not been audited on, unless told otherwise
(`version_policy`); see [The client](../client/index.md).

## Reporting a vulnerability

See the [security policy](../project/security-policy.md)
of the repository.
