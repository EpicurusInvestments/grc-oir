/** Tipos de F2 — Facturación. Espejo de los schemas `*Read` del backend.
 *
 * Los montos llegan como STRING (el backend serializa `Decimal`, no `float`): se muestran
 * con `formatoMoneda` y NUNCA se operan en el front — todo cálculo vive en el servicio.
 */

// ── Estados ───────────────────────────────────────────────────────────────────
export const ESTADOS_FACTURACION = [
  "preparada",
  "enviada_a_timbrado",
  "timbrada",
  "entregada",
  // Timbrado real vía EGRID (petición del usuario, 2026-12-05): cancelar una factura
  // ya timbrada deja de ser instantáneo — queda aquí hasta que el scheduler confirme
  // con EGRID que el SAT ya la canceló (o la regresa a timbrada/entregada si la
  // rechaza). No forma parte de `FLUJO_FACTURACION`, igual que "cancelada".
  "pendiente_cancelado_pac",
  "cobrada",
  "cancelada",
] as const;
export type EstadoFacturacion = (typeof ESTADOS_FACTURACION)[number];

/** Ciclo de vida SIN la rama de cancelación: es lo que dibuja el timeline del detalle. */
export const FLUJO_FACTURACION = [
  "preparada",
  "enviada_a_timbrado",
  "timbrada",
  "entregada",
  "cobrada",
] as const;

export const ESTADO_FACTURACION_LABEL: Record<EstadoFacturacion, string> = {
  preparada: "Preparada",
  enviada_a_timbrado: "Enviada a timbrado",
  timbrada: "Timbrada",
  entregada: "Entregada",
  pendiente_cancelado_pac: "Pendiente cancelado PAC",
  cobrada: "Cobrada",
  cancelada: "Cancelada",
};

// ADR-282: se quitó el paso intermedio "en_revision" — ahora "recibida" pasa directo a
// "autorizada" (o se queda en "recibida" vía "Devolver a capturista").
export const ESTATUS_PROVEEDOR = ["recibida", "autorizada", "pagada"] as const;
export type EstatusProveedor = (typeof ESTATUS_PROVEEDOR)[number];

export const ESTATUS_PROVEEDOR_LABEL: Record<EstatusProveedor, string> = {
  recibida: "Recibida",
  autorizada: "Autorizada",
  pagada: "Pagada",
};

export const TIPOS_COSTO = ["nomina", "overhead"] as const;
export type TipoCosto = (typeof TIPOS_COSTO)[number];

export const TIPO_COSTO_LABEL: Record<TipoCosto, string> = {
  nomina: "Nómina",
  overhead: "Overhead",
};

// ── FacturaCliente ────────────────────────────────────────────────────────────
/** Una de las órdenes que cubre la factura (ADR-064). */
export interface OrdenDeFactura {
  orden_id: string;
  folio_orden: string;
  numero_orden_cliente: string;
  fecha_inicio_campania: string;
  fecha_fin_campania: string;
  subtotal: string;
}

/** Opción del combo de facturación múltiple: anunciante y cuántas órdenes tiene listas. */
export interface AnuncianteFacturable {
  anunciante_id: string;
  anunciante: string;
  ordenes: number;
}

/** Opción del combo de facturación múltiple POR AGENCIA (ADR-201) — espejo de
 *  `AnuncianteFacturable`. */
export interface AgenciaFacturable {
  agencia_id: string;
  agencia: string;
  ordenes: number;
}

