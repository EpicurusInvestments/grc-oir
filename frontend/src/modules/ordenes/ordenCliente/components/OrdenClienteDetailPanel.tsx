/** Panel de detalle de OrdenCliente: timeline, datos comerciales, comisiones snapshot,
 * importes, progreso de asignación de spots, órdenes de transmisión hijas, incidencias
 * asociadas, documentos y botonera contextual (Editar, Asignar estaciones, Cerrar orden).
 */

import { useState } from "react";

import { ApiRequestError } from "@/shared/lib/apiClient";
// ADR-208 (petición del usuario): "Ver factura"/"Descargar PDF"/"Descargar XML" en el
// detalle de Órdenes de Servicio reusan el mismo adaptador/hook que ya usa Facturación
// (F2) — Ordenes (F1) depende de Facturación aquí a propósito, en el mismo sentido que
// ya depende el backend (facturacion importa de ordenes, nunca al revés): es Facturación
// quien conoce el modelo de `FacturaCliente`/sus adjuntos, Ordenes solo los consulta de
// solo lectura por `orden_id`.
import { adjuntosFacturacionApi } from "@/modules/facturacion/api";
import { useFacturaDeOrden } from "@/modules/facturacion/hooks";

import { nombreDeAdjuntoRef, verAdjuntoOrden } from "../../adapters/adjuntosApi";
import { EstadoOIBadge } from "../../components/EstadoBadge";
import { CommissionSnapshotBlock } from "../../components/CommissionSnapshotBlock";
import { Timeline } from "../../components/Timeline";
import { FROZEN_STATES, STATUS_LABELS, rootState } from "../../constants";
import { fmtFecha, fmtFolio, fmtMonto, fmtRangoFechas, oGuion } from "../../format";
import {
  findAfiliado,
  findAgencia,
  findAnunciante,
  findEstacion,
  findVendedor,
  contratos,
  empresasFacturadoras,
  marcas,
  categorias,
} from "../../state/catalogosCache";
import type { HistorialComision } from "../../state/OrdenesContext";
import { oesDeOC, oiImporte, oiPeriodoTexto, totalesOC, totalesPorEstacion } from "../../state/selectors";
import type { OrdenCliente, OrdenEstacion, Incidencia } from "../../types";

/** Mismo patrón que `CAMPO_LABEL` en `ContratoDetailPanel.tsx` (F0): nombres de campo
 * legibles para el historial de auditoría. ADR-180: `fecha_inicio_campania`/
 * `fecha_fin_campania` se suman aquí — comparten el mismo endpoint/balde que las
 * comisiones (`historial-comisiones` filtra por `entidad_id`, no por campo). */
const CAMPO_LABEL: Record<string, string> = {
  porcentaje_comision_vendedor_principal_snap: "% comisión vendedor principal",
  porcentaje_comision_vendedor_secundario_snap: "% comisión vendedor secundario",
  porcentaje_comision_agencia_snap: "% comisión agencia",
  fecha_inicio_campania: "Inicio de campaña",
  fecha_fin_campania: "Fin de campaña",
};
const labelCampo = (c: string) => CAMPO_LABEL[c] ?? c;

const MESES_ABREV = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

// ADR-272: DD-MMM-AA (p.ej. "13-feb-26"), no mes/día/año ni el día/mes que da
// `dateStyle:"short"` en es-MX.
const fmtFechaHora = (iso: string): string => {
  const d = new Date(iso);
  const dia = String(d.getDate()).padStart(2, "0");
  const anio = String(d.getFullYear()).slice(-2);
  const fecha = `${dia}-${MESES_ABREV[d.getMonth()]}-${anio}`;
  const hora = d.toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
  return `${fecha}, ${hora}`;
};

interface OrdenClienteDetailPanelProps {
  oc: OrdenCliente;
  ordenesEstacion: OrdenEstacion[];
  incidencias: Incidencia[];
  historialComisiones: HistorialComision[];
  onSeleccionarOE: (oeId: string) => void;
  onEditar: () => void;
  onAsignarEstaciones: () => void;
  onCerrar: () => void;
}

