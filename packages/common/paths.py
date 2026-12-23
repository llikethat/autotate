"""Safe resolution of user-supplied relative paths under a storage root."""

from pathlib import Path, PurePosixPath


class UnsafePathError(ValueError):
    """The path is absolute or tries to leave its root."""


def resolve_under(root: Path, relative: str) -> Path:
    """Take a root and a relative path; return the joined path, refusing any escape.

    Symlinks inside the root are allowed, because studio shares often link plates.
    """
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts or "\\" in relative or "\0" in relative:
        raise UnsafePathError(f"path must be relative and stay inside the root: {relative!r}")
    return root.joinpath(*pure.parts)
