/** Tablero de totales de las órdenes/OE SELECCIONADAS en "Asignación a órdenes..."
 * (petición del usuario, homologación Agencia/Vendedor/Afiliado): Subtotal/IVA/Total
 * asignados (suma de lo que aportan las filas elegidas abajo) y la Diferencia contra el
 * Total de la factura capturado arriba — en verde si cuadra, en rojo si no (mismo
 * criterio visual que ya traía la tarjeta "Sin asignar" de FacturaAfiliadoForm). */

import { fmtMoneda } from "../format";

interface Props {
  subtotal: number;
  iva: number;
  total: number;
  /** Total de la factura (capturado arriba) menos el Total asignado. 0 = cuadra. */
  diferencia: number;
}

function Tarjeta({ label, valor, tono }: { label: string; valor: number; tono?: "ok" | "alerta" }) {
  const bg = tono === "ok" ? "var(--green-bg)" : tono === "alerta" ? "var(--red-bg)" : "var(--surface2)";
  const fg = tono === "ok" ? "var(--green-text)" : tono === "alerta" ? "var(--red-text)" : undefined;
  return (
    <div style={{ flex: 1, background: bg, borderRadius: "var(--r)", padding: "8px 11px" }}>
      <div style={{ fontSize: 10, color: fg ?? "var(--text3)", textTransform: "uppercase", letterSpacing: "0.05em" }}>
        {label}
      </div>
      <div style={{ fontFamily: "var(--mono)", fontSize: 14, fontWeight: 600, color: fg }}>{fmtMoneda(String(valor))}</div>
    </div>
  );
}

export function TableroTotalesAsignacion({ subtotal, iva, total, diferencia }: Props) {
  const cuadra = Math.abs(diferencia) < 0.01;
  return (
    <div style={{ display: "flex", gap: 8, marginBottom: 11 }}>
      <Tarjeta label="Subtotal" valor={subtotal} />
      <Tarjeta label="IVA" valor={iva} />
      <Tarjeta label="Total" valor={total} />
      <Tarjeta label="Diferencia" valor={diferencia} tono={cuadra ? "ok" : "alerta"} />
    </div>
  );
}
