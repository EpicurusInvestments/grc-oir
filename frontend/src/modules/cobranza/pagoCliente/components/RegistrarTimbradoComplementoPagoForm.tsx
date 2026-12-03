/** Registro de la respuesta del timbrador externo para un Complemento de Pago (CFDI
 * "P", ADR-301, petición del usuario) — mismo patrón que
 * `facturacion/facturaCliente/components/RegistrarTimbradoForm.tsx`: el sistema NUNCA
 * timbra (CLAUDE.md §6), estos datos los DEVUELVE el PAC y aquí solo se capturan.
 *
 * Reutiliza el endpoint `POST /facturacion/cfdi-timbrado/leer` (lee el Timbre Fiscal
 * Digital de CUALQUIER CFDI ya timbrado, sin importar el tipo) para precargar folio
 * fiscal/fecha/serie al cargar el XML — mismo mecanismo que Factura/Nota de Crédito.
 */

import { useState } from "react";

import { DateInput } from "@/shared/ui";

import type { LecturaTimbre } from "@/modules/facturacion/api";

import { complementoPagoApi } from "../../api";
import { AdjuntoCobranzaInput } from "../../cobranzaFactura/components/AdjuntoCobranzaInput";

const FOLIO_FISCAL_REGEX =
  /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

function aplicarMascaraFolio(crudo: string): string {
  const hex = crudo.replace(/[^0-9a-fA-F]/g, "").slice(0, 32);
  const partes = [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20, 32)];
  return partes.filter((p) => p !== "").join("-");
}

interface Props {
  /** Petición del usuario (2026-12-02): para poder validar el XML cargado contra lo
   *  que el sistema ya tiene capturado de ESTE pago (`complementoPagoApi.validarXml`). */
  pagoId: string;
  submitting?: boolean;
  submitError?: string | null;
  onConfirm: (data: {
    folio_fiscal_sat: string;
    fecha_timbrado: string;
    serie_timbrado: string | null;
    xml_path: string | null;
    pdf_path: string | null;
  }) => void;
  onCancel: () => void;
}

const hoy = () => new Date().toISOString().slice(0, 10);

