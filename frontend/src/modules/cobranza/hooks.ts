/** Hooks de F3 (TanStack Query).
 *
 * No se usa `useCatalog`: ninguna entidad de este módulo es un CRUD de catálogo con baja
 * lógica (mismo criterio que F2). Toda mutación invalida la lista de su propia entidad;
 * `crear`/`eliminar` de `PagoCliente` invalidan ADEMÁS `CobranzaFactura` (el backend
 * recalcula `estatus_cobro`/`fecha_cobro` del padre en la misma transacción — y si el pago
 * completa el total, la cascada del handoff llega hasta `OrdenCliente`, así que también se
 * invalidan las claves de F1/F2).
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { facturaAfiliadoApi, facturaAgenciaApi, facturaVendedorApi } from "@/modules/facturacion/api";
import { ApiRequestError } from "@/shared/lib/apiClient";

import {
  afiliadosInfo,
  agenciasInfo,
  anunciantesInfo,
  cobranzaFacturaApi,
  complementoPagoApi,
  facturaClienteResumen,
  facturasAfiliadoInfo,
  facturasAfiliadoPagables,
  facturasAgenciaInfo,
  facturasAgenciaPagables,
  facturasVendedorInfo,
  facturasVendedorPagables,
  metodosDePago,
  movimientoBancarioApi,
  ordenesInfo,
  pagoClienteApi,
  requisicionApi,
  vendedoresInfo,
  type FiltrosCobranzaFactura,
  type FiltrosMovimientoBancario,
  type FiltrosRequisicion,
} from "./api";
import type {
  CobranzaFacturaUpdate,
  ComplementoPagoUpdate,
  EstatusRequisicion,
  MovimientoBancarioCreate,
  PagoClienteCreate,
  PagoMultipleCreate,
  RequisicionUpdate,
  TimbrarComplementoPagoInput,
} from "./types";

const K_COBRANZA = "cobranza:facturas";
const K_PAGOS = "cobranza:pagos";
const K_REQUISICIONES = "cobranza:requisiciones";
const K_MOVIMIENTOS = "cobranza:movimientos";
/** Claves de otras fases, invalidadas cuando el handoff las toca (ver docstring). */
const K_FACTURACION_CLIENTES = "facturacion:clientes";
const K_ORDENES = "ordenes";

// ── CobranzaFactura ───────────────────────────────────────────────────────────
export function useCobranzaFacturas(filtros: FiltrosCobranzaFactura) {
  const qc = useQueryClient();

  const list = useQuery({
    queryKey: [K_COBRANZA, "list", filtros],
    queryFn: () => cobranzaFacturaApi.list(filtros),
  });

  const actualizar = useMutation({
    mutationFn: ({ id, data }: { id: string; data: CobranzaFacturaUpdate }) =>
      cobranzaFacturaApi.update(id, data),
    onSuccess: () => qc.invalidateQueries({ queryKey: [K_COBRANZA] }),
  });

  return { list, actualizar };
}

export function useCobranzaFactura(id: string | null) {
  return useQuery({
    queryKey: [K_COBRANZA, "get", id],
    queryFn: () => cobranzaFacturaApi.get(id as string),
    enabled: id != null,
  });
}

/** Resuelve el `cobranza_id` a partir del `factura_id` de F2 — lo usa el deep-link
 *  "Pasa a CxC (Fase 3)" de `FacturasClientePage`, que solo conoce la factura, no la
 *  cobranza que el handoff creó para ella. */
export function useCobranzaFacturaPorFacturaId(facturaId: string | null) {
  return useQuery({
    queryKey: [K_COBRANZA, "por-factura", facturaId],
    queryFn: () => cobranzaFacturaApi.list({ factura_id: facturaId as string, page: 1, size: 1 }),
    enabled: facturaId != null,
  });
}

