"""Kit packages."""

from __future__ import annotations

from pydantic import BaseModel, PrivateAttr

__all__ = ["PackageImage"]


class PackageImage(BaseModel):
    """An image archive of a kit package.

    The images a package lists (`KitPackage.images`) name their archive without holding it:
    `KitPackage.image_archive(index)` reads it. An image made with `PackageImage.in_memory`
    holds its archive, for a package assembled by hand (`KitPackage.in_memory`).

    Attributes:
        path: Path of the archive, `None` for an archive held in memory, as those of a
            package forged in memory are.
        reference: Reference the archive loads as, when known.
        size: Size of the archive in bytes, of the file or of the bytes held in memory, when
            known.
    """

    path: str | None = None
    reference: str | None = None
    size: int | None = None
    _archive: bytes | None = PrivateAttr(default=None)

    @classmethod
    def in_memory(cls, reference: str, archive: bytes) -> PackageImage:
        """An image whose archive `archive` is held in memory, loaded under `reference`.

        The daemon loads it under `reference` when it does not hold an image of that reference
        yet: an image it holds is not loaded again.
        """
        image = cls(reference=reference, size=len(archive))
        image._archive = bytes(archive)
        return image

    @property
    def archive(self) -> bytes | None:
        """The archive this image holds, made with `in_memory`; `None` for a listed image."""
        return self._archive
