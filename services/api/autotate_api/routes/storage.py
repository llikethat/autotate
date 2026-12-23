"""Browsing and scanning the plate share and the uploads folder, and uploading files."""

import fcntl
import logging
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from autotate_api.deps import SettingsDep, root_path, safe_path
from common.scan import IMAGE_SUFFIXES, VIDEO_SUFFIXES, ShotScan, scan_directory, subdirectories
from common.schemas import PlateRoot

logger = logging.getLogger("api.storage")
router = APIRouter()

MAX_CHUNK_BYTES = 16 * 1024 * 1024
FREE_SPACE_MARGIN_BYTES = 1024**3
PART_SUFFIX = ".part"


class Listing(BaseModel):
    root: PlateRoot
    path: str
    directories: list[str]


class ScanRequest(BaseModel):
    root: PlateRoot = PlateRoot.PLATES
    path: str = ""


class ScanResult(BaseModel):
    root: PlateRoot
    path: str
    shots: list[ShotScan]


class UploadState(BaseModel):
    received: int
    complete: bool


def _directory(base: Path, relative: str) -> Path:
    directory = safe_path(base, relative)
    if not directory.is_dir():
        raise HTTPException(404, f"no such folder: {relative or '.'}")
    return directory


@router.get("/browse", response_model=Listing)
def browse(settings: SettingsDep, root: PlateRoot = PlateRoot.PLATES, path: str = "") -> Listing:
    """List the subfolders of a folder under the chosen root."""
    directory = _directory(root_path(settings, root), path)
    try:
        return Listing(root=root, path=path, directories=subdirectories(directory))
    except PermissionError as error:
        raise HTTPException(403, f"the server may not read this folder: {path}") from error


@router.post("/scan", response_model=ScanResult)
def scan(settings: SettingsDep, request: ScanRequest) -> ScanResult:
    """Scan a sequence folder: each subfolder is a shot."""
    base = root_path(settings, request.root)
    directory = _directory(base, request.path)
    try:
        shots = scan_directory(directory, base)
    except PermissionError as error:
        raise HTTPException(403, f"the server may not read {error.filename}") from error
    return ScanResult(root=request.root, path=request.path, shots=shots)


def _upload_target(settings: SettingsDep, path: str) -> Path:
    """Validate an upload path: a plate file inside a named folder."""
    target = safe_path(settings.uploads_root, path)
    parts = Path(path).parts
    if len(parts) < 2 or any(part.startswith(".") for part in parts):
        raise HTTPException(400, "upload paths must be folder/file and may not be hidden")
    if target.suffix.lower() not in IMAGE_SUFFIXES + VIDEO_SUFFIXES:
        raise HTTPException(415, f"not a plate file type: {target.name}")
    return target


def _state(target: Path) -> UploadState:
    if target.is_file():
        return UploadState(received=target.stat().st_size, complete=True)
    part = target.with_name(target.name + PART_SUFFIX)
    return UploadState(received=part.stat().st_size if part.is_file() else 0, complete=False)


@router.get("/uploads/status", response_model=UploadState)
def upload_status(settings: SettingsDep, path: str) -> UploadState:
    """Return how much of a file has arrived, so an interrupted upload can resume."""
    return _state(_upload_target(settings, path))


def _append(target: Path, chunk: bytes, offset: int, total: int) -> UploadState:
    state = _state(target)
    if state.complete:
        if state.received == total:
            return state
        raise HTTPException(409, f"a different file named {target.name} already exists")
    if offset != state.received:
        raise HTTPException(409, f"expected offset {state.received}")
    if offset + len(chunk) > total:
        raise HTTPException(400, "chunk goes past the end of the file")
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < total - offset + FREE_SPACE_MARGIN_BYTES:
        raise HTTPException(507, "not enough free space in UPLOADS_ROOT")
    part = target.with_name(target.name + PART_SUFFIX)
    with part.open("ab") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        # Checked again under the lock, in case two clients send the same file.
        if handle.seek(0, 2) != offset:
            raise HTTPException(409, "another upload of this file is in progress")
        handle.write(chunk)
    received = offset + len(chunk)
    if received == total:
        part.rename(target)
        logger.info("upload complete: %s", target.name)
    return UploadState(received=received, complete=received == total)


@router.put("/uploads/chunk", response_model=UploadState)
async def upload_chunk(
    request: Request, settings: SettingsDep, path: str, offset: int, total: int
) -> UploadState:
    """Append one chunk (the raw request body) to a file under UPLOADS_ROOT."""
    target = _upload_target(settings, path)
    if offset < 0 or total <= 0:
        raise HTTPException(400, "offset must be 0 or more and total above 0")
    chunk = bytearray()
    async for piece in request.stream():
        chunk.extend(piece)
        if len(chunk) > MAX_CHUNK_BYTES:
            raise HTTPException(413, "chunk is too large")
    return await run_in_threadpool(_append, target, bytes(chunk), offset, total)
