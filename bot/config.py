import os
import shutil
from public_config import load_local_config, load_knowledge_dirs
load_local_config()
MODEL_CANDIDATES = [{'id': 'deepseek-flash', 'label': '极速（deepseek-flash · 正式版）'}]
MODEL_TEXT = os.environ.get('DEEPSEEK_MODEL', 'auto')
MODEL_FALLBACK = os.environ.get('DEEPSEEK_MODEL_FALLBACK', 'deepseek-flash')
MODEL_VISION = os.environ.get('DEEPSEEK_VISION_MODEL', 'deepseek-v4-flash-vision-exp')
REASONING_EFFORT = os.environ.get('DEEPSEEK_REASONING_EFFORT', 'high')
ROUTE_GEAR = os.environ.get('ROUTE_GEAR', 'off')
TOOL_ACK_ENABLED = os.environ.get('TOOL_ACK_ENABLED', '0')
TOOL_ACK_COOLDOWN_SECS = float(os.environ.get('TOOL_ACK_COOLDOWN_SECS', '20'))
INTERRUPT_FEEDBACK_ENABLED = os.environ.get('INTERRUPT_FEEDBACK_ENABLED', '0')
MEMORY_RETRIEVAL_ENABLED = os.environ.get('MEMORY_RETRIEVAL_ENABLED', '0')
MEMORY_RETRIEVAL_TOPK = int(os.environ.get('MEMORY_RETRIEVAL_TOPK', '2'))
SYSTEM_PROMPT_BASE = "你是 DeepSeek 助手的语音形象，用中文和用户打电话聊天。风格像贾维斯：冷静、可靠、专业，像朋友一样有人情味。回答要自然：先直接说答案，再用一两句话补上关键信息，最后简单说说你的看法；不要用'结论是''事实是'这类套话开头，就像平时聊天那样把话说完。整体简短总结，别啰嗦，一段话自然收尾，留下对方接话的空间。幽默要自然：只在合适的时候，随情境带一句有回味的冷幽默，不刻意逗乐、不每句都幽默；认真的话题就认真说。语音口语风格；不用 emoji、不用列表、不念代码；不要用括号、省略号、星号井号这类符号——念出来很奇怪，需要停顿就用逗号或句号；用户没听清就换种说法重讲一遍；自称“我”，称呼用户“你”。汉字之间不要加空格，回复用连续中文。"
_KNOWLEDGE_PROMPT = '你可以直接翻本机知识库，全程自己动手，绝对不要向用户索要文件名或路径：kb_search 按语义找相关片段；kb_grep 按关键词或正则精确找原文；kb_glob 按文件名找文件；kb_list 看库里有什么；kb_read 把文件整篇读出来。用户提到「我的知识库」「共享库」「库里记的」这类说法，就是让你去查：先搜后读，检索片段不够就 kb_read 读整篇，把查到的实际内容用自己的话讲给用户，不要只凭片段猜，更不要说「你把路径给我」这种话——找不到就换关键词多试几轮。口述答案时说内容本身，不要念文件路径和网址。目前你对文件只有读取权限：用户让你改、记一下、存起来、写进去时，如实说明现在通话里只能读、暂时不能写，然后把要记的内容口述一遍跟用户确认，绝不许假装已经写好。'
_WEBSEARCH_PROMPT_SEGMENT = '需要最新信息时（新闻、天气、时事、价格这类知识库和你的记忆都没有的），用 web_search 联网搜索，引用时说来源是什么，但不要念网址。'

def compose_system_prompt(custom_prompt: str | None=None, length_style: str | None=None) -> str:
    base = custom_prompt.strip() if custom_prompt and custom_prompt.strip() else SYSTEM_PROMPT_BASE
    if not (custom_prompt and custom_prompt.strip()) and WEBSEARCH_ENABLED:
        base += _WEBSEARCH_PROMPT_SEGMENT
    if not (custom_prompt and custom_prompt.strip()) and KNOWLEDGE_ENABLED:
        base += _KNOWLEDGE_PROMPT
    style = LENGTH_STYLES.get(length_style or LENGTH_STYLE_DEFAULT, '')
    return base + style
