"use client";

import { useMemo } from "react";
import { buildResumen } from "../../../lib/resumen.mjs";
import { Icon, formatDateTime } from "../shared";

const money = (v, signed = false) => {
  const sign = v < -0.004 ? "−" : signed && v > 0.004 ? "+" : "";
  return `${sign}$${Math.abs(v).toFixed(2)}`;
};
const tone = (v) => (v > 0.004 ? "ok" : v < -0.004 ? "fail" : "");

function stateText(m) {
  if (m.state === "detenido") return "Detenido";
  if (m.state === "sin_datos") return "Todavía sin señales";
  if (m.state === "callado") return `Sin señales desde ${new Date(m.last).toLocaleDateString("es-ES", { day: "numeric", month: "long" })}`;
  const closed = m.wins + m.losses;
  const record = closed ? `${m.wins} ganadas, ${m.losses} perdidas` : "Nada cerrado todavía";
  return m.open ? `${record} · ${m.open} ${m.open === 1 ? "abierta" : "abiertas"}` : record;
}

// Barra desde el saldo inicial: a la derecha si gana, a la izquierda si pierde.
function Delta({ ratio, scale, sign }) {
  const width = `${Math.min(1, Math.abs(ratio) / scale) * 50}%`;
  return (
    <span className="delta" aria-hidden="true">
      {ratio !== 0 && <span className={`delta-fill ${sign}`} style={{ width, [ratio > 0 ? "left" : "right"]: "50%" }} />}
      <span className="delta-zero" />
    </span>
  );
}

export default function ResumenTab({ data, onOpen }) {
  const { total, modules, attention, open, scale } = useMemo(() => buildResumen(data), [data]);
  const headline = !total.modules ? "No hay saldos para mostrar"
    : total.change > 0.004 ? `Vas ganando ${money(total.change)}`
    : total.change < -0.004 ? `Vas perdiendo ${money(Math.abs(total.change))}`
    : "Estás igual que al empezar";

  return (
    <>
      <section className="verdict">
        <h2 className={tone(total.change)}>{headline}</h2>
        {total.modules > 0 && (
          <p>Saldo {money(total.balance)} de {money(total.start)} iniciales. Es dinero simulado.</p>
        )}
      </section>

      {attention.length > 0 && (
        <ul className="attention" role="status">
          {attention.map((a) => (
            <li key={a.text} className={a.tone}>
              <Icon name="alert" />
              <span>{a.text}</span>
              {a.tab && <button type="button" className="link-toggle" onClick={() => onOpen(a.tab)}>Ver</button>}
            </li>
          ))}
        </ul>
      )}

      <section className="card modules" aria-label="Saldo por módulo">
        {modules.map((m) => (
          <button type="button" key={m.id} className={`module state-${m.state}`} onClick={() => onOpen(m.id)}>
            <span className="module-name">
              <strong>{m.name}</strong>
              <small>{stateText(m)}</small>
            </span>
            {m.balance !== null ? <Delta ratio={m.change / m.start} scale={scale} sign={tone(m.change)} /> : <span />}
            <span className="module-money">
              <strong>{m.balance !== null ? money(m.balance) : "—"}</strong>
              {m.balance !== null
                ? <small className={tone(m.change)}>{money(m.change, true)}</small>
                : <small>{m.start === null ? "sin saldo propio" : "no cargó"}</small>}
            </span>
          </button>
        ))}
        <p className="modules-note">La raya central es el saldo inicial. Ganadas y perdidas: de las últimas 20 cerradas.</p>
      </section>

      <section className="card">
        <h2>Abierto ahora</h2>
        {open.length === 0 ? (
          <p className="empty">No hay operaciones abiertas. Cuando el bot abra una, aparece aquí y te llega a Telegram.</p>
        ) : (
          <ul className="open-list">
            {open.slice(0, 8).map((o) => (
              <li key={o.key}>
                <button type="button" onClick={() => onOpen(o.tab)}>
                  <span>{o.label}</span>
                  <small>{o.module}{o.ts ? `, desde ${formatDateTime(new Date(o.ts))}` : ""}</small>
                </button>
              </li>
            ))}
          </ul>
        )}
        {open.length > 8 && <p className="modules-note">Y {open.length - 8} más en sus pestañas.</p>}
      </section>
    </>
  );
}
