from __future__ import annotations
import asyncio
import fnmatch
import math
import os
import re
from collections import Counter
from typing import Any, Optional
try:
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
    _PIPECAT_AVAILABLE = True
except ImportError:
    _PIPECAT_AVAILABLE = False
    FrameDirection = None
    FrameProcessor = object
import config

def _tokenize(text: str) -> list[str]:
    text = re.sub('\\s+', ' ', text or '')
    tokens: list[str] = []
    buf = ''
    run = ''

    def _flush_run() -> None:
        if len(run) >= 2:
            tokens.extend((run[i:i + 2] for i in range(len(run) - 1)))
    for ch in text:
        if '一' <= ch <= '鿿':
            if buf:
                tokens += _ascii_tokens(buf)
                buf = ''
            run += ch
        else:
            _flush_run()
            run = ''
            buf += ch
    _flush_run()
    if buf:
        tokens += _ascii_tokens(buf)
    return [t for t in tokens if len(t) >= 2]

def _ascii_tokens(s: str) -> list[str]:
    return [w.lower() for w in re.findall('[A-Za-z0-9]+', s) if len(w) >= 2]

def _split_chunks(text: str, max_chars: int=600) -> list[str]:
    sections = re.split('\\n(?=#{1,4}\\s)|\\n\\s*\\n', text)
    chunks: list[str] = []
    for sec in sections:
        sec = sec.strip()
        if not sec:
            continue
        while len(sec) > max_chars:
            chunks.append(sec[:max_chars])
            sec = sec[max_chars:]
        if sec:
            chunks.append(sec)
    return chunks

class BaseScorer:
    name = 'abstract'

    def score(self, q: Counter, counters: list[Counter], df: Counter, n_chunks: int) -> list[tuple[float, int]]:
        raise NotImplementedError

class TFIDFScorer(BaseScorer):
    name = 'tfidf'

    def score(self, q: Counter, counters: list[Counter], df: Counter, n_chunks: int) -> list[tuple[float, int]]:
        scores: list[tuple[float, int]] = []
        for idx, cnt in enumerate(counters):
            s = 0.0
            total = sum(cnt.values()) or 1
            for t, tf in q.items():
                if t not in cnt:
                    continue
                idf = math.log(1 + n_chunks / (1 + df.get(t, 0)))
                s += tf / total * idf * cnt[t]
            if s > 0:
                scores.append((s, idx))
        return scores
SCORERS: dict[str, BaseScorer] = {TFIDFScorer.name: TFIDFScorer()}

def _resolve_scorer(scorer) -> BaseScorer:
    if isinstance(scorer, BaseScorer):
        return scorer
    key = scorer or 'tfidf'
    inst = SCORERS.get(key)
    if inst is None:
        raise RuntimeError(f"未知检索 scorer: {key}（可选 {'/'.join(SCORERS)}）")
    return inst