export interface FacturaCliente {
  factura_id: string;
  numero_factura: string;
  numero_pedido: string | null;
  referencia_adicional: string | null;
  /** Todas las órdenes que cubre (ADR-064). */
  ordenes: OrdenDeFactura[];
  /** De la PRIMERA orden: identificador corto para la lista y el encabezado. */
  orden_id: string | null;
  empresa_facturadora_id: string;
  anunciante_id: string;
  agencia_id: string | null;
  razon_social_facturacion: string;
  rfc_facturacion: string;
  direccion_facturacion: string | null;
  /** Clave SAT (c_UsoCFDI, `AGREGADOS.UsoCFDI`). Se precarga del default del Anunciante
   *  en el alta (solo si el receptor es directo), pero es editable por factura. */
  uso_cfdi: string | null;
  descripcion_factura: string;
  observaciones_factura: string | null;
  fecha_inicio_transmision: string;
  fecha_fin_transmision: string;
  fecha_factura: string;
  fecha_entrega_factura: string | null;
  subtotal_factura: string;
  iva_factura: string;
  total_factura: string;
  cuenta_contable_id: string;
  metodo_pago_clave: string;
  /** Clave SAT (c_FormaPago, `AGREGADOS.MedioPago`). Antes se resolvía sola de un
   *  catálogo global; ahora se captura por factura, igual que metodo_pago_clave. */
  forma_pago_clave: string | null;
  /** ADR-223: 4 claves fiscales más, mismo patrón sin FK que metodo_pago_clave/
   *  forma_pago_clave (clave de `ConstantesSistema`, sin validar la relación). */
  clave_prod_serv: string | null;
  clave_unidad: string | null;
  moneda_sat: string | null;
  tipo_comprobante: string | null;
  /** Notas de Crédito (petición del usuario): solo aplican si `tipo_comprobante === "E"`. */
  motivo_nota_credito: string | null;
  tipo_relacion_sat: string | null;
  info_cuenta_pago: string | null;
  layout_factura: string | null;
  estado_facturacion: EstadoFacturacion;
  folio_fiscal_sat: string | null;
  fecha_timbrado: string | null;
  serie_timbrado: string | null;
  xml_path: string | null;
  pdf_path: string | null;
  /** ADR-248 (petición del usuario, "NEW FEATURE"): solo IDENTIFICA que esta factura en
   *  realidad se facturó en otro sistema (p.ej. OIR) — no cambia ningún cálculo: el
   *  monto para OIR sigue siendo `total_factura` de arriba, el que ya calculó este
   *  sistema.
   *
   *  Reutilizado (petición del usuario, 2026-12-15) como el control automático/manual
   *  del timbrado vía EGRID (reemplaza al `timbrado_via_egrid` del 2026-12-13): editable
   *  solo mientras `preparada`. Apagado (default) → el botón "Timbrar" manda directo a
   *  EGRID; prendido → vuelve el flujo manual de siempre ("Archivo plano" + "Marcar
   *  enviada a timbrado"). */
  facturado_en_sistema_externo: boolean;
  created_by: string;
  created_at: string;
  updated_at: string | null;
  /** Nombre de la empresa emisora, denormalizado por el backend para la lista. */
  empresa_facturadora: string | null;
  /** Folio de la OrdenCliente asociada, denormalizado por el backend (ADR-055). */
  folio_orden: string | null;
  /** IDs de las facturas relacionadas (ADR-062: N:N, no columna de esta tabla). Para una
   *  Nota de Crédito, trae exactamente 1: la factura de origen. */
  facturas_relacionadas_ids: string[];
  /** Timbrado real vía EGRID (petición del usuario, 2026-12-05): el `descripcion`/
   *  `motivo` exacto que EGRID regresó la última vez que rechazó un envío a timbrado o
   *  una solicitud de cancelación — `null` mientras no haya habido ningún rechazo. */
  ultimo_error_timbrado: string | null;
  ultimo_error_cancelacion: string | null;
}

/** Notas de Crédito (petición del usuario, con captura): `FacturaCliente` con
 *  `tipo_comprobante === "E"` — sin órdenes propias, montos negativos, relacionada con
 *  exactamente 1 factura de origen (`facturas_relacionadas_ids[0]`). */
export function esNotaCredito(f: Pick<FacturaCliente, "tipo_comprobante">): boolean {
  return f.tipo_comprobante === "E";
}

/** Notas de Crédito (petición del usuario, con captura): lista FIJA, ligada a reglas
 *  del SAT — no catálogo editable. */
export type MotivoNotaCredito =
  | "devolucion_total"
  | "devolucion_parcial"
  | "descuento"
  | "bonificacion";

export const MOTIVOS_NOTA_CREDITO: { value: MotivoNotaCredito; label: string }[] = [
  { value: "devolucion_total", label: "Devolución total" },
  { value: "devolucion_parcial", label: "Devolución parcial" },
  { value: "descuento", label: "Descuento" },
  { value: "bonificacion", label: "Bonificación" },
];

