import os
from dotenv import load_dotenv

load_dotenv()

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
WS_PING_INTERVAL = float(os.getenv("WS_PING_INTERVAL", "4"))
WS_PING_TIMEOUT = float(os.getenv("WS_PING_TIMEOUT", "4"))
SEND_TIMEOUT = float(os.getenv("SEND_TIMEOUT", "5"))
ENGINE = os.getenv("ENGINE", "mock")   # "mock" or "real"