"""Comisión taker de Polymarket (deportes) para el P&L simulado.

NUEVO (20/12/2026): hasta hoy el equity de Polymarket usaba R bruto (sin comisión). La
auditoría con las 7,539 señales con entry >= 0.50 resueltas por stop/target mostró
E = +0.200R bruto -> +0.107R (IC95% +/-0.024) con tasa 0.05 en entrada + stop. Ver
POLYMARKET_TAKER_FEE_RATE en config.py.

Fórmula (misma que MLB_TAKER_FEE_RATE): fee por acción = rate * p * (1 - p).
Funciones puras, sin red.
"""


def fee_per_share(price, rate):
    """Comisión taker por acción al precio `price` (0-1). 0 si rate<=0 o precio fuera de (0,1)."""
    if rate is None or rate <= 0 or price is None or not (0.0 < price < 1.0):
        return 0.0
    return rate * price * (1.0 - price)


def fee_in_r(entry, exit_price, stop_distance, rate, outcome, fee_on_target_exit=False,
             fee_on_entry=True):
    """Comisión total expresada en R.

    - Entrada: siempre taker (compra al ask real).
    - Salida por stop: taker (se vende contra el bid).
    - Salida por target: por defecto NO paga (orden límite pasiva = maker). Con
      fee_on_target_exit=True se cobra también.
    - Cierre por resolución del mercado (precio final ~0/1): la fórmula da ~0 igualmente.
    """
    if not stop_distance or stop_distance <= 0:
        return 0.0
    fee = fee_per_share(entry, rate) if fee_on_entry else 0.0
    if outcome == "stop" or (outcome == "target" and fee_on_target_exit):
        fee += fee_per_share(exit_price, rate)
    return fee / stop_distance


def net_r_multiple(entry, exit_price, stop_distance, rate, outcome, fee_on_target_exit=False):
    """R-múltiplo bruto menos comisión (sin aplicar el tope MAX_LOSS_R; eso lo hace el llamador
    DESPUÉS de restar la comisión)."""
    if not stop_distance or stop_distance <= 0:
        return None
    gross = (exit_price - entry) / stop_distance
    return gross - fee_in_r(entry, exit_price, stop_distance, rate, outcome, fee_on_target_exit)


def accounting_exit_price(level_price, observed_bid, enabled=True):
    """NUEVO (25/12/2026): precio con el que se contabiliza una salida por stop/target.

    La auditoría (404 salidas con bid observado, entrada >= 0.50) mostró que contabilizar en el
    NIVEL sobrestima el resultado: -0.109R por señal (IC95% +/-0.097); stops -1.13R peor que el nivel,
    targets +0.26R mejor. Si hay un bid observado válido (0 < bid < 1) se usa ese; si no, el nivel.
    La tabla sigue guardando el nivel en exit_price y el bid en observed_exit_bid."""
    if enabled and observed_bid is not None:
        try:
            bid = float(observed_bid)
        except (TypeError, ValueError):
            return level_price
        if 0.0 < bid < 1.0:
            return bid
    return level_price


def paper_pnl(shares, fill_price, exit_price, rate, outcome, fee_on_target_exit=False):
    """P&L en $ de un fill paper: (salida - compra) * acciones, menos comisiones."""
    fee = fee_per_share(fill_price, rate)
    if outcome == "stop" or (outcome == "target" and fee_on_target_exit):
        fee += fee_per_share(exit_price, rate)
    return shares * (exit_price - fill_price - fee)