/** Lo que Facturación captura. Lo derivado y lo calculado los pone el servicio. */
export interface FacturaClienteCreate {
  /** Órdenes que cubrirá la factura (ADR-064). Una sola = flujo de siempre. Para una
   *  Nota de Crédito (`tipo_comprobante === "E"`) va VACÍA — no factura órdenes, se
   *  relaciona con otra factura vía `facturas_relacionadas_ids`. */
  ordenes_ids: string[];
  numero_factura: string;
  numero_pedido?: string | null;
  referencia_adicional?: string | null;
  /** N:N (ADR-062): facturas del mismo anunciante marcadas como relacionadas. */
  facturas_relacionadas_ids?: string[];
  descripcion_factura: string;
  observaciones_factura?: string | null;
  fecha_factura: string;
  cuenta_contable_id: string;
  metodo_pago_clave: string;
  forma_pago_clave: string;
  /** ADR-223: 4 claves fiscales más, obligatorias desde el alta (ver nota en
   *  `FacturaCliente` de arriba). */
  clave_prod_serv: string;
  clave_unidad: string;
  moneda_sat: string;
  tipo_comprobante: string;
  info_cuenta_pago?: string | null;
  layout_factura?: string | null;
  /** El receptor se DERIVA de la orden; estos tres campos lo sobrescriben si el usuario
   *  los ajusta (la pantalla aprobada los muestra editables). */
  razon_social_facturacion?: string | null;
  rfc_facturacion?: string | null;
  direccion_facturacion?: string | null;
  /** Si se omite, el servicio la precarga del `Anunciante.uso_cfdi_default` (solo si el
   *  receptor es el anunciante directo). */
  uso_cfdi?: string | null;
  // ── Notas de Crédito (petición del usuario, con captura) ──────────────────────
  // Solo se usan/exigen si `tipo_comprobante === "E"`.
  motivo_nota_credito?: MotivoNotaCredito | null;
  tipo_relacion_sat?: string | null;
  /** Monto a acreditar, como MAGNITUD POSITIVA (el backend lo niega antes de persistir
   *  — `subtotal_factura`/`iva_factura`/`total_factura` quedan negativos). */
  monto_nota_credito?: string | null;
  /** IVA a acreditar, como MAGNITUD POSITIVA (petición del usuario: editable, precargado
   *  del IVA de la factura de origen) — si se omite, el servicio calcula 16% del monto. */
  iva_nota_credito?: string | null;
}

/** Edición de `FacturaCliente` (`PUT /clientes/{id}`) — hoy solo se usa desde la
 *  pantalla para el check de timbrado (petición del usuario, 2026-12-13, reusa
 *  `facturado_en_sistema_externo` desde 2026-12-15); el backend acepta más campos
 *  (`FacturaClienteUpdate`) que aún no tienen UI de edición propia. */
export interface FacturaClienteUpdate {
  facturado_en_sistema_externo?: boolean;
}

export interface TimbrarInput {
  folio_fiscal_sat: string;
  fecha_timbrado: string;
  serie_timbrado?: string | null;
  xml_path?: string | null;
  pdf_path?: string | null;
}

// ── FacturaAfiliado ───────────────────────────────────────────────────────────
export interface FacturaAfiliado {
  factura_afiliado_id: string;
  afiliado_id: string;
  razon_social_afiliada: string | null;
  factura_emisora: string;
  fecha_factura_afiliado: string;
  monto_factura_afiliado: string;
  iva_factura_afiliado: string;
  total_factura_afiliado: string;
  archivo_nombre: string | null;
  archivo_path: string | null;
  /** Factura del afiliado subida en PDF/XML por separado (a diferencia de
   *  `archivo_nombre`/`archivo_path`, un campo legado sin usar desde ningún formulario). */
  archivo_pdf_path: string | null;
  archivo_xml_path: string | null;
  estatus_factura_afiliado: EstatusProveedor;
  created_by: string;
  created_at: string;
  updated_at: string | null;
  /** Cuántas OrdenEstacion tiene asignadas (columna "OE Asig." de la lista). Resuelto
   *  por el backend en lote — el front no necesita pedir `/ordenes` de cada factura. */
  ordenes_asignadas: number;
}

