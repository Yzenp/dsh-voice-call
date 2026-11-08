export function normalizeStartConfig(opts, defaults = {}) {
  const provider = opts.sttProvider ?? defaults.STT_PROVIDER ?? "funasr";
  const language = opts.sttLanguage ?? defaults.STT_LANGUAGE ?? "auto";
  const vad = Number(opts.vadStop ?? defaults.VAD_STOP_TIMEOUT ?? 0.8);
  if (!["funasr", "sensevoice"].includes(provider)) throw new Error("不支持的识别引擎");
  if (!["auto", "zh", "yue", "en", "ja", "ko"].includes(language)) throw new Error("不支持的识别语言");
  if (!Number.isFinite(vad) || vad < 0.3 || vad > 3) throw new Error("接话等待需要在 0.3 到 3 秒之间");
  const flag = (value, fallback) => {
    const v = value ?? fallback ?? "0";
    if (v === true || v === "true" || v === 1 || v === "1") return "1";
    if (v === false || v === "false" || v === 0 || v === "0") return "0";
    throw new Error("开关值无效");
  };
  return { stt_provider: provider, stt_language: language, vad_stop: String(vad), model: opts.model || defaults.DEEPSEEK_MODEL || "auto", memory_enabled: flag(opts.memoryEnabled, defaults.MEMORY_ENABLED), websearch_enabled: flag(opts.websearchEnabled, defaults.WEBSEARCH_ENABLED), origin: opts.origin || "" };
}