export function RegistrarTimbradoComplementoPagoForm({
  pagoId,
  submitting = false,
  submitError,
  onConfirm,
  onCancel,
}: Props) {
  const [folio, setFolio] = useState("");
  const [fecha, setFecha] = useState(hoy());
  const [serie, setSerie] = useState("");
  const [xmlPath, setXmlPath] = useState<string | null>(null);
  const [pdfPath, setPdfPath] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Petición del usuario (2026-12-02): discrepancias entre el XML cargado y lo que el
  // sistema ya tiene capturado — SOLO informa, nunca bloquea "Registrar timbrado".
  const [discrepancias, setDiscrepancias] = useState<string[] | null>(null);
  const [validando, setValidando] = useState(false);

  const onArchivoParaValidar = (archivo: File) => {
    setValidando(true);
    setDiscrepancias(null);
    complementoPagoApi
      .validarXml(pagoId, archivo)
      .then(setDiscrepancias)
      .catch(() => setDiscrepancias(null))
      .finally(() => setValidando(false));
  };

  const onXmlTimbreLeido = (resultado: LecturaTimbre | null) => {
    if (!resultado) return;
    if (resultado.folio_fiscal_sat) {
      setFolio(aplicarMascaraFolio(resultado.folio_fiscal_sat));
      setError(null);
    }
    if (resultado.fecha_timbrado) setFecha(resultado.fecha_timbrado);
    if (resultado.serie_timbrado) setSerie(resultado.serie_timbrado);
  };

  const validarFolioAlSalir = () => {
    const folioLimpio = folio.trim();
    if (!folioLimpio || FOLIO_FISCAL_REGEX.test(folioLimpio)) return;
    setError(
      "El folio fiscal debe ser un UUID válido (8-4-4-4-12 caracteres hexadecimales, " +
        "ej. A1B2C3D4-E5F6-7890-ABCD-EF1234567890).",
    );
  };

  const confirmar = () => {
    const folioLimpio = folio.trim();
    if (!folioLimpio) {
      setError("El folio fiscal (UUID del CFDI) es obligatorio.");
      return;
    }
    if (!FOLIO_FISCAL_REGEX.test(folioLimpio)) {
      setError(
        "El folio fiscal debe ser un UUID válido (8-4-4-4-12 caracteres hexadecimales, " +
          "ej. A1B2C3D4-E5F6-7890-ABCD-EF1234567890).",
      );
      return;
    }
    onConfirm({
      folio_fiscal_sat: folioLimpio,
      fecha_timbrado: fecha,
      serie_timbrado: serie.trim() || null,
      xml_path: xmlPath,
      pdf_path: pdfPath,
    });
  };

  return (
    <>
      <div className="cat-header">
        <div>
          <div className="cat-title">Registrar respuesta del timbrado</div>
          <div className="cat-sub">
            Complemento de Pago. Captura el folio fiscal (UUID), la fecha de timbrado, y carga
            los archivos XML y PDF que regresa el timbrador.
          </div>
        </div>
        <button type="button" className="btn btn-sm" onClick={onCancel} disabled={submitting}>
          ← Cancelar
        </button>
      </div>

      <div style={{ flex: 1, overflow: "auto", padding: "20px 24px" }}>
        <div style={{ maxWidth: 760, margin: "0 auto" }}>
          <div className="form-card">
            <div className="fl fl-required">Folio fiscal SAT (UUID)</div>
            <input
              className="fi"
              style={{ fontFamily: "var(--mono)", fontSize: 12 }}
              placeholder="A1B2C3D4-E5F6-7890-ABCD-EF1234567890"
              value={folio}
              onChange={(e) => {
                setFolio(aplicarMascaraFolio(e.target.value));
                setError(null);
              }}
              onBlur={validarFolioAlSalir}
            />
            <div className="r2">
              <div>
                <div className="fl fl-required">Fecha de timbrado</div>
                <DateInput value={fecha} onChange={setFecha} />
              </div>
              <div>
                <div className="fl">Serie / certificado (opcional)</div>
                <input
                  className="fi"
                  placeholder="Serie de timbrado"
                  value={serie}
                  onChange={(e) => setSerie(e.target.value)}
                />
              </div>
            </div>
            <div className="r2">
              <div>
                <div className="fl">Archivo XML</div>
                <AdjuntoCobranzaInput
                  tipo="complemento_pago_xml"
                  placeholder="Cargar XML del CFDI"
                  value={xmlPath}
                  onChange={setXmlPath}
                  onArchivoXmlLeidoTimbre={onXmlTimbreLeido}
                  onArchivoParaValidar={onArchivoParaValidar}
                />
              </div>
              <div>
                <div className="fl">Archivo PDF</div>
                <AdjuntoCobranzaInput
                  tipo="complemento_pago_pdf"
                  // Fix (petición del usuario, con captura): "Cargar PDF del
                  // Complemento" no cabía en el ancho angosto del panel de detalle
                  // (~420px) y se desbordaba — se acorta, igual de claro en contexto.
                  placeholder="Cargar PDF"
                  value={pdfPath}
                  onChange={setPdfPath}
                />
              </div>
            </div>
            {!validando &&
              discrepancias !== null &&
              (discrepancias.length === 0 ? (
                <div
                  style={{
                    background: "var(--green-bg)",
                    color: "var(--green-text)",
                    borderRadius: "var(--r)",
                    padding: "8px 11px",
                    fontSize: 12,
                    marginTop: 8,
                  }}
                >
                  ✓ El XML coincide con los datos capturados.
                </div>
              ) : (
                <div
                  style={{
                    background: "var(--amber-bg)",
                    color: "var(--amber-text)",
                    borderRadius: "var(--r)",
                    padding: "8px 11px",
                    fontSize: 12,
                    marginTop: 8,
                  }}
                >
                  <strong>El XML no coincide en {discrepancias.length} punto(s)</strong> (esto no
                  bloquea registrar el timbrado, solo avisa):
                  <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
                    {discrepancias.map((d, i) => (
                      <li key={i}>{d}</li>
                    ))}
                  </ul>
                </div>
              ))}
            {error && <div className="fe">{error}</div>}
          </div>

          {submitError && (
            <div className="state-msg error" style={{ margin: "0 0 14px", textAlign: "left" }}>
              {submitError}
            </div>
          )}
        </div>
      </div>

      <div className="df">
        <button type="button" className="btn btn-sm" onClick={onCancel} disabled={submitting}>
          Cancelar
        </button>
        <button type="button" className="btn btn-sm btn-primary" onClick={confirmar} disabled={submitting}>
          {submitting ? "Guardando…" : "Registrar timbrado"}
        </button>
      </div>
    </>
  );
}
