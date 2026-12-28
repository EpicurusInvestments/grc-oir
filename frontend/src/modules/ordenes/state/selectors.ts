/** Selectores puros sobre el estado de `OrdenesContext`: contadores de sidebar, listas
 * filtradas y valores derivados (balance de spots, textos de periodo). Nada aquí muta
 * estado ni toca el DOM — son funciones de `state -> valor`, memoizables con `useMemo` en
 * cada pantalla.
 */

import { fmtFecha } from "../format";
import { findAnunciante } from "./catalogosCache";
import type { Incidencia, OrdenCliente, OrdenEstacion, PeriodoTransmisionRow, VerificacionDerivada, VerificacionDiaRow } from "../types";

export interface TotalesOC {
  /** Rollup de `OrdenEstacion.subtotal_venta` (backend, `recalcular_rollup_oc`). */
  subtotal: number;
  /** Rollup de `OrdenEstacion.subtotal_venta` de los bonificables al cliente. */
  subtotalBonificables: number;
  /** = subtotal + subtotalBonificables. Solo informativo (no se persiste): el desglose
   *  "antes de bonificar" que pide la pantalla. */
  subtotalBruto: number;
  /** = total_spots − cantidad_spots_bonificables. */
  spotsFacturables: number;
  iva: number;
  total: number;
}

/** Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): `OrdenCliente` ya
 * no captura tarifa/spots — `subtotal`/`iva`/`total`/`subtotal_spots_bonificables` son un
 * ROLLUP que calcula y persiste el backend (`recalcular_rollup_oc`) sumando las
 * `OrdenEstacion` no canceladas. Esta función SOLO lee esos valores tal cual — ya no
 * recalcula nada a partir de `precio_unitario` (congelado en 0, ver types.ts). */
export function totalesOC(oc: OrdenCliente): TotalesOC {
  const subtotal = oc.subtotal || 0;
  const subtotalBonificables = oc.subtotal_spots_bonificables || 0;
  const iva = oc.iva || 0;
  const spotsFacturables = Math.max((oc.total_spots || 0) - (oc.cantidad_spots_bonificables || 0), 0);
  return {
    subtotal,
    subtotalBonificables,
    subtotalBruto: subtotal + subtotalBonificables,
    spotsFacturables,
    iva,
    total: oc.total || 0,
  };
}

export function oiTotalSpots(oe: OrdenEstacion): number {
  // ADR-104: un día cancelado libera su cupo — mismo criterio que el backend, que
  // excluye `cancelada` de las sumas de `spots_asignados` (balance de la OC e importe).
  return oe.periodo_transmision.reduce((s, p) => (p.cancelada ? s : s + (p.spots_diarios || 0)), 0);
}

/** = oiTotalSpots − cantidad_spots_bonificables (ADR-068). Los bonificables siguen
 * contando como asignados (balance de spots de la OC sin cambios) — solo dejan de
 * cobrarse a la estación, aquí. */
export function oiSpotsFacturables(oe: OrdenEstacion): number {
  return Math.max(oiTotalSpots(oe) - (oe.cantidad_spots_bonificables || 0), 0);
}

export function oiImporte(oe: OrdenEstacion): number {
  return oiSpotsFacturables(oe) * (oe.precio_spot || 0);
}

/** = oiTotalSpots − cantidad_spots_bonificables_cliente. Lado VENTA (ver `oiSpotsFacturables`
 * para el lado COSTO) — Tarifa de Cliente por Estación, petición del usuario 2026-12-21. */
export function oiSpotsFacturablesCliente(oe: OrdenEstacion): number {
  return Math.max(oiTotalSpots(oe) - (oe.cantidad_spots_bonificables_cliente || 0), 0);
}

export interface UtilidadOE {
  /** = subtotal_venta − importe_estacion (ambos SIN IVA: el IVA es un pass-through, no
   *  utilidad). */
  montoUtilidad: number;
  /** = montoUtilidad / subtotal_venta. `0` si subtotal_venta es 0 (nada que dividir). */
  pctUtilidad: number;
}

export function utilidadOE(oe: OrdenEstacion): UtilidadOE {
  const venta = oe.subtotal_venta || 0;
  const costo = oiImporte(oe);
  const montoUtilidad = venta - costo;
  return { montoUtilidad, pctUtilidad: venta > 0 ? montoUtilidad / venta : 0 };
}

export interface TotalesPorEstacionRow {
  oe: OrdenEstacion;
  totalSpots: number;
  spotsBonificables: number;
  spotsFacturables: number;
  precioUnitario: number;
  totalSinIva: number;
  totalConIva: number;
}

/** Tabla "por Emisora" del panel de OrdenCliente (reemplaza la vieja "Distribución de
 * spots por estación" + los recuadros de totales, petición del usuario 2026-12-21):
 * una fila por OE con su propia tarifa de venta, más la fila TOTALES (suma simple; el
 * precio unitario de esa fila no aplica — cada estación puede tener uno distinto). */
