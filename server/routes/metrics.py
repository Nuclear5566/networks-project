from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

router = APIRouter()
STATIC = Path(__file__).resolve().parent.parent / "static"


@router.get("/metrics")
async def get_metrics(request: Request):
    s = request.app.state
    return s.metrics.snapshot(s.manager.online_users())


@router.get("/dashboard")
async def dashboard():
    return FileResponse(STATIC / "dashboard.html")

@router.get("/testclient")
async def testclient():
    return FileResponse(STATIC / "testclient.html")