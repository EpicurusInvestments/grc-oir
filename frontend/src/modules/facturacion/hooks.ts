/** Hooks de F2 (TanStack Query).
 *
 * No se usa `useCatalog`: ese helper asume el CRUD de catálogo con baja lógica
 * (`setEstado`), que ninguna entidad de F2 tiene. Las transiciones de estado son
 * mutaciones propias, cada una con su endpoint.
 *
 * Toda mutación invalida la lista de su entidad. `timbrar` invalida ADEMÁS las órdenes:
 * el backend promueve la `OrdenCliente` a `facturada` en la misma transacción (el handoff
 * de F2), así que la pantalla de Órdenes queda obsoleta si no se refresca.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  afiliadosActivos,
  agenciasActivas,
  agenciasFacturables,
  anunciantesFacturables,
  costoApi,
  crearRequisicionDesdeFactura,
  cuentasContables,
  facturaAfiliadoApi,
  facturaAgenciaApi,
  facturaClienteApi,
  facturaVendedorApi,
  formasDePago,
  metodosDePago,
  ordenesFacturables,
  ordenesPorFacturar,
  vendedoresActivos,
  type FiltrosCosto,
  type FiltrosFacturaAfiliado,
  type FiltrosFacturaAgencia,
  type FiltrosFacturaCliente,
  type FiltrosFacturaVendedor,
} from "./api";
import type {
  CostoAdicionalCreate,
  EstatusProveedor,
  FacturaAfiliadoCreate,
  FacturaAfiliadoUpdate,
  FacturaAgenciaCreate,
  FacturaAgenciaUpdate,
  FacturaClienteCreate,
  FacturaClienteUpdate,
  FacturaVendedorCreate,
  FacturaVendedorUpdate,
  TimbrarInput,
} from "./types";

const K_CLIENTES = "facturacion:clientes";
const K_AFILIADOS = "facturacion:afiliados";
const K_AGENCIAS = "facturacion:agencias";
const K_VENDEDORES = "facturacion:vendedores";
const K_COSTOS = "facturacion:costos";
/** Clave de las órdenes (F1). Se invalida tras timbrar — ver docstring del módulo. */
const K_ORDENES = "ordenes";

// ── FacturaCliente ────────────────────────────────────────────────────────────
export function useFacturasCliente(filtros: FiltrosFacturaCliente) {
  const qc = useQueryClient();
  const invalidar = () => qc.invalidateQueries({ queryKey: [K_CLIENTES] });
  const invalidarTodo = () => {
    invalidar();
    qc.invalidateQueries({ queryKey: [K_ORDENES] });
  };

  const list = useQuery({
    queryKey: [K_CLIENTES, "list", filtros],
    queryFn: () => facturaClienteApi.list(filtros),
  });

  const crear = useMutation({
    mutationFn: (data: FacturaClienteCreate) => facturaClienteApi.create(data),
    onSuccess: invalidar,
  });

  const actualizar = useMutation({
    mutationFn: ({ id, data }: { id: string; data: FacturaClienteUpdate }) =>
      facturaClienteApi.actualizar(id, data),
    onSuccess: invalidar,
  });

  const enviarATimbrado = useMutation({
    mutationFn: (id: string) => facturaClienteApi.enviarATimbrado(id),
    onSuccess: invalidar,
  });

  const timbrarViaEgrid = useMutation({
    mutationFn: (id: string) => facturaClienteApi.timbrarViaEgrid(id),
    onSuccess: invalidar,
  });

  const timbrar = useMutation({
    mutationFn: ({ id, data }: { id: string; data: TimbrarInput }) =>
      facturaClienteApi.timbrar(id, data),
    onSuccess: invalidarTodo, // el handoff cambió también la OrdenCliente
  });

  const entregar = useMutation({
    mutationFn: ({ id, fecha }: { id: string; fecha?: string | null }) =>
      facturaClienteApi.entregar(id, fecha),
    onSuccess: invalidar,
  });

  const cancelar = useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string }) =>
      facturaClienteApi.cancelar(id, motivo),
    // Espejo de `timbrar`: la cancelación puede devolver la OrdenCliente a
    // `orden_cerrada` (ADR-047), así que quedan obsoletas la pantalla de F1 y la bandeja
    // "Listas para facturar", donde esa orden vuelve a aparecer.
    onSuccess: () => {
      invalidarTodo();
      qc.invalidateQueries({ queryKey: [K_POR_FACTURAR] });
    },
  });

  return { list, crear, actualizar, enviarATimbrado, timbrarViaEgrid, timbrar, entregar, cancelar };
}