export function totalesPorEstacion(oes: OrdenEstacion[]): {
  filas: TotalesPorEstacionRow[];
  totales: Omit<TotalesPorEstacionRow, "oe" | "precioUnitario">;
} {
  const filas = oes.map((oe) => ({
    oe,
    totalSpots: oiTotalSpots(oe),
    spotsBonificables: oe.cantidad_spots_bonificables_cliente || 0,
    spotsFacturables: oiSpotsFacturablesCliente(oe),
    precioUnitario: oe.precio_unitario_cliente || 0,
    totalSinIva: oe.subtotal_venta || 0,
    totalConIva: oe.total_venta || 0,
  }));
  const totales = filas.reduce(
    (acc, f) => ({
      totalSpots: acc.totalSpots + f.totalSpots,
      spotsBonificables: acc.spotsBonificables + f.spotsBonificables,
      spotsFacturables: acc.spotsFacturables + f.spotsFacturables,
      totalSinIva: acc.totalSinIva + f.totalSinIva,
      totalConIva: acc.totalConIva + f.totalConIva,
    }),
    { totalSpots: 0, spotsBonificables: 0, spotsFacturables: 0, totalSinIva: 0, totalConIva: 0 },
  );
  return { filas, totales };
}

export function oiPrimeraFecha(oe: OrdenEstacion): string {
  if (!oe.periodo_transmision.length) return "";
  return [...oe.periodo_transmision].map((p) => p.fecha).sort()[0];
}

export function oiUltimaFecha(oe: OrdenEstacion): string {
  if (!oe.periodo_transmision.length) return "";
  return [...oe.periodo_transmision].map((p) => p.fecha).sort().reverse()[0];
}

export function oiVentanaTipica(oe: OrdenEstacion): { inicio: string; termino: string } {
  const p0 = oe.periodo_transmision[0];
  return { inicio: p0?.hora_inicio ?? "", termino: p0?.hora_termino ?? "" };
}

export function oiPeriodoTexto(oe: OrdenEstacion): string {
  if (!oe.periodo_transmision.length) return "—";
  const f0 = oiPrimeraFecha(oe);
  const fN = oiUltimaFecha(oe);
  const n = oe.periodo_transmision.length;
  return f0 === fN ? `${fmtFecha(f0)} (1 día)` : `${fmtFecha(f0)} → ${fmtFecha(fN)} (${n} días)`;
}

// Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): se quita
// `balanceSpotsOC`/`BalanceSpotsOC` — comparaba `OrdenCliente.total_spots` como
// presupuesto CAPTURADO de la orden completa, que ya no existe (ahora es un rollup, no
// un tope independiente). Su único uso visual era la sección "Distribución de spots por
// estación", retirada tanto del panel de OC como del formulario de OE.

/** ¿El % capturado se aparta del default del catálogo? (mismo umbral que el prototipo). */
export function esComisionOverride(snap: number | null | undefined, defaultCatalogo: number): boolean {
  return snap != null && Math.abs(snap - defaultCatalogo) > 0.01;
}

export function oesDeOC(ordenesEstacion: OrdenEstacion[], ocId: string): OrdenEstacion[] {
  return ordenesEstacion.filter((oe) => oe.orden_id === ocId);
}

export function todasReconciliadas(oes: OrdenEstacion[]): boolean {
  return oes.length > 0 && oes.every((oe) => oe.estatus === "reales_conciliados");
}

/* ─────────────────────────────────────────────────────────────────────────────
 * Programados/Reales (Tanda 4): "lo programado efectivo" de un día es la fila de
 * `periodo_transmision` SALVO que exista un override en `horarios_programados` para esa
 * fecha — contra ESE valor se compara lo real, no contra lo asignado en crudo.
 * ───────────────────────────────────────────────────────────────────────────── */

// ADR-127: el match es por `orden_estacion_dia_id`, no por `fecha` — una OE puede tener
// 2+ filas de `periodo_transmision` con la MISMA fecha (varios spots/horarios el mismo
// día, ya permitido por el modelo); matchear por fecha aplicaba el override de una fila
// a TODAS las que compartían fecha.
export function programadoEfectivo(oe: OrdenEstacion, row: PeriodoTransmisionRow): PeriodoTransmisionRow {
  return (
    oe.horarios_programados?.find((h) => h.orden_estacion_dia_id === row.orden_estacion_dia_id) ?? row
  );
}

/** Total de spots REALES de una OI ya en 2.3 (aplica los overrides de `horarios_reales`
 * sobre el programado efectivo de cada día). Es "lo transmitido" para el cierre de la OC. */
export function totalRealDeOE(oe: OrdenEstacion): number {
  return oe.periodo_transmision.reduce((s, row) => {
    const programado = programadoEfectivo(oe, row);
    const real =
      oe.horarios_reales?.find((h) => h.orden_estacion_dia_id === row.orden_estacion_dia_id) ??
      programado;
    return s + (real.spots_diarios || 0);
  }, 0);
}

/** Suma de `monto_ajuste` de las incidencias de un conjunto de OrdenEstacion (para el
 * resumen de cierre: "ajuste neto por incidencias"). */
export function ajusteIncidenciasDeOEs(incidencias: Incidencia[], oes: OrdenEstacion[]): number {
  const ids = new Set(oes.map((oe) => oe.id));
  return incidencias.filter((i) => ids.has(i.orden_interna_id)).reduce((s, i) => s + i.monto_ajuste, 0);
}

