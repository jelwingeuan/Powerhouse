import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";

// Windows type sizes and row heights differ (prompts/powerhouse-ui-spec.md, Visual system).
document.documentElement.dataset.os = navigator.userAgent.includes("Windows") ? "windows" : "mac";
// The chrome material chrome.rs applied to this window ("vibrancy" or "mica", "acrylic" on the flyout), if any: the
// sidebar turns clear to show it (shell.css). Unset, every surface stays opaque.
const material = (window as { __PH_MATERIAL__?: string }).__PH_MATERIAL__;
if (material) document.documentElement.dataset.material = material;

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
