import os
from dotenv import load_dotenv

load_dotenv()

HOST = str(os.getenv("HOST", "0.0.0.0"))
PORT = int(os.getenv("PORT", "8000"))
LOG_LEVEL = str(os.getenv("LOG_LEVEL", "INFO"))
SEND_TIMEOUT = float(os.getenv("SEND_TIMEOUT", "5"))
IDLE_TIMEOUT = float(os.getenv("IDLE_TIMEOUT", "60"))