export interface FacturaAfiliadoCreate {
  afiliado_id: string;
  factura_emisora: string;
  fecha_factura_afiliado: string;
  monto_factura_afiliado: string;
  iva_factura_afiliado: string;
  archivo_nombre?: string | null;
  archivo_path?: string | null;
  archivo_pdf_path?: string | null;
  archivo_xml_path?: string | null;
  /** Folios de Orden Interna elegidos en el combo del alta (permite varios): si se
   *  mandan, el backend crea la factura Y la asigna a cada una en la misma transacción
   *  (cada una debe estar `cerrada`). El monto asignado a cada una es su propio
   *  `importe_emisora` — no una repartición del subtotal. Opcional. */
  ordenes_estacion_ids?: string[];
}

/** Edición (`PUT /afiliados/{id}`): hace todo lo que hace el alta — puede reasignar el
 *  afiliado y editar qué OI tiene asignadas (`ordenes_estacion_ids` deja las
 *  asignaciones EXACTAMENTE como pide la lista: agrega, quita, deja intactas las que
 *  siguen). El servicio rechaza con 409 si la factura ya está `autorizada`/`pagada`
 *  (edición solo antes de autorizar). */
export interface FacturaAfiliadoUpdate {
  afiliado_id?: string;
  factura_emisora?: string;
  fecha_factura_afiliado?: string;
  monto_factura_afiliado?: string;
  iva_factura_afiliado?: string;
  archivo_nombre?: string | null;
  archivo_path?: string | null;
  archivo_pdf_path?: string | null;
  archivo_xml_path?: string | null;
  ordenes_estacion_ids?: string[];
}

/** Fila del combo "Folio de la Orden Interna" (alta de FacturaAfiliado): una OE
 *  `cerrada` del afiliado elegido. `importe_emisora`/`iva_emisora`/`total_emisora` son
 *  lo que la emisora le cobra a OIR por esa OE — de ahí se precargan Monto/IVA/Total
 *  (quedan editables). */
export interface OrdenEstacionFacturableAfiliado {
  orden_estacion_id: string;
  folio_orden_estacion: string;
  nombre_estacion: string | null;
  importe_emisora: string;
  iva_emisora: string;
  total_emisora: string;
}

export interface FacturaAfiliadoOrden {
  id: string;
  factura_afiliado_id: string;
  orden_estacion_id: string;
  monto_asignado: string;
  notas_asignacion: string | null;
  /** Folio y nombre de la estación de la OE asignada — resueltos por el backend en
   *  lote, para no mostrar el UUID crudo en la lista de asignaciones. */
  folio_orden_estacion: string;
  nombre_estacion: string | null;
  /** Folio de la `OrdenCliente` ("orden de servicio") padre de la OE — petición del
   *  usuario: se usa como badge en el detalle de Requisiciones (Cobranza, F3). */
  folio_orden: string;
}

// ── FacturaAgencia ────────────────────────────────────────────────────────────
// ADR nuevo (petición del usuario, con captura, 2026-11-06) — SUSTITUYE el criterio de
// ADR-079: la relación con OrdenCliente deja de ser 1:1-por-factura (un solo `orden_id`)
// y pasa a ser N:M vía `FacturaAgenciaOrden`, mismo patrón que `FacturaAfiliadoOrden` —
// una factura de agencia acumula VARIAS órdenes, cada una con su propio % ya pactado.
export interface FacturaAgencia {
  factura_agencia_id: string;
  agencia_id: string;
  folio_factura_agencia: string | null;
  fecha_factura_agencia: string;
  /** Se CALCULAN en el backend por default (suma de las comisiones de las órdenes
   *  elegidas) — o se precargan/capturan manual (XML del proveedor), si se mandaron
   *  explícitos al guardar (fix, petición del usuario). */
  monto_factura_agencia: string;
  iva_factura_agencia: string;
  total_factura_agencia: string;
  /** Alias de `monto_factura_agencia` (mismo valor) — se conserva con este nombre
   *  porque la pantalla aprobada lo muestra en "Monto comisión". */
  comision_agencia: string;
  archivo_nombre: string | null;
  archivo_path: string | null;
  /** Factura de la agencia subida en PDF/XML por separado (ADR-079, mismo criterio que
   *  ADR-070 en FacturaAfiliado) — a diferencia de `archivo_nombre`/`archivo_path`, un
   *  campo legado sin usar desde ningún formulario. */
  archivo_pdf_path: string | null;
  archivo_xml_path: string | null;
  estatus_factura_agencia: EstatusProveedor;
  created_by: string;
  created_at: string;
  updated_at: string | null;
  /** Resuelto por el backend en lote — el front no pide la agencia aparte para mostrar
   *  su nombre en la lista y el detalle. */
  agencia: string | null;
  /** Cuántas OrdenCliente tiene esta factura (columna "Órdenes asig." de la lista) —
   *  mismo criterio que `ordenes_asignadas` en `FacturaAfiliado`. */
  ordenes_asignadas: number;
}

