import fastsandbox


async def main() -> None:
    client = await fastsandbox.connect()
    async with client.create(kit="shell") as sandbox, sandbox.running():
        await sandbox.deny_hosts("example.org")
        output = await sandbox.exec(["echo", "hello"])
        print(output.stdout, end="")


if __name__ == "__main__":
    fastsandbox.run(main())
