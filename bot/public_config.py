"""Portable configuration shared with the desktop plugin. Environment wins."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def load_local_config():
    path = Path(os.environ.get('VOICE_CONFIG_FILE', ROOT / 'voice.local.json'))
    if not path.exists():
        return
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict):
        raise ValueError('voice.local.json must be a JSON object')
    for key, value in data.items():
        if not isinstance(key, str) or not key.isupper():
            raise ValueError('Configuration keys must be uppercase environment names')
        os.environ.setdefault(key, json.dumps(value, ensure_ascii=False) if isinstance(value, list) else str(value))

def load_knowledge_dirs():
    raw = os.environ.get('KNOWLEDGE_DIRS')
    dirs = json.loads(raw) if raw is not None else [os.environ.get(f'KNOWLEDGE_DIR_{i}', '') for i in range(1,4)]
    if not isinstance(dirs, list) or any(not isinstance(p, str) for p in dirs):
        raise ValueError('KNOWLEDGE_DIRS must be a JSON array of directory paths')
    result=[]
    for value in dirs:
        if not value.strip():continue
        p=Path(os.path.expandvars(value)).expanduser()
        if not p.is_absolute():p=ROOT/p
        p=p.resolve()
        if not p.is_dir():raise ValueError(f'Knowledge directory does not exist: {p}')
        if str(p) not in result:result.append(str(p))
    names=[os.path.normcase(Path(p).name) for p in result]
    if len(set(names))!=len(names):
        raise ValueError('Knowledge root folder names must be unique; rename one folder to disambiguate paths')
    return result
