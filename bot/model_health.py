from __future__ import annotations
import os
import re
from typing import Any
import httpx
API_URL = 'https://api.deepseek.com/v1/chat/completions'
PROBE_TIMEOUT_SECS = 5.0

def read_api_key() -> str:
    key = os.environ.get('DEEPSEEK_API_KEY', '')
    if key:
        return key
    try:
        cred = os.path.join(os.path.expanduser('~'), '.dsh', '.credentials.yaml')
        with open(cred, encoding='utf-8') as f:
            m = re.search('^\\s*DEEPSEEK_API_KEY\\s*:\\s*(.+)$', f.read(), re.M)
            return m.group(1).strip().strip('"\'') if m else ''
    except OSError:
        return ''

def probe(model: str, *, api_key: str | None=None, timeout: float=PROBE_TIMEOUT_SECS) -> tuple[bool, str]:
    key = api_key or read_api_key()
    if not key:
        return (False, 'no-api-key')
    try:
        resp = httpx.post(API_URL, headers={'Authorization': f'Bearer {key}'}, json={'model': model, 'messages': [{'role': 'user', 'content': 'hi'}], 'max_tokens': 1, 'stream': False}, timeout=timeout)
    except httpx.TimeoutException:
        return (False, f'timeout>{timeout}s')
    except Exception as e:
        return (False, f'{type(e).__name__}: {str(e)[:80]}')
    if resp.status_code != 200:
        return (False, f'http-{resp.status_code}: {resp.text[:60]}')
    echoed = (resp.json().get('model') or '').strip()
    if echoed and echoed != model:
        return (True, f'ok (echoed as {echoed})')
    return (True, 'ok')

def resolve_model(*, requested: str | None=None, candidates: list[dict[str, Any]] | None=None, fallback: str | None=None) -> dict[str, Any]:
    import copy
    import time
    import config as _config
    requested = (requested if requested is not None else _config.MODEL_TEXT) or ''
    candidates = candidates if candidates is not None else _config.MODEL_CANDIDATES
    fallback = fallback if fallback is not None else _config.MODEL_FALLBACK
    cached = _RESOLVE_CACHE.get(requested)
    if cached is not None and time.monotonic() - cached[0] < _RESOLVE_TTL:
        return copy.deepcopy(cached[1])
    is_auto = requested in ('', 'auto')
    to_probe: list[str] = [c['id'] for c in candidates] if is_auto else [requested]
    probes: list[dict[str, Any]] = []
    chosen: str | None = None
    for mid in to_probe:
        t0 = time.monotonic()
        ok, note = probe(mid)
        probes.append({'id': mid, 'ok': ok, 'note': note, 'ms': round((time.monotonic() - t0) * 1000)})
        if ok:
            chosen = mid
            break
    fallback_applied = False
    if chosen is None:
        chosen = fallback
        fallback_applied = True
    result = {'model': chosen, 'auto': is_auto, 'fallback_applied': fallback_applied, 'probes': probes}
    _RESOLVE_CACHE[requested] = (time.monotonic(), copy.deepcopy(result))
    return result
_RESOLVE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_RESOLVE_TTL = 300.0
