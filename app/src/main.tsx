import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";

// Windows type sizes and row heights differ (prompts/powerhouse-ui-spec.md, Visual system).
document.documentElement.dataset.os = navigator.userAgent.includes("Windows") ? "windows" : "mac";

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
