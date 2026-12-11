import json
import os
from pathlib import Path
from dataclasses import dataclass, asdict
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'NppManualAssistant'

@dataclass
class Settings:
    base_url: str = 'https://api.deepseek.com'
    model: str = 'deepseek-flash'
    timeout: int = 60

    def validate(self):
        parsed = urlparse(self.base_url)
        if parsed.scheme != 'https' or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('API 地址必须是有效 HTTPS 地址，不能包含账号、查询参数或片段。')
        if not self.model.strip() or not 5 <= self.timeout <= 180:
            raise ValueError('模型名称不能为空；超时应在 5～180 秒。')

    @classmethod
    def load(cls):
        try:
            data = json.loads((DATA_DIR / 'settings.json').read_text('utf-8'))
            obj = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
            obj.validate()
            return obj
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self):
        self.validate()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        target = DATA_DIR / 'settings.json'
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), 'utf-8')
        temporary.replace(target)
