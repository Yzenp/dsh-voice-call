# 一起把通话做得更自然

即使不会写代码，也欢迎参与。试着说「请从一数到十」，数到三时打断它，改问「今天星期几？」。在[反馈页](https://github.com/Yzenp/dsh-voice-call/issues/new/choose)告诉我们它有没有及时停下、有没有接住下一句，以及使用的系统和模型。

## 提交改动

1. [Fork 项目](https://github.com/Yzenp/dsh-voice-call/fork)，在自己的分支上修改。一次解决一个问题。
2. 按 README 安装。运行 `node tests/test_providers.mjs`、`python tests/test_public_knowledge.py`、`python tests/provider_smoke.py` 和 `npm run build --prefix web`。Python 使用项目虚拟环境。模拟接口测试无需真实 Key。
3. 向 main 提交 Pull Request，说明复现步骤、实际测试、已知限制和回退办法。新服务请写清接口格式、延迟测试方式与计费方。
4. 改用户设置前先展示变化、影响范围、数据去向和如何撤回。保留已有配置，不默认打开新服务或上传资料。

公开区请用合成示例。不要附带密钥、配置、录音、真实笔记或完整日志。疑似凭据泄露请先撤销密钥，不要公开复现敏感内容。提交代码遵循仓库 MIT 许可。
