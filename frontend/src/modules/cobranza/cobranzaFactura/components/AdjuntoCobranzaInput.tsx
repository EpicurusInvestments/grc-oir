/** Input de adjunto de Cobranza (comprobante de pago / estado de cuenta): mismo patrón
 * clickeable que `facturacion/facturaCliente/components/AdjuntoFacturaInput.tsx` — toda
 * la caja punteada es un `<label>` que envuelve un `<input type="file">` oculto, con
 * subida real al backend (S3/local vía `AlmacenamientoPort`).
 */

import { useRef, useState } from "react";

import { ApiRequestError } from "@/shared/lib/apiClient";

import { cfdiTimbradoApi, type LecturaTimbre } from "@/modules/facturacion/api";

import { adjuntosCobranzaApi, nombreDeAdjuntoCobranzaRef, type TipoAdjuntoCobranza } from "../../api";
import {
  ADJUNTO_COBRANZA_ACCEPT,
  ADJUNTO_COBRANZA_MAX_BYTES,
  EXTENSIONES_ADJUNTO_COBRANZA,
} from "../../constants";

interface AdjuntoCobranzaInputProps {
  tipo: TipoAdjuntoCobranza;
  /** Texto de la caja vacía, p.ej. "Cargar comprobante". */
  placeholder: string;
  value: string | null | undefined;
  onChange: (ref: string) => void;
  disabled?: boolean;
  /** ADR-301 (petición del usuario): al elegir un XML (nunca un PDF), lee el Timbre
   *  Fiscal Digital (folio fiscal/fecha de timbrado/certificado) en PARALELO a la
   *  subida — usada por `RegistrarTimbradoComplementoPagoForm.tsx`. Mismo mecanismo
   *  que `AdjuntoFacturaInput.onArchivoXmlLeidoTimbre` de F2 (endpoint compartido,
   *  format-agnóstico entre tipos de CFDI). Opcional: sin ella, el campo se comporta
   *  exactamente como antes. */
  onArchivoXmlLeidoTimbre?: (resultado: LecturaTimbre | null) => void;
  /** Petición del usuario (2026-12-02): al elegir un XML (nunca un PDF), entrega el
   *  `File` crudo EN PARALELO a la subida — para que quien use este input pueda
   *  mandarlo íntegro a validar contra otro endpoint (p. ej. "validar-xml" del
   *  Complemento de Pago). A diferencia de `onArchivoXmlLeidoTimbre` (que entrega un
   *  resultado YA parseado por un endpoint específico), aquí el File se manda tal
   *  cual porque el endpoint de validación necesita el archivo completo. */
  onArchivoParaValidar?: (archivo: File) => void;
}

export function AdjuntoCobranzaInput({
  tipo,
  placeholder,
  value,
  onChange,
  disabled,
  onArchivoXmlLeidoTimbre,
  onArchivoParaValidar,
}: AdjuntoCobranzaInputProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [subiendo, setSubiendo] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [verError, setVerError] = useState<string | null>(null);

  const onElegir = async (archivo: File | undefined) => {
    setError(null);
    if (!archivo) return;

    // Validación en el front (UX inmediata): el backend SIEMPRE revalida extensión,
    // magic bytes y tamaño — esto no la reemplaza, la anticipa.
    const ext = archivo.name.split(".").pop()?.toLowerCase() ?? "";
    if (!(EXTENSIONES_ADJUNTO_COBRANZA as readonly string[]).includes(ext)) {
      setError(`Extensión no permitida. Usa: ${EXTENSIONES_ADJUNTO_COBRANZA.join(", ")}.`);
      if (inputRef.current) inputRef.current.value = "";
      return;
    }
    if (archivo.size > ADJUNTO_COBRANZA_MAX_BYTES) {
      setError(
        `El archivo excede el tamaño máximo permitido (${Math.round(ADJUNTO_COBRANZA_MAX_BYTES / 1024 / 1024)} MB).`,
      );
      if (inputRef.current) inputRef.current.value = "";
      return;
    }

    // ADR-301: en paralelo a la subida, independiente de ella — un fallo aquí nunca
    // debe tumbar la subida normal del archivo (se traga el error, `null` sigue
    // permitiendo capturar a mano).
    if (tipo.endsWith("_xml") && onArchivoXmlLeidoTimbre) {
      cfdiTimbradoApi
        .leer(archivo)
        .then((r) => onArchivoXmlLeidoTimbre(r.ok ? r : null))
        .catch(() => onArchivoXmlLeidoTimbre(null));
    }
    if (tipo.endsWith("_xml") && onArchivoParaValidar) {
      onArchivoParaValidar(archivo);
    }

    setSubiendo(true);
    try {
      const { ref } = await adjuntosCobranzaApi.subir(tipo, archivo);
      onChange(ref);
    } catch (e) {
      setError(e instanceof ApiRequestError ? e.message : "No se pudo subir el archivo.");
    } finally {
      setSubiendo(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  const onVer = async () => {
    if (!value) return;
    setVerError(null);
    try {
      await adjuntosCobranzaApi.ver(value);
    } catch (e) {
      setVerError(e instanceof ApiRequestError ? e.message : "No se pudo abrir el documento.");
    }
  };

  return (
    <div>
      <label className={`dropzone${value ? " has-file" : ""}`}>
        <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true" style={{ flexShrink: 0 }}>
          <path d="M7 2v6M4 5l3-3 3 3" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
        </svg>
        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          {subiendo ? "Subiendo…" : value ? nombreDeAdjuntoCobranzaRef(value) : placeholder}
        </span>
        <input
          ref={inputRef}
          type="file"
          accept={ADJUNTO_COBRANZA_ACCEPT}
          disabled={disabled || subiendo}
          onChange={(e) => void onElegir(e.target.files?.[0])}
        />
      </label>
      {!subiendo && value && (
        <button type="button" className="btn btn-sm" onClick={() => void onVer()}>
          Descargar
        </button>
      )}
      {error && <div className="fe">{error}</div>}
      {verError && <div className="fe">{verError}</div>}
    </div>
  );
}
