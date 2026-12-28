import Providers from './Providers.jsx'
import React, { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { PipecatClient } from "@pipecat-ai/client-js";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";
import { PipecatClientProvider } from "@pipecat-ai/client-react";
import { BotAudioOutput } from "@pipecat-ai/voice-ui-kit";
import { theme, posStorageKey } from "./theme.js";
import { brand } from "./brand.js";
import {
  IconPhone,
  IconScreen,
  IconQuote,
  IconMic,
  IconMicOff,
  IconHangup,
  IconInterrupt,
  IconCopy,
  IconExpand,
  IconMinus,
  IconClose
} from "./icons.jsx";
import "./app.css";
const PHASE = { CLOSED: "closed", LOADING: "loading", READY: "ready", LISTENING: "listening", THINKING: "thinking", ANSWERING: "answering" };
const extractText = (partText) => {
  let t = "";
  if (typeof partText === "string") t = partText;
  else if (partText && typeof partText.text === "string") t = partText.text;
  return t.replace(/\s+/g, "");
};
const stripSpaces = (s) => String(s ?? "").replace(/(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])/g, "").trim();
const CALL_ENDPOINT = "http://127.0.0.1:7860/api/offer";
const readCurrentConversationId = () => {
  try {
    const v = JSON.parse(localStorage.getItem("dsh.sessions.current") || "null");
    return v && typeof v.sessionId === "string" && v.sessionId || "";
  } catch {
    return "";
  }
};
export default function App() {
  const [open, setOpen] = useState(false);
  const [minimized, setMinimized] = useState(false);
  const [view, setView] = useState("main");
  const [phase, setPhase] = useState(PHASE.CLOSED);
  const levelRef = useRef(0);
  const [muted, setMuted] = useState(false);
  const [toast, setToast] = useState("");
  const [pos, setPos] = useState(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(posStorageKey) || "null");
      if (saved && typeof saved.x === "number" && typeof saved.y === "number") return saved;
    } catch {
    }
    return null;
  });
  const connectedRef = useRef(false);
  const toastTimer = useRef(null);
  const loadTimerRef = useRef(null);
  const openRef = useRef(false);
  const portRef = useRef(null);
  const callConversationRef = useRef("");
  const attemptRef = useRef(0);
  const startAbortRef = useRef(null);
  const reconnectTimerRef = useRef(null);
  const reconnectAttemptsRef = useRef(0);
  const ensureClientRef = useRef(null);
  const showToast = (msg) => {
    setToast(msg);
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(""), 2600);
  };
  const [conv, setConv] = useState([]);
  const botLlmRef = useRef("");
  const applyBotLlmText = (d) => {
    if (d && d.text) botLlmRef.current += d.text;
  };
  const publishBot = () => {
    const full = stripSpaces(botLlmRef.current);
    if (!full) return;
    const sentences = full.split(/(?<=[。！？；：!?;…])/).filter((s) => s.trim());
    if (!sentences.length) return;
    const block = sentences.join("");
    setConv((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.role === "bot") {
        if (last.text === block) return prev;
        const copy = [...prev];
        copy[copy.length - 1] = { ...last, text: block, final: true };
        return copy;
      }
      return [...prev, { role: "bot", text: block, final: true }];
    });
  };
  const callbacks = useMemo(
    () => ({
      onTransportStateChanged: (s) => {
        if (s === "connecting" || s === "initializing") setPhase(PHASE.LOADING);
        else if (s === "ready") setPhase(PHASE.READY);
      },
      onBotReady: () => {
        const fresh = !connectedRef.current;
        connectedRef.current = true;
        reconnectAttemptsRef.current = 0;
        if (loadTimerRef.current) {
          clearTimeout(loadTimerRef.current);
          loadTimerRef.current = null;
        }
        if (fresh) {
          setConv([]);
          try {
            const vs = JSON.parse(localStorage.getItem("dsh-voice-card-settings") || "{}") || {};
            const cid = callConversationRef.current;
            const c = ensureClientRef.current?.() || client;
            if (Object.keys(vs).length > 0 || cid) {
              if (typeof c?.sendClientMessage !== "function") {
                console.warn("[dsh-voice-card-v2] client 无 sendClientMessage，设置未推送（API 变更？）");
              } else {
                c.sendClientMessage("voice-settings", {
                  llm_effort: vs.llm_effort,
                  voice: vs.voice,
                  vad_stop: vs.vad_stop,
                  ...vs,
                  // 夜4-C1：全量透传（llm_effort/voice/vad_stop/length_style/model/system_prompt/demo_flag…；filler_enabled 已随 U3 下线）
                  system_prompt: vs.system_prompt || "",
                  conversation_id: cid
                });
                console.log("[dsh-voice-card-v2] voice-settings pushed:", JSON.stringify({ ...vs, conversation_id: cid, system_prompt: vs.system_prompt ? `<自定义${vs.system_prompt.length}字>` : void 0 }));
              }
            }
          } catch (e) {
            console.warn("[dsh-voice-card-v2] voice-settings 推送失败（忽略，用默认设置）", e);
          }
        }
        setPhase(PHASE.READY);
      },
      onDisconnected: () => {
        connectedRef.current = false;
        setPhase(PHASE.CLOSED);
        if (openRef.current && reconnectAttemptsRef.current < 3) {
          reconnectAttemptsRef.current += 1;
          if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
          reconnectTimerRef.current = setTimeout(() => {
            if (!openRef.current || connectedRef.current) return;
            showToast(`连接中断，重连中（${reconnectAttemptsRef.current}/3）…`);
            if (loadTimerRef.current) clearTimeout(loadTimerRef.current);
            loadTimerRef.current = setTimeout(() => {
              if (connectedRef.current) return;
              showToast("连接超时，请重试");
              setOpen(false);
              setPhase(PHASE.CLOSED);
            }, 3e4);
            const nc = ensureClientRef.current?.() || client;
            nc.connect({ webrtcRequestParams: { endpoint: "http://127.0.0.1:" + portRef.current + "/api/offer", requestData: { conversation_id: callConversationRef.current } } }).catch((e) => showToast("重连失败: " + (e?.message ?? e)));
          }, 3e3);
        }
      },
      onError: (m) => {
        setPhase(PHASE.READY);
        showToast("服务错误: " + (m?.data?.error ?? m?.data?.message ?? m?.message ?? m?.type ?? String(m)));
      },
      onUserStartedSpeaking: () => setPhase(PHASE.LISTENING),
      onUserStoppedSpeaking: () => setPhase(PHASE.THINKING),
      onBotLlmStarted: () => setPhase(PHASE.THINKING),
      onBotStartedSpeaking: () => setPhase(PHASE.ANSWERING),
      onBotStoppedSpeaking: () => setPhase(PHASE.READY),
      onLocalAudioLevel: (l) => {
        levelRef.current = Math.max(0, Math.min(1, l));
      },
      // 字幕：LLM delta 累积（有序真相源）+ bot-output 出版信号（终版方案，见组件头部注释）
      onBotLlmText: (d) => applyBotLlmText(d),
      onBotOutput: () => publishBot(),
      onUserTranscript: (d) => {
        const txt = stripSpaces(d.text);
        if (!txt) return;
        botLlmRef.current = "";
        setConv((prev) => {
          const last = prev[prev.length - 1];
          if (last && last.role === "user" && !last.final && !d.final) {
            const copy = [...prev];
            copy[copy.length - 1] = { ...last, text: txt };
            return copy;
          }
          return [...prev, { role: "user", text: txt, final: !!d.final }];
        });
      },
      onBotLlmStopped: () => {
        publishBot();
        setConv((prev) => {
          const last = prev[prev.length - 1];
          if (!last || last.role !== "bot") return prev;
          const copy = [...prev];
          copy[copy.length - 1] = { ...last, final: true };
          return copy;
        });
      }
    }),
    []
  );
  const [client, setClient] = useState(
    () => new PipecatClient({
      transport: new SmallWebRTCTransport(),
      enableMic: true,
      enableCam: false,
      callbacks
    })
  );
  const clientRef = useRef(client);
  clientRef.current = client;
  ensureClientRef.current = () => {
    const c = clientRef.current;
    if (!["disconnected", "error", "closed"].includes(c.state)) return c;
    const nc = new PipecatClient({ transport: new SmallWebRTCTransport(), enableMic: true, enableCam: false, callbacks });
    analyserStartedRef.current = false;
    clientRef.current = nc;
    setClient(nc);
    return nc;
  };
  const analyserCtxRef = useRef(null);
  const analyserStartedRef = useRef(false);
  const analyserFrameRef = useRef(0);
  const startAnalyser = useCallback(() => {
    if (analyserStartedRef.current) return true;
    const track = client?.tracks?.()?.local?.audio;
    if (!track) return false;
    analyserStartedRef.current = true;
    try {
      const ctx = new AudioContext();
      analyserCtxRef.current = ctx;
      const src = ctx.createMediaStreamSource(new MediaStream([track]));
      const an = ctx.createAnalyser();
      an.fftSize = 512;
      src.connect(an);
      const data = new Uint8Array(an.frequencyBinCount);
      const tick = () => {
        an.getByteTimeDomainData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) {
          const d = (data[i] - 128) / 128;
          sum += d * d;
        }
        levelRef.current = Math.max(0, Math.min(1, Math.sqrt(sum / data.length) * 6));
        analyserFrameRef.current = requestAnimationFrame(tick);
      };
      tick();
    } catch (e) {
      console.warn("[dsh-voice-card-v2] analyser setup fail", e);
      analyserStartedRef.current = false;
    }
    return true;
  }, [client]);
  useEffect(() => {
    const resume = () => {
      try {
        analyserCtxRef.current?.resume?.();
      } catch {
      }
    };
    const pointer = () => {
      resume();
      startAnalyser();
    };
    const timer = setInterval(() => {
      if (!startAnalyser()) {
        resume();
      } else {
        clearInterval(timer);
      }
    }, 800);
    document.addEventListener("pointerdown", pointer);
    return () => {
      clearInterval(timer);
      document.removeEventListener("pointerdown", pointer);
      cancelAnimationFrame(analyserFrameRef.current);
      analyserStartedRef.current = false;
      levelRef.current = 0;
      try {
        analyserCtxRef.current?.close?.();
      } catch {
      }
    };
  }, [startAnalyser]);
  useEffect(() => {
    const onSettingsChanged = (e) => {
      if (!connectedRef.current) return;
      const vs = e.detail || {};
      try {
        const c = ensureClientRef.current?.() || clientRef.current;
        if (typeof c?.sendClientMessage !== "function") {
          console.warn("[dsh-voice-card-v2] client 无 sendClientMessage，实时推送未发出");
        } else {
          c.sendClientMessage("voice-settings", {
            llm_effort: vs.llm_effort,
            voice: vs.voice,
            vad_stop: vs.vad_stop,
            ...vs,
            system_prompt: vs.system_prompt || ""
          });
          console.log("[dsh-voice-card-v2] voice-settings live push:", JSON.stringify({ ...vs, system_prompt: vs.system_prompt ? `<自定义${vs.system_prompt.length}字>` : void 0 }));
        }
      } catch (err) {
        console.warn("[dsh-voice-card-v2] voice-settings 实时推送失败（忽略）", err);
      }
    };
    window.addEventListener("dsh-voice-card-settings-changed", onSettingsChanged);
    return () => window.removeEventListener("dsh-voice-card-settings-changed", onSettingsChanged);
  }, []);
  useEffect(() => {
    const onKey = (e) => {
      if (!e.altKey) return;
      if (e.code === "KeyU") {
        e.preventDefault();
        setOpen((o) => {
          if (!o) return o;
          setView((v) => v === "subtitle" ? "main" : "subtitle");
          return o;
        });
      } else if (e.code === "KeyQ") {
        e.preventDefault();
        hangupRef.current?.();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const hangupRef = useRef(() => {
  });
  hangupRef.current = async () => {
    attemptRef.current += 1;
    startAbortRef.current?.abort();
    setOpen(false);
    setMinimized(false);
    setPhase(PHASE.CLOSED);
    openRef.current = false;
    reconnectAttemptsRef.current = 0;
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (loadTimerRef.current) {
      clearTimeout(loadTimerRef.current);
      loadTimerRef.current = null;
    }
    ;
    (async () => {
      try {
        await clientRef.current.disconnect();
      } catch {
      }
      try {
        await fetch("/dsh-voice-card/stop", { method: "POST" });
      } catch {
      }
    })();
  };
  const openPopup = useCallback(async (target) => {
    if (openRef.current) return;
    const attempt = ++attemptRef.current;
    callConversationRef.current = typeof target === "string" ? target : window.__DSH_VOICE_HOST__?.conversationId || readCurrentConversationId();
    setOpen(true);
    setMinimized(false);
    setPhase(PHASE.LOADING);
    openRef.current = true;
    const ctrl = new AbortController();
    startAbortRef.current = ctrl;
    const timeout = setTimeout(() => ctrl.abort(), 11e4);
    try {
      await analyserCtxRef.current?.resume?.();
      const vs = JSON.parse(localStorage.getItem("dsh-voice-card-settings") || "{}") || {};
      if (vs.stt_provider === "sensevoice") {
        const capability = await fetch("/dsh-voice-card/asr/status", { signal: ctrl.signal }).then((r) => r.json());
        if (!capability.available) throw new Error("宿主 SenseVoice 服务不可用，请在通话设置选择 FunASR");
        if (capability.preparation && !["ready", "standby"].includes(capability.preparation.phase)) throw new Error("请先在插件页完成语音输入准备");
      }
      const res = await fetch("/dsh-voice-card/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: ctrl.signal,
        body: JSON.stringify({ ...vs, conversation_id: callConversationRef.current })
      });
      const data = await res.json();
      if (!res.ok || !data.ok || !Number.isInteger(data.port)) throw new Error(data.reason || "服务启动失败");
      if (attempt !== attemptRef.current || !openRef.current) return;
      portRef.current = data.port;
      const c = ensureClientRef.current?.() || client;
      if (loadTimerRef.current) clearTimeout(loadTimerRef.current);
      loadTimerRef.current = setTimeout(() => {
        if (!connectedRef.current && attempt === attemptRef.current) {
          hangupRef.current();
          showToast("连接超时，请重试");
        }
      }, 3e4);
      await c.connect({ webrtcRequestParams: { endpoint: "http://127.0.0.1:" + data.port + "/api/offer", requestData: { conversation_id: callConversationRef.current } } });
      if (attempt !== attemptRef.current) await c.disconnect();
    } catch (e) {
      if (attempt === attemptRef.current) {
        hangupRef.current();
        showToast("通话失败: " + (e.name === "AbortError" ? "启动超时或已取消" : e.message));
      }
    } finally {
      clearTimeout(timeout);
    }
  }, [client]);
  useEffect(() => {
    const onOpen = (e) => {
      delete window.__DSH_VOICE_PENDING__;
      openPopup(e.detail?.conversationId || "");
    };
    window.addEventListener("dsh-voice-open", onOpen);
    if (Object.hasOwn(window, "__DSH_VOICE_PENDING__")) onOpen({ detail: { conversationId: window.__DSH_VOICE_PENDING__ } });
    return () => window.removeEventListener("dsh-voice-open", onOpen);
  }, [openPopup]);
  useEffect(() => () => {
    hangupRef.current?.();
  }, []);
  const [seatHost, setSeatHost] = useState(null);
  const [hostTicket, setHostTicket] = useState(0);
  const minimizedRef = useRef(false);
  useEffect(() => {
    minimizedRef.current = minimized;
  }, [minimized]);
  useEffect(() => {
    if (window.__DSH_VOICE_HOST__?.embedded) return;
    let hostRef = null;
    const isPermBtn = (b) => {
      const aria = b.getAttribute("aria-label") || "";
      if (/access\s*mode|access mode|访问模式/i.test(aria)) return true;
      const txt = (b.textContent || "").trim();
      return /^(full\s*access|read.?only|workspace.?write|danger-full-access)$/i.test(txt) || /权限|访问模式/i.test(txt);
    };
    const findHost = () => {
      const card = document.querySelector("[data-composer-card]");
      if (!card) return null;
      const permBtn = [...card.querySelectorAll("button")].find(isPermBtn);
      return permBtn && permBtn.parentElement || null;
    };
    const sync = () => {
      const h = findHost();
      if (h !== hostRef) {
        hostRef = h;
        console.log("[dsh-voice-card-v2] entry host:", h ? "perm-row" : "none");
        setSeatHost(h);
        return;
      }
      if (h && !openRef.current && !minimizedRef.current) {
        const btn = document.querySelector(".dvc-entry");
        if (!btn || !h.contains(btn)) setHostTicket((t) => t + 1);
      }
    };
    sync();
    const mo = typeof MutationObserver !== "undefined" ? new MutationObserver(sync) : null;
    mo?.observe(document.body, { childList: true, subtree: true });
    const timer = setInterval(sync, 2e3);
    return () => {
      mo?.disconnect();
      clearInterval(timer);
    };
  }, []);
  return <PipecatClientProvider client={client}>
      <BotAudioOutput />
      {location.pathname.startsWith("/dsh-voice-card/") && !open && !minimized && <div className="voice-home"><small>DSH VOICE CALL</small><h1>想聊点什么？</h1>
          <button onClick={() => openPopup("")}>语音通话</button>
          <p>允许麦克风后就能开口。通话记录保存在本机，转写和回答会发送给所选服务，可能产生费用。</p>
          <details><summary>模型与密钥</summary><Providers /></details>
          <a href="https://github.com/Yzenp/dsh-voice-call/issues/new/choose" target="_blank" rel="noreferrer">反馈使用体验 ↗</a>
        </div>}
      <InnerApp
    client={client}
    open={open}
    minimized={minimized}
    view={view}
    phase={phase}
    levelRef={levelRef}
    conv={conv}
    muted={muted}
    toast={toast}
    pos={pos}
    seatHost={seatHost}
    setPos={setPos}
    setOpen={setOpen}
    setMinimized={setMinimized}
    setView={setView}
    setMuted={setMuted}
    onOpen={openPopup}
    onHangup={() => hangupRef.current()}
    onToast={showToast}
  />
    </PipecatClientProvider>;
}
function InnerApp(props) {
  const { client, open, minimized, view, phase, levelRef, muted, toast, pos, seatHost, conv, setPos, setOpen, setMinimized, setView, setMuted, onOpen, onHangup, onToast } = props;
  const t = theme;
  const minimize = () => {
    setOpen(false);
    setMinimized(true);
  };
  const expand = () => {
    setOpen(true);
    setMinimized(false);
  };
  const botPlayingRef = useRef(false);
  const interruptFrames = useRef(0);
  useEffect(() => {
    botPlayingRef.current = phase === PHASE.ANSWERING;
  }, [phase]);
  useEffect(() => {
    let raf;
    const tick = () => {
      const l = levelRef.current;
      interruptFrames.current = l > 0.28 ? interruptFrames.current + 1 : 0;
      if (botPlayingRef.current && interruptFrames.current >= 3) {
        interruptFrames.current = 0;
        const root = document.getElementById("dsh-voice-card-root");
        try {
          root?.querySelectorAll("audio").forEach((el) => {
            el.muted = true;
          });
        } catch {
        }
        client?.sendClientMessage?.("interrupt-bot");
        setTimeout(() => {
          try {
            document.getElementById("dsh-voice-card-root")?.querySelectorAll("audio").forEach((el) => {
              el.muted = false;
            });
          } catch {
          }
        }, 400);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [client]);
  const dragRef = useRef(null);
  const startDrag = (e) => {
    dragRef.current = { dx: e.clientX - (pos?.x ?? defaultPos().x), dy: e.clientY - (pos?.y ?? defaultPos().y) };
    const move = (ev) => {
      const d = dragRef.current;
      if (!d) return;
      const x = Math.max(0, Math.min(window.innerWidth - 40, ev.clientX - d.dx));
      const y = Math.max(0, Math.min(window.innerHeight - 40, ev.clientY - d.dy));
      setPos({ x, y });
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      dragRef.current = null;
      try {
        const p = { ...posRef.current };
        if (p && typeof p.x === "number") localStorage.setItem(posStorageKey, JSON.stringify(p));
      } catch {
      }
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const posRef = useRef(pos);
  posRef.current = pos;
  const popupPos = pos ?? defaultPos();
  const micIconColor = phase === PHASE.LISTENING ? t.colors.micGreen : muted ? t.colors.hangupRed : t.colors.iconDim;
  const toggleMute = () => {
    const next = !muted;
    setMuted(next);
    client?.enableMic?.(!next);
  };
  const interrupt = () => {
    console.log("[dsh-voice-card-v2] click: interrupt");
    client?.sendClientMessage?.("interrupt-bot");
  };
  const onScreenKey = () => {
    console.log("[dsh-voice-card-v2] click: screen");
    onToast("屏幕截图功能尚未排期");
  };
  const onToggleView = () => {
    console.log("[dsh-voice-card-v2] click: quote, view=", view, "->", view === "subtitle" ? "main" : "subtitle");
    setView(view === "subtitle" ? "main" : "subtitle");
  };
  const onToggleMute = () => {
    console.log("[dsh-voice-card-v2] click: mic, muted=", muted, "->", !muted);
    toggleMute();
  };
  const copyTranscript = async () => {
    const text = conv.map((m) => (m.role === "user" ? "我: " : "") + m.text).join("\n");
    try {
      await navigator.clipboard.writeText(text);
      onToast("已复制");
    } catch {
      onToast("复制失败");
    }
  };
  const copyLine = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      onToast("已复制");
    } catch {
      onToast("复制失败");
    }
  };
  return <>
      {
    /* 入口按钮：30px 电话图标、无框纯图标；React Portal 渲染进 DSH composer 权限行
       （.modes 容器）——布局流成员，位置由 DSH 布局决定（原生按钮体验，无浮层跳变）。
       宿主未就绪（预览页/加载中）时不显示；弹窗/药丸打开时不显示。 */
  }
      {!open && !minimized && seatHost && createPortal(
    <button className="dvc-entry" style={{ width: t.size.entryButton, height: t.size.entryButton }} onClick={onOpen} title="语音通话">
            <IconPhone size={18} color={t.colors.windowControl} />
          </button>,
    seatHost
  )}

      {(open || minimized) && <div
    className={"dvc-popup" + (minimized ? " dvc-compact" : "")}
    style={{
      left: popupPos.x,
      top: popupPos.y,
      width: minimized ? t.size.pill.w : view === "subtitle" ? t.size.subtitlePage.w : t.size.statePage.w,
      height: minimized ? t.size.pill.h : view === "subtitle" ? t.size.subtitlePage.h : t.size.statePage.h,
      borderRadius: minimized ? t.size.pill.radius : t.size.cardRadius,
      background: t.colors.bg
    }}
  >
          <div className="dvc-compact-content" inert={!minimized} aria-hidden={!minimized} onPointerDown={startDrag}>
          <LogoSquare size={28} />
          <IconScreen size={18} color={t.colors.textGray} onClick={onScreenKey} />
          {phase === PHASE.LISTENING ? <IconMicLevel levelRef={levelRef} size={20} color={t.colors.micGreen} onClick={toggleMute} /> : <IconMic size={20} color={t.colors.iconDim} onClick={toggleMute} />}
          <IconHangup size={20} color={t.colors.hangupRed} onClick={onHangup} />
          <div className="dvc-pill-divider" style={{ background: t.colors.pillDivider }} />
          <IconExpand size={18} color={t.colors.textGray} onClick={expand} />
          </div>
          <div className="dvc-expanded-content" inert={minimized} aria-hidden={minimized} style={{ width: view === "subtitle" ? t.size.subtitlePage.w : t.size.statePage.w }}>
          {
    /* 标题栏：拖动区 + −/× */
  }
          <div className="dvc-titlebar" onPointerDown={startDrag}>
            <div className="dvc-titlebar-controls">
              <span style={{ color: t.colors.windowControl }} onClick={minimize} title="收起">
                <IconMinus size={16} />
              </span>
              <span style={{ color: t.colors.windowControl }} onClick={onHangup} title="挂断并关闭">
                <IconClose size={16} />
              </span>
            </div>
          </div>

          {phase === PHASE.LOADING ? <LoadingView /> : view === "main" ? <MainView phase={phase} levelRef={levelRef} onInterrupt={interrupt} /> : <SubtitleView conv={conv} onCopyLine={copyLine} />}
          {
    /* 底部无框控制条 —— 加载页不显示（用户 2026-09-05：加载页只有涟漪，按钮待就绪后出现） */
  }
          {phase !== PHASE.LOADING && <div className="dvc-bottombar">
              <IconScreen size={20} color={t.colors.iconDim} onClick={onScreenKey} />
              <IconQuote size={20} color={view === "subtitle" ? t.colors.iconBright : t.colors.iconDim} onClick={onToggleView} />
              {muted ? <IconMicOff size={20} color={t.colors.iconBright} slashColor={t.colors.hangupRed} onClick={onToggleMute} /> : phase === PHASE.LISTENING ? <IconMicLevel levelRef={levelRef} size={20} color={t.colors.micGreen} onClick={onToggleMute} /> : <IconMic size={20} color={micIconColor} onClick={onToggleMute} />}
              <IconHangup size={20} color={t.colors.hangupRed} onClick={() => {
    console.log("[dsh-voice-card-v2] click: hangup");
    onHangup();
  }} />
            </div>}

          {toast && <div className="dvc-toast">{toast}</div>}
          </div>
        </div>}
    </>;
}
function defaultPos() {
  return { x: Math.max(8, window.innerWidth - 358), y: Math.max(8, window.innerHeight - 480) };
}
function TravelAvatar({ size, radius, imgPct }) {
  return <span className="dvc-avatar-travel" style={{ width: size, height: size, borderRadius: radius }}>
      <img src={brand.logoUrl} alt="" draggable="false" style={{ width: imgPct, height: imgPct }} />
    </span>;
}
function LogoSquare({ size }) {
  return <TravelAvatar size={size} radius={6} imgPct="70%" />;
}
function LogoDisc({ size, centered }) {
  return <TravelAvatar size={size} radius="50%" imgPct="72%" />;
}
function IconMicLevel({ levelRef, size, color, onClick }) {
  const fillRef = useRef(null);
  useEffect(() => {
    let raf;
    const tick = () => {
      const l = Math.max(0, Math.min(1, levelRef.current));
      if (fillRef.current) {
        const h = l * 12;
        fillRef.current.setAttribute("y", String(14.5 - h));
        fillRef.current.setAttribute("height", String(h));
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [levelRef]);
  return <svg width={size || 20} height={size || 20} viewBox="0 0 24 24" style={{ display: "block", cursor: onClick ? "pointer" : "default" }} onClick={onClick}>
      <defs>
        <clipPath id="dvcMicClipPath">
          <rect x="9" y="2.5" width="6" height="12" rx="3" />
        </clipPath>
      </defs>
      <rect x="9" y="2.5" width="6" height="12" rx="3" fill="none" stroke={color} strokeWidth="1.6" />
      <rect x="9" y="2.5" width="6" height="12" rx="3" fill={color} clipPath="url(#dvcMicClipPath)" />
      <rect ref={fillRef} x="9" y="14.5" width="6" height="0" fill={color} clipPath="url(#dvcMicClipPath)" />
      <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3.5" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" />
    </svg>;
}
function LoadingView() {
  const t = theme;
  return <div className="dvc-loading">
      <div className="dvc-loading-stage" style={{ width: t.size.logoDiscLoading * 3, height: t.size.logoDiscLoading * 3 }}>
        <div className="dvc-ripple" style={{ borderColor: t.colors.ripple3, animationDelay: "0s" }} />
        <div className="dvc-ripple" style={{ borderColor: t.colors.ripple2, animationDelay: "0.5s" }} />
        <div className="dvc-ripple" style={{ borderColor: t.colors.ripple1, animationDelay: "1s" }} />
        <LogoDisc size={t.size.logoDiscLoading} />
      </div>
    </div>;
}
function MainView({ phase, levelRef, onInterrupt }) {
  const t = theme;
  const listening = phase === PHASE.LISTENING;
  const thinking = phase === PHASE.THINKING;
  const answering = phase === PHASE.ANSWERING;
  const showBubble = thinking || answering;
  return <div className="dvc-main">
      <div className="dvc-logo-wrap">
        <LogoDisc size={t.size.logoDiscState} />
        {showBubble && <div className="dvc-bubble">
            {answering && [0, 1, 2].map((i) => <span key={i} className="dvc-bubble-dot" style={{ background: t.colors.dotBlue, width: t.size.bubbleDots, height: t.size.bubbleDots, animationDelay: i * 0.18 + "s" }} />)}
          </div>}
      </div>

      <div className="dvc-indicator" style={{ height: t.size.bars.h }}>
        {listening ? <VolumeBars levelRef={levelRef} /> : !thinking && !answering && <>
              {[0, 1, 2].map((i) => <span key={i} className="dvc-dot" style={{ width: t.size.dots, height: t.size.dots, background: t.colors.indicator }} />)}
            </>}
      </div>

      {
    /* 状态文字 / 打断行 同一行位（同高，垂直居中） */
  }
      <div className="dvc-status-row">
        {thinking || answering ? <div className="dvc-interrupt" onClick={onInterrupt} style={{ gap: t.layout.interrupt.gap }}>
            <IconInterrupt size={t.layout.interrupt.iconSize} color={t.colors.textGray} />
            <span style={{ color: t.colors.textGray, fontSize: t.layout.interrupt.fontSize }}>{brand.interruptLabel}</span>
          </div> : <div className="dvc-status" style={{ color: t.colors.textGray }}>
            {listening ? brand.listeningHint : brand.idleHint}
          </div>}
      </div>
    </div>;
}
function VolumeBars({ levelRef }) {
  const t = theme;
  const refs = [useRef(null), useRef(null), useRef(null)];
  useEffect(() => {
    let raf;
    const states = [0, 0, 0];
    const t0 = performance.now();
    const mult = [0.85, 1, 0.85];
    const tick = () => {
      const target = levelRef.current;
      const time = (performance.now() - t0) / 1e3;
      states.forEach((s, i) => {
        const factor = 0.55 + 0.45 * Math.abs(Math.sin(time * 2.6 + i * 2.1));
        const t_i = target * factor;
        states[i] += (t_i - states[i]) * (0.3 + i * 0.12);
        const r = refs[i].current;
        if (r) r.style.height = Math.max(t.size.dots, t.size.dots + states[i] * (t.size.bars.h - t.size.dots) * mult[i]) + "px";
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [levelRef]);
  return <>
      {[0, 1, 2].map((i) => <span key={i} ref={refs[i]} className="dvc-bar" style={{ width: t.size.bars.w, background: t.colors.indicator, height: t.size.dots }} />)}
    </>;
}
function SubtitleView({ conv, onCopyLine }) {
  const t = theme;
  const bodyRef = useRef(null);
  const stickRef = useRef(true);
  const onScroll = () => {
    const el = bodyRef.current;
    if (!el) return;
    stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 10;
  };
  useEffect(() => {
    const el = bodyRef.current;
    if (el && stickRef.current) el.scrollTop = el.scrollHeight;
  }, [conv]);
  let lastBotIdx = -1;
  for (let i = conv.length - 1; i >= 0; i--) {
    if (conv[i].role === "bot") {
      lastBotIdx = i;
      break;
    }
  }
  return <div className="dvc-subtitle">
      <div className="dvc-subtitle-head">
        <span className="dvc-mini-avatar" style={{ width: t.size.miniAvatar, height: t.size.miniAvatar }}>
          <TravelAvatar size={t.size.miniAvatar} radius="50%" imgPct="70%" />
        </span>
      </div>

      <div className="dvc-subtitle-body" ref={bodyRef} onScroll={onScroll}>
        {conv.length === 0 ? <div className="dvc-subtitle-empty">
            <IconQuote size={26} color={t.colors.textGray} />
            <div style={{ color: t.colors.textGray }}>{brand.subtitleEmpty}</div>
          </div> : conv.map(
    (m, idx) => m.role === "user" ? <div key={idx} className="dvc-msg-user" style={{ background: t.colors.bubbleUserBg, color: t.colors.bubbleUserText }}>
                {m.text}
              </div> : <Fragment key={idx}>
                <div className="dvc-msg-bot-wrap">
                  <div className="dvc-msg-bot" style={{ color: t.colors.textWhite }}>
                    {m.text}
                    {!m.final && <span className="dvc-caret" />}
                  </div>
                </div>
                {idx === lastBotIdx && <div className="dvc-copy-inline" style={{ color: t.colors.textGray }} onClick={() => onCopyLine(m.text)}>
                    <IconCopy size={12} />
                    <span>复制</span>
                  </div>}
              </Fragment>
  )}
      </div>
    </div>;
}
