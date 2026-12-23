/** Cierre de la OrdenCliente (estado 2 → 3): resumen de lo transmitido vs. lo vendido,
 * ajuste neto por incidencias, montos de comisión (con auto-fill visible si algún % de
 * comisión seguía vacío) y carga (real) de dos documentos. Se permite cerrar sin ellos,
 * con advertencia ámbar y registro de qué faltó.
 *
 * ADR-209 (petición del usuario): "Confirmo que la información de cierre es correcta."
 * se quita — cargar los documentos (o aceptar cerrarla sin ellos, con la advertencia de
 * arriba) y darle a "Cerrar orden → Estado 3" ya es suficiente, sin un paso extra de
 * confirmación.
 *
 * La precondición (al menos una OI, todas en 2.3) la valida quien abre este formulario
 * (el botón "Cerrar orden →" del detalle de la OC solo aparece cuando ya se cumple).
 */

import { useEffect, useState } from "react";

import { SavingOverlay } from "@/shared/ui";

import { AdjuntoOrdenInput } from "../../components/AdjuntoOrdenInput";
import { listarDocumentosOrdenClienteApi } from "../../adapters/escrituraApi";
import { ordenClienteDocumentoFromApi } from "../../adapters/fromApi";
import type { CerrarOCInput } from "../../state/OrdenesContext";
import { IVA_RATE } from "../../constants";
import { fmtFolio, fmtMonto } from "../../format";
import { findAgencia, findVendedor } from "../../state/catalogosCache";
import { ajusteIncidenciasDeOEs, totalRealDeOE, totalesOC } from "../../state/selectors";
import type { Incidencia, OrdenCliente, OrdenClienteDocumento, OrdenEstacion } from "../../types";
import { DocumentosAdicionales } from "./DocumentosAdicionales";

interface CierreOCFormProps {
  oc: OrdenCliente;
  oesDeLaOC: OrdenEstacion[];
  incidencias: Incidencia[];
  submitting?: boolean;
  submitError?: string | null;
  onConfirmar: (input: CerrarOCInput) => void;
  onCancelar: () => void;
}

