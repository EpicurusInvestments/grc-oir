/** Facturas al cliente (F2) — lista + panel de detalle.
 *
 * Estructura tomada de la pantalla aprobada `Fase_2_-_Facturacion.html`: la tabla lleva
 * 8 columnas (número, pedido, receptor, emisora, fecha, total, folio fiscal y estado) y
 * el panel abre con el timeline del ciclo de vida y las tres tarjetas de importes ANTES de
 * cualquier otro dato. Los filtros son los del prototipo más «Entregadas» (pedido del
 * equipo): agrupan estados, no hay uno por cada uno.
 *
 * Las acciones se muestran SOLO cuando la transición es válida desde el estado actual: la
 * UI no ofrece un botón que el servidor rechazaría con 409. El backend valida siempre —
 * esto es UX.
 *
 * Timbrar y cancelar tienen efecto colateral sobre la `OrdenCliente` (el handoff de F2 y
 * su reversión, ADR-047). Ambos lo advierten, porque desde esta pantalla no se ve la orden
 * que se está moviendo.
 */

import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { ApiRequestError } from "@/shared/lib/apiClient";
import { CatalogToolbar, ConfirmDialog, DetailEmpty, FieldTag, ListDetailLayout, Paginator } from "@/shared/ui";

import { NotaCreditoForm } from "../components/NotaCreditoForm";
import { RegistrarTimbradoForm } from "../components/RegistrarTimbradoForm";
import { adjuntosFacturacionApi, facturaClienteApi } from "../../api";
import { badgeEstadoFactura, fmtFecha, fmtFolio, fmtMoneda, oGuion } from "../../format";
import { useFacturasCliente, useFacturasDelAnunciante, useOrdenesPorFacturar } from "../../hooks";
import {
  ESTADO_FACTURACION_LABEL,
  esNotaCredito,
  FLUJO_FACTURACION,
  MOTIVOS_NOTA_CREDITO,
  type EstadoFacturacion,
  type FacturaCliente,
  type FacturaClienteCreate,
  type TimbrarInput,
} from "../../types";

/** Oculta el botón "Ver en Cobranza (F3)" del panel de detalle a pedido del equipo
 *  (2026-11-05). La navegación y su condición de estado se dejan intactas: poner esto en
 *  `true` lo reactiva sin tocar nada más. */
const MOSTRAR_BOTON_VER_EN_COBRANZA = false;

/** Filtros de la pantalla aprobada, más «Entregadas» (pedido del equipo): sigue sin haber
 *  uno por cada estado — «Pendientes timbrar» agrupa `preparada` y `enviada_a_timbrado`. */
type Filtro =
  | "todas"
  | "pendientes_timbrar"
  | "timbradas"
  | "entregadas"
  | "cobradas"
  | "notas_credito";

const FILTROS: { key: Filtro; label: string }[] = [
  { key: "todas", label: "Todas" },
  { key: "pendientes_timbrar", label: "Pendientes timbrar" },
  { key: "timbradas", label: "Timbradas" },
  { key: "entregadas", label: "Entregadas" },
  { key: "cobradas", label: "Cobradas" },
  // Notas de Crédito (petición del usuario, con captura): filtra por `tipo_comprobante`,
  // no por `estado_facturacion` — mismo criterio de "resolver en cliente" que
  // `pendientes_timbrar` (ver `items` más abajo), una NC puede estar en cualquier estado.
  { key: "notas_credito", label: "Notas de crédito" },
];

/** Filtros que el BACKEND resuelve por estado. `pendientes_timbrar` no está aquí: agrupa
 *  dos estados y la API filtra por uno solo, así que se resuelve en el cliente. */
const ESTADO_POR_FILTRO: Partial<Record<Filtro, EstadoFacturacion>> = {
  timbradas: "timbrada",
  entregadas: "entregada",
  cobradas: "cobrada",
};

/** Etiquetas del timeline; el prototipo abrevia el primer paso a "Prep.". */
const PASO_LABEL: Record<(typeof FLUJO_FACTURACION)[number], string> = {
  preparada: "Prep.",
  enviada_a_timbrado: "Enviada",
  timbrada: "Timbrada",
  entregada: "Entregada",
  cobrada: "Cobrada",
};

