import logging
import json
import re
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from .config import DATA_DIR

class AppError(Exception):
    def __init__(self,message,*,code='application_error'):
        super().__init__(message)
        self.code=code

REQUEST_ID=ContextVar('request_id',default='')
EVENT_FIELDS={'operation','outcome','error_code','error_type','elapsed_ms','sources','generation_calls','status','attempt'}

def log_event(event,**fields):
    if not re.fullmatch(r'[a-z_.]+',event) or fields.keys()-EVENT_FIELDS:
        raise ValueError('诊断只允许白名单字段')
    record=json.dumps({'event':event,'request_id':REQUEST_ID.get(),**fields},ensure_ascii=True,allow_nan=False)
    try:
        logger().info(record)
    except OSError:
        pass  # An unavailable log directory must not turn a good answer into failure.

@contextmanager
def operation(name):
    token=REQUEST_ID.set(REQUEST_ID.get() or uuid.uuid4().hex[:12])
    started=time.perf_counter()
    log_event('operation.started',operation=name)
    try:
        yield REQUEST_ID.get()
    except Exception as exc:
        log_event('operation.failed',operation=name,error_code=getattr(exc,'code','internal_error'),
                  elapsed_ms=round((time.perf_counter()-started)*1000))
        raise
    finally:
        REQUEST_ID.reset(token)

def logger():
    log = logging.getLogger('npp_assistant')
    if not log.handlers:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(DATA_DIR/'app.log', maxBytes=500000, backupCount=2, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
    return log