export function CierreOCForm({ oc, oesDeLaOC, incidencias, submitting, submitError, onConfirmar, onCancelar }: CierreOCFormProps) {
  const [odcCerradaRef, setOdcCerradaRef] = useState<string | null>(oc.odc_cerrada_ref ?? null);
  const [cartaRef, setCartaRef] = useState<string | null>(oc.carta_conciliacion_ref ?? null);
  // Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): "Notas a
  // Facturación" — antes era "Observaciones libres" de la orden, ahora se captura aquí.
  const [notasFacturacion, setNotasFacturacion] = useState(oc.notas_facturacion ?? "");
  // Pendientes 1812 (petición del usuario, 2026-12-21): checkbox "Por conducto de la
  // Agencia" — Facturación lo lee para precargar la nota correspondiente.
  const [porConductoAgencia, setPorConductoAgencia] = useState(
    oc.facturacion_por_conducto_agencia ?? false,
  );
  // Pendientes 1812: "Documentos adicionales" — N archivos, subida/baja inmediata
  // (igual que Material a Transmitir), no se "confirman" al cerrar.
  const [documentos, setDocumentos] = useState<OrdenClienteDocumento[]>([]);
  useEffect(() => {
    let cancelado = false;
    listarDocumentosOrdenClienteApi(oc.id).then((dtos) => {
      if (!cancelado) setDocumentos(dtos.map(ordenClienteDocumentoFromApi));
    });
    return () => {
      cancelado = true;
    };
  }, [oc.id]);

  const vp = findVendedor(oc.vendedor_principal_id);
  const vs = findVendedor(oc.vendedor_secundario_id);
  const ag = findAgencia(oc.agencia_id);

  const comisionVp = oc.porcentaje_comision_vendedor_principal_snap ?? vp?.porcentaje_comision_default ?? null;
  const comisionVs = oc.vendedor_secundario_id ? (oc.porcentaje_comision_vendedor_secundario_snap ?? vs?.porcentaje_comision_default ?? null) : null;
  const comisionAg = oc.agencia_id ? (oc.porcentaje_comision_agencia_snap ?? ag?.porcentaje_comision_agencia_default ?? null) : null;

  const fixes: string[] = [];
  if (oc.porcentaje_comision_vendedor_principal_snap == null && comisionVp != null) fixes.push(`% vendedor principal → ${comisionVp}% (default del catálogo)`);
  if (oc.vendedor_secundario_id && oc.porcentaje_comision_vendedor_secundario_snap == null && comisionVs != null)
    fixes.push(`% vendedor secundario → ${comisionVs}% (default del catálogo)`);
  if (oc.agencia_id && oc.porcentaje_comision_agencia_snap == null && comisionAg != null) fixes.push(`% agencia → ${comisionAg}% (default del catálogo)`);

  const { total } = totalesOC(oc);
  const montoVp = comisionVp != null ? (total * comisionVp) / 100 : null;
  const montoVs = comisionVs != null ? (total * comisionVs) / 100 : null;
  const montoAg = comisionAg != null ? (total * comisionAg) / 100 : null;

  const totalTransmitido = oesDeLaOC.reduce((s, oe) => s + totalRealDeOE(oe), 0);
  const totalVendido = oc.total_spots;
  const ajusteIncidencias = ajusteIncidenciasDeOEs(incidencias, oesDeLaOC);

  const faltantes: ("odc_cerrada" | "carta_conciliacion")[] = [
    ...(!odcCerradaRef ? (["odc_cerrada"] as const) : []),
    ...(!cartaRef ? (["carta_conciliacion"] as const) : []),
  ];

  const confirmar = () => {
    onConfirmar({
      odcCerradaRef,
      cartaConciliacionRef: cartaRef,
      documentosFaltantes: faltantes,
      comisiones: { vp: comisionVp, vs: comisionVs, ag: comisionAg },
      notasFacturacion,
      facturacionPorConductoAgencia: porConductoAgencia,
    });
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", minHeight: 0 }}>
      <SavingOverlay visible={submitting} />
      <div className="cat-header">
        <div className="cat-title">Cerrar orden — {fmtFolio(oc.folio_orden)}</div>
      </div>

      {/* Dos columnas, como "Nueva orden del cliente": lo calculado/derivado (resumen) a la
          derecha, la captura real (documentos + confirmación) a la izquierda. Evita la
          columna angosta de antes (maxWidth 640 en el propio contenedor con scroll), que
          dejaba media pantalla vacía y forzaba un scroll vertical largo. */}
      <div style={{ flex: 1, overflow: "auto", padding: 22 }}>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 320px",
            gap: 20,
            alignItems: "start",
            maxWidth: 1100,
          }}
        >
          <div>
            <div className="form-card">
              <div className="form-card-title">Documentos de cierre</div>
              <div className="fl">ODC cerrada del cliente</div>
              <AdjuntoOrdenInput tipo="cierre_odc" value={odcCerradaRef} onChange={setOdcCerradaRef} />
              <div className="fl" style={{ marginTop: 8 }}>
                Carta de Conciliación firmada
              </div>
              <AdjuntoOrdenInput tipo="cierre_carta" value={cartaRef} onChange={setCartaRef} />

              {faltantes.length > 0 && (
                <div style={{ background: "var(--amber-bg)", color: "var(--amber-text)", borderRadius: "var(--r)", padding: "8px 11px", fontSize: 12, marginTop: 12 }}>
                  ⚠ Se cerrará sin {faltantes.map((f) => (f === "odc_cerrada" ? "la ODC cerrada" : "la Carta de Conciliación")).join(" ni ")}. Quedará
                  registro de que faltó.
                </div>
              )}
            </div>

            {/* Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): antes
                "Observaciones libres" de la orden, ahora se captura aquí, en el cierre. */}
            <div className="form-card">
              <div className="form-card-title">Notas a Facturación</div>
              <textarea
                className="ftxt"
                rows={3}
                value={notasFacturacion}
                onChange={(e) => setNotasFacturacion(e.target.value)}
                placeholder="Nota que verá Facturación al preparar el CFDI (opcional)"
              />
              {oc.agencia_id && (
                <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, marginTop: 8 }}>
                  <input
                    type="checkbox"
                    checked={porConductoAgencia}
                    onChange={(e) => setPorConductoAgencia(e.target.checked)}
                  />
                  Por conducto de la Agencia
                </label>
              )}
            </div>

            <DocumentosAdicionales ordenId={oc.id} documentos={documentos} onDocumentosChange={setDocumentos} />
          </div>

          <div>
            <div className="form-card">
              <div className="form-card-title">Transmitido vs. vendido</div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                <div style={{ background: "var(--surface2)", borderRadius: "var(--r)", padding: "10px 12px" }}>
                  <div style={{ fontSize: 10, color: "var(--text3)", textTransform: "uppercase", fontWeight: 600 }}>Vendido</div>
                  <div style={{ fontFamily: "var(--mono)", fontSize: 18, fontWeight: 600 }}>{totalVendido}</div>
                </div>
                <div style={{ background: "var(--surface2)", borderRadius: "var(--r)", padding: "10px 12px" }}>
                  <div style={{ fontSize: 10, color: "var(--text3)", textTransform: "uppercase", fontWeight: 600 }}>Transmitido (real)</div>
                  <div
                    style={{
                      fontFamily: "var(--mono)",
                      fontSize: 18,
                      fontWeight: 600,
                      color: totalTransmitido === totalVendido ? "var(--green-text)" : "var(--amber-text)",
                    }}
                  >
                    {totalTransmitido}
                  </div>
                </div>
              </div>
            </div>

            <div className="form-card">
              <div className="form-card-title">Ajuste por incidencias</div>
              <div className="fv mono" style={{ fontSize: 16, fontWeight: 600, marginBottom: 0, color: ajusteIncidencias >= 0 ? "var(--green-text)" : "var(--red-text)" }}>
                {ajusteIncidencias >= 0 ? "+" : ""}
                {fmtMonto(ajusteIncidencias)}
              </div>
            </div>

            <div className="form-card" style={{ marginBottom: 0 }}>
              <div className="form-card-title">Montos de comisión</div>
              <div className="form-card-sub">IVA {(IVA_RATE * 100).toFixed(0)}% incluido en el total.</div>
              {fixes.length > 0 && (
                <div style={{ background: "var(--amber-bg)", color: "var(--amber-text)", borderRadius: "var(--r)", padding: "8px 11px", fontSize: 12, marginBottom: 10 }}>
                  ⚠ Snapshots de comisión llenados automáticamente: {fixes.join(" · ")}
                </div>
              )}
              {montoVp != null && (
                <div className="fv" style={{ fontSize: 13 }}>
                  Vendedor principal ({comisionVp}%): <span className="mono">{fmtMonto(montoVp)}</span>
                </div>
              )}
              {montoVs != null && (
                <div className="fv" style={{ fontSize: 13 }}>
                  Vendedor secundario ({comisionVs}%): <span className="mono">{fmtMonto(montoVs)}</span>
                </div>
              )}
              {montoAg != null && (
                <div className="fv" style={{ fontSize: 13, marginBottom: 0 }}>
                  Agencia ({comisionAg}%): <span className="mono">{fmtMonto(montoAg)}</span>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="df" style={{ flexDirection: "column", alignItems: "stretch", gap: 8 }}>
        {submitError && (
          <div className="state-msg error" style={{ margin: 0, textAlign: "left" }}>
            {submitError}
          </div>
        )}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          <button type="button" className="btn btn-sm" onClick={onCancelar} disabled={submitting}>
            Cancelar
          </button>
          <button
            type="button"
            className="btn btn-sm btn-teal"
            onClick={confirmar}
            disabled={submitting}
          >
            Cerrar orden → Estado 3
          </button>
        </div>
      </div>
    </div>
  );
}
