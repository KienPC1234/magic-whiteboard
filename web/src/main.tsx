import React from "react";
import ReactDOM from "react-dom/client";
import "katex/dist/katex.min.css";
import "../../visualization-engine/core/studio-tokens.css";
import "./index.css";
import "./studio.css";
import App from "./App";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
