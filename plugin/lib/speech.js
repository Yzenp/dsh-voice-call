export function validateWave(audio) {
  if (audio.length < 44 || audio.length > 4 * 1024 * 1024 || audio.toString("ascii", 0, 4) !== "RIFF" || audio.toString("ascii", 8, 12) !== "WAVE" || audio.toString("ascii", 12, 16) !== "fmt " || audio.readUInt32LE(16) !== 16 || audio.readUInt16LE(20) !== 1 || audio.readUInt16LE(22) !== 1 || audio.readUInt32LE(24) !== 16e3 || audio.readUInt32LE(28) !== 32e3 || audio.readUInt16LE(32) !== 2 || audio.readUInt16LE(34) !== 16 || audio.toString("ascii", 36, 40) !== "data" || audio.readUInt32LE(4) !== audio.length - 8 || audio.readUInt32LE(40) !== audio.length - 44 || (audio.length - 44) % 2) throw new Error("需要 canonical 16kHz 单声道 PCM16 WAV");
  if ((audio.length - 44) / 32e3 > 120) throw new Error("录音不能超过 120 秒");
}
export function speechStatus(service) {
  const provider = service?.snapshot?.().providers?.find((p) => p.id === "sensevoice-local");
  return { ok: true, available: !!provider, providerId: provider?.id || null, languages: provider?.languages || [], preparation: provider?.preparation || null, maxAudioBytes: 4 * 1024 * 1024, maxDurationSeconds: 120 };
}