// ── PagoCliente ───────────────────────────────────────────────────────────────
export function usePagosCliente(cobranzaId: string | null) {
  const qc = useQueryClient();
  const invalidarTodo = () => {
    qc.invalidateQueries({ queryKey: [K_PAGOS] });
    qc.invalidateQueries({ queryKey: [K_COBRANZA] });
    // La cascada del handoff (ADR-072) puede llegar hasta FacturaCliente/OrdenCliente
    // cuando el pago completa el total — se invalidan también, igual que `timbrar` en F2.
    qc.invalidateQueries({ queryKey: [K_FACTURACION_CLIENTES] });
    qc.invalidateQueries({ queryKey: [K_ORDENES] });
  };

  const list = useQuery({
    queryKey: [K_PAGOS, "list", cobranzaId],
    queryFn: () => pagoClienteApi.list(cobranzaId as string, { size: 100 }),
    enabled: cobranzaId != null,
  });

  const crear = useMutation({
    mutationFn: (data: PagoClienteCreate) => pagoClienteApi.crear(cobranzaId as string, data),
    onSuccess: invalidarTodo,
  });

  /** ADR-271: solo aplica a pagos SIN asignar (el backend rechaza borrar uno ya
   *  asignado — ver `cancelar()`). */
  const eliminar = useMutation({
    mutationFn: (pagoId: string) => pagoClienteApi.eliminar(pagoId),
    onSuccess: invalidarTodo,
  });

  return { list, crear, eliminar };
}

/** Pago múltiple (ADR-225, petición del usuario): invalida las MISMAS claves que
 *  `usePagosCliente().crear` — un pago múltiple puede completar el cobro de varias
 *  facturas a la vez, con la misma cascada hacia F2/F1. */
export function useCrearPagoMultiple() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: PagoMultipleCreate) => pagoClienteApi.crearMultiple(data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [K_PAGOS] });
      qc.invalidateQueries({ queryKey: [K_COBRANZA] });
      qc.invalidateQueries({ queryKey: [K_FACTURACION_CLIENTES] });
      qc.invalidateQueries({ queryKey: [K_ORDENES] });
    },
  });
}

/** ADR-271 (petición del usuario, "Cancelación de Pago") — "Pagos recibidos" agrupado
 *  por pago global (una fila por pago, no por factura aplicada): reemplaza el historial
 *  que antes armaba el front agregando cobranza por cobranza. Sin paginar en el backend
 *  (mismo límite informal de 100 del resto del módulo): el filtrado/orden del front
 *  sigue haciéndose en el cliente sobre el arreglo ya agrupado. */
export function useGruposPagoCliente() {
  return useQuery({
    queryKey: [K_PAGOS, "agrupado"],
    queryFn: () => pagoClienteApi.listarAgrupado(),
  });
}

/** Detalle de un pago global (sus facturas aplicadas + el total) — cargado solo cuando
 *  se selecciona un pago en "Pagos recibidos". */
export function usePagoGrupoDetalle(pagoId: string | null) {
  return useQuery({
    queryKey: [K_PAGOS, "detalle", pagoId],
    queryFn: () => pagoClienteApi.detalleAgrupado(pagoId as string),
    enabled: pagoId != null,
  });
}

/** ADR-271/286: cancela TODO el pago global de una sola vez (ver
 *  `pagoClienteApi.cancelar`) — con motivo obligatorio. Desde ADR-286 SÍ puede llegar a
 *  tocar F2/F1 (si deshace una factura/orden ya `cobrada`), igual que `crear`/`asignar`/
 *  `crearMultiple` — mismas 4 claves. */
export function useCancelarPago() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ pagoId, motivo }: { pagoId: string; motivo: string }) =>
      pagoClienteApi.cancelar(pagoId, motivo),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [K_PAGOS] });
      qc.invalidateQueries({ queryKey: [K_COBRANZA] });
      qc.invalidateQueries({ queryKey: [K_FACTURACION_CLIENTES] });
      qc.invalidateQueries({ queryKey: [K_ORDENES] });
    },
  });
}

// ── Complemento de Pago (CFDI "P", ADR-301, petición del usuario) ─────────────
const K_COMPLEMENTO_PAGO = "cobranza:complemento-pago";

/** Si mostrar el botón "Archivo Plano" + preview de los "Documentos Relacionados"
 *  calculados en vivo — se recalcula fresco en cada montaje (sin `staleTime` propio),
 *  mismo criterio que el resto del módulo. */
export function useElegibilidadComplementoPago(pagoId: string | null) {
  return useQuery({
    queryKey: [K_COMPLEMENTO_PAGO, "elegibilidad", pagoId],
    queryFn: () => complementoPagoApi.elegibilidad(pagoId as string),
    enabled: pagoId != null,
  });
}

/** `null` (no 404 propagado) si este pago todavía no tiene un Complemento de Pago
 *  preparado — la pantalla usa eso para decidir qué botón mostrar. */
