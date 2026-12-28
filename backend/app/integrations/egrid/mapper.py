"""Traduce `DatosTimbrado` (ya resuelto por `FacturaClienteService._datos_timbrado`,
mismo dataclass que usa `adapter_pac_v40.py` para el archivo plano) al JSON que espera
`sending`/`SendFileDB` de EGRID — documentado en `Documentacion Factura.pdf`/`_json.pdf`
(compartidos por el usuario, 2026-12-05).

Mismo criterio que `adapter_pac_v40.py`: lo que no se puede resolver se OMITE (nunca se
inventa un valor fiscal plausible pero equivocado). Un domicilio desglosado incompleto
se omite ENTERO (no se manda con huecos) — igual que `_domicilio_valores()` del V40.

**CFDI 4.0, catálogo SAT c_ObjetoImp 02** ("Sí objeto de impuesto") y **c_Impuesto 002**
(IVA)/**TipoFactor "Tasa"** son los únicos que este sistema emite — mismos fijos que ya
usa `adapter_pac_v40.py` para el IVA trasladado.
"""

from __future__ import annotations

from decimal import Decimal

from app.integrations.timbrado.port import DatosTimbrado, DomicilioFiscal

#: Catálogo SAT c_Impuesto / TipoFactor para IVA trasladado (mismos fijos que el V40).
_IMPUESTO_IVA = "002"
_TIPO_FACTOR_TASA = "Tasa"
_OBJETO_IMPUESTO_SI = "02"
#: Catálogo SAT c_Exportacion — "01" = No aplica (mismo fijo que el V40).
_EXPORTACION_NO_APLICA = "01"
#: Versión del CFDI que este sistema prepara (CLAUDE.md: el modelo v2 es la referencia;
#: hoy el sistema no emite otra versión).
_VERSION_CFDI = "4.0"
#: TipoRelacion 04 = "Sustitución de los CFDI previos" (catálogo SAT) — mismo fijo que
#: usa `adapter_pac_v40.py._relacionados()` para facturas relacionadas normales (ADR-062).
_TIPO_RELACION_SUSTITUCION = "04"


def _monto(valor: Decimal | None) -> str | None:
    return f"{valor:.2f}" if valor is not None else None


def _sin_nulos(d: dict[str, object]) -> dict[str, object]:
    """Quita claves con valor `None` — EGRID no documenta cómo tratar un campo nulo
    explícito, así que se omite la clave entera en vez de mandar `null`."""
    return {k: v for k, v in d.items() if v is not None}


def _domicilio_json(dom: DomicilioFiscal | None) -> dict[str, object] | None:
    """Bloque `DomicilioFiscalEmisor`/`DomicilioFiscalReceptor` — solo si el domicilio
    desglosado (ADR-059) está COMPLETO (mismo criterio que `esta_completo()` ya usa el
    V40): un domicilio a medias nunca se manda con huecos."""
    if dom is None or not dom.esta_completo():
        return None
    return _sin_nulos(
        {
            "Calle": dom.calle,
            "NumExterno": dom.numero_exterior,
            "NumInterno": dom.numero_interior,
            "Colonia": dom.colonia,
            "Ciudad": dom.localidad,
            "Municipio": dom.municipio,
            "Estado": dom.estado,
            "Pais": dom.pais or "MEX",
            "CP": dom.codigo_postal,
        }
    )


def _tipo_relacion(d: DatosTimbrado) -> str:
    """Igual que `adapter_pac_v40.py._relacionados()`: en una Nota de Crédito es el
    TipoRelacion real capturado (01/03) contra su factura de origen; en cualquier otro
    caso, el 04 fijo de "facturas relacionadas" (ADR-062)."""
    if d.tipo_comprobante == "E":
        return d.tipo_relacion_sat or ""
    return _TIPO_RELACION_SUSTITUCION


def _cfdi_relacionados(d: DatosTimbrado) -> list[dict[str, object]]:
    tipo_relacion = _tipo_relacion(d)
    return [
        {"TipoRelacion": tipo_relacion, "UUID": folio}
        for folio in d.folios_fiscales_relacionados
        if tipo_relacion
    ]


