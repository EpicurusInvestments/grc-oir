/** "Documentos adicionales" del Cierre de la orden (Pendientes 1812, petición del
 * usuario, 2026-12-21): N archivos (cualquier formato salvo ejecutables/scripts, mismo
 * criterio que "Material a Transmitir" — `EXTENSIONES_PELIGROSAS_FORMATO_REAL`), lista
 * PLANA sin concepto de "default" ni orden (mismo patrón que `OrdenEstacionEvidencia`).
 *
 * Selección múltiple de un jalón (como `MaterialATransmitir.tsx`): se suben uno por uno,
 * EN ORDEN — un archivo inválido o que falla no tumba a los demás, se acumulan los
 * errores y se siguen subiendo el resto.
 */

import { useRef, useState } from "react";

import { ApiRequestError } from "@/shared/lib/apiClient";

import {
  descargarDocumentoOrdenClienteApi,
  eliminarDocumentoOrdenClienteApi,
  subirDocumentoOrdenClienteApi,
} from "../../adapters/escrituraApi";
import { ordenClienteDocumentoFromApi } from "../../adapters/fromApi";
import { ADJUNTO_ORDEN_MAX_BYTES, EXTENSIONES_PELIGROSAS_FORMATO_REAL } from "../../constants";
import type { OrdenClienteDocumento } from "../../types";

interface DocumentosAdicionalesProps {
  ordenId: string;
  documentos: OrdenClienteDocumento[];
  onDocumentosChange: (documentos: OrdenClienteDocumento[]) => void;
}

export function DocumentosAdicionales({
  ordenId,
  documentos,
  onDocumentosChange,
}: DocumentosAdicionalesProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [subiendo, setSubiendo] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onElegir = async (archivos: FileList | null) => {
    setError(null);
    if (!archivos || archivos.length === 0) return;

    const errores: string[] = [];
    setSubiendo(true);
    try {
      let actuales = documentos;
      for (const archivo of Array.from(archivos)) {
        const ext = archivo.name.split(".").pop()?.toLowerCase() ?? "";
        if ((EXTENSIONES_PELIGROSAS_FORMATO_REAL as readonly string[]).includes(ext)) {
          errores.push(`${archivo.name}: formato ejecutable/script no permitido (.${ext}).`);
          continue;
        }
        if (archivo.size > ADJUNTO_ORDEN_MAX_BYTES) {
          errores.push(
            `${archivo.name}: excede el tamaño máximo permitido (${Math.round(ADJUNTO_ORDEN_MAX_BYTES / 1024 / 1024)} MB).`,
          );
          continue;
        }
        try {
          const dto = await subirDocumentoOrdenClienteApi(ordenId, archivo);
          actuales = [...actuales, ordenClienteDocumentoFromApi(dto)];
          onDocumentosChange(actuales);
        } catch (e) {
          errores.push(`${archivo.name}: ${e instanceof ApiRequestError ? e.message : "no se pudo subir"}.`);
        }
      }
    } finally {
      setSubiendo(false);
      if (inputRef.current) inputRef.current.value = "";
    }
    if (errores.length > 0) setError(errores.join(" "));
  };

  const onDescargar = async (documento: OrdenClienteDocumento) => {
    setError(null);
    try {
      await descargarDocumentoOrdenClienteApi(ordenId, documento.id, documento.nombre_archivo);
    } catch (e) {
      setError(e instanceof ApiRequestError ? e.message : "No se pudo descargar el documento.");
    }
  };

  const onEliminar = async (documento: OrdenClienteDocumento) => {
    setError(null);
    try {
      await eliminarDocumentoOrdenClienteApi(ordenId, documento.id);
      onDocumentosChange(documentos.filter((d) => d.id !== documento.id));
    } catch (e) {
      setError(e instanceof ApiRequestError ? e.message : "No se pudo quitar el documento.");
    }
  };

  return (
    <div className="form-card">
      <div className="form-card-title">Documentos adicionales</div>
      <div className="form-card-sub">Cualquier archivo que deba acompañar el cierre de esta orden (opcional).</div>

      {documentos.length === 0 && (
        <div className="fv muted" style={{ fontSize: 12, marginBottom: 8 }}>
          Sin documentos subidos todavía.
        </div>
      )}
      {documentos.map((documento) => (
        <div key={documento.id} style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
          <span style={{ flex: 1, fontSize: 13 }}>{documento.nombre_archivo}</span>
          <button type="button" className="btn btn-xs" onClick={() => void onDescargar(documento)}>
            Descargar
          </button>
          <button type="button" className="btn btn-xs btn-danger" onClick={() => void onEliminar(documento)}>
            Quitar
          </button>
        </div>
      ))}

      <input
        ref={inputRef}
        className="file-input"
        type="file"
        multiple
        disabled={subiendo}
        onChange={(e) => void onElegir(e.target.files)}
      />
      {subiendo && (
        <span className="fv muted" style={{ marginLeft: 8, fontSize: 11 }}>
          Subiendo…
        </span>
      )}
      {error && <div className="fe">{error}</div>}
    </div>
  );
}