export function useComplementoPago(pagoId: string | null) {
  return useQuery({
    queryKey: [K_COMPLEMENTO_PAGO, "get", pagoId],
    queryFn: async () => {
      try {
        return await complementoPagoApi.obtener(pagoId as string);
      } catch (e) {
        if (e instanceof ApiRequestError && e.status === 404) return null;
        throw e;
      }
    },
    enabled: pagoId != null,
  });
}

export function useCrearComplementoPago() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pagoId: string) => complementoPagoApi.crear(pagoId),
    onSuccess: () => qc.invalidateQueries({ queryKey: [K_COMPLEMENTO_PAGO] }),
  });
}

export function useEnviarATimbradoComplementoPago() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pagoId: string) => complementoPagoApi.enviarATimbrado(pagoId),
    onSuccess: () => qc.invalidateQueries({ queryKey: [K_COMPLEMENTO_PAGO] }),
  });
}

/** Check "Timbrar vía EGRID" (petición del usuario, 2026-12-16). */
export function useActualizarComplementoPago() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ pagoId, data }: { pagoId: string; data: ComplementoPagoUpdate }) =>
      complementoPagoApi.actualizar(pagoId, data),
    onSuccess: () => qc.invalidateQueries({ queryKey: [K_COMPLEMENTO_PAGO] }),
  });
}

export function useTimbrarComplementoPagoViaEgrid() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pagoId: string) => complementoPagoApi.timbrarViaEgrid(pagoId),
    onSuccess: () => qc.invalidateQueries({ queryKey: [K_COMPLEMENTO_PAGO] }),
  });
}

export function useTimbrarComplementoPago() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ pagoId, data }: { pagoId: string; data: TimbrarComplementoPagoInput }) =>
      complementoPagoApi.timbrar(pagoId, data),
    onSuccess: () => qc.invalidateQueries({ queryKey: [K_COMPLEMENTO_PAGO] }),
  });
}

// ── ADR-229 (petición del usuario): "Pagos no asignados" ───────────────────────
export function useNoAsignados() {
  return useQuery({
    queryKey: [K_PAGOS, "no-asignados"],
    queryFn: () => pagoClienteApi.listarNoAsignados({ page: 1, size: 100 }),
  });
}

export function useCrearPagoNoAsignado() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: PagoClienteCreate) => pagoClienteApi.crearSinAsignar(data),
    onSuccess: () => qc.invalidateQueries({ queryKey: [K_PAGOS] }),
  });
}

/** Asignar completa el cobro de la factura elegida — misma cascada que un pago nuevo. */
export function useAsignarPago() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      pagoId,
      cobranzaId,
      montoAplicado,
    }: {
      pagoId: string;
      cobranzaId: string;
      montoAplicado: string;
    }) => pagoClienteApi.asignar(pagoId, cobranzaId, montoAplicado),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [K_PAGOS] });
      qc.invalidateQueries({ queryKey: [K_COBRANZA] });
      qc.invalidateQueries({ queryKey: [K_FACTURACION_CLIENTES] });
      qc.invalidateQueries({ queryKey: [K_ORDENES] });
    },
  });
}

// ── Combos ────────────────────────────────────────────────────────────────────
export const useAnunciantesInfo = () =>
  useQuery({ queryKey: ["cobranza:anunciantes"], queryFn: anunciantesInfo });

export const useMetodosDePago = () =>
  useQuery({ queryKey: ["cobranza:metodos-pago"], queryFn: metodosDePago });

export const useAfiliadosInfo = () =>
  useQuery({ queryKey: ["cobranza:afiliados"], queryFn: afiliadosInfo });

export const useAgenciasInfo = () =>
  useQuery({ queryKey: ["cobranza:agencias"], queryFn: agenciasInfo });

// ADR-225: "Forma de pago"/"Cuenta contable" ya existen en F2 — se reutilizan tal cual
// (mismo cruce entre módulos que `facturaAfiliadoApi` de arriba), sin duplicar el fetch.
export { useCuentasContables, useFormasDePago } from "@/modules/facturacion/hooks";

export const useVendedoresInfo = () =>
  useQuery({ queryKey: ["cobranza:vendedores"], queryFn: vendedoresInfo });

export const useFacturasAfiliadoPagables = () =>
  useQuery({ queryKey: ["cobranza:facturas-afiliado-pagables"], queryFn: facturasAfiliadoPagables });

export const useFacturasAgenciaPagables = () =>
  useQuery({ queryKey: ["cobranza:facturas-agencia-pagables"], queryFn: facturasAgenciaPagables });