class KnowledgeIndex:

    def __init__(self, roots: list[str], excludes: Optional[list[str]]=None, exclude_files: Optional[list[str]]=None, scorer: Any='tfidf') -> None:
        self._roots = roots
        self._scorer = _resolve_scorer(scorer)
        self._excludes = tuple(excludes if excludes is not None else getattr(config, 'KNOWLEDGE_EXCLUDE', ()) or ())
        self._exclude_files = tuple(exclude_files if exclude_files is not None else getattr(config, 'KNOWLEDGE_EXCLUDE_FILES', ()) or ())
        self._stamp: Optional[tuple] = None
        self._chunks: list[str] = []
        self._chunk_paths: list[str] = []
        self._counters: list[Counter] = []
        self._df: Counter = Counter()
        self._built = False

    def _scan_stamp(self) -> tuple:
        stamp = []
        for root in self._roots:
            for dirpath, dirnames, filenames in os.walk(root):
                if self._excludes:
                    dirnames[:] = [d for d in dirnames if d not in self._excludes]
                for fn in filenames:
                    if not _has_text_ext(fn):
                        continue
                    if self._exclude_files and any((fnmatch.fnmatch(fn, pat) for pat in self._exclude_files)):
                        continue
                    p = os.path.join(dirpath, fn)
                    if not _within(p, root):
                        continue
                    try:
                        stat = os.stat(p)
                        stamp.append((p, stat.st_mtime, stat.st_size))
                    except OSError:
                        continue
        return tuple(stamp)

    def build_if_stale(self) -> bool:
        try:
            stamp = self._scan_stamp()
        except OSError:
            stamp = ()
        if stamp == self._stamp and self._built:
            return bool(self._chunks)
        self._stamp = stamp
        self._chunks, self._chunk_paths, self._counters, self._df = ([], [], [], Counter())
        for path, _mtime, _size in stamp:
            try:
                with open(path, encoding='utf-8', errors='replace') as f:
                    doc = f.read()
            except OSError:
                continue
            title = os.path.splitext(os.path.basename(path))[0]
            for i, chunk in enumerate(_split_chunks(doc)):
                tokens = _tokenize(f'{title}\n{chunk}')
                self._chunks.append(f'[{title}] {chunk}')
                self._chunk_paths.append(path)
                self._counters.append(Counter(tokens))
        for c in self._counters:
            self._df.update({t: 1 for t in c})
        self._built = True
        return bool(self._chunks)

    def search(self, query: str, top_k: int, max_chars: int) -> list[str]:
        results = self.search_with_paths(query, top_k, max_chars)
        return [r['text'] for r in results]

    def search_with_paths(self, query: str, top_k: int, max_chars: int) -> list[dict]:
        if not self.build_if_stale():
            return []
        q = Counter(_tokenize(query))
        if not q:
            return []
        n = len(self._chunks)
        scores = self._scorer.score(q, self._counters, self._df, n)
        if not scores:
            return []
        scores.sort(reverse=True)
        out: list[dict] = []
        used = 0
        for _s, idx in scores[:top_k * 3]:
            c = self._chunks[idx]
            if used + len(c) > max_chars and out:
                break
            path = self._chunk_paths[idx]
            rel = self._rel_path(path)
            out.append({'score': round(_s, 3), 'path': path, 'rel_path': rel, 'text': c})
            used += len(c)
            if len(out) >= top_k or used >= max_chars:
                break
        return out

    def _rel_path(self, path: str) -> str:
        for root in self._roots:
            try:
                if os.path.commonpath([root, path]) == root:
                    rel = os.path.relpath(path, root)
                    root_name = os.path.basename(root.rstrip('\\/'))
                    return f'{root_name}/{rel}'
            except ValueError:
                continue
        return path
_INDEX_SINGLETON: Optional[KnowledgeIndex] = None

def get_index() -> KnowledgeIndex:
    global _INDEX_SINGLETON
    if _INDEX_SINGLETON is None:
        _INDEX_SINGLETON = KnowledgeIndex(list(config.KNOWLEDGE_DIRS))
    return _INDEX_SINGLETON

def build_context_message(query: str) -> Optional[dict[str, Any]]:
    try:
        hits = get_index().search(query, config.KNOWLEDGE_TOP_K, config.KNOWLEDGE_MAX_CHARS)
    except Exception:
        return None
    if not hits:
        return None
    body = '\n\n'.join(hits)
    return {'role': 'system', 'content': '以下是本地知识库里检索到的参考片段（按用户最新问题自动检索，可能不完全相关——无关内容直接忽略；不够回答时可调用 kb_search / kb_read / kb_list / kb_grep / kb_glob 工具继续查阅知识库，不要向用户索要文件路径。回答用自己自然的话说，不要念"根据知识库"）：\n' + body}
