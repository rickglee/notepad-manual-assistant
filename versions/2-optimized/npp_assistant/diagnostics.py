import logging
from logging.handlers import RotatingFileHandler
from .config import DATA_DIR

class AppError(Exception):
    pass

def logger():
    log = logging.getLogger('npp_assistant')
    if not log.handlers:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(DATA_DIR/'app.log', maxBytes=500000, backupCount=2, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
    return log
