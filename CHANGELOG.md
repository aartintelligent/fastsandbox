# Changelog

## [0.3.0](https://github.com/aartintelligent/fastsandbox/compare/v0.2.0...v0.3.0) (2026-11-30)


### ⚠ BREAKING CHANGES

* **client:** `exec()`, `attach()` and `agent_session()` raise `TypeError` when a full `ExecSpec`, `AttachSpec` or `AgentSessionSpec` comes with `user`, `working_dir`, `env`, `tty` or `size`, which they ignored before. Set them on the spec instead.

### Added

* **framework:** warn when the allowances of a run restrict nothing ([#76](https://github.com/aartintelligent/fastsandbox/issues/76)) ([f5d738a](https://github.com/aartintelligent/fastsandbox/commit/f5d738ab702859710ae3fc96c3530910b127c045)), closes [#66](https://github.com/aartintelligent/fastsandbox/issues/66)
* **native:** forward the logs of the crates to Python logging ([#78](https://github.com/aartintelligent/fastsandbox/issues/78)) ([24abcdf](https://github.com/aartintelligent/fastsandbox/commit/24abcdff6a65d8f1e838cd064bcc70282f4aa51c)), closes [#69](https://github.com/aartintelligent/fastsandbox/issues/69)


### Fixed

* **agents:** keep the exit wait of a prompt apart from its timeout ([#74](https://github.com/aartintelligent/fastsandbox/issues/74)) ([6bbfc6e](https://github.com/aartintelligent/fastsandbox/commit/6bbfc6e38fbdcb5450ce162bfa61f3461099b23b)), closes [#65](https://github.com/aartintelligent/fastsandbox/issues/65)
* **client:** delete the sandbox of a creation block by its identifier ([#71](https://github.com/aartintelligent/fastsandbox/issues/71)) ([3f3f881](https://github.com/aartintelligent/fastsandbox/commit/3f3f8814a10b96adb6d5f07bc46eb3871c093d80))
* **client:** refuse keyword arguments given along with a full spec ([#77](https://github.com/aartintelligent/fastsandbox/issues/77)) ([401480a](https://github.com/aartintelligent/fastsandbox/commit/401480ae3b1dd082f67bc70fdf164d33a5d5161d)), closes [#68](https://github.com/aartintelligent/fastsandbox/issues/68)
* **cli:** report invalid inputs without a traceback, and the notes of an error ([#73](https://github.com/aartintelligent/fastsandbox/issues/73)) ([d88c0a9](https://github.com/aartintelligent/fastsandbox/commit/d88c0a9de0ba5c4ed3a1ea56cc5ff7fba685e0a5)), closes [#62](https://github.com/aartintelligent/fastsandbox/issues/62)
* **framework:** keep one bound per event loop with loops in several threads ([#75](https://github.com/aartintelligent/fastsandbox/issues/75)) ([4757f94](https://github.com/aartintelligent/fastsandbox/commit/4757f94b57ac15658ae03c2dce4091fa3e32548b)), closes [#67](https://github.com/aartintelligent/fastsandbox/issues/67)
* **native:** take the crates of docker-sandbox 0.5.2 ([#79](https://github.com/aartintelligent/fastsandbox/issues/79)) ([cf94be4](https://github.com/aartintelligent/fastsandbox/commit/cf94be47e05988cfd499fa55cd47e5067d666e69))
* **native:** wait for the cleanups of the crates before the exit ([#80](https://github.com/aartintelligent/fastsandbox/issues/80)) ([a23f17f](https://github.com/aartintelligent/fastsandbox/commit/a23f17f7e6b477ad6678a7defbcdc695bf852d69)), closes [#70](https://github.com/aartintelligent/fastsandbox/issues/70)
* **policy:** give HTTP rule changes the path /** by default ([#72](https://github.com/aartintelligent/fastsandbox/issues/72)) ([1756adb](https://github.com/aartintelligent/fastsandbox/commit/1756adb28759e1871ba523c7a540a86d2f2c2aaf)), closes [#64](https://github.com/aartintelligent/fastsandbox/issues/64)

## [0.2.0](https://github.com/aartintelligent/fastsandbox/compare/v0.1.3...v0.2.0) (2026-11-29)


### ⚠ BREAKING CHANGES

* **tasks:** `allow_agent_hosts` is removed: the kit of an agent declares its hosts. `Network` no longer holds rule changes (`changes`, `apply(sandbox)`): `allow_http` and `deny_http` require `methods`. A host that is no host pattern raises `InvalidSpecError`, and a rule the daemon refuses `LaunchError`, in place of `InvalidRequestError` and `OperationFailedError`. The keys of an agent are pushed as custom secrets, not service secrets.
* **kits:** an `McpServer` names its `kind`: `McpServer(name=..., url=...)` is no longer one; build it with `McpServer.host()`, `remote()` or `stdio()`.
* **agents:** `AGENTS`, `AgentProfile`, `Credential` and `agent_profile` are removed: `Agent` holds the profiles. `AgentRunner(sandbox, agent, kit_agent)` takes the `Agent`, and its `agent` attribute is the `Agent` rather than the `KitAgent`, now `kit_agent`; `profile` is gone. `Task.agent` is an `Agent`, whose `name` is the name of its member (`CLAUDE`): its value is the name of the agent.
* **kits:** kits are read as the CLI reads them. A base kit named without a slash that is not an agent `sbx` knows raises `InvalidKitError` (it was the image `docker.io/sbx/<name>`); a base kit given as a path raises `KitForgeError` for the forge, whether the directory exists or not; a mixin that names no directory, or names an image or a Git repository, raises `InvalidKitError`. `Kit.cache_key` is removed, and a cache names the directories of its packages itself. A forged package suits the daemon it was forged for only while fastsandbox binds the same version of the crates.
* the modules of the package moved into their subpackage. `fastsandbox.mixins` is `fastsandbox.kits`, and `fastsandbox.agents`, `applications`, `tasks`, `context`, `network`, `params` and `dependencies` are under `fastsandbox.framework`; `fastsandbox.client` and `fastsandbox.kits` are subpackages that re-export what their modules held.
* KitCache no longer compiles with the sbx CLI unless given it, and keeps its packages in memory unless given a directory; KitPackage.dir and PackageImage.path are None for a package held in memory.

### Added

* **agents:** give an agent task MCP servers, and each run their tokens ([#32](https://github.com/aartintelligent/fastsandbox/issues/32)) ([e90e155](https://github.com/aartintelligent/fastsandbox/commit/e90e1553df11d3f075817ea657e6751e8afbf670))
* **blueprint:** describe a sandbox as data, check it and launch it ([#30](https://github.com/aartintelligent/fastsandbox/issues/30)) ([b088795](https://github.com/aartintelligent/fastsandbox/commit/b0887956bf8b43e3adf68a9841fc6702f35b953d))
* **blueprint:** launch a spec on a package held in memory ([#43](https://github.com/aartintelligent/fastsandbox/issues/43)) ([3f8380d](https://github.com/aartintelligent/fastsandbox/commit/3f8380da9eb84a32ff096b590d32d15ddef9bbc7))
* **client:** read creation lines, check host patterns, stream exports, keep secrets as given ([#48](https://github.com/aartintelligent/fastsandbox/issues/48)) ([539cc3a](https://github.com/aartintelligent/fastsandbox/commit/539cc3a4680ac622c2599011a853811c964e380f))
* forge kits without the sbx CLI by default ([#11](https://github.com/aartintelligent/fastsandbox/issues/11)) ([5355a4f](https://github.com/aartintelligent/fastsandbox/commit/5355a4f6645b546602ed28486d1b9ecee850d232))
* give the agent MCP servers through a mixin ([#13](https://github.com/aartintelligent/fastsandbox/issues/13)) ([0b0df2e](https://github.com/aartintelligent/fastsandbox/commit/0b0df2ee68cce1585d82d4a46d2834f47b0a0d04))
* **kits:** forge mixins over every kit of a compiled package ([#44](https://github.com/aartintelligent/fastsandbox/issues/44)) ([c735114](https://github.com/aartintelligent/fastsandbox/commit/c7351141031980c43104ec5f2db400447a4c2e36))
* **kits:** MCP servers of three kinds, for claude, copilot and opencode ([#29](https://github.com/aartintelligent/fastsandbox/issues/29)) ([f772f70](https://github.com/aartintelligent/fastsandbox/commit/f772f706632b6312d94b1d6b38e286ea67fa637f))
* **kits:** read kits as the CLI does, and assemble packages by hand ([#47](https://github.com/aartintelligent/fastsandbox/issues/47)) ([5e1d097](https://github.com/aartintelligent/fastsandbox/commit/5e1d097900db7bb534cd641e2096795130718681))
* move to docker-sandbox 0.3.0 and report withheld credentials ([#9](https://github.com/aartintelligent/fastsandbox/issues/9)) ([388b0cc](https://github.com/aartintelligent/fastsandbox/commit/388b0cc099ccf3c5c3f286bb8693234cebcf481c))
* **testing:** fake attached commands and agent sessions ([#38](https://github.com/aartintelligent/fastsandbox/issues/38)) ([2134a26](https://github.com/aartintelligent/fastsandbox/commit/2134a263b632406db924b05947c1a78f17a61e83))
* write kit mixins in Python ([#12](https://github.com/aartintelligent/fastsandbox/issues/12)) ([18df267](https://github.com/aartintelligent/fastsandbox/commit/18df26792d8777501aea1e6b1b165a5e77b45b6d))


### Fixed

* **client:** keep the error of a block when the cleanup of its sandbox fails too ([#52](https://github.com/aartintelligent/fastsandbox/issues/52)) ([11aedf7](https://github.com/aartintelligent/fastsandbox/commit/11aedf7eb34dd038181114b2b0fb4ab843aeda89))
* **client:** keep the value of a service credential given as a `SecretStr` ([d6b6c29](https://github.com/aartintelligent/fastsandbox/commit/d6b6c294b96ee224ee1b7a3303540861d9f0b221))
* **client:** warn of a daemon outside the supported API range when `version_policy` is `warn` ([d6b6c29](https://github.com/aartintelligent/fastsandbox/commit/d6b6c294b96ee224ee1b7a3303540861d9f0b221))
* **cli:** print the supported API range with its maximum excluded, and input annotations as written ([d6b6c29](https://github.com/aartintelligent/fastsandbox/commit/d6b6c294b96ee224ee1b7a3303540861d9f0b221))
* give the path of an error as a string, as documented ([#20](https://github.com/aartintelligent/fastsandbox/issues/20)) ([58657ef](https://github.com/aartintelligent/fastsandbox/commit/58657ef886b0d7948c310b405b32d460953741b7))
* **kits:** keep the packages of a kit cache apart and compiled when asked ([#19](https://github.com/aartintelligent/fastsandbox/issues/19)) ([64e8408](https://github.com/aartintelligent/fastsandbox/commit/64e8408bd77b8c165b1c4f4a9d168ffcb848c162))
* **kits:** read the images of a package kept in a directory ([#14](https://github.com/aartintelligent/fastsandbox/issues/14)) ([9d06fee](https://github.com/aartintelligent/fastsandbox/commit/9d06fee08d30c61023f9f82ef65ef58ae9fbe990))
* **native:** wait for the results under way before the interpreter exits ([08f4f88](https://github.com/aartintelligent/fastsandbox/commit/08f4f88837981779cf0f1db5a84c136a66863b06))
* **tasks:** bound the runs of an application per event loop ([#37](https://github.com/aartintelligent/fastsandbox/issues/37)) ([2743c6e](https://github.com/aartintelligent/fastsandbox/commit/2743c6e8523cc2395619bced7d03b18346a7343e))
* **tasks:** give an agent task its keys whatever its kit, and refuse mounts without a workspace ([#36](https://github.com/aartintelligent/fastsandbox/issues/36)) ([34f814b](https://github.com/aartintelligent/fastsandbox/commit/34f814be46da03b76322a8ac0ca7b9641e0a6062))
* **tasks:** report only the deadline of a task as its timeout, not a timeout raised inside it ([d6b6c29](https://github.com/aartintelligent/fastsandbox/commit/d6b6c294b96ee224ee1b7a3303540861d9f0b221))
* **tasks:** report the credentials the daemon withholds from the sandbox of a run ([#18](https://github.com/aartintelligent/fastsandbox/issues/18)) ([d6574c0](https://github.com/aartintelligent/fastsandbox/commit/d6574c0734d0bc34ce0c45cde5db5f4821544e0b))


### Documentation

* align the pages with the host checks and withheld credentials of 0.2.0 ([#16](https://github.com/aartintelligent/fastsandbox/issues/16)) ([0c1b084](https://github.com/aartintelligent/fastsandbox/commit/0c1b084e462e1a3c2672f5d57b448bbc3aa69e2e))
* correct the pages, the docstrings and the API reference against the code, and test every snippet against the fake daemon ([d6b6c29](https://github.com/aartintelligent/fastsandbox/commit/d6b6c294b96ee224ee1b7a3303540861d9f0b221))
* **examples:** check MCP servers with the client of the official MCP Python SDK ([#50](https://github.com/aartintelligent/fastsandbox/issues/50)) ([64aae0a](https://github.com/aartintelligent/fastsandbox/commit/64aae0ac65cd8efa60ce8f9c45c22025550971db))
* **examples:** check the MCP server of agent-kit-forge with the client of the examples ([#17](https://github.com/aartintelligent/fastsandbox/issues/17)) ([3d37679](https://github.com/aartintelligent/fastsandbox/commit/3d3767903b86f6c2b0570a283d3d2dd977a15543))
* **examples:** give the agents their keys through the proxy, as the examples of docker-sandbox do ([#33](https://github.com/aartintelligent/fastsandbox/issues/33)) ([5aa37d6](https://github.com/aartintelligent/fastsandbox/commit/5aa37d686327b6a65810a60dc26d49f92e62e82e))
* **examples:** keep the examples in step with the crates and their rewritten twins ([#45](https://github.com/aartintelligent/fastsandbox/issues/45)) ([2aaf5b6](https://github.com/aartintelligent/fastsandbox/commit/2aaf5b6e449749999d96e302e4fd5c0f953f5c55))
* **examples:** show the forge, kit mixins in Python and withheld credentials ([#15](https://github.com/aartintelligent/fastsandbox/issues/15)) ([4c36913](https://github.com/aartintelligent/fastsandbox/commit/4c3691302a886fd810d77a4000ac8219c06d93c5))
* **examples:** take the steps of the twins that the bindings now allow ([#49](https://github.com/aartintelligent/fastsandbox/issues/49)) ([8146e9a](https://github.com/aartintelligent/fastsandbox/commit/8146e9a5d1a06bbbcfd9f54483ab32f5c28799e9))
* **examples:** write each example as a tutorial, and cover the whole library ([18ff3f9](https://github.com/aartintelligent/fastsandbox/commit/18ff3f97ab6807770981ab40673508ad5144202c))
* say that a Claude subscription needs no API key ([#56](https://github.com/aartintelligent/fastsandbox/issues/56)) ([3e5b6a9](https://github.com/aartintelligent/fastsandbox/commit/3e5b6a9a3586da3f7579854f93cde18c56904dfe))
* straighten the site, the snippets and the plugin after binding the crates ([#35](https://github.com/aartintelligent/fastsandbox/issues/35)) ([b119561](https://github.com/aartintelligent/fastsandbox/commit/b1195610464e58c11c397cb2188d231db8cf4ae1))


### Changed

* **agents:** take the agents and their profiles from the crate ([#28](https://github.com/aartintelligent/fastsandbox/issues/28)) ([4fd86ce](https://github.com/aartintelligent/fastsandbox/commit/4fd86ce12a61a45da4ff3009a721aa53e683296a))
* **kits:** resolve, reuse and keep kits as the crate does ([24b5c2c](https://github.com/aartintelligent/fastsandbox/commit/24b5c2cd5a2efefed7721b8c0796e4139ca9b52b))
* lay the package out by crate ([#25](https://github.com/aartintelligent/fastsandbox/issues/25)) ([479eb5b](https://github.com/aartintelligent/fastsandbox/commit/479eb5bec17cb305ad5c57fb1ccfa18455e2f6e8))
* **tasks:** launch the sandbox of each run from its spec ([58d15e3](https://github.com/aartintelligent/fastsandbox/commit/58d15e35f8d360dfeae7911e00cddff28cb60457))
* **tasks:** take the keys of an agent and the rule of further mounts from the crate ([#42](https://github.com/aartintelligent/fastsandbox/issues/42)) ([889f561](https://github.com/aartintelligent/fastsandbox/commit/889f561e71d633453a78009611b50cc0da3b4088))

## [0.1.3](https://github.com/aartintelligent/fastsandbox/compare/v0.1.2...v0.1.3) (2026-11-26)


### Added

* support Python 3.12 and 3.13 ([#7](https://github.com/aartintelligent/fastsandbox/issues/7)) ([863b047](https://github.com/aartintelligent/fastsandbox/commit/863b04744de70978cc147ffc4f4e24dcfaa41db4))

## [0.1.2](https://github.com/aartintelligent/fastsandbox/compare/v0.1.1...v0.1.2) (2026-11-26)


### Documentation

* rewrite the README for users, with badges ([#5](https://github.com/aartintelligent/fastsandbox/issues/5)) ([cfcc4da](https://github.com/aartintelligent/fastsandbox/commit/cfcc4dafc82acdb38329d090f7cbeea8aa119121))

## [0.1.1](https://github.com/aartintelligent/fastsandbox/compare/v0.1.0...v0.1.1) (2026-11-25)


### Documentation

* align the pages and docstrings with the code ([#2](https://github.com/aartintelligent/fastsandbox/issues/2)) ([f672a94](https://github.com/aartintelligent/fastsandbox/commit/f672a9478bb3d9fc6a50ba2afdd1dd433b730301))

## 0.1.0 (2026-11-25)


### Added

* first release of fastsandbox ([3af1f89](https://github.com/aartintelligent/fastsandbox/commit/3af1f89ae997eefc4b4e6c7b6a8d314a705d42ad))
