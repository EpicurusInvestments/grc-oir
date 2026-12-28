/** Llamadas a /api/v1/facturacion.
 *
 * NO se usa `createCatalogApi` ni `CatalogApi`: esas piezas asumen un CRUD de catálogo con
 * baja lógica (`setEstado`), y ninguna entidad de F2 la tiene (ADR-035, mismo criterio que
 * F1). Las transiciones de estado tampoco caben en ese molde: cada una es un endpoint
 * dedicado con su propio payload.
 *
 * Ojo con los permisos: `/clientes/*` exige `facturacion:*` y el resto `costos:*`
 * (ADR-044). El backend valida siempre; aquí eso solo afecta a qué ve cada área.
 */

import { apiClient } from "@/shared/lib/apiClient";
import { abrirVisorPdf } from "@/shared/lib/visorPdf";
import type { ListParams, Page } from "@/shared/types";

import type {
  AgenciaFacturable,
  AnuncianteFacturable,
  CostoAdicional,
  CostoAdicionalCreate,
  EstatusProveedor,
  FacturaAfiliado,
  FacturaAfiliadoCreate,
  FacturaAfiliadoOrden,
  FacturaAfiliadoUpdate,
  FacturaAgencia,
  FacturaAgenciaCreate,
  FacturaAgenciaOrden,
  FacturaAgenciaUpdate,
  FacturaCliente,
  FacturaClienteCreate,
  FacturaClienteUpdate,
  FacturaVendedor,
  FacturaVendedorCreate,
  FacturaVendedorOrden,
  FacturaVendedorUpdate,
  OpcionCatalogo,
  OrdenClienteFacturableAgencia,
  OrdenClienteFacturableVendedor,
  OrdenEstacionFacturableAfiliado,
  OrdenFacturable,
  OrdenPorFacturar,
  RequisicionDesdeFacturaCreate,
  RequisicionDesdeFacturaRead,
  TimbrarInput,
} from "./types";

const BASE = "/facturacion";

// ── FacturaCliente ────────────────────────────────────────────────────────────
export interface FiltrosFacturaCliente extends ListParams {
  estado_facturacion?: string;
  orden_id?: string;
  anunciante_id?: string;
}