KB_READ_MAX_LINES = 1200
KB_LIST_MAX_ENTRIES = 120
KB_GREP_MAX_HITS = 40
KB_GREP_MAX_LINE_CHARS = 200
KB_GREP_FILE_SIZE_LIMIT = 2 * 1024 * 1024
KB_GLOB_MAX_ENTRIES = 120

def _has_text_ext(fn: str) -> bool:
    return fn.lower().endswith(tuple(getattr(config, 'KB_TEXT_EXTS', ('.md', '.txt'))))

def _iter_kb_files(roots: Optional[list[str]]=None):
    for root in roots or config.KNOWLEDGE_DIRS:
        if os.path.isfile(root):
            if _has_text_ext(os.path.basename(root)) and _path_allowed(root):
                yield root
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in config.KNOWLEDGE_EXCLUDE]
            for fn in sorted(filenames):
                if not _has_text_ext(fn):
                    continue
                p = os.path.join(dirpath, fn)
                if not _path_allowed(p):
                    continue
                yield p

def _path_allowed(abs_path: str) -> bool:
    if not any((_within(abs_path, root) for root in config.KNOWLEDGE_DIRS)):
        return False
    segs = os.path.normpath(abs_path).replace('/', '\\').split('\\')
    if any((seg in config.KNOWLEDGE_EXCLUDE for seg in segs)):
        return False
    base = os.path.basename(abs_path)
    if base and any((fnmatch.fnmatch(base, pat) for pat in config.KNOWLEDGE_EXCLUDE_FILES)):
        return False
    return True

def _safe_resolve(rel_path):
    return next((p for p in _resolve_candidates(rel_path) if os.path.isfile(p) and _has_text_ext(p)), None)

def kb_search_tool(query: str, top_k: Optional[int]=None) -> str:
    top_k = max(1, min(int(top_k or config.KNOWLEDGE_TOP_K), 8))
    results = get_index().search_with_paths(query, top_k, config.KNOWLEDGE_MAX_CHARS)
    if not results:
        return f'知识库中没有找到与「{query}」相关的内容。可以换关键词再试，或用 kb_list 查看库里有什么。'
    lines = [f"- {r['rel_path']}（相关度 {r['score']}）\n  {r['text'][:300]}" for r in results]
    return f'检索「{query}」命中 {len(results)} 个片段：\n' + '\n'.join(lines)

def kb_read_tool(path: str, offset: int=0, limit: int=KB_READ_MAX_LINES, full: bool=False) -> str:
    offset = max(0, int(offset or 0))
    limit = max(1, min(int(limit or KB_READ_MAX_LINES), KB_READ_MAX_LINES))
    max_chars = config.KB_READ_FULL_MAX_CHARS if full else config.KB_READ_MAX_CHARS
    resolved = _safe_resolve(path)
    if resolved is None:
        probe = str(path or '').strip()
        base_probe = os.path.basename(probe.replace('/', '\\'))
        stem_probe = os.path.splitext(base_probe)[0]
        for p in _iter_kb_files():
            fn = os.path.basename(p)
            if fn == base_probe or os.path.splitext(fn)[0] in (probe, stem_probe):
                resolved = p
                break
    if resolved is None:
        return f'读不到「{path}」：路径不在知识库范围内（或属于被排除的私人区）。可用 kb_list 查看可读文件。'
    try:
        with open(resolved, encoding='utf-8', errors='replace') as f:
            all_lines = f.readlines()
    except OSError as e:
        return f'读取失败: {e}'
    total = len(all_lines)
    chunk = all_lines[offset:offset + limit]
    body = ''.join(chunk)
    if len(body) > max_chars:
        hint = '（已按整篇上限截断）' if full else '（默认截断保护：确需整篇时用 kb_read(path, offset=N, full=true) 继续）'
        body = body[:max_chars] + f'\n…{hint}'
    more = f'（本文档还有 {total - offset - len(chunk)} 行，必须继续用 kb_read(path, offset={offset + len(chunk)}) 读完再作答，不要只凭已读部分回答）' if offset + len(chunk) < total else '（已到文件末尾）'
    rel = get_index()._rel_path(resolved)
    return f'文件 {rel} 共 {total} 行，本次返回第 {offset + 1}-{offset + len(chunk)} 行{more}：\n{body}'