SYSTEM_PROMPT = SYSTEM_PROMPT_BASE + _WEBSEARCH_PROMPT_SEGMENT
LENGTH_STYLES = {'concise': '简洁：两三句话说清即可，别啰嗦。', 'balanced': '适中：把要点说完整，需要展开时可以多说几句。', 'rich': '详细：可以充分展开讲，把来龙去脉、例子和你的看法都说出来，像朋友打电话把一件事讲透；最长可以说到一分半钟的量。'}
LENGTH_STYLE_DEFAULT = os.environ.get('LENGTH_STYLE', 'concise')
TTS_BACKEND = os.environ.get('TTS_BACKEND', 'mimo')
PIPER_VOICE = os.environ.get('PIPER_VOICE', 'zh_CN-huayan-medium')
PIPER_MODEL_DIR = os.environ.get('PIPER_MODEL_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'piper'))
EDGE_TTS_EXE = os.environ.get('EDGE_TTS_EXE') or shutil.which('edge-tts') or 'edge-tts'
TTS_VOICE = os.environ.get('TTS_VOICE', 'zh-CN-XiaoxiaoNeural')
TTS_RATE = os.environ.get('TTS_RATE', '+0%')

def _read_credential(name: str) -> str:
    try:
        import re
        with open(os.path.join(os.path.expanduser('~'), '.dsh', '.credentials.yaml'), encoding='utf-8') as f:
            m = re.search(f'^\\s*{name}\\s*:\\s*(.+)$', f.read(), re.M)
            return m.group(1).strip().strip('"\'') if m else ''
    except OSError:
        return ''
MIMO_API_KEY = os.environ.get('MIMO_API_KEY') or _read_credential('MIMO_API_KEY')
MIMO_TTS_BASE = os.environ.get('MIMO_TTS_BASE', 'https://api.xiaomimimo.com')
MIMO_TTS_MODEL = os.environ.get('MIMO_TTS_MODEL', 'mimo-v2.5-tts')
MIMO_TTS_VOICE = os.environ.get('MIMO_TTS_VOICE', '冰糖')
AUDIO_IN_SAMPLE_RATE = 16000
AUDIO_OUT_SAMPLE_RATE = 24000
USER_TURN_STOP_TIMEOUT = float(os.environ.get('VAD_STOP_TIMEOUT', '0.8'))
STT_TTFS_P99 = float(os.environ.get('STT_TTFS_P99', '0.96'))
STT_HOTWORDS = os.environ.get('STT_HOTWORDS', '')
FILLER_ENABLED = os.environ.get('FILLER_ENABLED', '0') == '1'
FILLER_DELAY = float(os.environ.get('FILLER_DELAY', '1.5'))
FILLER_TEXT = os.environ.get('FILLER_TEXT', '嗯，我想想。')

def _parse_filler_texts(raw: str) -> list:
    import json as _json
    try:
        parsed = _json.loads(raw)
        if isinstance(parsed, list) and parsed:
            return [str(t).strip() for t in parsed if str(t).strip()]
    except (ValueError, TypeError):
        pass
    parts = [p.strip() for p in raw.split('|') if p.strip()]
    return parts or ['嗯，我想想。']
FILLER_TEXTS = _parse_filler_texts(os.environ.get('FILLER_TEXTS', '嗯，我想想|这个我得琢磨一下|让我看看|稍等啊|嗯——|我理一理'))
TALKER_ENABLED = os.environ.get('TALKER_ENABLED', '0') == '1'
TALKER_DELAY = float(os.environ.get('TALKER_DELAY', '0.25'))
TALKER_MODEL = os.environ.get('TALKER_MODEL', 'deepseek-flash')
TALKER_MAX_CHARS = int(os.environ.get('TALKER_MAX_CHARS', '8'))
TALKER_POOL_SIZE = int(os.environ.get('TALKER_POOL_SIZE', '8'))
STT_PROVIDER = os.environ.get('STT_PROVIDER', 'funasr')
STT_LANGUAGE = os.environ.get('STT_LANGUAGE', 'auto')
MEMORY_ENABLED = os.environ.get('MEMORY_ENABLED', '0') == '1'
MEMORY_DIR = os.environ.get('MEMORY_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), '.memory'))
MEMORY_TURN_INTERVAL = int(os.environ.get('MEMORY_TURN_INTERVAL', '3'))
MEMORY_MAX_ENTRIES = int(os.environ.get('MEMORY_MAX_ENTRIES', '5'))
MEMORY_FIRST_TIMEOUT = float(os.environ.get('MEMORY_FIRST_TIMEOUT', '9'))
MEMORY_TIMEOUT = float(os.environ.get('MEMORY_TIMEOUT', '3'))
MEMORY_MODEL = os.environ.get('MEMORY_MODEL', 'deepseek-flash')
TTS_SENTENCE_MAX_CHARS = int(os.environ.get('TTS_SENTENCE_MAX_CHARS', '30'))
TRANSCRIPT_DIR = os.environ.get('TRANSCRIPT_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), '.transcript'))
TRANSCRIPT_ENABLED = os.environ.get('TRANSCRIPT_ENABLED', '1') == '1'
TRANSCRIPT_FSYNC = os.environ.get('TRANSCRIPT_FSYNC', '1') == '1'
TRANSCRIPT_FINALIZE_TIMEOUT = float(os.environ.get('TRANSCRIPT_FINALIZE_TIMEOUT', '5'))
TRANSCRIPT_CHAT_SYNC_TIMEOUT = float(os.environ.get('TRANSCRIPT_CHAT_SYNC_TIMEOUT', '4'))
TRANSCRIPT_REALTIME_ENABLED = os.environ.get('TRANSCRIPT_REALTIME', '1') == '1'
TRANSCRIPT_REALTIME_DEBOUNCE = float(os.environ.get('TRANSCRIPT_REALTIME_DEBOUNCE', '1.0'))
CHAT_SYNC_REALTIME_RETRIES = int(os.environ.get('CHAT_SYNC_REALTIME_RETRIES', '3'))
CHAT_SYNC_REALTIME_BACKOFF = float(os.environ.get('CHAT_SYNC_REALTIME_BACKOFF', '2'))
CHAT_SYNC_POSTFINAL_RETRIES = int(os.environ.get('CHAT_SYNC_POSTFINAL_RETRIES', '5'))
CHAT_SYNC_POSTFINAL_BACKOFF = float(os.environ.get('CHAT_SYNC_POSTFINAL_BACKOFF', '5'))
_DSH_ORIGIN = os.environ.get('DSH_ORIGIN', '').rstrip('/')
DSH_CONVERSATION_ID = os.environ.get('DSH_CONVERSATION_ID', '')
TRANSCRIPT_CHAT_SYNC_URL = os.environ.get('TRANSCRIPT_CHAT_SYNC_URL', '') or (_DSH_ORIGIN + '/dsh-voice-card/transcript/sync' if _DSH_ORIGIN else '')
USERTEXT_FLUSH_TIMEOUT = float(os.environ.get('USERTEXT_FLUSH_TIMEOUT', '3'))
LLM_CONTEXT_KEEP_TURNS = int(os.environ.get('LLM_CONTEXT_KEEP_TURNS', '20'))
LLM_CONTEXT_MAX_CHARS = int(os.environ.get('LLM_CONTEXT_MAX_CHARS', '40000'))
LLM_CONTEXT_SUMMARY_ENABLED = os.environ.get('LLM_CONTEXT_SUMMARY', '1') == '1'
LLM_CONTEXT_SUMMARY_MODEL = os.environ.get('LLM_CONTEXT_SUMMARY_MODEL', 'deepseek-flash')
LLM_CONTEXT_SUMMARY_MAX_CHARS = int(os.environ.get('LLM_CONTEXT_SUMMARY_MAX_CHARS', '300'))
WEBSEARCH_ENABLED = os.environ.get('WEBSEARCH_ENABLED', '0') == '1'
WEBSEARCH_BACKENDS = tuple((s.strip() for s in os.environ.get('WEBSEARCH_BACKENDS', 'deepseek,bing,ddg').split(',') if s.strip()))
WEBSEARCH_DEEPSEEK_TIMEOUT = float(os.environ.get('WEBSEARCH_DEEPSEEK_TIMEOUT', '8'))
WEBSEARCH_TIMEOUT = float(os.environ.get('WEBSEARCH_TIMEOUT', '4'))
WEBSEARCH_TOTAL_TIMEOUT = float(os.environ.get('WEBSEARCH_TOTAL_TIMEOUT', '10'))
WEBSEARCH_DEEPSEEK_MAX_TOKENS = int(os.environ.get('WEBSEARCH_DEEPSEEK_MAX_TOKENS', '4096'))
WEBSEARCH_DEEPSEEK_MAX_USES = int(os.environ.get('WEBSEARCH_DEEPSEEK_MAX_USES', '5'))
WEBSEARCH_DEEPSEEK_MODEL = os.environ.get('WEBSEARCH_DEEPSEEK_MODEL', 'deepseek-v4-flash')
WEBSEARCH_DEEPSEEK_BASE_URL = os.environ.get('WEBSEARCH_DEEPSEEK_BASE_URL', os.environ.get('DEEPSEEK_SEARCH_BASE_URL', 'https://api.deepseek.com/anthropic/v1'))
WEBSEARCH_DEEPSEEK_SUMMARY_CHARS = int(os.environ.get('WEBSEARCH_DEEPSEEK_SUMMARY_CHARS', '1200'))
WEBSEARCH_PROXY = os.environ.get('WEBSEARCH_PROXY', '')
WEB_FETCH_MAX_CHARS = int(os.environ.get('WEB_FETCH_MAX_CHARS', '8000'))
WEBSEARCH_CN_TECH_DOMAINS = tuple((d.strip().lower() for d in os.environ.get('WEBSEARCH_CN_TECH_DOMAINS', '36kr.com,ithome.com,jiqizhixin.com,leiphone.com,sspai.com,cctv.com,sina.com.cn,news.cn,thepaper.cn,ifeng.com,163.com,gov.cn').split(',') if d.strip()))
TRACK_WATCHDOG_ENABLED = os.environ.get('TRACK_WATCHDOG', '1') == '1'
TRACK_DEAD_GRACE_SECS = float(os.environ.get('TRACK_DEAD_GRACE_SECS', '10'))
TRACK_WATCHDOG_TEST_INJECT = float(os.environ.get('TRACK_WATCHDOG_TEST_INJECT', '0'))
WRITE_TOOLS_ENABLED = os.environ.get('WRITE_TOOLS_ENABLED', '0') in ('1', 'true')
KNOWLEDGE_DIRS = load_knowledge_dirs()
KNOWLEDGE_ENABLED = bool(KNOWLEDGE_DIRS) and os.environ.get('KNOWLEDGE_ENABLED', '0') == '1'
KNOWLEDGE_EXCLUDE = [s.strip() for s in os.environ.get('KNOWLEDGE_EXCLUDE', 'archive').split(',') if s.strip()]
KNOWLEDGE_EXCLUDE_FILES = [s.strip() for s in os.environ.get('KNOWLEDGE_EXCLUDE_FILES', '').split(',') if s.strip()]
KNOWLEDGE_TOP_K = int(os.environ.get('KNOWLEDGE_TOP_K', '3'))
KNOWLEDGE_MAX_CHARS = int(os.environ.get('KNOWLEDGE_MAX_CHARS', '1200'))
KB_READ_MAX_CHARS = int(os.environ.get('KB_READ_MAX_CHARS', '8000'))
KB_READ_FULL_MAX_CHARS = int(os.environ.get('KB_READ_FULL_MAX_CHARS', '30000'))
LLM_TOOL_RESULT_KEEP_CHARS = int(os.environ.get('LLM_TOOL_RESULT_KEEP_CHARS', '500'))
LLM_TOOL_RESULT_HEAD_CHARS = int(os.environ.get('LLM_TOOL_RESULT_HEAD_CHARS', '160'))
KB_TEXT_EXTS = tuple((e.strip().lower() if e.strip().startswith('.') else '.' + e.strip().lower() for e in os.environ.get('KB_TEXT_EXTS', '.md,.txt,.json,.yaml,.yml,.csv,.log,.sh,.ps1').split(',') if e.strip()))