export const facturaClienteApi = {
  async list(params?: FiltrosFacturaCliente) {
    const { data } = await apiClient.get<Page<FacturaCliente>>(`${BASE}/clientes`, { params });
    return data;
  },
  async create(payload: FacturaClienteCreate) {
    const { data } = await apiClient.post<FacturaCliente>(`${BASE}/clientes`, payload);
    return data;
  },
  /** Hoy solo la usa el check "Timbrar vía EGRID" (petición del usuario, 2026-12-13) —
   *  ver nota en `FacturaClienteUpdate`. */
  async actualizar(id: string, payload: FacturaClienteUpdate) {
    const { data } = await apiClient.put<FacturaCliente>(`${BASE}/clientes/${id}`, payload);
    return data;
  },
  async enviarATimbrado(id: string) {
    const { data } = await apiClient.post<FacturaCliente>(
      `${BASE}/clientes/${id}/enviar-a-timbrado`,
    );
    return data;
  },
  /** Botón "Timbrar" (petición del usuario, 2026-12-05): reemplaza, de cara al
   *  usuario, tanto "Archivo plano" como "Marcar enviada a timbrado" — el sistema le
   *  manda los datos directo a EGRID en vez de solo preparar un archivo para subir a
   *  mano. 409 si EGRID rechaza el envío (el mensaje trae el motivo exacto). */
  async timbrarViaEgrid(id: string) {
    const { data } = await apiClient.post<FacturaCliente>(`${BASE}/clientes/${id}/timbrar-egrid`);
    return data;
  },
  async timbrar(id: string, payload: TimbrarInput) {
    const { data } = await apiClient.post<FacturaCliente>(`${BASE}/clientes/${id}/timbrar`, payload);
    return data;
  },
  async entregar(id: string, fecha_entrega_factura?: string | null) {
    const { data } = await apiClient.post<FacturaCliente>(`${BASE}/clientes/${id}/entregar`, {
      fecha_entrega_factura: fecha_entrega_factura ?? null,
    });
    return data;
  },
  /** Fix (petición del usuario): motivo obligatorio — antes se cancelaba sin pedir
   *  nada y se rechazaba con 400 si ya había cobros recibidos; ahora cancela en
   *  cascada (reusa el mismo mecanismo de "Cancelar pago", ver `cobranza_factura.py`). */
  async cancelar(id: string, motivo: string) {
    const { data } = await apiClient.post<FacturaCliente>(`${BASE}/clientes/${id}/cancelar`, {
      motivo,
    });
    return data;
  },
  /** Validación EN VIVO del campo «Número de factura» (blur, antes de guardar todo el
   *  formulario) — no lanza, solo informa si ya existe. `excluirId` es para cuando algún
   *  día se edite la propia factura sin que choque consigo misma. */
  async existeNumeroFactura(numeroFactura: string, excluirId?: string): Promise<boolean> {
    const { data } = await apiClient.get<{ existe: boolean }>(
      `${BASE}/clientes/existe-numero-factura`,
      { params: { numero_factura: numeroFactura, excluir_id: excluirId } },
    );
    return data.existe;
  },
  /** Sugerencia (ADR-295, petición del usuario) para precargar «Número de factura» al
   *  abrir el formulario de alta — el campo se queda editable, esto no reserva nada.
   *  `tipoComprobante: "E"` propone `NC-AAAA-MM-...`; cualquier otro valor (Ingreso)
   *  propone `FSOIR-...`. */
  async siguienteNumeroFactura(tipoComprobante: string): Promise<string> {
    const { data } = await apiClient.get<{ numero_factura: string }>(
      `${BASE}/clientes/siguiente-numero-factura`,
      { params: { tipo_comprobante: tipoComprobante } },
    );
    return data.numero_factura;
  },
  /** Descarga el archivo plano del PAC (layout real V40).
   *
   * Devuelve los campos que el PAC exige y que el sistema todavía no puede llenar, para
   * que la pantalla avise: el archivo se genera igual, pero incompleto el PAC lo
   * rechazaría. Vienen en la cabecera `X-Campos-Faltantes`.
   */
  async descargarArchivoPlano(id: string, numeroFactura: string): Promise<string[]> {
    const respuesta = await apiClient.get(`${BASE}/clientes/${id}/archivo-plano`, {
      responseType: "blob",
    });
    const data = respuesta.data;
    // `<a download>` y no `window.open`: una blob URL no lleva nombre de archivo y el
    // navegador propondría uno genérico (mismo motivo que en los adjuntos de F1).
    const url = URL.createObjectURL(data as Blob);
    const enlace = document.createElement("a");
    enlace.href = url;
    // El nombre lo decide el backend (lo arma con serie y folio); el `Content-Disposition`
    // no se puede leer de una descarga por blob, así que se reconstruye con el mismo
    // criterio y `numeroFactura` como respaldo.
    enlace.download =
      leerNombreDeContentDisposition(respuesta.headers) ?? `FACTURA_${numeroFactura}.txt`;
    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();
    URL.revokeObjectURL(url);

    const faltantes = String(respuesta.headers["x-campos-faltantes"] ?? "").trim();
    return faltantes ? faltantes.split(";").map((f) => f.trim()) : [];
  },
};

/** Extrae `filename="..."` de la cabecera, si el navegador la expone. */
function leerNombreDeContentDisposition(cabeceras: unknown): string | null {
  const valor = (cabeceras as Record<string, string> | undefined)?.["content-disposition"];
  const m = valor?.match(/filename="([^"]+)"/);
  return m ? m[1] : null;
}

// ── Adjuntos de Facturación (XML/PDF del CFDI timbrado) ────────────────────────
// Mismo patrón que `ordenes/adapters/adjuntosApi.ts` (ADR-042): un endpoint genérico de
// subida/descarga; el bucket es privado, la descarga SIEMPRE pasa por el backend.
export type TipoAdjuntoFacturacion =
  | "cfdi_xml"
  | "cfdi_pdf"
  | "factura_afiliado_pdf"
  | "factura_afiliado_xml"
  | "factura_agencia_pdf"
  | "factura_agencia_xml"
  | "factura_vendedor_pdf"
  | "factura_vendedor_xml";

export interface AdjuntoFacturacionSubido {
  ref: string;
  nombre_archivo: string;
}

/** Resultado de `POST /facturacion/cfdi/leer` (petición del usuario) — `ok=false` NO es
 * un error: es "este XML no se pudo leer como CFDI", el formulario sigue permitiendo
 * capturar Subtotal/IVA a mano. */