def kb_list_tool(dir_path=None):
    roots = [p for p in _resolve_candidates(dir_path) if os.path.isdir(p)] if dir_path else list(config.KNOWLEDGE_DIRS)
    entries = []
    for scope in roots:
        for p in _iter_kb_files([scope]):
            base = next((r for r in config.KNOWLEDGE_DIRS if _within(p, r)))
            entries.append(os.path.basename(base) + '/' + os.path.relpath(p, base).replace('\\', '/'))
            if len(entries) >= KB_LIST_MAX_ENTRIES:
                break
        if len(entries) >= KB_LIST_MAX_ENTRIES:
            break
    return '\n'.join(entries) if entries else '该范围内没有可读文件'

def _resolve_grep_scope(path):
    if not path:
        return (list(config.KNOWLEDGE_DIRS), None)
    roots = [p for p in _resolve_candidates(path) if os.path.isdir(p) or (os.path.isfile(p) and _has_text_ext(p))]
    return (roots, None) if roots else (None, '路径不在允许的知识库范围内')

def kb_grep_tool(pattern: str, path: Optional[str]=None, max_hits: Optional[int]=None) -> str:
    pat = (pattern or '').strip()
    if not pat:
        return '用法：kb_grep(pattern, path?, max_hits?)——pattern 是正则表达式（如：安装|配置）。'
    try:
        rx = re.compile(pat)
    except re.error as e:
        return f'正则不合法：{e}。请检查语法（如括号未闭合、无效量词）。'
    try:
        hits_limit = max(1, min(int(max_hits or KB_GREP_MAX_HITS), 200))
    except (TypeError, ValueError):
        hits_limit = KB_GREP_MAX_HITS
    roots, err = _resolve_grep_scope(path)
    if err:
        return err
    lines: list[str] = []
    total = 0
    scanned_files = 0
    for p in _iter_kb_files(roots):
        scanned_files += 1
        try:
            if os.path.getsize(p) > KB_GREP_FILE_SIZE_LIMIT:
                continue
            with open(p, encoding='utf-8', errors='replace') as f:
                for lineno, line in enumerate(f, 1):
                    if rx.search(line):
                        total += 1
                        if len(lines) < hits_limit:
                            rel = get_index()._rel_path(p)
                            lines.append(f'{rel}:{lineno}: {line.strip()[:KB_GREP_MAX_LINE_CHARS]}')
        except OSError:
            continue
    if not lines:
        return f'在 {scanned_files} 个文件中未找到匹配「{pat}」的内容。可换关键词或用 kb_search 语义检索。'
    head = f'grep「{pat}」命中 {total} 行（扫描 {scanned_files} 个文件，返回前 {len(lines)} 行）：\n' + '\n'.join(lines)
    if total > len(lines):
        head += f'\n…（共 {total} 行命中，仅返回前 {len(lines)} 行——请用更精确的 pattern 或 path 参数收窄）'
    return head

def _glob_to_regex(pattern: str) -> 're.Pattern[str]':
    p = pattern.replace('\\', '/').strip().lstrip('/')
    out: list[str] = []
    i = 0
    while i < len(p):
        c = p[i]
        if c == '*':
            if i + 1 < len(p) and p[i + 1] == '*':
                if i + 2 < len(p) and p[i + 2] == '/':
                    out.append('(?:.*/)?')
                    i += 3
                else:
                    out.append('.*')
                    i += 2
            else:
                out.append('[^/]*')
                i += 1
        elif c == '?':
            out.append('[^/]')
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile('(?s)^' + ''.join(out) + '$')

