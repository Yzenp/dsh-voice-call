from __future__ import annotations
import asyncio
import html as _html
import re
import time
from typing import Any, Optional
from urllib.parse import parse_qs, quote, urlparse
import config
_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
WEB_SEARCH_SNIPPET_CHARS = 200

def _strip_tags(markup: str) -> str:
    markup = re.sub('(?is)<(script|style|noscript)[^>]*>.*?</\\1>', ' ', markup or '')
    text = re.sub('<[^>]+>', ' ', markup)
    return re.sub('\\s+', ' ', _html.unescape(text)).strip()
_ENGINE_CLIENT: Any = None

def _engine_client() -> Any:
    global _ENGINE_CLIENT
    import httpx
    if _ENGINE_CLIENT is None or getattr(_ENGINE_CLIENT, 'is_closed', False):
        _ENGINE_CLIENT = httpx.Client(proxy=getattr(config, 'WEBSEARCH_PROXY', '') or None, follow_redirects=True, headers={'User-Agent': _UA})
    return _ENGINE_CLIENT

def _http_get(url: str, timeout: float) -> 'tuple[int, str]':
    r = _engine_client().get(url, timeout=timeout)
    return (r.status_code, r.text)

def _unwrap_ddg(href: str) -> str:
    if 'uddg=' in href:
        q = parse_qs(href.split('?', 1)[1] if '?' in href else '')
        if q.get('uddg'):
            return q['uddg'][0]
    if href.startswith('//'):
        return 'https:' + href
    return href

def parse_bing_results(page_html: str, top: int) -> list[dict]:
    out: list[dict] = []
    for m in re.finditer('<li class="b_algo[^"]*".*?</li>', page_html, re.S):
        block = m.group(0)
        a = re.search('<h2[^>]*>\\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not a:
            continue
        url, title = (_unwrap_bing(_strip_tags(a.group(1)) or a.group(1)), _strip_tags(a.group(2)))
        snip_m = re.search('<p[^>]*>(.*?)</p>', block, re.S)
        snippet = _strip_tags(snip_m.group(1)) if snip_m else ''
        if title and url.startswith('http'):
            out.append(_with_date({'title': title[:80], 'url': url, 'snippet': snippet[:WEB_SEARCH_SNIPPET_CHARS]}))
        if len(out) >= top:
            break
    return out

def parse_ddg_results(page_html: str, top: int) -> list[dict]:
    out: list[dict] = []
    for m in re.finditer('<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</(?:a|td|div)>', page_html, re.S):
        raw_href, title, snip = (m.group(1), _strip_tags(m.group(2)), _strip_tags(m.group(3)))
        url = _unwrap_ddg(raw_href)
        if 'duckduckgo.com/y.js' in url or 'ad_domain=' in raw_href or (not url.startswith('http')):
            continue
        if title:
            out.append(_with_date({'title': title[:80], 'url': url, 'snippet': snip[:WEB_SEARCH_SNIPPET_CHARS]}))
        if len(out) >= top:
            break
    return out
_RECENCY_WORDS = ('今天', '今日', '最新', '最近', '近期', '现在', '刚刚', '昨天', '本周', '本月', '实时', '今晚', '目前', 'new', 'latest', 'today')
_FILLER_WORDS = ('有什么', '有哪些', '帮我', '麻烦', '请问', '一下')

def rewrite_time_query(query: str) -> 'tuple[str, bool]':
    q = (query or '').strip()
    if not q:
        return (q, False)
    if '年' in q and '月' in q or re.search('20\\d{2}', q):
        return (q, False)
    if not any((w in q.lower() for w in _RECENCY_WORDS)):
        return (q, False)
    out = q
    for w in (*_RECENCY_WORDS, *_FILLER_WORDS):
        out = out.replace(w, ' ')
    out = re.sub('\\s+', ' ', out).strip()
    out = out.strip('的了吗呢吧啊 ').strip()
    if len(out) < 2:
        return (q, True)
    return (out, True)

def _unwrap_bing(url: str) -> str:
    if 'bing.com/ck/' not in url:
        return url
    m = re.search('[?&]u=a1([A-Za-z0-9_\\-]+)', url)
    if not m:
        return url
    import base64
    padded = m.group(1) + '=' * (-len(m.group(1)) % 4)
    try:
        return base64.urlsafe_b64decode(padded).decode('utf-8', 'replace')
    except Exception:
        return url

def deepseek_search_backend(query: str, timeout: float, top: int) -> 'tuple[int, list[dict], str]':
    import json as _json
    import os
    import httpx
    key = os.environ.get('DEEPSEEK_API_KEY', '')
    if not key:
        return (0, [], '（DEEPSEEK_API_KEY 未注入，deepseek 后端不可用）')
    body = {'model': config.WEBSEARCH_DEEPSEEK_MODEL, 'max_tokens': config.WEBSEARCH_DEEPSEEK_MAX_TOKENS, 'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': f'Perform a web search for the query: {query}'}]}], 'tools': [{'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': config.WEBSEARCH_DEEPSEEK_MAX_USES}]}
    with httpx.Client(timeout=timeout) as c:
        r = c.post(f"{config.WEBSEARCH_DEEPSEEK_BASE_URL.rstrip('/')}/messages", headers={'x-api-key': key, 'authorization': f'Bearer {key}', 'anthropic-version': '2023-06-01', 'content-type': 'application/json', 'accept': 'application/json'}, content=_json.dumps(body))
    if r.status_code != 200:
        return (r.status_code, [], r.text[:120])
    d = r.json()
    blocks = d.get('content') or []
    cites: dict = {}
    for b in blocks:
        if b.get('type') == 'text':
            for ct in b.get('citations') or []:
                u = ct.get('url') or ''
                if u and ct.get('cited_text') and (u not in cites):
                    cites[u] = ct['cited_text']
    hits: list[dict] = []
    seen: set = set()
    for b in blocks:
        if b.get('type') != 'web_search_tool_result':
            continue
        for it in b.get('content') or []:
            if it.get('type') != 'web_search_result':
                continue
            u = it.get('url') or ''
            if not u or u in seen:
                continue
            seen.add(u)
            h = {'title': (it.get('title') or u)[:80], 'url': u}
            snip = cites.get(u)
            if snip:
                h['snippet'] = snip[:WEB_SEARCH_SNIPPET_CHARS]
            age = it.get('page_age')
            if age:
                h['date'] = str(age)
            hits.append(h)
            if len(hits) >= max(top, 8):
                break
    model_text = ''
    for b in blocks:
        if b.get('type') == 'text' and (b.get('text') or '').strip():
            model_text = b['text'].strip()
            break
    return (200, hits, model_text)
