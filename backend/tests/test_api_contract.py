"""The published contract in docs/api/: openapi.json is current, every example matches its OpenAPI schema,
and the frontend-facing behaviour (errors, Range streaming, CORS, graph, seed) works in mock mode."""
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

API_DIR = Path(__file__).resolve().parents[2] / "docs" / "api"
OPENAPI = json.loads((API_DIR / "openapi.json").read_text(encoding="utf-8"))
INDEX = json.loads((API_DIR / "examples" / "index.json").read_text(encoding="utf-8"))


def test_openapi_json_is_up_to_date():
    from scripts.export_openapi import openapi_text

    assert json.loads(openapi_text()) == OPENAPI, "docs/api/openapi.json is stale: run python scripts/export_openapi.py"


def _response_schema(method: str, path: str, status: int) -> dict:
    responses = OPENAPI["paths"][path][method]["responses"]
    resp = responses.get(str(status)) or responses[f"{str(status)[0]}XX"]
    return resp["content"]["application/json"]["schema"]


@pytest.mark.parametrize("ex", INDEX, ids=[e["file"] for e in INDEX])
def test_example_matches_openapi_schema(ex):
    schema = {**_response_schema(ex["method"], ex["path"], ex["status"]), "components": OPENAPI["components"]}
    body = json.loads((API_DIR / "examples" / ex["file"]).read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(body), key=lambda e: list(e.path))
    assert not errors, f"{ex['file']}: " + "; ".join(f"{list(e.path)}: {e.message}" for e in errors[:5])


def test_every_get_endpoint_has_an_example():
    gets = {p for p, ops in OPENAPI["paths"].items() if "get" in ops}
    covered = {e["path"] for e in INDEX if e["method"] == "get" and e["status"] == 200}
    # file bytes / Markdown text, not JSON (examples/report_markdown.md holds the Markdown example)
    binary = {"/cases/{case_id}/files/{file_id}/content", "/cases/{case_id}/report/markdown"}
    assert gets - covered - binary == set()


def test_error_examples_use_one_shape():
    for e in INDEX:
        if e["status"] >= 400:
            body = json.loads((API_DIR / "examples" / e["file"]).read_text(encoding="utf-8"))
            assert set(body) == {"error"} and body["error"]["status"] == e["status"] and body["error"]["code"]


# ---------------- live behaviour (mock mode) ----------------
@pytest.fixture(scope="module")
def seeded(client):
    from scripts.seed import seed_sample

    out = seed_sample(client, new=True)
    assert out["case"]["pipeline_status"] == "done"
    return out["case"]["id"]


