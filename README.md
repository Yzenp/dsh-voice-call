# DSH Voice Call · 开口就能聊

**让 AI 陪你翻笔记、理思路。说到一半想改口，直接打断它。**

[开始使用](#第一次使用) · [反馈问题](https://github.com/Yzenp/dsh-voice-call/issues/new/choose) · [提个想法](https://github.com/Yzenp/dsh-voice-call/issues/new?template=idea.md) · [Fork 一份](https://github.com/Yzenp/dsh-voice-call/fork) · [参与开发](CONTRIBUTING.md)

> 你说「帮我从笔记里找出上次的方案。」

> 它刚开始念，你插话「等等，只讲改动最大的两点。」

> 试试它能不能停下来，接住你刚才的改口。

- **可以插话**　连续对话、字幕和静音，试着用你平时说话的节奏聊天。
- **可以翻自己的资料**　按需选择本机笔记目录，只读检索，默认关闭。命中的内容可能发送给对话服务。
- **声音和回答分开选**　一把 DeepSeek API Key 即可起步，也可以自己搭配兼容的对话模型和语音服务。
- **MIT 开源**　项目免费，语音识别在本机运行。云端服务按你的账户计费。社区项目，与各服务商无官方隶属关系。

## 第一次使用

这是独立通话源码预览版。先在 Windows 浏览器里打通第一通电话。桌面插件安装依赖 DSH 版本，本文的启动器不会修改 DSH。仓库尚未包含开发中的 V3 桌面界面。

**只准备一个 DeepSeek API Key 即可使用新版示例配置。** [创建自己的 Key](https://platform.deepseek.com/api_keys)，确认有可用额度。插件免费，本机识别，转写文字交给 DeepSeek 回答，回答文字由 DeepSeek 合成语音。[查看计费](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)。登录聊天账号不等于已经配置 API Key。不要把密钥发给助手。

### 让安装助手帮忙

复制下面这段给有本机操作权限的助手。

> 请从 https://github.com/Yzenp/dsh-voice-call 安装独立语音通话。先读 INSTALL-AGENT.md。检查 Windows、Python、Node 和 npm，在独立目录安装并构建。不要覆盖已有配置，不改 DSH，不要求我把密钥发给你。到输入密钥时让我在本机操作。最后带我试打电话，告诉我下次怎么启动、出错怎么处理。

### 自己安装

1. 安装 Python 和 Node.js 22 或更高版本，解压完整仓库。首次会下载较大的语音依赖和模型。页面保存密钥还需 [PowerShell 7](https://github.com/PowerShell/PowerShell/releases)。
2. 双击 **Start-Voice.cmd**。提示输入时直接按回车，打开终端显示的网址，进入「模型与密钥」。推荐用 Windows 和 PowerShell 7 加密保存。也可在终端输入 Key，这会新建明文 voice.local.json，请勿分享。
3. 保存后点“语音通话”，允许麦克风。说“一加二等于多少”，听到回答后试着插话，再挂断。看到网页只代表页面已启动。
4. 使用后按 Ctrl+C 退出。下次双击同一文件，或在项目目录运行 `node serve.mjs`。需要换 Key 时打开「模型与密钥」。

没有声音时，先检查系统输出设备、网页是否静音、账号额度与网络。没有识别结果时，检查浏览器麦克风权限和首次模型下载。遇到报错请运行 `python start_voice.py --check`，仅分享不含密钥的错误摘要。[更多排查及卸载](INSTALL-AGENT.md)。

## 模型与密钥

在独立页面分别选择对话和播报服务。自定义对话支持 OpenAI 兼容的流式 `/chat/completions`，自定义播报需要 `/audio/speech` 返回单声道 24 kHz、16 位小端 PCM。分别填入 Base URL、模型 ID、对应密钥和播报音色 ID。地址填到 `/v1` 等服务前缀即可。仅允许 HTTPS 或本机回环 HTTP。更换地址需重新输入密钥。未逐家验证第三方服务。

保存前会显示更改摘要，下次拨号生效。页面密钥优先于环境变量和文件，Windows 当前账户加密保存到 `%LOCALAPPDATA%/DSH-Voice-Public/providers.dpapi`，同账户的公开版副本共用，和 DSH 分开。关闭自定义并移除覆盖密钥即可恢复文件或环境配置。关闭开关会保留密钥，如需清除请点移除并保存。旧版依赖 DSH 凭据的用户需自行配置。

自定义对话会发送转写和已启用的记忆，并停用知识库。播报文字会发给所选语音服务。独立版不提供云端账户代付。安装会更新项目内 .venv、web/node_modules、web/dist，建议新目录试用。

## 手动安装

主要验证环境为 Windows、PowerShell 7、Node.js 22+。Python 与 Pipecat 的兼容版本以依赖安装结果为准；维护者环境为 Python 3.14，其他平台尚未完整验收。安装默认路径需要较大的语音模型及 PyTorch 依赖，首次启动会下载模型。

```powershell
git clone https://github.com/Yzenp/dsh-voice-call.git
cd dsh-voice-call
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci --prefix web
npm run build --prefix web
if (-not (Test-Path voice.local.json)) { Copy-Item voice.example.json voice.local.json }
```

编辑 `voice.local.json`，填入自己的 `DEEPSEEK_API_KEY`。官方音色可选 `stella` 或 `tide`。独立版只读取本项目配置和环境变量，不再自动读取 DSH 凭据。旧配置仍可使用 MiMo，设置 `TTS_BACKEND` 为 `mimo` 并填写 `MIMO_API_KEY`。这个文件被 Git 忽略。环境变量优先于文件；不要把真实凭据写进 example 文件或提交。

```powershell
node serve.mjs
```

保存后点击语音通话并允许麦克风。独立模式的记录只保存在本机，不会写入 DSH 聊天。按 Ctrl+C 结束服务。端口可用 `VOICE_WEB_PORT` 改；服务只监听 loopback，不适合作为公网服务直接部署。

## 接入自己的知识库

没有默认私人路径、没有附带知识库内容。默认关闭；启用时在 `voice.local.json` 中设置：

```json
{
  "KNOWLEDGE_ENABLED": "1",
  "KNOWLEDGE_DIRS": ["D:/Notes/Manuals", "D:/Notes/Recipes"],
  "KNOWLEDGE_EXCLUDE": ".git,node_modules,archive",
  "KNOWLEDGE_EXCLUDE_FILES": ".env*,*credentials*,*secret*",
  "STT_HOTWORDS": "自己的产品名称 自己的术语"
}
```

请合并到已有配置中，保留 API key。支持任意数量的目录、中文和空格；相对路径以项目根目录为准。目录必须存在，多个根目录的最后一级名称须不同，用于消除引用歧义。旧的 `KNOWLEDGE_DIR_1` 到 `KNOWLEDGE_DIR_3` 环境变量仍兼容；显式的 `KNOWLEDGE_DIRS` 优先。

重启服务后生效。通话时可说“查一下我的知识库里如何安装这个产品”。保留五种工具：`kb_search`、`kb_read`、`kb_list`、`kb_grep`、`kb_glob`。检索是本地中文 bigram / TF-IDF 和文本搜索，没有向量数据库前置依赖。路径只能落在配置的根目录内；引用 `Manuals/start.md` 不会读成另一个库的同名文件。

默认支持 Markdown、纯文本、JSON、YAML、CSV 及部分文本脚本；不会执行脚本。PDF、Word、图片需先自行转换为文本，不宣称支持直接解析。知识库工具不修改源文件。目录和文件名排除规则可以自行调整，不预设使用者的行业或资料分类。

**本地检索不等于全程离线**：命中的资料片段/读取结果会发送给配置的 LLM 服务，播报文本会发送给 TTS 服务。仅配置你愿意用于这些服务的目录。本机 `logs/`、`bot/.transcript/` 与可选的 `bot/.memory/` 可能保存对话内容；这些路径不进入 Git。

## DSH 插件模式

`plugin/` 是 DSH 插件包，客户端使用列表插槽，与内置录音按钮共存。原始适配目标为 DSH Desktop 0.2.2-rc.1。通过该版本宿主支持的本地插件机制加载克隆目录中的 `plugin/`，保持它与 `bot/`、`web/` 的相对目录结构。仅复制/发布 plugin 子目录不能运行完整项目。

宿主加载前同样需要完成 venv、配置与 web 构建。配置文件由插件加载，默认使用根目录 `.venv`；可通过 `VOICE_PYTHON` 指定另一解释器。不要覆盖其他人的 DSH profile。不同宿主版本的本地安装入口可能不同，本项目不自动修改宿主配置。

SenseVoice 仅在已提供 `speechToText` 的 DSH 宿主中可用；先在宿主准备语音输入，再从开发者选项选择。独立 `serve.mjs` 不模拟 SenseVoice，使用默认 FunASR。

## 状态与限制

这是公开源码预览版。语音＋知识库是已有产品类别，本项目的侧重点是 DSH 桌面通话体验、直接读取使用者自己的目录，以及可替换识别和播报后端。

原本机版本完成过长跑及真实音频测试；公开版额外测试配置默认值、多库路由、边界及静态构建。本次还用模拟服务验证了流式文字和 PCM 播报接口，Windows 的符号链接用例因权限跳过。原本机成绩不能替代其他机器的安装/真人验收。默认 high 推理延迟较高，短词识别、长句判停和内容指令遵循仍需完善。

截图按钮目前为占位功能，知识库为只读；不保证所有可选 TTS 后端均通过本次验证。Piper 权重不随仓库分发，如需使用请按其上游文档和模型许可另行安装并设置 `PIPER_MODEL_DIR`。

许可证：[MIT](LICENSE)。第三方组件说明：[THIRD_PARTY.md](THIRD_PARTY.md)。
