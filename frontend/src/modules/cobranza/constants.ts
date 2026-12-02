/** Constantes de adjuntos de Cobranza y Pagos — deben coincidir con
 * `EXTENSIONES_ADJUNTO_FACTURACION` de `backend/app/integrations/almacenamiento/documentos.py`
 * (ADR-301: el router de adjuntos de F3 ahora también acepta XML — lo necesita el
 * Complemento de Pago para subir el CFDI que regresa el PAC, mismo criterio que F2 ya
 * usa para su propio `cfdi_xml`).
 */
export const EXTENSIONES_ADJUNTO_COBRANZA = [
  "pdf",
  "jpg",
  "jpeg",
  "png",
  "docx",
  "xlsx",
  "doc",
  "xls",
  "xml",
] as const;
export const ADJUNTO_COBRANZA_ACCEPT = EXTENSIONES_ADJUNTO_COBRANZA.map((ext) => `.${ext}`).join(
  ",",
);

/** Debe coincidir con `settings.s3_max_pdf_bytes` (10 MB por default). */
export const ADJUNTO_COBRANZA_MAX_BYTES = 10 * 1024 * 1024;