export const useFacturasVendedorPagables = () =>
  useQuery({ queryKey: ["cobranza:facturas-vendedor-pagables"], queryFn: facturasVendedorPagables });

/** Fix (reportado por el usuario): para resolver el "Origen" de una requisición YA
 *  creada (`RequisicionesPage.tsx`) — a diferencia de `useFacturasXxxPagables`
 *  (el combo del ALTA, que desde ADR-217 excluye facturas ya ligadas a una
 *  requisición), esta lista NO se filtra por eso: necesita ver también la factura de
 *  la requisición que se acaba de crear. */
export const useFacturasAfiliadoInfo = () =>
  useQuery({ queryKey: ["cobranza:facturas-afiliado-info"], queryFn: facturasAfiliadoInfo });

export const useFacturasAgenciaInfo = () =>
  useQuery({ queryKey: ["cobranza:facturas-agencia-info"], queryFn: facturasAgenciaInfo });

export const useFacturasVendedorInfo = () =>
  useQuery({ queryKey: ["cobranza:facturas-vendedor-info"], queryFn: facturasVendedorInfo });

export const useOrdenesInfo = () =>
  useQuery({ queryKey: ["cobranza:ordenes"], queryFn: ordenesInfo });

export const useFacturaClienteResumen = (facturaId: string | null | undefined) =>
  useQuery({
    queryKey: ["cobranza:factura-resumen", facturaId],
    queryFn: () => facturaClienteResumen(facturaId as string),
    enabled: !!facturaId,
  });

// ── Requisicion ───────────────────────────────────────────────────────────────
export function useRequisiciones(filtros: FiltrosRequisicion) {
  const qc = useQueryClient();
  const invalidar = () => qc.invalidateQueries({ queryKey: [K_REQUISICIONES] });

  const list = useQuery({
    queryKey: [K_REQUISICIONES, "list", filtros],
    queryFn: () => requisicionApi.list(filtros),
  });

  const actualizar = useMutation({
    mutationFn: ({ id, data }: { id: string; data: RequisicionUpdate }) =>
      requisicionApi.update(id, data),
    onSuccess: invalidar,
  });

  const cambiarEstatus = useMutation({
    mutationFn: ({
      id,
      estatus,
      fecha_pago_requisicion,
      motivo,
    }: {
      id: string;
      estatus: EstatusRequisicion;
      fecha_pago_requisicion?: string | null;
      motivo?: string | null;
    }) => requisicionApi.cambiarEstatus(id, estatus, fecha_pago_requisicion, motivo),
    onSuccess: invalidar,
  });

  const autorizar = useMutation({
    mutationFn: (id: string) => requisicionApi.autorizar(id),
    onSuccess: invalidar,
  });

  return { list, actualizar, cambiarEstatus, autorizar };
}

/** Badge "Orden de servicio" del detalle de Requisiciones (petición del usuario, con
 *  captura) — solo aplica a `pago_afiliado` (único tipo sin `orden_id` directo ni vía
 *  una FK 1:1): reusa el endpoint de asignaciones de F2 (`facturaAfiliadoApi`, ya
 *  enriquecido con `folio_orden`) en vez de duplicar la resolución. */
export function useAsignacionesFacturaAfiliado(facturaAfiliadoId: string | null) {
  return useQuery({
    queryKey: [K_REQUISICIONES, "asignaciones-factura-afiliado", facturaAfiliadoId],
    queryFn: () => facturaAfiliadoApi.asignaciones(facturaAfiliadoId as string),
    enabled: !!facturaAfiliadoId,
  });
}

/** Mismo criterio que `useAsignacionesFacturaAfiliado`, para `pago_agencia`: desde el
 *  ADR que volvió N:M la relación FacturaAgencia↔OrdenCliente, esa factura ya no tiene
 *  un `orden_id` directo — puede cubrir varias órdenes, hay que resolverlas vía su
 *  propio endpoint de órdenes (`facturaAgenciaApi.ordenes`, ya enriquecido con
 *  `folio_orden`). */
export function useOrdenesFacturaAgencia(facturaAgenciaId: string | null) {
  return useQuery({
    queryKey: [K_REQUISICIONES, "ordenes-factura-agencia", facturaAgenciaId],
    queryFn: () => facturaAgenciaApi.ordenes(facturaAgenciaId as string),
    enabled: !!facturaAgenciaId,
  });
}