/** Ciclo de vida de la factura, gemelo del timeline de F1. */
function Timeline({ estado }: { estado: EstadoFacturacion }) {
  if (estado === "cancelada") {
    return (
      <div className="state-msg" style={{ margin: "8px 0 14px" }}>
        Factura cancelada
      </div>
    );
  }
  const actual = FLUJO_FACTURACION.indexOf(estado as (typeof FLUJO_FACTURACION)[number]);
  return (
    <div className="timeline">
      {FLUJO_FACTURACION.map((paso, i) => (
        <div key={paso} className={`tl-step ${i < actual ? "done" : i === actual ? "current" : ""}`}>
          <div className="tl-dot">{i < actual ? "✓" : i + 1}</div>
          <div className="tl-lbl">{PASO_LABEL[paso]}</div>
        </div>
      ))}
    </div>
  );
}

interface Props {
  onIrAListasParaFacturar: () => void;
}

export function FacturasClientePage({ onIrAListasParaFacturar }: Props) {
  const navigate = useNavigate();
  const [filtro, setFiltro] = useState<Filtro>("todas");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  const [selected, setSelected] = useState<FacturaCliente | null>(null);
  const [modo, setModo] = useState<"view" | "timbrar" | "nota_credito">("view");
  const [errorAccion, setErrorAccion] = useState<string | null>(null);
  const [faltantes, setFaltantes] = useState<string[] | null>(null);
  // Fix (petición del usuario): "Cancelar" ahora exige motivo — antes se cancelaba
  // directo, sin diálogo, y se rechazaba con 400 si ya había cobros recibidos; ahora
  // cancela en cascada (mismo criterio que "Cancelar pago" en Cobranza, ADR-286).
  const [aCancelar, setACancelar] = useState<FacturaCliente | null>(null);
  const [motivoCancelacion, setMotivoCancelacion] = useState("");

  // "Pendientes timbrar" agrupa los DOS estados previos al folio fiscal; el backend filtra
  // por un solo estado, así que ese filtro se resuelve sobre la página ya cargada.
  const filtros = {
    page,
    size,
    q: q || undefined,
    estado_facturacion: ESTADO_POR_FILTRO[filtro],
  };
  const { list, crear, actualizar, enviarATimbrado, timbrarViaEgrid, timbrar, entregar, cancelar } =
    useFacturasCliente(filtros);
  // Solo para saber si queda algo por facturar y así habilitar/inhabilitar el botón del
  // header — la bandeja en sí vive en «Listas para facturar» (ADR pendiente de numerar).
  const porFacturar = useOrdenesPorFacturar({ page: 1, size: 1 });
  const hayOrdenesPorFacturar = (porFacturar.data?.total ?? 0) > 0;
  // Facturas relacionadas (ADR-062): mismo catálogo que alimenta el combo del alta, para
  // resolver número/estado de cada id sin pedirlas una por una.
  const facturasDelAnunciante = useFacturasDelAnunciante(selected?.anunciante_id);

  const mensajeDeError = (e: unknown): string =>
    e instanceof ApiRequestError ? e.message : "Ocurrió un error inesperado.";

  const seleccionar = (f: FacturaCliente) => {
    setSelected(f);
    setModo("view");
    setErrorAccion(null);
    setFaltantes(null);
  };

  const ejecutar = async (accion: () => Promise<FacturaCliente>) => {
    setErrorAccion(null);
    try {
      setSelected(await accion());
    } catch (e) {
      setErrorAccion(mensajeDeError(e));
    }
  };

  const confirmarCancelarFactura = async () => {
    if (!aCancelar) return;
    await ejecutar(() =>
      cancelar.mutateAsync({ id: aCancelar.factura_id, motivo: motivoCancelacion.trim() }),
    );
    setACancelar(null);
    setMotivoCancelacion("");
  };

  // ADR-206 (petición del usuario): una vez timbrada, el detalle permite descargar
  // tanto el PDF como el XML ya cargados, y además VER (visor de solo consulta,
  // `verEnVisor` — pestaña nueva, imprimible desde ahí, sin editar nada) el PDF — el
  // XML no tiene un visor con sentido (ADR-203: no es un documento visual), así que
  // solo se puede descargar. Mismos endpoints que ya usa `AdjuntoFacturaInput` en el
  // alta/edición del timbrado, aquí de solo lectura.
  const descargarAdjuntoFactura = async (ref: string) => {
    setErrorAccion(null);
    try {
      await adjuntosFacturacionApi.ver(ref);
    } catch (e) {
      setErrorAccion(mensajeDeError(e));
    }
  };

  const verPdfFactura = async (ref: string) => {
    setErrorAccion(null);
    try {
      await adjuntosFacturacionApi.verEnVisor(ref);
    } catch (e) {
      setErrorAccion(mensajeDeError(e));
    }
  };

  const descargarArchivo = async (f: FacturaCliente) => {
    setErrorAccion(null);
    setFaltantes(null);
    try {
      // El backend genera el archivo aunque falten campos fiscales: sirve para revisarlo.
      // Lo que NO puede pasar es que alguien lo mande al PAC sin saber que va incompleto.
      setFaltantes(await facturaClienteApi.descargarArchivoPlano(f.factura_id, f.numero_factura));
    } catch (e) {
      setErrorAccion(mensajeDeError(e));
    }
  };

  // El aviso "archivo completo" es una confirmación, no algo que haya que leer con calma
  // (a diferencia del de "incompleto", que lista los campos que faltan y sí debe quedarse
  // hasta que el usuario lo cierre o cambie de factura): se autocierra solo, como un toast.
  useEffect(() => {
    if (faltantes?.length !== 0) return;
    const id = setTimeout(() => setFaltantes(null), 4000);
    return () => clearTimeout(id);
  }, [faltantes]);

  // Check "Facturado en sistema externo" (petición del usuario, 2026-12-13, reusando
  // este campo ya existente desde 2026-12-15 — ver ADR-302/303 en docs/arquitectura.md):
  // decide, por factura, entre el flujo automático (botón "Timbrar") y el manual de
  // siempre ("Archivo plano" + "Marcar enviada a timbrado"). Prendido = manual. Solo
  // editable mientras `preparada` — el backend lo rechaza con 409 fuera de ese estado.
  const onCambiarFacturadoEnSistemaExterno = (valor: boolean) =>
    ejecutar(() =>
      actualizar.mutateAsync({
        id: selected!.factura_id,
        data: { facturado_en_sistema_externo: valor },
      }),
    );

  const onTimbrar = async (data: TimbrarInput) => {
    if (!selected) return;
    setErrorAccion(null);
    try {
      setSelected(await timbrar.mutateAsync({ id: selected.factura_id, data }));
      setModo("view");
    } catch (e) {
      setErrorAccion(mensajeDeError(e));
    }
  };

  const onCrearNotaCredito = async (data: FacturaClienteCreate) => {
    setErrorAccion(null);
    try {
      await crear.mutateAsync(data);
      setModo("view");
    } catch (e) {
      setErrorAccion(mensajeDeError(e));
    }
  };

  // ── panel de detalle ────────────────────────────────────────────────────────
  let detail;
  if (modo === "timbrar" && selected) {
    detail = (
      <RegistrarTimbradoForm
        numeroFactura={selected.numero_factura}
        submitting={timbrar.isPending}
        submitError={errorAccion}
        onConfirm={onTimbrar}
        onCancel={() => {
          setModo("view");
          setErrorAccion(null);
        }}
      />
    );
  } else if (modo === "nota_credito" && selected) {
    detail = (
      <NotaCreditoForm
        origen={selected}
        submitting={crear.isPending}
        submitError={errorAccion}
        onSubmit={onCrearNotaCredito}
        onCancel={() => {
          setModo("view");
          setErrorAccion(null);
        }}
      />
    );
  } else if (selected) {
    const estado = selected.estado_facturacion;
    const timbrada = ["timbrada", "entregada", "cobrada"].includes(estado);
    detail = (
      <>
        <div className="dh">
          <div className="dh-row">
            <div>
              <div className="dh-name">{selected.numero_factura}</div>
              <div className="dh-sub" style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <span className={`badge ${badgeEstadoFactura(estado)}`}>
                  {ESTADO_FACTURACION_LABEL[estado]}
                </span>
                <span className="badge b-blue">{selected.razon_social_facturacion}</span>
                {selected.folio_orden && (
                  // Identificador corto: el folio de la primera orden y, si la factura
                  // cubre varias, cuántas más (ADR-064). El detalle está más abajo, en
                  // «Órdenes relacionadas».
                  <span className="badge b-blue mono">
                    {selected.folio_orden}
                    {selected.ordenes.length > 1 && ` +${selected.ordenes.length - 1}`}
                  </span>
                )}
                {/* ADR-248 (petición del usuario): también consultable aquí, no solo en
                    el checkbox de "preparada" (más abajo) que ahora lo controla. */}
                {selected.facturado_en_sistema_externo && (
                  <span className="badge b-purple" title="Se facturó en otro sistema (p.ej. OIR); el monto de arriba es el que calculó este sistema, no el del archivo/folio cargado.">
                    Facturado en sistema externo
                  </span>
                )}
              </div>
            </div>
          </div>
        </div>

        <div className="db">
          <Timeline estado={estado} />

          <div className="mc-row">
            <div className="mc">
              <div className="mc-lbl">Subtotal</div>
              <div className="mc-val">{fmtMoneda(selected.subtotal_factura)}</div>
            </div>
            <div className="mc">
              <div className="mc-lbl">IVA</div>
              <div className="mc-val">{fmtMoneda(selected.iva_factura)}</div>
            </div>
            <div className="mc">
              <div className="mc-lbl">Total</div>
              <div className="mc-val total">{fmtMoneda(selected.total_factura)}</div>
            </div>
          </div>

          {/* Notas de Crédito (petición del usuario): no facturan órdenes — "Órdenes
              relacionadas"/período no aplican, se muestra el motivo en su lugar. */}
          {esNotaCredito(selected) ? (
            <>
              <div className="sec">Nota de crédito</div>
              <div className="fl">Motivo</div>
              <div className="fv">
                {MOTIVOS_NOTA_CREDITO.find((m) => m.value === selected.motivo_nota_credito)
                  ?.label ?? oGuion(selected.motivo_nota_credito)}
              </div>
            </>
          ) : (
            <>
              {/* Órdenes relacionadas: de dónde sale el monto de arriba. Se muestra SIEMPRE,
                  también con una sola orden — una sección que aparece y desaparece obliga a
                  recordar por qué, y con una orden la respuesta sigue siendo útil. */}
              <div className="sec">
                Órdenes relacionadas <FieldTag origin="derivado" />
              </div>
              {selected.ordenes.length === 0 ? (
                <div className="fv muted" style={{ fontSize: 12 }}>
                  Sin órdenes asociadas.
                </div>
              ) : (
                <div className="ordenes-rel">
                  {selected.ordenes.map((o) => (
                    <div key={o.orden_id} className="ordenes-rel-row">
                      <div className="ordenes-rel-top">
                        <span className="mono" style={{ fontWeight: 600 }}>
                          {o.folio_orden}
                        </span>
                        <span className="mono">{fmtMoneda(o.subtotal)}</span>
                      </div>
                      <div className="ordenes-rel-sub">
                        <span className="mono">{o.numero_orden_cliente}</span>
                        {" · "}
                        <span className="mono">
                          {fmtFecha(o.fecha_inicio_campania)} → {fmtFecha(o.fecha_fin_campania)}
                        </span>
                      </div>
                    </div>
                  ))}
                  {selected.ordenes.length > 1 && (
                    <div className="ordenes-rel-total">
                      {selected.ordenes.length} órdenes · suma de subtotales{" "}
                      <span className="mono">{fmtMoneda(selected.subtotal_factura)}</span>
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          <div className="sec">Identificación</div>
          <div className="r2">
            <div>
              <div className="fl">No. factura</div>
              <div className="fv mono">{selected.numero_factura}</div>
            </div>
            <div>
              <div className="fl">No. pedido</div>
              <div className="fv mono">{oGuion(selected.numero_pedido)}</div>
            </div>
          </div>
          <div className="fl">Referencia adicional</div>
          <div className="fv">{oGuion(selected.referencia_adicional)}</div>

          {selected.facturas_relacionadas_ids.length > 0 && (
            <>
              <div className="sec">
                {esNotaCredito(selected) ? "Factura de origen" : "Facturas relacionadas"}
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 11 }}>
                {selected.facturas_relacionadas_ids.map((id) => {
                  const relacionada = facturasDelAnunciante.data?.items.find(
                    (f) => f.factura_id === id,
                  );
                  if (!relacionada) {
                    return (
                      <span key={id} className="badge b-gray mono" style={{ fontSize: 11 }}>
                        {id.slice(0, 8)}…
                      </span>
                    );
                  }
                  return (
                    <button
                      key={id}
                      type="button"
                      className="badge b-blue"
                      style={{
                        border: "none",
                        cursor: "pointer",
                        font: "inherit",
                        fontWeight: 500,
                      }}
                      onClick={() => seleccionar(relacionada)}
                      title="Ver el detalle de esta factura"
                    >
                      {relacionada.numero_factura} ·{" "}
                      {ESTADO_FACTURACION_LABEL[relacionada.estado_facturacion]}
                    </button>
                  );
                })}
              </div>
            </>
          )}

          <div className="sec">
            Receptor <FieldTag origin="heredado" />
          </div>
          <div className="fl">Razón social facturación</div>
          <div className="fv">{selected.razon_social_facturacion}</div>
          <div className="r2">
            <div>
              <div className="fl">RFC</div>
              <div className="fv mono">{selected.rfc_facturacion}</div>
            </div>
            <div>
              <div className="fl">Dirección</div>
              <div className="fv" style={{ fontSize: 12 }}>
                {oGuion(selected.direccion_facturacion)}
              </div>
            </div>
          </div>
          <div className="fl">Uso de CFDI</div>
          <div className="fv mono">{oGuion(selected.uso_cfdi)}</div>

          <div className="sec">Concepto</div>
          <div className="fl">Descripción</div>
          <div className="fv muted" style={{ fontSize: 12, lineHeight: 1.5 }}>
            {selected.descripcion_factura}
          </div>
          {selected.observaciones_factura && (
            <>
              <div className="fl">Observaciones</div>
              <div className="fv muted">{selected.observaciones_factura}</div>
            </>
          )}

          <div className="sec">
            Período de transmisión <FieldTag origin="heredado" />
          </div>
          <div className="r2">
            <div>
              <div className="fl">Inicio</div>
              <div className="fv mono">{fmtFecha(selected.fecha_inicio_transmision)}</div>
            </div>
            <div>
              <div className="fl">Fin</div>
              <div className="fv mono">{fmtFecha(selected.fecha_fin_transmision)}</div>
            </div>
          </div>

          <div className="sec">Configuración contable</div>
          <div className="fl">Método de pago</div>
          <div className="fv mono">{selected.metodo_pago_clave}</div>
          <div className="fl">Forma de pago</div>
          <div className="fv mono">{oGuion(selected.forma_pago_clave)}</div>
          <div className="fl">Información cuenta de pago</div>
          <div className="fv muted" style={{ fontSize: 12 }}>
            {oGuion(selected.info_cuenta_pago)}
          </div>

          <div className="sec">Fechas</div>
          <div className="r2">
            <div>
              <div className="fl">Fecha factura</div>
              <div className="fv mono">{fmtFecha(selected.fecha_factura)}</div>
            </div>
            <div>
              <div className="fl">Fecha entrega</div>
              <div className="fv mono">{fmtFecha(selected.fecha_entrega_factura)}</div>
            </div>
          </div>

          {timbrada && (
            <>
              <div className="sec">
                Datos del timbrado <FieldTag origin="timbrado" />
              </div>
              <div className="fl">Folio fiscal SAT (UUID)</div>
              <div
                className="fv mono"
                style={{
                  fontSize: 11,
                  background: "var(--purple-bg)",
                  padding: "6px 8px",
                  borderRadius: 6,
                  display: "inline-block",
                }}
              >
                {oGuion(selected.folio_fiscal_sat)}
              </div>
              <div className="r2">
                <div>
                  <div className="fl">Fecha timbrado</div>
                  <div className="fv mono">{fmtFecha(selected.fecha_timbrado)}</div>
                </div>
                <div>
                  <div className="fl">Serie / certificado</div>
                  <div className="fv mono">{oGuion(selected.serie_timbrado)}</div>
                </div>
              </div>
              {(selected.pdf_path || selected.xml_path) && (
                <div style={{ display: "flex", gap: 6, marginTop: 8, flexWrap: "wrap" }}>
                  {selected.pdf_path && (
                    <>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => void verPdfFactura(selected.pdf_path!)}
                      >
                        Ver factura
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => void descargarAdjuntoFactura(selected.pdf_path!)}
                      >
                        <i className="pi pi-download" aria-hidden="true" /> Descargar PDF
                      </button>
                    </>
                  )}
                  {selected.xml_path && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => void descargarAdjuntoFactura(selected.xml_path!)}
                    >
                      <i className="pi pi-download" aria-hidden="true" /> Descargar XML
                    </button>
                  )}
                </div>
              )}
            </>
          )}

          {estado === "preparada" && (
            <div className="state-msg" style={{ textAlign: "left" }}>
              {/* Check "Facturado en sistema externo" (petición del usuario,
                  2026-12-13, reusando este campo ya existente desde 2026-12-15): elige,
                  por factura, entre el flujo automático y el manual de siempre. */}
              <label
                style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 6, cursor: "pointer" }}
              >
                <input
                  type="checkbox"
                  checked={selected.facturado_en_sistema_externo}
                  disabled={actualizar.isPending}
                  onChange={(e) => onCambiarFacturadoEnSistemaExterno(e.target.checked)}
                />
                Facturado en sistema externo
              </label>
              {!selected.facturado_en_sistema_externo ? (
                <>
                  <strong>Lista para timbrar.</strong> El botón "Timbrar" la manda directo
                  a EGRID; cuando confirme, el folio fiscal se registra solo.
                </>
              ) : (
                <>
                  <strong>Lista para timbrar manualmente.</strong> Descarga el "Archivo
                  plano", súbelo al PAC y usa "Marcar enviada a timbrado →"; el folio
                  fiscal se captura después a mano con "Registrar respuesta del timbrado".
                </>
              )}
            </div>
          )}
          {/* Visible también en "enviada_a_timbrado" (petición del usuario,
              2026-12-17): el job de `searching` puede guardar aquí un rechazo LÓGICO
              de EGRID (estatus/msgError) sin cambiar el estado — si no se mostrara
              aquí también, el usuario nunca se enteraría de por qué se quedó
              pegado. */}
          {["preparada", "enviada_a_timbrado"].includes(estado) && selected.ultimo_error_timbrado && (
            <div className="state-msg error" style={{ textAlign: "left" }}>
              <strong>EGRID rechazó el último envío:</strong> {selected.ultimo_error_timbrado}
            </div>
          )}
          {estado === "pendiente_cancelado_pac" && (
            <div className="state-msg" style={{ textAlign: "left" }}>
              <strong>Esperando que EGRID confirme la cancelación.</strong> El scheduler
              consulta el estatus periódicamente; cuando el SAT la confirme, la factura
              pasará a "Cancelada" sola.
            </div>
          )}
          {["timbrada", "entregada"].includes(estado) && selected.ultimo_error_cancelacion && (
            <div className="state-msg error" style={{ textAlign: "left" }}>
              <strong>EGRID rechazó la última solicitud de cancelación:</strong>{" "}
              {selected.ultimo_error_cancelacion}
            </div>
          )}
          {estado === "enviada_a_timbrado" && (
            <div className="state-msg" style={{ textAlign: "left" }}>
              {!selected.facturado_en_sistema_externo ? (
                <>
                  <strong>Esperando respuesta de EGRID.</strong> El scheduler consulta el
                  estatus periódicamente; cuando confirme, el folio fiscal se registra solo.
                </>
              ) : (
                <>
                  <strong>Enviada a timbrado (flujo manual).</strong> Captura el folio
                  fiscal con "Registrar respuesta del timbrado" cuando el PAC lo regrese.
                </>
              )}
            </div>
          )}
        </div>

        <div className="df" style={{ flexDirection: "column", alignItems: "stretch", gap: 8 }}>
          {errorAccion && (
            <div className="state-msg error" style={{ margin: 0, textAlign: "left" }}>
              {errorAccion}
            </div>
          )}
          {faltantes !== null &&
            (faltantes.length === 0 ? (
              <div
                style={{
                  background: "var(--green-bg)",
                  color: "var(--green-text)",
                  borderRadius: "var(--r)",
                  padding: "8px 11px",
                  fontSize: 12,
                }}
              >
                ✓ Archivo generado y completo.
              </div>
            ) : (
              <div
                style={{
                  background: "var(--amber-bg)",
                  color: "var(--amber-text)",
                  borderRadius: "var(--r)",
                  padding: "8px 11px",
                  fontSize: 12,
                }}
              >
                <strong>Archivo generado, pero INCOMPLETO.</strong> El PAC lo rechazaría:
                faltan {faltantes.length} campos que el sistema todavía no captura (
                {faltantes.join(", ")}).
              </div>
            ))}
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {/* Notas de Crédito (`tipo_comprobante === "E"`) ya generan el archivo
                plano (petición del usuario 2026-11-27) — cualquier OTRO tipo (p.ej.
                "P") sigue fuera de alcance, el backend lo rechaza con 409.
                En "preparada" solo se ofrece con "Facturado en sistema externo"
                PRENDIDO (petición del usuario, 2026-12-13: el flujo manual vuelve a
                ser una opción) — apagado, el botón "Timbrar" de abajo reemplaza este
                paso entero. Se conserva en los estados posteriores como respaldo/
                consulta. */}
            {estado !== "cancelada" &&
              (estado !== "preparada" || selected.facturado_en_sistema_externo) &&
              (selected.tipo_comprobante == null ||
                selected.tipo_comprobante === "I" ||
                selected.tipo_comprobante === "E") && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => descargarArchivo(selected)}
                title="Genera el archivo en el layout del PAC (V40)"
              >
                <i className="pi pi-download" aria-hidden="true" /> Archivo plano
              </button>
            )}
            {timbrada && !selected.facturado_en_sistema_externo && !esNotaCredito(selected) && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setErrorAccion(null);
                  setModo("nota_credito");
                }}
                title="Genera una Nota de Crédito que acredita esta factura."
              >
                + Nota de crédito
              </button>
            )}
            {estado === "preparada" && !selected.facturado_en_sistema_externo && (
              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={timbrarViaEgrid.isPending}
                title="Manda la factura directo a EGRID para timbrarla."
                onClick={() => ejecutar(() => timbrarViaEgrid.mutateAsync(selected.factura_id))}
              >
                {timbrarViaEgrid.isPending ? "Timbrando…" : "Timbrar"}
              </button>
            )}
            {/* Flujo manual (petición del usuario, 2026-12-13, check "Facturado en
                sistema externo" prendido): mismo paso que antes de EGRID — solo cambia
                el estado, el folio fiscal se captura después a mano con "Registrar
                respuesta del timbrado". */}
            {estado === "preparada" && selected.facturado_en_sistema_externo && (
              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={enviarATimbrado.isPending}
                onClick={() => ejecutar(() => enviarATimbrado.mutateAsync(selected.factura_id))}
              >
                {enviarATimbrado.isPending ? "Enviando…" : "Marcar enviada a timbrado →"}
              </button>
            )}
            {estado === "enviada_a_timbrado" && (
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() => {
                  setErrorAccion(null);
                  setModo("timbrar");
                }}
              >
                Registrar respuesta del timbrado →
              </button>
            )}
            {estado === "timbrada" && (
              <button
                type="button"
                className="btn btn-sm"
                disabled={entregar.isPending}
                onClick={() => ejecutar(() => entregar.mutateAsync({ id: selected.factura_id }))}
              >
                Marcar entregada →
              </button>
            )}
            {MOSTRAR_BOTON_VER_EN_COBRANZA &&
              (estado === "timbrada" || estado === "entregada" || estado === "cobrada") && (
                <button
                  type="button"
                  className="btn btn-sm btn-dark"
                  title="La CobranzaFactura ya existe desde que se timbró (ADR-072)"
                  onClick={() => navigate(`/cobranza?factura_id=${selected.factura_id}`)}
                >
                  Ver en Cobranza (F3) →
                </button>
              )}
            {["preparada", "enviada_a_timbrado", "timbrada", "entregada"].includes(estado) && (
              <button
                type="button"
                className="btn btn-sm btn-danger"
                disabled={cancelar.isPending}
                title={
                  ["timbrada", "entregada"].includes(estado)
                    ? "Se le pide la cancelación a EGRID — puede quedar 'Pendiente " +
                      "cancelado PAC' hasta que el SAT la confirme. La orden asociada " +
                      "regresará a «orden cerrada» una vez confirmada."
                    : undefined
                }
                onClick={() => setACancelar(selected)}
              >
                Cancelar
              </button>
            )}
          </div>
        </div>
      </>
    );
  } else {
    detail = (
      <DetailEmpty message="Selecciona una factura para ver el detalle o generar el envío a timbrado." />
    );
  }

  // ── lista ───────────────────────────────────────────────────────────────────
  const items = (list.data?.items ?? []).filter((f) => {
    if (filtro === "pendientes_timbrar") {
      return ["preparada", "enviada_a_timbrado"].includes(f.estado_facturacion);
    }
    if (filtro === "notas_credito") return esNotaCredito(f);
    return true;
  });
  const listNode = (
    <>
      <table className="cat-table">
        <thead>
          <tr>
            <th style={{ width: "10%" }}>No. factura</th>
            <th style={{ width: "9%" }} className="td-center">Pedido</th>
            <th style={{ width: "15%" }}>Razón social receptor</th>
            <th style={{ width: "10%" }}>Empresa emisora</th>
            <th style={{ width: "13%" }}>Órdenes relacionadas</th>
            <th style={{ width: "9%" }} className="td-center">Fecha</th>
            <th style={{ width: "10%" }} className="td-center">
              Total
            </th>
            <th style={{ width: "13%" }} className="td-center">Folio fiscal</th>
            <th style={{ width: "11%" }} className="td-center">
              Estado
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((f) => (
            <tr
              key={f.factura_id}
              className={selected?.factura_id === f.factura_id ? "sel" : ""}
              onClick={() => seleccionar(f)}
            >
              <td className="td-main mono">{f.numero_factura}</td>
              <td className="td-2 mono td-center" style={{ fontSize: 11 }}>
                {oGuion(f.numero_pedido)}
              </td>
              <td className="td-2">{f.razon_social_facturacion}</td>
              <td className="td-2" style={{ fontSize: 12 }}>
                {oGuion(f.empresa_facturadora)}
              </td>
              <td className="td-2 mono" style={{ fontSize: 11 }}>
                {f.ordenes.length > 0
                  ? f.ordenes.map((o) => fmtFolio(o.folio_orden)).join(", ")
                  : "—"}
              </td>
              <td className="td-2 mono td-center" style={{ fontSize: 11 }}>
                {fmtFecha(f.fecha_factura)}
              </td>
              <td className="td-2 td-center mono">{fmtMoneda(f.total_factura)}</td>
              <td className="td-2 mono td-center" style={{ fontSize: 10 }}>
                {f.folio_fiscal_sat ? (
                  `${f.folio_fiscal_sat.slice(0, 13)}…`
                ) : (
                  <span style={{ color: "var(--amber-text)" }}>— sin timbrar —</span>
                )}
              </td>
              <td className="td-center">
                <span className={`badge ${badgeEstadoFactura(f.estado_facturacion)}`}>
                  {ESTADO_FACTURACION_LABEL[f.estado_facturacion]}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {list.isLoading && <div className="state-msg">Cargando facturas…</div>}
      {list.isError && <div className="state-msg error">No se pudieron cargar las facturas.</div>}
      {!list.isLoading && !list.isError && items.length === 0 && (
        <div className="state-msg">No hay facturas para el filtro seleccionado.</div>
      )}
      {list.data && list.data.total > 0 && (
        <Paginator
          page={page}
          size={size}
          total={list.data.total}
          onChange={(np, ns) => {
            setPage(np);
            setSize(ns);
          }}
        />
      )}
    </>
  );

  return (
    <>
      <div className="cat-header">
        <div>
          <div className="cat-title">Facturas al cliente</div>
          <div className="cat-sub">
            El sistema <strong>prepara</strong> toda la información necesaria para enviar al
            sistema externo de timbrado. NO timbra internamente. Al recibir respuesta del
            timbrado, se registran folio fiscal, XML y PDF.
          </div>
        </div>
        <button
          type="button"
          className="btn btn-primary"
          disabled={!hayOrdenesPorFacturar}
          title={
            hayOrdenesPorFacturar
              ? undefined
              : "No hay órdenes cerradas pendientes de facturar."
          }
          onClick={onIrAListasParaFacturar}
        >
          + Generar factura desde orden cerrada
        </button>
      </div>

      <CatalogToolbar
        search={q}
        onSearch={(v) => {
          setQ(v);
          setPage(1);
        }}
        searchPlaceholder="Buscar número, pedido, razón social, folio de orden…"
        filterLabel="Estado"
        filters={FILTROS}
        activeFilter={filtro}
        onFilter={(k) => {
          setFiltro(k as Filtro);
          setPage(1);
        }}
        count={list.data ? `${items.length} de ${list.data.total}` : undefined}
      />

      <ListDetailLayout list={listNode} detail={detail} />

      <ConfirmDialog
        visible={!!aCancelar}
        title="Cancelar factura"
        message={
          aCancelar
            ? `¿Cancelar la factura ${aCancelar.numero_factura}? Si ya tiene cobros recibidos, ` +
              "se cancelarán también (mismo mecanismo que \"Cancelar pago\" en Cobranza) — " +
              "incluida cualquier comisión de agencia/vendedor/afiliado ya AUTORIZADA con base " +
              "en ese cobro (se cancela en cascada); las ya PAGADAS no se tocan." +
              (esNotaCredito(aCancelar)
                ? " Si esta Nota de Crédito generó una Requisición de Devolución (factura de " +
                  "origen ya cobrada), también se cancela — salvo que ya esté pagada."
                : "")
            : ""
        }
        confirmLabel="Cancelar factura"
        danger
        loading={cancelar.isPending}
        confirmDisabled={!motivoCancelacion.trim()}
        onConfirm={() => void confirmarCancelarFactura()}
        onCancel={() => {
          setACancelar(null);
          setMotivoCancelacion("");
        }}
      >
        <label className="fl" style={{ display: "block", marginTop: 10 }}>
          Motivo de la cancelación *
        </label>
        <textarea
          className="fsel"
          style={{ width: "100%", minHeight: 70, resize: "vertical" }}
          value={motivoCancelacion}
          onChange={(e) => setMotivoCancelacion(e.target.value)}
          placeholder="Explica por qué se cancela esta factura…"
        />
      </ConfirmDialog>
    </>
  );
}
