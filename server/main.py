from . import config
from .app import create_app
from .logging_config import setup_logging

setup_logging(config.LOG_LEVEL)
app = create_app()