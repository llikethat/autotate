"""Export of approved work: PDF brief, JSON and annotated frames (CLAUDE.md section 9)."""

import base64
import io
import json
import re
import socket
import zipfile
import zlib
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_worker.tasks import run_export
from common.schemas import ShotExport

from .test_pipeline import InProcessSegmenter, Stack, segmenter, stack  # noqa: F401
from .test_review import SQUARE, annotated, review

CODE = "SQ010_SH0020"


def export(stack: Stack, shot_id: int) -> Path:  # noqa: F811
    """Queue the export through the API, run it as the worker would; return the export folder."""
    job = stack.client.post(f"/shots/{shot_id}/export")
    assert job.status_code == 200, job.text
    assert job.json()["kind"] == "export" and job.json()["state"] == "queued"
    assert stack.queue.sent == [(shot_id, job.json()["id"])]
    run_export(*stack.queue.sent.pop(), stack.settings)
    return stack.settings.data_root / str(shot_id) / "export"


def pdf_text(pdf: bytes) -> str:
    """Take a PDF written by ReportLab; return the text drawn on its pages."""
    text = b""
    for stream in re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.DOTALL):
        try:
            content = zlib.decompress(base64.a85decode(stream.strip().removesuffix(b"~>")))
        except (ValueError, zlib.error):
            continue  # A picture, not page text.
        text += b"".join(re.findall(rb"\((.*?)\) Tj", content)) + b"\n"
    return text.replace(b"\\(", b"(").replace(b"\\)", b")").decode("latin-1")


def approve_some(stack: Stack, shot_id: int) -> tuple[set[int], set[int]]:  # noqa: F811
    """Approve the roto annotations but one, reject that one; leave the markers proposed.

    Returns the approved ids and the frames they are on.
    """
    annotations = review(stack, shot_id)["annotations"]
    roto = [a for a in annotations if a["task_type"] == "roto"]
    stack.client.patch(f"/annotations/{roto[0]['id']}", json={"status": "rejected"})
    for annotation in roto[1:]:
        stack.client.patch(f"/annotations/{annotation['id']}", json={"status": "approved"})
    ids = {int(str(a["id"])) for a in roto[1:]}
    return ids, {int(str(a["frame"])) for a in roto[1:]}


