"""Mock LOCAL de las 5 APIs de EGRID — `sending`/`SendFileDB`, `searching`/
`GetInfoCFDI`, `ApiGetDataVM`/`GetInfo` (descarga de XML/PDF, adaptado por `uuid` —
petición del usuario, 2026-12-09, ver ADR-302), `canceling`/`CancelarCFDI`,
`canceling`/`ObtenerEstatus`.

**Solo para pruebas manuales.** El sistema ya trae un mock EN PROCESO
(`app/integrations/egrid/adapter_mock.py`, el que corre por default vía
`EGRID_MODO=mock`) que no necesita nada de esto. Este servidor sirve para probar el
adaptador REAL (`adapter_real.py`) por HTTP de verdad — payloads, encabezados,
multipart, reintentos — sin esperar al token real de EGRID ni arriesgar pegarle a la
API real por accidente.

Simula el MISMO ciclo asíncrono que el mock en proceso: `CancelarCFDI` regresa
clave 211 ("en proceso") la primera vez que se pide cancelar un folio fiscal y 202
("ya cancelado") de ahí en adelante; `ObtenerEstatus` regresa "En proceso" la primera
consulta y "Cancelado" las siguientes — así se puede probar el ciclo completo del
scheduler sin esperar al SAT de verdad.

Uso (desde `backend/`, con el mismo entorno virtual del proyecto):

    python -m scripts.egrid_testing.mock_egrid_server
    # o, con recarga automática al editar:
    uvicorn scripts.egrid_testing.mock_egrid_server:app --port 9000 --reload

Luego, para que el backend REAL le hable a este mock en vez de al EGRID real, en
`.env` (o variables de entorno del proceso):

    EGRID_MODO=real
    EGRID_TOKEN=token-de-prueba-cualquier-cosa
    EGRID_BASE_URL_FACTURACION=http://localhost:9000
    EGRID_BASE_URL_CANCELACION=http://localhost:9000

Ver `README.md` en este mismo folder para el flujo completo paso a paso.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import JSONResponse

app = FastAPI(title="Mock EGRID (solo pruebas locales — NO usar en producción)")

# Estado en memoria — se reinicia al reiniciar el proceso; `POST /_reset` lo limpia a
# mano sin reiniciar. Mismo criterio que `adapter_mock.py`: estado compartido entre
# llamadas para poder simular "la segunda vez que se pregunta por esto".
_facturas_enviadas: dict[str, dict[str, Any]] = {}  # numero_factura -> JSON recibido
_cancelaciones_solicitadas: dict[str, int] = {}  # UUID -> veces que se pidió cancelar
_consultas_estatus_cancelacion: dict[str, int] = {}  # UUID -> veces que se consultó


def _uuid_determinista(semilla: str) -> str:
    """Mismo criterio que `adapter_mock._uuid_determinista`: estable, con forma de
    UUID real, para que el resto del sistema (regex de folio fiscal) lo acepte."""
    hexdigest = hashlib.sha256(semilla.encode("utf-8")).hexdigest()[:32]
    return (
        f"{hexdigest[0:8]}-{hexdigest[8:12]}-{hexdigest[12:16]}-"
        f"{hexdigest[16:20]}-{hexdigest[20:32]}"
    ).upper()


@app.post("/sending/api/SendFileDB")
async def sending(file: UploadFile = File(...)) -> JSONResponse:
    """`enviar()` del adaptador real manda aquí el JSON del CFDI como archivo."""
    contenido = await file.read()
    cuerpo = json.loads(contenido)
    numero = (cuerpo.get("Comprobante") or {}).get("Folio") or (
        cuerpo.get("Personalizados") or {}
    ).get("NumeroInterno")
    if numero:
        _facturas_enviadas[numero] = cuerpo
    print(f"[mock-egrid] sending recibido — folio interno: {numero!r}")
    return JSONResponse({"status": "recibido"}, status_code=200)


@app.post("/searching/api/GetInfoCFDI")
async def searching(request: Request) -> JSONResponse:
    """`consultar()` manda `folioInterno` (nuestro `numero_factura`) + `rfcEmisor`."""
    cuerpo = await request.json()
    folio_interno = cuerpo.get("folioInterno")
    rfc_emisor = cuerpo.get("rfcEmisor") or ""
    if folio_interno not in _facturas_enviadas:
        return JSONResponse(
            {
                "uuid": None,
                "rfcReceptor": None,
                "estatus": "NO_ENCONTRADO",
                "msgError": f"No se encontró folioInterno={folio_interno!r} — ¿ya se "
                "mandó con /sending/api/SendFileDB?",
            }
        )
    uuid_simulado = _uuid_determinista(f"{rfc_emisor}:{folio_interno}")
    return JSONResponse(
        {"uuid": uuid_simulado, "rfcReceptor": None, "estatus": "OK", "msgError": None}
    )


_XML_SIMULADO = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b"<!-- XML de prueba del mock standalone de EGRID (sin valor fiscal). -->\n"
    b'<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Version="4.0"/>\n'
)
_PDF_SIMULADO = b"%PDF-1.4\n% PDF de prueba del mock standalone de EGRID.\n%%EOF"


@app.post("/ApiGetDataVM/api/GetInfo")
async def obtener_documento(request: Request) -> JSONResponse:
    """Adaptado (petición del usuario, 2026-12-09): el contrato documentado por EGRID
    es por `FechaDe`/`FechaHasta`; aquí se acepta `uuid` en su lugar, solo para
    pruebas — ver ADR-302, "Corrección posterior (2026-12-09)"."""
    cuerpo = await request.json()
    quiere_xml = str(cuerpo.get("ObtenerXML", "")).lower() == "true"
    quiere_pdf = str(cuerpo.get("ObtenerPDF", "")).lower() == "true"
    return JSONResponse(
        {
            "uuid": cuerpo.get("uuid"),
            "serie": "FSOIR",
            "folio": "99",
            "rfcProveedor": "OTE900101AB1",
            "razonSocialProveedor": "RADIO MEXICO SA DE CV (mock)",
            "total": "1160.00",
            "ordenCompra": "",
            "tipoDoc": "FACTURA",
            "estatus": "Documento Valido",
            "msgError": "",
            "xmlBase64": base64.b64encode(_XML_SIMULADO).decode() if quiere_xml else "",
            "pdfBase64": base64.b64encode(_PDF_SIMULADO).decode() if quiere_pdf else "",
        }
    )


@app.post("/canceling/api/CancelarCFDI")
async def cancelar_cfdi(request: Request) -> JSONResponse:
    cuerpo = await request.json()
    uuid_cfdi = cuerpo.get("UUID") or ""
    intentos = _cancelaciones_solicitadas.get(uuid_cfdi, 0) + 1
    _cancelaciones_solicitadas[uuid_cfdi] = intentos
    if intentos == 1:
        return JSONResponse(
            {
                "clave": "211",
                "descripcion": "Comprobante enviado a cancelar exitosamente",
                "uuid": uuid_cfdi,
            }
        )
    return JSONResponse(
        {"clave": "202", "descripcion": "Folio Fiscal Previamente Cancelado", "uuid": uuid_cfdi}
    )


@app.post("/canceling/api/ObtenerEstatus")
async def obtener_estatus(request: Request) -> JSONResponse:
    cuerpo = await request.json()
    uuid_cfdi = cuerpo.get("UUID") or ""
    intentos = _consultas_estatus_cancelacion.get(uuid_cfdi, 0) + 1
    _consultas_estatus_cancelacion[uuid_cfdi] = intentos
    if intentos == 1:
        return JSONResponse(
            {
                "codigoEstatusSAT": "S",
                "esCancelableSAT": "Cancelable sin aceptación",
                "estadoSAT": "Vigente",
                "estatusCancelacionSAT": "En proceso",
                "validacionEfosSAT": "200",
            }
        )
    return JSONResponse(
        {
            "codigoEstatusSAT": "S",
            "esCancelableSAT": "No Cancelable",
            "estadoSAT": "Cancelado",
            "estatusCancelacionSAT": None,
            "validacionEfosSAT": "200",
        }
    )


@app.post("/_reset")
def reset() -> dict[str, str]:
    """Limpia el estado en memoria sin reiniciar el proceso — útil entre corridas de
    Postman para volver a ver "211"/"En proceso" en vez de "202"/"Cancelado"."""
    _facturas_enviadas.clear()
    _cancelaciones_solicitadas.clear()
    _consultas_estatus_cancelacion.clear()
    return {"status": "reiniciado"}


@app.get("/_debug")
def debug() -> dict[str, Any]:
    """Qué folios/UUIDs ya vio este mock y cuántas veces — para confirmar a ojo que
    el backend de verdad le está pegando a este servidor."""
    return {
        "facturas_enviadas": list(_facturas_enviadas.keys()),
        "cancelaciones_solicitadas": _cancelaciones_solicitadas,
        "consultas_estatus_cancelacion": _consultas_estatus_cancelacion,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=9000)
