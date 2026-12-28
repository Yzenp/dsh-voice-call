window.__ModuleLoader__.load({
  id: "dsh-voice-card-v2",
  factory: (require) => {
    var module = { exports: {} };
    var exports = module.exports;
    Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });
    const React = require("react");
    let UI = {};
    try {
      UI = require("@deepseek-ai/dsh-client-ui-primitives");
    } catch (e) {
      console.warn("[dsh-voice-card-v2] host UI unavailable:", String(e.message || e));
    }
    var LS_KEY = "dsh-voice-card-settings";
    var EFFORT_OPTIONS = [
      { value: "none", label: "极速（none，不思考）" },
      { value: "low", label: "快（low）" },
      { value: "medium", label: "均衡（medium）" },
      { value: "high", label: "聪明（high，默认）" }
    ];
    var VOICE_OPTIONS = [
      { value: "冰糖", label: "冰糖（默认）" },
      { value: "茉莉", label: "茉莉" },
      { value: "苏打", label: "苏打" },
      { value: "白桦", label: "白桦" }
    ];
    var VAD_OPTIONS = [
      // 语义纠正（夜2-L1-3 2026-09-11）：此值映射 pipecat user_turn_stop_timeout——智能判停
      // (SmartTurn v3) 模型未决时的兜底等待，不是 VAD 静默阈值（VADParams.stop_secs=0.2 固定）。
      // 日常判停由模型负责；调小=更爱接话，调大=更耐心等你说完。
      { value: "0.6", label: "爱接话（兜底 0.6s）" },
      { value: "0.8", label: "标准（兜底 0.8s，默认）" },
      { value: "1.0", label: "耐心（兜底 1.0s）" },
      { value: "1.2", label: "很耐心（兜底 1.2s）" }
    ];
    var LENGTH_OPTIONS = [
      { value: "concise", label: "简洁（默认）" },
      { value: "balanced", label: "适中" },
      { value: "rich", label: "详细（最长约一分半钟）" }
    ];
    var FALLBACK_SCHEMA = [
      { key: "llm_effort", label: "回答风格", type: "enum", options: EFFORT_OPTIONS, default: "high", scope: "runtime" },
      { key: "voice", label: "音色", type: "enum", options: VOICE_OPTIONS, default: "冰糖", scope: "runtime" },
      { key: "length_style", label: "回答长度", type: "enum", options: LENGTH_OPTIONS, default: "concise", scope: "runtime" },
      {
        key: "vad_stop",
        label: "判停兜底等待（下次通话生效，日常判停由智能模型负责）",
        type: "enum",
        options: VAD_OPTIONS,
        default: "0.8",
        scope: "construct"
      },
      { key: "websearch_enabled", label: "联网搜索（web_search/web_fetch 工具）", type: "enum", options: [{ value: "0", label: "关闭" }, { value: "1", label: "开" }], default: "0", scope: "construct" }
    ];
    function readSettings() {
      try {
        return JSON.parse(localStorage.getItem(LS_KEY) || "{}") || {};
      } catch (e) {
        return {};
      }
    }
    var SETTINGS_EVENT = "dsh-voice-card-settings-changed";
    function emitSettingsChanged(next) {
      try {
        window.dispatchEvent(new CustomEvent(SETTINGS_EVENT, { detail: next }));
      } catch (e) {
      }
    }
    function VoiceSettingsPanel() {
      var settingsState = React.useState(readSettings);
      var settings = settingsState[0];
      var setSettings = settingsState[1];
      const [developer, setDeveloper] = React.useState(() => {
        try {
          return localStorage.getItem("dsh-voice-card-developer") === "1";
        } catch {
          return false;
        }
      });
      const toggleDeveloper = () => setDeveloper((value) => {
        const next = !value;
        try {
          localStorage.setItem("dsh-voice-card-developer", next ? "1" : "0");
        } catch {
        }
        return next;
      });
      const basicKeys = /* @__PURE__ */ new Set(["voice", "length_style", "websearch_enabled", "memory_enabled"]);
      const labels = { voice: "音色", length_style: "回答长度", websearch_enabled: "联网搜索", memory_enabled: "跨通话记忆", stt_provider: "识别引擎", stt_language: "识别语言", llm_effort: "推理强度", vad_stop: "接话等待", system_prompt: "说话方式", talker_enabled: "提前接话", route_gear: "推理路由", tool_ack_enabled: "查询提示语", interrupt_feedback_enabled: "保留打断上下文", memory_retrieval_enabled: "按话题回忆" };
      const cleanLabel = (text) => String(text || "").replace(/（[^）]*）|\([^)]*\)/g, "").trim();
      var update = function(key, value) {
        setSettings(function(prev) {
          var next = Object.assign({}, prev, Object.fromEntries([[key, value]]));
          try {
            localStorage.setItem(LS_KEY, JSON.stringify(next));
          } catch (e) {
          }
          emitSettingsChanged(next);
          return next;
        });
      };
      var schemaState = React.useState(null);
      var schema = schemaState[0];
      var setSchema = schemaState[1];
      var voicesState = React.useState(null);
      var voices = voicesState[0];
      var setVoices = voicesState[1];
      React.useEffect(function() {
        fetch("/dsh-voice-card/settings", { cache: "no-store" }).then(function(r) {
          return r.json();
        }).then(function(d) {
          if (d && d.ok && Array.isArray(d.settings) && d.settings.length) setSchema(d.settings);
          else setSchema(FALLBACK_SCHEMA);
        }).catch(function() {
          setSchema(FALLBACK_SCHEMA);
        });
        fetch("/dsh-voice-card/voices", { cache: "no-store" }).then(function(r) {
          return r.json();
        }).then(function(d) {
          if (d && d.ok && Array.isArray(d.voices) && d.voices.length) setVoices(d.voices);
        }).catch(function() {
        });
      }, []);
      var modelsState = React.useState(null);
      var models = modelsState[0];
      var setModels = modelsState[1];
      var modelsBusyState = React.useState(false);
      var modelsBusy = modelsBusyState[0];
      var setModelsBusy = modelsBusyState[1];
      var loadModels = function(refresh) {
        setModelsBusy(true);
        fetch("/dsh-voice-card/models" + (refresh ? "?refresh=1" : ""), { cache: "no-store" }).then(function(r) {
          return r.json();
        }).then(function(d) {
          setModels(d || null);
        }).catch(function() {
          setModels(null);
        }).finally(function() {
          setModelsBusy(false);
        });
      };
      React.useEffect(function() {
        if (developer) loadModels(false);
      }, [developer]);
      var rowStyle = { display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16, padding: "10px 0", borderBottom: "1px solid rgba(128,128,128,0.18)" };
      var selectStyle = { minWidth: 180 };
      var row = function(label, key, options) {
        return React.createElement(
          "label",
          { key, style: rowStyle },
          React.createElement("span", null, label),
          React.createElement(
            "select",
            {
              value: settings[key] == null ? (schema || FALLBACK_SCHEMA).find((item) => item.key === key)?.default ?? options[0].value : settings[key],
              onChange: function(e) {
                update(key, e.target.value);
              },
              style: selectStyle
            },
            options.map(function(o) {
              return React.createElement("option", { key: o.value, value: o.value }, cleanLabel(o.label));
            })
          )
        );
      };
      var modelOptions = [{ value: "auto", label: "自动选择" }].concat(
        (models && models.models || []).map(function(m) {
          var suffix = m.available ? "可用" : "失效（" + String(m.detail || "探测失败").slice(0, 40) + "）";
          return { value: m.id, label: m.id + " · " + suffix };
        })
      );
      var modelRow = React.createElement(
        "div",
        { key: "model", style: { padding: "12px 0", borderBottom: "1px solid rgba(128,128,128,0.18)" } },
        React.createElement(
          "div",
          { style: { display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16 } },
          React.createElement("span", null, "模型"),
          React.createElement(
            UI.Button,
            {
              type: "button",
              disabled: modelsBusy,
              onClick: function() {
                loadModels(true);
              },
              style: { fontSize: 12, opacity: 0.75, cursor: "pointer" }
            },
            modelsBusy ? "正在检查…" : "刷新"
          )
        ),
        React.createElement(
          "div",
          { style: { marginTop: 6 } },
          React.createElement(
            "select",
            {
              value: settings.model || "auto",
              onChange: function(e) {
                update("model", e.target.value);
              },
              style: { width: "100%", boxSizing: "border-box" }
            },
            modelOptions.map(function(o) {
              return React.createElement("option", { key: o.value, value: o.value }, cleanLabel(o.label));
            })
          )
        ),
        React.createElement(
          "div",
          { style: { opacity: 0.6, fontSize: 12, marginTop: 4 } },
          models && models.current ? "当前模型 · " + models.current : null
        )
      );
      var promptRow = React.createElement(
        "div",
        { key: "system_prompt", style: { padding: "12px 0", borderBottom: "1px solid rgba(128,128,128,0.18)" } },
        React.createElement(
          "div",
          { style: { display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 } },
          React.createElement("span", null, "说话方式"),
          React.createElement(
            UI.Button,
            {
              type: "button",
              onClick: function() {
                update("system_prompt", "");
              },
              style: { fontSize: 12, opacity: 0.7, cursor: "pointer" }
            },
            "恢复默认"
          )
        ),
        React.createElement("textarea", {
          value: settings.system_prompt || "",
          onChange: function(e) {
            update("system_prompt", e.target.value);
          },
          placeholder: "描述你喜欢的说话方式",
          rows: 5,
          style: { width: "100%", boxSizing: "border-box", fontFamily: "inherit", fontSize: 13, lineHeight: 1.6, resize: "vertical" }
        })
      );
      function MemoryBlock(props) {
        var settings2 = props.settings;
        var update2 = props.update;
        var listState = React.useState(null);
        var list = listState[0];
        var setList = listState[1];
        var load = function() {
          fetch("/dsh-voice-card/memory", { cache: "no-store" }).then(function(r) {
            return r.json();
          }).then(function(d) {
            setList(d && d.entries ? d.entries : []);
          }).catch(function() {
            setList([]);
          });
        };
        var del = function(i) {
          fetch("/dsh-voice-card/memory/delete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ index: i })
          }).then(function() {
            load();
          }).catch(function() {
          });
        };
        var clearAll = function() {
          if (!window.confirm("确定清空全部跨通话记忆？此操作不可恢复。")) return;
          if (!window.confirm("再次确认：真的要清空所有记忆吗？")) return;
          fetch("/dsh-voice-card/memory/clear", { method: "POST" }).then(function() {
            load();
          }).catch(function() {
          });
        };
        return React.createElement(
          "div",
          { key: "memory_enabled", style: { padding: "12px 0", borderBottom: "1px solid rgba(128,128,128,0.18)" } },
          React.createElement(
            "div",
            { style: rowStyle },
            React.createElement("span", null, "跨通话记忆"),
            React.createElement(
              "select",
              {
                value: settings2.memory_enabled == null ? "0" : settings2.memory_enabled,
                onChange: function(e) {
                  update2("memory_enabled", e.target.value);
                },
                style: selectStyle
              },
              React.createElement("option", { key: "0", value: "0" }, "关闭"),
              React.createElement("option", { key: "1", value: "1" }, "开启")
            )
          ),
          React.createElement(
            "div",
            { style: { marginTop: 6, fontSize: 12, opacity: 0.7 } },
            "在本机保存摘要，供下次通话使用。"
          ),
          React.createElement(
            "div",
            { style: { marginTop: 8, display: "flex", gap: 8 } },
            React.createElement(
              UI.Button,
              { type: "button", onClick: load, style: { fontSize: 12, cursor: "pointer" } },
              list === null ? "查看记忆" : "刷新 · " + list.length + " 条"
            ),
            list && list.length > 0 ? React.createElement(UI.Button, { type: "button", onClick: clearAll, style: { fontSize: 12, cursor: "pointer", color: "#c0392b" } }, "一键清空…") : null
          ),
          list && list.length > 0 ? React.createElement(
            "ol",
            { style: { margin: "8px 0 0", paddingLeft: 20, fontSize: 12, lineHeight: 1.8 } },
            list.map(function(e, i) {
              return React.createElement(
                "li",
                { key: i },
                React.createElement("span", null, (e.summary || "") + "（" + String(e.ts || "").slice(0, 16) + "）"),
                React.createElement(UI.Button, {
                  type: "button",
                  onClick: function() {
                    del(i);
                  },
                  style: { marginLeft: 8, fontSize: 11, cursor: "pointer", opacity: 0.7 }
                }, "删")
              );
            })
          ) : null
        );
      }
      var schemaRows = (schema || FALLBACK_SCHEMA).filter((item) => item.key !== "demo_flag" && (developer || basicKeys.has(item.key))).sort((a, b) => {
        const order = ["voice", "length_style", "websearch_enabled", "memory_enabled"];
        return (order.includes(a.key) ? order.indexOf(a.key) : 99) - (order.includes(b.key) ? order.indexOf(b.key) : 99);
      }).map(function(item) {
        var labelSuffix = "";
        if (item.type === "model") return modelRow;
        if (item.type === "text") return promptRow;
        if (item.type === "memory") return React.createElement(MemoryBlock, { key: "memory", settings, update });
        if (item.type === "enum" && Array.isArray(item.options) && item.options.length) {
          if (item.key === "voice" && voices && voices.length) {
            return row(labels[item.key] || cleanLabel(item.label), item.key, voices.map(function(v) {
              return { value: v, label: v };
            }));
          }
          return row(labels[item.key] || cleanLabel(item.label), item.key, item.options);
        }
        return null;
      }).filter(Boolean);
      return React.createElement(
        "div",
        { style: { maxWidth: 560, fontSize: 14, lineHeight: 1.7 } },
        React.createElement(
          "div",
          { className: "dvc-developer-toggle" },
          React.createElement("p",null,"设置自动保存在本机。恢复时请重新选择原值。开启联网会发送搜索词，开启记忆会保存摘要。"),
          React.createElement("label", null, "开发者选项", React.createElement("input", { type: "checkbox", role: "switch", checked: developer, onChange: toggleDeveloper, "aria-label": "开发者选项" }))
        ),
        schema ? schemaRows : React.createElement("p", { style: { opacity: 0.6 } }, "正在加载…"),
        React.createElement(
          "p",
          { style: { opacity: 0.6, fontSize: 12, marginTop: 12 } },
          developer ? "识别与接话等待的调整在重新通话后生效。" : null
        )
      );
    }
    let bundlePromise;
    function loadCard() {
      if (!bundlePromise) bundlePromise = fetch("/dsh-voice-card/ui").then((r) => {
        if (!r.ok) throw new Error("无法加载语音卡片资源");
        return r.json();
      }).then((ui) => {
        if (!ui.ok) throw new Error(ui.reason || "语音卡片尚未构建");
        for (const href of ui.styles) {
          if (!document.querySelector('link[data-voice-style="' + href + '"]')) {
            const link = document.createElement("link");
            link.rel = "stylesheet";
            link.href = href;
            link.dataset.voiceStyle = href;
            document.head.appendChild(link);
          }
        }
        return import(ui.entry).then(() => {
          const card = window.__DSH_VOICE_CARD__;
          if (typeof card?.openVoiceCall !== "function") throw new Error("通话界面加载失败，请刷新重试");
          return card;
        });
      }).catch((e) => {
        bundlePromise = null;
        throw e;
      });
      return bundlePromise;
    }
    function CallGlyph({ settings = false }) {
      return React.createElement(
        "svg",
        { width: 18, height: 18, viewBox:'2 2 20 20',style:{display:'block',flex:'0 0 18px',width:18,height:18,minWidth:18,minHeight:18}, fill: "none", stroke: "currentColor", strokeWidth: 1.6, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true },
        settings ? React.createElement("path", { d: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M10 3h4l.6 2.4 2 .9 2.2-.7 2 3.4-1.7 1.8v2.4l1.7 1.8-2 3.4-2.2-.7-2 .9L14 21h-4l-.6-2.4-2-.9-2.2.7-2-3.4 1.7-1.8v-2.4L3.2 9l2-3.4 2.2.7 2-.9z" }) : React.createElement("path", { d: "M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z" })
      );
    }
    function HostIcon({ label, settings = false, disabled = false, onClick }) {
      return React.createElement(
        UI.Tooltip,
        { label, side: "top", portal: true },
        React.createElement(UI.Button, { type: "button", size: "sm", style:{width:28,height:28,minWidth:28,padding:0,flex:'none'}, className: "dvc-host-icon", "aria-label": label, disabled, onMouseDown: (e) => e.preventDefault(), onClick }, React.createElement(CallGlyph, { settings }))
      );
    }
    function VoiceCallEntry({ callSessionId: sessionId }) {
      const [busy, setBusy] = React.useState(false);
      const [error, setError] = React.useState("");
      return React.createElement(
        "span",
        { className: "dvc-host-actions" },
        React.createElement(HostIcon, { label: busy ? "正在准备通话" : "语音通话", disabled: busy, onClick: async () => {
          setBusy(true);
          setError("");
          try {
            window.__DSH_VOICE_HOST__ = { conversationId: sessionId || "", embedded: true };
            const card = await loadCard();
            card.openVoiceCall(sessionId || "");
          } catch (e) {
            setError(e.message);
          } finally {
            setBusy(false);
          }
        } }),
        React.createElement(HostIcon, { label: "通话设置", settings: true, onClick: () => window.dispatchEvent(new Event("dsh-voice-settings-open")) }),
        error && React.createElement("span", { role: "alert", className: "dvc-host-error" }, error)
      );
    }
    function VoiceSettingsOverlay() {
      const [open, setOpen] = React.useState(false);
      React.useEffect(() => {
        const show = () => setOpen(true);
        window.addEventListener("dsh-voice-settings-open", show);
        return () => window.removeEventListener("dsh-voice-settings-open", show);
      }, []);
      return React.createElement(UI.Modal, { open, title: "语音通话", closeLabel: "关闭", onClose: () => setOpen(false) }, React.createElement("div", { className: "dvc-host-settings" }, React.createElement(VoiceSettingsPanel)));
    }
    var inject = ["slots"];
    function apply(ctx) {
      try {
        let contribute2 = function(slot, options, component) {
          ctx.slots.inject(slot, () => {
            try {
              return ctx.slots.register(options, component);
            } catch (e) {
              console.warn("[dsh-voice-card-v2] " + slot + " registration skipped:", String(e.message || e));
              return () => {
              };
            }
          });
        };
        var contribute = contribute2;
        if (!UI.Button || !UI.Tooltip || !UI.Modal) {
          console.warn("[dsh-voice-card-v2] 原生界面组件不可用，通话入口已暂停");
          return;
        }
        if (!ctx || !ctx.slots || typeof ctx.slots.inject !== "function" || typeof ctx.slots.register !== "function") {
          console.warn("[dsh-voice-card-v2] ctx.slots 不可用，浏览器半身静默退出");
          return;
        }
        const style = document.createElement("style");
        style.dataset.plugin = "dsh-voice-card-v2";
        style.textContent = `.dvc-developer-toggle{display:flex;justify-content:flex-end;margin:0 0 12px}.dvc-developer-toggle label{display:flex;align-items:center;gap:10px;font-size:13px;color:var(--dsw-alias-label-secondary)}.dvc-developer-toggle input{accent-color:var(--dsw-alias-interactive-accent);appearance:none;position:relative;width:28px;height:16px;border:0;border-radius:999px;background:var(--dsw-alias-interactive-bg-hover-solid,#777);cursor:pointer}.dvc-developer-toggle input:before{content:"";position:absolute;left:2px;top:2px;width:12px;height:12px;border-radius:50%;background:#fff;transition:transform .15s}.dvc-developer-toggle input:checked{background:var(--dsw-alias-interactive-accent,#4d83e8)}.dvc-developer-toggle input:checked:before{transform:translateX(12px)}.dvc-developer-toggle input:focus-visible{outline:2px solid var(--dsw-alias-interactive-accent,#4d83e8);outline-offset:3px}.dvc-host-actions{display:inline-flex;align-items:center;gap:2px;flex:none}.dvc-host-actions .dvc-host-icon{display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box;flex:none;width:28px;height:28px;padding:0}.dvc-host-icon svg{max-width:none;max-height:none}.dvc-host-error{position:absolute;font-size:12px;color:var(--dsw-alias-label-error)}.dvc-host-settings select,.dvc-host-settings textarea{color:inherit;font:inherit;background:transparent;border:.5px solid var(--dsw-alias-border-l1);border-radius:6px;padding:6px 10px}.dvc-host-settings select option{background:var(--dsw-alias-background-primary,#27272a);color:var(--dsw-alias-label-primary,#eee)}.dvc-host-settings{max-height:68vh;overflow:auto;padding-right:4px}`;
        document.head.appendChild(style);
        ctx.effect?.(() => () => {
          style.remove();
          const loaded = bundlePromise;
          bundlePromise = void 0;
          loaded?.then((card) => card.disposeVoiceCall?.()).catch(() => {
          });
        });
        contribute2("conversation.input.right", {
          name: "conversation.input.right",
          id: "voice-card.call",
          inject: (sessionId) => ({ callSessionId: sessionId })
        }, VoiceCallEntry);
        contribute2("shell.overlay", { name: "shell.overlay", id: "voice-card.settings" }, VoiceSettingsOverlay);
      } catch (e) {
        console.warn("[dsh-voice-card-v2] 设置页注册失败（已降级，不影响 DSH）:", String(e && e.message || e).slice(0, 160));
      }
    }
    exports.inject = inject;
    exports.apply = apply;
    return module.exports;
  }
});
