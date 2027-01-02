// Para fills paper, las estadísticas usan la compra real y la salida neta de comisiones.
export function netPaperRow(r) {
  if (r.execution_mode !== "paper" || r.pnl_dollars == null || !r.shares || !r.fill_price) return r;
  return {
    ...r,
    signal_entry: r.entry,
    signal_exit_price: r.exit_price,
    entry: r.fill_price,
    exit_price: r.fill_price + r.pnl_dollars / r.shares,
  };
}

export const isUnfilled = (r) => r.execution_mode === "rejected";