_REL_HOURS_RE = re.compile('(\\d+)\\s*(?:分钟|小?[时時])\\s*之?前')
_REL_DAYS_RE = re.compile('(\\d+)\\s*天\\s*之?前')
_ABS_DATE_RE = re.compile('(20\\d{2})[-/年](\\d{1,2})[-/月](\\d{1,2})日?')

def extract_date_hint(text: str) -> 'tuple[str, Optional[bool]]':
    t = text or ''
    m = _REL_HOURS_RE.search(t)
    if m:
        n = int(m.group(1))
        unit_hours = n / 60 if '分钟' in m.group(0) else n
        return (m.group(0), unit_hours <= 24)
    m = _REL_DAYS_RE.search(t)
    if m:
        n = int(m.group(1))
        return (m.group(0), n == 0)
    if '刚刚' in t or '刚才' in t:
        return ('刚刚', True)
    if '昨天' in t:
        return ('昨天', False)
    if '今天' in t:
        return ('今天', True)
    m = _ABS_DATE_RE.search(t)
    if m:
        import datetime
        try:
            d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return (d.isoformat(), d == datetime.date.today())
        except ValueError:
            pass
    return ('', None)

def _with_date(h: dict) -> dict:
    label, is_today = extract_date_hint(f"{h.get('title', '')} {h.get('snippet', '')}")
    if label:
        h['date'] = label
    if is_today is not None:
        h['today'] = is_today
    return h

def _filter_rank_hits(query: str, hits: list[dict], top: int, recency_boost: bool=False) -> 'tuple[list[dict], int]':
    terms: list[str] = []
    for t in re.split('[\\s,，。；;、]+', (query or '').lower()):
        if len(t) < 2:
            continue
        if len(t) >= 4 and re.search('[\\u4e00-\\u9fff]', t):
            terms.extend((t[i:i + 2] for i in range(len(t) - 1)))
        else:
            terms.append(t)
    terms = list(dict.fromkeys(terms))
    cn_domains = tuple(getattr(config, 'WEBSEARCH_CN_TECH_DOMAINS', ()) or ())
    out = []
    for h in hits:
        snip = (h.get('snippet') or '').strip()
        url = h.get('url') or ''
        if len(snip) < 8:
            continue
        if any((d in url for d in ('bing.com/', 'duckduckgo.com/', 'go.microsoft.com'))):
            continue
        text = f"{h.get('title', '')} {snip}".lower()
        score = sum((1 for t in terms if t in text))
        if recency_boost and cn_domains and any((d in url for d in cn_domains)):
            score += 2
        out.append((score, h))
    out.sort(key=lambda x: -x[0])
    kept = [h for _s, h in out[:top]]
    max_score = out[0][0] if out else 0
    return (kept, max_score)

