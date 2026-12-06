import React from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import App from "./App.jsx";
import { boot, state, token, refresh } from "./store.js";

createRoot(document.getElementById("root")).render(<App />);
boot();

/* поллинг /api/state каждые 15 с, пока открыт кабинет */
setInterval(() => { if (state.screen === "app" && token) refresh().catch(() => {}); }, 15000);
