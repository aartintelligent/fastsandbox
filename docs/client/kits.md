# Kits

A sandbox is created from a kit: `shell`, the kit of a coding agent, or a
composition of a base kit and mixins. The daemon cannot resolve a kit by
itself: a **kit package** holds what the `sbx` CLI would send it for a kit,
and every sandbox of that kit is created from it through the socket alone.
fastsandbox forges packages without the CLI, the base kit rebuilt from its
published image; it compiles them with the CLI only when asked. This page
covers the cache that makes packages, compositions, mixins written in Python,
MCP servers given to the agent by a mixin, packages themselves, and kits added
to a running sandbox.

## The kit cache

`client.create(kit="shell")` gets the package of the kit from the cache of the
client, [`client.kits`][fastsandbox.Client.kits], a
[`KitCache`][fastsandbox.KitCache]: by default the one of the process
([`KitCache.default()`][fastsandbox.KitCache.default]), shared by its clients.

- A kit is forged on first use, without the `sbx` CLI: the daemon pulls and
  exports the published image of the base kit, `docker.io/sbx/shell` for
  `shell`, and the forge rebuilds the kit from it. It takes a few seconds once
  the daemon holds the image.
- The package is kept in memory for the process: nothing is written in the
  files of the host, while its images go to the image store of the daemon. A
  later process forges it again.
- `KitCache(directory)`, or `FASTSANDBOX_KIT_CACHE`, keeps the packages in a
  directory too, one directory per composition, for later processes.
- A composition is its base kit, its arguments and its mixins, the text of the
  `spec.yaml` of a mixin directory and the descriptor of a mixin written in
  Python included: a mixin changed is forged again. A package is used again
  while it suits the daemon ([`KitPackage.suits()`][fastsandbox.KitPackage.suits]):
  one forged by the version of the `docker-sandbox` crates this release
  binds, for the API the daemon speaks; one compiled by `sbx`, by the same
  version of `sbx`.
- A composition is made by one caller at a time, whatever their event loops.

`docker-sandbox-kit` keeps the packages: the cache only chooses where, and
whether they are forged or compiled
([`compiles`][fastsandbox.KitCache.compiles]).

```python title="docs_src/client/kits.py" hl_lines="7 11"
--8<-- "docs_src/client/kits.py"
```

[`client.package(kit)`][fastsandbox.Client.package] gives the package of a
kit, made now unless kept; given a package, it returns it as it is.
[`KitCache.package(client, kit)`][fastsandbox.KitCache.package] does the same
with a cache of one's choice, and
[`refresh(client, kit)`][fastsandbox.KitCache.refresh] makes the package again
in place of the one kept: for a base kit of a registry or a Git repository
that moved since, which the cache does not see by itself.

```python title="docs_src/client/kit_cache.py" hl_lines="11 13 16 21 23"
--8<-- "docs_src/client/kit_cache.py"
```

