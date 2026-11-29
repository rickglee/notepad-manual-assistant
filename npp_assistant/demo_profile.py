"""Explicitly exported API settings carried alongside the executable."""
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import sys

from .config import ROOT, Settings
from .credentials import normalize_key
from .storage import atomic_json

PROFILE_NAME = 'NotepadManualAssistant.demo.json'
MAX_PROFILE_BYTES = 32 * 1024


def profile_path():
    folder = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else ROOT
    return folder / PROFILE_NAME


@dataclass(frozen=True)
class DemoProfile:
    settings: Settings
    api_key: str = field(repr=False)

    def __post_init__(self):
        self.settings.validate()
        key = self.api_key
        if not isinstance(key, str) or not key or len(key) > 4096:
            raise ValueError('请填写有效的 API Key。')
        if any(not 33 <= ord(char) <= 126 for char in key):
            raise ValueError('API Key 含有空格或无效字符。')

    def export(self, path):
        record = {'schema': 1, 'settings': asdict(self.settings), 'api_key': self.api_key}
        if len(json.dumps(record, ensure_ascii=False, indent=2).encode('utf-8')) > MAX_PROFILE_BYTES:
            raise ValueError('演示配置过长。')
        atomic_json(path, record)

    @classmethod
    def load(cls, path):
        try:
            with Path(path).open('rb') as stream:
                raw = stream.read(MAX_PROFILE_BYTES + 1)
            if len(raw) > MAX_PROFILE_BYTES:
                raise ValueError('Profile exceeds size limit')
            data = json.loads(raw.decode('utf-8'))
            if type(data['schema']) is not int or data['schema'] != 1:
                raise ValueError('Unsupported profile schema')
            if not isinstance(data['api_key'], str):
                raise ValueError('Invalid key type')
            values = data['settings']
            if not isinstance(values, dict) or values.keys() != Settings.__dataclass_fields__.keys():
                raise ValueError('Missing API settings')
            return cls(Settings(**values), normalize_key(data['api_key']))
        except FileNotFoundError:
            return None
        except (KeyError, ValueError, TypeError, OSError, RecursionError):
            raise ValueError('演示配置无法读取。请重新导出，或移走配置文件后重新启动。') from None
