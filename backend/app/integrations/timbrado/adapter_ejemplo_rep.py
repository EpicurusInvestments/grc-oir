"""Adaptador de EJEMPLO/PRUEBA del archivo plano del Complemento de Pago (CFDI "Pago").

**NO es el layout real del PAC** (ADR-301). A diferencia de la factura normal (layout
V40, `adapter_pac_v40.py`, reconstruido de un ejemplo REAL de producción), todavía no
existe un ejemplo real del PAC para un CFDI de tipo "Pago" — construirlo a ciegas desde
la especificación del SAT arriesgaba producir un archivo que el PAC rechazara o pidiera
en otro formato.

Petición explícita del usuario (2026-12-02): mientras llega ese ejemplo real, generar
un archivo de EJEMPLO/PRUEBA para no dejar el botón "Archivo Plano" sin nada que bajar
(antes `ComplementoPagoService.archivo_plano()` rechazaba siempre con 409). Este
adaptador se construyó a partir de los nodos/atributos que el SAT documenta para el
Complemento de Pago (CFDI "Pagos" 2.0) — `Pagos:Pago` (FechaPago, FormaDePagoP,
MonedaP, Monto) y `Pagos:Pago:DoctoRelacionado` (IdDocumento = folio fiscal del CFDI
que se paga, Serie, Folio, MonedaDR, NumParcialidad, ImpSaldoAnt, ImpPagado,
ImpSaldoInsoluto) — **NO de un ejemplo real de este PAC**.

**Antes de usarlo en producción: confirmar el layout real con el PAC** — en cuanto
llegue un ejemplo real, este adaptador se reemplaza igual que se hizo con la factura
normal (ADR-048), y deja de usarse `nombre_formato = "rep-ejemplo"` como adaptador
activo.
"""

from __future__ import annotations

from decimal import Decimal

from app.integrations.timbrado.port import DatosPagoTimbrado, DocumentoRelacionadoTimbrado

#: Fin de línea del layout — mismo criterio que `adapter_pac_v40.py` (CRLF).
CRLF = "\r\n"

_BANNER = (
    "================ EJEMPLO DE PRUEBA, NO ES EL LAYOUT REAL DEL PAC ================\n"
    "Construido desde los nodos CFDI «Pagos 2.0» que documenta el SAT (Pago/\n"
    "DoctoRelacionado), NO de un ejemplo real de produccion de este PAC — ver ADR-301\n"
    "en docs/arquitectura.md. Sirve para probar el flujo; confirmar el layout real con\n"
    "el PAC antes de usarlo en produccion.\n"
    "===================================================================================="
)

_INICIO = "XXXINICIO"
_FIN_DOCUMENTO = "XXXFINDO"

#: Ancho de la columna de clave (estilo similar al layout real de factura, para que el
#: archivo se lea igual de fácil — no implica que el PAC espere esta misma columna).
_COL_VALOR = 20


class ErrorCodificacionTimbradoPago(ValueError):
    """Un carácter no cabe en la codificación del layout. Se falla en vez de mutilarlo
    (mismo criterio que `ErrorCodificacionTimbrado` de la factura normal)."""


def _texto(valor: object) -> str:
    """Normaliza a una línea. El layout es posicional: un salto interno lo rompería."""
    if valor is None:
        return ""
    return str(valor).replace("\r", " ").replace("\n", " ").rstrip()


def _monto(valor: Decimal | None) -> str:
    return f"{valor:.2f}" if valor is not None else ""


def _campos(pares: dict[str, str]) -> list[str]:
    return [f"{clave.ljust(_COL_VALOR)}{valor}" for clave, valor in pares.items()]


class TimbradoExportPagoEjemplo:
    """Genera el archivo de EJEMPLO/PRUEBA del Complemento de Pago. Ver el docstring del
    módulo: NO es el layout real del PAC."""

    nombre_formato = "rep-ejemplo"

    def __init__(self, encoding: str = "cp1252") -> None:
        self._encoding = encoding

    # ── API del puerto ────────────────────────────────────────────────────────
    def campos_faltantes(self, datos: DatosPagoTimbrado) -> list[str]:
        faltantes = list(datos.no_resueltos)
        if not datos.emisor_rfc:
            faltantes.append("Pago.RfcEmisorCtaOrd (RFC del emisor)")
        if not datos.receptor_rfc:
            faltantes.append("Pago.RfcReceptor (RFC del receptor)")
        for doc in datos.documentos:
            if not doc.folio_fiscal_sat:
                faltantes.append(
                    f"DoctoRelacionado.IdDocumento de {doc.numero_factura} (esa factura "
                    "todavía no tiene folio fiscal registrado)"
                )
        return faltantes

    def nombre_archivo(self, datos: DatosPagoTimbrado) -> str:
        numero = _texto(datos.numero_pago).replace(" ", "_") or "SIN_NUMERO"
        return f"EJEMPLO_PRUEBA_PAGO_{numero}.txt"

    def exportar(self, datos: DatosPagoTimbrado) -> bytes:
        lineas: list[str] = [_BANNER, "", _INICIO, "================ Pago"]
        lineas.extend(self._pago(datos))
        for i, doc in enumerate(datos.documentos, start=1):
            lineas.append(f"================ DoctoRelacionado {i}")
            lineas.extend(self._documento(doc))
        lineas.append(_FIN_DOCUMENTO)
        texto = CRLF.join(lineas) + CRLF
        return self._codificar(texto)

    # ── Armado ────────────────────────────────────────────────────────────────
    def _codificar(self, texto: str) -> bytes:
        try:
            return texto.encode(self._encoding)
        except UnicodeEncodeError as exc:
            fragmento = texto[max(0, exc.start - 30) : exc.end + 30].replace(CRLF, " ⏎ ")
            raise ErrorCodificacionTimbradoPago(
                f"El carácter {texto[exc.start:exc.end]!r} no existe en la codificación "
                f"'{self._encoding}' del layout. Contexto: …{fragmento}…"
            ) from exc

    def _pago(self, d: DatosPagoTimbrado) -> list[str]:
        return _campos(
            {
                "FechaPago": d.fecha_pago.isoformat(),
                "FormaDePagoP": _texto(d.forma_pago_clave),
                "MonedaP": _texto(d.moneda),
                "Monto": _monto(d.monto_total),
                "RfcEmisorCtaOrd": _texto(d.emisor_rfc),
                "NomEmisorCtaOrd": _texto(d.emisor_nombre),
                "RfcReceptor": _texto(d.receptor_rfc),
                "NomReceptor": _texto(d.receptor_nombre),
            }
        )

    def _documento(self, doc: DocumentoRelacionadoTimbrado) -> list[str]:
        return _campos(
            {
                "IdDocumento": _texto(doc.folio_fiscal_sat),
                "Serie": _texto(doc.serie),
                "Folio": _texto(doc.numero_factura),
                "MonedaDR": _texto(doc.moneda),
                "NumParcialidad": str(doc.numero_parcialidad),
                "ImpSaldoAnt": _monto(doc.importe_saldo_anterior),
                "ImpPagado": _monto(doc.importe_pagado),
                "ImpSaldoInsoluto": _monto(doc.importe_saldo_insoluto),
                # 02 = "Sí objeto de impuesto" (catálogo SAT c_ObjetoImp) — mismo
                # criterio fijo que ya usa `adapter_pac_v40.py` para el IVA trasladado.
                "ObjetoImpDR": "02",
            }
        )
