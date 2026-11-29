import os

import fastsandbox
from fastsandbox import Agent, Keys, KitCache, SandboxSpec

# One spec for every sandbox of the job: nothing secret, nothing named.
spec = (
    SandboxSpec.agent(Agent.CLAUDE)
    .with_workspace(os.getcwd())
    .with_network_deny("*.pastebin.com")
    .with_agent_keys()
    .with_env("REVIEW_MODE", "strict")
)


async def main() -> None:
    client = await fastsandbox.connect()
    await spec.check(client)
    cache = KitCache()
    for job in ("review-1", "review-2"):
        # The keys the environment holds go to the proxy; the sandbox holds placeholders.
        async with spec.launch(client, job, Keys.from_env(spec), cache=cache) as lease:
            status = await lease.sandbox.exec(["git", "status", "--short"])
            print(f"{job}: {status.stdout.strip() or 'clean'}")
            print(f"  kits: {', '.join(lease.report.kits[1:])}")


if __name__ == "__main__":
    fastsandbox.run(main())