def _is_nav_page(url: str) -> bool:
    try:
        path = urlparse(url or '').path.rstrip('/')
        return len([s for s in path.split('/') if s]) <= 1
    except Exception:
        return False

def filter_nav_pages(hits: list[dict], min_keep: int=3) -> list[dict]:
    kept = [h for h in hits if not _is_nav_page(h.get('url', ''))]
    return kept if len(kept) >= min_keep else hits

def web_search_tool(query: str, top: Optional[int]=None) -> str:
    if not getattr(config, 'WEBSEARCH_ENABLED', False):
        return '网络搜索当前未开启（可在设置页打开，下次通话生效）。'
    q = (query or '').strip()
    if not q:
        return '用法：web_search(query, top?)——query 为搜索关键词。'
    try:
        top = max(1, min(int(top or 5), 8))
    except (TypeError, ValueError):
        top = 5
    q_search, recency = rewrite_time_query(q)
    errors: list[str] = []
    reached_ok = False
    best: 'tuple[int, list[dict], str] | None' = None
    deadline = time.monotonic() + max(1.0, getattr(config, 'WEBSEARCH_TOTAL_TIMEOUT', 4.0))
    ds_summary = ''
    t_all0 = time.monotonic()
    tried: list[dict] = []
    outcome = 'no-backend'
    for backend in [b.strip() for b in getattr(config, 'WEBSEARCH_BACKENDS', ('bing', 'ddg')) if b.strip()]:
        remaining = deadline - time.monotonic()
        if remaining < 0.5:
            errors.append('总超时预算耗尽，跳过剩余后端')
            break
        t_b0 = time.monotonic()
        rec = {'backend': backend}
        tried.append(rec)
        try:
            if backend == 'deepseek':
                code, hits, ds_summary = deepseek_search_backend(q_search or q, min(config.WEBSEARCH_DEEPSEEK_TIMEOUT, remaining), top)
                rec.update(http=code, raw=len(hits))
                if code == 200 and hits:
                    hits = filter_nav_pages(hits)
                    rec.update(kept=len(hits), nav_dropped=rec['raw'] - len(hits))
                    best = (999, hits[:top], backend)
                    break
                errors.append(f'deepseek: http-{code} {ds_summary[:60]}（无结果块/失败，降级）')
                ds_summary = ''
            elif backend == 'bing':
                fresh = '&freshness=day' if recency else ''
                code, page = _http_get(f'https://www.bing.com/search?q={quote(q_search)}&setlang=zh-hans&count=10{fresh}', min(config.WEBSEARCH_TIMEOUT, remaining))
                hits = parse_bing_results(page, top) if code == 200 else []
            elif backend == 'ddg':
                fresh = '&df=d' if recency else ''
                code, page = _http_get(f'https://html.duckduckgo.com/html/?q={quote(q_search)}{fresh}', min(config.WEBSEARCH_TIMEOUT, remaining))
                hits = parse_ddg_results(page, top) if code == 200 else []
            else:
                errors.append(f'{backend}: 未知后端')
                continue
            if code == 200:
                reached_ok = True
            if hits:
                rec.update(raw=len(hits))
                hits = filter_nav_pages(hits)
                rec.update(kept_after_nav=len(hits), nav_dropped=rec['raw'] - len(hits))
                hits, max_score = _filter_rank_hits(q_search or q, hits, top, recency_boost=recency)
                rec.update(kept=len(hits), score=max_score)
                if hits and (best is None or max_score > best[0]):
                    best = (max_score, hits, backend)
                if hits and max_score >= 2:
                    break
                errors.append(f'{backend}: 最高相关分仅 {max_score}（低相关，降级找更好的）')
            else:
                errors.append(f'{backend}: http-{code} 解析 0 条')
        except Exception as e:
            errors.append(f'{backend}: {type(e).__name__} {str(e)[:60]}')
            rec.update(err=f'{type(e).__name__} {str(e)[:60]}')
        finally:
            rec['dur_ms'] = round((time.monotonic() - t_b0) * 1000)

    def _emit(outcome: str, backend: str='', count: int=0) -> None:
        try:
            import json
            from loguru import logger
            logger.info('[websearch] ' + json.dumps({'event': 'web_search', 'query': q[:60], 'outcome': outcome, 'backend': backend, 'count': count, 'total_ms': round((time.monotonic() - t_all0) * 1000), 'tried': tried}, ensure_ascii=False))
        except Exception:
            pass
    if best is not None and best[0] >= 1:
        max_score, hits, backend = best
        any_today = any((bool(h.get('today')) for h in hits))

        def _line(h: dict) -> str:
            d = h.get('date')
            tag = f'【{d}】' if d else '【时间不明】'
            snip = (h.get('snippet') or '').strip()
            snip_line = f'\n  {snip}' if snip else ''
            return f"- {h['title']} {tag}{snip_line}\n  来源: {h['url']}"
        preamble = ''
        if recency and (not any_today) and (backend != 'deepseek'):
            preamble = f'注意：没找到严格「今天」的结果，以下是最新的几条（附日期，念给用户时请带上日期，不要说成今天的新闻）。\n'
        out = f'{preamble}搜索「{q}」共 {len(hits)} 条（{backend}）：\n' + '\n'.join((_line(h) for h in hits))
        if backend == 'deepseek' and ds_summary:
            limit = getattr(config, 'WEBSEARCH_DEEPSEEK_SUMMARY_CHARS', 1200)
            out += f'\n\nDeepSeek 搜索综述（搜索模型整理，日期以其表述为准；引用时优先报上面来源条目）：\n{ds_summary[:limit]}' + ('…（超长截断）' if len(ds_summary) > limit else '')
        _emit('adopted', backend, len(hits))
        return out
    if reached_ok:
        _emit('no-result')
        return f"搜索「{q}」没有找到相关结果（已试后端均无相关命中：{'；'.join(errors)}）。请如实告诉用户没搜到，不要编造结果；可以建议换关键词，或说明这类信息可能需要用户自己上网确认。"
    _emit('no-backend')
    return f"搜索「{q}」失败（后端不可用：{'；'.join(errors)}）。请用已有知识回答，并向用户说明信息可能不是最新的。"

