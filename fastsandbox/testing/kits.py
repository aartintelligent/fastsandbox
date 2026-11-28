"""The published kits of the fake daemon, and kit packages that need no `sbx` CLI."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..kits import KitPackage

__all__ = ["PublishedKit", "fake_package"]

DESCRIPTOR_ANNOTATION = "vnd.docker.sandbox.kit.descriptor"
"""The annotation of the image index of a published kit that holds its descriptor."""


@dataclass
class PublishedKit:
    """A published kit the fake daemon pulls and exports, so that kits are forged from it.

    Attributes:
        descriptor: The kit descriptor its image carries, its `spec.yaml` as JSON.
        entrypoint: The entrypoint of its image.
        cmd: The command of its image.
    """

    descriptor: dict[str, Any]
    entrypoint: list[str] = field(default_factory=list)
    cmd: list[str] = field(default_factory=list)

    def export(self) -> bytes:
        """The image as `GET /docker/images/export` streams it: the small files of its export."""
        annotations = {DESCRIPTOR_ANNOTATION: json.dumps(self.descriptor)}
        index = json.dumps(
            {
                "schemaVersion": 2,
                "mediaType": "application/vnd.oci.image.index.v1+json",
                "manifests": [],
                "annotations": annotations,
            }
        ).encode()
        config = json.dumps({"config": {"Entrypoint": self.entrypoint, "Cmd": self.cmd}}).encode()
        digest = hashlib.sha256(index).hexdigest()
        config_path = f"blobs/sha256/{hashlib.sha256(config).hexdigest()}"
        files = {
            f"blobs/sha256/{digest}": index,
            config_path: config,
            "index.json": json.dumps({"manifests": [{"digest": f"sha256:{digest}"}]}).encode(),
            "manifest.json": json.dumps([{"Config": config_path}]).encode(),
        }
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for name, data in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        return buffer.getvalue()


def published_kits() -> dict[str, PublishedKit]:
    """The published kits a fake daemon serves at first: `shell`, and `claude`.

    `claude` declares the network and the credential of its agent, and the optional
    `open-url@1` the `sbx` CLI leaves out as unsupported, as the real kit does.
    """
    sbx = {"type": "com.docker.sandbox/sbx@1"}
    claude = [
        sbx,
        {
            "type": "com.docker.sandbox/network-policy@1",
            "config": {"runtime": {"allow": ["api.anthropic.com:443"]}},
        },
        {
            "type": "com.docker.sandbox/credential@1",
            "config": {
                "service": "anthropic",
                "apiKey": {
                    "inject": [
                        {"domain": "api.anthropic.com", "header": "x-api-key", "format": "%s"}
                    ]
                },
            },
        },
        {"type": "com.docker.sandbox/open-url@1", "optional": True},
    ]
    return {
        "docker.io/sbx/shell": PublishedKit(
            {
                "schemaVersion": "3",
                "kind": "workload",
                "displayName": "Shell",
                "capabilities": [sbx],
            },
            entrypoint=["bash", "-c", 'exec "$@"', "bash"],
            cmd=["bash", "-l"],
        ),
        "docker.io/sbx/claude": PublishedKit(
            {
                "schemaVersion": "3",
                "kind": "workload",
                "displayName": "Claude Code",
                "capabilities": claude,
            },
            entrypoint=["claude"],
            cmd=["--dangerously-skip-permissions"],
        ),
    }


def repository(reference: str) -> str:
    """The repository of the image reference `reference`, normalized as Docker does.

    `sbx/shell:latest` and `docker.io/sbx/shell@sha256:…` are `docker.io/sbx/shell`.
    """
    name = reference.split("@", 1)[0]
    last = name.rsplit("/", 1)[-1]
    if ":" in last:
        name = name[: len(name) - len(last)] + last.split(":", 1)[0]
    first = name.split("/", 1)[0]
    if "/" not in name:
        name = f"docker.io/library/{name}"
    elif "." not in first and ":" not in first and first != "localhost":
        name = f"docker.io/{name}"
    return name


def fake_package(
    directory: str | Path,
    *,
    agent: str = "shell",
    sbx_version: str = "v0.54.1",
    artifact: dict[str, Any] | None = None,
) -> KitPackage:
    """A kit package with no image, for the fake daemon.

    It is written into `directory`, and creates sandboxes without the `sbx` CLI.

    Args:
        directory: Where to write the package.
        agent: The agent of its kit, e.g. `shell` or `claude`.
        sbx_version: The `sbx` version it claims to be compiled with.
        artifact: The kit artifact. An agent is described by its `manifest`
            (`name`, `binary`, `runOptions`) and the hosts it needs by
            `caps.network.allow`, e.g. `{"manifest": {"name": "claude",
            "binary": "claude"}, "caps": {"network": {"allow":
            ["api.anthropic.com:443"]}}}`.

    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    body = {
        "name": "{{name}}",
        "agent": agent,
        "kits": [f"docker.io/sbx/{agent}:latest"],
        "kit_artifacts": [artifact or {}],
    }
    (directory / "create-body.json").write_text(json.dumps(body))
    (directory / "kit.json").write_text(
        json.dumps({"base": agent, "compiled_with": {"sbx": sbx_version}, "images": []})
    )
    return KitPackage.open(directory)