export interface FacturaAgenciaCreate {
  agencia_id: string;
  folio_factura_agencia?: string | null;
  fecha_factura_agencia: string;
  archivo_pdf_path?: string | null;
  archivo_xml_path?: string | null;
  /** Fix (petición del usuario): precargados desde el XML del proveedor (o a mano) —
   *  si se mandan, GANAN sobre el cálculo de comisión. Ambos o ninguno. */
  monto_factura_agencia?: string | null;
  iva_factura_agencia?: string | null;
  /** Órdenes elegidas en el combo "Buscar y agregar" (al menos 1: sin órdenes no hay
   *  comisión que calcular). El mismo orden puede estar en OTRAS facturas de agencia
   *  (parcialidades, ADR-079), pero no repetido en ESTA. */
  ordenes_ids: string[];
}

/** Edición (`PUT /agencias/{id}`): hace todo lo que hace el alta — puede reasignar la
 *  agencia y editar qué órdenes tiene asignadas (`ordenes_ids` reconcilia EXACTAMENTE
 *  como pide la lista: agrega, quita, deja intactas las que siguen). El servicio
 *  rechaza con 409 si la factura ya está `autorizada`/`pagada`. */
export interface FacturaAgenciaUpdate {
  agencia_id?: string;
  folio_factura_agencia?: string | null;
  fecha_factura_agencia?: string;
  archivo_pdf_path?: string | null;
  archivo_xml_path?: string | null;
  monto_factura_agencia?: string | null;
  iva_factura_agencia?: string | null;
  ordenes_ids?: string[];
}

/** Fila del combo "Buscar y agregar" (alta/edición de FacturaAgencia): una OC
 *  `orden_cerrada` de la agencia elegida. `total` alimenta la previsualización en vivo
 *  de la comisión de ESA orden (`total * %/100`); el `%` que se usaría es el de la
 *  orden (`porcentaje_comision_agencia_snap`) si lo tiene, si no el default del
 *  catálogo de la agencia — mismo respaldo que usa el backend al calcular. */
export interface OrdenClienteFacturableAgencia {
  orden_id: string;
  folio_orden: string;
  numero_orden_cliente: string;
  anunciante: string | null;
  producto: string | null;
  total: string;
  porcentaje_comision_agencia_snap: string | null;
  porcentaje_comision_agencia_default: string | null;
}

/** Fila de `FacturaAgenciaOrden` (puente N:M) — una orden acumulada en una factura de
 *  agencia, con su `%` congelado al agregarla y la comisión ya calculada sobre esa
 *  orden. `folio_orden`/`numero_orden_cliente`/`anunciante`/`producto`/`orden_total` se
 *  resuelven en el backend en lote (mismo criterio que `FacturaAfiliadoOrden`). */
export interface FacturaAgenciaOrden {
  id: string;
  factura_agencia_id: string;
  orden_id: string;
  porcentaje_comision_snap: string;
  comision_calculada: string;
  folio_orden: string;
  numero_orden_cliente: string;
  anunciante: string | null;
  producto: string | null;
  orden_total: string | null;
}

