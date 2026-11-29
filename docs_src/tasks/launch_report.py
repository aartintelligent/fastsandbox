from fastsandbox import Context, FastSandbox, Network

app = FastSandbox("reports")


@app.task(kit="shell", network=Network.allow("pypi.org") | Network.deny("example.org"))
async def launch_report(ctx: Context) -> dict[str, list[str]]:
    """What the launch of the sandbox of this run did, as its lease reports it."""
    created = ctx.lease.created
    ctx.log(f"created {created.name}, identifier {created.id}")
    report = ctx.lease.report
    return {
        "kits": report.kits,
        "allowed": report.network.allow,
        "denied": report.network.deny,
        "withheld": report.withheld,
    }
