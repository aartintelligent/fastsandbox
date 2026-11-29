# my-agents

Coding agents at work in throw-away sandboxes of
[Docker Sandboxes](https://docs.docker.com/ai/sandboxes/), with
[fastsandbox](https://aartintelligent.github.io/fastsandbox/).

## Requirements

- Docker Sandboxes, installed and running for your user: `sbx version` answers.
- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).
- A credential for the agent. For Claude Code, a Claude subscription signed in
  under `sbx` (`sbx run claude`, then `/login`) needs no key; otherwise
  `ANTHROPIC_API_KEY` in the environment. A key goes to the proxy of the
  sandbox of each run only; the sandbox holds a placeholder.

## Run

```sh
uv sync
uv run fastsandbox run fix --repo /path/to/repository --issue "the parser drops the last line" > fix.patch
git -C /path/to/repository am "$PWD/fix.patch"
```

The agent works on a private clone of the repository: the repository is not
touched until you apply the patch.

## Test

```sh
uv run pytest
```

The tests need no daemon.
