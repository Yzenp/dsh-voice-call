#Requires -Version 7
param([int]$Port=7860)
$ErrorActionPreference='Stop'
$repoRoot=Split-Path -Parent $PSScriptRoot
$python=if($env:VOICE_PYTHON){$env:VOICE_PYTHON}else{Join-Path $repoRoot '.venv/Scripts/python.exe'}
if(-not(Test-Path -LiteralPath $python)){throw 'Create .venv and install requirements first.'}
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONUTF8='1'
Set-Location -LiteralPath $PSScriptRoot
& $python -u bot.py --host 127.0.0.1 --port $Port -t webrtc
exit $LASTEXITCODE
