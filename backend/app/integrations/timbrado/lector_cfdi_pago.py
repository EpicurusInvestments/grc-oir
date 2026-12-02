"""Lectura del CFDI "Pago" (Complemento de Pago/REP) que regresa el PAC — petición del
usuario (2026-12-02): validar que el XML cargado en "Registrar respuesta del timbrado"
del Complemento de Pago (ADR-301) coincida con los datos fiscales reales del pago, no
solo precargar el Timbre Fiscal Digital como ya hace `lector_respuesta.py`.

Mismo patrón anti-corrupción que `lector_respuesta.py`/`facturas_proveedor/parser.py`:
una lectura PURA de formato de archivo, nunca lanza una excepción hacia afuera — un XML
que no se puede leer se reporta con `ok=False` + `motivo` legible, nunca tumba nada.

Soporta CFDI 3.3 y 4.0 (mismos 2 namespaces que los otros parsers) y Complemento de
Pagos 1.0/2.0 indistintamente: los nodos `Pagos`/`Pago`/`DoctoRelacionado` se buscan
por NOMBRE LOCAL (ignorando el namespace exacto, igual que `lector_respuesta.py` ya
hace con `TimbreFiscalDigital`) y los atributos que cambiaron de nombre entre
versiones (`FormaDePago`→`FormaDePagoP`, `Moneda`→`MonedaP`, `TipoCambio`→
`TipoCambioP`, `Moneda`→`MonedaDR` en `DoctoRelacionado`) se intentan primero con el
nombre de 2.0 y caen al de 1.0 si no existe.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

# Mismas 2 versiones de CFDI que los otros parsers de esta integración.
_NAMESPACES_CFDI = (
    "http://www.sat.gob.mx/cfd/4",
    "http://www.sat.gob.mx/cfd/3",
)
_TAG_PAGOS = "Pagos"
_TAG_PAGO = "Pago"
_TAG_DOCTO_RELACIONADO = "DoctoRelacionado"


def _nombre_local(tag: str) -> str:
    return tag.rpartition("}")[2]


def _hijos_por_nombre_local(
    elemento: ElementTree.Element, nombre: str
) -> list[ElementTree.Element]:
    return [h for h in elemento if _nombre_local(h.tag) == nombre]


def _atributo(elemento: ElementTree.Element, *nombres: str) -> str | None:
    """Prueba cada nombre de atributo EN ORDEN (2.0 primero, 1.0 como respaldo) y
    regresa el primero que exista."""
    for nombre in nombres:
        valor = elemento.get(nombre)
        if valor is not None:
            return valor
    return None


def _decimal(valor: str | None) -> Decimal | None:
    if valor is None:
        return None
    try:
        return Decimal(valor)
    except InvalidOperation:
        return None


def _entero(valor: str | None) -> int | None:
    if valor is None:
        return None
    try:
        return int(valor)
    except ValueError:
        return None


def _fecha(valor: str | None) -> date | None:
    # `Pago/@FechaPago` es un `dateTime` SAT ("2026-11-17T12:00:00") — solo interesa
    # el día para comparar contra `PagoCliente.fecha_pago_cliente`.
    if valor is None:
        return None
    try:
        return datetime.fromisoformat(valor[:19]).date()
    except ValueError:
        return None


@dataclass(frozen=True)
class DoctoRelacionadoLeido:
    """Un `DoctoRelacionado` tal como viene en el XML — sin comparar todavía contra
    nada del sistema (eso lo hace `ComplementoPagoService.validar_xml`)."""

    id_documento: str | None
    serie: str | None
    folio: str | None
    moneda_dr: str | None
    num_parcialidad: int | None
    imp_saldo_ant: Decimal | None
    imp_pagado: Decimal | None
    imp_saldo_insoluto: Decimal | None
    objeto_imp_dr: str | None


@dataclass(frozen=True)
class ResultadoLecturaCfdiPago:
    """`ok=False` nunca es un error de programa, es "este archivo no se pudo leer
    automáticamente", con un `motivo` para mostrar — igual que los otros parsers."""

    ok: bool
    motivo: str | None = None
    tipo_comprobante: str | None = None
    receptor_rfc: str | None = None
    receptor_nombre: str | None = None
    receptor_codigo_postal: str | None = None
    receptor_regimen_fiscal: str | None = None
    receptor_uso_cfdi: str | None = None
    fecha_pago: date | None = None
    forma_de_pago: str | None = None
    moneda_pago: str | None = None
    tipo_cambio: Decimal | None = None
    monto: Decimal | None = None
    documentos: tuple[DoctoRelacionadoLeido, ...] = ()
    #: `True` si el XML trae más de un nodo `Pago` (un solo CFDI con varias fechas de
    #: pago distintas) — caso raro, fuera de alcance (ver docstring del módulo): se
    #: valida solo contra el primero, y quien llame debe avisarlo como discrepancia.
    tiene_mas_de_un_pago: bool = False


