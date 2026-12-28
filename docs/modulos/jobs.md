# Scheduler de jobs (`backend/app/jobs/`)

> Infraestructura transversal, no un módulo de negocio de la especificación BD v2.
> Nace con el timbrado real vía EGRID (ADR-302, petición del usuario, 2026-12-05) y
> queda lista para que otros flujos automáticos (futuras consultas periódicas a
> sistemas externos) se sumen con el mismo mecanismo.

## Por qué no vive dentro de FastAPI/uvicorn

- **`BackgroundTasks`** no sobrevive un restart del proceso y no es programable (no
  hay forma de decirle "cada 5 minutos").
- **`APScheduler` dentro del proceso de la API** dispara DOBLE en cuanto hay 2+
  réplicas o workers de uvicorn — cada proceso correría su propio scheduler sin
  saberlo del otro.

En vez de eso, cada job es una función `ejecutar(db: Session) -> ResultadoJob`
normal, que reutiliza el mismo `router → service → repository` y el patrón
puerto+adaptador de siempre (`app/integrations/`) — nada de SQL crudo ni lógica
duplicada. Un **CLI** (`python -m app.jobs.run <nombre_job>`) la invoca con candado +
bitácora.

**Un job nuevo que toque una relación no importada truena con `NoReferencedTableError`
(bug real, corregido, ver "Corrección posterior" bajo ADR-302 en
`docs/arquitectura.md`).** `app/jobs/run.py` importa `app.main` al arrancar SOLO para
que SQLAlchemy registre todos los modelos antes de correr cualquier job (nunca abre
conexión ni usa el `app` de FastAPI) — si agregas un job que llama a un servicio con
relaciones hacia modelos de otro módulo, ya está cubierto por ese import; no hace
falta repetirlo por job.

## Cómo correrlo

```bash
# Un job, una vez (dentro del contenedor backend o el del worker):
python -m app.jobs.run consultar_estatus_timbrado
python -m app.jobs.run consultar_estatus_cancelacion
python -m app.jobs.run consultar_estatus_timbrado_complemento_pago

# Loop de desarrollo local (lo que corre el servicio `worker` de docker-compose.yml):
python -m app.jobs.run_scheduler
```

`docker-compose.yml` levanta un servicio `worker` (mismo `build: ./backend`) que corre
`run_scheduler.py` — un loop simple que invoca los 3 jobs cada
`JOBS_INTERVALO_SEGUNDOS` (default 300s, `.env.example`). **Esto es SOLO para
desarrollo local.** En producción, un scheduler externo (EventBridge + ECS/Fargate,
**fuera de alcance de esta rama**) invocaría `python -m app.jobs.run <nombre_job>`
directo, con su propio cronograma — el loop de `run_scheduler.py` no se usa ahí.

## Jobs implementados

| Job | Candidatas | Qué hace |
|---|---|---|
| `consultar_estatus_timbrado` | `FacturaCliente.estado_facturacion == 'enviada_a_timbrado'` | Consulta `searching`/`GetInfoCFDI` de EGRID; si ya trae folio fiscal, intenta descargar el XML/PDF (`obtener_documento()`, "mejor esfuerzo" — ver abajo) y llama `FacturaClienteService.timbrar()` tal cual (mismo handoff F1/F3/NC que el registro manual). |
| `consultar_estatus_cancelacion` | `FacturaCliente.estado_facturacion == 'pendiente_cancelado_pac'` | Consulta `ObtenerEstatus` de EGRID; si el SAT confirma, llama `FacturaClienteService._cancelar_efectivo()` (misma cascada que la cancelación instantánea); si rechaza ("Solicitud Rechazada"), regresa la factura a `timbrada`/`entregada`. |
| `consultar_estatus_timbrado_complemento_pago` (petición del usuario, 2026-12-16) | `ComplementoPago.estatus_complemento_pago == 'enviado_a_timbrado'` | Mismo mecanismo que `consultar_estatus_timbrado`, pero para el Complemento de Pago (CFDI "P") — usa `ComplementoPagoService.identificador_egrid()` (en vez de `numero_factura`/`empresa_facturadora_id` directos) para el `folioInterno`/RFC emisor, y llama `ComplementoPagoService.timbrar()` tal cual. Ver ADR-302, "Corrección posterior 2026-12-16". |

Los 3 viven en `app/jobs/<nombre>.py`, exponen `NOMBRE: str` y
`ejecutar(db: Session) -> ResultadoJob` (`app/jobs/resultado.py`:
`procesados`/`fallidos`/`errores`). Cada factura candidata tiene su propio
`try/except` + commit — si una falla, las demás ya procesadas quedan guardadas (nunca
se pierde el lote completo por un solo registro problemático).

### Descarga de XML/PDF (`consultar_estatus_timbrado`, petición del usuario 2026-12-09)

