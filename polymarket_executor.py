"""
Ejecutor de Polymarket — Fase 1 (paper trading realista).

Comparte la misma lógica de sizing, checks de liquidez/slippage y fees
que usará el modo live. Solo cambia el último paso:
  - paper  → simula el fill contra el book actual
  - live   → (futuro) firma y posta la orden en la CLOB

Historial separado vía is_paper en polymarket_signals.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from polymarket_fees import fee_per_share

log = logging.getLogger("polymarket_executor")


class PolymarketExecutor:
    def __init__(self, config, client, db=None):
        self.config = config
        self.client = client
        self.db = db

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def execute_signal(self, signal: dict, token_id: str, book_snapshot: Optional[dict] = None) -> dict:
        """
        Intenta ejecutar una señal (paper o live según config).

        Returns:
            dict con al menos:
              status: "filled" | "rejected" | "skipped" | "error"
              mode: "paper" | "live"
              reason: str (si rejected/skipped/error)
              fill_price, shares, stake_dollars, fee_usd (si filled)
        """
        is_live = bool(getattr(self.config, "POLYMARKET_LIVE_TRADING", False))
        paper_enabled = bool(getattr(self.config, "POLYMARKET_PAPER_TRADING", True))

        if is_live:
            # Fase 1: live todavía no implementado (requiere private key + SDK).
            return {
                "status": "skipped",
                "mode": "live",
                "reason": "POLYMARKET_LIVE_TRADING=true pero la ejecución on-chain aún no está implementada en Fase 1",
            }

        if not paper_enabled:
            return {
                "status": "skipped",
                "mode": "paper",
                "reason": "POLYMARKET_PAPER_TRADING=false — no se simula ni se opera",
            }

        return self._execute_paper(signal, token_id, book_snapshot)

    # ------------------------------------------------------------------
    # Paper path
    # ------------------------------------------------------------------

    def _execute_paper(self, signal: dict, token_id: str, book_snapshot: Optional[dict]) -> dict:
        tp = signal.get("trade_plan") or {}
        entry_ref = float(tp.get("entry") or 0)
        if entry_ref <= 0:
            return {"status": "rejected", "mode": "paper", "reason": "trade_plan.entry inválido"}

        # Límites de posiciones abiertas (solo paper)
        max_open = int(getattr(self.config, "POLYMARKET_MAX_OPEN_POSITIONS", 3))
        if self.db is not None and max_open > 0:
            open_n = self.db.count_open_polymarket_positions(is_paper=True)
            if open_n >= max_open:
                return {
                    "status": "rejected",
                    "mode": "paper",
                    "reason": f"Máximo de posiciones paper abiertas alcanzado ({open_n}/{max_open})",
                }

        # Book
        snap = book_snapshot
        if snap is None and token_id:
            try:
                snap = self.client.fetch_order_book_snapshot(token_id)
            except Exception as e:
                log.warning(f"No se pudo obtener book para paper fill: {e}")
                snap = None

        fill = self._simulate_fill(entry_ref, snap)
        if fill["status"] != "ok":
            return {"status": "rejected", "mode": "paper", "reason": fill["reason"]}

        fill_price = fill["fill_price"]
        max_usd = float(getattr(self.config, "POLYMARKET_MAX_POSITION_USD", 1.0))
        min_usd = float(getattr(self.config, "POLYMARKET_MIN_POSITION_USD", 0.5))

        # Size en shares: stake / price
        stake = max_usd
        shares = stake / fill_price if fill_price > 0 else 0.0
        # Redondeo conservador a 2 decimales (Polymarket suele permitir fracciones)
        shares = round(shares, 2)
        if shares <= 0:
            return {"status": "rejected", "mode": "paper", "reason": "shares calculadas <= 0"}

        actual_stake = round(shares * fill_price, 4)
        if actual_stake < min_usd * 0.9:
            return {
                "status": "rejected",
                "mode": "paper",
                "reason": f"Stake resultante ${actual_stake:.2f} por debajo del mínimo ${min_usd}",
            }

        # Fee taker en entrada (misma fórmula que el tracking)
        fee_rate = float(getattr(self.config, "POLYMARKET_TAKER_FEE_RATE", 0.05) or 0)
        fee_usd = fee_per_share(fill_price, fee_rate) * shares

        log.info(
            f"[PAPER] FILL {signal['direction']} {shares} shares @ {fill_price:.4f} "
            f"(stake ${actual_stake:.2f}, fee ${fee_usd:.4f}) — {signal['market']['question'][:50]}"
        )

        return {
            "status": "filled",
            "mode": "paper",
            "fill_price": fill_price,
            "shares": shares,
            "stake_dollars": actual_stake,
            "fee_usd": round(fee_usd, 6),
            "slippage_pct": fill.get("slippage_pct"),
            "best_ask": fill.get("best_ask"),
            "best_bid": fill.get("best_bid"),
        }

    def _simulate_fill(self, entry_ref: float, snap: Optional[dict]) -> dict:
        """
        Simula un fill de compra (siempre compramos el outcome YES o NO).

        Usa best_ask del book si está disponible. Rechaza si:
          - no hay book / no hay ask
          - slippage vs entry_ref supera POLYMARKET_MAX_SLIPPAGE_PCT
          - liquidez del ask es insuficiente (opcional)
        """
        max_slip = float(getattr(self.config, "POLYMARKET_MAX_SLIPPAGE_PCT", 0.03))

        if not snap or snap.get("best_ask") is None:
            # Fallback: asumir fill al precio de la señal (peor realismo, pero no bloquea)
            log.warning("Paper fill sin book — usando entry de la señal como fill_price")
            return {
                "status": "ok",
                "fill_price": round(entry_ref, 4),
                "slippage_pct": 0.0,
                "best_ask": None,
                "best_bid": None,
            }

        best_ask = float(snap["best_ask"])
        best_bid = snap.get("best_bid")
        best_bid = float(best_bid) if best_bid is not None else None

        if best_ask <= 0 or best_ask >= 1:
            return {"status": "reject", "reason": f"best_ask inválido ({best_ask})"}

        slippage = (best_ask - entry_ref) / entry_ref if entry_ref > 0 else 0.0
        if slippage > max_slip:
            return {
                "status": "reject",
                "reason": (
                    f"Slippage {slippage*100:.2f}% > máximo {max_slip*100:.1f}% "
                    f"(entry {entry_ref:.3f} → ask {best_ask:.3f})"
                ),
            }

        # Liquidez mínima en el ask (si el snapshot la trae)
        min_liq = float(getattr(self.config, "POLYMARKET_MIN_ENTRY_LIQUIDITY", 500.0) or 0)
        ask_size = snap.get("ask_size") or snap.get("best_ask_size")
        if min_liq > 0 and ask_size is not None:
            try:
                notional = float(ask_size) * best_ask
                if notional < min_liq:
                    return {
                        "status": "reject",
                        "reason": f"Liquidez en ask insuficiente (${notional:.0f} < ${min_liq:.0f})",
                    }
            except (TypeError, ValueError):
                pass

        return {
            "status": "ok",
            "fill_price": round(best_ask, 4),
            "slippage_pct": round(slippage, 6),
            "best_ask": best_ask,
            "best_bid": best_bid,
        }
