import fastsandbox
from fastsandbox import Context, FastSandbox, Network

app = FastSandbox("choose")


@app.task(kit="shell", network=Network.deny("example.org"))
async def hello(ctx: Context) -> str:
    """Says hello from a sandbox."""
    output = await ctx.sandbox.exec(["echo", "hello"])
    return output.stdout.strip()


if __name__ == "__main__":
    print(fastsandbox.run(hello))
