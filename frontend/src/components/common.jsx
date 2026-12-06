import React from "react";
import { Ic } from "../icons.jsx";
import { fmtSize } from "../utils.js";
import { downloadFile } from "../actions.js";
import { closeModal } from "../store.js";

export function FileChip({ f, removable, onRemove }) {
  return (
    <span className="filechip">
      <Ic name="file" /><span className="fname">{f.name}</span><span>{fmtSize(f.size)}</span>
      {removable ? <button type="button" data-action="rm-attach" data-id={f.id} aria-label="Убрать файл" onClick={onRemove}><Ic name="x" /></button> : null}
    </span>
  );
}

export function FileDown({ f }) {
  return (
    <button type="button" className="filechip" data-action="download-file" data-id={f.id} data-name={f.name} onClick={() => downloadFile(f.id, f.name)}>
      <Ic name="file" /><span className="fname">{f.name}</span><span>{fmtSize(f.size)}</span>
    </button>
  );
}

export function ModalHead({ title, sub }) {
  return (
    <div className="modal-head">
      <div><h2>{title}</h2>{sub ? <p className="sub">{sub}</p> : null}</div>
      <button type="button" className="xbtn" data-action="close-modal" aria-label="Закрыть" onClick={closeModal}><Ic name="x" /></button>
    </div>
  );
}

export function Empty({ icon, t, d, children }) {
  return (
    <div className="empty"><Ic name={icon} /><div className="t">{t}</div><div className="d">{d}</div>{children}</div>
  );
}
