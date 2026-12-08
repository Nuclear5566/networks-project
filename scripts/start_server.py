import uvicorn

from scripts.get_local_ip import get_lan_ip
from server import config

if __name__ == "__main__":
    ip = get_lan_ip()
    print("=" * 50)
    print(f" Phones open:   http://{ip}:{config.PORT}")
    print(f" Dashboard:     http://{ip}:{config.PORT}/dashboard")
    print("=" * 50)
    uvicorn.run(
        "server.main:app",
        host=config.HOST,
        port=config.PORT,
        ws_ping_interval=config.WS_PING_INTERVAL,
        ws_ping_timeout=config.WS_PING_TIMEOUT,
        log_level=config.LOG_LEVEL.lower(),
    )