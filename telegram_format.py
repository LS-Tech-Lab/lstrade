"""Formato común de los mensajes de Telegram.

Todos siguen el mismo orden, para leerlos sin pensar:
  1. qué pasó (emoji + frase en negrita) · módulo
  2. sobre qué (mercado o par)
  3. cuánto dinero y a qué precio
  4. saldo, enlace o lo que haya que hacer
"""


def safe(text, limit=90):
    """Texto externo (preguntas de mercado) sin caracteres que rompan el Markdown."""
    t = " ".join(str(text or "").split())
    for ch in "*_`[":
        t = t.replace(ch, " ")
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


def money(value, signed=False):
    """'$1,234.50'; con signo: '+$0.57' / '−$0.40'."""
    if value is None:
        return "—"
    sign = ""
    if signed:
        sign = "+" if value > 0.004 else "−" if value < -0.004 else ""
    elif value < 0:
        sign = "−"
    return f"{sign}${abs(value):,.2f}"


def cents(price):
    """Precio de un contrato de predicción: 0.634 → '63¢'."""
    return "—" if price is None else f"{price * 100:.0f}¢"


def message(emoji, headline, module, *lines, bold=True):
    """Arma el mensaje; las líneas vacías o None se omiten."""
    head = f"*{headline}*" if bold else headline
    return "\n".join([f"{emoji} {head} · {module}"] + [str(x) for x in lines if x])


def result(pnl, module, subject, *lines, balance=None, bold=True):
    """Cierre de cualquier operación: primero cuánto se ganó o perdió."""
    if pnl is None:
        emoji, headline = "⚪", "Cerrada"
    elif pnl > 0.004:
        emoji, headline = "✅", f"Ganaste {money(pnl)}"
    elif pnl < -0.004:
        emoji, headline = "🛑", f"Perdiste {money(abs(pnl))}"
    else:
        emoji, headline = "⚪", "Quedaste igual"
    saldo = f"Saldo: {money(balance)}" if balance is not None else None
    return message(emoji, headline, module, subject, *lines, saldo, bold=bold)


def balance_of(db, module):
    """Saldo del módulo si la base lo puede dar; nunca interrumpe un aviso."""
    try:
        value = db.last_equity(module)
        return float(value) if value is not None else None
    except Exception:
        return None