def test_export_holds_only_approved_annotations(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shot_id = annotated(stack, segmenter)[CODE]
    approved, frames = approve_some(stack, shot_id)
    assert approved and 1001 not in frames
    folder = export(stack, shot_id)

    state = stack.client.get(f"/shots/{shot_id}/export").json()
    assert state["job"]["state"] == "succeeded" and state["approved"] == len(approved)
    assert state["files"] == ["brief.pdf", "annotations.json", "frames.zip"]

    document = ShotExport.model_validate_json((folder / "annotations.json").read_text())
    assert {a.id for a in document.annotations} == approved
    assert {a.status for a in document.annotations} == {"approved"}
    assert {t.id for t in document.tracks} == {a.track_id for a in document.annotations}
    assert len(document.tracks) == 1 and document.shot.code == CODE

    with zipfile.ZipFile(folder / "frames.zip") as archive:
        assert set(archive.namelist()) == {f"{CODE}.{frame}.png" for frame in frames}
        for name in archive.namelist():
            assert Image.open(io.BytesIO(archive.read(name))).size == (854, 480)


def test_brief_names_the_shot_with_real_frame_numbers(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shot_id = annotated(stack, segmenter)[CODE]
    approve_some(stack, shot_id)
    flag = review(stack, shot_id)["flags"][0]
    pdf = (export(stack, shot_id) / "brief.pdf").read_bytes()
    assert pdf.startswith(b"%PDF")
    text = pdf_text(pdf)
    assert CODE in text and "demo" in text and "SQ010" in text
    assert (
        "Frame range: 1001-1016 (16 frames)" in text
        and "854 x 480" in text
        and "chroma green" in text
    )
    assert "Roto the actor." in text
    assert "Roto: " in text and "Paint marker" not in text
    assert "Frames: 1001-1016" in text
    assert "Not in scope" in text and f"Frame {flag['frame']}:" in text
    assert str(flag["note"]) in text


def test_approved_region_without_a_task_gets_its_own_section(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shot_id = annotated(stack, segmenter)[CODE]
    body = {
        "frame": 1003,
        "task_type": "paint_wire_rig",
        "label": "wire",
        "instruction": "Paint out the wire.",
        "polygon": SQUARE,
    }
    drawn = stack.client.post(f"/shots/{shot_id}/annotations", json=body).json()
    stack.client.patch(f"/annotations/{drawn['id']}", json={"status": "approved"})
    folder = export(stack, shot_id)
    text = pdf_text((folder / "brief.pdf").read_bytes())
    assert "Other approved regions" in text and "Paint out the wire." in text
    assert "Frames: 1003" in text and "Roto: " not in text
    with zipfile.ZipFile(folder / "frames.zip") as archive:
        assert archive.namelist() == [f"{CODE}.1003.png"]
        picture = Image.open(io.BytesIO(archive.read(f"{CODE}.1003.png"))).convert("RGB")
    proxy = Image.open(stack.settings.data_root / str(shot_id) / "proxy" / "1003.jpg")
    # The outline is burned in, in the colour of its task type.
    assert picture.getpixel((round(0.25 * 854), round(0.5 * 480))) == (0xFB, 0x92, 0x3C)
    assert picture.tobytes() != proxy.convert("RGB").tobytes()


def test_nothing_approved_fails_with_a_readable_message(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shot_id = annotated(stack, segmenter)[CODE]
    approve_some(stack, shot_id)
    folder = export(stack, shot_id)
    assert (folder / "brief.pdf").is_file()

    for annotation in review(stack, shot_id)["annotations"]:
        stack.client.patch(f"/annotations/{annotation['id']}", json={"status": "rejected"})
    with pytest.raises(RuntimeError, match="nothing is approved yet"):
        export(stack, shot_id)
    state = stack.client.get(f"/shots/{shot_id}/export").json()
    assert state["job"]["state"] == "failed" and state["approved"] == 0
    assert "nothing is approved yet" in state["job"]["error"]
    # The earlier export is gone, so no file shows work that is no longer approved.
    assert state["files"] == []
    assert stack.client.get(f"/shots/{shot_id}/export/brief.pdf").status_code == 404


def test_export_needs_no_network(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shot_id = annotated(stack, segmenter)[CODE]
    approve_some(stack, shot_id)
    job = stack.client.post(f"/shots/{shot_id}/export").json()

    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("export tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    run_export(shot_id, job["id"], stack.settings)
    monkeypatch.undo()
    folder = stack.settings.data_root / str(shot_id) / "export"
    assert (folder / "brief.pdf").read_bytes().startswith(b"%PDF")
    assert b"/FontFile" not in (folder / "brief.pdf").read_bytes()


def test_downloads_are_named_after_the_shot(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shot_id = annotated(stack, segmenter)[CODE]
    assert stack.client.get(f"/shots/{shot_id}/export").json() == {
        "shot_id": shot_id,
        "approved": 0,
        "job": None,
        "files": [],
    }
    assert stack.client.get(f"/shots/{shot_id}/export/brief.pdf").status_code == 404
    approve_some(stack, shot_id)
    export(stack, shot_id)
    for name, kind in [
        ("brief.pdf", "application/pdf"),
        ("annotations.json", "application/json"),
        ("frames.zip", "application/zip"),
    ]:
        answer = stack.client.get(f"/shots/{shot_id}/export/{name}")
        assert answer.status_code == 200 and answer.headers["content-type"].startswith(kind)
        assert f'filename="{CODE}_{name}"' in answer.headers["content-disposition"]
    body = json.loads(stack.client.get(f"/shots/{shot_id}/export/annotations.json").content)
    assert set(body) == {"shot", "annotations", "tracks"}
    # Only the three export files can be asked for.
    assert stack.client.get(f"/shots/{shot_id}/export/..%2Fproxy%2F1001.jpg").status_code in (
        404,
        422,
    )
    assert stack.client.get(f"/shots/{shot_id}/export/1001.jpg").status_code == 422


def test_export_of_many_shots_skips_busy_shots(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
    database: Session,
) -> None:
    shots = annotated(stack, segmenter)
    one, two = shots[CODE], shots["SQ010_SH0010"]
    database.add(models.Job(shot_id=two, kind="pipeline"))
    database.commit()
    run = stack.client.post("/exports", json={"shot_ids": [one, two, one]}).json()
    assert [job["shot_id"] for job in run["jobs"]] == [one]
    assert run["skipped"] == [
        {"code": "SQ010_SH0010", "reason": "this shot already has a job in progress"}
    ]
    assert stack.queue.sent == [(one, run["jobs"][0]["id"])]
    states = {state["shot_id"]: state for state in stack.client.get("/exports").json()}
    assert set(states) == set(shots.values())
    assert states[one]["job"]["state"] == "queued" and states[two]["job"] is None
    assert stack.client.post(f"/shots/{one}/export").status_code == 409


def test_unknown_shot_is_not_found(stack: Stack) -> None:  # noqa: F811
    assert stack.client.post("/shots/999/export").status_code == 404
    assert stack.client.get("/shots/999/export").status_code == 404
    assert stack.client.get("/shots/999/export/brief.pdf").status_code == 404
    assert stack.client.post("/exports", json={"shot_ids": [999]}).status_code == 404
    assert stack.client.post("/exports", json={"shot_ids": []}).status_code == 422
    assert stack.queue.sent == []
