import re
from loguru import logger
try:
    import config
except ImportError:
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config
GEAR_BASE_CEILING = {'low': ('none', 'low'), 'high': ('low', 'high')}
EFFORT_RANK = {'none': 0, 'low': 1, 'medium': 2, 'high': 3}
_RE_MATH = re.compile('算|计算|合计|总共|一共|多少[个天岁块钱%％]|多几个|少几个|差多少|几倍|百分比|百分之|平均|翻倍|折[扣合]|利率|利息')
_RE_DATE_REASON = re.compile('还剩.{0,6}天|还有.{0,6}天|几天[后前]|过几天|下?周[一二三四五六日天].{0,8}(几|多少|来得及)|来得及吗|赶得上|来得及不|截止.{0,8}(几|什么时候)|提前.{0,6}天')
_RE_CAUSAL = re.compile('如果.{0,30}(那么|会怎样|怎么办)|为什么|是什么原因|导致|怎么回事|原理是|怎么回事')
_RE_COMPARE = re.compile('对比|区别|差异|哪个更|哪个好|还是.{0,12}好|优缺点|利弊|权衡|不如')
_RE_ANALYSIS = re.compile('分析|规划|计划一下|帮我安排|评估|梳理|总结一下|盘[一]下|怎么选|怎么挑|推荐.{0,10}方案')
_RE_SOLVE = re.compile('怎么办|怎么解决|如何处理|怎么处理|有什么办法|帮我[看想]')
_CEILING_RULES = [('math', _RE_MATH), ('date', _RE_DATE_REASON), ('causal', _RE_CAUSAL), ('compare', _RE_COMPARE), ('analysis', _RE_ANALYSIS), ('solve', _RE_SOLVE)]
_RE_CONFIRM = re.compile('^(好的?|好呀|好吧|嗯+|哦+|噢+|行|可以|没问题|对|对对|是的?|不是|不用了?|算了|知道了|明白|懂了|继续|停|先这样|就这样|谢谢|辛苦了)[。！？!?.~\\s]*$')
_RE_DEVICE = re.compile('^(把|帮我把|给我把)?.{0,14}(调到|调成|设置成?|调高|调低|打开|开启|关闭|关掉|暂停|停止|切到|切换|播放|继续播放|静音)|^(打开|关闭|暂停|停止|继续|下一[个首曲]|上一[个首曲]|静音)')
_BASE_RULES = [('confirm', _RE_CONFIRM), ('device', _RE_DEVICE)]

def resolve_gear() -> str:
    g = str(getattr(config, 'ROUTE_GEAR', 'off') or 'off').strip().lower()
    return g if g in ('off', 'none', 'low', 'high') else 'off'

def route(text: str):
    gear = resolve_gear()
    if gear == 'off':
        return (None, 'off')
    if gear == 'none':
        return ('none', 'fixed')
    base, ceiling = GEAR_BASE_CEILING[gear]
    t = (text or '').strip()
    if not t:
        return (ceiling, 'empty→up')
    for name, rule in _CEILING_RULES:
        if rule.search(t):
            return (ceiling, f'ceil:{name}')
    for name, rule in _BASE_RULES:
        if rule.search(t):
            return (base, f'base:{name}')
    return (ceiling, 'fallback-up')

class _RouteState:

    def __init__(self):
        self.current: str | None = None

    def reset(self):
        self.current = None
STATE = _RouteState()

def _settings_frame(extra: dict):
    from pipecat.frames.frames import LLMUpdateSettingsFrame
    from pipecat.services.settings import LLMSettings
    return LLMUpdateSettingsFrame(delta=LLMSettings(extra=extra))

def _make_processors():
    from pipecat.frames.frames import TranscriptionFrame, FunctionCallsStartedFrame
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

    class RouteGearUserProcessor(FrameProcessor):

        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            try:
                if isinstance(frame, TranscriptionFrame):
                    text = (getattr(frame, 'text', '') or '').strip()
                    if text:
                        effort, reason = route(text)
                        if effort is not None:
                            STATE.current = effort
                            logger.info(f'[route] gear={resolve_gear()} text=「{text[:40]}」 → effort={effort} ({reason})')
                            await self.push_frame(_settings_frame({'reasoning_effort': effort}), FrameDirection.DOWNSTREAM)
            except Exception:
                pass
            await self.push_frame(frame, direction)

    class RouteGearToolProcessor(FrameProcessor):

        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            try:
                if isinstance(frame, FunctionCallsStartedFrame):
                    ceiling = None
                    gear = resolve_gear()
                    if gear in GEAR_BASE_CEILING:
                        ceiling = GEAR_BASE_CEILING[gear][1]
                        current = STATE.current
                        if current is not None and EFFORT_RANK.get(current, 3) >= EFFORT_RANK[ceiling]:
                            ceiling = None
                    if ceiling is not None:
                        STATE.current = ceiling
                        logger.info(f'[route] gear={gear} 工具轮钉天花板 → effort={ceiling} (tool-pin)')
                        await self.push_frame(_settings_frame({'reasoning_effort': ceiling}), FrameDirection.UPSTREAM)
            except Exception:
                pass
            await self.push_frame(frame, direction)
    return (RouteGearUserProcessor, RouteGearToolProcessor)