/** Mismo criterio, para `comision_vendedor` (`FacturaVendedor` también N:M ahora). */
export function useOrdenesFacturaVendedor(facturaVendedorId: string | null) {
  return useQuery({
    queryKey: [K_REQUISICIONES, "ordenes-factura-vendedor", facturaVendedorId],
    queryFn: () => facturaVendedorApi.ordenes(facturaVendedorId as string),
    enabled: !!facturaVendedorId,
  });
}

// ── MovimientoBancario ────────────────────────────────────────────────────────
export function useMovimientosBancarios(filtros: FiltrosMovimientoBancario) {
  const qc = useQueryClient();
  const invalidar = () => qc.invalidateQueries({ queryKey: [K_MOVIMIENTOS] });

  const list = useQuery({
    queryKey: [K_MOVIMIENTOS, "list", filtros],
    queryFn: () => movimientoBancarioApi.list(filtros),
  });

  const crear = useMutation({
    mutationFn: (data: MovimientoBancarioCreate) => movimientoBancarioApi.crear(data),
    onSuccess: invalidar,
  });

  const conciliar = useMutation({
    mutationFn: (id: string) => movimientoBancarioApi.conciliar(id),
    onSuccess: invalidar,
  });

  return { list, crear, conciliar };
}

// ── Contadores del sidebar ────────────────────────────────────────────────────
/** Totales por sección — mismo criterio que `useConteosFacturacion` de F2: pide
 *  `size: 1` (solo interesa `.total`) y `retry: false` (si el área no tiene permiso sobre
 *  una sección, esa consulta 403 y el contador queda en 0, sin romper el menú). */
export function useConteosCobranza(): Record<string, number> {
  const soloTotal = { page: 1, size: 1 };
  const cobranza = useQuery({
    queryKey: [K_COBRANZA, "list", soloTotal],
    queryFn: () => cobranzaFacturaApi.list(soloTotal),
    retry: false,
  });
  const vencidas = useQuery({
    queryKey: [K_COBRANZA, "list", { ...soloTotal, estatus_cobro: "vencida" }],
    // "vencida" no es un valor de `estatus_cobro` en el backend (es un badge): se cuenta
    // trayendo pendientes+parciales y filtrando aquí. Ver `CobranzaFacturasPage`.
    queryFn: () => cobranzaFacturaApi.list({ page: 1, size: 100 }),
    retry: false,
  });
  const requisiciones = useQuery({
    queryKey: [K_REQUISICIONES, "list", soloTotal],
    queryFn: () => requisicionApi.list(soloTotal),
    retry: false,
  });
  const porAutorizar = useQuery({
    queryKey: [K_REQUISICIONES, "list", { ...soloTotal, estatus_requisicion: "pendiente" }],
    queryFn: () => requisicionApi.list({ page: 1, size: 1, estatus_requisicion: "pendiente" }),
    retry: false,
  });
  const porPagar = useQuery({
    queryKey: [K_REQUISICIONES, "list", { ...soloTotal, estatus_requisicion: "autorizada" }],
    queryFn: () => requisicionApi.list({ page: 1, size: 1, estatus_requisicion: "autorizada" }),
    retry: false,
  });
  const movimientos = useQuery({
    queryKey: [K_MOVIMIENTOS, "list", soloTotal],
    queryFn: () => movimientoBancarioApi.list(soloTotal),
    retry: false,
  });
  const sinConciliar = useQuery({
    queryKey: [K_MOVIMIENTOS, "list", { ...soloTotal, conciliado: false }],
    queryFn: () => movimientoBancarioApi.list({ page: 1, size: 1, conciliado: false }),
    retry: false,
  });
  // Comparte la MISMA query key que `useGruposPagoCliente`, así que entrar a "Pagos
  // recibidos" no dispara una segunda consulta, solo reusa esta.
  const pagos = useQuery({
    queryKey: [K_PAGOS, "agrupado"],
    queryFn: () => pagoClienteApi.listarAgrupado(),
    retry: false,
  });

  return {
    cobranza_factura: cobranza.data?.total ?? 0,
    cobranzas_vencidas: (vencidas.data?.items ?? []).filter(
      (c) => c.vencida && c.estatus_cobro !== "cobrada",
    ).length,
    pago_cliente: pagos.data?.length ?? 0,
    requisicion: requisiciones.data?.total ?? 0,
    por_autorizar: porAutorizar.data?.total ?? 0,
    por_pagar: porPagar.data?.total ?? 0,
    movimiento_bancario: movimientos.data?.total ?? 0,
    sin_conciliar: sinConciliar.data?.total ?? 0,
  };
}