export interface LecturaCfdi {
  ok: boolean;
  motivo: string | null;
  subtotal: string | null;
  iva: string | null;
  total: string | null;
  rfc_emisor: string | null;
  folio: string | null;
  fecha: string | null;
}

export const adjuntosFacturacionApi = {
  async subir(tipo: TipoAdjuntoFacturacion, archivo: File): Promise<AdjuntoFacturacionSubido> {
    const fd = new FormData();
    fd.append("archivo", archivo);
    const { data } = await apiClient.post<AdjuntoFacturacionSubido>(
      `${BASE}/adjuntos?tipo=${tipo}`,
      fd,
    );
    return data;
  },
  /** Descarga el adjunto (blob servido por el backend, con auth) forzando el nombre
   * original — un `window.open` sobre una blob: URL no lleva metadatos de nombre. */
  async ver(ref: string): Promise<void> {
    const { data } = await apiClient.get<Blob>(`${BASE}/adjuntos`, {
      params: { ref },
      responseType: "blob",
    });
    const url = URL.createObjectURL(data);
    const enlace = document.createElement("a");
    enlace.href = url;
    enlace.download = nombreDeAdjuntoFacturacionRef(ref);
    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  },
  /** ADR-203 (petición del usuario): abre un visor de PDF (pestaña nueva, `<embed>`,
   * `shared/lib/visorPdf.ts` — mismo visor que los PDFs generados de Órdenes) para que
   * el usuario visualice e imprima el PDF de la factura ya cargado, sin tener que
   * descargarlo primero. Método APARTE de `ver()` (que sigue forzando descarga, para no
   * tocar sus otros llamadores) — solo tiene sentido para `_pdf` (ver `AdjuntoFacturaInput`). */
  async verEnVisor(ref: string): Promise<void> {
    const { data } = await apiClient.get<Blob>(`${BASE}/adjuntos`, {
      params: { ref },
      responseType: "blob",
    });
    abrirVisorPdf(data, nombreDeAdjuntoFacturacionRef(ref));
  },
};

/** La clave real es `<prefijo><uuid_hex>_<nombre>` (ver backend) — para mostrar solo el
 * nombre original al usuario, sin el prefijo ni el UUID. */
export function nombreDeAdjuntoFacturacionRef(ref: string): string {
  const base = ref.split("/").pop() ?? ref;
  const idx = base.indexOf("_");
  return idx >= 0 ? base.slice(idx + 1) : base;
}

/** Lectura de CFDI (petición del usuario): al cargar el XML de una factura de
 * Agencia/Vendedor/Afiliado, precarga Subtotal/IVA. Endpoint SEPARADO de `subir()` —
 * lee el archivo directo, independiente de si ya se subió a almacenamiento. */
export const cfdiApi = {
  async leer(archivo: File): Promise<LecturaCfdi> {
    const fd = new FormData();
    fd.append("archivo", archivo);
    const { data } = await apiClient.post<LecturaCfdi>(`${BASE}/cfdi/leer`, fd);
    return data;
  },
};

/** Resultado de `POST /facturacion/clientes/cfdi-timbrado/leer` (ADR-296, petición del
 * usuario) — `ok=false` NO es un error: el usuario sigue pudiendo capturar los 3 campos
 * a mano. Distinto de `LecturaCfdi` (ese lee Subtotal/IVA de una factura de PROVEEDOR;
 * este lee el Timbre Fiscal Digital del XML ya timbrado que regresa el PAC). */
export interface LecturaTimbre {
  ok: boolean;
  motivo: string | null;
  folio_fiscal_sat: string | null;
  fecha_timbrado: string | null;
  serie_timbrado: string | null;
}

/** Lectura del Timbre Fiscal Digital (ADR-296): al cargar el XML YA TIMBRADO en
 * "Registrar respuesta del timbrado" (Factura, Nota de Crédito), precarga folio
 * fiscal/fecha de timbrado/certificado. Endpoint SEPARADO de `subir()` — lee el
 * archivo directo, independiente de si ya se subió a almacenamiento. */
export const cfdiTimbradoApi = {
  async leer(archivo: File): Promise<LecturaTimbre> {
    const fd = new FormData();
    fd.append("archivo", archivo);
    const { data } = await apiClient.post<LecturaTimbre>(
      `${BASE}/clientes/cfdi-timbrado/leer`,
      fd,
    );
    return data;
  },
};