// ── FacturaAfiliado ───────────────────────────────────────────────────────────
export function useFacturasAfiliado(filtros: FiltrosFacturaAfiliado) {
  const qc = useQueryClient();
  const invalidar = () => qc.invalidateQueries({ queryKey: [K_AFILIADOS] });

  const list = useQuery({
    queryKey: [K_AFILIADOS, "list", filtros],
    queryFn: () => facturaAfiliadoApi.list(filtros),
  });

  const crear = useMutation({
    mutationFn: (data: FacturaAfiliadoCreate) => facturaAfiliadoApi.create(data),
    onSuccess: invalidar,
  });

  const actualizar = useMutation({
    mutationFn: ({ id, data }: { id: string; data: FacturaAfiliadoUpdate }) =>
      facturaAfiliadoApi.actualizar(id, data),
    onSuccess: invalidar,
  });

  const cambiarEstatus = useMutation({
    mutationFn: ({ id, estatus }: { id: string; estatus: EstatusProveedor }) =>
      facturaAfiliadoApi.cambiarEstatus(id, estatus),
    onSuccess: invalidar,
  });

  const autorizar = useMutation({
    mutationFn: (id: string) => facturaAfiliadoApi.autorizar(id),
    onSuccess: invalidar,
  });

  return { list, crear, actualizar, cambiarEstatus, autorizar };
}

export function useAsignacionesAfiliado(facturaId: string | null) {
  return useQuery({
    queryKey: [K_AFILIADOS, "ordenes", facturaId],
    queryFn: () => facturaAfiliadoApi.asignaciones(facturaId as string),
    enabled: facturaId != null,
  });
}

/** Combo "Folio de la Orden Interna" del alta — solo se pide con un afiliado ya
 *  elegido (`enabled`), para no listar OE de nadie antes de tiempo. `excluirDeFacturaId`
 *  es la factura en edición: sus propias OE no cuentan como "ya facturadas" (petición
 *  del usuario: las de OTRAS facturas sí se excluyen del combo). */
export function useOrdenesFacturablesAfiliado(afiliadoId: string | null, excluirDeFacturaId?: string | null) {
  return useQuery({
    queryKey: [K_AFILIADOS, "ordenes-facturables", afiliadoId, excluirDeFacturaId],
    queryFn: () => facturaAfiliadoApi.ordenesFacturables(afiliadoId as string, excluirDeFacturaId),
    enabled: !!afiliadoId,
  });
}

// ── FacturaAgencia ────────────────────────────────────────────────────────────
export function useFacturasAgencia(filtros: FiltrosFacturaAgencia) {
  const qc = useQueryClient();
  const invalidar = () => qc.invalidateQueries({ queryKey: [K_AGENCIAS] });

  const list = useQuery({
    queryKey: [K_AGENCIAS, "list", filtros],
    queryFn: () => facturaAgenciaApi.list(filtros),
  });

  const crear = useMutation({
    mutationFn: (data: FacturaAgenciaCreate) => facturaAgenciaApi.create(data),
    onSuccess: invalidar,
  });

  const actualizar = useMutation({
    mutationFn: ({ id, data }: { id: string; data: FacturaAgenciaUpdate }) =>
      facturaAgenciaApi.actualizar(id, data),
    onSuccess: invalidar,
  });

  const cambiarEstatus = useMutation({
    mutationFn: ({ id, estatus }: { id: string; estatus: EstatusProveedor }) =>
      facturaAgenciaApi.cambiarEstatus(id, estatus),
    onSuccess: invalidar,
  });

  const autorizar = useMutation({
    mutationFn: (id: string) => facturaAgenciaApi.autorizar(id),
    onSuccess: invalidar,
  });

  return { list, crear, actualizar, cambiarEstatus, autorizar };
}