// ── FacturaVendedor ───────────────────────────────────────────────────────────
/** Entidad NUEVA, sin equivalente en la spec BD v2 — paridad exacta de FacturaAgencia,
 *  pero para la comisión del vendedor PRINCIPAL de la orden (no el secundario). A
 *  diferencia de `FacturaAgencia`, no lleva `archivo_nombre`/`archivo_path`: al ser
 *  nueva, no arrastra los campos legado que esas dos entidades sí tienen desde antes
 *  de separar PDF/XML.
 *
 *  ADR nuevo (petición del usuario, con captura, 2026-11-06) — mismo cambio que
 *  ADR-239 hizo para `FacturaAgencia`: la relación con OrdenCliente deja de ser
 *  1:1-por-factura y pasa a ser N:M vía `FacturaVendedorOrden`. */
export interface FacturaVendedor {
  factura_vendedor_id: string;
  vendedor_id: string;
  folio_factura_vendedor: string | null;
  fecha_factura_vendedor: string;
  /** Se CALCULAN en el backend por default (suma de las comisiones de las órdenes
   *  elegidas) — o se precargan/capturan manual (XML del proveedor), si se mandaron
   *  explícitos al guardar (fix, petición del usuario). */
  monto_factura_vendedor: string;
  iva_factura_vendedor: string;
  total_factura_vendedor: string;
  /** Alias de `monto_factura_vendedor` (mismo valor). */
  comision_vendedor: string;
  archivo_pdf_path: string | null;
  archivo_xml_path: string | null;
  estatus_factura_vendedor: EstatusProveedor;
  created_by: string;
  created_at: string;
  updated_at: string | null;
  /** Resuelto por el backend en lote. */
  vendedor: string | null;
  /** Cuántas OrdenCliente tiene esta factura (columna "Órdenes asig." de la lista). */
  ordenes_asignadas: number;
}

export interface FacturaVendedorCreate {
  vendedor_id: string;
  folio_factura_vendedor?: string | null;
  fecha_factura_vendedor: string;
  archivo_pdf_path?: string | null;
  archivo_xml_path?: string | null;
  /** Fix (petición del usuario): precargados desde el XML del proveedor (o a mano) —
   *  si se mandan, GANAN sobre el cálculo de comisión. Ambos o ninguno. */
  monto_factura_vendedor?: string | null;
  iva_factura_vendedor?: string | null;
  /** Órdenes elegidas en el combo "Buscar y agregar" (al menos 1). */
  ordenes_ids: string[];
}

/** Edición (`PUT /vendedores/{id}`): igual que `FacturaAgenciaUpdate`, puede reasignar
 *  vendedor y editar qué órdenes tiene asignadas. El servicio rechaza con 409 si ya
 *  está `autorizada`/`pagada`. */
export interface FacturaVendedorUpdate {
  vendedor_id?: string;
  folio_factura_vendedor?: string | null;
  fecha_factura_vendedor?: string;
  archivo_pdf_path?: string | null;
  archivo_xml_path?: string | null;
  monto_factura_vendedor?: string | null;
  iva_factura_vendedor?: string | null;
  ordenes_ids?: string[];
}

/** Fila del combo "Buscar y agregar" (alta/edición de FacturaVendedor): una OC
 *  `orden_cerrada` cuyo `vendedor_principal_id` es el vendedor elegido. El `%` que se
 *  usaría es el de la orden (`porcentaje_comision_vendedor_snap`) si lo tiene, si no
 *  el default del catálogo del vendedor. */
export interface OrdenClienteFacturableVendedor {
  orden_id: string;
  folio_orden: string;
  numero_orden_cliente: string;
  anunciante: string | null;
  producto: string | null;
  total: string;
  porcentaje_comision_vendedor_snap: string | null;
  porcentaje_comision_vendedor_default: string | null;
}

/** Fila de `FacturaVendedorOrden` (puente N:M) — mismo criterio que
 *  `FacturaAgenciaOrden`. */
export interface FacturaVendedorOrden {
  id: string;
  factura_vendedor_id: string;
  orden_id: string;
  porcentaje_comision_snap: string;
  comision_calculada: string;
  folio_orden: string;
  numero_orden_cliente: string;
  anunciante: string | null;
  producto: string | null;
  orden_total: string | null;
}

// ── CostoAdicional ────────────────────────────────────────────────────────────
export interface CostoAdicional {
  costo_id: string;
  tipo_costo: TipoCosto;
  orden_id: string | null;
  descripcion_costo: string;
  periodo_contable: string;
  monto_costo: string;
  archivo_nombre: string | null;
  archivo_path: string | null;
  created_by: string;
  created_at: string;
  updated_at: string | null;
}