// ── FacturaAfiliado ───────────────────────────────────────────────────────────
export interface FiltrosFacturaAfiliado extends ListParams {
  estatus_factura_afiliado?: string;
  afiliado_id?: string;
}

export const facturaAfiliadoApi = {
  async list(params?: FiltrosFacturaAfiliado) {
    const { data } = await apiClient.get<Page<FacturaAfiliado>>(`${BASE}/afiliados`, { params });
    return data;
  },
  async create(payload: FacturaAfiliadoCreate) {
    const { data } = await apiClient.post<FacturaAfiliado>(`${BASE}/afiliados`, payload);
    return data;
  },
  async actualizar(id: string, payload: FacturaAfiliadoUpdate) {
    const { data } = await apiClient.put<FacturaAfiliado>(`${BASE}/afiliados/${id}`, payload);
    return data;
  },
  async asignaciones(id: string) {
    const { data } = await apiClient.get<FacturaAfiliadoOrden[]>(`${BASE}/afiliados/${id}/ordenes`);
    return data;
  },
  /** Combo "Folio de la Orden Interna" del alta: OE `cerrada` de ese afiliado, sin las
   *  que ya tienen factura registrada en OTRA (petición del usuario). Al editar,
   *  `excluirDeFacturaId` es la propia factura: sus asignaciones no cuentan como "ya
   *  facturadas", para no desaparecer del combo mientras se edita. */
  async ordenesFacturables(afiliadoId: string, excluirDeFacturaId?: string | null) {
    const { data } = await apiClient.get<OrdenEstacionFacturableAfiliado[]>(
      `${BASE}/afiliados/ordenes-facturables`,
      { params: { afiliado_id: afiliadoId, excluir_de_factura_id: excluirDeFacturaId || undefined } },
    );
    return data;
  },
  /** Transiciones operativas de CxP. `autorizada` NO pasa por aquí (403). */
  async cambiarEstatus(id: string, estatus: EstatusProveedor) {
    const { data } = await apiClient.post<FacturaAfiliado>(`${BASE}/afiliados/${id}/estatus`, {
      estatus,
    });
    return data;
  },
  /** Canal dedicado: solo Dirección/Admin (ADR-046). */
  async autorizar(id: string) {
    const { data } = await apiClient.post<FacturaAfiliado>(`${BASE}/afiliados/${id}/autorizar`);
    return data;
  },
};

// ── FacturaAgencia ────────────────────────────────────────────────────────────
export interface FiltrosFacturaAgencia extends ListParams {
  estatus_factura_agencia?: string;
  agencia_id?: string;
}

export const facturaAgenciaApi = {
  async list(params?: FiltrosFacturaAgencia) {
    const { data } = await apiClient.get<Page<FacturaAgencia>>(`${BASE}/agencias`, { params });
    return data;
  },
  async create(payload: FacturaAgenciaCreate) {
    const { data } = await apiClient.post<FacturaAgencia>(`${BASE}/agencias`, payload);
    return data;
  },
  async actualizar(id: string, payload: FacturaAgenciaUpdate) {
    const { data } = await apiClient.put<FacturaAgencia>(`${BASE}/agencias/${id}`, payload);
    return data;
  },
  /** Órdenes acumuladas en esta factura (detalle + precargado al editar). */
  async ordenes(id: string) {
    const { data } = await apiClient.get<FacturaAgenciaOrden[]>(`${BASE}/agencias/${id}/ordenes`);
    return data;
  },
  /** Combo "Buscar y agregar" del alta/edición: OC cerrada/facturada/cobrada de esa
   *  agencia, sin las que ya tienen factura registrada en OTRA (ADR-264). Al editar,
   *  `excluirDeFacturaId` es la propia factura: sus asignaciones no cuentan como "ya
   *  facturadas". */
  async ordenesFacturables(agenciaId: string, excluirDeFacturaId?: string | null) {
    const { data } = await apiClient.get<OrdenClienteFacturableAgencia[]>(
      `${BASE}/agencias/ordenes-facturables`,
      { params: { agencia_id: agenciaId, excluir_de_factura_id: excluirDeFacturaId || undefined } },
    );
    return data;
  },
  async cambiarEstatus(id: string, estatus: EstatusProveedor) {
    const { data } = await apiClient.post<FacturaAgencia>(`${BASE}/agencias/${id}/estatus`, {
      estatus,
    });
    return data;
  },
  async autorizar(id: string) {
    const { data } = await apiClient.post<FacturaAgencia>(`${BASE}/agencias/${id}/autorizar`);
    return data;
  },
};

