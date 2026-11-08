import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
let root = null;
let container = null;
function mount() {
  if (root) return;
  container = document.createElement("div");
  container.id = "dsh-voice-card-root";
  if (!window.__DSH_VOICE_HOST__?.embedded) container.classList.add("dvc-preview");
  document.body.appendChild(container);
  root = createRoot(container);
  root.render(<App />);
}
mount();
export function openVoiceCall(conversationId) {
  window.__DSH_VOICE_PENDING__ = conversationId;
  mount();
  window.dispatchEvent(new CustomEvent("dsh-voice-open", { detail: { conversationId } }));
}
export function disposeVoiceCall() {
  root?.unmount();
  root = null;
  container?.remove();
  container = null;
  delete window.__DSH_VOICE_PENDING__;
}
window.__DSH_VOICE_CARD__ = { openVoiceCall, disposeVoiceCall };
