"""Windows-first standalone setup. Never print credentials or edit a DSH profile."""
import argparse
import getpass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
PY = ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
LOCAL = ROOT / 'voice.local.json'

def run(*args, quiet=False):
    result = subprocess.run(args, stdout=subprocess.DEVNULL if quiet else None,
                            stderr=subprocess.DEVNULL if quiet else None)
    if result.returncode:
        raise SystemExit(f'步骤失败：{Path(args[0]).name} {args[1]}。请检查依赖和网络后重试。')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='只检查，不安装也不发起通话')
    parser.add_argument('--install', action='store_true', help='仅安装依赖和构建，不询问密钥')
    args = parser.parse_args()
    node = shutil.which('node')
    npm = shutil.which('npm.cmd' if os.name == 'nt' else 'npm')
    if not node or not npm or int(subprocess.check_output([node,'-p','process.versions.node.split(".")[0]'])) < 22:
        raise SystemExit('需要 Node.js 22 或更高版本和 npm。安装后重新打开终端。')
    if args.install or (not args.check and (not PY.exists() or not (ROOT/'web/dist/index.html').is_file())):
        print('将在项目目录创建或更新 .venv、重建 web/node_modules 和 web/dist。不会修改 DSH 配置。',flush=True)
        if not PY.exists():
            run(sys.executable, '-m', 'venv', '.venv')
        run(str(PY), '-m', 'pip', 'install', '-r', 'requirements.txt')
        run(npm, 'ci', '--prefix', 'web')
        run(npm, 'run', 'build', '--prefix', 'web')
    runtime = Path(os.environ.get('VOICE_PYTHON',PY))
    if not runtime.exists() or not (ROOT/'web/dist/index.html').is_file():
        raise SystemExit('未找到项目环境或通话页面，请运行 python start_voice.py --install')
    print('正在检查语音依赖…', flush=True)
    check = 'from importlib.util import find_spec; import sys; sys.exit(int(any(find_spec(m) is None for m in "torch torchaudio pipecat funasr av httpx aiohttp openai soundfile transformers".split())))'
    if args.install:
        check = 'import sys;sys.path.insert(0,"bot");import config, pipeline, services, stt_funasr, torch, torchaudio'
    if subprocess.run([str(runtime), '-c', check], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        raise SystemExit('依赖检查失败，请运行 python start_voice.py --install 修复。')
    print('依赖和页面检查通过。')
    if args.install:
        return
    config = Path(os.environ.get('VOICE_CONFIG_FILE', LOCAL))
    encrypted = Path(os.getenv('LOCALAPPDATA',Path.home()))/'DSH-Voice-Public'/'providers.dpapi'
    if not encrypted.exists() and not config.exists() and not args.check and not os.getenv('DEEPSEEK_API_KEY') and config == LOCAL:
        if not sys.stdin.isatty():
            raise SystemExit('请由本人在本机终端运行 python start_voice.py 完成密钥设置。')
        print('按回车打开本机页面，进入「模型与密钥」配置服务。Windows 需安装 PowerShell 7。')
        print('也可在此输入 DeepSeek Key，写入本机明文 voice.local.json，按量计费。')
        key = getpass.getpass('DeepSeek API Key，留空跳过：').strip()
        if key:
            data = json.loads((ROOT/'voice.example.json').read_text(encoding='utf8'))
            data['DEEPSEEK_API_KEY'] = key
            with config.open('x',encoding='utf8') as f:
                json.dump(data,f,ensure_ascii=False,indent=2)
    if not config.exists() and not os.getenv('DEEPSEEK_API_KEY'):
        if args.check:
            raise SystemExit('未检测到文件或环境变量密钥。页面加密配置请到「模型与密钥」确认。')
        os.environ.setdefault('TTS_BACKEND','deepseek')
        subprocess.run([node,'serve.mjs'],check=True)
        return
    data = json.loads(config.read_text(encoding='utf-8-sig')) if config.exists() else {}
    if not isinstance(data, dict):
        raise SystemExit('请检查配置文件格式。')
    def value(k, default=''):
        return os.environ.get(k,data.get(k,default))
    if args.check and (not isinstance(value('DEEPSEEK_API_KEY'),str) or not value('DEEPSEEK_API_KEY').strip()):
        raise SystemExit('请在本机配置 DEEPSEEK_API_KEY，保留已有配置。')
    if not config.exists():
        os.environ.setdefault('TTS_BACKEND','deepseek')
    if args.check and value('TTS_BACKEND','mimo')=='mimo' and not value('MIMO_API_KEY'):
        raise SystemExit('当前为 MiMo 播报。请配置 MIMO_API_KEY，或将 TTS_BACKEND 设为 deepseek。')
    if value('STT_PROVIDER','funasr')!='funasr':
        raise SystemExit('独立模式需要将 STT_PROVIDER 设为 funasr。')
    print('请在页面确认服务配置。尚未验证余额、模型下载、麦克风和实际出声。')
    if not args.check:
        subprocess.run([node,'serve.mjs'],check=True)

if __name__=='__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError):
        raise SystemExit('请检查配置文件是否为有效 JSON，以及本机运行环境。不要发送包含密钥的截图。')
