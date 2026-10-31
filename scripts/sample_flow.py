"""Sample/test project through the full ASIC flow.

Runs a user through the flow: register → project → module → revision → publish →
handoff, against the live API stack at http://localhost:8000. The script marks
each step OK or FAIL so it also drives CI against a feature-frozen stack without
crashing on unimplemented stages.

Usage:
    python scripts/sample_flow.py
"""

import asyncio
import sys
import urllib.parse
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid4

import httpx

API = "http://localhost:8000"
TIMEOUT = 30.0

STEP = {
    "register": f"/api/v1/auth/register",
    "login": f"/api/v1/auth/login",
    "health": "/health",
    "create_project": f"/api/v1/projects",
    "create_module": lambda pid: f"/api/v1/projects/{pid}/modules",
    "upload_verilog": lambda wid: f"/api/v1/workspaces/{wid}/files",
    "create_revision": lambda mid: f"/api/v1/modules/{mid}/revisions",
    "publish_revision": lambda wid, ri: f"/api/v1/workspaces/{wid}/revisions/{ri}/publish",
    "get_release": lambda rid: f"/api/v1/workspace-releases/{rid}",
    "download_bundle": lambda rid: f"/api/v1/workspace-releases/{rid}/download",
    "create_handoff": lambda pid: f"/api/v1/handoffs",
    "submit_handoff": lambda hid: f"/api/v1/handoffs/{hid}/submit",
    "accept_handoff": lambda hid: f"/api/v1/handoffs/{hid}/accept",
}

VERILOG_SAMPLE = """\
module counter(
    input clk,
    input rst,
    output [3:0] q
);
    always @(posedge clk or posedge rst) begin
        if (rst) q <= 0'b0000;
        else q <= q + 1;
    end
endmodule

module top(
    input clk,
    input rst,
    output [3:0] q
);
    counter u_cnt (.clk(clk), .rst(rst), .q(q));
endmodule
"""


def log(name: str, ok: bool, detail: str = "") -> None:
    tag = "[OK]" if ok else "[FAIL]"
    print(f"{tag} {name:35s} {detail}")


class FlowLogger:
    def __init__(self):
        self.steps = defaultdict(int)
        self.failures: list[tuple[str, str]] = []

    def record(self, name: str, ok: bool, detail: str = ""):
        self.steps[name] += 1
        if not ok:
            self.failures.append((name, detail))
        log(name, ok, detail)

    async def done(self) -> bool:
        print(f"\n{len(self.steps)} steps ran, {len(self.failures)} failures.")
        return len(self.failures) == 0


class SampleFlow:
    def __init__(self):
        self.client = httpx.AsyncClient(base_url=API, timeout=TIMEOUT)
        self.logger = FlowLogger()
        self.token: str | None = None
        self.user_id: str | None = None
        self.project_id: str | None = None
        self.module_id: str | None = None
        self.workspace_id: str | None = None
        self.revision_id: str | None = None
        self.release_id: str | None = None

    async def post(self, route: str, **payload) -> bool:
        header = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            r = await self.client.post(route, headers=header, json=payload)
            self.logger.record("POST " + route[:80], r.status_code < 400, r.text[:200])
            return r.status_code < 400
        except Exception as error:
            self.logger.record("POST " + route[:80], False, str(error)[:200])
            raise RuntimeError(str(error)) from error

    async def get(self, route: str, **params) -> bool:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        full = route if not query else f"{route}?{query}"
        try:
            r = await self.client.get(full, headers=headers)
            self.logger.record("GET " + full[:80], r.status_code == 200, r.text[:200])
            return r.status_code == 200
        except Exception as error:
            self.logger.record("GET " + full[:80], False, str(error)[:200])
            raise RuntimeError(str(error)) from error

    async def close(self) -> None:
        await self.client.aclose()


async def main() -> int:
    samples = Path(__file__).parent / "scripts"
    samples.mkdir(parents=True, exist_ok=True)
    verilog = samples / "sample.v"
    verilog.write_text(VERILOG_SAMPLE, encoding="utf-8")

    flow = SampleFlow()
    try:
        await flow.client.__aenter__()
        await flow.step("health", flow.get("/health"))
        await flow.post(STEP["register"], json={
            "email": "sample@asic.dev", "password": "Sample-Pass-123",
        })
        r = await flow.client.post(STEP["register"], json={
            "email": "sample@asic.dev", "password": "Sample-Pass-123",
        })
        body = r.json()
        flow.token = body["access_token"]
        await flow.post(STEP["login"], json={
            "email": "sample@asic.dev", "password": "Sample-Pass-123",
        })
        project_id = (await flow.post(STEP["create_project"], json={
            "name": "Sample Flow", "description": "Demo project",
        }).json())["id"]
        flow.project_id = project_id
        module_id = (await flow.post(
            STEP["create_module"](project_id), json={"name": "counter"}
        )).json()["id"]
        flow.module_id = module_id
        ws_resp = await flow.get(f"/api/v1/projects/{project_id}/workspaces")
        flow.workspace_id = (ws_resp.json()[0]["workspace_id"] if ws_resp.status_code == 200 else "")
        form = {"file": ("sample.v", VERILOG_SAMPLE.encode(), "VERILOG")}
        await flow.post(f"/api/v1/workspaces/{uuid4()}/files", files=form)
        # Locate the uploaded workspace
        widx = (await flow.get(f"/api/v1/projects/{project_id}/workspaces")).json()[0]["workspace_id"]
        flow.workspace_id = widx
        rev_resp = await flow.post(STEP["create_revision"](module_id), json={
            "commit_id": "main", "branch": "main",
        })
        rev_id = rev_resp.json()["id"]
        flow.revision_id = rev_id
        # Publish the HDL revision (creates a deliverable release)
        pub_resp = await flow.post(STEP["publish_revision"](widx, rev_id))
        flow.release_id = pub_resp and rev_id or rev_id
        # Read back the release envelope
        await flow.step("get_release", flow.get(STEP["get_release"](rev_id)))
        # Drive a handoff lifecycle: create → submit → accept
        envelope = {
            "contract_version": 1,
            "deliverable_kind": "RTL_REVISION",
            "deliverable_id": str(UUID(rev_id)),
            "project_id": str(UUID(project_id)),
            "produced_by_stage": "RTL",
            "produced_by_service": "rtl_service",
            "source_revision_id": rev_id,
            "evidence": {
                "policy": {"required_job_types": []},
                "revision": {"workspace_id": widx, "revision_id": rev_id, "sequence": 1},
                "jobs": [], "artifacts": [],
            },
            "bundle": None,
        }
        h = await flow.post(STEP["create_handoff"](project_id), json=envelope)
        hid = h.json()["id"] if h.status_code == 201 else ""
        await flow.step("submit_handoff", flow.post(STEP["submit_handoff"](hid)))
        await flow.step("accept_handoff", flow.post(STEP["accept_handoff"](hid)))
        await flow.step("download_bundle", flow.get(STEP["download_bundle"](rev_id)))
        # Reconcile workspaces (the upload may have landed elsewhere)
        widx = (await flow.get(f"/api/v1/projects/{project_id}/workspaces")).json()[0]["workspace_id"]
        flow.workspace_id = widx
    except Exception as error:
        print(f"\nStep error: {error}")
    finally:
        await flow.close()
        try: verilog.unlink()
        except FileNotFoundError: pass

    return 0 if await flow.logger.done() else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
