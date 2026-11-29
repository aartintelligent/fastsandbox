import sys
from pathlib import Path

import fastsandbox
from fastsandbox import KitCache, SandboxSpec


async def main(directory: Path) -> None:
    client = await fastsandbox.connect()
    # Kept in a directory, one per composition, for the processes that follow.
    cache = KitCache(directory / "kits")
    package = await cache.package(client, "shell")
    print(f"kept: {package.dir is not None}, suits the daemon: {package.suits(client)}")

    # Made again in place of the one kept, for a base kit that moved in its registry.
    await cache.refresh(client, "shell")

    # A package held in memory: a spec that names no base kit is launched on it, and saving it
    # keeps it for the processes that follow.
    forged = await KitCache().package(client, "shell")
    async with SandboxSpec().launch_package(client, package=forged) as lease:
        print(f"{lease.sandbox.name}: {', '.join(lease.report.kits)}")
    forged.save(directory / "shell")


if __name__ == "__main__":
    fastsandbox.run(main(Path(sys.argv[1])))
