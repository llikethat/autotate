"""Scan, import and ingest the fixture sequence through a running stack."""

import json
import sys
import time
import urllib.request

BASE = sys.argv[1]
SEQUENCE = "demo_show/SQ010"


def call(path: str, body: object = None) -> bytes:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(BASE + path, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def main() -> None:
    shots = json.loads(call("/scan", {"path": SEQUENCE}))["shots"]
    wanted = [
        {"code": s["code"], "plate_path": s["candidates"][0]["path"]}
        for s in shots
        if s["candidates"]
    ]
    assert len(wanted) == 3, shots
    call(
        "/imports",
        {"path": SEQUENCE, "show_code": "smoke", "sequence_code": "SQ010", "shots": wanted},
    )
    for _ in range(120):
        tree = json.loads(call("/tree"))
        show = next(s for s in tree if s["code"] == "smoke")
        states = [s["job"] for s in show["sequences"][0]["shots"]]
        assert not any(j["state"] == "failed" for j in states), states
        if all(j["state"] == "succeeded" for j in states):
            break
        time.sleep(1)
    else:
        raise AssertionError("ingest did not finish")
    for entry in show["sequences"][0]["shots"]:
        shot = entry["shot"]
        assert (shot["first_frame"], shot["last_frame"]) == (1001, 1016), shot
        assert call(f"/shots/{shot['id']}/frames/1001/proxy.jpg")[:2] == b"\xff\xd8"
    print("ingest ok")


if __name__ == "__main__":
    main()
