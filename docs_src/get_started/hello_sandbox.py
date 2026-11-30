import fastsandbox


async def main() -> None:
    client = await fastsandbox.connect()
    async with client.create(kit="shell") as sandbox, sandbox.running():
        print("sandbox:", sandbox.name)
        output = await sandbox.exec(["echo", "Hello from the sandbox"])
        print(output.stdout, end="")
        print("exit code:", output.exit_code)
    # Leaving the block deleted the sandbox: the daemon no longer lists it.
    names = [info.name for info in await client.sandboxes.list()]
    print("still there:", sandbox.name in names)


if __name__ == "__main__":
    fastsandbox.run(main())