export interface CostoAdicionalCreate {
  tipo_costo: TipoCosto;
  orden_id?: string | null;
  descripcion_costo: string;
  periodo_contable: string;
  monto_costo: string;
}

// ── Apoyo para los combos ─────────────────────────────────────────────────────
/** Subconjunto de `OrdenCliente` (F1) que F2 necesita para elegir qué facturar. */
export interface OrdenFacturable {
  orden_id: string;
  folio_orden: string;
  numero_orden_cliente: string;
  total: string;
  agencia_id: string | null;
}

export interface OpcionCatalogo {
  id: string;
  etiqueta: string;
}

/** Fila de la bandeja "Listas para facturar": OC cerrada que aún no tiene factura.
 *
 * El backend devuelve los NOMBRES ya resueltos (anunciante, agencia, vendedor) para que
 * la tarjeta no dispare tres consultas de catálogo por renglón.
 */
export interface OrdenPorFacturar {
  orden_id: string;
  folio_orden: string;
  numero_orden_cliente: string;
  anunciante_id: string;
  anunciante: string;
  /** `null` = trato directo con el anunciante, sin agencia. */
  agencia: string | null;
  vendedor: string | null;
  producto: string | null;
  /** ADR-280 (petición del usuario): para la sugerencia de Concepto, que replica la
   *  misma plantilla que arma el archivo plano por cada orden. */
  marca: string | null;
  fecha_inicio_campania: string;
  fecha_fin_campania: string;
  subtotal: string;
  total: string;
  // ── Para pre-cargar el formulario de alta (pantalla aprobada) ──
  empresa_emisora: string | null;
  /** Tarifa pactada por spot (ADR-224) — el "costo del spot" de la sugerencia de
   *  Concepto. No se deriva de subtotal/total_spots: con bonificables (ADR-067) esa
   *  división ya no da la tarifa real pactada. */
  precio_unitario: string | null;
  total_spots: number | null;
  duracion_spot: string | null;
  facturacion_directa_cliente: boolean;
  receptor_razon_social: string | null;
  receptor_rfc: string | null;
  receptor_direccion: string | null;
  /** Sugerencia de `AGREGADOS.UsoCFDI` (el formulario la precarga, editable). Solo existe
   *  si el receptor es el Anunciante directo — la Agencia no tiene esa columna. */
  receptor_uso_cfdi_default: string | null;
  /** Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): nota capturada
   *  en el Cierre de F1 — se muestra en "Concepto y observaciones", no editable. */
  notas_facturacion: string | null;
  /** Checkbox del Cierre — si viene en `true`, el formulario precarga "Por conducto de
   *  <agencia>" en Observaciones adicionales. */
  facturacion_por_conducto_agencia: boolean;
}

// ── Requisición embebida (ADR-282) ──────────────────────────────────────────────
/** ADR-282 (petición del usuario, con captura): desde cada pantalla de Factura
 * (Afiliado/Agencia/Vendedor, ya `autorizada`) se puede generar directo su Requisicion
 * de pago, sin pasar por "Requisiciones de pago". Este tipo es una copia MÍNIMA y LOCAL
 * del payload que espera `POST /cobranza/requisiciones` — Facturación NO importa nada
 * del módulo `cobranza` (misma regla de capas que el backend: cobranza depende de
 * facturacion, nunca al revés). Solo cubre los 3 tipos con factura de origen;
 * `comision_agencia` sigue dándose de alta en Requisiciones de pago. */
export type TipoRequisicionDesdeFactura = "pago_afiliado" | "pago_agencia" | "comision_vendedor";

export interface RequisicionDesdeFacturaCreate {
  tipo_requisicion: TipoRequisicionDesdeFactura;
  numero_oc_sap?: string | null;
  monto_requisicion: string;
  observaciones_cuentas_por_pagar?: string | null;
  afiliado_id?: string | null;
  factura_afiliado_id?: string | null;
  agencia_id?: string | null;
  factura_agencia_id?: string | null;
  vendedor_comision_id?: string | null;
  factura_vendedor_id?: string | null;
}

export interface RequisicionDesdeFacturaRead {
  requisicion_id: string;
  numero_requisicion: string;
}