def test_errors_404_422_and_unknown_route(client):
    r = client.get("/cases/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.post("/cases", json={"title": "", "timezone": "Mars/Base"})
    err = r.json()["error"]
    assert r.status_code == 422 and err["code"] == "validation_error" and len(err["details"]) == 2
    r = client.get("/no/such/route")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_413_and_pipeline_running(client, seeded, monkeypatch):
    from agents import orchestrator
    from config import settings

    monkeypatch.setattr(settings, "max_upload_mb", 0)
    r = client.post(f"/cases/{seeded}/files", files=[("files", ("big.txt", b"x" * 10, "text/plain"))])
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"
    orchestrator._running.add(seeded)
    try:
        r = client.post(f"/cases/{seeded}/pipeline/run")
        assert r.status_code == 409 and r.json()["error"]["code"] == "pipeline_running"
        assert client.get(f"/cases/{seeded}").json()["pipeline_status"] == "running"
    finally:
        orchestrator._running.discard(seeded)


def test_file_streaming_supports_range(client, seeded):
    files = {f["filename"]: f for f in client.get(f"/cases/{seeded}/files").json()}
    v = files["cctv_market_road.mp4"]
    url = f"/cases/{seeded}/files/{v['id']}/content"
    r = client.get(url, headers={"Range": "bytes=100-199"})
    assert r.status_code == 206 and len(r.content) == 100
    assert r.headers["content-range"] == f"bytes 100-199/{v['size_bytes']}"
    assert r.headers["content-type"] == "video/mp4"
    full = client.get(url)
    assert full.status_code == 200 and full.headers["accept-ranges"] == "bytes" and full.content[100:200] == r.content
    assert len(full.content) == v["size_bytes"]
    r = client.get(url, headers={"Range": f"bytes={v['size_bytes'] + 10}-"})
    assert r.status_code == 416
    pdf = client.get(f"/cases/{seeded}/files/{files['fir.pdf']['id']}/content", params={"download": "true"})
    assert pdf.headers["content-type"] == "application/pdf" and "attachment" in pdf.headers["content-disposition"]
    # one audit entry per opening, not per seek
    views = [a for a in client.get(f"/cases/{seeded}/audit").json()
             if a["action"] == "view" and a["target_id"] == v["id"]]
    assert len(views) == 1


def test_cors_for_frontend_origin(client):
    r = client.options("/cases", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "http://localhost:3000"
    r = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert "Content-Range" in r.headers["access-control-expose-headers"]
    r = client.options("/cases", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers


def test_graph_edges_point_to_nodes_and_mark_analysis(client, seeded):
    g = client.get(f"/cases/{seeded}/graph").json()
    ids = {n["id"] for n in g["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])
    assert sum(n["node_type"] == "evidence" for n in g["nodes"]) == 7
    contra = [e for e in g["edges"] if e["edge_type"] == "contradiction"]
    assert contra and all(e["source"].startswith("file:") and e["finding_id"] for e in contra)
    links = [e for e in g["edges"] if e["edge_type"] == "possible_link"]
    assert links and all(e["finding_id"] for e in links)


def test_correlation_and_timeline_shapes(client, seeded):
    co = client.get(f"/cases/{seeded}/correlation").json()
    assert len(co["contradictions"]) == 1 and co["covered_references"]
    c = co["contradictions"][0]
    assert all(x["claim"] and x["locator"]["kind"] == "text" for x in c["citations"])
    assert all(l["kind"] == "inference" for l in co["links"])
    tl = client.get(f"/cases/{seeded}/timeline").json()
    bike = [e for e in tl["events"] if e["entity_ids"]]
    assert bike, "events should carry the entities mentioned at the same location"


def test_decision_who_when_survives_rerun(client, seeded):
    con = client.get(f"/cases/{seeded}/findings", params={"finding_type": "contradiction"}).json()[0]
    r = client.post(f"/cases/{seeded}/findings/{con['id']}/decision", json={"decision": "rejected", "note": "n"})
    assert r.json()["decision"]["decided_by"] == "officer" and r.json()["decision"]["note"] == "n"
    client.post(f"/cases/{seeded}/pipeline/run")
    con2 = client.get(f"/cases/{seeded}/findings", params={"finding_type": "contradiction"}).json()[0]
    assert con2["id"] != con["id"] and con2["officer_decision"] == "rejected" and con2["decision"]["note"] == "n"


def test_seed_reuses_existing_sample_case(client, seeded):
    from scripts.seed import seed_sample

    out = seed_sample(client)
    assert out["reused"] is True and out["case"]["title"].startswith("Sample:")


@pytest.mark.parametrize("loc,expected", [
    ("p1 L12", {"kind": "text", "page": 1, "line_start": 12, "line_end": 12}),
    ("p2 L3-5", {"kind": "text", "page": 2, "line_start": 3, "line_end": 5}),
    ("p1", {"kind": "text", "page": 1, "line_start": None}),
    ("audio 00:17-00:19", {"kind": "media", "start_seconds": 17.0, "end_seconds": 19.0}),
    ("video 01:02", {"kind": "media", "start_seconds": 62.0, "end_seconds": 62.0}),
    ("image: centre-right", {"kind": "image", "region": "centre-right"}),
    ("somewhere", {"kind": "unknown"}),
])
def test_parse_locator(loc, expected):
    from views import parse_locator

    got = parse_locator(loc).model_dump()
    assert {k: got[k] for k in expected} == expected
