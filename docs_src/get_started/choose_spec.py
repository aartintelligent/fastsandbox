import fastsandbox
from fastsandbox import SandboxSpec

spec = SandboxSpec.base("docker.io/sbx/shell:latest").with_network_deny("example.org")


async def main() -> None:
    client = await fastsandbox.connect()
    async with spec.launch(client) as lease:
        output = await lease.sandbox.exec(["echo", "hello"])
        print(output.stdout, end="")


if __name__ == "__main__":
    fastsandbox.run(main())