def kb_glob_tool(pattern: str) -> str:
    pat = (pattern or '').strip()
    if not pat:
        return '用法：kb_glob(pattern)——如 **/*预算*（按名找文件）、manuals/**（列子树）。'
    rx = _glob_to_regex(pat)
    hits: list[str] = []
    truncated = False
    for p in _iter_kb_files():
        rel = None
        for root in config.KNOWLEDGE_DIRS:
            try:
                if os.path.commonpath([root, p]) == root:
                    rel = os.path.relpath(p, root).replace('\\', '/')
                    root_name = os.path.basename(root.rstrip('\\/'))
                    break
            except ValueError:
                continue
        if rel is None:
            continue
        if not rx.match(rel):
            continue
        try:
            size_kb = os.path.getsize(p) // 1024
        except OSError:
            size_kb = 0
        hits.append(f'{root_name}/{rel}（{size_kb}KB）')
        if len(hits) >= KB_GLOB_MAX_ENTRIES:
            truncated = True
            break
    if not hits:
        return f'没有文件名匹配「{pat}」。可换模式（如 **/*关键词*），或用 kb_list 列目录、kb_grep 按内容搜。'
    out = f'匹配「{pat}」共 {len(hits)} 个文件：\n' + '\n'.join(hits)
    if truncated:
        out += f'\n…（超过 {KB_GLOB_MAX_ENTRIES} 项截断，请收窄模式）'
    return out

def build_kb_tool_schemas() -> list[Any]:
    from pipecat.adapters.schemas.function_schema import FunctionSchema
    return [FunctionSchema(name='kb_search', description='检索本机知识库：返回最相关片段和所在文件路径', properties={'query': {'type': 'string', 'description': '检索关键词（中文自然词即可）'}, 'top_k': {'type': 'integer', 'description': '返回片段数（默认 3，最大 8）'}}, required=['query'], handler=_tool_kb_search), FunctionSchema(name='kb_read', description='读取知识库里的一个文件（分页），路径来自 kb_search/kb_list 的结果。默认截断保护 8000 字，确需整篇时传 full=true（放宽到 30000 字）', properties={'path': {'type': 'string', 'description': '文件路径（相对路径或文件名）'}, 'offset': {'type': 'integer', 'description': '起始行（0 起）'}, 'limit': {'type': 'integer', 'description': '本次读取行数（默认 1200，库内文件通常一次读完）'}, 'full': {'type': 'boolean', 'description': '要整篇长文时传 true（跳过默认 8000 字截断保护）'}}, required=['path'], handler=_tool_kb_read), FunctionSchema(name='kb_list', description='列出知识库的文件清单（文件名+大小），看库里有什么', properties={'dir': {'type': 'string', 'description': '子目录（可选；不传列全部）'}}, required=[], handler=_tool_kb_list), FunctionSchema(name='kb_grep', description='按正则在知识库全文检索，返回 文件:行号:行内容——精确找串用这个（kb_search 是语义检索，命中不了精确串）', properties={'pattern': {'type': 'string', 'description': '正则表达式（如：安装|配置、产品说明）'}, 'path': {'type': 'string', 'description': '限定检索的子目录或文件（可选；不传搜全库）'}, 'max_hits': {'type': 'integer', 'description': '返回命中行数上限（默认 40，最大 200）'}}, required=['pattern'], handler=_tool_kb_grep), FunctionSchema(name='kb_glob', description='按文件名/路径模式找文件（支持 ** 递归），返回相对路径+大小——只记得文件名不知道路径时用这个', properties={'pattern': {'type': 'string', 'description': '通配模式（如 **/*预算*、manuals/**）'}}, required=['pattern'], handler=_tool_kb_glob)]
from pipecat.adapters.schemas.direct_function import tool_options as _pipecat_tool_options
_async_tool = _pipecat_tool_options(cancel_on_interruption=False)