/* ─────────────────────────────────────────────────────────────────────────────
 * Verificaciones (Tanda 5): proyección derivada de cada OI que llegó a 2.3 — ver el
 * comentario de `VerificacionDerivada` en types.ts para el porqué no es una entidad
 * persistida/mock. Reutiliza la misma noción de "programado efectivo" que Reales.
 * ───────────────────────────────────────────────────────────────────────────── */

function diaVerificacion(oe: OrdenEstacion, row: PeriodoTransmisionRow): VerificacionDiaRow {
  const programado = programadoEfectivo(oe, row);
  const real =
    oe.horarios_reales?.find((h) => h.orden_estacion_dia_id === row.orden_estacion_dia_id) ??
    programado;
  return { fecha: row.fecha, programado, real, diferenciaSpots: real.spots_diarios - programado.spots_diarios };
}

/** Proyecta una OI en 2.3 a su "Verificación" derivada (día a día, programado vs. real). */
export function verificacionDerivada(oe: OrdenEstacion): VerificacionDerivada {
  const dias = oe.periodo_transmision.map((row) => diaVerificacion(oe, row));
  return {
    ordenEstacionId: oe.id,
    folioOrdenInterna: oe.folio_orden_interna,
    fechaInicio: oiPrimeraFecha(oe),
    dias,
    totalProgramado: dias.reduce((s, d) => s + d.programado.spots_diarios, 0),
    totalReal: dias.reduce((s, d) => s + d.real.spots_diarios, 0),
    reconciliada: true,
    actualizadaEn: oe.updated_at ?? oe.created_at,
  };
}

/** Todas las verificaciones derivadas (una por cada OI que llegó a 2.3 — reales conciliados). */
export function verificacionesDerivadas(ordenesEstacion: OrdenEstacion[]): VerificacionDerivada[] {
  return ordenesEstacion.filter((oe) => oe.estatus === "reales_conciliados").map(verificacionDerivada);
}

/* ─────────────────────────────────────────────────────────────────────────────
 * Contadores de sidebar / vistas operativas.
 * ───────────────────────────────────────────────────────────────────────────── */

export interface OrdenesCounts {
  ordenesCliente: number;
  ordenesEstacion: number;
  /** Una "Verificación" (vista derivada) por cada OE que llegó a 2.3. */
  verificaciones: number;
  incidencias: number;
  pendientesAsignar: number;
  pendientesVerificar: number;
  listasCerrar: number;
  listasFacturar: number;
}

export function calcularContadores(
  ordenesCliente: OrdenCliente[],
  ordenesEstacion: OrdenEstacion[],
  totalIncidencias: number,
): OrdenesCounts {
  return {
    ordenesCliente: ordenesCliente.length,
    ordenesEstacion: ordenesEstacion.length,
    verificaciones: ordenesEstacion.filter((oe) => oe.estatus === "reales_conciliados").length,
    incidencias: totalIncidencias,
    pendientesAsignar: ordenesEstacion.filter((oe) => oe.estatus === "asignada_afiliado").length,
    pendientesVerificar: ordenesEstacion.filter((oe) => oe.estatus === "programados_conciliados").length,
    listasCerrar: ordenesCliente.filter((oc) => {
      if (oc.estatus_orden !== "orden_interna") return false;
      return todasReconciliadas(oesDeOC(ordenesEstacion, oc.id));
    }).length,
    listasFacturar: ordenesCliente.filter((oc) => oc.estatus_orden === "orden_cerrada").length,
  };
}

/* ─────────────────────────────────────────────────────────────────────────────
 * Filtro + búsqueda de la lista de Órdenes del cliente.
 * ───────────────────────────────────────────────────────────────────────────── */

export type FiltroOrdenCliente = "todas" | "activas" | "listas_cerrar" | "listas_facturar";

const ESTADOS_INACTIVOS = new Set(["facturada_archivo_plano", "facturada_timbrada", "cobrada", "cancelada"]);

export function filtrarOrdenesCliente(
  ordenesCliente: OrdenCliente[],
  ordenesEstacion: OrdenEstacion[],
  opts: { filtro: FiltroOrdenCliente; search: string },
): OrdenCliente[] {
  const q = opts.search.trim().toLowerCase();
  return ordenesCliente.filter((oc) => {
    if (opts.filtro === "listas_cerrar") {
      if (oc.estatus_orden !== "orden_interna" || !todasReconciliadas(oesDeOC(ordenesEstacion, oc.id))) return false;
    }
    if (opts.filtro === "listas_facturar" && oc.estatus_orden !== "orden_cerrada") return false;
    if (opts.filtro === "activas" && ESTADOS_INACTIVOS.has(oc.estatus_orden)) return false;
    if (q) {
      const anunciante = findAnunciante(oc.anunciante_id);
      const haystack = `${oc.folio_orden} ${oc.numero_orden_cliente} ${anunciante?.nombre_comercial ?? ""}`.toLowerCase();
      return haystack.includes(q);
    }
    return true;
  });
}