/** Combo "Buscar y agregar" del alta/edición: OC cerrada/facturada/cobrada de esa
 *  agencia, sin las que ya tienen factura registrada en OTRA (ADR-264).
 *  `excluirDeFacturaId` es la factura en edición: sus propias órdenes no cuentan como
 *  "ya facturadas" (mismo criterio que `useOrdenesFacturablesAfiliado`). */
export function useOrdenesFacturablesAgencia(agenciaId: string | null, excluirDeFacturaId?: string | null) {
  return useQuery({
    queryKey: [K_AGENCIAS, "ordenes-facturables", agenciaId, excluirDeFacturaId],
    queryFn: () => facturaAgenciaApi.ordenesFacturables(agenciaId as string, excluirDeFacturaId),
    enabled: !!agenciaId,
  });
}

export function useOrdenesAgencia(facturaId: string | null) {
  return useQuery({
    queryKey: [K_AGENCIAS, "ordenes", facturaId],
    queryFn: () => facturaAgenciaApi.ordenes(facturaId as string),
    enabled: facturaId != null,
  });
}

// ── FacturaVendedor ───────────────────────────────────────────────────────────
export function useFacturasVendedor(filtros: FiltrosFacturaVendedor) {
  const qc = useQueryClient();
  const invalidar = () => qc.invalidateQueries({ queryKey: [K_VENDEDORES] });

  const list = useQuery({
    queryKey: [K_VENDEDORES, "list", filtros],
    queryFn: () => facturaVendedorApi.list(filtros),
  });

  const crear = useMutation({
    mutationFn: (data: FacturaVendedorCreate) => facturaVendedorApi.create(data),
    onSuccess: invalidar,
  });

  const actualizar = useMutation({
    mutationFn: ({ id, data }: { id: string; data: FacturaVendedorUpdate }) =>
      facturaVendedorApi.actualizar(id, data),
    onSuccess: invalidar,
  });

  const cambiarEstatus = useMutation({
    mutationFn: ({ id, estatus }: { id: string; estatus: EstatusProveedor }) =>
      facturaVendedorApi.cambiarEstatus(id, estatus),
    onSuccess: invalidar,
  });

  const autorizar = useMutation({
    mutationFn: (id: string) => facturaVendedorApi.autorizar(id),
    onSuccess: invalidar,
  });

  return { list, crear, actualizar, cambiarEstatus, autorizar };
}

/** Combo "Buscar y agregar" del alta/edición: OC cerrada/facturada/cobrada cuyo
 *  vendedor principal es el elegido, sin las que ya tienen factura registrada en OTRA
 *  (ADR-264). `excluirDeFacturaId` es la factura en edición. */
export function useOrdenesFacturablesVendedor(vendedorId: string | null, excluirDeFacturaId?: string | null) {
  return useQuery({
    queryKey: [K_VENDEDORES, "ordenes-facturables", vendedorId, excluirDeFacturaId],
    queryFn: () => facturaVendedorApi.ordenesFacturables(vendedorId as string, excluirDeFacturaId),
    enabled: !!vendedorId,
  });
}

export function useOrdenesVendedor(facturaId: string | null) {
  return useQuery({
    queryKey: [K_VENDEDORES, "ordenes", facturaId],
    queryFn: () => facturaVendedorApi.ordenes(facturaId as string),
    enabled: facturaId != null,
  });
}

