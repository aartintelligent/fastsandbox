import json
import sys
from pathlib import Path
from typing import Any

import fastsandbox
from fastsandbox import Keys, SandboxSpec


async def main(form: dict[str, Any]) -> None:
    # The JSON form of the crate, written by a program in any language.
    spec = SandboxSpec.from_json(form)
    client = await fastsandbox.connect()
    async with spec.launch(client, keys=Keys.from_env(spec)) as lease:
        print(f"{lease.sandbox.name}: keys {[key.env for key in lease.report.keys]}")
        print(f"  servers {[server.name for server in lease.report.mcp]}")


if __name__ == "__main__":
    fastsandbox.run(main(json.loads(Path(sys.argv[1]).read_text())))
