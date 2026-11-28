import os

import fastsandbox
from fastsandbox import ProxiedKey


async def main() -> None:
    client = await fastsandbox.connect()
    package = await client.package("claude")
    # For the hosts the kits of the package inject the key of `anthropic` into.
    key = ProxiedKey.for_service(
        package, "anthropic", "ANTHROPIC_API_KEY", os.environ["ANTHROPIC_API_KEY"]
    )
    print(f"{key.env} is written for {', '.join(key.hosts)}")

    # The sandbox holds the placeholder, in the variable the agent reads its key from.
    request = package.request(fastsandbox.unique_name()).with_proxied_key(key)
    async with client.create(kit=package, request=request) as sandbox, sandbox.running():
        # The proxy writes the key in place of the placeholder; its value never comes back.
        await sandbox.push_proxied_keys(key)
        print(f"{sandbox.name} holds {key.placeholder[:7]}…, never the key")


if __name__ == "__main__":
    fastsandbox.run(main())