def _no_se_pudo_leer(motivo: str) -> ResultadoLecturaCfdiPago:
    return ResultadoLecturaCfdiPago(ok=False, motivo=motivo)


def _docto_relacionado(nodo: ElementTree.Element) -> DoctoRelacionadoLeido:
    return DoctoRelacionadoLeido(
        id_documento=nodo.get("IdDocumento"),
        serie=nodo.get("Serie"),
        folio=nodo.get("Folio"),
        moneda_dr=_atributo(nodo, "MonedaDR", "Moneda"),
        num_parcialidad=_entero(nodo.get("NumParcialidad")),
        imp_saldo_ant=_decimal(nodo.get("ImpSaldoAnt")),
        imp_pagado=_decimal(nodo.get("ImpPagado")),
        imp_saldo_insoluto=_decimal(nodo.get("ImpSaldoInsoluto")),
        objeto_imp_dr=nodo.get("ObjetoImpDR"),
    )


def parsear_cfdi_pago(contenido: bytes) -> ResultadoLecturaCfdiPago:
    """Lee el `Comprobante`/`Receptor` y el Complemento `Pagos/Pago/DoctoRelacionado`
    de un CFDI de tipo "Pago" (REP) ya timbrado."""
    try:
        raiz = ElementTree.fromstring(contenido)
    except ElementTree.ParseError:
        return _no_se_pudo_leer("El archivo no es un XML válido.")

    for ns in _NAMESPACES_CFDI:
        ns_map = {"cfdi": ns}
        if raiz.tag == f"{{{ns}}}Comprobante":
            comprobante = raiz
            break
    else:
        return _no_se_pudo_leer("El XML no tiene la estructura de un CFDI (Comprobante).")

    tipo_comprobante = comprobante.get("TipoDeComprobante")

    receptor = comprobante.find("cfdi:Receptor", ns_map)
    receptor_rfc = receptor.get("Rfc") if receptor is not None else None
    receptor_nombre = receptor.get("Nombre") if receptor is not None else None
    receptor_codigo_postal = (
        receptor.get("DomicilioFiscalReceptor") if receptor is not None else None
    )
    receptor_regimen_fiscal = (
        receptor.get("RegimenFiscalReceptor") if receptor is not None else None
    )
    receptor_uso_cfdi = receptor.get("UsoCFDI") if receptor is not None else None

    complemento = comprobante.find("cfdi:Complemento", ns_map)
    if complemento is None:
        return _no_se_pudo_leer("El CFDI no trae Complemento — ¿ya está timbrado?")

    pagos_nodos = _hijos_por_nombre_local(complemento, _TAG_PAGOS)
    if not pagos_nodos:
        return _no_se_pudo_leer(
            "El Complemento no trae el nodo Pagos — ¿es el XML de un CFDI de tipo Pago?"
        )

    pago_nodos = _hijos_por_nombre_local(pagos_nodos[0], _TAG_PAGO)
    if not pago_nodos:
        return _no_se_pudo_leer("El nodo Pagos no trae ningún Pago.")
    pago = pago_nodos[0]

    documentos = tuple(
        _docto_relacionado(d) for d in _hijos_por_nombre_local(pago, _TAG_DOCTO_RELACIONADO)
    )

    return ResultadoLecturaCfdiPago(
        ok=True,
        tipo_comprobante=tipo_comprobante,
        receptor_rfc=receptor_rfc,
        receptor_nombre=receptor_nombre,
        receptor_codigo_postal=receptor_codigo_postal,
        receptor_regimen_fiscal=receptor_regimen_fiscal,
        receptor_uso_cfdi=receptor_uso_cfdi,
        fecha_pago=_fecha(pago.get("FechaPago")),
        forma_de_pago=_atributo(pago, "FormaDePagoP", "FormaDePago"),
        moneda_pago=_atributo(pago, "MonedaP", "Moneda"),
        tipo_cambio=_decimal(_atributo(pago, "TipoCambioP", "TipoCambio")),
        monto=_decimal(pago.get("Monto")),
        documentos=documentos,
        tiene_mas_de_un_pago=len(pago_nodos) > 1,
    )