Justo antes de llamar a `timbrar()`, el job llama a `TimbradoEgridPort.obtener_documento()`
(`ApiGetDataVM/api/GetInfo` — **provisional**, ver ADR-302 "Corrección posterior
2026-12-09" en `docs/arquitectura.md`: el contrato documentado de EGRID es por rango de
fechas y sus campos de respuesta parecen de "Facturas de proveedor", no del CFDI propio;
se usa adaptado por `uuid` mientras se confirma). Si trae XML/PDF, los guarda con
`AlmacenamientoPort.subir()` (mismo prefijo que la carga manual: `facturacion/cfdi/xml/`
/ `facturacion/cfdi/pdf/`) y pasa esas claves a `TimbrarIn`. **"Mejor esfuerzo":** un
fallo aquí (red, almacenamiento) nunca bloquea el timbrado — el folio fiscal ya se
confirmó por `searching`; `xml_path`/`pdf_path` quedan en `None`, igual que permite
capturarlos a mano después.

## Candado anti-duplicado (`app/jobs/lock.py`)

Tabla `job_lock` (`job_nombre` PK, `tomado_en`, `vence_en`) — **no** `sp_getapplock`
(específico de SQL Server, no existe en SQLite, y este proyecto desarrolla contra
SQLite por default, ADR-028). `candado_job(db, nombre)` es un context manager: toma el
candado, lo libera SIEMPRE al salir (éxito o excepción); un candado vencido (el
proceso anterior murió sin liberarlo) se reemplaza en vez de bloquear para siempre.

## Bitácora (`app/jobs/models.py` · `JobEjecucion`)

Una fila por corrida: `job_nombre`, `inicio`, `fin`, `procesados`, `fallidos`,
`error` (los mensajes de `ResultadoJob.errores`, unidos). La escribe `run.py` antes y
después de invocar el job — auditoría mínima exigida por CLAUDE.md §6 para cualquier
proceso automático.

## "Usuario sistema"

Los registros que crea un job (p.ej. el handoff de `timbrar()`) necesitan un
`CurrentUser`/`created_by` real. En vez de sembrar un usuario nuevo solo para esto, se
reutiliza el admin sembrado desde F0-04 (`dev.admin`,
`CurrentUser(username="dev.admin", area=Area.ADMIN)`) — mismo criterio que ya usan
los scripts de un solo uso (`scripts/seed_qa_cancelaciones.py`): `resolver_usuario_id`
lo encuentra por `nombre_usuario`, sin necesidad de un `usuario_id` fijo en el
`CurrentUser`.

## Pruebas

`backend/app/tests/test_f2_08_jobs_egrid.py`: ciclo completo timbrar → job (promueve a
`timbrada` con handoff completo), cancelar → `pendiente_cancelado_pac` → job (1a
corrida sigue pendiente, 2a confirma la cascada), rechazo de EGRID (regresa al estado
de origen), candado anti-duplicado (bloquea una segunda corrida concurrente, retoma
uno vencido), `run.ejecutar_job` (registra bitácora, libera el candado, nombre
desconocido regresa código 2).

`backend/app/tests/test_f3_04_complemento_pago.py` (sección "Timbrado real vía
EGRID"): mismo ciclo (timbrar vía EGRID → job promueve a `timbrado` reusando
`timbrar()`; el job ignora un complemento enviado por el flujo manual) + una prueba
dedicada de `_datos_timbrado_egrid()`/`a_json_egrid()` que confirma que el JSON fuerza
`TipoDeComprobante: "P"` y `UsoCFDI: "CP01"` aunque reuse el resto del mapeo de
Factura/NC.

**Bug real corregido (2026-12-16, reportado por el usuario con captura, probando con
el Mock Server de Postman):** `consultar_estatus_timbrado_complemento_pago.py`
reutilizaba `_guardar_documento_descargado()` de `consultar_estatus_timbrado.py` SIN
cambiar sus prefijos de almacenamiento — el XML/PDF del Complemento de Pago se
guardaba bajo `facturacion/cfdi/xml|pdf/` (el prefijo de Factura) en vez de
`cobranza/pagos/complemento/xml|pdf/` (el suyo propio, `app/modules/cobranza/
adjuntos.py`). `GET /cobranza/adjuntos` los rechazaba con 404: cada router de
adjuntos (`app/shared/adjuntos_router.py`) solo sirve objetos de SUS PROPIOS
prefijos — guardarraíl de seguridad entre módulos, no un bug de ese router. **Fix:**
`_guardar_documento_descargado()` ahora acepta `prefijo_xml`/`prefijo_pdf` opcionales
(default: los de Factura, para no tocar `consultar_estatus_timbrado.py`); el job de
Complemento de Pago pasa los suyos explícitos. Prueba nueva que confirma el prefijo
correcto en `test_f3_04_complemento_pago.py`. Los registros ya guardados con el
prefijo malo en la base de desarrollo se corrigieron a mano (re-descarga vía
`obtener_documento()` + update del `xml_path`/`pdf_path`).