export function OrdenClienteDetailPanel({
  oc,
  ordenesEstacion,
  incidencias,
  historialComisiones,
  onSeleccionarOE,
  onEditar,
  onAsignarEstaciones,
  onCerrar,
}: OrdenClienteDetailPanelProps) {
  const anunciante = findAnunciante(oc.anunciante_id);
  const agencia = findAgencia(oc.agencia_id);
  const vendedorPrincipal = findVendedor(oc.vendedor_principal_id);
  const vendedorSecundario = findVendedor(oc.vendedor_secundario_id);
  const empresaFacturadora = empresasFacturadoras.find((e) => e.id === oc.empresa_facturadora_id);
  const marca = oc.marca_id ? marcas.find((m) => m.id === oc.marca_id) : null;
  const contrato = oc.contrato_id ? contratos.find((c) => c.id === oc.contrato_id) : null;
  const categoria = oc.categoria_id ? categorias.find((c) => c.id === oc.categoria_id) : null;

  const oes = oesDeOC(ordenesEstacion, oc.id);
  const { total } = totalesOC(oc);
  const porEstacion = totalesPorEstacion(oes);

  const congelado = FROZEN_STATES.includes(oc.estatus_orden);
  const incidenciasDeLaOC = incidencias.filter((i) => oes.some((oe) => oe.id === i.orden_interna_id));
  const historialDeLaOC = historialComisiones.filter((h) => h.entidad_id === oc.id);

  const allClosed = oes.length > 0 && oes.every((oe) => oe.estatus === "reales_conciliados");
  const puedeCerrar = oc.estatus_orden === "orden_interna" && allClosed;

  // ADR-208 (petición del usuario): "ya que esté en Facturada, mostrar los mismos
  // botones de ver/descargar que Facturas al cliente". Se pide la factura solo a
  // partir de la raíz 4 ("Facturada", cubre 4.1 archivo plano / 4.2 timbrada) y 5
  // ("Cobrada") — antes de eso no existe ninguna `FacturaCliente` para esta orden.
  const yaFacturada = (rootState(oc.estatus_orden) ?? 0) >= 4;
  const facturaQuery = useFacturaDeOrden(yaFacturada ? oc.id : undefined);
  // Una orden puede tener una factura CANCELADA de un intento previo (ADR-047 permite
  // volver a facturar); la vigente es la única que importa mostrar aquí.
  const factura = facturaQuery.data?.items.find((f) => f.estado_facturacion !== "cancelada");
  const [errorFactura, setErrorFactura] = useState<string | null>(null);
  const mensajeDeErrorFactura = (e: unknown): string =>
    e instanceof ApiRequestError ? e.message : "No se pudo abrir el documento.";
  const verPdfFactura = async (ref: string) => {
    setErrorFactura(null);
    try {
      await adjuntosFacturacionApi.verEnVisor(ref);
    } catch (e) {
      setErrorFactura(mensajeDeErrorFactura(e));
    }
  };
  const descargarAdjuntoFactura = async (ref: string) => {
    setErrorFactura(null);
    try {
      await adjuntosFacturacionApi.ver(ref);
    } catch (e) {
      setErrorFactura(mensajeDeErrorFactura(e));
    }
  };

  return (
    <>
      <div className="dh">
        <div className="dh-row">
          <div>
            <div className="dh-name">{fmtFolio(oc.folio_orden)}</div>
            <div className="dh-sub">
              <span className={`badge ${congelado ? "b-amber" : "b-teal"}`}>
                {oc.estatus_orden === "orden_cliente_sin_vobo" || oc.estatus_orden === "orden_cliente_con_vobo"
                  ? STATUS_LABELS[oc.estatus_orden]
                  : ""}
              </span>
              {anunciante && <span className="badge b-blue">{anunciante.nombre_comercial}</span>}
              {agencia ? <span className="badge b-purple">{agencia.nombre_agencia}</span> : <span className="badge b-amber">Sin agencia</span>}
            </div>
          </div>
          <button type="button" className="btn btn-sm" onClick={onEditar}>
            Editar
          </button>
        </div>
      </div>

      <div className="db">
        <Timeline estatus={oc.estatus_orden} />

        {congelado && (
          <div
            style={{
              background: "var(--amber-bg)",
              color: "var(--amber-text)",
              borderRadius: "var(--r)",
              padding: "9px 12px",
              fontSize: 12,
              marginBottom: 14,
            }}
          >
            🔒 Esta orden está congelada ({oc.estatus_orden === "orden_cerrada" ? "orden cerrada" : "facturada/cobrada"}): se muestra en modo
            lectura. Podrás editar los % de comisión desde «Editar» (canal dedicado, autorizado por el backend).
          </div>
        )}

        {/* Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): la tarifa
            ya no es una sola para toda la orden — cada OrdenEstacion tiene la suya, así
            que el desglose económico se muestra como una tabla por emisora en vez de los
            recuadros de totales + "Distribución de spots por estación" de antes. */}
        <div className="sec">Desglose económico por emisora</div>
        {porEstacion.filas.length === 0 ? (
          <div className="fv muted" style={{ fontSize: 12, marginBottom: 8 }}>
            Sin Órdenes de Transmisión todavía — no hay tarifa de venta que mostrar.
          </div>
        ) : (
          <div style={{ overflowX: "auto", marginBottom: 10 }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 11 }}>
              <thead>
                <tr style={{ color: "var(--text3)", textTransform: "uppercase", letterSpacing: "0.03em" }}>
                  <th style={{ textAlign: "left", padding: "4px 6px" }}>Emisora</th>
                  <th style={{ textAlign: "right", padding: "4px 6px" }}>Spots</th>
                  <th style={{ textAlign: "right", padding: "4px 6px" }}>Bonif.</th>
                  <th style={{ textAlign: "right", padding: "4px 6px" }}>Fac.</th>
                  <th style={{ textAlign: "right", padding: "4px 6px" }}>Precio</th>
                  <th style={{ textAlign: "right", padding: "4px 6px" }}>Total S/IVA</th>
                  <th style={{ textAlign: "right", padding: "4px 6px" }}>Total C/IVA</th>
                </tr>
              </thead>
              <tbody style={{ fontFamily: "var(--mono)" }}>
                {porEstacion.filas.map((fila) => {
                  const estacion = findEstacion(fila.oe.estacion_id);
                  return (
                    <tr key={fila.oe.id} style={{ borderTop: "1px solid var(--border)" }}>
                      {/* Pendientes 1812 (petición del usuario, 2026-12-27): "Emisora"
                          solo siglas — sin caer al nombre completo de la estación, que
                          desalinea la columna cuando una tiene siglas y otra no. */}
                      <td style={{ padding: "5px 6px", fontFamily: "inherit" }}>
                        {estacion?.siglas ?? "—"}
                      </td>
                      <td style={{ textAlign: "right", padding: "5px 6px" }}>{fila.totalSpots}</td>
                      <td style={{ textAlign: "right", padding: "5px 6px", color: "var(--red-text)" }}>
                        {fila.spotsBonificables}
                      </td>
                      <td style={{ textAlign: "right", padding: "5px 6px" }}>{fila.spotsFacturables}</td>
                      <td style={{ textAlign: "right", padding: "5px 6px" }}>{fmtMonto(fila.precioUnitario)}</td>
                      <td style={{ textAlign: "right", padding: "5px 6px" }}>{fmtMonto(fila.totalSinIva)}</td>
                      <td style={{ textAlign: "right", padding: "5px 6px", color: "var(--purple-text)" }}>
                        {fmtMonto(fila.totalConIva)}
                      </td>
                    </tr>
                  );
                })}
                <tr style={{ borderTop: "2px solid var(--border)", fontWeight: 600 }}>
                  <td style={{ padding: "5px 6px", fontFamily: "inherit" }}>TOTALES</td>
                  <td style={{ textAlign: "right", padding: "5px 6px" }}>{porEstacion.totales.totalSpots}</td>
                  <td style={{ textAlign: "right", padding: "5px 6px", color: "var(--red-text)" }}>
                    {porEstacion.totales.spotsBonificables}
                  </td>
                  <td style={{ textAlign: "right", padding: "5px 6px" }}>{porEstacion.totales.spotsFacturables}</td>
                  <td style={{ textAlign: "right", padding: "5px 6px" }} />
                  <td style={{ textAlign: "right", padding: "5px 6px" }}>{fmtMonto(porEstacion.totales.totalSinIva)}</td>
                  <td style={{ textAlign: "right", padding: "5px 6px", color: "var(--purple-text)" }}>
                    {fmtMonto(porEstacion.totales.totalConIva)}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        )}

        <div className="sec">Datos comerciales</div>
        <div className="r2">
          <div>
            <div className="fl">No. orden cliente</div>
            <div className="fv mono">{oc.numero_orden_cliente}</div>
          </div>
          <div>
            <div className="fl">Fecha venta</div>
            <div className="fv mono">{fmtFecha(oc.fecha_venta)}</div>
          </div>
        </div>
        <div className="fl">Vendedor principal{vendedorSecundario ? " / secundario" : ""}</div>
        <div className="fv">
          {vendedorPrincipal ? vendedorPrincipal.nombre_vendedor : "—"}
          {vendedorSecundario && <span style={{ color: "var(--text3)" }}> / {vendedorSecundario.nombre_vendedor}</span>}
        </div>
        <div className="fl">Empresa facturadora</div>
        <div className="fv">{empresaFacturadora ? empresaFacturadora.nombre_empresa : "—"}</div>
        <div className="r2">
          <div>
            <div className="fl">Contrato</div>
            <div className="fv">{contrato ? contrato.nombre_contrato : <span style={{ color: "var(--text3)" }}>Sin contrato</span>}</div>
          </div>
          <div>
            <div className="fl">Giro empresarial</div>
            <div className="fv">{categoria ? categoria.nombre_categoria : "—"}</div>
          </div>
        </div>
        {/* Fix (petición del usuario, mismo bug que OrdenClienteListPage.tsx): decían
            "Marca / Producto" y "Campaña" pero desplegaban otra cosa — `oc.producto` es
            texto libre de "Campaña" (así lo llama `OrdenClienteForm.tsx`), y el rango de
            fechas de abajo es el PERIODO de esa campaña, no un nombre. */}
        <div className="fl">Marca / Campaña</div>
        <div className="fv">
          {marca ? marca.nombre_marca : "—"} <span style={{ color: "var(--text3)" }}>· {oc.producto}</span>
        </div>
        <div className="fl">Periodo</div>
        <div className="fv mono">{fmtRangoFechas(oc.fecha_inicio_campania, oc.fecha_fin_campania)}</div>

        <div className="sec">Condiciones especiales</div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 11 }}>
          <span className={`badge ${oc.facturacion_directa_cliente ? "b-amber" : "b-gray"}`}>
            {oc.facturacion_directa_cliente ? "Facturación directa al cliente" : "Vía agencia"}
          </span>
          {oc.afiliado_factura_directo_al_cliente && <span className="badge b-red">Afiliado factura directo al cliente</span>}
        </div>
        <CommissionSnapshotBlock oc={oc} total={total} />

        {/* Mismo patrón que "Historial de cambios" en ContratoDetailPanel.tsx (F0): el
            reducer ya audita cada cambio de % de comisión en `historialComisiones`, pero
            hasta ahora ninguna pantalla lo mostraba (hallazgo #12 de la revisión).
            ADR-180: el mismo balde ahora también trae cambios de fecha de campaña — ya
            no es solo "de comisión". */}
        <div className="sec">Historial de cambios</div>
        {historialDeLaOC.length === 0 ? (
          <div className="fv muted">Sin cambios registrados.</div>
        ) : (
          historialDeLaOC.map((h) => (
            <div className="rel-item" key={h.log_cambio_parametro_id}>
              <div>
                <div className="rel-name">
                  {labelCampo(h.campo)}: <span style={{ fontFamily: "var(--mono)" }}>{oGuion(h.valor_anterior)}</span> →{" "}
                  <span style={{ fontFamily: "var(--mono)" }}>{oGuion(h.valor_nuevo)}</span>
                </div>
                <div className="rel-sub">
                  {fmtFechaHora(h.fecha_cambio)} · {h.usuario}
                  {h.motivo_cambio ? ` · ${h.motivo_cambio}` : ""}
                </div>
              </div>
            </div>
          ))
        )}

        <div className="sec">
          Órdenes de Transmisión <span className="tb-count">{oes.length}</span>
        </div>
        {oes.length === 0 && <div className="fv muted">Sin Órdenes de Transmisión todavía.</div>}
        {oes.map((oe) => {
          const estacion = findEstacion(oe.estacion_id);
          const afiliado = estacion ? findAfiliado(estacion.afiliado_id) : undefined;
          const incDeOE = incidencias.filter((i) => i.orden_interna_id === oe.id);
          return (
            <button
              type="button"
              key={oe.id}
              onClick={() => onSeleccionarOE(oe.id)}
              style={{
                display: "block",
                width: "100%",
                textAlign: "left",
                border: "1px solid var(--border)",
                borderRadius: "var(--r)",
                padding: "10px 12px",
                marginBottom: 7,
                fontSize: 13,
                cursor: "pointer",
                background: "var(--surface)",
                font: "inherit",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 5, gap: 8 }}>
                <span>
                  <span style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--text2)", fontWeight: 500 }}>
                    {fmtFolio(oe.folio_orden_interna)}
                  </span>{" "}
                  <span style={{ fontWeight: 600 }}>{estacion?.nombre_estacion ?? "—"}</span>
                  <span style={{ color: "var(--text3)" }}> · {afiliado?.nombre_afiliado ?? "—"}</span>
                </span>
                <span style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  {incDeOE.length > 0 && <span className="badge b-amber">⚠ {incDeOE.length} inc.</span>}
                  <EstadoOIBadge estatus={oe.estatus} />
                </span>
              </div>
              <div style={{ display: "flex", gap: 11, fontSize: 11, color: "var(--text2)", flexWrap: "wrap" }}>
                <span>{oiPeriodoTexto(oe)}</span>
                <span>
                  <strong style={{ fontFamily: "var(--mono)", color: "var(--text)" }}>{fmtMonto(oiImporte(oe))}</strong>
                </span>
              </div>
            </button>
          );
        })}

        {incidenciasDeLaOC.length > 0 && (
          <>
            <div className="sec">Incidencias asociadas</div>
            {incidenciasDeLaOC.map((i) => (
              <div key={i.id} className="fv" style={{ fontSize: 12, marginBottom: 8 }}>
                <span className={`badge ${i.tipo === "bonificacion" ? "b-teal" : "b-red"}`}>{i.tipo}</span>{" "}
                <span style={{ color: "var(--text2)" }}>
                  {fmtFecha(i.fecha_transmision)} · {i.spots_asignados} → {i.spots_reales} spots
                </span>
                <div className="muted" style={{ fontSize: 11, marginTop: 2 }}>
                  {i.nota_excepcion}
                </div>
              </div>
            ))}
          </>
        )}

        {yaFacturada && (
          <>
            <div className="sec">Factura</div>
            {factura?.pdf_path || factura?.xml_path ? (
              <>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 8 }}>
                  {factura.pdf_path && (
                    <>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => void verPdfFactura(factura.pdf_path!)}
                      >
                        Ver factura
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => void descargarAdjuntoFactura(factura.pdf_path!)}
                      >
                        <i className="pi pi-download" aria-hidden="true" /> Descargar PDF
                      </button>
                    </>
                  )}
                  {factura.xml_path && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => void descargarAdjuntoFactura(factura.xml_path!)}
                    >
                      <i className="pi pi-download" aria-hidden="true" /> Descargar XML
                    </button>
                  )}
                </div>
                {errorFactura && <div className="fe">{errorFactura}</div>}
              </>
            ) : (
              <div className="fv muted" style={{ fontSize: 12 }}>
                {facturaQuery.isLoading
                  ? "Buscando la factura de esta orden…"
                  : "Factura generada, sin PDF ni XML cargados todavía."}
              </div>
            )}
          </>
        )}

        <div className="sec">Documentos</div>
        {oc.odc_cerrada_ref || oc.carta_conciliacion_ref ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            {oc.odc_cerrada_ref && <AdjuntoOrdenDescargaLink refAdjunto={oc.odc_cerrada_ref} />}
            {oc.carta_conciliacion_ref && <AdjuntoOrdenDescargaLink refAdjunto={oc.carta_conciliacion_ref} />}
          </div>
        ) : (
          <div className="fv muted" style={{ fontSize: 12 }}>
            Sin documentos de cierre todavía.
          </div>
        )}
      </div>

      <div className="df" style={{ flexWrap: "wrap" }}>
        {(oc.estatus_orden === "orden_interna" || oc.estatus_orden === "orden_cliente_con_vobo") && (
          <button type="button" className="btn btn-sm btn-teal" onClick={onAsignarEstaciones}>
            + Asignar estaciones
          </button>
        )}
        {puedeCerrar && (
          <button type="button" className="btn btn-sm btn-amber" onClick={onCerrar}>
            Cerrar orden →
          </button>
        )}
      </div>
    </>
  );
}

/** Botón de descarga para un adjunto ya subido: muestra el nombre original (sin el
 * prefijo UUID de la clave de almacenamiento) y descarga conservando ese mismo nombre. */
function AdjuntoOrdenDescargaLink({ refAdjunto }: { refAdjunto: string }) {
  const [error, setError] = useState<string | null>(null);
  return (
    <div>
      <button
        type="button"
        className="btn btn-sm"
        onClick={() => {
          setError(null);
          verAdjuntoOrden(refAdjunto).catch(() => setError("No se pudo descargar el documento."));
        }}
      >
        ⬇ {nombreDeAdjuntoRef(refAdjunto)}
      </button>
      {error && <div className="fe">{error}</div>}
    </div>
  );
}
