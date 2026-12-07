import React from "react";
import { toasts, useStore } from "../store.js";

export default function Toasts() {
  useStore();
  return (
    <div id="toastroot" aria-live="polite">
      {toasts.map((t) => <div className={"toast" + (t.isErr ? " err" : "")} key={t.id}>{t.msg}</div>)}
    </div>
  );
}