// ── CostoAdicional ────────────────────────────────────────────────────────────
export function useCostos(filtros: FiltrosCosto) {
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: [K_COSTOS, "list", filtros],
    queryFn: () => costoApi.list(filtros),
  });
  const crear = useMutation({
    mutationFn: (data: CostoAdicionalCreate) => costoApi.create(data),
    onSuccess: () => qc.invalidateQueries({ queryKey: [K_COSTOS] }),
  });
  return { list, crear };
}

// ── Bandeja "Listas para facturar" ────────────────────────────────────────────
/** Se invalida sola cuando se crea una factura: `crear` invalida la clave del módulo de
 *  clientes, y esta bandeja usa su propia clave, así que se invalida explícitamente
 *  desde la pantalla que crea (ver `ListasParaFacturarPage`). */
export const K_POR_FACTURAR = "facturacion:por-facturar";

export function useOrdenesPorFacturar(params: {
  page?: number;
  size?: number;
  q?: string;
  anunciante_id?: string;
  agencia_id?: string;
}) {
  return useQuery({
    queryKey: [K_POR_FACTURAR, "list", params],
    queryFn: () => ordenesPorFacturar(params),
  });
}

/** Anunciantes con 2 o más órdenes DIRECTAS disponibles — opciones del combo de
 *  facturación múltiple POR ANUNCIANTE (ADR-201). Solo se pide cuando el usuario marca
 *  el check: hasta entonces `enabled` la mantiene apagada, para no gastar una consulta
 *  que nadie va a ver. */
export function useAnunciantesFacturables(activo: boolean) {
  return useQuery({
    queryKey: [K_POR_FACTURAR, "anunciantes"],
    queryFn: () => anunciantesFacturables(2),
    enabled: activo,
  });
}

/** Agencias con 2 o más órdenes "vía agencia" disponibles — opciones del combo de
 *  facturación múltiple POR AGENCIA (ADR-201), espejo de `useAnunciantesFacturables`. */
export function useAgenciasFacturables(activo: boolean) {
  return useQuery({
    queryKey: [K_POR_FACTURAR, "agencias"],
    queryFn: () => agenciasFacturables(2),
    enabled: activo,
  });
}

// ── Contadores del sidebar ────────────────────────────────────────────────────
/** Totales por sección, para los contadores del menú.
 *
 * Pide `size: 1` a propósito: lo único que se usa es el `total` de la respuesta, así que
 * no tiene sentido traerse 20 filas que nadie va a pintar.
 *
 * Las claves comparten PREFIJO con las de cada lista, de modo que cualquier mutación del
 * módulo —crear, timbrar, cancelar— ya las invalida y el contador baja o sube solo, sin
 * lógica extra.
 *
 * Si el área del usuario no tiene permiso sobre una sección, esa consulta falla con 403 y
 * su contador queda en 0: es un indicador, no una pantalla, y no vale la pena romper el
 * menú por eso.
 */
export function useConteosFacturacion(): Record<string, number> {
  const soloTotal = { page: 1, size: 1 };
  const clientes = useQuery({
    queryKey: [K_CLIENTES, "list", soloTotal],
    queryFn: () => facturaClienteApi.list(soloTotal),
    retry: false,
  });
  const afiliados = useQuery({
    queryKey: [K_AFILIADOS, "list", soloTotal],
    queryFn: () => facturaAfiliadoApi.list(soloTotal),
    retry: false,
  });
  const agencias = useQuery({
    queryKey: [K_AGENCIAS, "list", soloTotal],
    queryFn: () => facturaAgenciaApi.list(soloTotal),
    retry: false,
  });
  const vendedores = useQuery({
    queryKey: [K_VENDEDORES, "list", soloTotal],
    queryFn: () => facturaVendedorApi.list(soloTotal),
    retry: false,
  });
  const costos = useQuery({
    queryKey: [K_COSTOS, "list", soloTotal],
    queryFn: () => costoApi.list(soloTotal),
    retry: false,
  });
  const porFacturar = useQuery({
    queryKey: [K_POR_FACTURAR, "list", soloTotal],
    queryFn: () => ordenesPorFacturar(soloTotal),
    retry: false,
  });

  return {
    facturas_cliente: clientes.data?.total ?? 0,
    listas_para_facturar: porFacturar.data?.total ?? 0,
    facturas_afiliado: afiliados.data?.total ?? 0,
    facturas_agencia: agencias.data?.total ?? 0,
    facturas_vendedor: vendedores.data?.total ?? 0,
    costos_adicionales: costos.data?.total ?? 0,
  };
}