// ── FacturaVendedor ───────────────────────────────────────────────────────────
export interface FiltrosFacturaVendedor extends ListParams {
  estatus_factura_vendedor?: string;
  vendedor_id?: string;
}

export const facturaVendedorApi = {
  async list(params?: FiltrosFacturaVendedor) {
    const { data } = await apiClient.get<Page<FacturaVendedor>>(`${BASE}/vendedores`, { params });
    return data;
  },
  async create(payload: FacturaVendedorCreate) {
    const { data } = await apiClient.post<FacturaVendedor>(`${BASE}/vendedores`, payload);
    return data;
  },
  async actualizar(id: string, payload: FacturaVendedorUpdate) {
    const { data } = await apiClient.put<FacturaVendedor>(`${BASE}/vendedores/${id}`, payload);
    return data;
  },
  /** Órdenes acumuladas en esta factura (detalle + precargado al editar). */
  async ordenes(id: string) {
    const { data } = await apiClient.get<FacturaVendedorOrden[]>(`${BASE}/vendedores/${id}/ordenes`);
    return data;
  },
  /** Combo "Buscar y agregar" del alta/edición: OC cerrada/facturada/cobrada cuyo
   *  vendedor principal es el elegido, sin las que ya tienen factura registrada en
   *  OTRA (ADR-264). Al editar, `excluirDeFacturaId` es la propia factura. */
  async ordenesFacturables(vendedorId: string, excluirDeFacturaId?: string | null) {
    const { data } = await apiClient.get<OrdenClienteFacturableVendedor[]>(
      `${BASE}/vendedores/ordenes-facturables`,
      { params: { vendedor_id: vendedorId, excluir_de_factura_id: excluirDeFacturaId || undefined } },
    );
    return data;
  },
  async cambiarEstatus(id: string, estatus: EstatusProveedor) {
    const { data } = await apiClient.post<FacturaVendedor>(`${BASE}/vendedores/${id}/estatus`, {
      estatus,
    });
    return data;
  },
  async autorizar(id: string) {
    const { data } = await apiClient.post<FacturaVendedor>(`${BASE}/vendedores/${id}/autorizar`);
    return data;
  },
};

// ── CostoAdicional ────────────────────────────────────────────────────────────
export interface FiltrosCosto extends ListParams {
  tipo_costo?: string;
  periodo_contable?: string;
}

export const costoApi = {
  async list(params?: FiltrosCosto) {
    const { data } = await apiClient.get<Page<CostoAdicional>>(`${BASE}/costos`, { params });
    return data;
  },
  async create(payload: CostoAdicionalCreate) {
    const { data } = await apiClient.post<CostoAdicional>(`${BASE}/costos`, payload);
    return data;
  },
};

// ── Bandeja "Listas para facturar" ────────────────────────────────────────────
/** Órdenes en `orden_cerrada` SIN FacturaCliente. El `total` alimenta el contador del
 *  sidebar. Cuelga de su propio prefijo, no de `/clientes/...`: ahí `{item_id}` capturaría
 *  el segmento literal e intentaría leerlo como UUID. */
export async function ordenesPorFacturar(
  params?: ListParams & { anunciante_id?: string; agencia_id?: string },
) {
  const { data } = await apiClient.get<Page<OrdenPorFacturar>>(`${BASE}/ordenes-por-facturar`, {
    params,
  });
  return data;
}

/** Anunciantes con al menos `minimo` órdenes DIRECTAS disponibles: llena el combo de
 *  facturación múltiple POR ANUNCIANTE (ADR-201: ya no cuenta las "vía agencia"). Sin
 *  paginar — el backend lo devuelve completo porque es un combo. */
export async function anunciantesFacturables(minimo = 2): Promise<AnuncianteFacturable[]> {
  const { data } = await apiClient.get<AnuncianteFacturable[]>(
    `${BASE}/ordenes-por-facturar/anunciantes`,
    { params: { minimo } },
  );
  return data;
}

/** Agencias con al menos `minimo` órdenes "vía agencia" disponibles (ADR-201): llena el
 *  combo de facturación múltiple POR AGENCIA — espejo de `anunciantesFacturables`. */