def web_fetch_tool(url: str) -> str:
    if not getattr(config, 'WEBSEARCH_ENABLED', False):
        return '网页抓取当前未开启（可在设置页打开，下次通话生效）。'
    u = (url or '').strip()
    parsed = urlparse(u)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return f'URL 不合法（只支持 http/https）：{u[:80]}'
    try:
        code, page = _http_get(u, config.WEBSEARCH_TIMEOUT)
    except Exception as e:
        return f'抓取失败: {type(e).__name__} {str(e)[:80]}'
    if code != 200:
        return f'抓取失败: HTTP {code}'
    text = _strip_tags(page)
    limit = config.WEB_FETCH_MAX_CHARS
    if len(text) > limit:
        return f'网页正文（{u[:60]}，共 {len(text)} 字，截取前 {limit} 字）：\n{text[:limit]}\n…（超长截断）'
    return f'网页正文（{u[:60]}）：\n{text}'
from pipecat.adapters.schemas.direct_function import tool_options as _pipecat_tool_options
_async_tool = _pipecat_tool_options(cancel_on_interruption=False)

def build_web_tool_schemas() -> list[Any]:
    from pipecat.adapters.schemas.function_schema import FunctionSchema
    return [FunctionSchema(name='web_search', description='联网搜索最新信息（新闻/天气/时事/价格等知识库没有的内容），返回标题+摘要+来源链接', properties={'query': {'type': 'string', 'description': '搜索关键词'}, 'top': {'type': 'integer', 'description': '返回条数（默认 5，最大 8）'}}, required=['query'], handler=_tool_web_search), FunctionSchema(name='web_fetch', description='抓取一个网页的正文文本（配合 web_search 的来源链接深入了解；上限 8000 字）', properties={'url': {'type': 'string', 'description': '完整 http(s) URL'}}, required=['url'], handler=_tool_web_fetch)]

@_async_tool
async def _tool_web_search(params) -> None:
    try:
        result = await asyncio.to_thread(web_search_tool, params.arguments.get('query', ''), params.arguments.get('top'))
        await params.result_callback(result)
    except Exception as e:
        await params.result_callback(f'web_search 失败: {type(e).__name__}: {str(e)[:80]}')

@_async_tool
async def _tool_web_fetch(params) -> None:
    try:
        result = await asyncio.to_thread(web_fetch_tool, params.arguments.get('url', ''))
        await params.result_callback(result)
    except Exception as e:
        await params.result_callback(f'web_fetch 失败: {type(e).__name__}: {str(e)[:80]}')
