from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health")
async def health(request: Request):
    manager = request.app.state.manager
    return {"status": "ok", "online": manager.online_users()}