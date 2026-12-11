import hashlib
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from npp_assistant.knowledge import build_index, fingerprint

def rebuild():
    resources=ROOT/'resources'
    return build_index(resources/'docs',resources/'index.json')

if __name__=='__main__':
    data=rebuild()
    print('Indexed',len(data['chunks']),'chunks')