def _detalle_json(d: DatosTimbrado) -> list[dict[str, object]]:
    renglones = []
    for r in d.renglones:
        iva_renglon = (r.importe * d.tasa_iva).quantize(Decimal("0.01"))
        renglones.append(
            _sin_nulos(
                {
                    "ClaveProdServ": d.clave_prod_serv,
                    "Cantidad": r.cantidad,
                    "ClaveUnidad": d.clave_unidad,
                    "Descripcion": r.concepto,
                    "ValorUnitario": _monto(r.precio_unitario),
                    "Importe": _monto(r.importe),
                    "Descuento": "0.00",
                    "ObjetoImp": _OBJETO_IMPUESTO_SI,
                    "TrasladoC": [
                        _sin_nulos(
                            {
                                "Base": _monto(r.importe),
                                "Impuesto": _IMPUESTO_IVA,
                                "TipoFactor": _TIPO_FACTOR_TASA,
                                "TasaOCuota": f"{d.tasa_iva:.6f}",
                                "Importe": _monto(iva_renglon),
                            }
                        )
                    ],
                    "RetenidoC": [],
                }
            )
        )
    return renglones


def _impuestos_json(d: DatosTimbrado) -> dict[str, object]:
    return _sin_nulos(
        {
            "TotalImpuestosTrasladados": _monto(d.iva),
            "Traslado": [
                _sin_nulos(
                    {
                        "Base": _monto(d.subtotal),
                        "Impuesto": _IMPUESTO_IVA,
                        "TipoFactor": _TIPO_FACTOR_TASA,
                        "TasaOCuota": f"{d.tasa_iva:.6f}",
                        "Importe": _monto(d.iva),
                    }
                )
            ],
            "Retencione": [],
        }
    )


def a_json_egrid(d: DatosTimbrado) -> dict[str, object]:
    """Arma el JSON completo que espera `sending`/`SendFileDB`."""
    comprobante = _sin_nulos(
        {
            "Serie": d.serie,
            "Folio": d.numero_factura,
            "Fecha": d.fecha_emision.replace(microsecond=0).isoformat(),
            "FormaPago": d.forma_pago_clave,
            "TipoDeComprobante": d.tipo_comprobante,
            "SubTotal": _monto(d.subtotal),
            "Descuento": "0.00",
            "Moneda": d.moneda,
            "TipoCambio": "1" if d.moneda == "MXN" else None,
            "Total": _monto(d.total),
            "Exportacion": _EXPORTACION_NO_APLICA,
            "MetodoPago": d.metodo_pago_clave,
            "LugarExpedicion": d.codigo_postal_expedicion,
            "Observaciones": d.observaciones,
            "Version": _VERSION_CFDI,
        }
    )
    emisor = _sin_nulos(
        {
            "Rfc": d.emisor_rfc or None,
            "Nombre": d.emisor_nombre or None,
            "RegimenFiscal": d.regimen_fiscal_emisor,
        }
    )
    receptor = _sin_nulos(
        {
            "Rfc": d.receptor_rfc or None,
            "Nombre": d.receptor_nombre or None,
            # Atributo real del SAT en `Receptor` (CFDI 4.0): solo el CP, no el domicilio
            # completo — el bloque desglosado completo va en `DomicilioFiscalReceptor`
            # (nivel raíz, abajo), igual que distingue `lector_cfdi_pago.py`.
            "DomicilioFiscalReceptor": (
                d.receptor_domicilio.codigo_postal if d.receptor_domicilio else None
            ),
            "RegimenFiscalReceptor": d.regimen_fiscal_receptor,
            "UsoCFDI": d.uso_cfdi,
        }
    )
    personalizados = _sin_nulos(
        {
            "NumeroInterno": d.numero_factura,
            "InicioPeriodo": d.periodo_inicio.isoformat(),
            "FinPeriodo": d.periodo_fin.isoformat(),
        }
    )

    cuerpo: dict[str, object] = {
        "Comprobante": comprobante,
        "Emisor": emisor,
        "Receptor": receptor,
        "Detalle": _detalle_json(d),
        "Impuestos": _impuestos_json(d),
        "Personalizados": personalizados,
    }
    relacionados = _cfdi_relacionados(d)
    if relacionados:
        cuerpo["CfdiRelacionados"] = relacionados
    dom_emisor = _domicilio_json(d.emisor_domicilio)
    if dom_emisor:
        cuerpo["DomicilioFiscalEmisor"] = dom_emisor
    dom_receptor = _domicilio_json(d.receptor_domicilio)
    if dom_receptor:
        cuerpo["DomicilioFiscalReceptor"] = dom_receptor
    return cuerpo
