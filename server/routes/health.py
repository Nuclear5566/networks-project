import time

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health")
async def health(request: Request):
    manager = request.app.state.manager
    # "time" lets clients estimate how far their clock is from the server clock
    return {"status": "ok", "online": manager.online_users(), "time": time.time()}