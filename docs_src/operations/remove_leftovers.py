import sys

import fastsandbox
from fastsandbox.models import SandboxState


async def main(prefix: str) -> None:
    client = await fastsandbox.connect()
    for info in await client.sandboxes.list():
        # Only the stopped sandboxes named as your runs name theirs.
        if not info.name.startswith(prefix) or info.status != SandboxState.STOPPED:
            continue
        print(f"removing {info.name}, created {info.created_at}")
        # Refused with a ConflictError if another sandbox took the name since.
        await client.sandbox(info.name).delete(force=True, expected_id=info.id)


if __name__ == "__main__":
    fastsandbox.run(main(sys.argv[1]))
