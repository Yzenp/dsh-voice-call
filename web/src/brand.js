import logoAsset from "../assets/deepseek-logo.svg";
export const brand = {
  // 产品与 bot 身份
  productName: "dsh-voice-card",
  botName: "DeepSeek",
  // 品牌素材（import 后由 vite 重定位到 /dsh-voice-card/assets/ 哈希路径）
  logoUrl: logoAsset,
  avatarUrl: logoAsset,
  // 文案（按 PLAN §6 锁定值；tooltip 随字幕开关态切换）
  interruptLabel: "打断 DeepSeek",
  idleHint: "请开始说话",
  listeningHint: "正在听...",
  subtitleEmpty: "回答字幕将显示在这里",
  tooltipSubtitleOn: "关闭字幕  Alt+U",
  tooltipSubtitleOff: "显示字幕  Alt+U",
  // 快捷键
  hotkeySubtitle: "Alt+U",
  hotkeyHangup: "Alt+Q",
  // 模型路由（与 bot/config.py 同源；实际调用走 bot 侧）
  // 2026-09-10 晚官方换版：服务端归一到正式版 deepseek-flash（/v1/models 与 400 报错名单
  // 均只剩 deepseek-flash / deepseek-v4-pro）。实测 vision 已折叠进 deepseek-flash
  // （带图调用 200 且正确识别），1.2 屏幕键可直接用它，不必再走独立 vision 模型。
  // ⚠️ 本文件 modelText/modelVision 当前无消费方（App.jsx 未引用），改这里不需重建 dist。
  modelText: "deepseek-flash",
  modelVision: "deepseek-v4-flash-vision-exp",
  // 视觉预算（settings.yaml 实测约束：截图发送前必须降采样）
  visionPixelBudget: 64e4,
  visionMaxBytes: 1048576
};