export async function agenciasFacturables(minimo = 2): Promise<AgenciaFacturable[]> {
  const { data } = await apiClient.get<AgenciaFacturable[]>(
    `${BASE}/ordenes-por-facturar/agencias`,
    { params: { minimo } },
  );
  return data;
}

// ── Apoyo para los combos (leen de F1 y F0 por la API, sin importar sus módulos) ──
/** Órdenes que se pueden facturar: solo las `orden_cerrada` (precondición del backend). */
export async function ordenesFacturables(): Promise<OrdenFacturable[]> {
  const { data } = await apiClient.get<Page<OrdenFacturable>>("/ordenes/clientes", {
    params: { estatus_orden: "orden_cerrada", size: 100 },
  });
  return data.items;
}

export async function cuentasContables(): Promise<OpcionCatalogo[]> {
  const { data } = await apiClient.get<Page<{ cuenta_contable_id: string; codigo_cuenta: string; nombre_cuenta: string }>>(
    "/catalogos/cuentas-contables",
    { params: { activo: true, size: 100 } },
  );
  return data.items.map((c) => ({
    id: c.cuenta_contable_id,
    etiqueta: `${c.codigo_cuenta} · ${c.nombre_cuenta}`,
  }));
}

/** Claves de método de pago sugeridas desde `ConstantesSistema` (no hay FK — ver ADR de F2). */
export async function metodosDePago(): Promise<OpcionCatalogo[]> {
  const { data } = await apiClient.get<Page<{ clave: string; descripcion: string }>>(
    "/catalogos/constantes",
    { params: { grupo: "MetodoPago", activo: true, size: 100 } },
  );
  return data.items.map((c) => ({ id: c.clave, etiqueta: `${c.clave} · ${c.descripcion}` }));
}

/** Claves de forma de pago sugeridas desde `ConstantesSistema` (no hay FK — ADR-065 bis:
 *  antes se resolvía sola del catálogo, ahora se captura por factura como MetodoPago). */
export async function formasDePago(): Promise<OpcionCatalogo[]> {
  const { data } = await apiClient.get<Page<{ clave: string; descripcion: string }>>(
    "/catalogos/constantes",
    { params: { grupo: "FormaPago", activo: true, size: 100 } },
  );
  return data.items.map((c) => ({ id: c.clave, etiqueta: `${c.clave} · ${c.descripcion}` }));
}

export async function afiliadosActivos(): Promise<OpcionCatalogo[]> {
  const { data } = await apiClient.get<Page<{ afiliado_id: string; nombre_afiliado: string }>>(
    "/catalogos/afiliados",
    { params: { activo: true, size: 100 } },
  );
  return data.items.map((a) => ({ id: a.afiliado_id, etiqueta: a.nombre_afiliado }));
}

export async function agenciasActivas(): Promise<OpcionCatalogo[]> {
  const { data } = await apiClient.get<Page<{ agencia_id: string; nombre_agencia: string }>>(
    "/catalogos/agencias",
    { params: { activo: true, size: 100 } },
  );
  return data.items.map((a) => ({ id: a.agencia_id, etiqueta: a.nombre_agencia }));
}

export async function vendedoresActivos(): Promise<OpcionCatalogo[]> {
  const { data } = await apiClient.get<Page<{ vendedor_id: string; nombre_vendedor: string }>>(
    "/catalogos/vendedores",
    { params: { activo: true, size: 100 } },
  );
  return data.items.map((v) => ({ id: v.vendedor_id, etiqueta: v.nombre_vendedor }));
}

/** ADR-282: genera la Requisicion de pago de una Factura de afiliado/agencia/vendedor ya
 *  `autorizada`, directo desde su propia pantalla — pega a `/cobranza/requisiciones` sin
 *  pasar por el módulo `cobranza` del frontend (ver docstring de `RequisicionDesdeFacturaCreate`
 *  en `types.ts`). El backend valida de nuevo "autorizada + sin requisición previa"
 *  (409/400 si no) — esto solo evita el viaje redondo cuando ya se sabe que no aplica. */
export async function crearRequisicionDesdeFactura(
  payload: RequisicionDesdeFacturaCreate,
): Promise<RequisicionDesdeFacturaRead> {
  const { data } = await apiClient.post<RequisicionDesdeFacturaRead>(
    "/cobranza/requisiciones",
    payload,
  );
  return data;
}
