import json
import os
from pathlib import Path
from dataclasses import dataclass, asdict
from urllib.parse import urlparse
from .storage import atomic_json
from .credentials import protect_key, restore_key

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'NppManualAssistant'

@dataclass(frozen=True)
class Settings:
    base_url: str = 'https://api.deepseek.com'
    model: str = 'deepseek-flash'
    timeout: int = 60

    def validate(self):
        if not isinstance(self.base_url,str) or not isinstance(self.model,str):
            raise ValueError('服务地址和模型名称必须是文本。')
        parsed = urlparse(self.base_url)
        port=parsed.port  # Access validates malformed ports before a network request.
        if any(c.isspace() for c in self.base_url):
            raise ValueError('服务地址不能包含空白字符。')
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
            raise ValueError('API 地址必须是有效 HTTPS 地址，不能包含账号、查询参数或片段。')
        if not self.model.strip() or type(self.timeout) is not int or not 5 <= self.timeout <= 180:
            raise ValueError('模型名称不能为空；超时应在 5～180 秒。')

    @classmethod
    def load(cls):
        try:
            data = json.loads((DATA_DIR / 'settings.json').read_text('utf-8'))
            if not isinstance(data,dict):
                raise ValueError('配置必须为对象')
            obj = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
            obj.validate()
            return obj
        except (OSError, ValueError, TypeError):
            return cls()

    def load_remembered_key(self):
        try:
            data = json.loads((DATA_DIR / 'settings.json').read_text('utf-8'))
            if isinstance(data,dict) and data.get('base_url') == self.base_url:
                encrypted = data.get('credential_dpapi_v1')
                if encrypted is not None:
                    return restore_key(encrypted,self.base_url)
        except (OSError, ValueError):
            pass
        return ''

    def save(self, *, remember_key=None):
        self.validate()
        data = asdict(self)
        if remember_key is not None:
            data['credential_dpapi_v1'] = protect_key(remember_key,self.base_url)
        atomic_json(DATA_DIR / 'settings.json',data)