A package held in memory has no directory. A
[sandbox spec](blueprint.md#launching-on-a-package) that names no base kit,
`SandboxSpec()`, is launched on it with
[`launch_package`][fastsandbox.SandboxSpec.launch_package], and a FastSandbox
task takes it as its kit; [`save(dir)`][fastsandbox.KitPackage.save] writes it
into a directory, for a later process.

### Compiling with the CLI

The forge rebuilds published kits and reads mixins from their directories. A
base kit only the CLI builds, a directory or a Git repository, raises
[`KitForgeError`][fastsandbox.exceptions.KitForgeError]; a mixin only the CLI
resolves, an image, a ZIP file or a Git repository, raises
[`InvalidKitError`][fastsandbox.exceptions.InvalidKitError]. A cache given the
`sbx` program compiles kits with it instead:

```python
from fastsandbox import KitCache

package = await KitCache(sbx="sbx").package(client, "./kits/my-local-kit")
sandbox = await client.create(kit=package)
```

A FastSandbox application takes such a cache as `FastSandbox(kits=KitCache(sbx="sbx"))`.
The CLI runs `sbx create` once, on a throw-away sandbox, behind a proxy that
captures what it sends. It can take a few minutes for an agent kit; the kit
images it pulls stay on the daemon, as the cache of the next sandboxes. Such a
cache keeps its packages in `~/.cache/fastsandbox/kits`, or under
`$XDG_CACHE_HOME`, unless given a directory, apart from the packages forged
there, and compiles a package again when the daemon runs another `sbx`
version, or when a mixin changed. To compile ahead of time, from a shell or a
deployment script:

```sh
fastsandbox kits compile claude
fastsandbox kits compile claude --mixin ./kits/my-mixin --arg model=claude-haiku-5-5
```

A package compiled once takes mixins forged without the CLI all the same:
[`KitForge.forge_over(package, mixins)`][fastsandbox.KitForge.forge_over]
keeps every kit of the package, its base kit and its own mixins with their
images, and composes `mixins` after them, given as text or written in Python.
A [sandbox spec](blueprint.md) of a compiled package composes its own mixins,
network rules and MCP servers that way, and so does a task whose kit only the
CLI resolves.

```python
from fastsandbox import Kit, KitCache, KitForge

# A mixin given by image: only the CLI resolves it, once.
acme = Kit(base="shell", mixins=("docker.io/acme/tools:1",))
compiled = await KitCache(sbx="sbx").package(client, acme)
package = await KitForge(client).forge_over(compiled, ["./kits/my-mixin"])
```

[`forge_over_base(package, mixins)`][fastsandbox.KitForge.forge_over_base]
takes the base kit of the package alone, its first kit, without pulling its
image again, and leaves its other kits out: a package saved or compiled once is
composed again with other mixins.

## Compositions

A [`Kit`][fastsandbox.Kit] composes a `base` kit with `mixins`, in order, and
kit `args`, as `sbx create --kit-arg` takes them. Its kits are named as
`sbx create` names them, and `docker-sandbox-kit` reads them as the CLI does,
by rules its audit measured on the CLI:

| Text | As the base kit | As a mixin |
|---|---|---|
| a name without a slash: `claude`, `tools` | an agent `sbx` knows, whatever the working directory holds; any other name is refused | a directory of the working directory; refused when there is none |
| a path written as one: `./kit`, `../kit`, `/srv/kit`, `~/kit` | a directory, which only the CLI builds | a directory, whose `spec.yaml` the forge reads; refused when it is not one |
| a name with a slash: `ghcr.io/acme/kit:1`, or `oci://…` | a published image, which the forge rebuilds | an image, which only the CLI resolves, unless a name without `oci://` is a path that exists in the working directory, `kits/tools` for instance, which it then names |
| `git+https://…`, `git+ssh://…` | a Git repository, which only the CLI builds | a Git repository, which only the CLI resolves |

A mixin may also be [written in Python](#mixins-written-in-python). The forge
reads a `spec.yaml` written in the JSON subset of YAML.

[`KitRef.base(text)`][fastsandbox.KitRef.base] and
[`KitRef.mixin(text)`][fastsandbox.KitRef.mixin] read a text by those rules,
without forging anything: a [`KitRef`][fastsandbox.KitRef] holds its `kind`,
`agent`, `image`, `local` or `git`, and its `value`, the agent, the image, the
path (`~` expanded) or the repository. A text the CLI would refuse raises
[`InvalidKitError`][fastsandbox.exceptions.InvalidKitError]. A `KitRef` is
taken where a kit is (`Kit.of`, `KitForge.forge`) and where a mixin is
(`Mixin.from_ref`).

```python
from fastsandbox import KitRef

KitRef.base("claude")              # KitRef(kind='agent', value='claude')
KitRef.base("./my-kit").kind       # 'local', which only the CLI builds
KitRef.mixin("tools").kind         # 'local' when ./tools exists
```

```python
from fastsandbox import Kit

kit = Kit(base="claude", mixins=("./kits/my-mixin",), args={"model": "claude-haiku-5-5"})
sandbox = await client.create(kit=kit)
```

The forge gives the arguments to the base kit, and checks them as the CLI
does: an argument the kit does not declare, or a value it refuses, raises
[`InvalidKitError`][fastsandbox.exceptions.InvalidKitError] before anything
is created, as does a mixin it cannot take, or a kit not named as the CLI
names one. As the CLI, an argument may name its kit, `claude.model=…` for the
base kit `claude`; a mixin declares none. A mixin directory whose `spec.yaml`
cannot be read raises [`HostFileError`][fastsandbox.exceptions.HostFileError].
[`KitForge`][fastsandbox.KitForge] forges without the cache, in memory or into
a directory of one's choice, over a compiled package with
[`forge_over`][fastsandbox.KitForge.forge_over], and [`check(kit)`][fastsandbox.KitForge.check]
checks a kit before anything is pulled: its base kit, the arguments that name
it, and the kit policy of the daemon;
[`KitCompiler`][fastsandbox.KitCompiler] compiles with the CLI, and raises
[`KitCompileError`][fastsandbox.exceptions.KitCompileError] when the CLI
cannot.

## Mixins written in Python

A mixin need not be a directory. A [`KitDescriptor`][fastsandbox.KitDescriptor]
holds what it declares, the v3 descriptor of its `spec.yaml`, built in Python;
a [`Mixin`][fastsandbox.Mixin] lists it under a reference, and `Kit.mixins`
takes it as it takes a directory:

```python title="docs_src/client/kit_mixins.py" hl_lines="4-15"
--8<-- "docs_src/client/kit_mixins.py"
```

- A [`LifecycleStep`][fastsandbox.LifecycleStep] is a command, a shell command
  or a program and its arguments: run once, when the sandbox is created
  (`with_install`), or at each of its starts (`with_startup`, in the
  background with `in_background()`), as a user of the sandbox (`as_user`).
  An install command runs in an emptied environment, which keeps only
  `PATH`, `HOME`, `USER`, `TERM` and the proxy and certificate variables:
  `with_env(*names)` gives it variables of the sandbox, `with_gateway_env()`
  those that name its MCP gateway.
- `with_network_allow(*hosts)` and `with_network_deny(*hosts)` add rules while
  the sandbox runs, each host in a form the CLI takes (`host`, `*.domain`,
  `host:port`, a CIDR prefix); a deny wins over any allow.
- The models hold the format field for field, under the names it gives its
  fields: `model_dump_json()` is the descriptor as any program reads it, and
  [`to_spec()`][fastsandbox.KitDescriptor.to_spec] the text of its
  `spec.yaml`, which the CLI reads too.
  [`KitDescriptor.parse()`][fastsandbox.KitDescriptor.parse], `read()` and
  `from_json()` read a descriptor, [`Mixin.read(dir)`][fastsandbox.Mixin.read]
  the mixin of a directory, and
  [`Mixin.from_ref(text)`][fastsandbox.Mixin.from_ref] the mixin a text names,
  as `sbx create --kit` reads it: a directory, refused otherwise.
  [`Mixin.to_json()`][fastsandbox.Mixin.to_json] is the form the crate reads,
  its reference and its descriptor, as a sandbox spec holds it.
- A mixin is checked when it is made, by the rules of the forge, which
  `docker-sandbox-kit` holds: a host the CLI refuses, a URL or a path in place
  of a host, a command without a word, an install command in the background,
  a field the format does not have, or a kit argument raise
  [`InvalidKitError`][fastsandbox.exceptions.InvalidKitError] where the mixin
  is written, not when a sandbox is created from it.
- The reference is a path, as the CLI lists a local kit, whose last part names
  the mixin: the kit list of the sandbox shows it. The daemon finds the mixin
  by its image, so the path need not exist. The compiler writes the mixin into
  a directory of its own named after it, for the CLI, which lists the mixin
  under that directory; [`Mixin.save(dir)`][fastsandbox.Mixin.save] writes it
  into a directory of one's choice, as the CLI reads a local kit.

### MCP servers for the agent

[`Mixin.mcp(agent, *servers)`][fastsandbox.Mixin.mcp] is a mixin the crate
builds, `/kits/docker-sandbox-mcp-<agent>`: its install commands register
[`McpServer`][fastsandbox.McpServer]s in the configuration of the agent when
the sandbox is created, as the user `agent` (`claude mcp add` for Claude Code,
and the same for Copilot and OpenCode), and it allows the hosts of those
reached at a URL. Nothing is registered with the daemon or written on the
host. A server is one of three kinds:

| Server | Reached by the agent | Token |
|---|---|---|
| [`McpServer.host(name, port)`][fastsandbox.McpServer.host] | a process of the host, on `port` of its loopback, at `http://host.docker.internal:<port>/mcp` | in `DOCKER_SANDBOX_MCP_<NAME>_TOKEN`, which the creation sets |
| [`McpServer.remote(name, url)`][fastsandbox.McpServer.remote] | at `url`, over the network | none, or the variable of [`with_bearer_env(env)`][fastsandbox.McpServer.with_bearer_env] |
| [`McpServer.stdio(name, program)`][fastsandbox.McpServer.stdio] | a program it starts in the sandbox, its arguments given by [`with_args(*args)`][fastsandbox.McpServer.with_args] | none: it inherits the variables of the sandbox |

The tokens are not part of the mixin, so that one package serves sandboxes of
tokens of their own: [`server.env(token)`][fastsandbox.McpServer.env] gives the
variables of the creation request that hold one.

```python title="docs_src/client/kit_mcp.py" hl_lines="7 9 16"
--8<-- "docs_src/client/kit_mcp.py"
```

An agent other than `claude`, `copilot` or `opencode`, two servers of the same
name, a stdio server given a token or a server reached at a URL given
arguments raise [`InvalidKitError`][fastsandbox.exceptions.InvalidKitError]
where the mixin is made. [`to_json()`][fastsandbox.McpServer.to_json] and
[`McpServer.from_json()`][fastsandbox.McpServer.from_json] are the JSON form of
a server, as a [sandbox spec](blueprint.md) holds it. See
[Connect MCP tools](../agents/tools.md#a-server-of-the-task) for what the server
of the host is to accept.

## Packages

A [`KitPackage`][fastsandbox.KitPackage] is held in memory, or is a directory;
[`KitPackage.open(dir)`][fastsandbox.KitPackage.open] opens one, and raises
[`KitPackageError`][fastsandbox.exceptions.KitPackageError] when the directory
holds none. It records:

- `kit_refs`, the kit references, base kit first, and `kit_artifacts`, what
  the daemon receives for them;
- `dir`, its directory, `None` for a package held in memory;
- `compiled_with`, the `sbx` version that compiled it, `None` for a forged
  package, and `compiled_api`, the daemon API it was written for, which
  [`suits(client)`][fastsandbox.KitPackage.suits] compares with the daemon;
- `images`, the image archives of the kits, which
  [`load_images(client)`][fastsandbox.KitPackage.load_images] loads into the
  daemon, each a [`PackageImage`][fastsandbox.models.PackageImage] with its
  `reference`, its `path`, `None` for an archive held in memory, and its
  `size`; [`image_archive(index)`][fastsandbox.KitPackage.image_archive]
  gives the bytes of one;
- `agent`, the [`KitAgent`][fastsandbox.KitAgent] the base kit describes, if
  any: its program, its run options, the command line that runs it
  ([`command(*args)`][fastsandbox.KitAgent.command]) and the hosts it needs
  ([`hosts()`][fastsandbox.KitAgent.hosts]).

[`request(name)`][fastsandbox.KitPackage.request] gives the creation request
of a sandbox of the kit, which [`create_with(client, request)`][fastsandbox.KitPackage.create_with]
creates once adjusted, loading the images first; `client.create()` does both.
[`save(dir)`][fastsandbox.KitPackage.save] writes a package, one held in
memory included, into a directory.

A package is a creation request and the images it needs, and a forger of one's
own assembles it from them:
[`KitPackage.in_memory(template, images)`][fastsandbox.KitPackage.in_memory]
takes the request of every sandbox, whose name `{{name}}` stands for the name
of each one ([`CreateRequest.for_agent`][fastsandbox.models.CreateRequest.for_agent],
its kits and their artifacts), and images that hold their archives,
[`PackageImage.in_memory(reference, archive)`][fastsandbox.models.PackageImage.in_memory],
loaded under their reference when the daemon does not hold them yet.

```python
from fastsandbox import KitPackage
from fastsandbox.models import PackageImage

images = [
    PackageImage.in_memory(image.reference, package.image_archive(index))
    for index, image in enumerate(package.images)
]
same = KitPackage.in_memory(package.request("{{name}}"), images)
```

## Kits added to a running sandbox

A package of a composition adds its mixins to a sandbox created from the base
kit alone, in one of two ways:

| Call | How | The kit list of the sandbox |
|---|---|---|
| [`install_into(sandbox)`][fastsandbox.KitPackage.install_into] | runs the install of the kits in the running container: fast | stays as it was, so a container created again would lose the kits |
| [`add_to(sandbox)`][fastsandbox.KitPackage.add_to] | commits the container to an image, then creates it again with the longer kit list: the work in progress is kept, the sandbox keeps its identity | holds the new kits |

After a swap, the new container needs a session of its own: open a new
`async with sandbox.running():` block. A program that composes kits itself
uses the parts of the package with
[`Sandbox.add_kit_artifact()`][fastsandbox.Sandbox.add_kit_artifact] and
[`Sandbox.swap_container()`][fastsandbox.Sandbox.swap_container].

## In tests

The fake daemon serves the published kits `shell` and `claude`, so that kits
are forged against it as against the daemon;
[`fastsandbox.testing.fake_package()`][fastsandbox.testing.fake_package]
writes a package of one's own (see [Testing](../guides/testing.md)).
