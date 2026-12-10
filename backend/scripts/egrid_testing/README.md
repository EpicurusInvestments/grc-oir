# Pruebas manuales — Timbrado real vía EGRID (ADR-302)

Este folder trae lo necesario para probar el flujo completo (timbrar → scheduler →
cancelar → scheduler) sin tener todavía el token real de EGRID. Nada de aquí corre en
producción.

Archivos:
- `postman_collection.json` — colección para importar en Postman (Modos A/B, factura
  real de tu propia base).
- `mock_egrid_server.py` — servidor local que simula las 5 APIs reales de EGRID (Modo
  B — solo hace falta si quieres probar el adaptador REAL por HTTP sin usar Postman
  como mock; para lo normal no es necesario, ver abajo).
- `postman_mock_server_collection.json` — colección para convertir en **Postman Mock
  Server** (Modo C, petición del usuario 2026-12-09): Postman mismo responde las
  peticiones HTTP reales que salen del backend, sin levantar nada en tu máquina.

## Formas de probar

> **Nota aparte, sin relación con EGRID:** `scripts/seed_dev.py` está roto contra el
> esquema actual (`FacturaAgencia` ya no tiene `orden_id` — se movió a la tabla puente
> `FacturaAgenciaOrden` en una migración anterior y el script no se actualizó). No lo
> uses para esto — por eso la colección busca facturas YA existentes en tu propia base
> en vez de sembrar datos nuevos. Si quieres, repórtalo/arréglalo aparte; no es parte
> de este feature.

### A) Rápida — adaptador mock interno (lo que ya corre por default)

No necesitas nada de este folder aparte de la colección de Postman. El sistema ya trae
`EGRID_MODO=mock` por default: cuando el backend llama a EGRID, en realidad llama a
`app/integrations/egrid/adapter_mock.py`, que responde en el mismo proceso, sin red.

1. Levanta el backend (`docker compose up backend` o como lo corras normalmente).
2. Importa `postman_collection.json` en Postman.
3. Corre la carpeta **"0. Buscar facturas de prueba"**: toma un `factura_id` real de tu
   propia base (uno en `preparada`, otro en `timbrada`) y pégalos en las variables
   `factura_preparada_id` / `factura_timbrada_id` de la colección. Si alguna lista
   viene vacía, usa la pantalla normal del sistema para preparar una factura nueva.
4. Corre la carpeta **"1. Backend GRC-OIR (flujo real)"** en orden. Dos de las
   requests (1.4 y 1.9) no son HTTP — son el recordatorio de correr el job desde la
   terminal, porque los jobs del scheduler son comandos (`python -m app.jobs.run
   <nombre>`), no endpoints. **Importante:** corre cada invocación del job como un
   proceso de terminal NUEVO y separado (no dentro de un REPL que ya tenías abierto) —
   así es exactamente como lo correría el scheduler real, y es la única forma de
   ejercitar de verdad la persistencia del estado del mock entre corridas.

Con esto ya se prueba TODO el flujo de negocio (estados, transiciones, el handoff con
F1/F3, la cascada de cancelación) — lo único que no se ejercita es el cliente HTTP real
contra EGRID, porque el mock interno no usa red.

### B) Completa — adaptador real por HTTP, contra un EGRID simulado

Para probar `adapter_real.py` de verdad (que arma bien el JSON, manda el archivo
multipart, pone el header `Authorization`, reintenta ante 5xx/timeout, etc.) sin
arriesgar pegarle al EGRID real:

1. Levanta el mock standalone (puerto 9000), en una terminal aparte, desde `backend/`:
   ```bash
   python -m scripts.egrid_testing.mock_egrid_server
   ```
2. En el `.env` del backend (o como variables de entorno del proceso), cambia:
   ```bash
   EGRID_MODO=real
   EGRID_TOKEN=token-de-prueba-cualquier-cosa
   EGRID_BASE_URL_FACTURACION=http://localhost:9000
   EGRID_BASE_URL_CANCELACION=http://localhost:9000
   ```
   Reinicia el backend para que tome el cambio.
3. Repite el flujo de la opción A (misma colección de Postman, misma carpeta "1.").
   Ahora las llamadas SÍ salen por HTTP real hacia el mock standalone.
4. Usa la carpeta **"2. Mock EGRID standalone"** de la colección para ver/depurar el
   mock directamente (reiniciar su estado con `_reset`, ver qué recibió con
   `_debug`, o mandarle requests crudas imitando lo que haría EGRID real).

**Importante:** regresa `EGRID_MODO=mock` (o quita la variable, es el default) cuando
termines — no dejes el backend apuntando al mock standalone por accidente.

### C) Postman Mock Server (petición del usuario, 2026-12-09)

En vez de levantar `mock_egrid_server.py` aparte, Postman puede "ser el servicio" él
mismo: `postman_mock_server_collection.json` trae los 5 endpoints con una respuesta
de ejemplo guardada por cada uno — Postman lo convierte en un **Mock Server** con una
URL pública real (tipo `https://xxxx.mock.pstmn.io`), y ahí apuntas
`EGRID_BASE_URL_FACTURACION`/`EGRID_BASE_URL_CANCELACION` (mismo mecanismo de siempre,
no es localhost). Instrucciones completas dentro de la descripción de esa colección
(impórtala en Postman y lee el campo "Overview"/"Docs" de la colección).

Orden sugerido: primero las 3 operaciones no destructivas (sending/searching/VM —
ninguna necesita tocar nada manualmente), cancelación al final (sí necesita cambiar a
mano cuál respuesta de ejemplo está activa, entre la 1a y la 2a corrida del job —
el Mock Server no alterna solo como sí lo hacía `mock_egrid_server.py`).

**Hallazgo de esta sesión, pendiente de confirmar con EGRID:** el endpoint usado para
descargar XML/PDF (`ApiGetDataVM/api/GetInfo`, "Recepción de documentos CFDI") está
documentado por EGRID para consultar por rango de fechas y con campos de "proveedor"
— pinta para el módulo de Facturas de proveedor, no para el CFDI que nosotros mandamos
a timbrar. Se usa adaptado (mandando `uuid` en vez del rango) solo para esta ronda de
pruebas — ver ADR-302 en `docs/arquitectura.md`, sección "Corrección posterior
(2026-12-09)".

## Qué esperar en cada paso (resumen)

| Paso | Acción | Resultado esperado |
|---|---|---|
| Timbrar la factura `preparada` | `POST .../timbrar-egrid` | `enviada_a_timbrado` |
| Correr `consultar_estatus_timbrado` | CLI | `timbrada` + `folio_fiscal_sat` lleno |
| Cancelar la factura `timbrada` | `POST .../cancelar` | `pendiente_cancelado_pac` (NO instantáneo) |
| Correr `consultar_estatus_cancelacion` (1a vez) | CLI | sigue `pendiente_cancelado_pac` (EGRID dice "en proceso") |
| Correr `consultar_estatus_cancelacion` (2a vez) | CLI | `cancelada` (EGRID confirma) |

Si algo no cuadra con esta tabla, revisa primero `docs/arquitectura.md` (ADR-302) y
`docs/modulos/jobs.md` para el detalle de cada pieza.