// ── Combos ────────────────────────────────────────────────────────────────────
export const useOrdenesFacturables = () =>
  useQuery({ queryKey: ["facturacion:ordenes-facturables"], queryFn: ordenesFacturables });

export const useCuentasContables = () =>
  useQuery({ queryKey: ["facturacion:cuentas"], queryFn: cuentasContables });

export const useMetodosDePago = () =>
  useQuery({ queryKey: ["facturacion:metodos-pago"], queryFn: metodosDePago });

export const useFormasDePago = () =>
  useQuery({ queryKey: ["facturacion:formas-pago"], queryFn: formasDePago });

/** Sugerencia (ADR-295, petición del usuario) para precargar «Número de factura» al
 *  abrir el formulario de alta — se recalcula fresca cada vez que el componente monta
 *  (sin `staleTime`, el default global ya refetchea al montar). El campo del formulario
 *  se queda editable: esto solo propone un punto de partida, nunca reserva nada. */
export const useSiguienteNumeroFactura = (tipoComprobante: "I" | "E") =>
  useQuery({
    queryKey: ["facturacion:siguiente-numero-factura", tipoComprobante],
    queryFn: () => facturaClienteApi.siguienteNumeroFactura(tipoComprobante),
  });

export const useAfiliados = () =>
  useQuery({ queryKey: ["facturacion:afiliados-catalogo"], queryFn: afiliadosActivos });

export const useAgencias = () =>
  useQuery({ queryKey: ["facturacion:agencias-catalogo"], queryFn: agenciasActivas });

export const useVendedores = () =>
  useQuery({ queryKey: ["facturacion:vendedores-catalogo"], queryFn: vendedoresActivos });

/** Facturas del MISMO anunciante, para el combo de "Factura relacionada" (ADR-062):
 *  incluye canceladas a propósito — el control que pide la pantalla es justo poder ver
 *  que una factura de ese anunciante se canceló o quedó pendiente al generar la nueva. */
export const useFacturasDelAnunciante = (anuncianteId: string | null | undefined) =>
  useQuery({
    queryKey: [K_CLIENTES, "por-anunciante", anuncianteId],
    queryFn: () => facturaClienteApi.list({ anunciante_id: anuncianteId as string, size: 100 }),
    enabled: !!anuncianteId,
  });

/** ADR-208 (petición del usuario): la(s) `FacturaCliente` de una orden — para que el
 *  detalle de "Órdenes de Servicio" (F1) pueda mostrar "Ver factura"/"Descargar
 *  PDF"/"Descargar XML" sin repetir el flujo de "Facturas al cliente" (F2). `orden_id`
 *  puede traer más de una factura (una cancelada y una vigente, ADR-047): el llamador
 *  filtra la vigente (`estado_facturacion !== "cancelada"`). Solo se pide cuando la
 *  orden ya llegó a un estado "facturada" o más — `enabled` lo controla desde fuera. */
export const useFacturaDeOrden = (ordenId: string | null | undefined) =>
  useQuery({
    queryKey: [K_CLIENTES, "por-orden", ordenId],
    queryFn: () => facturaClienteApi.list({ orden_id: ordenId as string, size: 10 }),
    enabled: !!ordenId,
  });

/** ADR-282: genera la Requisicion de pago embebida en la pantalla de la Factura (sin
 *  invalidar nada de este módulo — la Requisicion no es una entidad de Facturación). */
export const useCrearRequisicionDesdeFactura = () =>
  useMutation({ mutationFn: crearRequisicionDesdeFactura });