@_async_tool
async def _tool_kb_search(params) -> None:
    try:
        result = await asyncio.to_thread(kb_search_tool, params.arguments.get('query', ''), params.arguments.get('top_k'))
        await params.result_callback(result)
    except Exception as e:
        await params.result_callback(f'kb_search 失败: {type(e).__name__}: {str(e)[:80]}')

@_async_tool
async def _tool_kb_read(params) -> None:
    try:
        result = await asyncio.to_thread(kb_read_tool, params.arguments.get('path', ''), params.arguments.get('offset', 0), params.arguments.get('limit', KB_READ_MAX_LINES), bool(params.arguments.get('full')))
        await params.result_callback(result)
    except Exception as e:
        await params.result_callback(f'kb_read 失败: {type(e).__name__}: {str(e)[:80]}')

@_async_tool
async def _tool_kb_list(params) -> None:
    try:
        result = await asyncio.to_thread(kb_list_tool, params.arguments.get('dir'))
        await params.result_callback(result)
    except Exception as e:
        await params.result_callback(f'kb_list 失败: {type(e).__name__}: {str(e)[:80]}')

@_async_tool
async def _tool_kb_grep(params) -> None:
    try:
        result = await asyncio.to_thread(kb_grep_tool, params.arguments.get('pattern', ''), params.arguments.get('path'), params.arguments.get('max_hits'))
        await params.result_callback(result)
    except Exception as e:
        await params.result_callback(f'kb_grep 失败: {type(e).__name__}: {str(e)[:80]}')

@_async_tool
async def _tool_kb_glob(params) -> None:
    try:
        result = await asyncio.to_thread(kb_glob_tool, params.arguments.get('pattern', ''))
        await params.result_callback(result)
    except Exception as e:
        await params.result_callback(f'kb_glob 失败: {type(e).__name__}: {str(e)[:80]}')

class KnowledgeRetrievalProcessor(FrameProcessor if _PIPECAT_AVAILABLE else object):

    def __init__(self, **kwargs: Any) -> None:
        if not _PIPECAT_AVAILABLE:
            raise RuntimeError('pipecat 不可用：KnowledgeRetrievalProcessor 只能在 bot 进程内构造')
        super().__init__(**kwargs)
        self._index_ready = False

    async def process_frame(self, frame: Any, direction: Any) -> None:
        await super().process_frame(frame, direction)
        try:
            if type(frame).__name__ == 'TranscriptionFrame':
                text = (getattr(frame, 'text', '') or '').strip()
                if text:
                    await self._maybe_build_index()
                    msg = build_context_message(text)
                    if msg is not None:
                        from pipecat.frames.frames import LLMMessagesAppendFrame
                        await self.push_frame(LLMMessagesAppendFrame(messages=[msg], run_llm=False), FrameDirection.DOWNSTREAM)
        except Exception:
            pass
        await self.push_frame(frame, direction)

    async def _maybe_build_index(self) -> None:
        if self._index_ready:
            return
        self._index_ready = True
        import asyncio
        idx = get_index()
        await asyncio.to_thread(idx.build_if_stale)

def _within(candidate, root):
    try:
        real = os.path.normcase(os.path.realpath(candidate))
        base = os.path.normcase(os.path.realpath(root))
        return os.path.commonpath([base, real]) == base
    except ValueError:
        return False

def _resolve_candidates(value):
    rel = str(value or '').strip().replace('\\', '/')
    if not rel or rel.startswith('/') or ':' in rel:
        return []
    parts = [p for p in rel.split('/') if p not in ('', '.')]
    if not parts or '..' in parts:
        return []
    roots = list(config.KNOWLEDGE_DIRS)
    matching = [r for r in roots if os.path.normcase(os.path.basename(r)) == os.path.normcase(parts[0])]
    if matching:
        roots = matching
        parts = parts[1:]
    result = []
    for root in roots:
        p = os.path.join(root, *parts)
        if _within(p, root) and _path_allowed(p):
            result.append(p)
    return result
