from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from autotate_segmenter.main import create_app
from autotate_segmenter.rle import decode, encode
from common.config import Settings

FRAMES = range(1001, 1005)


@pytest.fixture
def proxies(tmp_path: Path) -> Path:
    directory = tmp_path / "proxies"
    directory.mkdir()
    for frame in FRAMES:
        Image.new("RGB", (64, 36), (0, 128, 0)).save(directory / f"plate.{frame}.jpg")
    return directory


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(data_root=tmp_path, segmenter_backend="mock")
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_health_and_ready(client: TestClient) -> None:
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200


def test_not_ready_before_models_load(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_root=tmp_path)))
    assert client.get("/readyz").status_code == 503


def test_image_segmentation_is_deterministic(client: TestClient, proxies: Path) -> None:
    body = {"image_path": str(proxies / "plate.1001.jpg"), "phrases": ["boom microphone"]}
    first = client.post("/v1/segment/image", json=body)
    assert first.status_code == 200
    assert first.json() == client.post("/v1/segment/image", json=body).json()
    assert len(first.json()["results"][0]["detections"]) == 1


def test_video_returns_real_frame_numbers(client: TestClient, proxies: Path) -> None:
    body = {
        "proxy_dir": str(proxies),
        "first_frame": 1001,
        "last_frame": 1004,
        "keyframes": [1001, 1004],
        "phrase": "tracking marker",
    }
    response = client.post("/v1/segment/video", json=body)
    assert response.status_code == 200
    assert [f["frame"] for f in response.json()["instances"][0]["frames"]] == list(FRAMES)


def test_rejects_paths_outside_data_root(client: TestClient) -> None:
    body = {"image_path": "/etc/hostname", "phrases": ["x"]}
    assert client.post("/v1/segment/image", json=body).status_code == 400


def test_depth_disabled_returns_404(client: TestClient, proxies: Path) -> None:
    body = {"image_path": str(proxies / "plate.1001.jpg")}
    assert client.post("/v1/depth/image", json=body).status_code == 404


def test_mock_depth_is_a_vertical_gradient(tmp_path: Path, proxies: Path) -> None:
    settings = Settings(data_root=tmp_path, depth_backend="mock", segmenter_backend="mock")
    with TestClient(create_app(settings)) as client:
        body = {"image_path": str(proxies / "plate.1001.jpg")}
        response = client.post("/v1/depth/image", json=body)
        assert response.status_code == 200
        depth = np.array(Image.open(response.json()["depth_path"]))
        assert depth.shape == (36, 64)
        assert depth[0, 0] > depth[-1, 0]


@pytest.mark.parametrize("fill", [True, False])
def test_rle_round_trip(fill: bool) -> None:
    mask = np.zeros((5, 7), dtype=bool)
    mask[1:4, 2:5] = True
    if fill:
        mask[0, 0] = True
    assert np.array_equal(decode(encode(mask)), mask)
