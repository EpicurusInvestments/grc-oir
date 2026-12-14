# Arquitectura — Sistema GRC-OIR

> Documento VIVO: se actualiza cada vez que se toma o cambia una decisión de
> arquitectura (ver skill `documentacion-proyecto`). Las decisiones se registran como
> ADRs ligeros (Architecture Decision Records): contexto → decisión → consecuencias.
> Así cualquier integrante entiende POR QUÉ el sistema es como es, no solo cómo es.

## Visión general

Aplicación web por capas: Presentación (React+TS) → API (FastAPI, /api/v1) →
Negocio (servicios con máquina de estados y fórmulas) → Integración (adaptadores:
timbrador, NOI, bancos, facturas proveedor) → Datos (SQL Server en AWS RDS).
Los actores externos (clientes, agencias, afiliados) no acceden al sistema.

[[POR LLENAR: insertar/enlazar diagrama de arquitectura actualizado]]

## Decisiones de arquitectura (ADRs)

### ADR-001 — Stack: React+TS / FastAPI / SQL Server en AWS RDS
- **Estado:** aceptada · **Fecha:** [[POR LLENAR]]
- **Contexto:** requerimientos de GRC (multicapa, API First, BD relacional) y equipo.
- **Decisión:** frontend React+TypeScript; backend Python/FastAPI; BD Microsoft SQL
  Server gestionada en AWS RDS; desarrollo local con Docker.
- **Consecuencias:** OpenAPI automático; necesidad de driver ODBC en imágenes; ENUMs
  como CHECK constraints; tipos generables hacia el front.

### ADR-002 — Preparación de facturas, no timbrado
- **Estado:** aceptada (propuesta Pointwise, principio de diseño)
- **Decisión:** el sistema prepara la información del CFDI y exporta archivo plano al
  timbrador externo; recibe folio fiscal y datos de timbrado. No se integra un PAC.
- **Consecuencias:** la integración fiscal se reduce a exportar/importar archivos con
  validación; el ciclo se modela con `enviada_a_timbrado → timbrada`.

### ADR-003 — SAP como referencia capturada
- **Estado:** aceptada (alcance inicial)
- **Decisión:** las requisiciones capturan el número de OC de SAP; sin integración
  directa. Un alcance ampliado podría agregar consulta a SAP (a evaluar).

### ADR-004 — Monolito modular
- **Estado:** propuesta · [[POR LLENAR: confirmar]]
- **Decisión:** un solo despliegue de backend organizado por módulos que espejan las
  fases; sin microservicios en esta etapa.

### ADR-005 — Plaza de la Estación: herencia desde el Afiliado (Opción A)
- **Estado:** **revertida por [[ADR-094]]** (2026-09-20) · **Fecha:** (F0-01)
- **Contexto:** tanto `Estacion` como `Afiliado` tienen `plaza_id`; podían divergir.
- **Decisión (histórica):** la estación HEREDA la plaza de su afiliado. `Estacion.plaza_id`
  se asigna en el servicio = `Afiliado.plaza_id` y no se captura en el formulario. Se
  asume que un afiliado opera en una sola plaza.
- **Consecuencias:** UI más simple (inferencia automática, como en la pantalla aprobada);
  consistencia garantizada por diseño. Si a futuro un afiliado opera en varias plazas, se
  revisará para pasar a captura libre.
- **Nota (2026-09-20):** superada por ADR-094 — la nueva pantalla "Estaciones" pide Plaza
  como campo capturable e independiente; se confirmó con el usuario que un afiliado y sus
  estaciones SÍ pueden estar en plazas distintas. La herencia automática se elimina.

### ADR-006 — Omisión del campo `venta_directa_carmen_aristegui_cdmx`
- **Estado:** aceptada · **Fecha:** (F0-01)
- **Contexto:** la especificación BD v2 incluye en `Estacion` un BIT
  `venta_directa_carmen_aristegui_cdmx` (bandera muy específica).
- **Decisión:** se OMITE deliberadamente en el modelo y la UI.
- **Consecuencias:** desviación consciente respecto a la spec v2. Se documenta aquí para
  que no se reincorpore por error pensando que fue un olvido. Si el negocio lo requiere
  después, se reintroducirá como una bandera/atributo más general.

### ADR-007 — CRUD genérico de catálogos + registry (F0-00)
- **Estado:** aceptada · **Fecha:** 2026-06 (F0-00)
- **Contexto:** los 15 catálogos de F0 comparten la misma mecánica (lista paginada con
  filtros, alta/edición, baja lógica) y la misma pantalla "explorador". Reimplementarla
  por catálogo sería repetitivo y propenso a inconsistencias.
- **Decisión:** una base reutilizable en `app/modules/catalogos/`:
  `BaseRepository` (datos), `BaseService` (negocio, devuelve siempre `XxxRead`) y la
  factory `build_crud_router(...)` que arma los 5 endpoints estándar con `requiere_permiso`
  ya cableado. Cada catálogo (F0-01+) es un submódulo/archivo que aporta su modelo +
  schemas + (opcional) subclase de servicio. En el front, un `catalogRegistry` cumple el
  papel gemelo (cada catálogo registra label/grupo/columnas/detalle).
- **Consecuencias:** dar de alta un catálogo ≈ definir entidad + 1 llamada a la factory.
  Los puntos de extensión `_pre_create`/`_pre_update` del servicio son donde F0-03
  enchufará `field_permissions.verificar` y `audit.log_cambio_parametro` para los % de
  comisión sin re-cablear. `crud_router.py` usa anotaciones dinámicas (no PEP 563) para
  que FastAPI reconozca los modelos; mypy las ignora solo en ese archivo.

### ADR-008 — Autenticación de desarrollo: dev-only y fail-closed (F0-00)
- **Estado:** aceptada (provisional) · **Fecha:** 2026-06 (F0-00)
- **Contexto:** el SSO corporativo sigue `[[POR LLENAR]]`, pero el RBAC por área
  (`requiere_permiso`) debe poder probarse desde la Entrega 1.
- **Decisión:** `get_current_user` (en `core/security.py`) resuelve el usuario por headers
  de desarrollo `X-Dev-User`/`X-Dev-Area` (con admin por defecto en `.env`), pero **solo
  si `APP_ENV=development`**. En cualquier otro entorno sin SSO, la autenticación **falla
  cerrada** (401): nunca asume admin. Es una sola función, marcada `# TODO(SSO)`.
- **Consecuencias:** se prueban todas las áreas en local sin SSO, sin riesgo de dejar una
  puerta abierta en qa/producción. Al integrar el SSO se reemplaza únicamente esa función.

### ADR-009 — Acceso a datos síncrono (pyodbc) + engine perezoso (F0-00)
- **Estado:** aceptada · **Fecha:** 2026-06 (F0-00)
- **Contexto:** SQL Server en RDS con ODBC Driver 18; había que elegir sync vs async y
  evitar que un RDS inalcanzable impida arrancar la app en local/CI.
- **Decisión:** backend **síncrono** (pyodbc, endpoints `def` que FastAPI corre en
  threadpool), consistente en toda la capa de datos. El engine se crea de forma
  **perezosa** (no al importar): la app arranca aunque RDS no responda, y la conexión se
  prueba bajo demanda en `GET /health/db`.
- **Consecuencias:** arranque robusto sin red; `/health/db` distingue problemas de driver
  (la imagen Docker instala el Driver 18; algunos hosts solo tienen el 17) de problemas de
  red/credenciales. La cadena de conexión usa `odbc_connect=` URL-encodeado para soportar
  el guion del nombre `GRC-OIR`.

### ADR-010 — Vulnerabilidades de esbuild/Vite en desarrollo: aceptadas temporalmente
- **Estado:** aceptada · **Fecha:** (F0-00)
- **Contexto:** `npm audit` reporta 5 vulnerabilidades (3 moderate, 1 high, 1 critical)
  que se originan todas en `esbuild` y se propagan en cascada a `vite`, `vitest`,
  `@vitest/mocker` y `vite-node`. El aviso (GHSA-67mh-4wv8-2f99) afecta únicamente al
  **servidor de desarrollo** (permite que un sitio web haga peticiones al dev server y
  lea la respuesta); no afecta el build de producción.
- **Decisión:** NO aplicar `npm audit fix --force`, porque actualizaría Vite a una
  versión mayor (8.x) con cambios incompatibles que romperían el frontend recién montado.
  Se aceptan temporalmente, dado que el riesgo real es bajo (desarrollo local no expuesto
  a internet).
- **Consecuencias:** pendiente conocido. Se revisará en una tarea dedicada de
  actualización de dependencias cuando Vite/Vitest publiquen versiones que cierren el
  aviso sin ruptura. No bloquea F0-00.
- **Revisar:** ejecutar `npm audit` periódicamente; reevaluar si aparece un vector que
  afecte producción.

### ADR-011 — Timestamps: `DATETIME2` cross-dialect y `updated_at` en toda entidad (F0-01)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-01)
- **Contexto:** `sa.DateTime` compila a `DATETIME` (legacy, menor rango/precisión) en SQL
  Server, pero la spec y las buenas prácticas piden `DATETIME2`. Además, las pruebas
  corren en SQLite, que no conoce `DATETIME2`. Por otro lado, la spec lista solo
  `created_at` en Plaza/Estación, mientras `CLAUDE.md §6` exige `updated_at` en toda entidad.
- **Decisión:** un helper `datetime2()` en `core/db.py` devuelve
  `DateTime().with_variant(mssql.DATETIME2(), "mssql")`: usa `DATETIME2` en SQL Server y
  cae a `DATETIME` en SQLite (pruebas). Se agrega `updated_at` a **las tres** entidades de
  F0-01 (unifica el criterio de §6 sobre la enumeración de la spec; ver ficha f0-01, E-3).
- **Consecuencias:** columnas de auditoría con el tipo correcto en producción sin romper
  las pruebas locales; desviación consciente y uniforme respecto a la spec en `updated_at`.

### ADR-012 — Conexión y migraciones: engine desde `settings`, secretos con `$` entre comillas (F0-01)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-01)
- **Contexto:** al generar/aplicar la primera migración real surgieron dos problemas: (1)
  `migrations/env.py` pasaba la URL por `config.set_main_option`, y `configparser`
  interpretaba el `%` del `odbc_connect` URL-encodeado como sintaxis de interpolación y
  fallaba; (2) `python-dotenv` interpola `$` en los valores del `.env`, mutilando
  contraseñas con `$` (p.ej. `...$$w0rd...`) → *Login failed*.
- **Decisión:** (1) `env.py` ya NO pasa la URL por configparser: crea el engine
  directamente con `create_engine(settings.sqlalchemy_url, ...)` (online) y usa
  `settings.sqlalchemy_url` en el contexto offline. (2) Las contraseñas con caracteres
  especiales (`$`) se escriben entre **comillas simples** en el `.env` (documentado en
  `.env.example`), porque python-dotenv no interpola dentro de comillas simples.
- **Consecuencias:** `alembic upgrade`/`--autogenerate` funcionan contra RDS; regla clara
  para credenciales en `.env` local y en el gestor de secretos de qa/producción. La
  primera migración (`7300e6f940a3`) creó Plaza, Afiliado y Estación en `GRC-OIR`.

### ADR-013 — CORS configurable por entorno (F0-01)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-01)
- **Contexto:** el frontend (SPA en `http://localhost:5173`) y el backend
  (`http://localhost:8000`) viven en orígenes distintos. Sin CORS, el navegador cancela el
  preflight `OPTIONS` de los `POST`/`PUT` (405) y no se pueden crear/editar registros; los
  `GET` simples sí pasaban. En producción el frontend tendrá otro dominio.
- **Decisión:** se agrega `CORSMiddleware` de FastAPI en `app/main.py` con los orígenes
  permitidos tomados de la variable de entorno **`CORS_ORIGINS`** (coma-separada), nunca
  hardcodeados. En desarrollo, `http://localhost:5173`; en qa/producción se define el
  dominio real. Se habilitan todos los métodos y headers para cubrir el preflight y los
  headers de auth de desarrollo (`X-Dev-User` / `X-Dev-Area`); `allow_credentials=True`
  para soportar cookies/credenciales cuando se integre el SSO.
- **Consecuencias:** el frontend puede crear/editar contra el backend en local; la
  configuración de orígenes es por entorno (12-factor). Al integrar el SSO, revisar si
  conviene restringir `allow_headers`/`allow_methods` a lo estrictamente necesario.

### ADR-014 — Comparar columnas BIT con `== True/False`, no con `.is_(...)` (F0-01)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-01)
- **Contexto:** un conteo usaba `Columna.activo.is_(True)`. SQLAlchemy lo compila a
  `activo IS 1`, que en SQL Server es **sintaxis inválida** (`IS` solo compara con NULL);
  en SQLite (donde corren las pruebas) sí funciona. Resultado: 500 en RDS al desactivar
  afiliados/plazas, pero pruebas en verde — un bug que se colaba por la brecha
  SQLite↔SQL Server.
- **Decisión:** para columnas booleanas (`BIT`) se compara con `== True` / `== False`
  (SQLAlchemy → `activo = 1` / `= 0`, portable) o con la variable Python directamente
  (`col == params.activo`). Nunca `.is_(True/False)` sobre BIT (`.is_(None)` sí es válido,
  es para NULL). Se acompaña de `# noqa: E712` donde aplica.
- **Consecuencias:** desactivación funciona en RDS. Para evitar recurrencia se agregaron
  pruebas: una que compila el filtro con el dialecto de SQL Server y exige `activo = 1`
  (no `IS`), y un guard que escanea los módulos de catálogos y falla si reaparece
  `.is_(True/False)`. **Lección transversal:** validar contra SQL Server (no solo SQLite)
  las consultas con especificidades de dialecto (BIT, tipos de fecha, `TOP`/`LIMIT`, etc.).

### ADR-015 — TarifaPlaza: neta calculada+persistida, anti-solapamiento y filtro de vigencia (F0-02)
- **Estado:** aceptada · **parcialmente superada por [[ADR-097]]** (2026-09-21, elimina
  plaza/vigencia/solapamiento) · **Fecha:** 2026-07 (F0-02)
- **Contexto:** la entidad `TarifaPlaza` introduce en F0 cosas que los catálogos previos no
  tenían: un campo **calculado** (`tarifa_neta`), **montos decimales**, **vigencias** con
  regla de no-solapamiento, y un filtro derivado Vigentes/Expiradas que el CRUD genérico de
  F0-00 no contempla. Además la tabla `Usuario` aún no existe (llega en F0-04).
- **Decisión:**
  1. **`tarifa_neta` calculada en el servicio con `Decimal` y persistida** (fórmula de la
     spec `bruta * (1 - descuento/100)`, `ROUND_HALF_UP` a 2 decimales). No se acepta en los
     schemas Create/Update; se recalcula en cada edición con los valores efectivos.
  2. **Montos como `NUMERIC(14,2)` / `NUMERIC(5,2)`** (nunca float) y **serializados como
     string** en el JSON de la API para preservar precisión (E-4).
  3. **Anti-solapamiento en el repositorio** con intervalos cerrados
     (`existente.desde <= nuevo.hasta AND nuevo.desde <= existente.hasta`, bordes
     inclusivos), solo contra tarifas **activas** de la misma combinación, excluyendo la
     propia al editar. Se valida al crear, editar y **reactivar**; conflicto → 409.
  4. **`vigencia_desde`/`vigencia_hasta` ambas NOT NULL** (E-1: el negocio no maneja tarifas
     abiertas) + CHECK `vigencia_hasta >= vigencia_desde`.
  5. **`created_by` como texto (username), no FK** (E-2): no hay tabla `Usuario` hasta F0-04;
     se reevaluará migrar a FK entonces.
  6. **Filtro Vigentes/Expiradas server-side** sin tocar `crud_router.py` (E-3): en
     `tarifa.py` se retira SOLO la ruta `listar` que arma la factory y se registra una
     equivalente que acepta `?vigencia`; el `hoy` lo fija el servidor. El resto de endpoints
     de la factory quedan intactos. Mismo espíritu con que `estacion.py` añade su ruta propia.
- **Consecuencias:** primer catálogo con dinero y fechas; sienta el patrón (Decimal en
  servicio, string en el cable, comparaciones de fecha/booleanas portables a SQL Server —
  ADR-014). La personalización de la ruta de lista es local al módulo; si más catálogos
  necesitaran filtros extra de lista, convendría evaluar un punto de extensión en la factory
  en vez de repetir el retiro de ruta.

### ADR-016 — Parámetros sensibles: `LogCambioParametro` persistida y mecanismo único en `core/` (F0-03)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-03, tanda 1)
- **Contexto:** F0-03 introduce los primeros **PARÁMETROS SENSIBLES** de la spec
  (`porcentaje_comision_agencia_default`, y en tandas siguientes `dias_credito_default` y
  `porcentaje_comision_contrato`). CLAUDE.md (principio 6) exige permiso por campo + registro
  en bitácora al modificarlos. Los hooks `core/field_permissions.verificar(...)` y
  `core/audit.log_cambio_parametro(...)` existían desde F0-00 con firma estable, pero el
  segundo **solo escribía al logger** (sin persistir) y ninguno tenía consumidores. La
  entidad/pantalla `LogCambioParametro` pertenece a F5, pero la tabla y el registro se
  necesitan YA (F0-03 es donde primero se usan).
- **Decisión:**
  1. **Crear la tabla `log_cambio_parametro` en la migración de F0-03** (no esperar a F5) y
     definir su modelo SQLAlchemy en `core/audit.py` (junto al hook), para que quede en
     `Base.metadata` al importar el hook. Valores anterior/nuevo como **texto** (los campos
     sensibles son heterogéneos: `Decimal`, `Integer`, ...).
  2. **`log_cambio_parametro` pasa a persistir**: se le agrega `db: Session` (firma sin
     consumidores previos → cambio seguro) y hace `db.add(...)` en la **misma sesión** del
     servicio; el `commit` del repositorio lo escribe **atómicamente** junto con el cambio
     de la entidad. Conserva el `logger.info`.
  3. **Un único orquestador** `audit.registrar_cambio_sensible(...)` encapsula la política:
     `field_permissions.verificar` → exigir `motivo` (solo en edición) → `log_cambio_parametro`.
     Los servicios (Agencia, luego Anunciante/Contrato) lo llaman desde `_pre_create`
     (alta, `anterior=None`, sin exigir motivo — decisión E-3) y `_pre_update` (solo si el
     valor **cambia**). `motivo_cambio` es un campo **transitorio** del schema Update: el
     servicio lo consume (`payload.pop`) y nunca llega a la BD.
  4. **Permiso por campo hoy = solo `admin`** (decisión confirmada de la ficha); cuando F5
     administre `PermisoCampo` se cambia solo el cuerpo de `field_permissions.verificar`.
- **Consecuencias:** la auditoría de sensibles opera end-to-end desde F0-03 sin re-trabajo
  en F5 (solo faltará la pantalla de consulta). El mecanismo vive una sola vez en `core/`;
  cada entidad sensible solo declara su campo y llama al orquestador. La atomicidad garantiza
  que no haya cambios sin su traza (ni trazas de cambios revertidos). En el frontend, estos
  campos llevan el tag «Audit log» y piden "Motivo del cambio".
- **Actualización (2026-07, F1):** `audit.registrar_cambio_sensible(...)` llama
  internamente a `field_permissions.verificar(...)`, que sigue **hardcodeado a "solo
  Admin"** (punto 4 arriba, placeholder de F0 pendiente de `PermisoCampo` real en F5).
  El canal de comisiones de F1 (ADR-029, `PATCH /ordenes/clientes/{id}/comisiones`) es
  Dirección/Admin — Ventas también pasa por `_pre_create` al dar de alta la OC (alta
  libre, sin motivo). Usar el orquestador genérico ahí habría bloqueado a AMBAS áreas
  con un 403 falso (el placeholder no conoce "Dirección"). **Corrección:** los 2 puntos
  de F1 que tocan comisión (`create()` y `actualizar_comisiones()` en
  `orden_cliente.py`) llaman **directo** a `audit.log_cambio_parametro(...)` (la
  función de más bajo nivel, sin chequeo de permiso), porque cada uno YA implementa su
  propia autorización correcta por área antes de llegar ahí. **Lección para módulos
  futuros:** el orquestador `registrar_cambio_sensible` solo es seguro de reusar
  mientras el placeholder de `field_permissions` siga siendo "Admin-only" — cualquier
  campo sensible cuya autorización real involucre un área distinta de Admin debe
  auditar con `log_cambio_parametro` directo (con su propio chequeo de área en el
  servicio) hasta que F5 implemente `PermisoCampo` de verdad, momento en el que
  `field_permissions.verificar` pasa a resolver el permiso real y el orquestador vuelve
  a ser seguro para todos los casos.

### ADR-017 — Collation de la BD `GRC-OIR` (RDS) confirmada case-insensitive (F0-03)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-03, tanda 1)
- **Contexto:** la unicidad de `nombre_agencia` debía ser insensible a mayúsculas/minúsculas.
  Faltaba confirmar el comportamiento del índice único frente a la collation real de RDS
  (decisión E-6).
- **Decisión / hallazgo:** `SELECT DATABASEPROPERTYEX('GRC-OIR','Collation')` en RDS devuelve
  **`SQL_Latin1_General_CP1_CI_AS`** (Case-Insensitive, Accent-Sensitive). Por tanto el índice
  único `ix_agencia_nombre_agencia` ya trata "ACME"/"acme" como duplicado a nivel de motor. El
  servicio, además, verifica con `func.lower(...)` (portable a SQL Server y SQLite) para dar un
  **409 `conflicto`** claro antes del `INSERT`, en lugar de un `IntegrityError` crudo.
- **Consecuencias:** las verificaciones de unicidad textual son CI de forma consistente
  (motor + servicio) sin `COLLATE` explícito. Es **accent-sensitive**: "media"≠"médiá"
  (aceptable para nombres propios; revisar si el negocio pidiera lo contrario).

### ADR-018 — El handler de `RequestValidationError` serializa con `jsonable_encoder` (F0-03)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-03, tanda 1 — bug encontrado en pruebas)
- **Contexto:** un `PUT`/`POST` con un dato mal formado que dispara un **validador propio**
  (`@field_validator`/`@model_validator` que hace `raise ValueError(...)`, p.ej. RFC de
  Agencia/Afiliado o la vigencia de TarifaPlaza) devolvía **500** en vez de 422. Causa: el
  handler central de `errors.py` metía `exc.errors()` directamente en el `JSONResponse`, y
  para esos errores Pydantic v2 incluye en `ctx` el **objeto `ValueError` original**, que
  `json.dumps` no puede serializar (`TypeError: Object of type ValueError is not JSON
  serializable`). Las validaciones de tipo/longitud/rango sí serializaban (por eso no se
  había detectado). Es un defecto del **handler central**, no de los validadores (que
  lanzan `ValueError` correctamente).
- **Decisión:** pasar `exc.errors()` por **`fastapi.encoders.jsonable_encoder`** antes de
  armar el sobre (igual que el handler por defecto de FastAPI). El mensaje humano del
  validador se conserva en el campo `msg` de cada error; el `ctx` no serializable se
  reduce a algo seguro.
- **Consecuencias:** cualquier validador de dominio que lance `ValueError` produce ahora un
  **422 `validacion`** legible con el sobre uniforme, en todos los módulos (Agencia,
  Afiliado, TarifaPlaza y futuros). Regresión cubierta con pruebas HTTP en
  `test_f0_03_agencia.py` (POST y PUT con RFC inválido → 422, no 500).

### ADR-019 — Máquina de estados de Contrato con endpoint dedicado (F0-03)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-03, tanda 3)
- **Contexto:** `Contrato.estado_contrato` (vigente/suspendido/finalizado/cancelado) es un
  estado de negocio con transiciones restringidas, distinto de `activo` (baja lógica).
  Meterlo en el `PUT` genérico permitiría saltos arbitrarios de estado.
- **Decisión:** mapa de transiciones explícito en el servicio (`TRANSICIONES`):
  `vigente→{suspendido,finalizado,cancelado}`, `suspendido→{vigente,cancelado}`,
  `finalizado→{cancelado}`, `cancelado→∅`. Se cambia SOLO por
  `POST /catalogos/contratos/{id}/estado-contrato`; transición no permitida →
  `StateTransitionError` (409 `transicion_invalida`); mismo estado = idempotente.
  `estado_contrato` NO se acepta en Create/Update (se crea en `vigente`). `activo` y
  `estado_contrato` son dimensiones **independientes** (spec §6).
- **Consecuencias:** primer catálogo con máquina de estados; sienta el patrón para las
  entidades con estado de F1+ (OrdenCliente, FacturaCliente, etc.). Las transiciones de
  estado NO se registran en `LogCambioParametro` (esa bitácora es para parámetros
  sensibles; la auditoría general de operaciones es un tema aparte, posterior).

### ADR-020 — Adjuntos de contrato: puerto de almacenamiento con subida S3 diferida (F0-03)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-03, tanda 3)
- **Contexto:** los contratos guardan PDF en S3 bajo `contratos/<numero_contrato>/`, pero no
  hay bucket ni credenciales todavía, y CLAUDE.md prohíbe inventarlas. La spec define
  `archivo_contrato_path` (singular); un contrato tiene N archivos.
- **Decisión:** (1) `archivo_contrato_path` guarda el **prefijo/carpeta** del contrato en S3
  (no un archivo), calculado por el servicio; la lista de PDFs se obtendrá listando ese
  prefijo. (2) **Puerto anti-corrupción** `integrations/almacenamiento/port.py`
  (`prefijo_contrato`/`listar`/`subir`) con **adaptador local** (`adapter_local.py`) que
  resuelve el prefijo pero NO sube (subida **diferida**: `subir()` lanza un error de dominio
  claro). El servicio depende solo del puerto (inyectado). (3) Config `S3_BUCKET_CONTRATOS`
  / `AWS_REGION` en `.env.example` sin valores; credenciales por el proveedor de AWS del
  entorno (Secrets Manager en qa/producción), nunca versionadas. **Sin tabla
  `ContratoDocumento`** por ahora (basta el prefijo; se reevalúa si se requiere metadata por
  archivo — decisión E-2).
- **Consecuencias:** el dominio queda listo para S3 sin acoplarse a él; activar la subida
  real será añadir un `AlmacenamientoS3` que implemente el puerto y cambiar la inyección,
  sin tocar la capa de negocio. La integración real de S3 se hará como tarea aparte tras F0-03.
- **Actualización (2026-07-23):** **IMPLEMENTADA** en **ADR-027** — se añadió el adaptador S3
  real, la selección local/S3 por `STORAGE_BACKEND` y los endpoints de adjuntos. La subida
  ya NO está diferida.

### ADR-021 — Lectura acotada del historial de auditoría por entidad en F0-03
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-03, tanda 4)
- **Contexto:** el panel de detalle de la pantalla aprobada muestra un "Historial de
  cambios" del registro (fecha, usuario, campo, valor anterior→nuevo, motivo). Esos datos
  ya se persisten en `LogCambioParametro` desde F0-03 (ADR-016), pero la **pantalla de
  administración completa** de auditoría (todos los cambios, filtros globales) es de F5. Se
  necesitaba una lectura mínima sin adelantar F5.
- **Decisión:** exponer un endpoint **de solo lectura acotado a una entidad**:
  `GET /catalogos/<recurso>/{id}/historial`, que lee `LogCambioParametro` filtrado por
  (`entidad`, `entidad_id`) ordenado por `fecha_cambio` desc. La lógica vive una sola vez en
  `core/audit.listar_historial(...)` + `BaseService.historial(...)` (reutilizable por todos
  los catálogos); cada módulo que lo necesite añade la ruta (Agencia en la tanda 4). Se
  protege con `catalogos:leer` (mismo permiso de lectura del catálogo). NO expone escritura
  ni consulta global: eso sigue siendo F5.
- **Consecuencias:** el panel puede mostrar el historial desde F0-03 sin construir la
  pantalla de F5; cuando llegue F5, su pantalla de administración consulta la misma tabla y
  este endpoint por-entidad se conserva como atajo del detalle. Nota de rendimiento: la
  consulta usa el índice `ix_log_cambio_parametro_entidad (entidad, entidad_id)`.

### ADR-022 — Alcance de catálogos de facturación/finanzas: omisiones y diferimientos (F0-04)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-04) · decisiones confirmadas por el equipo.
- **Contexto:** la spec BD v2 lista 7 entidades para el grupo facturación/finanzas
  (EmpresaFacturadora, Vendedor, Categoria, MetodoPago, CuentaContable, LayoutFactura,
  Usuario). El equipo ajustó el alcance de F0-04.
- **Decisión:**
  1. **F0-04 implementa 4:** `EmpresaFacturadora`, `Vendedor` (con % sensible auditado),
     `Categoria`, y el **modelo** de `Usuario` (tabla + seed; su pantalla es F5).
  2. **`MetodoPago` y `CuentaContable`: diferidos a F0-05.** No se crean tabla ni pantalla
     propias aquí; se gestionarán dentro de `ConstantesSistema` (pantalla "Constantes del
     sistema", menú "Configuración").
  3. **`LayoutFactura`: omitido por ahora** (ni entidad, ni pantalla). Es una **desviación
     consciente** respecto a la spec v2; si el negocio lo requiere, se reintroduce como
     tarea aparte.
- **Consecuencias:** F0-04 queda enfocado; F2 (Facturación) tendrá que contemplar la
  reintroducción de `LayoutFactura` si se necesita el layout del timbrador por empresa. Los
  catálogos SAT/timbrador y método de pago/cuenta contable se consolidan en F0-05. Se
  registra aquí para que la omisión no se lea como olvido.

### ADR-023 — Modelo `Usuario` base + seed mínimo para RBAC (F0-04)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-04)
- **Contexto:** el RBAC (`core/security.py`) resuelve el usuario por headers de desarrollo
  (`X-Dev-User`/`X-Dev-Area`, ADR-008) sin tabla. F0-04 crea el **modelo** `Usuario` de la
  spec para que F5 construya su pantalla y cablee `get_current_user` contra la tabla.
- **Decisión:** tabla `usuario` con los **7 campos exactos** de la spec (sin `updated_at`;
  el resto de catálogos sí lo llevan por ADR-011). `area` = VARCHAR + CHECK `ck_usuario_area`
  con los mismos valores que `core.security.Area` (fuente única). `email` único. Se siembra
  **un** admin alineado al dev: `nombre_usuario='dev.admin'`, `email='dev.admin@grcoir.com'`,
  `area='admin'` (id determinista), de modo que en F5 el header `X-Dev-User=dev.admin` empate
  con un registro real. La **pantalla** de administración de usuarios es de F5.
- **Consecuencias:** el modelo vive en `app/modules/usuarios/models.py` (módulo espejo,
  model-only, sin router/servicio). No hay endpoints de Usuario en F0-04. El seed evita el
  desajuste header↔tabla cuando F5 conecte el RBAC a la BD.

### ADR-024 — CuentaContable como tabla propia; MetodoPago como constante SAT (F0-05)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-05) · decisión confirmada por el equipo.
- **Contexto:** F0-05 consolida los catálogos SAT/timbrador en `ConstantesSistema` (entidad
  HOMOGÉNEA: grupo/clave/descripcion/valor). Dos catálogos diferidos de F0-04 (ADR-022) debían
  ubicarse aquí: `MetodoPago` y `CuentaContable`. El primero encaja como constante SAT simple;
  el segundo tiene estructura propia (`codigo_cuenta`, `nombre_cuenta`, `tipo_cuenta` ENUM).
- **Decisión:**
  1. **`MetodoPago` = grupo de `ConstantesSistema`** (valores `PUE`/`PPD`): es homogéneo con el
     resto de constantes SAT, no amerita tabla propia.
  2. **`CuentaContable` = tabla propia** (Opción 2 del plan), NO un registro dentro de la
     genérica. Motivos: (a) fidelidad a la spec v2 (regla de oro #3), que la lista como entidad
     con campos propios; (b) su ENUM `tipo_cuenta` se implementa como VARCHAR + CHECK nombrado
     (`ck_cuenta_contable_tipo`, 5 valores), imposible sobre el `valor` genérico compartido por
     9 grupos; (c) integridad futura: una tabla real con PK permite que F3/F4 la referencien por
     FK; (d) costo bajo: es otro catálogo sobre la base de F0-00 (como `Categoria`).
  3. **Unicidad de `ConstantesSistema` = `(grupo, clave)`** compuesta y case-insensitive (la
     misma clave puede repetirse entre grupos, no dentro de uno); `CuentaContable.codigo_cuenta`
     único CI. Ambas verificadas en el servicio con `func.lower(...)` (ADR-017).
- **Consecuencias:** los catálogos SAT quedan bajo una sola entidad flexible y CuentaContable
  conserva su semántica y validación fuertes. `MetodoPago`/`CuentaContable` dejan de estar
  "diferidos". Pendiente menor (F-6): confirmar con contabilidad si CuentaContable requiere
  campos extra (naturaleza, agrupador); de ser así se amplía sin romper lo existente.

### ADR-025 — Carga masiva CSV: dry-run→confirmar, stateless, import parcial atómico (F0-05)
- **Estado:** aceptada · **Fecha:** 2026-07 (F0-05, tanda 2) · primera importación de archivos
  del proyecto.
- **Contexto:** el Admin debe poder cargar los catálogos SAT en lote desde un CSV oficial,
  además de la captura manual. Es la primera vez que el proyecto recibe archivos; había que
  definir el mecanismo sin comprometer seguridad ni claridad del resultado.
- **Decisión:**
  1. **Endpoint** `POST /catalogos/constantes/importar` (`multipart/form-data`, `catalogos:crear`
     → solo admin). `archivo` (.csv) + `commit` (bool) + `modo_duplicados`.
  2. **Flujo dry-run → confirmar, STATELESS:** `commit=false` devuelve el reporte de qué se haría
     sin escribir; el cliente re-sube el MISMO archivo con `commit=true` para aplicar (se
     revalida). No se persiste el archivo en el servidor (sin temporales, sin PII residual).
  3. **Validación en dos niveles:** estructural (columnas/vacío/UTF-8 → 400; tamaño/filas →
     413) que aborta todo; y por fila (enum de grupo, obligatorios, longitudes, `activo`), que
     NO aborta: **import parcial** (válidas entran, inválidas se reportan con motivo).
  4. **Duplicados:** `actualizar` (upsert, default; idempotente al re-cargar la lista oficial),
     `omitir` o `rechazar`; duplicado **dentro del archivo** → 2ª fila rechazada. Clasificación
     sin N+1 precargando el índice `(grupo, clave)` en memoria (`mapa_por_grupo_clave`).
  5. **Atomicidad:** el subconjunto válido se aplica en UNA transacción (rollback total si falla
     a nivel BD). El reporte es idéntico en dry-run y commit (previsualización fiel).
  6. **Límites/seguridad:** 2 MB / 5 000 filas (configurables en `config.py`); solo `.csv`;
     procesado en memoria con `csv`/`io` de la stdlib (sin pandas). Única dependencia nueva:
     `python-multipart` (requerida por FastAPI para `UploadFile`/`Form`).
  7. **Helper reutilizable** `importacion_csv.py`: aísla lo mecánico y agnóstico al dominio
     (lectura con tope, decodificación/BOM, sniff de delimitador, validación estructural, tipos
     del reporte). La validación por fila y la política de duplicados viven en el servicio del
     catálogo. Así CuentaContable u otros catálogos podrán tener carga CSV reusando el helper.
- **Consecuencias:** patrón de importación de archivos establecido para todo el sistema (NOI,
  estados de cuenta, XML de proveedor en fases posteriores podrán inspirarse en él, aunque esos
  van por la capa de integración). La neutralización de CSV-injection (`= + - @`) corresponde a
  la EXPORTACIÓN a Excel (F2/reportes), no a esta importación (que solo almacena texto). Por
  ahora solo `ConstantesSistema` expone `/importar`; CuentaContable queda listo para sumarlo.

### ADR-026 — Dashboard como Home real + navegación global entre fases (solo frontend)
- **Estado:** aceptada · **Fecha:** 2026-07-20
- **Contexto:** hasta ahora la única ruta (`/`) era el explorador de Catálogos, que hacía
  de "home" de facto. El sistema tendrá 6 fases (F0–F5) y hacía falta un Home verdadero y
  una forma de navegar entre fases, reutilizable por las pantallas futuras. Cambio
  transversal, solo de presentación (no toca API ni BD).
- **Decisión:**
  1. **Rutas:** `/` → `DashboardPage` (Home, malla de 6 fases); `/catalogos` →
     `CatalogosExplorerPage` (lo que antes vivía en `/`). El router queda declarado para
     sumar cada fase futura con su propia ruta.
  2. **Fuente única `phaseRegistry`** (`src/shared/phases/phaseRegistry.ts`): un arreglo con
     las 6 fases (código, nombre, descripción, acento de color, ilustración WebP+PNG, ruta y
     `enabled`). **Tanto el Dashboard como el drawer se generan iterando este arreglo.**
     Activar una fase futura = poner `enabled: true` + su `route`, y montar la ruta. No se
     tocan el Dashboard ni el menú.
  3. **Navegación global reutilizable** (`AppNavDrawer`): drawer deslizante montado desde
     `AppHeader`, por lo que **toda pantalla que use el header hereda la hamburguesa + el
     menú** sin re-trabajo. Cierra con overlay, Escape y botón de cerrar.
  4. **Estado "Próximamente":** las fases no construidas se muestran atenuadas, en escala de
     grises y no clicables, con badge gris — consistente entre tarjeta y menú.
  5. **Color por fase** reutilizando la paleta ya existente en `theme.css` (F0 morado · F1
     teal · F2 azul · F3 ámbar · F4 gris · F5 rojo) vía clases `.pc-accent-*`; se añadieron
     solo los tonos sólidos de acento que faltaban (azul/ámbar/gris/rojo).
  6. **Imágenes:** 6 ilustraciones 3D optimizadas de PNG (~1–1.3 MB) a **WebP calidad 82**
     (5–6 KB) con **PNG fallback** (~55–67 KB) vía `<picture>`; recortadas al contenido y
     cuadradas a 256px. Total 6.7 MB → 32.6 KB WebP. Viven en
     `src/modules/dashboard/assets/` (importadas → Vite las hashea).
- **Consecuencias:** existe un Home real y un patrón de navegación entre fases listo para
  reusar; cada fase nueva se "enciende" en un solo lugar. Animaciones sutiles (fade-in
  escalonado, hover con elevación y zoom) con respeto a `prefers-reduced-motion`. Ficha del
  módulo en `docs/modulos/transversal/dashboard-navegacion.md`.

### ADR-027 — Integración REAL de S3 para adjuntos de contrato (implementa ADR-020)
- **Estado:** aceptada · **Fecha:** 2026-07-23 · **implementa/cierra ADR-020**.
- **Contexto:** ADR-020 dejó el puerto de almacenamiento anti-corrupción con la subida
  DIFERIDA (adaptador local placeholder). Ya hay bucket privado (`s3-grc-oir-dev`, `us-west-2`)
  y un usuario IAM con permisos mínimos, validado por el equipo. Toca implementar la subida/
  descarga real de PDF de contrato sin cambiar cómo el dominio usa el puerto.
- **Decisión:**
  1. **Se reutiliza el puerto** `AlmacenamientoPort`, extendido con `obtener(clave)` y
     `borrar(clave)`, y `listar` ahora devuelve `DocumentoAlmacenado` (nombre, clave, tamaño,
     fecha). El servicio de Contrato sigue dependiendo SOLO del puerto (inyección).
  2. **Dos adaptadores que cumplen el MISMO puerto:** `AlmacenamientoLocal` (ahora
     **filesystem real**, default para dev/pruebas) y `AlmacenamientoS3` (boto3 sobre el
     bucket privado). La **selección es por configuración** (`STORAGE_BACKEND=local|s3`);
     `get_almacenamiento()` es el único punto de decisión y **falla ruidosa** si se pide `s3`
     sin `S3_BUCKET_CONTRATOS`/`AWS_REGION` (no cae en silencio al local). Cero lógica
     duplicada: saneo de nombre, validación PDF/tamaño y prefijo son compartidos
     (`integrations/almacenamiento/documentos.py`).
  3. **Credenciales:** `config.py` declara `aws_access_key_id`/`aws_secret_access_key`
     (opcionales, vacías por defecto); pydantic-settings las lee del `.env` y el adaptador
     las pasa **explícitamente** a boto3. Si están vacías (qa/producción), boto3 usa su
     **cadena por defecto**: rol de instancia / AWS Secrets Manager. Siguen viniendo solo del
     entorno/`.env`, **nunca hardcodeadas**. En `.env.example` van como `[[POR LLENAR]]`.
     *(Corrige la decisión inicial F-1: se intentó dejarlas SOLO a la cadena por defecto de
     boto3, pero pydantic-settings **no exporta a `os.environ`**, así que el `.env` no
     alimentaba a boto3 y daba `NoCredentialsError`. Pasarlas explícitas resuelve el canal
     pydantic-settings↔boto3 y funciona igual en local y Docker, depurando comillas.)*
  4. **Servicio seguro de PDFs:** el bucket es privado; los PDF se sirven SIEMPRE por el
     backend (que valida RBAC), nunca por URL pública ni presigned. El cliente jamás envía
     una clave S3 cruda: manda solo el `nombre`, y el backend compone la clave desde el
     prefijo del propio contrato → acota el acceso y bloquea *path traversal*.
  5. **Endpoints** (bajo `/catalogos/contratos/{id}/adjuntos`): listar (GET) y descargar
     (GET `/{nombre}`) = `catalogos:leer`; subir (POST, multipart) y borrar (DELETE) =
     `catalogos:editar`. Validación: solo PDF (extensión + *magic bytes* `%PDF-`), tamaño
     máx. configurable (`S3_MAX_PDF_BYTES`, default 10 MB) → 413; errores de S3 → 502
     (`AlmacenamientoError`) con mensaje legible, sin filtrar detalle interno.
  6. **Nombre repetido SOBRESCRIBE** (put idempotente), con aviso en la UI (decisión F-3);
     si el negocio lo requiere, se puede cambiar a rechazar duplicados.
- **Consecuencias:** activar S3 es cambiar una variable de entorno; el dominio no cambió.
  `boto3` queda como dependencia formal en `pyproject.toml`. Sigue **sin tabla
  `ContratoDocumento`** (basta el prefijo). **Limitación conocida:** renombrar
  `numero_contrato` recalcula el prefijo pero NO mueve los objetos ya subidos en S3 (fuera
  de alcance; se reevaluará si el negocio lo requiere). Pruebas sin credenciales: adaptador
  local (filesystem) para servicio/router y un **cliente boto3 falso en memoria** para el
  adaptador S3.

### ADR-028 — SQLite local para desarrollo de F1, nunca AWS RDS (F1, tanda 1)
- **Estado:** aceptada · **Fecha:** 2026-07 (F1, tanda 1)
- **Contexto:** F1 (Órdenes) es el primer módulo desarrollado con acceso directo a un
  agente de código en este entorno. El equipo decidió que ningún desarrollo de F1
  tocara la instancia RDS compartida (`devapps.../GRC-OIR`) mientras se itera rápido
  con datos sintéticos — el riesgo de un `alembic upgrade`/seed accidental contra la
  base compartida no se considera aceptable para este flujo de trabajo.
- **Decisión:** `Settings.database_url` (vacío por defecto) permite anular por completo
  la construcción de la URL `mssql+pyodbc` de siempre: si viene seteada (p.ej.
  `sqlite:///./dev_ordenes.db`), `settings.sqlalchemy_url` la usa tal cual y el engine
  perezoso de `core/db.py` la reconoce (`check_same_thread=False`, sin `pool_pre_ping`).
  `backend/scripts/seed_dev.py` (idempotente, `Session.merge()` + UUIDs deterministas
  `uuid5`) **aborta explícitamente** si `DATABASE_URL` no apunta a SQLite, para que un
  olvido de variable de entorno no siembre contra RDS por accidente. La base SQLite es
  **desechable por diseño**: se recrea con `alembic upgrade head` + `seed_dev.py`.
  Los MODELOS (`Base.metadata`) son los mismos en ambos motores — el switch solo cambia
  qué motor los materializa.
- **Consecuencias:** iteración local rápida y sin red, con datos deterministas y
  reproducibles; ningún comando de este flujo (migraciones, seed, servidor de
  desarrollo, pruebas E2E manuales) toca RDS mientras `DATABASE_URL` no se setee a
  ella explícitamente. RDS sigue siendo la única base de qa/producción — este switch es
  exclusivamente para desarrollo/pruebas locales de F1 (y módulos futuros que lo
  necesiten). Guardarraíl transversal para cualquier agente/persona que opere este
  repo: **nunca ejecutar un comando de BD sin verificar primero que `DATABASE_URL`
  apunta a SQLite.**

### ADR-029 — Comisiones snapshot en OrdenCliente: extensión aditiva, alta libre + canal dedicado de edición (F1)
- **Estado:** aceptada · **Fecha:** 2026-07 (F1)
- **Contexto:** la spec BD v2 no modela un "% de comisión efectivo" por orden — solo los
  defaults de catálogo (`Vendedor.porcentaje_comision_default`,
  `Agencia.porcentaje_comision_agencia_default`). La propuesta comercial, sin embargo,
  es explícita: *"el porcentaje de comisión de un vendedor puede editarse solo por
  Dirección, aunque Ventas tenga captura sobre el resto de la orden"* — lo que exige un
  valor propio por OC que no cambie si el catálogo cambia después, y una autorización
  distinta a la del resto de campos de la orden.
- **Decisión:** 3 columnas aditivas en `OrdenCliente`
  (`porcentaje_comision_vendedor_principal_snap`/`_vendedor_secundario_snap`/
  `_agencia_snap`), PARÁMETRO SENSIBLE (auditadas en `LogCambioParametro`). Se capturan
  **libres al vender** (Ventas, sin motivo — es un alta, no una edición) y, una vez
  creada la OC, **solo se editan** por el canal dedicado
  `PATCH /ordenes/clientes/{id}/comisiones` (Dirección/Admin, `motivo_cambio` siempre
  requerido), **sin importar si la OC está congelada o no** — más simple y más fiel a
  la cita de la propuesta que una regla condicionada al estado. Al cerrar la orden
  (`cerrar()`), cualquier % que siga `null` se rellena con el default vigente del
  catálogo (Vendedor/Agencia) **sin auditar** (es completar un vacío, no una edición).
- **Consecuencias:** el valor de comisión de una OC queda inmune a cambios posteriores
  del catálogo; la autorización del canal de comisiones vive en el servicio
  (`Area.DIRECCION`/`Area.ADMIN`), separada del permiso de router (`ordenes:leer`) que
  solo decide quién puede *llegar* al endpoint — ver nota de permisos en
  `docs/API-CONTRACT.md`. Ver también la excepción de auditoría de este canal en la
  actualización de 2026-07 de ADR-016.
- **Actualización (2026-08, F1):** el equipo pidió que, en la pantalla de edición de OC
  (`OrdenClienteForm.tsx`), una orden congelada sea de solo lectura SIN excepción — los 3
  campos de % de comisión dejan de mostrarse habilitados ahí (antes `canEditComisiones`
  era siempre `true`, delegando la autorización real al backend). El canal
  `PATCH /clientes/{id}/comisiones` **sigue existiendo tal cual en el backend** — la
  decisión original de este ADR (editable "sin importar si la OC está congelada o no") no
  cambió a nivel de API, solo se retiró la manera de llegar a él desde este formulario.

### ADR-030 — Granularidad por día (`OrdenEstacionDia`) y tres capas de captura asignado/programado/verificado (F1)
- **Estado:** aceptada · **Fecha:** 2026-07 (F1)
- **Contexto:** la spec BD v2 modela `fecha_transmision`/`hora_inicio`/`hora_fin`/
  `spots_solicitados`/`spots_asignados`/`spots_faltantes` como columnas PLANAS de
  `OrdenEstacion` (una fila = un día), pero la propia spec autoriza la alternativa:
  *"Si la orden cubre un rango de fechas, se puede crear una OrdenEstacion por fecha o
  AGRUPAR POR RANGO."* El prototipo aprobado, además, distingue tres momentos de
  captura por día (lo asignado al inicio, lo programado que confirma el afiliado, lo
  verificado que realmente se transmitió) que la spec no separa explícitamente.
- **Decisión:**
  1. **Agrupar por rango**: esos 6 campos se mueven a la tabla hija `OrdenEstacionDia`
     (una fila por día de la OE), tal como la spec autoriza.
  2. **Tres capas de captura por día**: `OrdenEstacionDia.spots_asignados` (spec, NOT
     NULL, 2.1) → `OrdenEstacionDia.spots_programados` (NUEVO, nullable, 2.2: `NULL` =
     el afiliado no lo ha confirmado todavía; al confirmarse se llena con el valor
     EFECTIVO de ese día, no con un delta) → `Verificacion.spots_verificados` (spec,
     2.3, **siempre** una fila por día, tenga o no diferencia). "Programado efectivo" =
     `spots_programados ?? spots_asignados`.
  3. **`spots_faltantes` deja de persistirse**: pasa a ser un agregado calculado por el
     servicio al leer (`SUM(spots_solicitados) − SUM(spots_asignados)` de los días de
     la OE), igual que `importe_estacion` y los importes/IVA/totales que dependen de él.
  4. **Campos de lote fuera de `OrdenEstacionDia`**: `testigos_url`/
     `testigos_ubicacion_alterna`/`notas_transmision`/`reporte_programados_ref`/
     `reporte_reales_ref` (tampoco en la spec) se capturan UNA VEZ por lote al avanzar
     2.1→2.2 o 2.2→2.3 (no por día) — viven en `OrdenEstacion`, coherente con cómo ya
     los captura el prototipo de frontend.
  5. **`Verificacion` se ancla a `orden_estacion_dia_id`**, no a `orden_estacion_id`
     (la spec la ancla a la OE; se ancla al día porque la propia spec autoriza esa
     granularidad) — es una tabla REAL persistida, revierte una decisión previa del
     frontend-only (E.1, tomada sin acceso a la spec) que la modelaba como vista
     derivada.
- **Consecuencias:** el ciclo 2.1→2.2→2.3 queda modelado exactamente como el prototipo
  aprobado lo captura, sin perder fidelidad a la spec (que autoriza el agrupamiento).
  `OrdenEstacion.estatus` es un ciclo de vida PROPIO e independiente del de
  `OrdenCliente`: cada OE cierra por su cuenta cuando sus días quedan reconciliados;
  `OrdenCliente.estatus_orden = orden_cerrada` es una transición aparte, gatillada
  cuando TODAS las OE de la OC ya están `cerrada` (se valida en el servicio).

### ADR-031 — Incidencia: modelo híbrido automático/manual (F1)
- **Estado:** aceptada · **Fecha:** 2026-07 (F1)
- **Contexto:** la spec define 5 tipos de `Incidencia` (`faltante`, `excedente`,
  `cambio_horario`, `cambio_fecha`, `spot_no_emitido`) y un flujo de `resolucion`
  completo. La generación automática al capturar una `Verificacion` (comparar
  verificado vs. programado efectivo) solo puede inferir matemáticamente
  `faltante`/`excedente` (una diferencia de spots); los otros 3 tipos requieren
  contexto que nadie captura todavía en el flujo automático (un cambio de horario o de
  fecha, o un spot que simplemente no salió al aire pese a coincidir el conteo).
- **Decisión:** modelo híbrido. La tabla `incidencia` implementa los 11 campos de la
  spec completos, incluida `resolucion` (default `pendiente`), pero:
  1. **Generación automática** (`avanzar_reales`, un evento por día con diferencia):
     solo produce `faltante`/`excedente`, calculando `diferencia_spots =
     spots_verificados − spots_programados_efectivo` y `monto_ajuste = diferencia_spots
     × precio_spot` de la OE. Se crea una `Verificacion` por CADA día de la OE (spec),
     pero solo se genera `Incidencia` en los días con diferencia distinta de cero.
  2. **Alta manual de los otros 3 tipos y edición de `resolucion`: diferida** — el
     frontend no tiene pantalla que las consuma hoy; se retoma cuando exista ese
     consumidor (ver "Diferido, sin consumidor hoy" en la ficha del módulo).
- **Consecuencias:** el modelo queda completo respecto a la spec desde ahora (sin
  migración futura para agregar campos), pero el ALCANCE funcional de esta tanda cubre
  solo la porción automática, la que el flujo operativo de F1 necesita hoy.

### ADR-032 — Infra CRUD genérica reubicada a `app/shared/` (F1)
- **Estado:** aceptada · **Fecha:** 2026-07 (F1, tanda 1)
- **Contexto:** `BaseRepository`/`BaseService`/`build_crud_router`/los schemas
  compartidos y el enum `DuracionSpot` vivían en `app/modules/catalogos/` (ADR-007),
  pensados en su momento solo para F0. F1 (`OrdenCliente`/`OrdenEstacion`) necesita la
  misma infraestructura genérica (paginación, filtros, `historial()` sobre
  `LogCambioParametro`) y el mismo enum de duración de spot que ya define F0.
- **Decisión:** mover `BaseRepository`/`BaseService`/`build_crud_router`/schemas
  compartidos y `DuracionSpot` de `app/modules/catalogos/` a `app/shared/` — un solo
  lugar neutral que cualquier módulo de negocio puede importar, sin que F1 (ni módulos
  futuros) tengan que depender de `catalogos/` para infraestructura genérica.
  `catalogos/__init__.py` y los módulos que ya la usaban se actualizan a importar desde
  la nueva ubicación; el comportamiento no cambia, solo la ubicación.
- **Consecuencias:** `app/shared/` queda establecido como el lugar de lo verdaderamente
  transversal entre módulos de negocio (regla de CLAUDE.md: "no crear dependencias
  directas entre módulos; lo compartido va a `app/shared/`"), evitando que F1 (o F2+)
  importen de `catalogos/` por conveniencia. F0 no tuvo que reescribir su lógica, solo
  el import.

### ADR-033 — Checklist de Vo.Bo. como tabla hija, no JSON (F1)
- **Estado:** aceptada · **Fecha:** 2026-07 (F1)
- **Contexto:** el prototipo de frontend modela el checklist de revisión previo al
  Vo.Bo. (10 ítems fijos, PO §2) como un objeto JSON embebido en la OC
  (`revision_checklist: Record<string, boolean>`). La spec no define esta entidad (es
  una extensión aditiva aprobada), y había que decidir cómo persistirla en el backend
  real: JSON embebido (más simple, replica el frontend) vs. tabla hija relacional.
- **Decisión:** tabla hija `orden_cliente_vobo_item` (`OrdenClienteVoBoItem`), NO JSON:
  una fila por ítem fijo (`ITEMS_VOBO`, 10 valores) por cada OC, con
  `completado`/`usuario_id`/`fecha_completado` propios por ítem. Se siembran las 10
  filas al crear la OC (`_pre_create`/override de `create()`); cada ítem se marca
  individualmente vía `PATCH /ordenes/clientes/{id}/vobo/{item_clave}`.
- **Consecuencias:** cada marca de checklist queda con su propio usuario y fecha
  (trazabilidad que un JSON plano no da gratis), a costa de una tabla más y un join
  extra al leer una OC completa (`OrdenClienteRead` arma el checklist reconstruyendo el
  `Record<string, boolean>` que el frontend espera, para que `fromApi.ts` no tenga que
  cambiar). El endpoint de alta de la OC (`dar_vobo: bool`) permite crear directo con el
  checklist completo cuando la demo/flujo así lo capture, sin forzar 10 PATCH previos.

### ADR-034 — Campos de cierre: snapshot de lo que faltaba al momento del cierre (F1)
- **Estado:** aceptada · **Fecha:** 2026-07 (F1)
- **Contexto:** el flujo de cierre de una OC (PO, estado 3) pide referencias a 2
  documentos (la orden de compra cerrada del cliente, la carta de conciliación) que
  pueden no existir todavía en el momento de cerrar — el negocio permite cerrar
  igualmente y dejar constancia de qué faltó, sin bloquear el avance a facturación.
  Ninguno de estos campos está en la spec BD v2 (extensión aditiva aprobada).
- **Decisión:** 5 columnas aditivas en `OrdenCliente`: `odc_cerrada_ref`,
  `carta_conciliacion_ref` (texto libre, sin endpoint de upload todavía — ver
  limitación conocida en la ficha del módulo), `cierre_sin_odc_cerrada`/
  `cierre_sin_carta_conciliacion` (booleanos, calculados por el servicio en `cerrar()`
  a partir de si cada ref llegó `None`) y `fecha_cierre` (fecha del día en que se
  cerró). Son un **snapshot al momento del cierre**: no se recalculan después si se
  suben las referencias más tarde.
- **Consecuencias:** el negocio puede cerrar sin ambos documentos y el sistema deja
  constancia auditable de qué faltaba, sin inventar un estado adicional en
  `estatus_orden`. Si el negocio necesitara "resolver" un cierre incompleto después
  (marcar que el documento faltante ya llegó), hoy no hay endpoint para eso — quedaría
  como una extensión futura de F1 o de F2 (Facturación), que es quien primero
  necesitaría verificarlo.

### ADR-035 — Por qué las 6 tablas de F1 no llevan `activo` (y el hueco real que esto expone)
- **Estado:** aceptada, CON un hueco de implementación documentado abajo · **Fecha:** 2026-08-10
- **Contexto:** CLAUDE.md establece baja lógica (`activo`, nunca `DELETE` físico) como regla
  transversal; los 11 catálogos de F0 la cumplen. Ninguna de las 6 tablas de F1
  (`OrdenCliente`, `OrdenClienteVoBoItem`, `OrdenEstacion`, `OrdenEstacionDia`, `Verificacion`,
  `Incidencia`) la tiene — decisión tomada en la Tanda 3, documentada solo con un comentario
  dentro de `OrdenClienteListParams`/`OrdenEstacionListParams`, insuficiente para que F2/F3/F4
  sepan por qué al construir sobre estas tablas. Se revisó primero contra la spec BD v2: **la
  spec NO define `activo` en ninguna de las 4 entidades de F1** (`OrdenCliente` 36 campos,
  `OrdenEstacion` 33, `Verificacion` 10, `Incidencia` 11 — ninguna lista incluye ese campo). Si
  la spec lo hubiera pedido y se hubiera omitido, sería una desviación que cambiaría esta
  conversación; no es el caso.
- **¿El razonamiento es que `estatus_orden`/`estatus` cubre la función de la baja lógica?**
  Sí, así de claro — pero con una precisión importante: la spec modela `OrdenCliente` y
  `OrdenEstacion` como entidades con **ciclo de vida propio** (`estatus_orden`/`estatus`, cada
  uno con un valor terminal `cancelada`), a diferencia de los catálogos de F0, que son listas
  planas sin estado de negocio — ahí `activo` es la ÚNICA señal de "esto ya no aplica" posible.
  Para una entidad que YA tiene un estado de negocio explícito, agregar `activo` encima crearía
  DOS señales redundantes de lo mismo ("¿ya no aplica por `cancelada` o por `activo=false`?"),
  lo que es peor que no tener ninguna: quien lea el dato no sabría cuál consultar. El criterio
  aplica a `OrdenCliente` y `OrdenEstacion` (tienen ciclo propio) y también a `Incidencia`
  (tiene `resolucion`, que cierra su ciclo: `aceptada`/`credito_cliente`/`descuento_afiliado`/
  `sin_resolucion`). **NO aplica** — porque el concepto ni siquiera tiene sentido ahí — a
  `OrdenClienteVoBoItem`, `OrdenEstacionDia` y `Verificacion`: son registros hijos sin
  existencia independiente de su padre (un ítem de checklist, un día de periodo, una
  evidencia) — nunca son "activos" o "inactivos" por sí mismos, viven y mueren con el padre.
- **¿Cómo se retira del sistema una orden capturada por error que nunca se confirmó?**
  **Hoy, literalmente no se puede.** Verifiqué el código (grep de `cancelada`/`CANCELADA` y de cada método de `OrdenClienteService`/`OrdenEstacionService`), no fue una suposición:
  `cancelada` existe en el `StrEnum` y en el `CHECK` de ambas tablas, pero **ningún método de
  servicio ni endpoint la asigna jamás** — ni `OrdenClienteService` ni `OrdenEstacionService`
  tienen un método `cancelar`, y `estatus_orden`/`estatus` no son campos editables vía los
  `Update` schemas genéricos. Una orden mal capturada hoy se queda visible para siempre en
  `recibida`/`capturada`, sin forma de ocultarla ni marcarla. Esto es un hueco real de
  implementación, no una decisión de diseño: el ESQUEMA está listo para soportar la
  cancelación (el valor existe, el `CHECK` lo permite), pero el CÓDIGO nunca construyó el
  camino para llegar ahí. No se corrige en esta tanda (no fue lo que se pidió y toca lógica de
  negocio, no el esquema) — queda anotado como pendiente en la ficha del módulo.
- **Decisión final:** se mantiene sin `activo` en las 6 tablas — el diseño (estado propio en
  vez de una bandera genérica) es correcto y no se revierte. Lo que SÍ hace falta, como tarea
  aparte y futura, es construir el endpoint de cancelación que el esquema ya permite.
- **Consecuencias:** F2/F3/F4, al construir sobre `OrdenCliente`/`OrdenEstacion`, deben saber
  que "está cancelada" se consulta por `estatus_orden`/`estatus`, nunca por un campo `activo`
  que no existe — y que, hasta que se implemente el endpoint de cancelación, ninguna orden en
  este sistema puede pasar realmente a `cancelada` por ningún camino soportado.
- **Confirmación tras la primera aplicación real a RDS (2026-08-10):** el hueco dejó de ser
  teórico — las órdenes de prueba que se capturen en RDS (base compartida, sin re-siembra)
  no se pueden retirar por ningún camino existente. Se reconsideró explícitamente si esto
  cambia la decisión de esquema: **no la cambia**. Agregar `activo` ahora tampoco resolvería
  el problema por sí solo — el hueco real es la AUSENCIA DE UN ENDPOINT que asigne
  `cancelada` (o que apague `activo`, si existiera); ninguna de las dos columnas tiene hoy un
  camino de código para llegar a "esto ya no cuenta". La decisión de diseño (estado propio,
  no una bandera redundante) se mantiene; lo que se degradó de "pendiente, futuro" a
  "urgente" es construir el endpoint mínimo de cancelación — recomendado ANTES de capturar
  datos de prueba en RDS, no después.

### ADR-036 — Tipos explícitos vía `with_variant` para fecha/hora/texto largo en `mssql` (F1)
- **Estado:** aceptada · **Fecha:** 2026-08-10 (F1, revisión del informe de migración a RDS)
- **Contexto:** al leer el DDL real generado para el dialecto `mssql` (Tanda 3 de la
  auditoría de migración a RDS), aparecieron dos comportamientos del dialecto de
  SQLAlchemy que nadie había pedido ni decidido:
  1. `sa.Date()`/`sa.Time()` a secas SOLO compilan a `DATE`/`TIME` nativos cuando el
     dialecto puede detectar la versión real del servidor (`server_version_info`,
     poblado al conectarse). En modo **offline** (`alembic ... --sql`, sin conexión —
     exactamente el modo con el que se generó la evidencia de esta auditoría) esa
     detección no existe, y el dialecto cae a `DATETIME` legado (compatible con SQL
     Server pre-2008). Confirmado con una prueba aislada del compilador.
  2. `sa.UnicodeText()` a secas compila a `NTEXT` (deprecado por Microsoft) de forma
     **incondicional** — a diferencia del punto 1, esto pasa igual en modo online.
- **Decisión:** no depender de la detección implícita del dialecto para ningún tipo de
  columna. Tres helpers nuevos en `core/db.py`, mismo patrón que el `datetime2()` ya
  existente (que ya forzaba `DATETIME2` explícito, sin que nadie lo hubiera visto como
  un problema hasta ahora):
  - `fecha_sql()` → `Date().with_variant(mssql.DATE(), 'mssql')`
  - `hora_sql()` → `Time().with_variant(mssql.TIME(), 'mssql')`
  - `texto_largo()` → `UnicodeText().with_variant(mssql.NVARCHAR(None), 'mssql')`
  Aplicados a las 9 columnas de fecha/hora y las 7 de texto largo de F1
  (`orden_cliente`, `orden_estacion`, `orden_estacion_dia`, `verificacion`,
  `incidencia`). Verificado con el SQL offline regenerado: 0 `NTEXT`, 0 `DATETIME`
  espurio, 7 `NVARCHAR(max)`, 7 `DATE`, 2 `TIME` — exactamente las columnas esperadas.
- **Por qué importa más allá de esta migración:** el punto 1 es la misma clase de
  bug que ADR-014 (`.is_(True)` sobre `BIT`) — un comportamiento que funciona bajo un
  supuesto implícito (ahí, el dialecto de pruebas; aquí, que siempre habrá una conexión
  viva al generar SQL) y que se rompe silenciosamente cuando ese supuesto deja de
  cumplirse. Con este ADR, el SQL offline generado por CUALQUIER migración futura del
  proyecto es un preview fiel de lo que se va a crear, sin depender de si quien lo
  generó tenía una conexión abierta.
- **F0 NO se toca en esta tanda.** `Categoria.descripcion_categoria` y
  `EmpresaFacturadora.direccion_empresa` usan `UnicodeText()` a secas — el mismo bug de
  `NTEXT` (sus propios comentarios de código incluso afirman, incorrectamente, que ya
  compilan a `NVARCHAR(MAX)`; confirmado que no es así). Si esas migraciones ya
  corrieron contra RDS, esas 2 columnas ya son `NTEXT` ahí — corregirlas requeriría un
  `ALTER TABLE` sobre una base compartida, fuera del alcance de esta migración de F1.
  **Queda como ticket aparte.** El proyecto queda temporalmente con dos formas de
  modelar texto largo (F0 sin corregir, F1 con `texto_largo()`) — se anota aquí
  explícitamente para que se lea como decisión de alcance, no como descuido.
- **Consecuencias:** módulos futuros (F2+) deben usar `fecha_sql()`/`hora_sql()`/
  `texto_largo()` de `core/db.py` para cualquier columna nueva de ese tipo, igual que ya
  se usa `datetime2()` — no `sa.Date()`/`sa.Time()`/`sa.UnicodeText()` a secas.

### ADR-037 — `Incidencia`: dos FK al mismo padre, consistencia garantizada por el único punto de creación (F1)
- **Estado:** aceptada · **Fecha:** 2026-08-10 (F1, revisión del informe de migración a RDS)
- **Contexto:** `Incidencia` tiene `verificacion_id` (FK a `Verificacion`) Y
  `orden_estacion_id` (FK a `OrdenEstacion`, denormalizada — la spec la pide así, "permite
  filtrar incidencias por OE sin pasar por Verificacion"). Pero la cadena real es
  `Incidencia.verificacion_id → Verificacion.orden_estacion_dia_id →
  OrdenEstacionDia.orden_estacion_id`: nada en el ESQUEMA obliga a que el
  `orden_estacion_id` denormalizado de una `Incidencia` coincida con el que resulta de
  seguir esa cadena — SQL Server no tiene una forma nativa de expresar esa validación
  cruzada entre tablas (un `CHECK` no puede referenciar otra tabla; requeriría un
  trigger, que este proyecto no usa).
- **Decisión: NO se cambia el modelo.** La desnormalización se justifica por consulta
  (evita un `JOIN` de 3 tablas para algo tan común como "incidencias de esta OE") y el
  costo de un trigger no se justifica hoy. En cambio, se documenta la garantía real y
  dónde vive:
  - **Hoy la consistencia SÍ está garantizada — pero por el servicio, no por el
    esquema.** El único punto de creación de `Incidencia` es
    `OrdenEstacionService.avanzar_reales` (`orden_estacion.py`): dentro de un mismo
    `for dia in dias` (donde `dias = self._repo.listar_dias(orden_estacion_id)`, es
    decir, SOLO días de la OE que se está procesando), la `Verificacion` se crea con
    `orden_estacion_dia_id=dia.orden_estacion_dia_id` y, si hay diferencia, la
    `Incidencia` se crea con `orden_estacion_id=obj.orden_estacion_id` (el mismo `obj`
    de toda la llamada) y `verificacion_id=verificacion.verificacion_id` (la que se
    acaba de crear, en la misma iteración). Ambos valores derivan de la MISMA OE por
    construcción — no hay forma de que diverjan mientras este sea el único punto de
    alta.
  - **Invariante a verificar si esto cambia**: la alta manual de `Incidencia` (ADR-031,
    diferida — hoy sin endpoint) DEBE revalidar esta misma cadena antes de insertar
    (que `Verificacion.orden_estacion_dia_id` resuelto a través de
    `OrdenEstacionDia.orden_estacion_id` coincida con el `orden_estacion_id` recibido),
    porque ya no habría una única función controlando ambos valores a la vez.
  - **Invariante a verificar en cualquier carga de datos futura** (migración de datos
    históricos, importación masiva): la misma revalidación aplica — una carga que
    escriba las dos FK de forma independiente podría romper la consistencia en
    silencio, sin que el esquema lo detecte.
- **Consecuencias:** ningún cambio de código. Este ADR es el registro de una garantía
  que hoy es real pero implícita, para que quien construya la alta manual de
  `Incidencia` o una carga de datos sepa exactamente qué debe revalidar.

### ADR-038 — `Verificacion.reconciliada` es hoy un campo muerto (F1)
- **Estado:** aceptada, CON pregunta de negocio abierta · **Fecha:** 2026-08-10
- **Contexto:** al confirmar cómo se asigna `reconciliada` (revisión externa del
  informe de migración a RDS), se verificó en el código que el único lugar donde se
  escribe es el `Verificacion(...)` que construye `OrdenEstacionService.avanzar_reales`
  — siempre `reconciliada=True`, literal, nunca `False`. Ningún otro método la lee para
  decidir nada (el cierre de la OE se basa en que existan las filas de `Verificacion`,
  no en el valor de este campo). Un `BIT NOT NULL` que siempre vale `1` y que nadie
  consulta no distingue nada — no cumple el propósito que le da la spec (habilitar el
  cierre solo cuando la reconciliación se acepta).
- **Por qué pasó esto:** la spec describe un flujo de 4 pasos (capturar realidad →
  revisar diferencias → reconciliar → cerrar) con puntos de decisión intermedios. La
  implementación de F1 comprime esos 4 pasos en una sola transacción atómica dentro de
  `avanzar_reales`: se capturan los reales, se generan las incidencias, se marca
  `reconciliada=True` y se cierra la OE, todo en el mismo commit. No existe hoy un
  estado intermedio donde haya evidencia capturada pero la diferencia todavía no esté
  aceptada — por diseño de la implementación actual, no por limitación técnica.
- **Decisión:** NO se cambia el flujo de `avanzar_reales` (es una decisión de negocio,
  no técnica — fuera del alcance de esta auditoría). SÍ se agrega `updated_at` nulable
  a `Verificacion` (ver ADR-036 para el criterio de tipos explícitos) por el costo
  asimétrico: el argumento de "registro inmutable, no necesita `updated_at`" solo se
  sostiene mientras `reconciliada` siga siendo un campo muerto. Si el negocio pide un
  flujo con verificaciones capturadas pero no reconciliadas, `reconciliada` pasaría a
  ser mutable y la columna haría falta — agregarla ahora es una línea; agregarla
  después de aplicar a RDS es un `ALTER TABLE` sobre una base compartida.
- **Pregunta de negocio abierta (para el área usuaria):** *¿Existe un momento en que la
  verificación queda capturada pero la diferencia todavía no se acepta (por ejemplo,
  Ventas necesita revisar antes de reconciliar), o el reporte del afiliado siempre se
  resuelve en el mismo acto — se captura y se reconcilia junto, sin un paso
  intermedio?* La respuesta determina si `avanzar_reales` necesita partirse en dos
  pasos (capturar → reconciliar) o si el diseño actual (todo en un acto) ya refleja
  correctamente cómo trabaja el área.
- **Consecuencias:** si la respuesta es "sí, hace falta un paso intermedio", esto
  afecta el flujo de servicio de F1 (nuevo estado, nuevo endpoint de "reconciliar") y
  probablemente el frontend (`RealesForm`) — trabajo futuro, no arrancado. Si la
  respuesta es "no, siempre se resuelve junto", `reconciliada` se queda como está
  (redundante pero inofensivo) y se puede considerar deprecarlo formalmente más
  adelante.

### ADR-039 — `ROUND(x, 2)` en CHECK de suma exacta: SQLite no tiene DECIMAL de punto fijo (F1)
- **Estado:** aceptada · **Fecha:** 2026-08-10
- **Contexto:** al agregar los primeros CHECK de IGUALDAD entre montos calculados
  (`importe_oir + importe_emisora = importe_estacion`, `total_oir = importe_oir +
  iva_oir`, `total_emisora = importe_emisora + iva_emisora` — Tanda 4c/4d de la
  auditoría de migración a RDS), la re-siembra de la demo en SQLite falló para 1 de 18
  `OrdenEstacion` (`oe8`): `44478.00 + 7116.48` da `51594.48` exacto en aritmética
  `Decimal` de Python, pero SQLite almacena columnas `NUMERIC` como `float64` (no tiene
  tipo decimal de punto fijo nativo). En `float64`, `44478.0 + 7116.48 =
  51594.479999999996`, que no coincide bit a bit con el `float64` de `51594.48`
  guardado por separado — el CHECK sin ajustar rechazaba una fila matemáticamente
  correcta. Confirmado con un diagnóstico aislado (`sqlite3` en memoria) que el mismo
  patrón se reproduce con cualquier suma de dos `NUMERIC` cuyo resultado no sea
  exactamente representable en `float64`.
- **Por qué SQL Server no tiene este problema:** `NUMERIC(14,2)`/`DECIMAL(14,2)` en
  SQL Server es de punto fijo real (aritmética decimal, no floating point) — la misma
  suma ahí da el resultado exacto siempre, sin importar los valores. Todos los CHECK de
  rango (`>= 0`, `<= 100`) agregados en tandas anteriores nunca mostraron este problema
  porque una desigualdad es robusta a 1 ULP de ruido de `float64`; una IGUALDAD entre
  dos sumas calculadas por separado no lo es. Este es el primer CHECK de este tipo
  (suma exacta) que entra a la migración — por eso el problema no había aparecido antes.
- **Decisión:** envolver ambos lados de los 3 CHECK de suma exacta en `ROUND(x, 2)`:
  `ROUND(importe_oir + importe_emisora, 2) = ROUND(importe_estacion, 2)`, y análogo
  para `total_oir`/`total_emisora`. `ROUND` es una función estándar tanto en SQLite
  como en T-SQL. En SQL Server es un no-op inofensivo (los valores ya son exactos); en
  SQLite neutraliza el ruido de `float64` sin enmascarar una violación real — verificado
  con el mismo diagnóstico aislado que una diferencia de 1 centavo completo (no de
  redondeo) sigue siendo rechazada por el CHECK con `ROUND`.
- **Alternativas descartadas:** (a) quitar los 3 CHECK — pierde la protección real en
  RDS por una limitación que solo existe en el entorno de prueba local; (b) ajustar los
  valores del mock de `seed_dev.py` para evitar la colisión de `float64` — no resuelve
  el problema de fondo (cualquier combinación futura de datos podría volver a
  coincidir con un límite de `float64`), solo lo pospone a la próxima coincidencia.
- **Consecuencias / alcance del CHECK:** cualquier CHECK futuro que compare una
  IGUALDAD entre dos expresiones de `NUMERIC` calculadas independientemente debe
  envolverse en `ROUND(x, N)` con la misma escala de la columna — no es exclusivo de
  `orden_estacion`. Los CHECK de desigualdad (`>=`, `<=`) no necesitan este tratamiento.
- **Implicación mayor — el problema no es del CHECK, es de la BASE DE DESARROLLO
  COMPLETA:** el hallazgo no es una curiosidad puntual de 3 constraints. **Toda columna
  `Numeric`/`DECIMAL` del proyecto se guarda como `float64` en la SQLite de desarrollo**,
  no solo las 3 que tienen CHECK de suma exacta. La regla del proyecto (`backend/CLAUDE.md`
  §Convenciones, ADR-015) es *"montos como `NUMERIC`, nunca float — es un sistema
  financiero"*; en la SQLite local, el MOTOR DE ALMACENAMIENTO viola esa regla por su
  cuenta y en silencio, sin que el código Python haga nada mal. Consecuencia concreta:
  **toda prueba que hoy lee un monto de la base (subtotal, IVA, total, importe_oir/
  importe_emisora, y cualquier futuro monto de F2/F3) y lo compara con `==` NO está
  validando aritmética decimal exacta** — está validando aritmética `float64`, que
  coincide con la decimal exacta LA MAYORÍA de las veces pero no todas (como `oe8`
  demostró). El cálculo en Python sigue siendo exacto (`Decimal`, ADR-015); lo que deja
  de ser exacto es el viaje de ida y vuelta a través de SQLite. Una prueba que hoy pasa
  comparando montos exactos está probando algo distinto de lo que va a pasar en
  producción contra SQL Server (ahí sí sería exacto, siempre) — coincide por suerte de
  los valores concretos, no por garantía del mecanismo.
- **Misma familia que ADR-014:** ADR-014 (columnas `BIT`, `.is_(True)` compila distinto
  en cada dialecto — pasaba en SQLite, fallaba en RDS) y este ADR-039 (`NUMERIC` se
  almacena distinto en cada dialecto — puede fallar una IGUALDAD en SQLite que sería
  exacta en RDS) son la MISMA clase de riesgo: **la SQLite local (ADR-028) no es un
  sustituto fiel de SQL Server para todo lo que depende del dialecto** — solo para el
  esquema/las migraciones (que sí se auditan offline contra `mssql`, tandas 2-4d) y para
  la lógica de negocio que no toca tipos específicos del motor. ADR-014 lo demostró para
  `BIT`; este ADR lo demuestra para `NUMERIC`. Cualquier prueba que dependa de un tipo de
  dato con semántica distinta entre SQLite y SQL Server (BIT, NUMERIC, posiblemente
  otros aún no encontrados) hereda el mismo riesgo.
- **Advertencia para F2 (Facturación) y F3 (Cobranza/Pagos):** ambas fases van a tener
  MUCHA más aritmética de dinero que F1 (subtotales/IVA/totales de factura, comisiones,
  conciliación de pagos parciales, redondeos de requisiciones). Las pruebas en SQLite
  local **no bastan** para certificar que esa aritmética es correcta en producción — solo
  certifican que el CÓDIGO PYTHON (`Decimal`) es correcto, que ya lo garantiza ADR-015
  independientemente de la base. Cualquier CHECK de igualdad sobre montos en F2/F3 debe
  nacer ya con `ROUND(x, 2)` (no esperar a que la re-siembra lo descubra, como pasó aquí)
  — y si en F2/F3 se agregan pruebas que verifiquen sumas o cuadres de montos LEYENDO DE
  LA BASE (no solo comparando los `Decimal` en memoria antes de persistir), esas pruebas
  necesitan corroborarse contra SQL Server real al menos una vez, no basta con que pasen
  en SQLite.
- **Qué verificar contra SQL Server real, una vez aplicada esta migración:** (1) que los
  3 CHECK de suma exacta con `ROUND` compilan y se pueden crear sin error de sintaxis en
  T-SQL (confirmado por lectura del DDL offline, sección 8 del informe — pendiente de
  confirmación al aplicar); (2) insertar al menos una fila con montos que en SQLite
  hubieran producido el mismo tipo de colisión de `float64` (p.ej. replicar los valores
  de `oe8`) y confirmar que el CHECK pasa SIN necesitar `ROUND` — si alguna vez fallara
  en SQL Server, sería señal de que la premisa de este ADR (NUMERIC es de punto fijo
  real ahí) está mal, y habría que investigar de inmediato; (3) que ninguna de las
  pruebas de F1 que comparan montos empieza a fallar contra RDS de forma distinta a como
  pasa en SQLite (correr la suite de pruebas de integración, si existe, contra un
  ambiente de QA con RDS antes de considerar F2/F3 "probado").

### ADR-040 — Admin es superusuario (WRITE) en todos los módulos, no solo Catálogos (F1)
- **Estado:** aceptada · **Fecha:** 2026-08-11
- **Contexto:** la matriz RBAC de la propuesta Pointwise (§9 "Roles y matriz de
  permisos") le da al área Admin captura (C) solo sobre Catálogos y Seguridad —
  sobre Órdenes (F1), y por extensión sobre cualquier módulo futuro, la propuesta
  original solo le da lectura (L). El equipo pidió explícitamente ampliar esto: que
  el usuario `dev.admin`/área `admin` tenga todos los permisos de todas las pantallas,
  sin excepción.
- **Decisión:** `Area.ADMIN` es superusuario — siempre `Acceso.WRITE` — sobre CUALQUIER
  módulo de la matriz `RBAC` (`app/core/security.py`), presente o futuro. Se implementó
  centralizado en `_nivel()` (verifica `area is Area.ADMIN` ANTES de consultar el dict
  `RBAC` por módulo), no repartido módulo por módulo — así un módulo nuevo (F2, F3...)
  no necesita acordarse de agregar la entrada de Admin. Se retiraron las entradas
  explícitas `Area.ADMIN: Acceso.WRITE` (en `catalogos`, quedaba redundante) y
  `Area.ADMIN: Acceso.READ` (en `_LECTURA_ORDENES`, quedaba contradictoria con el nuevo
  comportamiento) de la matriz de datos, para que no haya dos fuentes de verdad
  describiendo el acceso de Admin.
- **Es una desviación deliberada de la propuesta, no un descuido:** se preguntó
  explícitamente al equipo antes de tocar el código (regla del proyecto: no
  "mejorar" la matriz de permisos por cuenta propia) — se ofrecieron dos alcances
  (bypass solo para el usuario de desarrollo `dev.admin`, o cambio real de la matriz
  para el área `admin`) y el equipo eligió el segundo.
- **Fuera de alcance de este ADR:** el canal de comisiones de F1
  (`PATCH /clientes/{id}/comisiones`) no pasa por esta matriz — su autorización es un
  chequeo de área explícito dentro del propio servicio (`Area.DIRECCION`/`Area.ADMIN`,
  ver `orden_cliente.py`), que ya incluía a Admin desde la Tanda 5; no se tocó. Los
  permisos a nivel de campo (`PermisoCampo`, F5) tampoco se tocan — son un mecanismo
  distinto, pendiente de construirse como entidad real.
- **Consecuencias:** cualquier módulo nuevo que agregue su propia entrada a `RBAC` NO
  necesita (ni debe) listar a `Area.ADMIN` — ya la tiene garantizada por `_nivel()`. Si
  en el futuro el equipo decide que Admin SÍ debe quedar limitado en algún módulo
  específico (p.ej. por una regla de segregación de funciones en F3/Tesorería), ese caso
  necesitaría una excepción explícita en `_nivel()` (hoy no existe ninguna) — no alcanza
  con quitarlo de la matriz de datos, porque el superusuario ya no la consulta.

### ADR-041 — Proveedor de autenticación intercambiable + sesión JWT (F5-00)
- **Estado:** aceptada · **Fecha:** 2026-08-12 (F5-00, adelanto consciente de F5) ·
  **sustituye a ADR-008** en cuanto al proveedor por defecto (el modo por headers sobrevive
  como un adaptador más, con sus mismas restricciones).
- **Contexto:** el sistema se identificaba con headers de desarrollo (`X-Dev-User`/
  `X-Dev-Area`, ADR-008), lo cual (1) no sirve para demostrar el sistema al cliente y (2)
  deja sin base el RBAC que F1 en adelante necesita. El SSO corporativo sigue
  `[[POR LLENAR]]`: no se puede depender de Azure AD para avanzar, pero tampoco conviene
  cablear un login local que después haya que arrancar de raíz.
- **Decisión:**
  1. **Puerto + adaptadores seleccionables por entorno**, replicando el patrón del
     almacenamiento S3 (ADR-027): `app/core/auth/port.py` define `AuthProviderPort`
     (`autenticar` / `resolver_usuario`) y `get_auth_provider()` es el ÚNICO punto de
     decisión, según `AUTH_PROVIDER`. Tres adaptadores: `local` (implementado),
     `dev_headers` (ADR-008 tal cual) y `azure_ad` (**interfaz preparada, implementación
     diferida**: falla ruidosamente, nunca cae en silencio a otro proveedor).
  2. **`local` es el DEFAULT** para que las demos al cliente siempre pasen por la pantalla
     de login. `dev_headers` lo activa cada quien en su `.env` para no loguearse en cada
     prueba local, y **solo funciona con `APP_ENV=development`** (401 fuera de ahí; la
     comprobación vive en el adaptador para que el código de error siga siendo
     `no_autenticado` y no un 500 de configuración).
  3. **Ubicación en `core/auth/`, no en `integrations/`:** la identidad la consume *cada*
     endpoint (como `security.py`, `audit.py`, `field_permissions.py`) y el adaptador local
     necesita la tabla `usuario`; un paquete bajo `integrations/` importando un modelo de
     `modules/` invertiría la dirección anti-corrupción. Cuando se implemente Azure AD, su
     cliente OIDC sí irá a `integrations/azure_ad/` y el adaptador lo consumirá.
  4. **Sesión JWT** (HS256, firmada con `SECRET_KEY` del entorno), con claims de identidad
     y área, **8 h configurables** (`JWT_EXPIRA_HORAS`, una jornada laboral). El token dice
     quién dice ser; el **estado del usuario (`activo`, `area`) se relee de la BD en cada
     request**, de modo que desactivar a alguien o cambiarle el área surte efecto de
     inmediato en lugar de esperar a que expire su token. Fuera de `development` se
     RECHAZA firmar o validar con la `SECRET_KEY` de ejemplo del repositorio.
  5. **Credencial = email** (único e indexado); `nombre_usuario` no lo es. Contraseñas con
     **bcrypt** (`app/core/auth/passwords.py`, único lugar que conoce el algoritmo; migrar
     a argon2id sería reescribir ese archivo). **Mensaje de error único** para usuario
     inexistente / contraseña incorrecta / usuario inactivo / usuario sin contraseña, y
     verificación señuelo cuando no hay hash, para que **ni el mensaje ni el tiempo**
     revelen si un correo está dado de alta.
  6. **Contraseña inicial del seed `dev.admin` por ENTORNO**, no versionada: la migración
     lee `SEED_ADMIN_PASSWORD` / `SEED_ADMIN_PASSWORD_HASH` y, si no están, deja
     `password_hash` en NULL (fail-closed, sin contraseñas por defecto). Un hash bcrypt
     escrito en una migración es un secreto versionado y atacable offline; la skill
     `migraciones-sqlserver` lo prohíbe.
  7. **Dos destinos de traza, según la naturaleza del dato** (gestión de usuarios):
     cambiar `area` o `activo` —los campos que otorgan o quitan acceso— se registra en
     **`LogCambioParametro`** con valor anterior/nuevo, reutilizando el mecanismo de
     F0-03. El **reseteo de contraseña** NO: no tiene "valores" que mostrar en el panel de
     detalle de una entidad, así que va a un **log de seguridad** mínimo
     (`core/security_log.py`, logger `grcoir.seguridad`) que registra quién, a quién,
     desde qué IP y cuándo, **sin la contraseña ni el hash**. Ese módulo es la costura
     para la bitácora de seguridad FORMAL (tabla consultable + pantalla) de F5 pleno: se
     reescribe el cuerpo de una función, no los llamadores.
  8. **El RBAC no cambió de forma**: `requiere_permiso` y la matriz área × módulo siguen
     siendo los mismos datos en `core/security.py`; lo único que cambió es **de dónde sale
     el `CurrentUser`**. Por eso los 11 catálogos de F0 y sus pruebas **no se tocaron**
     (el `conftest` fija `dev_headers` para ellas). Se añadió la entrada `"usuarios"`,
     exclusiva de Admin **incluso en lectura**, porque el padrón de usuarios no es un
     catálogo consultable por las demás áreas. Al integrarse con F1 quedó como
     `"usuarios": {}` (diccionario vacío) siguiendo el **ADR-040**: Admin obtiene WRITE de
     `_nivel()` en todos los módulos, así que ninguna entrada nueva debe listarlo.
  9. **Frontend — la sesión es infraestructura compartida.** El token vive en
     `shared/lib/session.ts` (sin React, porque lo consumen tanto el `apiClient` como el
     provider) y el estado de sesión en `modules/auth/`. Tres decisiones que sostienen el
     resto:
     - **Shim `currentUser`** (`shared/lib/currentUser.ts`): las 14 pantallas de F0 leen la
       identidad de forma síncrona; en vez de migrarlas todas, el `SessionProvider` mantiene
       ese objeto sincronizado. Cero churn y cero conflicto con la rama de F1 en curso. La
       migración a `useSession()` es un PR aparte. El mismo módulo expone el cierre de
       sesión, para que `shared/ui/AppHeader` no tenga que importar un módulo de negocio.
     - **Al montar se llama `/auth/me`**, no se confía en datos guardados: valida el token y
       trae el área fresca. De ahí el estado `cargando`, sin el cual recargar la página
       rebotaría a /login antes de que la respuesta llegara.
     - **El 401 de `/auth/login` NO cuenta como sesión expirada** (si no, escribir mal la
       contraseña expulsaría al usuario de la propia pantalla de login).
  10. **Destino después de iniciar sesión.** Se vuelve a la pantalla interrumpida **solo si
     la sesión se perdió trabajando** (401 del backend). Un login desde cero —primera
     visita, URL escrita a mano, logout explícito o token viejo en el navegador— entra al
     **Dashboard**, que es el Home real del sistema.
  11. **Color: el login usa el rojo de MARCA, no el color de fase.** Se añadió el token
     `--grc-red: #D73347` (extraído del logo) en `theme.css`, distinto de `--red-bg`/
     `--red-text`, que son semánticos de error. La aplicación es por **scope**: redefinir
     los tokens `--phase-*` dentro de `.login-page` (y de `.phase-f5`) tiñe la pantalla
     completa —botones, foco de campos, tag de fase, sidebar— **sin duplicar una sola
     regla** ni afectar a las demás fases, que siguen con su color. `ExplorerLayout` acepta
     `phaseClass` para eso. Esto generalizó `.btn-phase:hover`, que tenía el morado
     hardcodeado, a un token `--phase-hover` (mismo valor en `:root`, cero cambio visual).
  12. **`RequireArea` explica en vez de redirigir en silencio.** Es solo UX —el backend
     valida el RBAC en cada endpoint—, pero un no-admin que abre `/seguridad` lee un mensaje
     claro con salida al Inicio; una redirección muda se lee como que la app está rota.
- **Consecuencias:** activar Azure AD será implementar un adaptador y cambiar una variable,
  sin tocar routers ni servicios. `Area`/`CurrentUser` se movieron a `core/auth/identity.py`
  para romper el ciclo `security ↔ auth`, pero **se re-exportan desde `core/security.py`**:
  todos los imports existentes siguen funcionando. Nuevas dependencias formalizadas en
  `pyproject.toml`: `pyjwt` y `bcrypt` (no `passlib`, sin releases desde 2020 y roto con
  bcrypt ≥ 4). `CurrentUser` ganó `usuario_id`/`email` opcionales (en `dev_headers` van en
  `None`: no hay registro detrás).
- **Limitaciones conocidas y riesgos aceptados** (a revisitar en **F5 pleno**):
  - **Sin control de intentos fallidos ni rate limiting** en el login. Un contador en
    memoria sería inútil con varios workers; hacerlo bien exige almacén compartido. Riesgo:
    fuerza bruta contra un correo conocido. Mitigación parcial: bcrypt con costo 12 encarece
    cada intento.
  - **Token en `localStorage` del navegador** (frontend, tanda 3): simple y suficiente para
    una SPA en otro origen, pero **expuesto a XSS**. La alternativa (cookie `httpOnly` +
    CSRF) es más segura y cambia CORS y el flujo completo.
  - **Sin refresh token**: al expirar las 8 h se vuelve a iniciar sesión.
  - **`logout` es un no-op de servidor**: el token es *stateless* y sigue siendo válido
    hasta expirar aunque el cliente lo descarte. Si el negocio exige invalidación inmediata,
    habrá que añadir una lista de revocación.
  - **Sin política de rotación ni caducidad de contraseñas**, y sin "forzar cambio en el
    primer inicio de sesión".

### ADR-042 — Adjuntos de Órdenes: endpoint genérico + lista blanca de extensiones (F1)
- **Estado:** aceptada · **Fecha:** 2026-08-20 (F1).
- **Contexto:** 5 campos de "adjuntar archivo" en Órdenes (`OrdenCliente.
  archivo_orden_original_path`/`odc_cerrada_ref`/`carta_conciliacion_ref`,
  `OrdenEstacion.reporte_programados_ref`/`reporte_reales_ref`) eran "simulados": el input
  de tipo `file` solo capturaba `nombre del archivo`, nunca se leía ni subía nada. El
  almacenamiento S3 real ya existe (ADR-027), pero atado 1:1 a Contrato (subida/lista/
  descarga/borrado por `numero_contrato`, solo PDF).
- **Decisión:**
  1. **Un solo endpoint genérico** (`POST`/`GET /api/v1/ordenes/adjuntos?tipo=...`,
     `app/modules/ordenes/adjuntos.py`) para los 5 campos, en vez de replicar el CRUD
     completo de Contrato por entidad: son referencias de UN archivo por campo (no listas),
     así que no hace falta listar/borrar — subir uno nuevo simplemente reemplaza la
     referencia. `tipo` (enum `TipoAdjuntoOrden`) decide el prefijo del bucket
     (`ordenes/odc/`, `ordenes/cierre/odc/`, `ordenes/cierre/carta/`,
     `orden_estacion/reportes/reales|programados/`) — mismo bucket que Contrato
     (`S3_BUCKET_CONTRATOS`), prefijos distintos para no mezclarlos. La clave incluye un
     UUID (`<uuid_hex>_<nombre>`) porque, a diferencia de Contrato, no siempre hay un
     "número" estable para agrupar antes de que la orden exista (alta de OC).
  2. **Lista blanca de extensiones ampliada** (`leer_adjunto` en
     `integrations/almacenamiento/documentos.py`, junto a `leer_pdf` que sigue intacto para
     Contrato): `pdf, doc, docx, xls, xlsx, jpg, jpeg, png` — documentos + imágenes,
     deliberadamente SIN ejecutables/scripts. Cada extensión valida su propia firma de
     contenido (*magic bytes*: `%PDF-`, `\xFF\xD8\xFF`, `\x89PNG...`, `PK\x03\x04` para
     OOXML, OLE2 para legacy) — no basta con renombrar un `.exe` a `.pdf` para subirlo.
  3. **`archivo_orden_original_path` es un campo REAL de la spec BD v2** ("PDF/imagen de la
     orden original recibida del cliente", VARCHAR(500)) que ya existía en el modelo y en
     `OrdenClienteRead`, pero nunca se expuso en `OrdenClienteCreate`/`Update` — por eso el
     campo "Adjuntar ODC" del formulario no tenía dónde persistir. Se agregó a ambos
     schemas; **sin migración** (la columna ya existía). El frontend conserva el nombre
     interno `odc_pdf_ref` (usado en `register`/`watch` de `OrdenClienteForm`) y lo traduce
     en `adapters/toApi.ts`/`fromApi.ts` — único lugar que conoce ambos nombres.
  4. **Descarga solo por prefijos conocidos** (`_PREFIJOS_DESCARGABLES`): el endpoint de
     descarga rechaza con 404 cualquier `ref` que no empiece con uno de los 5 prefijos de
     Órdenes, aunque compartan bucket con Contrato — no debe poder usarse para leer
     `contratos/...` sin pasar por el RBAC de Catálogos.
- **Consecuencias:** los 5 campos ahora suben y persisten de verdad; la descarga sigue
  sirviéndose por el backend (bucket privado), nunca por URL pública, mismo criterio que
  Contrato. `odc_cerrada_ref`/`carta_conciliacion_ref`/`reporte_*_ref` ya eran columnas
  reales (ADR-030/034): solo les faltaba un mecanismo de subida real, no un cambio de
  esquema.

> **Nota de numeración:** el **ADR-043** (un solo `.env` en la raíz, `envDir` de Vite)
> está redactado en la rama `fix/ordenes-correcciones-f1`, todavía sin mergear a `main`.
> Los ADR de F2 arrancan en 044 para no colisionar cuando ambas ramas se integren.

### ADR-044 — F2 usa DOS claves de RBAC (`facturacion` y `costos`) para UN solo módulo de código
- **Estado:** aceptada · **Fecha:** 2026-08-24 (F2, tanda 1).
- **Contexto:** la ficha de F2 pide áreas de CAPTURA distintas por ENTIDAD dentro del
  mismo módulo: Facturación captura `FacturaCliente`; CxP captura `FacturaAfiliado`,
  `FacturaAgencia` y `CostoAdicional`. Pero `_nivel(modulo, area)` en `core/security.py`
  resuelve el permiso **por módulo**, no por entidad: `RBAC["facturacion"]` es un solo
  diccionario área→acceso. Con una sola clave, o Facturación podía capturar costos o CxP
  podía capturar facturas de cliente — ninguna de las dos aceptable.
- **Decisión:** dos claves de permiso, `facturacion` (WRITE: Facturación) y `costos`
  (WRITE: CxP), sobre **un solo paquete de código** `app/modules/facturacion/`. Lo que se
  parte es el permiso, no el módulo: la ficha pide las 5 entidades juntas por su
  acoplamiento, y separarlas en dos paquetes obligaría a que uno importara del otro. Los
  nombres no son inventados: son exactamente los dos que el mapa fases→módulos del
  `CLAUDE.md` §4 ya predefine para F2 (`facturacion`, `costos`).
  Se descartó la alternativa de una clave única + chequeo de área explícito en cada
  servicio de costos: repetiría en 3 servicios lo que la matriz resuelve como datos, que
  es justo lo que el `backend/CLAUDE.md` prohíbe ("datos, no ifs repartidos").
- **Consecuencias:** el módulo tiene permisos NO uniformes — `/facturacion/clientes/*`
  exige `facturacion:*` y el resto `costos:*`. Queda documentado en el `__init__.py` del
  módulo, en el `router.py` y en `API-CONTRACT.md`, porque es lo primero que sorprende al
  leer el código. Admin sigue sin listarse en ninguna de las dos matrices: `_nivel()` le
  da WRITE en todo módulo presente y futuro (ADR-040). El chequeo de área explícito SÍ se
  usa, pero solo donde la matriz no alcanza: autorizar una factura de proveedor exige
  Dirección/Admin (mismo patrón que el canal de comisiones de F1).

### ADR-045 — `LIKE` con clases de caracteres (`[0-9]`) es T-SQL puro: no usarlo en CHECK
- **Estado:** aceptada · **Fecha:** 2026-08-24 (F2, tanda 1).
- **Contexto:** `CostoAdicional.periodo_contable` es `VARCHAR(7)` con formato `YYYY-MM`
  (spec). Para garantizarlo en el esquema se escribió el CHECK natural en T-SQL:
  `periodo_contable LIKE '[0-9][0-9][0-9][0-9]-[0-9][0-9]'`. **SQL Server lo soporta;
  SQLite no.** SQLite no implementa clases de caracteres en `LIKE`: compara `[0-9]`
  literalmente, así que el patrón no calza NUNCA y el CHECK rechaza todos los valores,
  incluido el válido `'2026-02'`. Lo detectó la prueba de la Tanda 1 (la inserción del
  dato correcto falló), y se confirmó aislado con `sqlite3` en memoria: el patrón devuelve
  0 para los 4 valores probados, válidos e inválidos por igual.
- **Decisión:** usar `LIKE '____-__'`. El comodín de UN carácter (`_`) sí es estándar en
  ambos motores. Garantiza la FORMA (7 caracteres con guion en la quinta posición:
  rechaza `'feb-2026'` y `'2026-2'`), pero no que los caracteres sean dígitos — eso lo
  valida el schema Pydantic en la captura. Es la garantía más fuerte que se puede expresar
  de forma **portable** en una constraint de tabla.
- **Por qué importa más allá de este campo:** es la misma clase de bug que ADR-014
  (`.is_(True)` sobre `BIT`), ADR-036 (`sa.Date()` cayendo a `DATETIME` offline) y ADR-039
  (`NUMERIC` como float64 en SQLite) — una construcción que funciona bajo un supuesto
  implícito de dialecto y se rompe en silencio en el otro. Con la diferencia de que este
  falla en el sentido MENOS habitual: el DDL habría pasado cualquier revisión pensada para
  SQL Server, y lo que se habría roto es el desarrollo local completo. **Regla para
  módulos futuros: cualquier CHECK que use `LIKE` debe limitarse a `%` y `_`; si hace
  falta validar un formato más fino, va en el schema Pydantic, no en la constraint.**

### ADR-046 — Canal dedicado de autorización cuando la matriz de módulo contradice a la ficha
- **Estado:** aceptada · **Fecha:** 2026-08-24 (F2, tanda 2).
- **Contexto:** la ficha de F2 pide dos cosas que, juntas, no se pueden implementar con un
  solo endpoint: (a) la captura de facturas de proveedor es de **CxP** y las demás áreas
  solo leen; (b) el paso `en_revision → autorizada` lo ejecuta **Dirección o Admin**. Con
  `POST /{id}/estatus` protegido por `costos:editar`, Dirección —que en la matriz solo
  tiene READ— quedaba bloqueada por el permiso de MÓDULO antes de llegar al chequeo de
  área del servicio. Lo detectó una prueba parametrizada (`direccion` → 403 en lugar de
  200), no la lectura del código.
- **Decisión:** separar la acción sensible en su propio endpoint, replicando el patrón que
  F1 ya usa para el canal de comisiones (`PATCH /ordenes/clientes/{id}/comisiones`):
  - `POST /{id}/estatus` (`costos:editar`) → transiciones OPERATIVAS de CxP. Pedir
    `autorizada` por aquí devuelve 403 y remite al canal dedicado.
  - `POST /{id}/autorizar` (**`costos:leer`**) → la transición sensible. El permiso del
    router es de LECTURA a propósito, y la autorización real (`area in (DIRECCION, ADMIN)`)
    se valida DENTRO del servicio.
  El flag interno `autorizando=True` que `autorizar()` pasa a `transicionar()` es lo que
  impide que el canal operativo alcance ese estado por la puerta de atrás.
- **Consecuencias:** queda una regla general para el proyecto: **cuando una acción tiene
  una autorización distinta a la del módulo, va en su propio endpoint con el permiso de
  router al nivel del área MENOS privilegiada que debe poder ejecutarla, y la regla real
  en el servicio.** Ponerlo al revés (subir a Dirección a WRITE en `costos`) habría sido
  peor: le daría de paso captura y edición sobre facturas de proveedor, que es justo lo que
  la matriz de la ficha le niega. El costo es un endpoint más por acción sensible; el
  beneficio es que el permiso de módulo sigue siendo una matriz de datos y no se ensucia
  con excepciones. Ver también ADR-044 (las dos claves de RBAC de F2).

### ADR-047 — Cancelar una factura revierte el handoff; el 1:1 pasa a índice único FILTRADO
- **Estado:** aceptada · **Fecha:** 2026-08-25 (F2, tanda 4). Decisión de negocio del equipo.
- **Contexto:** la Tanda 2 dejó abierto qué pasa al cancelar una `FacturaCliente` ya
  timbrada. El comportamiento provisional —no tocar la `OrdenCliente`— dejaba dos huecos:
  la orden se quedaba en `facturada` para siempre aunque no hubiera factura vigente, y el
  `UNIQUE` sobre `factura_cliente.orden_id` impedía volver a facturarla, así que un error
  de captura era irreparable sin intervención en la base.
- **Decisión:**
  1. **Reversión simétrica del handoff.** Al cancelar, `FacturaClienteService.cancelar`
     invoca `OrdenClienteService.revertir_facturacion(orden_id)` —gemelo hacia atrás de
     `marcar_facturada`, en F1 porque la máquina de estados de la OC es suya— con la misma
     sesión y antes del commit: cancelar y revertir son atómicos.
  2. **La regla se expresa por el estado de la ORDEN, no por el de la factura.** Si la OC
     está en `facturada` → vuelve a `orden_cerrada`; si está en `cobrada` → **400
     `error_dominio`**; en cualquier otro estado → no hace nada. Esto cubre sin
     enumerarlos los casos de cancelar desde `preparada` y `enviada_a_timbrado` (ahí el
     handoff nunca ocurrió: se dispara al TIMBRAR) y también desde `entregada`, que la
     redacción inicial de la decisión no mencionaba pero SÍ requiere reversión, porque
     viene después de `timbrada`.
  3. **El `UNIQUE` de `orden_id` pasa a índice único FILTRADO**
     (`WHERE estado_facturacion <> 'cancelada'`): la unicidad aplica solo entre facturas
     vigentes, así que la OC puede recibir una factura nueva sin borrar el registro de la
     cancelada. El chequeo del servicio que devuelve el 409 legible ignora las canceladas
     por la misma razón.
  4. **La bandeja "Listas para facturar" también ignora las canceladas**, moviendo la
     condición a la del `JOIN` (no al `WHERE`, que convertiría el `LEFT JOIN` en `INNER`).
     Sin esto la orden sería re-facturable por el índice pero INVISIBLE en la bandeja: la
     mitad de la decisión se habría perdido en silencio.
- **Excepción `cobrada`, y por qué:** deshacer una venta ya cobrada no es un cambio de
  estado, es una **nota de crédito** — un documento fiscal que el sistema no modela
  todavía. Rechazar es la única respuesta honesta: revertir en silencio dejaría la
  contabilidad descuadrada. Queda como alcance de una fase o extensión futura.
- **Portabilidad del índice filtrado (verificada, no supuesta):** SQL Server soporta
  índices filtrados y **SQLite soporta índices PARCIALES** desde la 3.8 (la del entorno es
  3.53) — al contrario de lo que se asumió al plantear la decisión. Se comprobó aislado
  que la semántica es la deseada (rechaza duplicado vigente, permite refacturar tras
  cancelar, permite varias canceladas) y que SQLAlchemy emite el MISMO DDL en ambos
  dialectos. Por eso **no** hace falta una validación de unicidad de respaldo en el
  servicio, a diferencia de lo que habría exigido un motor sin índices parciales.
  Nota para el día que se aplique a RDS: el predicado usa `<>`, que SQL Server admite en
  índices filtrados; si lo rechazara, el equivalente es un `IN` con los cinco estados no
  cancelados.
- **Sobre la migración:** se editó `3e57e45d24cb` en sitio en vez de encadenar una nueva,
  porque se confirmó que NO se ha aplicado a RDS (`alembic_version = a1c8e3d47b92` y
  `factura_cliente` no existe ahí). Encadenar habría exigido un `DROP CONSTRAINT` que
  SQLite no soporta sin `batch_alter_table`. **Esa ventana se cierra en cuanto la
  revisión se aplique a RDS.**

### ADR-048 — Layout real del PAC (V40) reconstruido desde un ejemplo, no desde una spec
- **Estado:** aceptada · **Fecha:** 2026-08-25 (F2, tanda 5).
- **Contexto:** llegó por fin el formato del archivo plano del timbrador, pero como un
  **ejemplo de producción** (`docs/referencias/ejemplo_archivo_plano_FACTURA_33_NPG_D_28_
  11757_V40 (2).txt`), no como una especificación. Un ejemplo dice cómo se ve UN caso; no
  dice qué campos son obligatorios, qué anchos tolera el parser ni en qué codificación va.
- **Qué se midió (dato duro, verificable en el archivo):** `XXXINICIO` / `XXXFINDO` como
  delimitadores, 20 secciones `================ Nombre`, `XXXFINDETA` cerrando el detalle,
  `xxxFinRelaciones` cerrando los documentos relacionados, **CRLF** en todo el archivo, y
  el valor arrancando en la **columna 17** (163 líneas) salvo en `AGREGADOS`, que usa la
  **19** (6 líneas). El detalle es posicional, con 17 columnas de anchos fijos.
- **La gramática real del separador:** el ejemplo tiene un campo llamado
  `Residencia Fiscal` —con espacio DENTRO del nombre— y un `UsoCFDI` cuyo valor cae en la
  columna 13 en vez de la 19. Ninguna de las dos cosas encaja con "clave hasta el primer
  espacio" ni con "columna fija estricta", pero **ambas encajan con: clave, dos o más
  espacios, valor**. Se emite en la columna canónica (17/19, la del generador del PAC) y
  se asume que el parser tolera el resto.
- **Decisión de verificación:** una prueba **regenera la fila de detalle del ejemplo byte a
  byte** desde sus valores, y otra compara las 20 secciones y sus campos contra el archivo
  de referencia. Con una sola muestra, esa comparación es la única evidencia dura de que
  el layout está bien; si alguien toca los anchos, falla.
- **Codificación — punto abierto:** el ejemplo llegó **ya corrupto**: contiene 3 veces
  U+FFFD donde iban `Ó` y `ñ` («MENCI?N», «Campa?a»), señal de que el original no era UTF-8
  y alguien lo convirtió mal. Se asume **CP1252** (lo habitual en los PAC mexicanos),
  configurable con `TIMBRADO_ENCODING`. Si un carácter no cabe, el adaptador **falla con un
  error claro** en vez de escribir basura: mejor no exportar que mandar un nombre fiscal
  mutilado. **Confirmar con el proveedor antes de producción.**
- **Lo que el modelo todavía no puede llenar** (régimen fiscal del emisor y del receptor,
  ClaveProdServ, ClaveUnidad, UsoCFDI, serie, código postal de expedición, forma de pago
  SAT y los domicilios desglosados) se emite **vacío** y se reporta en
  `campos_faltantes()`, que viaja al frontend en la cabecera `X-Campos-Faltantes` y se
  pinta como advertencia. **No se inventan valores plausibles:** un ClaveProdServ
  equivocado produce un CFDI que timbra y está mal, que es peor que uno que no timbra.
  Las constantes que sí existen como catálogo (`ConstantesSistema`) se resuelven **solo si
  el grupo tiene UNA activa**: con varias, elegir es una decisión fiscal que nadie tomó.
- **Consecuencias:** el adaptador placeholder se **eliminó** — mantener un generador falso
  junto al real solo invita a exportar el equivocado. El formato queda cerrado en cuanto a
  estructura; lo que falta para timbrar de verdad son **campos del modelo de datos**, no
  del layout, y está listado en la ficha del módulo.

### ADR-049 — Una FK sin tipo explícito puede quedarse en `NullType` y devolver `str`
- **Estado:** aceptada · **Fecha:** 2026-08-25 (F2, tanda 5).
- **Contexto:** al generar el primer archivo contra la base REAL (no la de pruebas), el
  export reventó con `'str' object has no attribute 'hex'` al hacer
  `db.get(EmpresaFacturadora, factura.empresa_facturadora_id)`. La columna estaba declarada
  `Mapped[uuid.UUID]`, pero al inspeccionarla su tipo era **`NullType()`**: sin tipo, no hay
  procesador de resultado, y el valor vuelve de la base como `str` hexadecimal en vez de
  `uuid.UUID`.
- **Causa:** cuando una columna lleva `ForeignKey(...)`, SQLAlchemy **toma el tipo de la
  columna referida** en vez de la anotación. Si el módulo de esa tabla todavía no se
  importó cuando se define la clase, la resolución queda pendiente y el tipo se queda en
  `NullType`. F1 no lo sufre porque `orden_cliente.py` importa sus catálogos al inicio del
  módulo; los de F2 se importan DENTRO de las funciones (para evitar ciclos), así que al
  definir la clase las tablas referidas no existían todavía en el `MetaData`.
- **Por qué las pruebas no lo vieron:** insertan y leen en la MISMA sesión, así que los
  objetos salen del identity map con los `uuid.UUID` de Python que se les pasó — nunca
  hacen el viaje de ida y vuelta por la base. El bug solo aparece al leer una fila que
  escribió otro proceso, que es exactamente lo que hace producción.
- **Decisión:** **tipo EXPLÍCITO en toda columna con `ForeignKey`** (`mapped_column(Uuid(),
  ForeignKey(...))`), en las 16 FK de F2. Y una prueba que recorre las tablas del módulo y
  falla si alguna columna quedó en `NullType`, para que no vuelva a colarse.
- **Regla para módulos futuros:** es la misma familia que ADR-014, ADR-036 y ADR-045 —algo
  que funciona bajo un supuesto implícito (aquí, el orden de importación) y se rompe en
  silencio cuando ese supuesto cambia. Si una prueba solo escribe y lee en la misma sesión,
  **no está probando la serialización**: hay que forzar al menos una lectura desde la base.

[[Agregar aquí cada nueva decisión: ADR-050, ...]]
### ADR-043 — PDFs de Orden interna (servicio/programados/reales): reportlab, sin persistencia (F1)
- **Estado:** aceptada · **Fecha:** 2026-08-21 (F1).
- **Contexto:** el equipo pidió 3 PDFs descargables desde el detalle de "Órdenes internas"
  — "Orden de servicio" (2.1), "Horarios programados" (2.2) y "Horarios reales de
  transmisión" (2.3) — a partir de 3 documentos de referencia que comparten estructura de
  campos pero **no están en la propuesta ni en la especificación BD v2**: es una
  funcionalidad nueva, sin spec previa, aclarada con el equipo antes de programar
  (preguntas resueltas: fuente de la razón social/domicilio del encabezado, logo, momento
  de generación, librería).
- **Decisión:**
  1. **`reportlab`, no WeasyPrint.** WeasyPrint (HTML+CSS → PDF) se probó primero por
     mantenibilidad de plantilla, pero requiere Pango/GObject del sistema operativo —
     confirmado que **no funciona en Windows sin instalar el runtime de GTK3**, lo que
     habría bloqueado el desarrollo local de cualquier persona del equipo sin Docker.
     `reportlab` es puro Python (sin dependencias de sistema), se agregó a
     `pyproject.toml`/`uv.lock`, y NO requiere cambios al `Dockerfile`.
  2. **Generación al vuelo, sin guardar archivo.** A diferencia de los adjuntos de
     ADR-042 (subida real, snapshot fijo en S3), estos 3 PDFs se arman en cada `GET` con
     el estado ACTUAL de la `OrdenEstacion` (`app/modules/ordenes/orden_estacion_pdf.py`):
     más simple, y evita archivos obsoletos si la orden se corrige después. Endpoints:
     `GET /ordenes/estaciones/{id}/pdf/servicio|programados|reales` (permiso
     `ordenes:leer`), colgados del router de `orden_estacion.py` vía `router_pdf`.
  3. **Encabezado/pie dinámicos, sin logo de "OIR".** El nombre de empresa y domicilio que
     aparecen en cada PDF salen de `EmpresaFacturadora` (catálogo F0, vía
     `OrdenCliente.empresa_facturadora_id`) — NO es un texto fijo de Grupo Radio Centro:
     cambia según qué empresa facturadora tenga la orden. Sin logo de "OIR" (ese asset no
     existe en el repo); queda pendiente agregarlo cuando el equipo lo proporcione.
  4. **"Programados" y "Reales" están gateados por el estatus real de la OE**
     (`EstatusOrdenEstacion`, no el `EstadoOI` del frontend): el de programados rechaza con
     `DomainError` (400) si la OE sigue en `asignada` (2.2 no se ha capturado); el de
     reales, si no llegó a `cerrada` (2.3 no se ha capturado). El de "servicio" no tiene
     gate: siempre refleja el 2.1 (asignación), independiente de las etapas siguientes. El
     frontend (`OrdenEstacionDetailPanel.tsx`) oculta los botones de #2/#3 antes de tiempo
     como UX, pero el backend es quien realmente lo impide.
  5. **Las tablas de "Pedidos vs. Asignados" (programados) y "reales por día" leen
     `OrdenEstacionDia`/`Verificacion` completos, no los arreglos-excepción del frontend**
     (`horarios_programados`/`horarios_reales` en `types.ts` solo guardan los días que
     CAMBIARON, ver `fromApi.ts`) — el PDF necesita el detalle de TODOS los días, así que
     el backend consulta directo, no reutiliza esos adaptadores reducidos.
- **Consecuencias:** nueva dependencia de Python (`reportlab`) sin impacto en Docker;
  nuevo módulo `orden_estacion_pdf.py` con pruebas propias (`test_f1_06_ordenes_pdf.py`,
  SQLite) que verifican gating por estatus y que cada PDF se genera (`%PDF` + contenido);
  nuevo `frontend/src/modules/ordenes/adapters/pdfsApi.ts` (mismo patrón de descarga con
  nombre forzado que ADR-042). Pendiente de spec/negocio: logo de "OIR" y cualquier ajuste
  de formato una vez que el equipo revise el resultado visual.

### ADR-089 — Ajustes a ADR-043 tras revisión visual: logos, ubicación de botones y visor

> **Nota de renumeración:** esta entrada nació como "ADR-044", duplicando el número de la
> entrada de F2 "DOS claves de RBAC" (más arriba, y con muchas más referencias cruzadas
> vigentes en el código — se dejó esa como está). Renumerada aquí a 089 para no chocar.
- **Estado:** aceptada · **Fecha:** 2026-08-22 (F1).
- **Contexto:** el equipo revisó el resultado visual de ADR-043 contra el prototipo HTML
  aprobado (`docs/referencias/pantallas/Fase_1_-_Ordenes.html`) y pidió 3 correcciones.
- **Decisión:**
  1. **Logos reales, en una carpeta pensada para sustituirse sin tocar código.**
     `app/assets/logos/{oir,grc}.{jpg|png}` (ver README ahí) — el backend los busca por
     nombre fijo con `_ruta_logo()`; si no existe el archivo, el PDF se genera igual, sin
     ese logo (nunca falla por esto). Los 2 archivos iniciales se extrayeron de las
     imágenes ya incrustadas en el prototipo HTML aprobado (`LOGO_OIR_SVG`/`LOGO_GRC_SVG`,
     ambas JPEG pese al nombre). El encabezado de los 3 PDFs (`_encabezado()`) ahora es
     una tabla de 3 columnas: logo OIR (izquierda) · razón social/subtítulo (centro,
     dinámico desde `EmpresaFacturadora`, sin cambios respecto a ADR-043) · logo GRC
     (derecha) — igual a la cabecera del prototipo.
  2. **Los 3 botones de PDF NO son parte de "Documentos".** No existe una sección
     "Documentos" en el detalle de Orden interna (a diferencia de Orden del cliente,
     ADR-042) — los botones viven en la barra de acciones inferior (`.df`), agrupados a
     la izquierda (`margin-right: auto`) mientras los botones de transición de etapa
     (capturar programados/reales, ver verificación) quedan a la derecha — mismo layout
     que el prototipo (`.df` con `style="...margin-right:auto"` en
     `Fase_1_-_Ordenes.html`).
  3. **Visor de PDF en vez de descarga forzada.** `previsualizarPdfOrdenEstacion()`
     (`pdfsApi.ts`) reemplaza a `descargarPdfOrdenEstacion()`: abre una pestaña nueva con
     el PDF incrustado (`<embed type="application/pdf">`) y una barra inferior fija
     "Vista previa del PDF · listo para imprimir o guardar" con botones "Imprimir /
     Guardar PDF" (`window.print()`) y "Cerrar" (`window.close()`) — mismo patrón que
     `_pdfWindow()`/`_pdfPrintBar()` del prototipo aprobado, en vez de forzar un
     `<a download>` como con los adjuntos de ADR-042 (ahí sí se quiere forzar el nombre
     de archivo; aquí se quiere previsualizar antes de decidir imprimir/guardar).
- **Consecuencias:** nueva carpeta versionada `backend/app/assets/logos/` (con README);
  `orden_estacion_pdf.py` gana `_ruta_logo()`/`_logo_flowable()`/`_encabezado()`;
  `OrdenEstacionDetailPanel.tsx` ya no tiene sección "Documentos", los 3 botones se
  movieron al footer; `pdfsApi.ts` cambia su única función exportada. Pruebas de
  `OrdenEstacionDetailPanel.test.tsx` actualizadas al nuevo nombre/firma de función.

### ADR-050 — Correcciones puntuales de encabezado/formato por PDF, contra sus referencias reales
- **Estado:** aceptada · **Fecha:** 2026-08-26/27 (F1).
- **Contexto:** el equipo comparó cada uno de los 3 PDFs de Orden interna contra un PDF de
  referencia real (no el prototipo HTML de ADR-089) y encontró varias diferencias, cada
  una acotada a un solo reporte:
  1. **"Horarios programados" (2.2):** `_encabezado()` siempre pone el nombre de la
     empresa grande arriba y el título del reporte chico debajo; en la referencia de
     "programados" es al revés — título del reporte grande arriba, empresa chica debajo.
  2. **"Horarios reales" (2.3):** su referencia no lleva el logo de Radio Centro (derecha),
     solo el de OIR (izquierda) — a diferencia de servicio y programados, que sí lo llevan.
  3. **"Orden de servicio" (2.1):** su referencia lleva un marco completo (recuadro)
     alrededor de estación/plaza + campos + tabla de días; la etiqueta "Observaciones:" va
     en rojo; y el pie (dirección + fecha de generación) va justificado a la izquierda, no
     a la derecha.
  4. **"Horarios programados" (2.2), segunda ronda:** en su referencia los logos van en su
     propio renglón, ARRIBA del título (no centrados verticalmente junto a él); los
     campos (Cliente/Campaña/No. de Orden/Estación/etc.) van en líneas de texto corridas
     con etiqueta en negro (no gris, no en el formato de 2 columnas de `_campo()`) y
     agrupados distinto: una línea por Cliente y por Campaña, una línea combinando
     No. de Orden + Duración + Periodo, y una última con Estación/Ciudad a la izquierda y
     Total Spots empujado al margen derecho.
  5. **"Horarios reales" (2.3), segunda ronda:** su referencia lleva los campos en
     negritas (etiqueta Y valor, no solo la etiqueta como en el resto de "Observaciones:"
     de servicio) y en mayúsculas; la tabla de días NO lleva cuadrícula ni fondo de
     encabezado (`_GRID` sí los lleva) — solo una línea bajo los encabezados de columna;
     la columna de numeración pierde su encabezado "#" (queda en blanco, igual que la
     referencia); y el pie con la fecha de generación (`_generado_el()`) se quita por
     completo — la referencia no lo lleva.
  6. **"Orden de servicio" (2.1), tercera ronda:** el recuadro de estación/plaza
     (`tabla_estacion_plaza`) llevaba su propio `GRID` ADEMÁS del marco exterior — se ve
     como doble borde; la referencia solo tiene el marco exterior ahí. Además, "Horario de
     transmisión", "Observaciones:", "Facturar al término..." y el pie (dirección + fecha)
     debían quedar DENTRO del mismo marco (al corregirlo en la ronda 3 del ADR quedaron
     fuera por alcance no aclarado en ese momento; el equipo confirmó después que sí van
     adentro).
  7. **"Horarios reales" (2.3), tercera ronda:** el logo de OIR también debía ir arriba
     del título, igual que ya se corrigió en "programados" (punto 4). El equipo confirmó
     explícitamente que el orden título/empresa de "reales" (punto 2: empresa grande,
     título chico) se queda IGUAL por ahora — no se corrige junto con esto.
- **Decisión:** `_encabezado()` gana 3 parámetros opcionales, cada uno con default que
  preserva el comportamiento de ADR-089 para los reportes no corregidos:
  `subtitulo_primero: bool = False` (usado solo por `generar_pdf_programados()`),
  `logo_grc: bool = True` (`generar_pdf_reales()` lo llama con `logo_grc=False`) y
  `logos_arriba: bool = False` (`generar_pdf_programados()` Y `generar_pdf_reales()` lo
  llaman con `logos_arriba=True` — servicio es el único que queda con logos centrados
  junto al título). `logos_arriba=True` cambia la tabla de 1 renglón a 2: logos solos
  arriba, título/subtítulo centrados abajo. Para "servicio": nuevo `TableStyle` `_MARCO`
  (un `BOX` envolviendo un único `Table` de 1 celda que anida estación/plaza + campos +
  título "Periodo de Transmisión" + tabla de días + horario de transmisión +
  observaciones + "Facturar al término..." + pie — TODO el contenido del reporte queda
  dentro de un solo marco; mismo truco de "celda con lista de flowables" que
  `_encabezado()`); `tabla_estacion_plaza` pierde su `GRID` propio (ya no hay doble
  borde); nuevo estilo `_PIE_IZQUIERDA` (idéntico a `_PIE` salvo `alignment=TA_LEFT`),
  usado solo en el pie de "servicio"; "Observaciones:" ahora usa `<font color="red">` en
  el `Paragraph`. Para
  "programados": nuevo estilo `_CAMPO_LINEA` (negro, sin el par etiqueta-gris/valor-negro
  de `_campo()`) reemplaza la tabla 2×4 de campos por líneas de `Paragraph` + una tabla de
  2 columnas solo para la fila Estación/Total Spots (la única que necesita alineación
  derecha). Para "reales": nuevo helper `_campo_negrita()` (etiqueta+valor en negritas,
  con `:` explícito) reemplaza `_campo()`; nuevo `TableStyle` `_TABLA_SIN_MARCO`
  (`LINEBELOW` solo en el encabezado, sin `GRID` ni `BACKGROUND`) reemplaza `_GRID` en la
  tabla de días; se agrega `VALIGN: TOP` a la tabla de campos (antes heredaba el `BOTTOM`
  por defecto de reportlab, que desalineaba las etiquetas cuando "Periodo" ocupaba más de
  una línea); se quita el `Paragraph(_generado_el(), _PIE)` final.
- **Consecuencias:** cambios acotados a `orden_estacion_pdf.py`; sin cambios de API ni de
  tests existentes (los 5 tests de `test_f1_06_ordenes_pdf.py` solo verifican `%PDF` +
  gating por estatus, no el layout visual — verificación visual hecha manualmente por
  render a PNG). Si aparecen más diferencias puntuales entre estos 3 PDFs y sus
  referencias reales, el patrón es el mismo: un parámetro/estilo opcional con default =
  comportamiento actual, acotado al reporte que lo pide.

### ADR-051 — "Registrar timbrado" pasa de modal roto a formulario de pantalla completa (F2)
- **Estado:** aceptada · **Fecha:** 2026-08-28 (F2).
- **Contexto:** el equipo reportó que la pantalla de "Registrar timbrado" (captura de la
  respuesta del PAC externo) se veía mal comparada con el prototipo aprobado
  (`Fase_2_-_Facturacion.html`). Causa raíz: `TimbrarDialog.tsx` usaba clases CSS que
  nunca existieron en `theme.css` (`.fg`/`.in`/`.req`, restos de una convención distinta a
  la del resto del sistema — `.fl`/`.fi`/`.fl-required`), quedando sin estilo alguno; era
  además un `Dialog` chico de PrimeReact (460px) superpuesto a la pantalla en vez del
  patrón "form full-screen" que el propio `frontend/CLAUDE.md` reserva para estos flujos;
  y solo capturaba folio fiscal + fecha, sin los campos de XML/PDF que `TimbrarInput` (el
  tipo) ya declaraba opcionalmente desde antes — nunca se habían conectado a un campo real
  del formulario.
- **Decisión:**
  1. `TimbrarDialog.tsx` se reemplaza por `RegistrarTimbradoForm.tsx`: mismo patrón que el
     resto de formularios largos (`cat-header` + `.form-card`), ya no un `Dialog` de
     PrimeReact. `FacturasClientePage.tsx` lo monta con un tercer valor de `modo`
     (`"timbrar"`, junto a `"view"`/`"new"`) en vez del booleano `dialogoTimbrar` — mismo
     slot del panel de detalle que ya usaba `modo === "new"` para `FacturaClienteForm`.
  2. Nuevo banner reutilizable `.info-banner`/`.info-banner-title`/`.info-banner-msg`
     (morado) en `theme.css`, para cualquier pantalla que capture la respuesta de un
     sistema externo — hoy solo lo usa esta, pero no es específico de timbrado.
  3. **XML y PDF ahora se pueden cargar de verdad.** El backend YA tenía el endpoint
     genérico `POST /facturacion/adjuntos` (`backend/app/modules/facturacion/adjuntos.py`,
     tipos `cfdi_xml`/`cfdi_pdf`) desde antes — nunca se había conectado un componente de
     frontend a él. Se agregan `adjuntosFacturacionApi` (en `facturacion/api.ts`, mismo
     patrón que `ordenes/adapters/adjuntosApi.ts` de F1) y
     `AdjuntoFacturaInput.tsx` (gemelo de `AdjuntoOrdenInput.tsx`), más
     `facturacion/constants.ts` (extensiones/tamaño máximo, alineado con
     `EXTENSIONES_ADJUNTO_FACTURACION` del backend). **Se dejan opcionales** (no
     bloquean el envío): el prototipo los marca obligatorios, pero endurecer esa regla es
     una decisión de negocio aparte que nadie pidió en este fix — antes ni siquiera
     existían, así que no hay regresión de estricto a opcional.
  4. El campo "Serie / certificado (opcional)" del prototipo **no se agregó** en esta
     ronda: no existía columna para eso en `FacturaCliente`. **Actualización del mismo
     día:** el equipo pidió explícitamente agregarlo de verdad (ver más abajo).
  5. `AdjuntoFacturaInput` usa la caja `.dropzone` (nueva, `theme.css`): un `<label>` que
     envuelve un `<input type="file">` oculto, para que TODA la caja punteada sea
     clickeable con ícono + texto — igual que el prototipo, pero con subida real.
- **Consecuencias:** `TimbrarInput.xml_path`/`pdf_path` (ya declarados) ahora sí se pueden
  poblar desde la UI. Sin cambios de API/schema backend en esta ronda. 2 pruebas nuevas en
  `FacturasClientePage.test.tsx` cubren el flujo completo (folio+fecha confirman timbrado;
  folio vacío bloquea). Si más adelante se decide volver XML/PDF obligatorios, es un
  `if (!xmlPath || !pdfPath)` en `RegistrarTimbradoForm.confirmar()`, sin tocar el backend.
- **Actualización (2026-08-28, misma tarde):** el equipo revisó de nuevo la pantalla
  contra el prototipo y pidió el campo "Serie / certificado" persistido de verdad (no solo
  visual) — a diferencia de XML/PDF, aquí sí se optó por el cambio de esquema:
  - Nueva columna `factura_cliente.serie_timbrado` NVARCHAR(50) NULL — migración
    `4f2e15c90f71` (down_revision `3e57e45d24cb`). Texto libre nullable, sin catálogo
    propio (misma familia de desviación aditiva que `layout_factura`/`metodo_pago_clave`
    de la migración F2 original). **Pendiente de aplicar a RDS**: la instancia
    `devapps...` no era alcanzable en el momento de este cambio (timeout de red/TCP en
    el puerto 1433, verificado con `Test-NetConnection` — no es un bug de la migración
    ni del código); el modelo/schema ya están actualizados, pero la tabla real de
    desarrollo NO tiene la columna todavía hasta que alguien corra
    `alembic upgrade head` con conectividad a RDS.
  - `TimbrarIn`/`FacturaClienteRead` (backend) y `TimbrarInput`/`FacturaCliente`
    (frontend, `types.ts`) ganan `serie_timbrado: str | None`. `RegistrarTimbradoForm`
    lo captura junto a "Fecha de timbrado"; el detalle de la factura lo muestra en
    "Datos del timbrado" junto a la fecha.

### ADR-052 — Mismo bug de clases CSS inexistentes en los 3 formularios cortos de F2
- **Estado:** aceptada · **Fecha:** 2026-08-28 (F2).
- **Contexto:** el equipo reportó que "Nueva factura de afiliado" se veía sin estilo
  (comparado contra `FacturaClienteForm`, la pantalla "buena" de referencia). Causa raíz:
  mismo patrón exacto de ADR-051 — `FacturaAfiliadoForm.tsx` usaba clases que nunca
  existieron en `theme.css` (`.fg`/`.in`/`.req`/`.fh`/`.fa`/`.form`). Al buscar el mismo
  patrón se encontraron 2 formularios más con la idéntica falla:
  `FacturaAgenciaForm.tsx` y `CostoForm.tsx` — se corrigieron los 3 juntos (confirmado con
  el equipo antes de tocarlos).
- **Decisión:** los 3 pasan al mismo patrón que ya usa `FacturaClienteForm` (la pantalla
  de referencia) y el resto del sistema: `.form-card` envolviendo los campos, `.fl`/
  `.fl-required`/`.fi`/`.fsel` para etiquetas y controles, `.r2` para pares en una fila,
  `.derivado-hint` para texto de ayuda bajo un campo (en vez de `.fh`), y `.df` para el pie
  de botones (en vez de `.fa`). El encabezado `.dh`/`.dh-name`/`.dh-sub` SÍ estaba bien
  estilizado desde antes — se conserva tal cual. Los 3 formularios ahora envuelven su
  `<form>` en un flex-column (`display:flex;flexDirection:column;height:100%`) con
  `.dh`/`.db`/`.db` scrollable/`.df`, igual que la vista de detalle de la propia pantalla
  (antes el `<form>` no tenía scroll propio dentro del panel de 420px de
  `ListDetailLayout`, arriesgando contenido cortado en formularios largos).
  `FacturaClienteForm.tsx` también tenía el mismo defecto en su encabezado de `<form>`
  (`className="form"`, sin efecto) y su pie (`className="fa"`, sin efecto) — se limpian
  ahí también (`.fa`→`.df`) para que la pantalla de referencia deje de tener el mismo
  hueco, aunque no se había reportado.
- **Consecuencias:** cambio puramente visual (mismas validaciones Zod, mismos
  `register()`, mismos handlers) en 4 archivos. Sin pruebas nuevas: no existían pruebas
  de estos 3 formularios antes del cambio (solo `FacturasClientePage.test.tsx` cubre F2), y
  no se tocó lógica que ameritara agregarlas ahora. Si aparece un cuarto formulario con
  este patrón viejo, es la misma receta.

### ADR-053 — "Generar factura desde orden cerrada" navega a la bandeja en vez de abrir un alta duplicada (F2)
- **Estado:** aceptada · **Fecha:** 2026-08-28 (F2).
- **Contexto:** el botón "+ Generar factura desde orden cerrada" en «Facturas al
  cliente» abría `FacturaClienteForm` embebido en el propio panel de detalle de esa
  pantalla, SIN pedir la orden a facturar (no hay selección posible ahí). Ya existía
  una bandeja dedicada y correcta para esto — «Listas para facturar»
  (`ListasParaFacturarPage`) — con una tarjeta por orden elegible y su propio botón
  "Generar factura →" que sí fija la orden antes de mostrar el formulario. El botón
  del header duplicaba el flujo mal (sin orden) y además quedaba siempre habilitado,
  aunque ya no hubiera nada pendiente de facturar.
- **Decisión:**
  1. Se elimina por completo la rama `modo === "new"` de `FacturasClientePage.tsx`
     (y con ella `crear`/`onCrear`/`submitError`, que solo existían para ese alta
     embebida). El único punto de alta de una `FacturaCliente` vuelve a ser
     `ListasParaFacturarPage`, tal como documenta su propio comentario de cabecera
     ("El alta REUTILIZA `FacturaClienteForm`... no hay un segundo formulario que
     mantener en paralelo") — la duplicidad era justo lo que ese comentario decía
     que no debía existir.
  2. El botón ahora navega a la sección «Listas para facturar» del mismo explorador,
     en vez de abrir nada localmente. Como `facturacionRegistry`/
     `FacturacionExplorerPage` (a diferencia del patrón `Nav`/callbacks de F1) no
     tenían forma de que una sección le pidiera al explorador cambiar de sección, se
     agrega `FacturacionEntry.render?: (nav: { goTo: (key) => void }) => ReactNode` —
     compatible hacia atrás porque JS ignora el argumento en las entradas que siguen
     usando `() => <X/>`. `FacturacionExplorerPage` pasa `{ goTo: setActiveKey }`, y
     solo la entrada `facturas_cliente` lo usa hoy, inyectando
     `onIrAListasParaFacturar={() => nav.goTo("listas_para_facturar")}` en
     `FacturasClientePage`.
  3. El botón se inhabilita cuando no queda ninguna orden por facturar, usando el
     mismo total que ya expone `useOrdenesPorFacturar({ page: 1, size: 1 })` (la
     misma consulta que alimenta el contador `listas_para_facturar` del sidebar).
- **Consecuencias:** una sola vía de alta para `FacturaCliente`, sin pantallas
  huérfanas. El mecanismo `goTo` queda disponible para cualquier otra sección de F2
  que necesite el mismo salto en el futuro, sin tener que migrar todo el módulo al
  patrón `Nav` de F1. Pruebas nuevas en `FacturasClientePage.test.tsx`: el botón
  llama a `onIrAListasParaFacturar` en vez de abrir un formulario, y se inhabilita
  cuando `ordenesPorFacturar` reporta `total: 0`.

### ADR-054 — Se oculta el campo "Layout de factura" (texto libre, sin catálogo real) del alta y del detalle (F2)
- **Estado:** aceptada · **Fecha:** 2026-08-31 (F2).
- **Contexto:** el campo `layout_factura` es texto libre sin ningún catálogo ni
  validación detrás — ya estaba anotado como pendiente en
  `docs/modulos/f2-facturacion/f2-facturacion.md` ("Catálogo `LayoutFactura` real,
  si el negocio termina necesitando más de una plantilla"). El equipo reportó que en
  la pantalla se ve como un input abierto sin guía (captura de ejemplo con texto sin
  sentido), y pidió ocultarlo.
- **Decisión:** se retira de la UI en los dos lugares donde aparecía —
  `FacturaClienteForm.tsx` (input de captura, y su entrada en el `schema` de Zod) y
  el detalle de `FacturasClientePage.tsx` (línea de solo lectura "Layout")— dejando
  "Método de pago" como bloque de ancho completo en ambos (ya no comparte `.r2` con
  Layout). El campo NO se borra del modelo ni de los tipos (`FacturaCliente`,
  `FacturaClienteCreate` en `types.ts`): sigue siendo `layout_factura: string | null`
  en el backend, por si el negocio define su catálogo real más adelante — solo se
  deja de capturar y de mostrar mientras tanto.
- **Consecuencias:** ninguna factura nueva llevará `layout_factura` capturado desde
  el front (queda `null`, como ya pasaba con la mayoría de las existentes). Si el
  negocio define el catálogo real, se vuelve a exponer con un `<select>` en vez de
  reintroducir el `<input>` de texto libre.

### ADR-055 — Se agrega el folio de la OrdenCliente al detalle de "Facturas al cliente" (F2)
- **Estado:** aceptada · **Fecha:** 2026-08-31 (F2).
- **Contexto:** el equipo comparó el detalle de una factura contra la pantalla
  aprobada y notó que faltaba el folio de la `OrdenCliente` de origen (p. ej.
  "OC-2025-0041") como badge en el encabezado, junto al estado y la razón social. El
  dato existe (`FacturaCliente.orden_id`), pero `FacturaClienteRead` no lo exponía:
  solo el número de PEDIDO del cliente (`numero_pedido`, texto libre capturado a
  mano) aparecía en el cuerpo del detalle, y ninguno de los dos es lo mismo que el
  folio interno de la orden.
- **Decisión:** se agrega `folio_orden: str | None` a `FacturaClienteRead`,
  DENORMALIZADO con el mismo criterio ya usado para `empresa_facturadora`: resuelto
  por el servicio, nunca una columna ni una relación del ORM.
  - `list()`/`get()` lo resuelven en una sola consulta por página/registro
    (`_folios_orden`), igual que `_nombres_emisoras`.
  - A diferencia de `empresa_facturadora` (que hoy solo se resuelve en `list()`/
    `get()`, no en las transiciones), `folio_orden` SÍ se resuelve también tras
    `crear`, `actualizar`, `enviar_a_timbrado`, `timbrar`, `entregar` y `cancelar`
    (`_con_folio_orden`, una consulta por registro) — porque el frontend reemplaza
    el detalle en pantalla con la respuesta de cada una de esas mutaciones
    (`setSelected(await accion())`), y sin este paso el badge desaparecería después
    de cada acción hasta volver a seleccionar la factura desde la lista. No se
    corrigió el mismo hueco preexistente en `empresa_facturadora` por no ser parte
    de lo reportado ni visible hoy en el detalle.
  - Frontend: `FacturaCliente.folio_orden` nuevo en `types.ts`; badge
    `<span className="badge b-blue mono">` en el header de
    `FacturasClientePage.tsx`, mismo patrón que `IncidenciaDetailPanel.tsx` usa para
    el folio de `OrdenEstacion`. Se omite si la orden no existe (dato huérfano).
- **Consecuencias:** una consulta adicional por página en la lista (mismo costo que
  ya paga `empresa_facturadora`) y una consulta adicional en cada transición de
  estado. Pruebas nuevas: backend (`test_f2_01_facturacion_lectura.py`,
  `test_f2_02_facturacion_escritura.py`) y frontend (`FacturasClientePage.test.tsx`).

### ADR-057 — Se quita la fecha/hora de generación de los pies de "servicio"/"programados" y se corrige el encimado de texto en "reales" (F1)

> **Nota de renumeración:** esta entrada nació como "ADR-056", pero ADR-058 (más abajo)
> y `orden_estacion_pdf.py` ya la citaban como "ADR-057" — una inconsistencia interna de
> UN solo número, no un choque con otra entrada distinta. Se corrige aquí al número que
> ya usaba la mayoría de las citas cruzadas (058's propio texto + 2 comentarios de
> código); el archivo de pruebas tenía el mismo "056" y también se corrigió.
- **Estado:** aceptada · **Fecha:** 2026-08-31 (F1).
- **Contexto:** el equipo pidió quitar del pie de los 3 PDFs de Orden interna
  (servicio/programados/reales) la fecha/hora de generación (`"26/agosto/2026
  5:17 pm"`), y comparó "reales" contra un ejemplo con una descripción larga
  ("ZAPATOS DE ALTA CALIDAD HECHOS A MANO...") donde el texto de DESCRIPCION se
  encimaba con la columna EMISORA. Al revisar el código: **"reales" ya NO llevaba
  esa fecha** — se había quitado en ADR-050 punto 5 (la captura que compartió el
  equipo para "reales" era de antes de ese ADR, o de otra fuente; verificado en
  vivo generando el PDF desde el backend corriendo). Solo "servicio" y
  "programados" la llevaban todavía.
- **Decisión:**
  1. Se elimina `_generado_el()` por completo (ya no tiene ningún llamador). Pie de
     "servicio": era `f"{direccion} : {_generado_el()}"` → queda solo `direccion`
     (se conserva el domicilio, que sí es información útil del emisor; se quita
     únicamente la fecha y el separador `" : "`). Pie de "programados": el
     `Paragraph(_generado_el(), _PIE)` no tenía más contenido que la fecha → se
     quita la línea completa (el reporte ya no lleva pie).
  2. **Causa raíz del encimado en "reales":** sus filas de tabla pasaban
     DESCRIPCION/EMISORA como `str` plano dentro de una celda de `Table` de
     reportlab — a diferencia de "programados" (`_fila_dia_programado`, que ya
     envolvía cada celda en `Paragraph`), un `str` plano **no hace word-wrap**
     dentro de `colWidths`: si el texto es más largo que la columna, se sale y se
     encima con la columna vecina. Se agrega el estilo `_FILA_REALES` y ambas
     celdas se envuelven en `Paragraph(..., _FILA_REALES)`, igual que ya hacía
     "programados". Adicionalmente se aprovechan ~2cm de ancho que la tabla dejaba
     sin usar (`colWidths` sumaba 16cm contra ~18cm de `_ANCHO_DISPONIBLE`):
     DESCRIPCION pasa de 5.5cm a 6.8cm y EMISORA de 2.4cm a 2.9cm, para que el
     wrap ocurra con menos frecuencia.
  3. Se quita el import `datetime` (ya sin uso en el archivo).
  4. **Actualización (misma fecha): el recuadro con la información queda centrado
     verticalmente en la hoja, en los 3 reportes.** El equipo comparó contra un
     PDF de referencia real donde el contenido no arranca pegado al margen
     superior, sino con espacio en blanco arriba y abajo en proporción similar.
     `_build()` (única función que arma el documento final para los 3 reportes)
     ahora mide el alto real del contenido con `_altura_contenido()` —llamando
     `.wrap(ancho, alto_holgado)` sobre cada flowable, la forma estándar de
     reportlab de medir sin dibujar— y antepone un `Spacer` con la mitad del
     espacio sobrante (`(alto_disponible - alto_contenido) / 2`) para que el
     contenido quede centrado en vez de pegado arriba. Si el contenido no cabe en
     una hoja, el relleno calculado es `0` (`max(0, ...)`) y el documento fluye y
     pagina exactamente como antes — el centrado nunca puede producir un espacio
     negativo ni romper un reporte largo.
  5. **Además, "Orden de servicio" recupera un recuadro con borde para la fila de
     identificación estación/plaza** (p. ej. "XHMT-FM" / "Monterrey"), contra la
     misma referencia. **Esto no es el mismo "doble borde" que ADR-050 punto 6
     eliminó**: ahí el problema era la `GRID` de `tabla_dias` duplicando el marco
     exterior; aquí es un borde nuevo, propio de `tabla_estacion_plaza`, separado
     del resto de los campos — confirmado con el equipo antes de tocarlo
     (`AskUserQuestion`: recuadro con borde vs. línea vs. fondo sombreado).
     **Corrección el mismo día (dos rondas):** al verlo generado, el equipo pidió
     afinarlo — NO las 4 líneas de un recuadro propio, solo una `LINEBELOW`
     separando la fila de estación/plaza del resto de los campos. Primer intento:
     `tabla_estacion_plaza` seguía usando `_ANCHO_MARCO_INTERNO` (el ancho ya
     reducido por el padding de 8pt de `_MARCO`, ADR-058), así que la línea quedaba
     inset 8pt de cada lado — no tocaba los bordes del marco. El equipo lo notó
     ("la línea de abajo debe estar completa") y se corrigió de raíz: `_MARCO` pasa
     de 1 fila a 2 (`[[tabla_estacion_plaza], [contenido_marco]]`), con padding
     DISTINTO por fila — la fila 0 (estación/plaza) con
     `LEFTPADDING`/`RIGHTPADDING`/`TOPPADDING`/`BOTTOMPADDING` = 0 y
     `tabla_estacion_plaza` dimensionada al `_ANCHO_DISPONIBLE` completo (no ya
     `_ANCHO_MARCO_INTERNO`), y la fila 1 con el padding de 8pt original de
     siempre. Así la línea llega exactamente a los bordes izquierdo/derecho del
     marco exterior, sin hueco, y el resto del contenido conserva su margen interno
     de siempre.
  6. **Corrección posterior: se revierte el centrado vertical del punto 4.** El
     usuario reportó que, con contenido corto (p. ej. una orden de un solo día),
     el `Spacer` de relleno dejaba un espacio en blanco demasiado grande arriba
     — casi un tercio de la hoja — y pidió que el contenido de los 3 reportes
     arranque siempre pegado al margen superior. `_build()` vuelve a
     `doc.build(elementos)` sin el `Spacer` antepuesto; se elimina
     `_altura_contenido()` (ya sin uso). Sigue aplicando igual a los 3 reportes,
     porque `_build()` sigue siendo la única función que arma el documento final
     para los 3.
- **Consecuencias:** cambios acotados a `orden_estacion_pdf.py`. Sin cambios de API;
  `test_f1_06_ordenes_pdf.py` gana 1 prueba (6/6 en verde) que cubre que "reales"
  no truena con una descripción larga (el wrap en sí se verificó visualmente, ver
  abajo). El centrado y el recuadro de "servicio" se verificaron generando los 3
  PDFs contra el backend corriendo, con órdenes de 1 y de 2 días (para confirmar
  que el centrado se recalcula según el contenido real, no un valor fijo) y con
  una descripción/nombre de estación deliberadamente largos para el wrap de
  "reales" (no forma parte de la siembra de datos).

### ADR-058 — La columna derecha de "servicio" y "reales" queda justificada a la derecha, ocupando todo el ancho del recuadro (F1)
- **Estado:** aceptada · **Fecha:** 2026-08-31 (F1).
- **Contexto:** contra la misma referencia real de ADR-057, el equipo pidió que la
  información de los 3 reportes se distribuya "justificada a la izquierda, en
  medio y a la derecha": en la referencia, cada fila de campos tiene 4 zonas
  (etiqueta-izquierda, valor-izquierda, etiqueta-derecha, valor MUY a la derecha,
  pegado al borde del recuadro) — nuestros `tabla_campos` (servicio) y su
  equivalente en "reales" sumaban un ancho de columnas menor al disponible
  (16cm de 17.4/18cm) y el valor derecho quedaba alineado a la izquierda, pegado a
  su etiqueta en vez de ir al borde derecho.
- **Decisión:**
  1. Nuevo ancho de referencia `_ANCHO_MARCO_INTERNO = _ANCHO_DISPONIBLE - 16`
     (resta los 8pt de `LEFTPADDING`/`RIGHTPADDING` que `_MARCO` le pone a su
     única celda — el ancho real que le queda a lo que va DENTRO del marco de
     "servicio", no `_ANCHO_DISPONIBLE` completo). `tabla_estacion_plaza` y
     `tabla_campos` (servicio) pasan sus `colWidths` fijos a
     `_proporciones(_ANCHO_MARCO_INTERNO, [...])` (mismo helper que ya usaba
     "programados" desde ADR-050), manteniendo la proporción original entre
     columnas pero ocupando el ancho completo. La tabla de campos de "reales" (que
     no vive dentro de un marco) hace lo mismo con `_ANCHO_DISPONIBLE` directo.
  2. Nuevos estilos `_VALOR_DER`/`_CAMPO_NEGRITA_DER` (`parent` + `alignment=TA_RIGHT`)
     y sus helpers `_campo_der()`/`_campo_negrita_der()`, usados SOLO para los
     valores de la columna derecha (Duración/Total de Spots/Precio Unitario/Total
     de Días/Importe/I.V.A./Total en servicio; Periodo/Tipo de medio/Total spots
     reales en reales) — la columna izquierda conserva `_campo()`/`_campo_negrita()`
     tal cual, alineada a la izquierda.
  3. "Programados" no cambia: su fila Estación/Total Spots ya usaba
     `colWidths=[0.7, 0.3]*_ANCHO_DISPONIBLE` + `_CAMPO_LINEA_DER` desde ADR-050 —
     ya ocupaba el 100% del ancho con el valor derecho justificado a la derecha,
     así que ya cumplía lo pedido.
- **Consecuencias:** cambios acotados a `orden_estacion_pdf.py`, sin tocar
  `_campo()`/`_campo_negrita()` originales (las columnas izquierdas de ambos
  reportes siguen igual). Sin cambios de API ni de tests (175/175 en verde);
  verificado visualmente regenerando "servicio" y "reales" contra el backend
  corriendo.

### ADR-059 — Domicilio estructurado con autocompletado por código postal (Anunciante, EmpresaFacturadora) (F0)
- **Estado:** aceptada · **Fecha:** 2026-08-31 (F0).
- **Contexto:** el equipo pidió dejar de capturar la dirección de Anunciante y
  EmpresaFacturadora como texto libre (`localizacion`/`direccion_empresa`) y en su lugar
  capturarla con 10 campos estructurados — los mismos que usan los grupos
  `ExEmisorDomFiscal`/`ExReceptorDomFiscal` del layout del PAC (V40, ver
  `adapter_pac_v40.py`): Calle, No. exterior, No. interior, Colonia, Localidad,
  Referencia, Municipio, Estado, País, Código Postal — con el código postal
  autocompletando el resto (colonia, municipio, estado, ciudad) y **siempre** con la
  posibilidad de corregir cualquier campo a mano. El motivo explícito: esto alimentará
  más adelante el llenado real de esos 2 grupos del archivo plano (hoy 2 de los "9
  campos faltantes" que quedaron documentados y diferidos — investigación previa de
  la sesión).
- **Decisión:**
  1. **Fuente del CP: catálogo SEPOMEX propio, sembrado en la BD** (no una API externa
     en vivo) — decisión explícita del equipo tras comparar ambas opciones: sin
     dependencia externa en producción, sin costo ni límite de consultas, alineado al
     principio de "catálogos como fuente única" del proyecto. Se usa el catálogo
     oficial de Correos de México (abril 2016, 145,908 filas), obtenido de
     <https://github.com/redrbrt/sepomex-zip-codes> (dato público de gobierno,
     redistribuido en CSV limpio) — commiteado en
     `backend/app/data/sepomex_codigos_postales.csv` (ver su propio README).
     **Cuidado detectado y corregido al cargarlo:** el CSV pierde el cero a la
     izquierda de los CP de Ciudad de México que empiezan en "0" (p. ej. "06700" llega
     como "6700") — se restaura con `.zfill(5)` en el script de carga.
  2. **Nuevo catálogo de SOLO LECTURA `AsentamientoPostal`** (tabla
     `asentamiento_postal`, módulo `backend/app/modules/catalogos/codigo_postal.py`):
     sin alta/edición/baja por API (nadie lo captura a mano), un único endpoint
     `GET /catalogos/codigos-postales/{cp}` (permiso `catalogos:leer`) que devuelve
     TODAS las colonias de ese CP — puede haber varias, y el front las ofrece para
     elegir. Índice no-único en `codigo_postal` (145,908 filas, muchas comparten CP).
     Se siembra con `backend/scripts/cargar_codigos_postales.py` (NO es una migración:
     demasiadas filas para vivir en un `upgrade()` de Alembic) — idempotente por
     reemplazo completo (borra todo y recarga desde el CSV), para poder refrescar el
     catálogo sin escribir una migración nueva cada vez.
  3. **10 columnas nuevas, nullable, en `Anunciante` y `EmpresaFacturadora`** (mismas
     en ambas: `calle`, `numero_exterior`, `numero_interior`, `colonia`, `localidad`,
     `referencia_domicilio`, `municipio`, `estado`, `pais` (default `"MEX"`),
     `codigo_postal`) — **desviación aditiva aprobada** respecto a la spec BD v2 (que
     define esos 2 campos como texto libre único), mismo criterio que
     `layout_factura`/`metodo_pago_clave` en F2. `referencia_domicilio` (no
     `referencia`, para no chocar con `referencia_anunciante`, un campo YA existente
     y de otro concepto — nota interna, no del domicilio). **`localizacion`/
     `direccion_empresa` (legacy) se conservan intactos**, sin migrar/backfillear su
     contenido a los campos nuevos: no se pierde lo ya capturado, pero la captura real
     desde ahora es 100% con los campos estructurados. Ambas migraciones son
     aditivas (tabla nueva + columnas nullable) — se aplicaron directo a RDS sin
     downtime.
  4. **Frontend:** nuevo componente compartido
     `DomicilioPostalInput` (`shared/ui/`, mismo patrón de barrel que
     `SearchableSelect`/`MoneyInput`) — un solo componente, usado por
     `AnuncianteForm.tsx` y `EmpresaFacturadoraForm.tsx`. Al completar un CP de 5
     dígitos (`useBuscarCodigoPostal`, TanStack Query): con 1 sola colonia se
     autocompleta sola; con varias, aparece una lista para elegir (reutiliza las
     clases `.ssel-list`/`.ssel-item` de `SearchableSelect`, no CSS nuevo); sin
     resultados, aviso y captura 100% manual. **Todos los campos son inputs
     editables siempre** —incluidos los que se autocompletaron— así que un domicilio
     mal autocompletado se corrige a mano sin pelear con el componente. Calle/No.
     exterior/No. interior/Referencia NUNCA se autocompletan (SEPOMEX no baja a ese
     nivel de detalle). Nuevo helper `formatDomicilio()` (`shared/lib/`) concentra el
     domicilio estructurado en una sola línea legible para los paneles de detalle,
     cayendo al campo legacy cuando el registro es viejo y no tiene nada estructurado
     todavía.
  5. Los formularios de alta/edición ya NO muestran el input de `localizacion`/
     `direccion_empresa` (RHF sigue cargando su valor en `defaultValues` para que un
     registro viejo no se vacíe al guardar, simplemente no hay UI para tocarlo).
- **Consecuencias:** 2 migraciones nuevas + 1 script de siembra (aplicados a RDS:
  `alembic upgrade head` limpio, 145,908 filas cargadas, verificado en vivo con un
  `PUT` real sobre un Anunciante sembrado — el domicilio estructurado se guarda y
  `localizacion` no se toca). Backend: 187 pruebas (12 nuevas) en verde, `ruff` limpio.
  Frontend: `tsc --noEmit`/`eslint` limpios, 4 pruebas nuevas de
  `DomicilioPostalInput` (una sola colonia, varias colonias, sin resultados,
  corrección manual tras autocompletar). **Pendiente, fuera de alcance de esta
  tarea:** usar estos campos para llenar de verdad `ExEmisorDomFiscal`/
  `ExReceptorDomFiscal` en `adapter_pac_v40.py` — hoy `_datos_timbrado()` sigue
  leyendo `direccion_empresa`/`direccion_facturacion` tal cual (el propio equipo lo
  planteó como un paso POSTERIOR: "esto lo usaremos para darle forma al archivo más
  adelante").

### ADR-060 — El domicilio estructurado (ADR-059) llena de verdad `ExEmisorDomFiscal`/`ExReceptorDomFiscal` y `AGREGADOS.LugarExpedicion` (F2)
- **Estado:** aceptada · **Fecha:** 2026-09-01 (F2).
- **Contexto:** pendiente explícito de ADR-059 — el equipo pidió usar el domicilio
  estructurado (Anunciante/EmpresaFacturadora, capturado por CP) para resolver 2 de
  los "campos faltantes" del archivo plano: `ExEmisorDomFiscal.*` (antes SIEMPRE
  reportado como faltante salvo que `direccion_empresa` — legacy, ya sin input —
  tuviera algo) y `AGREGADOS.LugarExpedicion` (`codigo_postal_expedicion`, que
  **nunca** se llenaba: no había ninguna fuente para él).
- **Decisión:**
  1. **Nuevo `DomicilioFiscal`** (`app/integrations/timbrado/port.py`), dataclass
     congelado con los mismos 10 campos que `Ex*DomFiscal` del layout. `DatosTimbrado`
     gana `emisor_domicilio`/`receptor_domicilio: DomicilioFiscal | None` — ADITIVOS,
     `emisor_direccion`/`receptor_direccion` (texto libre) NO se quitan: siguen siendo
     el respaldo para registros que aún no tienen domicilio estructurado.
  2. **Un solo criterio de "completo"** (`DomicilioFiscal.esta_completo()`: calle,
     colonia, municipio, estado y código postal — los 5 mínimos para que el layout
     sirva; NroInterior/Referencia quedan opcionales, como en cualquier dirección
     real): lo usan TANTO `campos_faltantes()` como el mapeo a `Ex*DomFiscal`, para
     que nunca se mande un domicilio desglosado A MEDIAS — si no está completo, el
     adaptador cae ENTERO al texto libre en `Referencia` (mismo apaño de ADR previos),
     nunca mezcla ambos.
  3. **`FacturaClienteService._datos_timbrado()`** arma `emisor_domicilio` siempre
     desde `EmpresaFacturadora` (el emisor no cambia de identidad). El receptor
     distingue si ES el Anunciante (facturación directa) o la Agencia (vía agencia,
     mismo criterio que `create()` para elegir razón social/RFC) y resuelve
     `receptor_domicilio` de quien corresponda. *(Superado por ADR-175: en su momento
     Agencia no tenía domicilio estructurado, así que ese caso quedaba siempre en
     `None`, cayendo al texto libre de `direccion_facturacion` — desde ADR-175 también
     se resuelve.)*
  4. **`AGREGADOS.LugarExpedicion`** = el código postal del domicilio fiscal del
     emisor (`emisor.codigo_postal`) — es un dato SAT estándar (de dónde se expide
     el CFDI), no una constante nueva que capturar aparte. Se resuelve en el mismo
     lugar que `emisor_domicilio`.
- **Consecuencias:** cambios acotados a `port.py`/`adapter_pac_v40.py`/
  `factura_cliente.py`. Backend: 195 pruebas (8 nuevas: 4 a nivel adaptador con
  `DomicilioFiscal` directo, 3 a nivel servicio con `EmpresaFacturadora`/`Anunciante`
  reales vía el endpoint `archivo-plano`, cubriendo emisor completo, receptor vía
  agencia sin domicilio y receptor directo con domicilio) en verde, `ruff` limpio.
  Verificado en vivo contra RDS con una factura real (`B-001002TYU`, "Radio Oro
  México") cuyo emisor ya tenía domicilio capturado con el componente de ADR-059: el
  archivo pasó de 7 campos faltantes a 5 (los que quedan —Serie, UsoCFDI,
  ClaveProdServ, ClaveUnidad, MedioPago— son de catálogo, no de domicilio; corrección
  aparte).

### ADR-061 — Los últimos 5 campos faltantes del PAC: Serie derivada + catálogos sembrados con valores reales (F2)
- **Estado:** aceptada · **Fecha:** 2026-09-01 (F2).
- **Contexto:** con ADR-060 resuelto, quedaban 5 campos: `IdDoc.Serie`,
  `AGREGADOS.UsoCFDI`, `Detalle.ClaveProdServ`, `Detalle.ClaveUnidad / U.MED`,
  `AGREGADOS.MedioPago`. Investigación en vivo contra RDS: `Serie`/`ClaveProdServ`/
  `ClaveUnidad` con el grupo de `ConstantesSistema` **vacío** (0 filas); `UsoCFDI` y
  `FormaPago` (el grupo se llama así; el layout lo llama `MedioPago`) con **varias**
  activas cada uno — por diseño (`_constante_unica()`, ADR previo) no se adivina entre
  varias. Se confirmaron 3 decisiones con el equipo antes de tocar nada (no eran
  ambigüedades que se resuelven solas):
  1. **Serie: NO es una constante, se deriva del propio número de factura.** Las
     facturas reales ya siguen la convención `<Serie>-<folio>` ("A-0010890",
     "B-001002TYU") — la Serie SIEMPRE fue ese prefijo, solo que el sistema la
     buscaba en el lugar equivocado (un catálogo vacío en vez del propio dato ya
     capturado).
  2. **ClaveProdServ (82101601) y ClaveUnidad (E48): sembrados con el valor REAL** del
     archivo de producción de referencia de OIR
     (`docs/referencias/ejemplo_archivo_plano_..._V40 (2).txt`), no inventados — OIR
     solo vende un tipo de servicio (publicidad en radio/TV), así que un valor único
     por catálogo es correcto, no una simplificación de conveniencia.
  3. **UsoCFDI (G03 "Gastos en general") y MedioPago/FormaPago (01 "Efectivo") como
     default único.** El equipo confirmó que prácticamente no varía por factura; se
     desactivaron las demás constantes de cada grupo (G01/G07 de UsoCFDI; "03"
     Transferencia de FormaPago) — y de paso se descubrió y desactivó una fila de
     **datos de prueba** colada en el grupo FormaPago (clave `"G03"`, descripción
     literal "Prueba misma clave otro grupo" — una clave con formato de UsoCFDI metida
     en el catálogo equivocado).
- **Decisión:**
  1. Nueva función `_serie_desde_numero()` (`factura_cliente.py`): parte
     `numero_factura` en el primer `"-"`, recorta espacios, `None` si no hay guion.
     Reemplaza `self._constante_unica("Serie")` en `_datos_timbrado()` — el grupo
     `Serie` de `GrupoConstante` se deja intacto (nadie lo borra ni deja de poder
     usarlo), solo deja de ser la fuente de este campo.
  2. Las 2 constantes nuevas y las 4 desactivaciones se hicieron **vía los endpoints
     normales de `ConstantesSistema`** (`POST /constantes`,
     `POST /constantes/{id}/estado`) contra RDS — nunca con SQL directo, mismo
     criterio que el resto de correcciones de datos de esta sesión.
- **Consecuencias:** cambio de código acotado a una función + una línea en
  `_datos_timbrado()`. Backend: 201 pruebas (7 nuevas: 6 casos de
  `_serie_desde_numero` parametrizados + 1 assert actualizado que ya no esperaba
  Serie vacía) en verde, `ruff` limpio. **Verificado en vivo contra RDS con la misma
  factura real de ADR-060 (`B-001002TYU`): el archivo pasó de 5 campos faltantes a
  CERO** — `Serie=B` (derivada), `ClaveProdServ=82101601`, `ClaveUnidad=E48`,
  `UsoCFDI=G03`, `MedioPago=01`, confirmados campo por campo en el archivo
  descargado.

### ADR-062 — "Factura relacionada" pasa de self-FK único a relación N:N (F2)
- **Estado:** aceptada · **Fecha:** 2026-09-01 (F2).
- **Contexto:** la pantalla aprobada de "Nueva factura" (`Fase_2_-_Facturacion.html`)
  incluye un combo "Factura relacionada (si aplica)" que nunca se había construido en el
  código real — el campo `factura_relacionada_id` solo existía en el modelo/tests, sin
  UI. El equipo pidió el campo con dos requisitos: que muestre las facturas del MISMO
  anunciante (buscable) y que permita **elegir varias a la vez** — el objetivo de negocio
  es control/visibilidad (ver que una factura de ese cliente se canceló, o que hay más
  facturas que contemplar), no solo la sustitución fiscal de un único CFDI previo que la
  spec BD v2 modelaba con el self-FK.
  Selección múltiple de verdad requiere cambiar la CARDINALIDAD de la relación (spec BD
  v2 la define como un solo campo), así que se confirmó con el equipo antes de tocar el
  esquema (regla de CLAUDE.md §2.3/§13): tabla N:N nueva, vs. mantener el FK único y solo
  agregar buscador + filtro por anunciante (selección única). Se eligió la tabla N:N —
  técnicamente respaldada porque **CFDI 4.0 sí admite varios `CfdiRelacionado` bajo un
  mismo `TipoRelacion`**, y el layout del PAC (`adapter_pac_v40._relacionados()`) ya
  emitía esa sección como una fila por documento (cabecera `TipoRelacion`/`UUID` +
  filas), así que extenderla a N filas no cambió el formato, solo el bucle. Se verificó
  en RDS que ninguna `FacturaCliente` real tenía `factura_relacionada_id` capturado (el
  campo nunca se expuso en UI), así que no hubo datos que migrar.
- **Decisión:**
  1. Tabla nueva `factura_cliente_relacionada` (`factura_id`, `relacionada_id`, PK
     compuesta, `CHECK factura_id <> relacionada_id`, 2 FK a `factura_cliente`).
     Migración `55d7f36d93fd` elimina la columna/FK únicos y crea la tabla.
  2. `FacturaClienteCreate.facturas_relacionadas_ids: list[UUID]` (antes
     `factura_relacionada_id: UUID | None`); el servicio deduplica, valida que cada id
     exista y, tras el alta, inserta las filas de la tabla N:N en la misma transacción.
  3. `FacturaClienteRead.facturas_relacionadas_ids` se resuelve por lote (mismo patrón
     que `empresa_facturadora`/`folio_orden`: una consulta por página, no N+1).
  4. `DatosTimbrado.folio_fiscal_relacionado: str | None` → `folios_fiscales_relacionados:
     tuple[str, ...]`; el servicio junta los `folio_fiscal_sat` de TODAS las relacionadas
     (omite las que aún no tienen folio) y el adaptador V40 emite una fila `TipoRelacion
     04` por cada una.
  5. `OrdenPorFacturarRead` gana `anunciante_id` (antes solo el nombre resuelto): el
     formulario lo necesita para filtrar el combo por el anunciante de la orden que se
     está facturando (`GET /facturacion/clientes?anunciante_id=...`, filtro que YA
     existía en el repositorio pero no se usaba desde el front).
  6. Frontend: componente nuevo `MultiSearchableSelect` (`shared/ui`, mismo patrón que
     `SearchableSelect` pero con chips removibles) + hook `useFacturasDelAnunciante`.
     El combo NO filtra por `estado_facturacion` — muestra también las canceladas a
     propósito, que es justo el control que pidió negocio.
- **Consecuencias:** cambio de esquema real (migración aplicada en RDS: tabla nueva +
  columna vieja eliminada, sin pérdida de datos porque estaba vacía). Backend: 3 pruebas
  nuevas de alta (varias relacionadas, deduplicación, id inexistente → 400) + 1 de
  `ordenes-por-facturar` (expone `anunciante_id`) + 2 del adaptador PAC (una y varias
  `TipoRelacion 04`), todas en verde junto con las 210 preexistentes; `ruff` limpio.
  Frontend: `tsc`/`eslint` limpios, 1 prueba nueva en `ListasParaFacturarPage.test.tsx`
  que cubre el filtro por anunciante y la selección múltiple. El self-FK único que
  describía la spec original queda reemplazado, no extendido — es la única desviación de
  este ADR respecto al modelo de datos v2, documentada aquí como pide la regla de oro.

### ADR-063 — Las migraciones que hacen ALTER de constraints necesitan una rama por dialecto

- **Estado:** aceptada · **Fecha:** 2026-09-01 (F2).
- **Contexto:** ADR-028 fija **SQLite como base local desechable** de desarrollo, mientras
  que RDS es SQL Server. La migración `55d7f36d93fd` (la relación N:N de ADR-062) se
  escribió y se aplicó contra RDS, donde funciona, pero **rompía el arranque en local**:

  ```
  NotImplementedError: No support for ALTER of constraints in SQLite dialect.
  ```

  SQLite no tiene `ALTER TABLE ... DROP CONSTRAINT`, así que `op.drop_constraint` falla.
  Y no basta con saltárselo: la FK vive DENTRO del DDL de la tabla, de modo que el
  `DROP COLUMN` posterior también se rechaza —
  `unknown column "factura_relacionada_id" in foreign key definition`. El resultado era
  que la base local se quedaba clavada en `eb36ee5c1a0d` y **el módulo de facturación no
  levantaba**. El `downgrade` tenía exactamente el mismo defecto, por `create_foreign_key`.
- **Decisión:** rama por dialecto dentro de la propia migración. En SQLite se usa el
  **batch mode** de Alembic (`op.batch_alter_table`), que recrea la tabla con la estrategia
  copy-and-move; en los demás dialectos se conserva el código anterior **carácter por
  carácter**. Se descartó usar batch mode para todos: en SQL Server se traduce a los mismos
  `ALTER` de siempre, así que cambiar una ruta que YA se aplicó en RDS no aportaba nada y
  sí añadía riesgo.
- **Verificación:** el riesgo real de recrear la tabla era perder el índice único
  **filtrado** `uq_factura_cliente_orden_vigente` (ADR-047), cuya cláusula `WHERE` es la que
  permite refacturar una OC cuya factura fue cancelada. Se comprobó sobre copias
  desechables que sobrevive intacta, que el viaje redondo `downgrade` → `upgrade` conserva
  las 12 facturas de desarrollo, y que la cadena completa corre desde una base vacía.
- **Consecuencias:** es la primera migración del proyecto con guarda por dialecto, y queda
  como **convención**: toda migración que suelte o cree constraints, o que elimine una
  columna referenciada por una FK, necesita su rama de SQLite o no se podrá desarrollar en
  local. RDS no se ve afectada — ya está en `55d7f36d93fd` y no vuelve a ejecutarla.

### ADR-064 — `OrdenCliente → FacturaCliente` pasa de 1:1 a N:M (facturación múltiple)

- **Estado:** aceptada · **Fecha:** 2026-09-01 (F2).
- **Contexto:** el equipo pidió emitir **una factura que cubra varias órdenes cerradas** del
  mismo anunciante. La spec BD v2 lo impide textualmente — *«OrdenCliente → FacturaCliente ·
  1:1 · Cada orden genera una factura al cliente»* — y esa cardinalidad estaba implementada
  en tres capas: `factura_cliente.orden_id` (FK NOT NULL), el índice único filtrado
  `uq_factura_cliente_orden_vigente` (ADR-047), y la derivación de casi todos los campos
  (emisora, anunciante, agencia, receptor, fechas y subtotal) desde esa OC única.
  Cambiar la cardinalidad es una desviación de la spec, así que **se confirmó con el equipo
  antes de tocar el esquema** (regla de oro §3 y §13 del `CLAUDE.md`). Hay precedente
  interno: `FacturaAfiliadoOrden` ya es N:M. Y el momento es bueno: F3/Cobranza, que también
  colgará de la factura, todavía no existe.
- **Decisión:**
  1. Tabla puente `factura_cliente_orden` (`factura_id`, `orden_id`, PK compuesta) y
     **eliminación** de `factura_cliente.orden_id`. Se descartó conservar la columna como
     "orden principal" junto a la tabla: serían dos fuentes de verdad para el mismo hecho.
  2. **Sin columna de monto**, a diferencia de `FacturaAfiliadoOrden`: allá la factura del
     proveedor se REPARTE entre órdenes y hace falta saber cuánto toca a cada una; aquí cada
     orden aporta su subtotal íntegro, así que guardarlo duplicaría `orden_cliente.subtotal`
     con riesgo de desincronizarse.
  3. Índice sobre `factura_cliente_orden.orden_id`: la bandeja "Listas para facturar" hace
     LEFT JOIN por esa columna contra todas las órdenes cerradas en cada carga.
  4. El handoff con F1 (`marcar_facturada` / `revertir_facturacion`) recorre **todas** las
     órdenes de la factura, en la misma transacción. Si al cancelar cualquiera está en
     `cobrada`, la reversión lanza 400 y la cancelación entera no ocurre: nunca quedan
     órdenes revertidas a medias.
  5. El filtro `?orden_id=` de la API se resuelve con `EXISTS` sobre la puente, no con JOIN:
     con JOIN, una factura de tres órdenes saldría tres veces en la lista.
- **Consecuencia que hay que tener presente:** con la columna se fue el índice único
  filtrado, y con él la **garantía de base de datos** de que una OC no puede estar en dos
  facturas vigentes. Esa regla no es expresable sobre la tabla puente, porque
  `estado_facturacion` vive en `factura_cliente`. Pasa a validarse en el servicio, que
  devuelve 409 nombrando la factura en conflicto — es ahora la única garantía, y por eso
  tiene prueba propia. La decisión se tomó a sabiendas al autorizar la desviación.
- **Migración:** `5da59f306b51`. Copia los `orden_id` existentes a la tabla nueva **antes**
  de borrar la columna. El índice filtrado se suelta explícitamente en los dos motores: en
  SQL Server porque una columna indexada no se puede eliminar, y en SQLite porque el batch
  mode (ADR-063) recrea la tabla junto con los índices reflejados e intentaría reconstruirlo
  sobre una columna ya inexistente. El `downgrade` **aborta con un error explícito** si
  alguna factura cubre más de una orden: volver a 1:1 exigiría elegir cuál conservar, y
  descartar datos en silencio sería peor que fallar.
- **Reglas de la factura múltiple** (segunda tanda, ya implementadas): el alta recibe
  `ordenes_ids` y exige que todas las órdenes compartan **empresa facturadora**,
  **anunciante** y **receptor** —comparado como par `(tipo, id)`, porque dos órdenes de la
  misma agencia pueden diferir en `facturacion_directa_cliente` y entonces una se factura a
  la agencia y la otra al anunciante—. `subtotal_factura` es la **suma de subtotales** (no
  de totales: sumar importes ya con IVA violaría `ck_factura_cliente_iva_calculado`), y el
  periodo abarca de la fecha de inicio más temprana a la de fin más tardía. Los errores
  nombran **todas** las órdenes que fallan, no solo la primera.
- **Archivo del PAC:** una sola línea de detalle **consolidada** (decisión del equipo), con
  los campos de campaña concatenados por coma. Van en la sección `Personalizados`, que es
  clave-valor y no de ancho fijo, así que el formato no los trunca; queda abierto si el PAC
  les impone un largo máximo. El producto solo se emite si **todas** las órdenes coinciden;
  si difieren cae a `descripcion_factura`, porque inventar una campaña común sería peor.
- **Defecto encontrado al integrar:** la bandeja resolvía "sin factura" con `LEFT JOIN` +
  `IS NULL`. Con la relación N:M eso produce **una fila por factura** de la orden, y las
  canceladas no casan con la condición del join, así que una OC **ya facturada** que además
  tuviera dos facturas canceladas **reaparecía en la bandeja, dos veces**. Se sustituyó por
  `NOT EXISTS` en una función compartida (`_tiene_factura_vigente`), que pregunta por
  existencia sin multiplicar filas. Tiene tres pruebas de regresión, verificadas contra la
  versión defectuosa.

### ADR-065 — `RegimenFiscal`/`UsoCFDI`/`FormaPago` dejan de resolverse por "una sola activa" en `ConstanteSistema`; bis con `FormaPago` (F2, bug real)

> **Nota de reconstrucción:** esta entrada nunca se escribió como sección propia aquí,
> pese a estar citada por su número (`ADR-065`/`ADR-065 bis`) en más de 15 lugares
> (migraciones, `factura_cliente.py`, y las fichas `f0-03-catalogos-comerciales.md`/
> `f0-04-catalogos-facturacion-finanzas.md`/`f2-facturacion.md`). Se reconstruye aquí a
> partir de esas mismas referencias, sin inventar nada nuevo — el contenido ya vivía
> disperso en esos documentos.

- **Estado:** aceptada · **Fecha:** 2026-09-08 (`regimen_fiscal`/`uso_cfdi`) y
  2026-09-08/09 ("bis", `forma_pago_clave`) (F2/F0).
- **Contexto:** `_constante_unica(...)` en `FacturaClienteService._datos_timbrado()`
  resolvía varios campos fiscales del PAC pidiendo la ÚNICA fila activa de un grupo de
  `ConstanteSistema` (patrón `metodo_pago_clave`) — funcionaba mientras cada grupo tenía
  exactamente una activa. Al completar el catálogo real de constantes SAT (ver
  `f0-05-constantes-sistema.md`), los grupos `RegimenFiscal` (1→varias) y `UsoCFDI`
  (1→varias) dejaron de resolver NADA para ninguna factura — `_constante_unica` reporta
  el campo como faltante si hay más de una activa, por diseño (evita adivinar cuál).
  Además, `RegimenFiscal` usaba la MISMA constante para emisor y receptor, que casi
  nunca comparten régimen fiscal — un bug independiente del de "varias activas". Un
  problema equivalente reapareció un día después ("bis") al completar `ClaveProdServ`
  (1→4), `ClaveUnidad` (1→3) y `FormaPago` (1→5).
- **Decisión:**
  1. **`regimen_fiscal` como columna propia** en `EmpresaFacturadora` (emisor),
     `Anunciante` y `Agencia` (receptor, según cuál sea el receptor real de la factura)
     — migración `7d5f9c4589c0`. Se timbra DIRECTO de la columna del emisor/receptor,
     sin pasar por `ConstanteSistema` en tiempo de timbrado; resuelve de paso el bug de
     "misma constante para ambos".
  2. **`uso_cfdi_default` en `Anunciante`** (solo SUGERENCIA, precarga el formulario si
     el receptor es directo) + **`uso_cfdi` como columna real de `FacturaCliente`**
     (`FacturaClienteCreate.uso_cfdi`, resuelto en `create()` como
     `data.uso_cfdi or uso_cfdi_default` — mismo patrón que
     `razon_social_facturacion`/`rfc_facturacion`) — migración `ebdf80f59dd1`. Si el
     receptor es la Agencia no hay default que sugerir (columna solo en `Anunciante`):
     se captura a mano, siempre editable por factura. Ambos (`regimen_fiscal`,
     `uso_cfdi_default`) siguen SUGERIDOS desde `ConstantesSistema` al capturar el
     catálogo, sin FK formal — lo que cambia es que el TIMBRADO ya no depende de que el
     catálogo tenga una sola activa.
  3. **Bis — `FormaPago` sí varía por cliente/pago** (a diferencia de `ClaveProdServ`/
     `ClaveUnidad`, que describen el servicio que OIR factura y NO varían por factura:
     esos dos se resolvieron curando el dato — una sola activa por grupo — en vez de
     tocar código, sin migración). Se agrega `FacturaCliente.forma_pago_clave` (columna
     real, obligatoria en `FacturaClienteCreate`, migración `a9b3cdeef9e7`) — antes ni
     siquiera se capturaba por factura (a diferencia de `MetodoPago`/PUE-PPD, que sí se
     captura desde siempre); `_datos_timbrado()` la resuelve de la columna, ya no del
     catálogo.
- **Consecuencia:** `ClaveProdServ`/`ClaveUnidad` siguen con el mecanismo viejo de "una
  sola activa" (curado a mano) — mismo riesgo de ambigüedad si el catálogo vuelve a
  crecer, pendiente de una corrección equivalente si hace falta. `regimen_fiscal`,
  `uso_cfdi_default` (Agencia/Anunciante/EmpresaFacturadora) y `forma_pago_clave`
  (FacturaCliente) son desviaciones aditivas sobre la spec v2 — documentadas en las
  fichas de F0/F2 correspondientes.
- **Verificado:** ver el detalle de pruebas en `f0-03-catalogos-comerciales.md`,
  `f0-04-catalogos-facturacion-finanzas.md` y `f2-facturacion.md` (donde se documentó
  cada corrección al momento de aplicarla); suites completas de backend en verde tras
  cada una de las 3 migraciones.

### ADR-066 — `Detalle.CANT` pasa a ser los spots reales, ya no "1" fijo (F2, bug real)

- **Estado:** aceptada · **Fecha:** 2026-09-09 (F2).
- **Contexto:** el usuario reportó que `Detalle.CANT` del archivo plano siempre venía
  "1", con `Detalle.COSTO` e `Detalle.IMPORTE` iguales al subtotal completo — el modelo
  facturaba la campaña entera como una sola unidad, sin reflejar cuántos spots se
  vendieron. Antes de tocarlo se revisó el archivo de referencia real de producción
  (`docs/referencias/ejemplo_archivo_plano_FACTURA_33_NPG_D_28_11757_V40 (2).txt`, ADR-048):
  esa factura real es una campaña de "MENCIONES... DEL 14 AL 30 DE ABRIL" en dos
  estaciones —claramente muchos spots— y **también** trae `CANT="1"`. Es decir: el
  único ejemplo verificado de producción que tenemos coincide con el comportamiento
  "incorrecto" que se pedía corregir. Se confirmó explícitamente con el usuario antes
  de alejarse de esa referencia (regla de oro §9 del `CLAUDE.md`: ante datos/ejemplos
  reales, no se "mejora" por cuenta propia sin preguntar) — el usuario confirmó que
  quería el cambio de todos modos.
- **Decisión:**
  1. Nuevo campo `DatosTimbrado.cantidad: int = 1` (`port.py`). Se resuelve en
     `FacturaClienteService._datos_timbrado()` como la suma de `OrdenCliente.total_spots`
     de TODAS las órdenes que cubre la factura (consolidado, igual que el resto del
     detalle) — `or 1` es defensivo, ya que `total_spots > 0` es CHECK de la OC y nunca
     debería dar 0.
  2. `Detalle.COSTO` se deriva en el adaptador (`adapter_pac_v40.py::_detalle()`) como
     `subtotal / cantidad`, redondeado a centavos — **no** se guarda como campo propio:
     es puramente de presentación, calculado a partir de dos valores que ya existían.
     Para una sola orden, esto reconstruye EXACTAMENTE `precio_unitario` (por
     construcción: `subtotal = total_spots × precio_unitario`, spec BD v2). Con varias
     órdenes (facturación múltiple, ADR-064) da un precio promedio ponderado — mismo
     criterio de "consolidado" que ya aplica al resto del detalle.
  3. `Detalle.IMPORTE` **no cambia**: sigue siendo el subtotal completo. Con esto,
     IMPORTE = COSTO × CANT cuadra siempre, por construcción (se deriva COSTO de
     IMPORTE/CANT, no al revés — evita cualquier desajuste de redondeo).
- **Consecuencia:** el archivo plano ya NO reproduce byte a byte ese aspecto puntual del
  ejemplo de referencia para casos con más de 1 spot — decisión tomada a propósito y
  confirmada, no un descuido. La prueba `test_reproduce_la_fila_del_archivo_de_referencia`
  no se ve afectada: compara `formatear_detalle()` con valores literales copiados del
  ejemplo, sin pasar por `_detalle()`/`_datos_timbrado()`.
- **Verificado:** 2 pruebas nuevas — una a nivel adaptador (`_detalle()` con `cantidad`
  y `subtotal` arbitrarios) y una de integración (factura real de 10 spots a $1,000.00 ⇒
  `CANT=10`, `COSTO=1000.00`, `IMPORTE=10000.00`). Suite completa de F2 en verde.

### ADR-067 — Spots Bonificables en `OrdenCliente`: el subtotal facturable ya no es `total_spots × precio_unitario` (F1)

- **Estado:** aceptada · **Fecha:** 2026-09-09 (F1, rama `feature/f1-spots-bonificables`).
- **Contexto:** el negocio necesita registrar, dentro de la misma `OrdenCliente`, un
  número de spots que se transmiten normalmente (se asignan a `OrdenEstacion` igual que
  cualquier otro) pero que se **condonan** al cliente — no se cobran. Esto es una
  extensión ADITIVA sobre la spec BD v2 (no viene en las 33 entidades originales),
  acordada directamente con el equipo, con dos decisiones explícitas para resolver la
  ambigüedad de alcance:
  1. **`total_spots` no cambia de significado.** Los spots bonificables siguen contando
     dentro de `total_spots` y se asignan/transmiten igual que cualquier spot — solo
     dejan de cobrarse. El balance de spots de `OrdenEstacion` (`balanceSpotsOC`) sigue
     validando contra `total_spots`, sin tocar `OrdenEstacion` en absoluto: el cambio
     queda contenido enteramente en `OrdenCliente`.
  2. **Las comisiones (Vendedor/Agencia) se calculan sobre lo FACTURABLE, no sobre el
     bruto.** Como el % de comisión ya se aplica sobre `total` (que ahora es el total
     facturable), esto no requirió cambio de fórmula — solo se heredó automáticamente al
     cambiar qué representa `total`.
- **Decisión:**
  1. Dos columnas nuevas en `orden_cliente` (entre `total_spots` y `precio_unitario` en
     pantalla, spec de negocio): `cantidad_spots_bonificables INT NOT NULL DEFAULT 0` y
     `subtotal_spots_bonificables NUMERIC(14,2) NOT NULL DEFAULT 0` (esta última,
     CALCULADA — nunca se captura a mano). 3 CHECK nuevos: `cantidad_spots_bonificables
     >= 0`, `cantidad_spots_bonificables <= total_spots`, `subtotal_spots_bonificables >= 0`.
  2. Fórmula nueva en el servicio (`OrdenClienteService._calcular_montos`, llamada desde
     `_pre_create`/`_pre_update` cada vez que cambia `total_spots`, `precio_unitario` o
     `cantidad_spots_bonificables`):
     ```
     spots_facturables            = total_spots − cantidad_spots_bonificables
     subtotal_spots_bonificables  = cantidad_spots_bonificables × precio_unitario
     subtotal                     = spots_facturables × precio_unitario   (ANTES: total_spots × precio_unitario)
     iva                          = subtotal × IVA_RATE
     total                        = subtotal + iva
     ```
     `cantidad_spots_bonificables > total_spots` → `DomainError` (400), tanto al crear
     como al editar — más claro que dejar reventar el CHECK de la BD con un
     `IntegrityError` crudo.
  3. **`OrdenCliente.subtotal` cambia de significado**: de "total_spots × precio" pasa a
     "spots facturables × precio". Esto se propaga GRATIS a `FacturaCliente` (ADR-064
     suma `OrdenCliente.subtotal` de las órdenes que cubre la factura) y al archivo plano
     del timbrador (ADR-066 usa ese mismo `subtotal` para `Detalle.IMPORTE`) — ningún
     código de F2 necesitó tocarse.
  4. Frontend (`modules/ordenes`): el selector central `totalesOC()` (`state/selectors.ts`)
     — usado por la lista, el panel de detalle y el formulario de cierre — se actualizó
     con la misma fórmula, exponiendo además `spotsFacturables`, `subtotalBonificables` y
     `subtotalBruto` (= `subtotal + subtotalBonificables`, solo informativo, no se
     persiste). El formulario de alta/edición (`OrdenClienteForm.tsx`) agrega el campo
     "Spots bonificables" entre "Total de spots" y "Precio unitario", y expande el
     bloque "Calculado" (inline y el panel lateral "Cálculos en vivo") de 3 a 5 tarjetas:
     Subtotal (bruto), Spots bonificables, Spots facturables, IVA, Total c/IVA.
- **Nota de migración (SQL Server):** usar `server_default='0'` en `op.add_column(...)`
  hace que SQL Server cree un DEFAULT CONSTRAINT con nombre AUTOGENERADO
  (`DF__orden_cli__...`), que bloquea un `DROP COLUMN` posterior en `downgrade()` con el
  error `ALTER TABLE DROP COLUMN ... failed because one or more objects access this
  column`. Es la primera migración del proyecto que usa `server_default`, así que no
  había patrón previo que copiar — el `downgrade()` ahora suelta ese constraint por su
  nombre real (consultado dinámicamente contra `sys.default_constraints`/`sys.columns`
  vía `op.execute`, rama exclusiva de SQL Server) antes de soltar la columna. Round-trip
  `upgrade → downgrade → upgrade` verificado contra la RDS real.
- **Consecuencia:** ningún cambio en `OrdenEstacion`, `Verificacion`/`Incidencia`, ni en
  el balance de spots — el alcance quedó contenido en `OrdenCliente` como se decidió.
- **Verificado:** backend — 4 pruebas nuevas en `test_f1_05_ordenes_escritura.py`
  (cálculo con bonificables sobre el ejemplo de la especificación, rechazo al exceder
  `total_spots` en alta y en edición, recálculo al editar solo `cantidad_spots_bonificables`
  sin tocar `total_spots`/`precio_unitario`); suite completa de backend en verde
  (pytest + ruff). Frontend — 3 pruebas nuevas en `selectors.test.ts` (`totalesOC` con el
  mismo ejemplo, caso sin bonificables, blindaje ante un dato inválido) y 3 en
  `OrdenClienteForm.test.tsx` (desglose en vivo, caso sin bonificables, validación de
  tope); `tsc --noEmit`, `eslint` y la suite `vitest` del módulo `ordenes` en verde
  (las fallas preexistentes en `auth`/`seguridad`/`apiClient` son ajenas a este cambio,
  confirmadas antes de tocar el módulo).

### ADR-068 — Spots Bonificables en `OrdenEstacion`: `importe_estacion` ya no es `spots_asignados × precio_spot` (F1)

- **Estado:** aceptada · **Fecha:** 2026-09-10 (F1, rama `feature/f1-spots-bonificables`).
- **Contexto:** análogo a ADR-067 (Spots Bonificables de `OrdenCliente`), pero a nivel de
  `OrdenEstacion` (OI): el negocio necesita registrar, por cada OI, spots que se asignan
  y transmiten con normalidad pero no se cobran a la estación afiliada. Mismo criterio de
  alcance que ADR-067: los spots asignados (`spots_asignados`, suma de
  `OrdenEstacionDia.spots_asignados`) **no cambian de significado** — el balance contra
  `OrdenCliente.total_spots` sigue usando el total asignado sin descontar bonificables;
  solo cambia qué se COBRA a la estación.
- **Decisión:**
  1. Una columna nueva en `orden_estacion`: `cantidad_spots_bonificables INT NOT NULL
     DEFAULT 0`. A diferencia de `OrdenCliente.subtotal_spots_bonificables`, aquí NO se
     agrega una columna calculada paralela — `importe_estacion` ya es el único monto
     derivado que existía, no hace falta duplicarlo.
  2. No hay CHECK `cantidad_spots_bonificables <= spots_asignados`: ese total no es una
     columna propia de `orden_estacion` (se agrega sobre `orden_estacion_dia`, tabla
     hija), así que no es expresable en una constraint de una sola tabla — la validación
     vive en el servicio (`OrdenEstacionService.create`/`update`), igual que ya pasa con
     el balance contra `OrdenCliente.total_spots`.
  3. Fórmula nueva (`create()`/`update()`, mismo bloque de cálculo en ambos):
     ```
     spots_facturables   = spots_asignados − cantidad_spots_bonificables   (ANTES: importe_estacion = spots_asignados × precio_spot)
     importe_estacion    = spots_facturables × precio_spot
     importe_oir         = importe_estacion × porcentaje_participacion_oir / 100   (sin cambios de fórmula)
     iva_oir/importe_emisora/iva_emisora/total_oir/total_emisora                    (sin cambios de fórmula, heredan el nuevo importe_estacion)
     ```
     `cantidad_spots_bonificables > spots_asignados` → `DomainError` (400), tanto al
     crear como al editar. `porcentaje_participacion_oir` **no cambia**: solo depende de
     `precio_spot` vs. `OrdenCliente.precio_unitario`, nunca del importe.
  4. Frontend: el selector central `oiImporte()` (`state/selectors.ts`) se actualizó con
     la misma fórmula, agregando `oiSpotsFacturables()` — se propaga gratis a la lista de
     OI, al detalle de OI y a la tabla de OE hijas en el detalle de OC (ninguno de esos
     3 lugares necesitó tocarse). El formulario de alta/edición
     (`OrdenEstacionForm.tsx`, `useState` plano, no react-hook-form) agrega el campo
     "Spots bonificables" junto a "Tarifa por spot (MXN)" y expande el panel "Cálculos en
     vivo" con "Spots bonificables"/"Spots facturables" antes de "Importe".
- **Consecuencia:** ningún cambio en `OrdenCliente`, en el balance de spots de la OC, ni
  en `FacturaAfiliado`/`FacturaAgencia` (usan `importe_emisora`/`total_emisora` ya
  calculados, sin fórmula propia que tocar).
- **Verificado:** backend — 3 pruebas nuevas en `test_f1_05_ordenes_escritura.py`
  (importe reducido con bonificables, rechazo al exceder spots asignados, recálculo al
  editar solo `cantidad_spots_bonificables`); suite completa (pytest + ruff) en verde;
  migración con el mismo patrón de `downgrade()` de ADR-067 (drop del DEFAULT CONSTRAINT
  autogenerado de SQL Server antes de soltar la columna), round-trip `upgrade →
  downgrade → upgrade` verificado contra la RDS real. Frontend — 3 pruebas nuevas en
  `selectors.test.ts` (`oiSpotsFacturables`/`oiImporte` con y sin bonificables, blindaje)
  y 4 en `OrdenEstacionForm.test.tsx` (cálculo en vivo, validación de tope, payload de
  alta, precarga al editar); `tsc --noEmit`, `eslint` y la suite `vitest` del módulo
  `ordenes` en verde (160/160).

### ADR-069 — `Detalle.CANT` del PAC pasa de "spots reales" a "spots facturables" (F2, bug real tras ADR-067)

- **Estado:** aceptada · **Fecha:** 2026-09-11 (F2/F1, rama `feature/f1-spots-bonificables`).
- **Contexto:** ADR-066 fijó `Detalle.CANT` como el total de spots de las órdenes de la
  factura (`sum(o.total_spots)`), derivando `Detalle.COSTO` de `subtotal / CANT` para que
  `IMPORTE = COSTO × CANT` cuadre siempre. En ese momento `OrdenCliente.subtotal` SÍ era
  `total_spots × precio_unitario`, así que `COSTO` reconstruía `precio_unitario` exacto.
  ADR-067 (Spots Bonificables) cambió el significado de `subtotal` a
  `spots_facturables × precio_unitario` (excluye lo bonificado), pero nadie revisó
  entonces la fórmula de `cantidad` en `_datos_timbrado()` — quedó sumando `total_spots`
  (con bonificables incluidos). Resultado: con una orden bonificada, `COSTO` salía
  DILUIDO por debajo de `precio_unitario` (ejemplo real: 100 spots a $1.00, 5
  bonificables → `subtotal=$95.00`; `COSTO` salía `95.00/100 = $0.95`, no `$1.00`). El
  usuario lo detectó al revisar el archivo plano generado y confirmó que `CANT` debe
  llevar los spots FACTURABLES, sin tocar la fórmula de `COSTO`/`IMPORTE` en sí.
- **Decisión:** en `FacturaClienteService._datos_timbrado()`, `cantidad` pasa de
  `sum(o.total_spots for o in ordenes)` a
  `sum(o.total_spots - o.cantidad_spots_bonificables for o in ordenes)`. `adapter_pac_v40.py::_detalle()`
  **no se toca**: `COSTO = subtotal / cantidad` e `IMPORTE = subtotal` siguen exactamente
  igual — al cambiar solo lo que alimenta `cantidad`, `COSTO` vuelve a reconstruir
  `precio_unitario` real (`95.00 / 95 = $1.00`) y `IMPORTE` no cambia (sigue siendo
  `$95.00`, el subtotal facturable, que ya era correcto desde ADR-067).
- **Consecuencia:** órdenes SIN bonificables (`cantidad_spots_bonificables = 0`, el caso
  de toda factura previa a esta rama) no cambian de comportamiento: `total_spots − 0 =
  total_spots`, igual que antes. Solo afecta facturas que incluyen órdenes con
  bonificables.
- **Verificado:** nueva prueba de integración en `test_f2_02_facturacion_escritura.py`
  (100 spots, 5 bonificables, $1.00/spot ⇒ `CANT=95`, `COSTO=1.00`, `IMPORTE=95.00`,
  reproduciendo el caso reportado); suite completa de backend (pytest + ruff) en verde,
  sin afectar la prueba existente sin bonificables (`CANT=10`, `COSTO=1000.00`).

### ADR-071 — `app/shared/adjuntos_router.py` es la única excepción a `from __future__ import annotations` (F3)

- **Estado:** aceptada · **Fecha:** 2026-09-09 (F3, previo a la Tanda 1 — refactor de adjuntos).
- **Contexto:** F1 (`ordenes/adjuntos.py`) y F2 (`facturacion/adjuntos.py`) tenían dos copias
  casi idénticas del mismo router de subida/descarga, con una nota explícita en la segunda
  diciendo que extraer una factory con solo 2 consumidores era prematura ("si F3 necesita
  el mismo patrón, ahí sí valdrá la pena — tres consumidores identificados"). F3 llegó a
  ser ese tercer consumidor, así que se extrajo `build_adjuntos_router()` a `app/shared/`.
  Cada módulo pasa su PROPIO enum de tipos de adjunto (`TipoAdjuntoOrden`,
  `TipoAdjuntoFacturacion`, y el de F3) para que el endpoint de subida siga validando
  `tipo` contra ESE enum — FastAPI necesita ver el objeto `Enum` real en la anotación del
  parámetro para generar el `enum` correcto en OpenAPI y el 422 automático ante un valor
  inválido, en vez de degradarlo a un `string` libre.
- **El gotcha real — PEP 563 (`from __future__ import annotations`) rompe esto en
  silencio:** con ese import, TODAS las anotaciones del módulo se guardan como texto en
  vez de evaluarse al definir la función. FastAPI las resuelve con
  `typing.get_type_hints()`, que busca los nombres en `función.__globals__` — los
  globals del MÓDULO, no en el closure de la función que las envuelve. Como el enum
  concreto (`tipos`) es un parámetro de `build_adjuntos_router()` — una variable LOCAL
  del closure, no un global del módulo — `get_type_hints()` no la encontraría y
  lanzaría `NameError: name 'tipos' is not defined` al registrar la ruta. El resto del
  proyecto usa `from __future__ import annotations` en todos los módulos (convención
  establecida desde F0); este archivo es la única excepción, y tiene que serlo para que
  el enum dinámico por módulo funcione.
- **Decisión:** `app/shared/adjuntos_router.py` NO lleva `from __future__ import
  annotations`. Python 3.12 no lo necesita para la sintaxis `X | None` de todos modos, así
  que no se pierde nada más que la convención de estilo en este único archivo. Se
  documenta en el docstring del propio módulo (para quien lo abra) y aquí (para que sea
  **buscable** sin tener que abrir ese archivo específico primero) — un linter o
  formateador automático que "corrija" esa omisión en el futuro rompería el dropdown de
  `tipo` en OpenAPI de forma silenciosa, sin que ningún test lo detecte a simple vista si
  no se sabe qué buscar.
- **Verificado:** se generó el OpenAPI completo de la app (105 endpoints) sin errores tras
  la extracción, confirmando que los tres enums dinámicos (`TipoAdjuntoOrden`,
  `TipoAdjuntoFacturacion`) siguen resolviéndose correctamente. Las 27 pruebas existentes
  de F1 pasan sin tocarlas, y se agregó `test_facturacion_adjuntos.py` (7 pruebas, F2 no
  tenía cobertura propia) — incluida una que fija expresamente la diferencia de
  comportamiento entre F1 (limpia el prefijo UUID del nombre de descarga) y F2 (lo
  conserva), para que una regresión futura sobre la factory no pase inadvertida.
- **Alcance:** aplica solo a este archivo. Cualquier otro consumidor futuro de
  `build_adjuntos_router()` (F3 y en adelante) sigue usando
  `from __future__ import annotations` con normalidad — solo la factory misma necesita
  la excepción, porque es la única que construye el enum dinámico dentro de un closure.

### ADR-072 — El handoff F2↔F3: creación de `CobranzaFactura`, cascada completa de cobro y su guardarraíl sin reversa

- **Estado:** aceptada · **Fecha:** 2026-09-09 (F3, tanda 1).
- **Contexto:** F2 dejó dos anzuelos deliberados esperando a F3: `EstadoFacturacion.COBRADA`
  en el enum de `FacturaCliente` (comentario *"F3 hará avanzar"*) y `EstatusOrden.COBRADA`
  en `OrdenCliente`, tratado como terminal desde `marcar_facturada`/`revertir_facturacion`
  (*"responsabilidad de F3"*). Ninguno de los dos tenía, hasta esta tanda, una transición
  real que los alcanzara — el equipo lo confirmó explícitamente al aprobar el plan (E.1):
  construir la cascada completa, no solo el punto de creación.
- **Decisión — tres eventos, mismo mecanismo de handoff ya usado en F1↔F2** (método
  acotado en el dueño del agregado, invocado con la MISMA sesión, sin `commit` propio):
  1. **Creación**: `FacturaClienteService.timbrar()` invoca
     `CobranzaFacturaService.crear_para_factura()` en el mismo punto donde ya invoca
     `OrdenClienteService.marcar_facturada()`. Idempotente (reintentar el timbrado no
     duplica la `CobranzaFactura`).
  2. **Cascada de cobro completo**: `PagoClienteService.crear/eliminar` recalculan
     `CobranzaFactura.estatus_cobro` (`recalcular_tras_pago`); cuando el resultado es
     `cobrada`, ese mismo método invoca `FacturaClienteService.marcar_cobrada()`, que a su
     vez invoca `OrdenClienteService.marcar_cobrada()` para TODAS las órdenes de la
     factura. Los tres niveles cambian en la transacción que originó el pago que completó
     el cobro — no hay una cola ni un job aparte.
  3. **Cancelación**: `FacturaClienteService.cancelar()` invoca
     `CobranzaFacturaService.eliminar_o_rechazar()` ANTES de tocar el estado de la
     factura — si `importe_cobrado > 0`, rechaza con 400 (mismo criterio que la excepción
     de "OC ya cobrada" de ADR-047); si es 0, borra la `CobranzaFactura` y la cancelación
     continúa con normalidad.
- **`TRANSICIONES` de `FacturaCliente` gana `TIMBRADA → COBRADA`, no solo
  `ENTREGADA → COBRADA`:** el cobro completo puede llegar ANTES de que alguien marque la
  factura como entregada en el sistema (son procesos de negocio independientes — cobranza
  no debería bloquearse esperando un clic administrativo de entrega). Antes de esta tanda
  solo existía la segunda, insuficiente para cubrir ese caso real.
- **Hallazgo durante la implementación — el ancla de `fecha_estimada_cobro` no existe
  todavía cuando se crea la `CobranzaFactura`:** la spec define
  `fecha_estimada_cobro = FacturaCliente.fecha_entrega_factura + dias_credito`, pero
  `fecha_entrega_factura` es NULLABLE y se llena recién al ENTREGAR — un evento
  POSTERIOR al TIMBRADO, que es cuando se crea la `CobranzaFactura`. Se resolvió con un
  ancla provisional: `fecha_timbrado` (que sí existe en ese momento) al crear, y un
  recálculo (`refrescar_fecha_estimada`) invocado desde `FacturaClienteService.entregar()`
  en cuanto el ancla real está disponible — mismo mecanismo de handoff, tercer punto de
  enganche. Sin esto, la estimación de cobranza habría quedado congelada con una fecha
  potencialmente muy alejada de la real si pasan días entre timbrar y entregar.
- **El guardarraíl "no se puede des-cobrar"**: `PagoClienteService.eliminar` calcula qué
  pasaría con `importe_cobrado` SIN el pago que se intenta borrar; si eso dejaría la
  `CobranzaFactura` por debajo de `total_factura` estando actualmente `cobrada`, rechaza
  con 409 — extensión directa del principio de ADR-047 (deshacer un cobro real exige una
  nota de crédito que el sistema no maneja) a un nivel que ADR-047 no cubría: no solo
  cancelar la factura, sino corregir un pago que ya completó la cascada. El guardarraíl es
  preciso, no un candado ciego: borrar un pago EXTRA que deja el resto todavía cubriendo
  el total sí se permite (verificado con prueba propia).
- **Verificado:** 14 pruebas en `test_f3_02_cobranza_escritura.py`, incluidas las dos que
  el equipo pidió explícitamente — timbrar crea la `CobranzaFactura`, y cancelar con pagos
  recibidos se rechaza — más la cascada completa hasta `OrdenCliente.estatus_orden =
  cobrada`, el recálculo de `fecha_estimada_cobro` al entregar, y el guardarraíl en sus
  dos sentidos (bloquea el pago que rompería el cobro completo; permite el que no lo hace).

### ADR-073 — Tesorería captura por primera vez: mismo canal dedicado del ADR-046, no una tercera clave RBAC

- **Estado:** aceptada · **Fecha:** 2026-09-09 (F3, tanda 1). Decisión de negocio del equipo (E.2).
- **Contexto:** la ficha de F3 pide que **Requisicion** (CxP) y **MovimientoBancario**
  (Tesorería) compartan la clave de módulo `pagos` — son los dos nombres que el mapa de
  módulos del `CLAUDE.md` §4 ya predefine para F3, y el equipo pidió explícitamente
  conservarlos (no desviarse a una tercera clave sin razón de peso). El problema: `_nivel()`
  resuelve por MÓDULO, no por entidad — si Tesorería tuviera `pagos:editar` para poder
  capturar `MovimientoBancario`, automáticamente podría capturar/autorizar `Requisicion`
  también, que la ficha reserva para CxP/Dirección.
- **Decisión:** el mismo canal dedicado que ya resolvió la autorización de Dirección sobre
  `Requisicion`/`FacturaAfiliado`/`FacturaAgencia` (ADR-046), aplicado por primera vez a un
  área que CAPTURA en vez de autorizar: los endpoints de `MovimientoBancario` (crear,
  conciliar) piden `pagos:leer` en el router —el nivel que Tesorería SÍ tiene— y el
  servicio verifica `área in (TESORERIA, ADMIN)` antes de escribir. `Requisicion` sigue
  con `pagos:editar` normal para CxP. Tesorería se queda en `Acceso.READ` en la matriz de
  `pagos` (`_LECTURA_PAGOS`), igual que las demás áreas que no capturan ahí.
- **Consecuencia:** primera vez en el proyecto que el canal dedicado del ADR-046 se usa
  para una CAPTURA ordinaria y no para una autorización jerárquica — confirma que el
  patrón generaliza: "cuando una acción tiene un área habilitada distinta a la del módulo,
  va en su propio endpoint con el permiso de router al nivel del área MENOS privilegiada
  que debe poder ejecutarla, y la regla real en el servicio" aplica igual de bien a
  "Tesorería puede capturar esto, CxP no" que a "Dirección puede autorizar esto, CxP no".
- **Verificado:** pruebas paramétricas por área en `test_f3_03_requisiciones_pagos.py` —
  CxP recibe 403 al intentar crear o conciliar un movimiento bancario; Tesorería puede
  ambas cosas; las demás áreas (incluida CxP) sí pueden LEER movimientos bancarios.

### ADR-074 — Frontend de F3: deep-link F2→F3 y "amplía y filtra en el cliente" ante huecos de búsqueda del backend
- **Estado:** aceptada · **Fecha:** 2026-09-09 (F3).
- **Contexto:** al construir el frontend de F3 aparecieron dos huecos que el plan
  aprobado no había anticipado, ambos del lado de lectura (ningún cambio de backend):
  1. El botón "Pasa a CxC (Fase 3)" de `FacturasClientePage` (F2) quedó como
     placeholder deshabilitado desde que se escribió, previendo que F3 algún día
     existiera. Con F3 ya implementado, dejarlo deshabilitado sería mentirle a quien
     opera: la `CobranzaFactura` YA EXISTE desde que la factura se timbra (ADR-068),
     no hace falta esperar a "entregada".
  2. `CobranzaFacturaRepository._apply_filters` (backend) solo filtra por
     `factura_id`/`anunciante_id`/`estatus_cobro` — no indexa texto libre (`q`) ni
     conoce `vencida` (es un badge derivado, no una columna). `RequisicionRepository`
     tampoco puede filtrar por "cualquiera de estos dos tipos" a la vez (una sola
     columna `tipo_requisicion`, no un `IN`). El mockup aprobado, en cambio, sí pide
     buscar por texto, una vista "Vencidas" y un pill "Comisiones" que agrupa
     `comision_vendedor`+`comision_agencia`.
- **Decisión:**
  1. El botón de F2 pasa a ser un link real: navega a `/cobranza?factura_id=...`.
     `CobranzaFacturasPage` lee ese query param con `useSearchParams` y resuelve la
     `CobranzaFactura` correspondiente vía `cobranzaFacturaApi.list({ factura_id })`
     (el backend SÍ filtra por `factura_id`), preseleccionándola sin importar en qué
     página/filtro estuviera el usuario. El botón se habilita desde `timbrada` (antes
     solo aparecía, deshabilitado, en `entregada`).
  2. Para búsqueda, "Vencidas" y "Comisiones": en vez de pedirle al backend un filtro
     que no tiene, la pantalla trae un lote más grande (tope de 100, el mismo límite
     ya usado por los combos de F2/F3) y filtra en el cliente. Es una desviación
     puntual del patrón normal (filtro+paginación 100% del backend) que **no** se
     generaliza: en cuanto se activa `q` o el pill que lo requiere, la paginación del
     backend se apaga (`page: 1, size: 100`) y el contador dice cuántas de esas 100
     coinciden, no el total real. Documentado en el docstring de cada pantalla
     (`CobranzaFacturasPage`, `RequisicionesPage`).
- **Consecuencias:** ninguna migración ni cambio de servicio — es puramente cliente.
  Si el catálogo de cobranzas o requisiciones creciera mucho más allá de un puñado de
  cientos de filas, el tope de 100 dejaría de ser representativo y esos 3 casos
  (`q`, "Vencidas", "Comisiones") pedirían un filtro real del lado del backend —
  documentado como limitación conocida en el propio código, no oculto.
- **Alcance relacionado:** el mismo criterio de "traer un lote y resolver en el
  cliente" se usa para el historial "Pagos recibidos" (`historialPagosCliente` en
  `cobranza/api.ts`): el backend no tiene un `GET` de pagos sin acotar a una
  `CobranzaFactura` (el endpoint real es `/facturas/{cobranza_id}/pagos`), así que la
  vista agrega trayendo las cobranzas con algo cobrado y pidiendo sus pagos en
  paralelo — mismo tope de 100, misma limitación documentada.

### ADR-070 — Combo "Folio de la Orden Interna" en el alta de FacturaAfiliado: precarga editable + auto-asignación + PDF/XML (F2)

- **Estado:** aceptada · **Fecha:** 2026-09-13 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** el usuario pidió, en "Nueva factura de afiliado", un combo "Folio de la
  Orden Interna" que trajera las OI del afiliado elegido en estado **"2.3 Reales
  Conciliados"**, con búsqueda por folio, que precargara Monto/IVA/Total (editables) al
  elegir una, y que permitiera cargar la factura en PDF y XML. Al investigar, ese estado
  no existe con ese nombre en el backend real (solo en un mockup obsoleto,
  `docs/referencias/pantallas/Fase_1_-_Ordenes.html`): la OI, al llegar a esa etapa,
  queda con `estatus = "cerrada"` — el mismo estado que ya exige la regla de negocio
  existente de `FacturaAfiliadoService.asignar_orden` ("Solo se puede asignar costo a
  una OrdenEstacion 'cerrada'"). Se confirmó con el usuario filtrar por `cerrada`, y
  además que **al elegir un folio, la factura quede asignada automáticamente a esa OI**
  al guardar (antes solo existía el paso manual "+ Asignar OE").
- **Decisión:**
  1. **Combo** — nuevo endpoint `GET /facturacion/afiliados/ordenes-facturables?afiliado_id=`
     (`FacturaAfiliadoService.ordenes_facturables()`): OE `cerrada` de ese afiliado (JOIN
     con `Estacion.afiliado_id`), con `importe_emisora`/`iva_emisora`/`total_emisora` —
     lo que la emisora le cobra a OIR por esa OI, de donde se precargan Subtotal/IVA en
     el formulario (`SearchableSelect`, búsqueda por folio). **Se listan TODAS las
     `cerrada`, sin excluir las ya asignadas a otra factura**: la spec permite facturar
     una OE en parcialidades (`FacturaAfiliadoOrden.__table_args__` ya lo documentaba
     como decisión previa) — excluirlas habría roto esa capacidad ya existente.
  2. **Auto-asignación** — `FacturaAfiliadoCreate` gana `orden_estacion_id: UUID | None`.
     Si se manda, `FacturaAfiliadoService.create()` valida que la OE exista y esté
     `cerrada` (sin checar si ya está asignada — parcialidades) y crea la
     `FacturaAfiliadoOrden` correspondiente en la MISMA transacción, con
     `monto_asignado` = el Subtotal capturado (no el total, mismo criterio que
     `asignar_orden()` y que ya asume el detalle al sumar "Asignado" contra
     `monto_factura_afiliado`). Los campos siguen siendo inputs normales, sin
     `disabled`: la precarga no bloquea la edición.
  3. **PDF/XML** — `FacturaAfiliado` gana `archivo_pdf_path`/`archivo_xml_path`
     (columnas nuevas, nullable, sin `server_default` — no aplica el hallazgo de
     ADR-067/068 de SQL Server). Los campos legado `archivo_nombre`/`archivo_path` no se
     tocan (no los llenaba ningún formulario); el detalle los sigue mostrando solo como
     fallback si una factura vieja los trajera. Reutiliza el mecanismo genérico de
     adjuntos ya usado por XML/PDF del CFDI de `FacturaCliente` (`AdjuntoFacturaInput`,
     `adjuntosFacturacionApi`) — 2 tipos nuevos en el enum backend
     (`factura_afiliado_pdf`/`factura_afiliado_xml`), disponibles también al editar.
- **Consecuencia:** el combo y la asignación automática solo aplican al ALTA — en
  edición (`isEdit`) no se muestran (el backend tampoco acepta `orden_estacion_id` en
  `FacturaAfiliadoUpdate`, ni permite reasignar el afiliado). El endpoint nuevo se
  declaró ANTES de `GET /{item_id}` en el router — si no, FastAPI intentaría parsear
  `"ordenes-facturables"` como UUID de `item_id` y respondería 422.
- **Verificado:** backend — 6 pruebas nuevas en `test_f2_02_facturacion_escritura.py`
  (combo solo lista `cerrada`, auto-asignación al crear, rechazo si la OE no está
  `cerrada`/no existe, alta sin OE no crea asignación, dos facturas distintas SÍ pueden
  facturar la misma OE en parcialidades); suite completa (pytest + ruff) en verde;
  migración con round-trip `upgrade → downgrade → upgrade` verificado contra la RDS
  real. Frontend — 7 pruebas nuevas en `FacturaAfiliadoForm.test.tsx` (combo
  deshabilitado sin afiliado, filtra por afiliado, precarga editable, payload con/sin
  OE elegida, el combo no aparece al editar, subida de PDF); `tsc`, `eslint` y la suite
  `vitest` del módulo `facturacion` en verde (50/50).

### ADR-083 — Alta de FacturaAfiliado: el combo pasa a multi-selección y "Asignación a órdenes estación" se vuelve una sección en vivo (F2)

> **Nota de renumeración:** esta entrada nació como "ADR-073" y las cinco siguientes
> como "ADR-074" a "ADR-078". Colisionaban con ADR-073 (Tesorería) y ADR-074 (deep-link
> F2→F3) de la rama `feature/f3-cobranza-pagos`, ya mergeados a `main` antes que esta
> tanda — el PR #36 no verificó los números ya tomados por esa rama y quedaron
> duplicados en `main`. Renumeradas aquí a 083-088 para no chocar con nada.

- **Estado:** aceptada · **Fecha:** 2026-09-15 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** ADR-070 dejó el combo "Folio de la Orden Interna" como selección única,
  con auto-asignación de UNA OI y precarga de Subtotal/IVA desde esa misma OI. El
  usuario reportó que necesita elegir **varias** OI en la misma factura (mockup de
  ejemplo: dos OE de $285,600.00 y $168,000.00 sumando el Subtotal de $453,600.00 de la
  factura), y pidió una sección "Asignación a órdenes estación" que muestre en vivo,
  mientras se van agregando OI, cuánto se lleva **Asignado** (suma de lo que cada OE
  aporta) y cuánto queda **Sin Asignar** (Subtotal capturado − Asignado) — con montos
  siempre a 2 decimales. También reportó que, al cambiar de afiliado ya con una OI
  elegida, esa selección debía limpiarse (el combo YA filtraba correctamente por
  afiliado — lo que faltaba era resetear la selección anterior, no la consulta).
- **Decisión:**
  1. **Backend — `ordenes_estacion_ids: list[UUID]`** reemplaza a
     `orden_estacion_id: UUID | None` en `FacturaAfiliadoCreate`.
     `FacturaAfiliadoService.create()` valida cada una (existe, `cerrada`, sin
     duplicados dentro de la misma solicitud — sigue sin checar si ya está asignada a
     OTRA factura, por la misma regla de parcialidades de ADR-070) y crea una
     `FacturaAfiliadoOrden` por cada una, con `monto_asignado` = el **propio**
     `importe_emisora` de esa OE (no una repartición del Subtotal capturado: con varias
     OI no hay un solo monto que repartir).
  2. **Frontend — combo "agregar" en vez de "elegir".** `SearchableSelect` se usa
     fijando `value=""` siempre (nunca refleja "la actual"), así se comporta como un
     buscador que añade a una lista en vez de reemplazar una selección; `options` excluye
     las OI ya agregadas para que no se dupliquen. Cada fila agregada se puede quitar
     (botón "✕"), lo que la regresa al buscador.
  3. **Se retira la auto-asignación de Subtotal/IVA.** Con selección múltiple ya no hay
     un criterio no ambiguo de qué copiar (¿la primera? ¿la suma?) — el usuario fue
     explícito en que el Subtotal es un valor **capturado** a mano, y que "Sin Asignar"
     es precisamente la resta entre ese capturado y lo Asignado, no algo que deba cuadrar
     por construcción. Subtotal/IVA quedan como siempre estuvieron pensados: campos
     libres.
  4. **Asignado / Sin Asignar en vivo, ya en el formulario de alta** (antes solo existían
     en el detalle de solo lectura de `FacturasAfiliadoPage.tsx`, calculados sobre
     `asignaciones.data` de la API): en el alta se calculan en el cliente a partir del
     estado local (`ordenesSeleccionadas`), sin ida y vuelta al backend, con `fmtMoneda`
     para los 2 decimales — mismo componente visual (tarjetas verde/roja) que el detalle,
     para que la pantalla de captura y la de consulta se vean iguales.
  5. **Reset al cambiar de afiliado:** `useEffect` sobre `watch("afiliado_id")` vacía
     `ordenesSeleccionadas`. Es un `useEffect`, no un `key` en el formulario completo,
     porque solo se necesita limpiar ESE estado — remontar todo el form perdería
     Subtotal/IVA/adjuntos ya capturados sin necesidad.
- **Consecuencia:** el payload de alta cambia de forma (`ordenes_estacion_ids: string[]`
  en vez de `orden_estacion_id: string | null`); la edición (`FacturaAfiliadoUpdate`) no
  se toca — nunca aceptó ese campo. Las pruebas de `FacturaAfiliadoForm.test.tsx` que
  asumían selección única y auto-precarga se reescribieron para el nuevo flujo.
- **Verificado:** backend — pruebas nuevas/actualizadas en
  `test_f2_02_facturacion_escritura.py` (alta con varias OI asigna cada una con su
  propio `importe_emisora`, rechaza la misma OE repetida en el mismo alta, más las ya
  existentes de ADR-070 adaptadas al arreglo); suite completa (pytest + ruff) en verde.
  Frontend — `FacturaAfiliadoForm.test.tsx` reescrito (10 pruebas: multi-selección,
  Asignado/Sin Asignar en vivo, quitar una OE, reset al cambiar de afiliado, payload con
  el arreglo, sección ausente en edición, subida de PDF); `tsc`, `eslint` y la suite
  `vitest` del módulo `facturacion` en verde (53/53).

### ADR-084 — Columnas faltantes en la lista de Facturas de afiliado: Fecha, Subtotal, OE Asig. (F2)

- **Estado:** aceptada · **Fecha:** 2026-09-15 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** el usuario comparó la lista real contra el mockup de referencia y señaló
  que a la tabla le faltaban columnas: solo mostraba Folio emisora / Afiliado / Total /
  Estatus, mientras el mockup trae Folio emisora / Afiliado / Fecha / Subtotal / Total /
  **OE Asig.** / Estado. También pidió revisar que todo monto en la pantalla tenga 2
  decimales.
- **Decisión:**
  1. **Fecha y Subtotal** ya venían en `FacturaAfiliadoRead` — solo faltaba pintarlos en
     la tabla (`fmtFecha`/`fmtMoneda`, mismo patrón que el resto de listas de
     facturación).
  2. **"OE Asig." es nuevo — cuántas OrdenEstacion tiene asignadas esa factura.** No
     existía como campo: se agrega `FacturaAfiliadoRead.ordenes_asignadas: int`,
     resuelto en el SERVICIO (no en el front) para no forzar un `GET .../ordenes` por
     cada renglón de la lista. Seguido el mismo patrón por lote que
     `_nombres_emisoras`/`_ordenes_de` en `factura_cliente.py`: una sola consulta
     `GROUP BY factura_afiliado_id` sobre `FacturaAfiliadoOrden` para toda la página,
     nunca N+1. `list()` y `get()` la resuelven en lote/individual; `create()`,
     `update()` y `transicionar()`/`autorizar()` también la recalculan antes de
     devolver (mismo criterio que `_enriquecida()` de `FacturaCliente`) — si no, un
     alta con OI ya asignadas mostraría "OE Asig. = 0" hasta el siguiente GET.
  3. **2 decimales:** se retiró `{ truncar: true }` del `Total` de la lista (no hacía
     falta — `fmtMoneda` siempre da 2 decimales con o sin esa opción; `truncar` solo
     cambia CÓMO se redondea, no cuántos decimales muestra) y se usó `fmtMoneda` sin
     opciones para Subtotal, igual que ya hacía el resto de listas de F2
     (`FacturasClientePage.tsx` tampoco usa `truncar` en su columna Total). No se
     encontró ningún monto de esta pantalla mostrándose sin 2 decimales.
- **Consecuencia:** `FacturaAfiliado` (frontend) gana `ordenes_asignadas: number`
  obligatorio — los fixtures de prueba que arman el objeto completo a mano necesitan el
  campo (los que usan `{ ...base, ... }` lo heredan solos).
- **Verificado:** backend — 2 pruebas nuevas (`ordenes_asignadas` correcto en la
  respuesta del alta, en el detalle y en la lista; en 0 sin ninguna OI asignada); suite
  completa (pytest + ruff) en verde. Frontend — 1 prueba nueva de las columnas de la
  lista + ajuste de una prueba existente que quedó ambigua por la columna Fecha nueva
  (la fecha ahora aparece dos veces: lista y panel de detalle, mismo caso ya resuelto
  para Total); `tsc`, `eslint` y la suite `vitest` del módulo `facturacion` en verde.

### ADR-085 — La lista de asignaciones de FacturaAfiliado mostraba el UUID crudo de la OE (F2)

- **Estado:** aceptada · **Fecha:** 2026-09-15 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** el usuario comparó el detalle de solo lectura de "Asignación a órdenes
  estación" contra la sección equivalente del formulario de ALTA (ADR-083) y señaló que
  el detalle mostraba cada asignación con el UUID de la OE truncado (`3f6e53ba…`), sin
  folio ni estación — mientras que el alta sí muestra `OE-2026-0041A` / `XHLE-TV`,
  porque esos datos SÍ vienen en el combo "Folio de la Orden Interna"
  (`ordenes-facturables`). El endpoint de asignaciones (`GET .../ordenes`,
  `FacturaAfiliadoOrdenRead`) nunca los trajo — solo tenía `orden_estacion_id`.
- **Decisión:** `FacturaAfiliadoOrdenRead` gana `folio_orden_estacion: str` y
  `nombre_estacion: str | None`, resueltos en el servicio con el mismo patrón por lote ya
  usado para `ordenes_asignadas` (ADR-084) y para los denormalizados de
  `factura_cliente.py`: una sola consulta `JOIN OrdenEstacion → Estacion` con
  `WHERE orden_estacion_id IN (...)` sobre TODAS las asignaciones de la respuesta, nunca
  N+1. El frontend (`FacturasAfiliadoPage.tsx`) cambia el renglón de folio truncado por
  `a.folio_orden_estacion` (bold) + `a.nombre_estacion` (gris, debajo) — mismo layout que
  ya usa el formulario de alta para su propia lista de OE elegidas.
- **Consecuencia:** `FacturaAfiliadoOrden` (frontend) gana `folio_orden_estacion: string`
  y `nombre_estacion: string | null` obligatorios — los fixtures de prueba que arman el
  objeto a mano necesitan ambos campos.
- **Verificado:** backend — la prueba de auto-asignación existente
  (`test_crear_factura_afiliado_con_orden_estacion_asigna_automaticamente`) se extendió
  para comprobar que la respuesta trae el folio real de la OE y el nombre de su
  estación; suite completa (pytest + ruff) en verde. Frontend — 1 prueba nueva
  (folio/estación visibles, UUID crudo ausente); `tsc`, `eslint` y la suite `vitest` del
  módulo `facturacion` en verde (55/55).

### ADR-086 — La lista de Facturas de afiliado no tenía un orden estable ni mostraba lo más reciente arriba (F2)

- **Estado:** aceptada · **Fecha:** 2026-09-15 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** el usuario pidió que, al capturar una factura nueva, siempre aparezca
  hasta arriba de la lista. `BaseRepository.list()` cae por defecto al orden de la PK
  (`factura_afiliado_id`, un UUID) cuando el repositorio no pasa `default_order_by` —
  como los UUID no son secuenciales, el orden se veía prácticamente aleatorio (se
  confirma en la captura del usuario: fechas de captura sin ningún patrón).
- **Decisión:** `FacturaAfiliadoRepository` ahora se instancia con
  `default_order_by=[FacturaAfiliado.created_at.desc(), FacturaAfiliado.factura_afiliado_id]`
  — orden por el momento REAL del alta, no por `fecha_factura_afiliado` (que puede ser
  una fecha de campaña ya pasada y no reflejaría "lo que acabo de capturar"). El id como
  segundo criterio evita que dos altas en el mismo instante dejen la paginación
  indeterminada (mismo objetivo que ya documenta el comentario de
  `BaseRepository.list()`). `BaseRepository.__init__`'s `default_order_by` amplía su tipo
  de `Sequence[InstrumentedAttribute[Any]]` a `Sequence[ColumnElement[Any]]` — necesario
  porque `.desc()` devuelve una expresión, no el atributo crudo; no rompe a los demás
  módulos que ya lo usaban (todos con columnas ascendentes) porque `InstrumentedAttribute`
  sigue siendo válido donde se pide `ColumnElement`.
- **Consecuencia:** solo afecta a `FacturaAfiliado` — ningún otro catálogo/entidad pidió
  este comportamiento; si otro módulo lo necesita más adelante, el cambio de tipo en
  `BaseRepository` ya lo permite sin tocarlo de nuevo.
- **Verificado:** 1 prueba nueva (dos altas con fecha de factura A PROPÓSITO invertida
  respecto al orden de captura, para probar que ordena por `created_at` y no por
  `fecha_factura_afiliado`); suite completa (pytest + ruff) en verde. Sin cambios de
  frontend — la pantalla ya pinta lo que el backend regresa, en el orden que venga.

### ADR-087 — La edición de FacturaAfiliado ahora hace todo lo que hace el alta: reasignar afiliado y editar las OI asignadas (F2)

- **Estado:** aceptada · **Fecha:** 2026-09-15 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** ADR-070/083 habían dejado el afiliado FIJO en la edición (decisión
  confirmada con el usuario en su momento) y el combo de OI solo aplicaba al alta. El
  usuario pidió revertir eso: "la edición debe permitir modificar el afiliado y hacer
  todo como en la creación de la factura" — reasignar el afiliado y editar qué OI tiene
  asignadas, con la misma experiencia (multi-selección, Asignado/Sin Asignar en vivo).
- **Decisión:**
  1. **Backend — `FacturaAfiliadoUpdate` gana `afiliado_id`/`ordenes_estacion_ids`**
     (ambos opcionales — `None`/campo omitido = no tocar). Al cambiar `afiliado_id`, el
     servicio re-deriva `razon_social_afiliada` del NUEVO afiliado (mismo criterio
     "Derivado" que el alta). `ordenes_estacion_ids`, si se manda, **reconcilia** las
     asignaciones para que queden EXACTAMENTE como pide la lista: agrega las OI nuevas
     (con su propio `importe_emisora`, ver `_aplicar_asignaciones()`), quita las que ya
     no están (primer DELETE real de `FacturaAfiliadoOrden` — antes solo existía el
     INSERT del alta y de `asignar_orden()`), y deja INTACTAS las que siguen — no se
     recalcula su `monto_asignado` aunque el `importe_emisora` de la OE haya cambiado
     desde que se asignó, para no alterar en silencio un monto ya comprometido. La
     validación (sin repetidos, existe, `cerrada`) se factorizó a
     `_validar_ordenes_estacion()`, compartida por `create()` y la reconciliación de
     `update()`, y corre ANTES de tocar la factura — si la lista es inválida, la
     edición se rechaza completa, sin dejar afiliado/monto guardados con las
     asignaciones a medias.
  2. **Frontend — mismo formulario para alta y edición.** Se quitó `disabled={isEdit}`
     del combo Afiliado y el guardado condicional (`{!isEdit && ...}`) de la sección
     "Asignación a órdenes estación": ahora se muestra siempre. Nueva prop
     `asignacionesIniciales` precarga la lista de OI ya asignadas al entrar a editar
     (mismo criterio de "fila seleccionada" que las agregadas por el combo — el
     `monto_asignado` ya comprometido se muestra como si fuera el `importe_emisora` de
     esa fila, para que la aritmética de "Asignado" no distinga origen). Al guardar se
     manda la lista COMPLETA de IDs (las que ya estaban + las agregadas − las
     quitadas) — el backend hace el diff, el front no necesita calcularlo.
  3. **Fix colateral (bug pre-existente, ahora expuesto):** el combo Afiliado usaba
     `{...register("afiliado_id")}` sin `value` explícito — RHF fija el valor inicial
     de un `<select>` nativo de forma IMPERATIVA, una sola vez al montar, vía el `ref`.
     Como las opciones vienen de `useAfiliados()` (consulta async), si el catálogo
     todavía no había cargado en ese instante, el afiliado ya elegido se quedaba SIN
     seleccionar en el DOM (mostraba "— Selecciona —") aunque RHF internamente tuviera
     el valor correcto. Antes era inofensivo porque el select estaba `disabled` y su
     valor nunca se mandaba al editar; ahora que SÍ se manda, un select vacío habría
     bloqueado el guardado (falla la validación de Zod) o mandado un afiliado
     equivocado. Se agregó `value={watch("afiliado_id") ?? ""}` junto al `register`
     para que React vuelva a aplicar el valor correcto en cuanto el catálogo carga.
- **Consecuencia:** `FacturaAfiliadoOrdenRead`/`FacturaAfiliadoUpdate` (ambos lados) y
  `FacturaAfiliadoForm` cambian de forma; ninguna otra pantalla los reutiliza.
- **Verificado:** backend — 5 pruebas nuevas (`PUT` no tenía NINGUNA prueba antes de
  este cambio): reasignar afiliado re-deriva `razon_social_afiliada`, 400 con afiliado
  inexistente, reconciliación agrega/quita/deja intactas, 400 con OE no `cerrada` sin
  dejar asignaciones a medias, 409 si la factura ya está `autorizada`; suite completa
  (pytest + ruff) en verde. Frontend — `FacturaAfiliadoForm.test.tsx` gana 3 pruebas
  (afiliado editable + sección visible, precarga y reenvío de OI ya asignadas, reset al
  cambiar de afiliado en edición) y 2 pruebas de `FacturasAfiliadoPage.test.tsx` se
  reescribieron para el nuevo comportamiento; `tsc`, `eslint` y la suite `vitest` del
  módulo `facturacion` en verde (57/57).

### ADR-088 — Al editar, las OI ya asignadas desaparecían: `useRef` de "ya corrió" engañado por React StrictMode (F2)

- **Estado:** aceptada · **Fecha:** 2026-09-15 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** justo después de ADR-087, el usuario reportó que al editar una factura
  de afiliado, la sección "Asignación a órdenes estación" NO cargaba las OI que ya
  tenía asignadas (`asignacionesIniciales` llegaba bien a la prop, pero el estado
  quedaba vacío en pantalla).
- **Causa raíz:** el `useEffect` que limpia `ordenesSeleccionadas` al cambiar de
  afiliado usaba un `useRef(true)` de "¿ya corrió una vez?" para NO dispararse en el
  montaje (si no, borraría de inmediato la precarga). Pero `main.tsx` envuelve la app
  en `<StrictMode>`, que en desarrollo **monta cada componente dos veces a propósito**
  (monta → limpia → vuelve a montar) para exponer justo este tipo de bug. El efecto sin
  `useRef` de limpieza propia dejaba `primerCambioDeAfiliado.current` en `false`
  después de la PRIMERA pasada, así que la SEGUNDA pasada (la remontada de StrictMode)
  entraba directo al `setOrdenesSeleccionadas([])` y borraba la precarga — sin que el
  usuario hubiera tocado el afiliado. Las pruebas no lo detectaron porque
  `render()` de Testing Library no envuelve en `StrictMode` por defecto.
- **Decisión:** el efecto ya no pregunta "¿es la primera vez que corro?" — compara
  `afiliadoId` contra el valor CON EL QUE SE MONTÓ el formulario
  (`useRef(defaultValues?.afiliado_id ?? "")`, capturado una sola vez). Así da igual
  cuántas veces StrictMode (o cualquier otra causa) dispare el efecto con el mismo
  valor: solo limpia cuando el afiliado **realmente** cambió respecto al inicial.
- **Consecuencia:** ninguna — mismo comportamiento observable, solo más robusto ante
  remontajes.
- **Verificado:** el test de precarga de OI en edición ahora envuelve el render en
  `<StrictMode>` a propósito (antes no lo hacía, y por eso no atrapó el bug) — se
  confirmó manualmente que FALLABA con el `useRef` viejo y pasa con el nuevo; suite
  `vitest` del módulo `facturacion` completa en verde (57/57), `tsc` y `eslint` limpios.

### ADR-079 — Facturas de agencia se lleva a la misma paridad que Facturas de afiliado (F2)

- **Estado:** aceptada · **Fecha:** 2026-09-16 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** el usuario pidió que "Facturas de agencia" reciba el mismo tratamiento
  que "Facturas de afiliado" (ADR-070/083/084/085/086/087/088): capturar la agencia,
  elegir la orden **de esa agencia**, capturar monto/folio/IVA/fecha, traer el % de
  comisión de la agencia y calcular el monto con eso, homologar columnas con 2
  decimales sin redondear, y completar el mapa de estatus. A diferencia de
  `FacturaAfiliado`, la relación `FacturaAgencia` ↔ `OrdenCliente` es **1:N por diseño**
  (una OC puede tener varias facturas de agencia — parcialidades ya documentadas desde
  antes de esta sesión), NO N:M vía tabla intermedia: por eso aquí NO se replica el
  combo de selección MÚLTIPLE de ADR-083 — el combo "Orden relacionada" es de selección
  **simple**, más parecido al patrón original de ADR-070 (antes de volverse múltiple).
- **Decisión:**
  1. **Combo "Orden relacionada" filtrado por agencia** — nuevo endpoint
     `GET /agencias/ordenes-facturables?agencia_id=` (mismo criterio que el de
     afiliados): OC `orden_cerrada` de esa agencia, con `total` (para la comisión en
     vivo) y el `porcentaje_comision_agencia_default` de la agencia (denormalizado por
     fila, para no pedirlo aparte). No excluye OC ya facturadas por otra factura de
     agencia — la relación 1:N ya lo permitía desde antes.
  2. **Comisión en vivo en el formulario** — al elegir una orden, si el usuario
     todavía no capturó un `%` a mano, se sugiere el default de la agencia (editable,
     igual que ya hacía el backend al omitirlo); se muestra una tarjeta "Comisión
     calculada" (`orden.total * % / 100`) recalculada en cada cambio, y un "Total"
     (monto + IVA) — mismo criterio de previsualización que ya tenía `FacturaAfiliadoForm`.
  3. **`FacturaAgenciaRead` se enriquece** con `agencia`, `folio_orden`,
     `numero_orden_cliente`, `anunciante`, `producto`, `orden_total` — resueltos en el
     servicio en lote (mismo patrón que `_nombres_emisoras`/`_ordenes_de` en
     `factura_cliente.py` y `_datos_agencia`/`_datos_orden` aquí), aplicados en
     `list()`/`get()`/`create()`/`update()`/`transicionar()` vía `_enriquecida()`. Sin
     esto, la lista solo podía mostrar el UUID crudo de `agencia_id`/`orden_id`.
  4. **Edición hace todo lo que hace el alta** (igual que ADR-087): `FacturaAgenciaUpdate`
     gana `agencia_id`/`orden_id` opcionales; cambiar cualquiera de los dos, o el `%`,
     recalcula `comision_agencia` contra el total de la orden que quede (la nueva si
     cambió, la que ya tenía si no). Antes NO existía ninguna edición conectada en el
     frontend para esta entidad (`FacturaAgenciaForm` no tenía modo `isEdit`, y la
     página no ofrecía botón "Editar").
  5. **Columnas homologadas + orden por más reciente** — la lista pasa de
     Folio/Comisión/Total/Estatus a Folio/Agencia/Orden relacionada/Fecha/Subtotal/
     Total/Estatus (mismas 7 columnas que Afiliado, con "Orden relacionada" en vez de
     "OE Asig." — no aplica un conteo porque la relación es 1:1 por factura). Se
     confirmó que todos los montos ya usaban `fmtMoneda` (2 decimales, sin truncar) — no
     hubo que tocar nada ahí. `FacturaAgenciaRepository` gana
     `default_order_by=[FacturaAgencia.created_at.desc(), FacturaAgencia.factura_agencia_id]`
     (mismo criterio que ADR-086).
  6. **Timeline con las 4 fases** — `TimelineAgencia` (duplicado de `TimelineAfiliado`,
     mismo criterio de "un componente pequeño por página" ya usado en el resto del
     módulo) sustituye el badge suelto que traía el detalle; el "mapa de estatus" en sí
     (`ESTATUS_PROVEEDOR`/`ESTATUS_PROVEEDOR_LABEL`/`badgeEstatusProveedor`) ya estaba
     completo y compartido con Afiliado — lo que faltaba era la VISUALIZACIÓN de las 4
     fases, no los estados en sí.
  7. **Fuera de alcance, a propósito:** no se agregó subida de PDF/XML (ADR-070 lo trajo
     para Afiliado, pero el usuario no lo pidió aquí — los campos legado
     `archivo_nombre`/`archivo_path` de `FacturaAgencia` quedan como estaban, sin
     formulario que los llene, igual que antes de este cambio).
- **Consecuencia:** `FacturaAgencia`/`FacturaAgenciaCreate` (frontend) cambian de forma;
  nueva interfaz `FacturaAgenciaUpdate` (no existía) y `OrdenClienteFacturableAgencia`.
  `FacturaAgenciaForm`/`FacturasAgenciaPage` se reescriben casi por completo.
- **Verificado:** backend — 7 pruebas nuevas (combo filtrado por agencia + estatus
  `orden_cerrada`, enriquecido en alta/detalle/lista, reasignar agencia/orden recalcula
  comisión, 400 agencia/orden inexistente, 409 si ya autorizada, orden por `created_at`);
  suite completa (pytest + ruff) en verde. Frontend — 2 archivos de prueba nuevos
  (`FacturaAgenciaForm.test.tsx`: 7 pruebas, incluida una con `<StrictMode>` para blindar
  contra la regresión de ADR-088; `FacturasAgenciaPage.test.tsx`: 8 pruebas); suite
  `vitest` del módulo `facturacion` completa en verde (72/72), `tsc` y `eslint` limpios.

### ADR-080 — Fix inmediato a ADR-079: PDF/XML de FacturaAgencia (fuera de alcance ahí, pedido después)

- **Estado:** aceptada · **Fecha:** 2026-09-16 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** ADR-079 dejó la subida de PDF/XML explícitamente fuera de alcance
  ("el usuario no lo pidió aquí"). En la siguiente ronda de pruebas, el usuario pidió
  agregarla, "como en el de afiliados" (ADR-070).
- **Decisión:** réplica exacta del mecanismo de ADR-070, sin inventar nada nuevo:
  1. **Backend** — `FacturaAgencia` gana `archivo_pdf_path`/`archivo_xml_path`
     (`Unicode(500)`, nullable, sin `server_default` — mismo motivo que ADR-067/068:
     un default en SQL Server crea un DEFAULT CONSTRAINT que bloquea `DROP COLUMN` en
     el downgrade). Nueva migración (`ef082485b930`, `down_revision = 19395aa1c258`,
     el head vigente) clonando línea por línea la de Afiliado (`f9521496be2e`), solo
     cambiando la tabla destino. Los campos legado `archivo_nombre`/`archivo_path`
     quedan igual que en Afiliado: sin tocar, sin formulario que los llene.
  2. **Enum de adjuntos** (`facturacion/adjuntos.py`) gana
     `FACTURA_AGENCIA_PDF`/`FACTURA_AGENCIA_XML` con sus propios prefijos
     (`facturacion/proveedor/agencia/pdf/`, `.../xml/`) — el valor genérico
     `FACTURA_AGENCIA` (sin PDF/XML) ya existía pero quedó igual de sin-usar que
     `FACTURA_AFILIADO` en su momento. **No hizo falta tocar**
     `app/shared/adjuntos_router.py`: la lista de tipos/prefijos permitidos para
     descarga es el propio dict `_PREFIJOS` del módulo (`prefijos_descargables`),
     así que agregar las dos claves ahí ya habilita subida y descarga sin cambios en
     la factory compartida.
  3. **Frontend** — `TipoAdjuntoFacturacion` (union type en `api.ts`) gana los dos
     valores; `FacturaAgenciaForm`/`FacturasAgenciaPage` importan `AdjuntoFacturaInput`/
     `ArchivoDescargable` con el mismo patrón textual que sus contrapartes de Afiliado
     (props `archivoPdfPathInicial`/`archivoXmlPathInicial`, sección "Archivo" en el
     detalle, fallback al legado `archivo_nombre` si no hay PDF/XML separados).
     `constants.ts` (extensiones, tamaño máximo) no se tocó — ya es genérico por tipo.
- **Consecuencia:** ninguna migración de datos existentes — factores nuevos, nullable,
  cero filas afectadas. `FacturaAgencia`/`FacturaAgenciaCreate`/`FacturaAgenciaUpdate`
  (frontend) ganan los dos campos.
- **Verificado:** backend — round-trip `upgrade → downgrade → upgrade` contra la RDS
  real; 1 prueba nueva de captura/edición de las rutas + 1 prueba nueva en el archivo
  compartido de adjuntos (prefijo correcto por tipo, sube y descarga); suite completa
  (pytest + ruff) en verde. Frontend — 1 prueba nueva en `FacturaAgenciaForm.test.tsx`
  (sube PDF, tipo correcto, se incluye al guardar) + 1 en `FacturasAgenciaPage.test.tsx`
  (muestra PDF/XML descargables en el detalle); suite `vitest` del módulo `facturacion`
  completa en verde (74/74), `tsc` y `eslint` limpios.

### ADR-081 — Se quita "Marcar pagada" del detalle de FacturaAgencia (paridad con FacturaAfiliado)

- **Estado:** aceptada · **Fecha:** 2026-09-16 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** el detalle del ADR original de Afiliado (sección "Timeline de Facturas
  de afiliado + se quita 'Marcar pagada' del detalle", `docs/modulos/f2-facturacion/
  f2-facturacion.md`) ya había quitado ese botón de `FacturasAfiliadoPage`: la
  transición `autorizada → pagada` queda pendiente de resolverse por otro canal (p.ej.
  Requisiciones en F3), no por un botón operativo en este detalle. Al construir
  `FacturasAgenciaPage` en ADR-079 se replicó sin querer la versión VIEJA del detalle de
  Afiliado (con el botón), en vez de la ya corregida — el usuario lo notó al probar y
  pidió ocultarlo, igual que ya estaba en Afiliado.
- **Decisión:** se quita el botón "Marcar pagada" (`estatus === "autorizada"`) del
  detalle de `FacturasAgenciaPage`, sin tocar el backend — `POST
  /agencias/{id}/estatus` con destino `pagada` sigue existiendo y sigue siendo una
  transición válida en `TRANSICIONES_PROVEEDOR`; solo deja de ofrecerse desde este
  botón operativo del frontend.
- **Consecuencia:** ninguna — mismo timeline (4 fases) sigue mostrando "Pagada" como
  fase final; solo cambia cómo se llega ahí.
- **Verificado:** 1 prueba nueva confirmando que el botón no aparece en `autorizada`;
  suite `vitest` del módulo `facturacion` completa en verde (75/75), `tsc` y `eslint`
  limpios.

### ADR-082 — `FacturaVendedor`: entidad NUEVA (fuera de la spec BD v2), paridad exacta de FacturaAgencia pero con la comisión del vendedor principal

- **Estado:** aceptada · **Fecha:** 2026-09-16 (F2, rama `fix/facturacion-correcciones-f2`).
- **Contexto:** el usuario pidió agregar, debajo de "Agencias" en el menú de "Facturas
  recibidas", una sección "Vendedor" idéntica en funcionalidad a Facturas de Agencia
  (ADR-079/080/081) pero para la comisión que se le paga al vendedor de la orden, no a
  la agencia — señalando que `OrdenCliente` ya captura `vendedor_principal_id`/
  `vendedor_secundario_id` con su propio % de comisión cada uno (sección "Equipo
  comercial y comisiones" del detalle de OC), y que el catálogo `Vendedor` ya tiene
  `porcentaje_comision_default`, igual que `Agencia.porcentaje_comision_agencia_default`.
  A diferencia de los ADR anteriores de este bloque, **esta es una entidad nueva**: la
  spec BD v2 (33 entidades) no contempla `FacturaVendedor` — solo `FacturaCliente`,
  `FacturaAfiliado`, `FacturaAfiliadoOrden`, `FacturaAgencia` y `CostoAdicional` para F2.
  Por la regla de oro #9 (CLAUDE.md: "cuando dudes, pregunta"), antes de escribir código
  se preguntó al usuario:
  1. **¿Vendedor principal, secundario, o ambos?** → Respuesta: **solo el principal**.
     El secundario no factura comisión por este canal (fuera de alcance; si se necesita
     después, es una ampliación explícita).
  2. **¿Cardinalidad con `OrdenCliente`?** → Respuesta: **1:N, igual que Agencia**
     (parcialidades permitidas — una orden puede tener varias facturas de vendedor).
- **Decisión:** módulo `factura_vendedor.py` nuevo, mirror línea por línea de
  `factura_agencia.py`:
  - Modelo `FacturaVendedor`: mismas columnas que `FacturaAgencia` (monto/iva/total,
    `porcentaje_comision_vendedor`/`comision_vendedor`, `estatus_factura_vendedor` sobre
    el mismo enum compartido `EstatusFacturaProveedor`/`TRANSICIONES_PROVEEDOR` de
    `factura_afiliado.py`), FK a `vendedor.vendedor_id` (no a `agencia_id`) y a
    `orden_cliente.orden_id` **sin** `UniqueConstraint` (1:N, confirmado arriba).
  - **Sin campos legado** `archivo_nombre`/`archivo_path`: a diferencia de
    Afiliado/Agencia (que los heredaron de la spec original antes de separar PDF/XML),
    `FacturaVendedor` nace directo con `archivo_pdf_path`/`archivo_xml_path` — no hay
    nada que mantener por compatibilidad.
  - El % de comisión sugerido en el combo "Orden relacionada" sale del catálogo
    `Vendedor.porcentaje_comision_default` (no del snapshot congelado
    `OrdenCliente.porcentaje_comision_vendedor_principal_snap` de F1) — mismo criterio
    que Agencia: la snapshot de la orden es para lo que YA se pactó al cerrarla: la
    factura de comisión puede renegociar un % distinto y lo sugerido es solo un punto de
    partida editable.
  - Combo `GET /vendedores/ordenes-facturables?vendedor_id=`: solo OC `orden_cerrada`
    cuyo `vendedor_principal_id` sea el elegido (nunca por `vendedor_secundario_id`).
  - Router `router_vendedores` con los mismos 7 endpoints que `router_agencias`
    (list, combo, get, create, update, transición de estatus, autorizar — mismo gate de
    Dirección/Admin en `autorizar()`); adjuntos nuevos `factura_vendedor_pdf`/
    `factura_vendedor_xml` en `TipoAdjuntoFacturacion` con prefijo propio
    `facturacion/proveedor/vendedor/{pdf,xml}/`.
  - Migración Alembic `factura_vendedor` (tabla nueva) siguiendo los mismos criterios
    que las anteriores de F2 (`ROUND(x,2)` en el CHECK de suma, `NO ACTION` en FKs,
    columnas de archivo nullable sin `server_default`); aplicada y verificada en
    round-trip contra la RDS real.
  - Frontend: mirror exacto de `FacturaAgenciaForm`/`FacturasAgenciaPage` →
    `FacturaVendedorForm`/`FacturasVendedorPage`, con el mismo fix de StrictMode del
    ADR-088 en el efecto de "cambiar de vendedor limpia la orden elegida", y **sin**
    botón "Marcar pagada" desde el inicio (ADR-081 ya aplicado de entrada, no hay que
    corregirlo después). Entrada nueva `facturas_vendedor` ("De vendedores") en
    `facturacionRegistry.tsx`, dentro del grupo "Facturas recibidas", inmediatamente
    después de "De agencias" (el lugar donde el usuario pidió el menú).
- **Consecuencia:** el mismo % de comisión del vendedor ahora se captura y calcula en
  DOS lugares con propósitos distintos y sin relación automática entre sí: la snapshot
  de F1 (`OrdenCliente.porcentaje_comision_vendedor_principal_snap`, lo pactado al
  cerrar la orden) y la factura de comisión de F2 (`FacturaVendedor.
  porcentaje_comision_vendedor`, lo que realmente se le paga) — exactamente el mismo
  patrón ya existente entre `OrdenCliente.porcentaje_comision_agencia_snap` y
  `FacturaAgencia.porcentaje_comision_agencia`, así que no es una inconsistencia nueva.
- **Verificado:** backend — 11 pruebas nuevas (cálculo de comisión, sugerencia desde
  catálogo, denormalización de vendedor/orden, combo filtrado solo por
  `vendedor_principal_id`, edición reasignando vendedor/orden, validaciones 400/409,
  orden de lista por más reciente, captura/edición de PDF/XML) más 1 en
  `test_facturacion_adjuntos.py`; suite completa (`pytest app/tests/ -q`) y `ruff` en
  verde. Frontend — `FacturaVendedorForm.test.tsx` (8 pruebas) y
  `FacturasVendedorPage.test.tsx` (10 pruebas), paridad 1:1 con sus equivalentes de
  Agencia; suite `vitest` del módulo `facturacion` completa en verde (93/93); `tsc` y
  `eslint` limpios.

### ADR-090 — Auditoría de presentación: todo campo de dinero muestra 2 decimales, sin redondear (frontend, todos los módulos)

- **Estado:** aceptada · **Fecha:** 2026-09-18.
- **Contexto:** el usuario pidió una auditoría de TODO el sistema: donde se maneje un
  campo de tipo dinero, mostrar siempre 2 decimales y no redondear. Se confirmó
  explícitamente que el alcance es **solo presentación en pantalla** — NO se toca
  ningún cálculo del backend (IVA, comisiones, subtotales, totales siguen
  `.quantize(CENTAVOS)` exactamente igual que antes; cero riesgo fiscal). La auditoría
  encontró tres clases de bug repetidas en 5 módulos (F0 catálogos, F1 órdenes, F2
  facturación, F3 cobranza):
  1. Cuatro implementaciones de `fmtMoneda`/`fmtMonto` (una por módulo, duplicación a
     propósito — ver sus propios docstrings, "lo compartido va a `shared/`" no aplica
     porque cada una recibe distinto tipo de entrada) redondeaban por defecto vía
     `toLocaleString`, y solo una (`facturacion/format.ts`, desde ADR-084) tenía un
     `truncar` opcional para evitarlo — nadie lo usaba en producción.
  2. Dos pantallas mostraban dinero con **0 decimales**: `contrato/format.ts` (`fmtMonto`
     sin `{ full: true }`, usado en la lista de Contratos) y una copia inline idéntica
     en `AnuncianteDetailPanel.tsx` (monto del contrato en la sección anidada); y una
     tercera en `ordenes/format.ts` con `{ sinDecimales: true }` (importe de OI en el
     detalle de OC).
  3. ~15 formularios/pantallas hacían `valor.toFixed(2)` (redondea) ANTES de pasarle el
     string a `fmtMoneda` — el truncado interno de `fmtMoneda` ya no podía hacer nada,
     el redondeo ya había pasado. Afectaba KPIs de Cobranza/Requisiciones/Movimientos
     bancarios y los previews en vivo de comisión/IVA/total de los formularios de
     factura (Cliente, Afiliado, Agencia, Vendedor).
- **Decisión:**
  1. Las 5 implementaciones (`facturacion`, `cobranza`, `catalogos/tarifa`,
     `catalogos/contrato`, `ordenes/format.ts`) truncan SIEMPRE a 2 decimales, sin
     opción para desactivarlo — se quitan los parámetros `truncar`/`sinDecimales`/`full`
     de sus firmas (dejar la opción abierta ya demostró que nadie la usaba). El truncado
     corta el STRING antes de convertir a número cuando el valor entra como string
     (Decimal serializado del backend); para los pocos casos donde entra como `number`
     ya en memoria (`ordenes/format.ts`, previews en frontend), se trunca
     aritméticamente con `Math.trunc(v * 100) / 100`, mismo resultado.
  2. `AnuncianteDetailPanel.tsx` (copia inline duplicada) y `MoneyInput.tsx` (el input de
     captura, que redondeaba la vista al perder el foco aunque el valor real que se
     manda por `onChange` no se tocaba) se corrigen con el mismo criterio.
  3. Los ~15 sitios con `valor.toFixed(2)` antes de `fmtMoneda` se cambian a pasar el
     valor crudo (`String(valor)`) — el truncado ya lo hace `fmtMoneda`/`fmtMonto`, no
     hace falta (y no conviene) redondear dos veces antes de llegar ahí.
- **Consecuencia:** ninguna migración ni cambio de API — es presentación pura. Un monto
  que ya tenía exactamente 2 decimales (la inmensa mayoría, porque el backend ya los
  persiste así) se ve exactamente igual que antes; solo cambia el caso raro de un valor
  con más de 2 decimales de precisión (ruido de punto flotante en una suma/resta del
  cliente, o un preview calculado antes de guardar), que antes se redondeaba hacia
  arriba/abajo y ahora se corta.
- **Verificado:** `tsc --noEmit` y `eslint .` limpios en todo el frontend; suite
  `vitest` completa (277 pruebas de los módulos tocados en verde; los 2 fallos de
  `apiClient.test.ts` y los 10 de `auth`/`seguridad` son preexistentes, no relacionados
  — no se tocó ningún archivo de esos módulos en este cambio). Pruebas actualizadas:
  `facturacion/__tests__/format.test.ts` y `ordenes/__tests__/format.test.ts` (se quitan
  los casos de las opciones eliminadas, se prueba el truncado como comportamiento
  único).

### ADR-091 — `ContactoAnunciante`/`ContactoAgencia`: entidades NUEVAS (fuera de la spec BD v2), varios contactos por Anunciante/Agencia

- **Estado:** aceptada · **Fecha:** 2026-09-19 (F0-03).
- **Contexto:** el usuario pidió agregar, en los catálogos Anunciante y Agencia, la
  posibilidad de guardar VARIOS contactos — hoy cada entidad solo trae un contacto plano
  (`contacto_nombre`/`contacto_email`/`contacto_telefono`, 3 campos de la spec original).
  Como con `FacturaVendedor` (ADR-082), esto es una entidad nueva fuera de las 33 de la
  spec BD v2, así que antes de escribir código se confirmaron tres decisiones con el
  usuario:
  1. **¿Una tabla compartida o dos separadas?** → Respuesta: **dos separadas**
     (`ContactoAnunciante`/`ContactoAgencia`), cada una con FK simple a su padre — mismo
     patrón que `Marca` (anidada en Anunciante, F0-03 tanda 2). Se descartó una tabla
     única con discriminador de tipo: SQL Server no puede validar una FK contra dos
     tablas distintas, así que esa ruta pierde integridad referencial real.
  2. **¿Qué pasa con los 3 campos planos existentes?** → Respuesta: **quedan como
     LEGADO, sin tocar** — se quitan de los formularios de alta/edición (ya no se
     capturan) pero se siguen mostrando de solo lectura en el detalle si una fila vieja
     los trae (mismo criterio que `archivo_nombre`/`archivo_path` en Facturas tras
     separarse en PDF/XML).
  3. **¿Qué campos lleva cada contacto?** → Respuesta: nombre, teléfono, correo (los 3 de
     siempre) **+ puesto o cargo** (nuevo). Se descartó un flag "contacto principal": no
     se pidió y no había un caso de uso claro para ordenarlos o destacarlos.
- **Decisión:** mirror línea por línea de `Marca` (`app/modules/catalogos/anunciante.py`),
  una vez por cada entidad padre:
  - Modelo con `activo` (baja lógica, sin bloqueo por dependientes — no se pidió esa
    regla), FK `NO ACTION` al padre, mismos criterios de migración que las recientes de
    F2/F3.
  - CRUD completo vía `build_crud_router` + `GET /catalogos/contactos-anunciante/
    anunciante/{id}` y `GET /catalogos/contactos-agencia/agencia/{id}` para el panel
    anidado (mismo patrón que `GET /catalogos/marcas/anunciante/{id}`).
  - Frontend: `ContactoInlineForm` (nombre/puesto/teléfono/correo, con la misma
    validación de formato de correo que tenía el campo plano) + sección "Contactos"
    anidada con agregar/editar/desactivar en línea, en `AnuncianteDetailPanel.tsx` y
    `AgenciaCatalogPage.tsx` (esta última no tiene un `DetailPanel` propio — su detalle
    vive inline en la página). La sección "Contacto"/"Contacto comercial" (legado) solo
    se muestra si trae datos, con tag «Legado».
- **Consecuencia:** `AnuncianteForm`/`AgenciaForm` pierden los 3 campos de captura del
  contacto plano (con su validación de correo, que se movió a `ContactoInlineForm`); los
  tipos `Anunciante`/`Agencia` conservan los 3 campos legado de solo lectura (la API no
  cambió esos schemas). Ninguna migración de datos: son tablas nuevas, sin filas.
- **Verificado:** backend — 14 pruebas nuevas (`test_f0_contacto_anunciante_agencia.py`,
  mirror exacto de las de Marca: alta/listado por padre, padre inexistente en alta y
  edición, edición de campos, campos opcionales, activar/desactivar, aislamiento por
  padre) + suite completa (pytest) en verde; migración con round-trip
  `upgrade → downgrade → upgrade` verificado contra la RDS real; smoke test manual del
  ciclo completo (alta → listar → editar → desactivar) contra la API viva para ambas
  entidades. Frontend — `tsc --noEmit` y `eslint` limpios; sin pruebas de componente
  nuevas (`AnuncianteDetailPanel`/`AgenciaCatalogPage` no tenían suite previa que
  extender — igual que `Marca`, que tampoco la tiene).

### ADR-092 — Fix inmediato a ADR-091: Contactos también se capturan en el alta y se editan desde el formulario de edición, no solo desde el detalle

- **Estado:** aceptada · **Fecha:** 2026-09-20 (F0-03).
- **Contexto:** ADR-091 dejó la gestión de Contactos SOLO en el panel de detalle
  (solo lectura, `modo === "view"`) — igual que Marca. El usuario probó la pantalla y
  pidió dos cosas que Marca nunca tuvo: (1) poder agregar varios contactos **durante el
  alta**, antes de que el Anunciante/Agencia exista todavía, y (2) poder **modificarlos
  desde el formulario de edición**, no solo yendo de regreso al detalle de solo lectura.
- **Decisión:** `ContactosSection` (nuevo componente, uno por módulo) con DOS modos según
  si ya existe el id del padre:
  1. **Alta** (`anuncianteId`/`agenciaId` es `null` — el padre todavía no existe): los
     contactos capturados se guardan en un arreglo EN MEMORIA dentro del propio
     `AnuncianteForm`/`AgenciaForm` (`contactosNuevos`, estado local). No hay "Desactivar"
     en este modo (un contacto que nunca se guardó no tiene estado que desactivar), solo
     "Quitar" de la lista. Al enviar el formulario, el `onSubmit` ahora manda un SEGUNDO
     argumento (`contactosNuevos: ContactoFormData[]`) además del payload de la entidad;
     la página (`AnuncianteCatalogPage`/`AgenciaCatalogPage`) primero crea el
     Anunciante/Agencia y, ya con el id real, crea cada contacto uno por uno.
  2. **Edición** (id presente): mismo comportamiento que ya tenía el detalle — cada
     alta/edición/baja de un contacto pega DIRECTO al backend
     (`useContactosAnunciante`/`useContactosAgencia`), sin esperar al botón "Guardar
     cambios" del formulario (ese botón es solo para los campos propios de la entidad).
  3. `AnuncianteDetailPanel.tsx` y el bloque de detalle de `AgenciaCatalogPage.tsx` se
     refactorizan para usar el MISMO `ContactosSection` (antes tenían la lógica de
     add/editar/desactivar duplicada inline) — una sola implementación para los tres
     lugares donde aparece la sección (alta, edición, detalle), sin drift entre ellas.
- **Consecuencia:** `AnuncianteForm`/`AgenciaForm` ganan un prop opcional
  `anuncianteId`/`agenciaId` (presente solo en edición) y cambian la firma de `onSubmit`
  para incluir `contactosNuevos`; los llamadores existentes que ignoran el segundo
  argumento (la rama de edición, que siempre lo manda vacío) siguen compilando sin
  cambios (TypeScript permite un callback con menos parámetros de los que el tipo
  declara). No se tocó Marca: el usuario no pidió este mismo tratamiento ahí, y hacerlo
  hubiera sido alcance no pedido.
- **Verificado:** `tsc --noEmit` y `eslint` limpios en todo el frontend; suite `vitest`
  completa sin regresiones (294/306, los 12 fallos de `auth`/`seguridad`/`apiClient` son
  preexistentes). Sin pruebas de backend nuevas (ningún endpoint cambió, es
  reordenamiento puro de las mismas llamadas ya probadas en ADR-091).
- **Fix inmediato (mismo día):** al probarlo, capturar un contacto durante el alta y
  darle "Guardar" sacaba al usuario del formulario del anunciante/agencia sin guardar
  nada — ni el contacto ni el registro. **Causa raíz:** `ContactoInlineForm` seguía
  siendo un `<form>` propio (heredado de antes de ADR-092, cuando solo vivía en el
  detalle de solo lectura); al meterlo dentro de `ContactosSection` DENTRO del `<form>`
  de `AnuncianteForm`/`AgenciaForm`, quedó un `<form>` anidado dentro de otro — HTML
  inválido. El navegador aplana el anidado, así que el botón "Guardar" del contacto en
  realidad quedaba asociado al `<form>` EXTERIOR (el del anunciante/agencia): al hacer
  clic, disparaba el envío de ESE formulario, con validación de campos que casi nunca
  estaban completos todavía (de ahí que pareciera "sacar" al usuario sin guardar nada).
  **Corrección:** `ContactoInlineForm` (las dos copias, Anunciante y Agencia) cambia su
  raíz de `<form>` a `<div>`, y el botón "Guardar" pasa de `type="submit"` a
  `type="button"` con `onClick={() => void submit()}` — `handleSubmit` de
  react-hook-form no necesita un evento nativo de `<form>`, se puede invocar directo.
  Se agrega un `onKeyDown` en el `<div>` para que Enter siga guardando (se perdía al
  quitar el `<form>`). Verificado: `tsc`, `eslint` y `vitest` (294/306, mismos 12
  fallos preexistentes) en verde.

### ADR-093 — `AgenciaForm` validaba el RFC solo por longitud, no por formato (bug preexistente, expuesto al probar ADR-092)

- **Estado:** aceptada · **Fecha:** 2026-09-20 (F0-03).
- **Contexto:** al probar el alta de agencia con Contactos, un RFC de 13 caracteres pero
  con la forma incorrecta (5 letras antes de la fecha, en vez de 3-4 — p.ej.
  `MCCIN120815GH`) pasaba la validación del frontend (`AgenciaForm` solo checaba
  `min(12)`/`max(13)` de longitud) y tronaba hasta el backend, que SÍ valida el formato
  oficial MX completo (`_normaliza_rfc`/`RFC_REGEX` en `agencia.py`) y lo rechaza con un
  422 genérico ("Datos de entrada inválidos", sin señalar el campo) — el registro
  completo se perdía sin explicación clara de qué corregir. `AnuncianteForm` nunca tuvo
  este problema: ya validaba el RFC con la regex completa desde su alta original.
- **Decisión:** `AgenciaForm` adopta la MISMA regex que `AnuncianteForm`
  (`/^[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}$/i`, igual a la del backend) en vez del chequeo de
  longitud, con el mismo mensaje de error señalando el campo; el envío aplica
  `.toUpperCase()` (antes mandaba el RFC tal cual se escribió); el input gana
  `maxLength={13}` y `textTransform: uppercase` — misma UX que Anunciante.
- **Consecuencia:** ninguna — mismo campo, mismo tipo de dato; solo se adelanta al
  frontend una validación que el backend ya hacía, con un mensaje específico en vez de
  un 422 genérico.
- **Verificado:** `tsc --noEmit` y `eslint` limpios; suite `vitest` completa sin
  regresiones (294/306, mismos 12 fallos preexistentes).

### ADR-094 — Estaciones: pantalla propia (deja de vivir anidada en Afiliado), plaza de selección libre (revierte ADR-005), `siglas` nuevo, `ContactoAfiliado`

- **Estado:** aceptada · **Fecha:** 2026-09-20 (F0-01/F0-03).
- **Contexto:** el usuario pidió dos cambios sobre la pantalla "Afiliados y estaciones":
  (1) separarla en dos pantallas independientes — Afiliados y Estaciones (Emisoras) — con
  la nueva pantalla de Estaciones capturando Nombre, **Siglas** (campo nuevo), Frecuencia,
  Tipo de señal, **Plaza** (select) y **Afiliado** (select, solo activos); y (2) agregar
  Contactos múltiples a Afiliados, mismo patrón que ADR-091/092. El punto (1) entra en
  conflicto directo con ADR-005 (plaza de la Estación heredada del Afiliado, sin captura
  propia): la nueva pantalla pide Plaza como campo capturable. Se preguntó al usuario
  antes de programar (dos `AskUserQuestion`): ¿la Plaza de la Estación se selecciona libre
  e independiente del Afiliado, o se sugiere-pero-editable, o se mantiene heredada de solo
  lectura? → **selección libre e independiente**. ¿Estaciones se sigue gestionando también
  anidado en el detalle de Afiliado, o se quita de ahí y queda solo en la pantalla nueva?
  → **se quita de Afiliado, solo la pantalla nueva**.
- **Decisión:**
  1. **ADR-005 revertida.** `Estacion.plaza_id` deja de derivarse en el servicio
     (`_plaza_de_afiliado()` eliminado); `EstacionCreate.plaza_id` pasa a ser
     **obligatorio** y `EstacionUpdate.plaza_id` capturable, ambos validados contra el
     catálogo (`_verificar_plaza`, mismo patrón que `_verificar_afiliado`). Un afiliado y
     sus estaciones YA PUEDEN estar en plazas distintas — es un caso real de negocio
     (estación reasignada, cobertura cruzada), no un error de captura.
  2. **`Estacion` gana `siglas`** (`Unicode(20)`, opcional) — campo pedido, no existía en
     la spec v2 original ni en el modelo previo.
  3. **Pantalla `Estaciones` nueva** (`modules/catalogos/estacion/`, mismo patrón
     lista+detalle que el resto de F0): columnas Estación/Siglas/Tipo/Frecuencia/
     Plaza/Afiliado/Estatus; alta/edición con Plaza y Afiliado como selects
     independientes (Afiliado filtrado a `activo:true`); `afiliado_nombre`/`plaza_nombre`
     resueltos en el backend en batch (`nombres_de_afiliados`/`nombres_de_plazas`, una
     consulta cada una, sin N+1) para no repetir ese join en cada consumidor.
  4. **Afiliado ya no gestiona Estaciones.** `AfiliadoDetailPanel` conserva una sección
     "Estaciones" de SOLO LECTURA (vía `useEstacionesPorAfiliado`, nombre/frecuencia/
     plaza/tipo/estatus, sin botones) con la nota "Alta, edición y baja de estaciones:
     pantalla 'Estaciones'." — para no tener dos formas de hacer lo mismo. Se elimina
     `EstacionInlineForm.tsx` del módulo `afiliado` (movida su lógica, ya sin el bloque
     de plaza-heredada, a `EstacionForm.tsx` en el módulo nuevo).
  5. **`ContactoAfiliado`** (entidad nueva, fuera de la spec BD v2): mismo mirror exacto
     de `ContactoAnunciante`/`ContactoAgencia` (ADR-091/092) — tabla propia con FK a
     `afiliado`, CRUD completo, `ContactosSection` en modo dual (alta: en memoria vía
     `contactosNuevos`; edición/detalle: contra backend), `ContactoInlineForm` construido
     desde el inicio como `<div>` (no `<form>`) para evitar de raíz el bug de formularios
     anidados ya corregido en ADR-092. `AfiliadoForm` deja de capturar el contacto plano
     legado (`contacto_nombre`/`contacto_email`/`contacto_telefono`); el detalle lo sigue
     mostrando de solo lectura, con tag "Legado", solo si algún registro viejo lo trae.
  6. Router del catálogo de Estación: la ruta genérica `GET ""` del `build_crud_router` se
     reemplaza por una versión custom que acepta `afiliado_id`/`plaza_id` como filtros de
     query (mismo patrón que otros catálogos con filtros extra) — no se modificó
     `crud_router.py`.
- **Consecuencia:** `EstacionCreate.plaza_id` pasa de ausente/opcional a **requerido** —
  rompe implícitamente cualquier llamada externa que creara una `Estacion` sin plaza (no
  las había: la única vía era el formulario, ya actualizado). Migración
  `3d82c1b995f2` agrega `estacion.siglas` (nullable) y crea `contacto_afiliado`; aplicada
  y verificada en round-trip (`upgrade` → `downgrade` → `upgrade`) contra la RDS real. Los
  17 sitios de prueba que construían una `Estacion` vía el helper `_estacion()` se
  actualizaron para pasar `plaza_id` explícito; se reemplazaron los dos tests de herencia
  de ADR-005 por ocho nuevos (captura propia, plaza distinta a la del afiliado, reasignar
  en edición, plaza inexistente rechazada en alta/edición, siglas opcional,
  afiliado_nombre/plaza_nombre en el read) y se agregaron 7 tests de `ContactoAfiliado`.
  `catalogRegistry.tsx` gana la entrada "Estaciones" (grupo Operación, junto a
  "Afiliados"); el explorador (`CatalogosExplorerPage.tsx`) gana su contador de sidebar
  igual que el resto de catálogos.
- **Verificado:** backend — `ruff check` limpio, suite `pytest` completa en verde (F0-01
  actualizado + `test_f0_contacto_afiliado.py` nuevo, 7/7), migración aplicada y
  verificada en round-trip contra RDS real. Frontend — `tsc --noEmit` y `eslint` limpios
  en todo el proyecto (incluyendo el ajuste del import de `estacionApi` en
  `modules/ordenes/adapters/catalogosApi.ts`, que apuntaba al módulo `afiliado` movido);
  suite `vitest` completa sin regresiones (294/306, mismos 12 fallos preexistentes de
  `auth`/`seguridad`/`apiClient`, no relacionados).

### ADR-095 — Catálogo `Categoria`: renombrado a "Giro Empresarial" en toda la UI (entidad/campos sin cambio)

- **Estado:** aceptada · **Fecha:** 2026-09-20 (F0-04).
- **Contexto:** el usuario pidió renombrar el catálogo "Categorías" a "Giro Empresarial"
  en la pantalla (sidebar, título, formulario, filtros, el select de `categoria_id` dentro
  de `OrdenCliente` y el detalle de la orden).
- **Decisión:** cambio de texto puro en el frontend — **la entidad y sus campos
  (`Categoria`, `categoria_id`, `nombre_categoria`, `descripcion_categoria`) se mantienen
  intactos**, tal como exige `CLAUDE.md §13` (no renombrar entidades/campos respecto a la
  spec BD v2). Se actualizaron todos los textos visibles al usuario:
  `catalogRegistry.tsx` (label del sidebar), `CategoriaCatalogPage.tsx` (título,
  subtítulo, columna de lista, mensajes de carga/error/vacío, botón "+ Nuevo giro
  empresarial", placeholder de búsqueda, filtros Activos/Inactivos/Todos — antes en
  femenino por "categoría", ahora en masculino por "giro"), `CategoriaForm.tsx`
  (encabezado de sección) y, por consistencia (mismo concepto, mismo catálogo), el campo
  "Categoría comercial" del alta/edición de `OrdenCliente`
  (`OrdenClienteForm.tsx`/`OrdenClienteDetailPanel.tsx`) → "Giro empresarial".
- **Consecuencia:** ninguna a nivel de datos/API — mismo `categoria_id`, mismo endpoint
  `/catalogos/categorias`. Solo texto de UI.
- **Verificado:** `tsc --noEmit` y `eslint` limpios en todo el frontend; sin pruebas que
  aserten sobre el texto anterior ("Categoría"/"Categorías"), por lo que la suite
  `vitest` no requirió cambios.

### ADR-096 — `Afiliado` pierde `plaza_id`: la plaza es propiedad exclusiva de la Estación

- **Estado:** aceptada · **Fecha:** 2026-09-21 (F0-01).
- **Contexto:** el usuario reportó como bug que el catálogo de Afiliado sigue teniendo un
  campo Plaza: *"Se elimina el campo plaza del afiliado porque no es una propiedad del
  afiliado, es de la estación"*. Confirmado explícitamente: *"quiero que quites el campo
  plaza del catálogo afiliado y ese campo plaza pase a formar parte del catálogo de
  estaciones"* — la Estación YA tenía su propio `plaza_id` independiente desde ADR-094
  (captura libre, ya no heredada), así que el trabajo real es **eliminar** el `plaza_id`
  redundante que le quedaba a `Afiliado` desde la decisión histórica E-1/ADR-005, no
  moverlo (ya estaba en Estación).
- **Decisión:**
  1. **Backend:** se elimina la columna `plaza_id` de `Afiliado` (modelo, `AfiliadoCreate`/
     `AfiliadoUpdate`/`AfiliadoRead`), su FK y su índice (`ix_afiliado_plaza_id`) —
     migración `a12fc26a6504`. Se elimina también el campo derivado `plaza_nombre` de
     `AfiliadoRead` (ya no hay plaza que resolver) y los métodos
     `AfiliadoRepository.contar_activos_por_plaza`/`nombres_de_plazas`, que quedan sin
     objeto.
  2. **Consecuencia directa en Plaza:** `_pre_desactivar` de `PlazaService` YA NO puede
     contar "afiliados activos" (ese conteo dependía de `Afiliado.plaza_id`, que deja de
     existir) — se quita ese lado del bloqueo. Plaza ahora solo bloquea su baja por
     **estaciones activas**. `PlazaService.__init__` pierde el parámetro `afiliado_repo`
     (ya no lo usa).
  3. **Migración (SQL Server):** la FK de `afiliado.plaza_id` se creó SIN nombre explícito
     en `7300e6f940a3`, así que SQL Server le asignó un nombre de sistema no determinista
     — se descubre y suelta dinámicamente vía `sys.foreign_keys` antes de soltar la
     columna (mismo patrón que `_drop_default_constraint_mssql` de `a4c7fe6279b2`/ADR-067,
     adaptado de DEFAULT a FOREIGN KEY constraints). El índice sí es determinista
     (`ix_afiliado_plaza_id`), se suelta por nombre directo. Verificado en round-trip
     (`upgrade` → `downgrade` → `upgrade`) contra la RDS real.
  4. **`backend/scripts/seed_dev.py`:** el seed de `Afiliado` deja de pasar `plaza_id`;
     la tupla `AFILIADOS` pierde su campo `plaza_clave` (ya no se usa — cada `Estacion`
     en `ESTACIONES` sigue capturando su propia plaza, sin cambios ahí).
  5. **Frontend — módulo `afiliado`:** se quita `plaza_id`/`plaza_nombre` de los tipos, el
     select de Plaza y su validación Zod del formulario (alta y edición), la columna
     "Plaza principal" de la lista y la línea de plaza en el detalle. `catalogosCache.ts`
     (módulo `ordenes`) pierde el campo `plaza_id`, muerto en `AfiliadoRef` (ningún
     consumidor lo leía).
  6. **Frontend — módulo `plaza`:** el manejo del 409 `dependencias_activas` deja de
     esperar `afiliados_activos` en `detalles`, solo `estaciones_activas`.
- **Consecuencia:** ninguna entidad queda sin plaza resoluble — `Estacion.plaza_id`
  (ADR-094) sigue siendo la única fuente de verdad, y `OrdenEstacion.plaza_id` ya se
  resolvía desde la Estación, no desde el Afiliado. Nada en F1/F2/F3 leía
  `Afiliado.plaza_id` (confirmado por búsqueda exhaustiva antes de implementar).
- **Verificado:** backend — `ruff check` limpio, suite `pytest` completa en verde (61
  tests, incluye los 2 archivos de F0-01/ContactoAfiliado reescritos para el nuevo
  helper `_afiliado()` sin `plaza_id`, y el ajuste mecánico de `plaza_id=` en las 7
  fixtures `Afiliado(...)` de los tests de F1-F3 que solo necesitaban satisfacer el FK
  NOT NULL, sin aserciones sobre el valor). Migración `a12fc26a6504` aplicada y
  verificada en round-trip contra RDS real. Frontend — `tsc --noEmit` y `eslint` limpios
  en todo el proyecto; suite `vitest` completa sin regresiones (294/306, mismos 12
  fallos preexistentes de `auth`/`seguridad`/`apiClient`, no relacionados).

### ADR-097 — Tarifas: de "por plaza + vigencia" a "por estación + producto, sin vigencia"

- **Estado:** aceptada · **Fecha:** 2026-09-21 (F0-02).
- **Contexto:** el usuario reportó como bug el diseño original de F0-02 (ADR-015, fiel a
  la spec BD v2): *"EN EL CATALOGO DE TARIFAS QUITA NUEVA TARIFA QUITA LOS CAMPOS
  VIGENCIA DESDE Y HASTA YA NO DEBEN IR, QUITA EL CAMPO PLAZA Y CAMBIALO POR NOMBRE DE LA
  EMISORA CON UN SELECTOR QUE TRAIGA LAS EMISORAS Y JUSTO ABAJO AGREGA UN SELECTOR CON
  LOS CAMPOS: Producto: Spot/Mención/Control remoto/Patrocinio (se selecciona)"*. Antes de
  implementar se investigó el alcance completo (agente de exploración): la validación de
  solapamiento por vigencia vive enteramente dentro de `tarifa.py` (repo + servicio, sin
  dependientes externos); el único consumidor fuera del módulo es
  `OrdenEstacionDetailPanel.tsx` (F1), que solo LEE la tarifa de referencia para mostrar un
  desvío informativo (nunca prellenaba `precio_spot` en el formulario de captura); y
  `Estacion` (ADR-094) ya es un catálogo maduro e independientemente seleccionable, con su
  propia plaza — un reemplazo natural para el `plaza_id` de Tarifa.
- **Decisión:**
  1. **`plaza_id` → `estacion_id`** (FK a `Estacion`): el formulario captura "Nombre de la
     emisora" (select de estaciones activas), no "Plaza". El derivado `plaza_nombre`/
     `plaza_estado` se reemplaza por `estacion_nombre`.
  2. **`vigencia_desde`/`vigencia_hasta` eliminados por completo** — ya no hay tarifas con
     periodo de vigencia. Con ellas cae la validación de solapamiento de fechas y el
     filtro derivado Vigentes/Expiradas (E-1/E-3 de ADR-015, ver nota en esa entrada).
     Al desaparecer el filtro extra, la ruta `listar` custom del router ya no hace falta:
     `build_crud_router` genérico alcanza (la búsqueda `q` sigue en
     `TarifaRepository._apply_filters`, independiente de la ruta).
  3. **`producto`** (entidad NUEVA, fuera de la spec BD v2): enum
     `spot│mencion│control_remoto│patrocinio`, selector justo debajo de la emisora, tal
     como se pidió. Coexiste con `duracion_spot` (20s/30s/60s/mencion) — son dimensiones
     distintas (aunque ambas tengan un valor llamado "mención"): `duracion_spot` es cuánto
     dura un spot: `producto` es qué tipo de colocación publicitaria es. No se pidió tocar
     `duracion_spot`, así que se dejó intacto.
  4. **"Sin duplicado activo" reemplaza "sin solapamiento":** sin fechas que solapar, la
     regla equivalente que preserva la intención original (no dos precios activos
     ambiguos para la misma combinación) es: no puede existir otra tarifa **activa** con
     la misma combinación estación+tipo_senal+duracion_spot+producto. Se valida al crear,
     editar y reactivar, mismo criterio que antes → 409 `conflicto`.
  5. **Migración `96798afba3cc`:** la FK de `plaza_id` y su índice SÍ tenían nombre
     explícito (`fk_tarifa_plaza_plaza`/`ix_tarifa_plaza_plaza_id`, a diferencia de la FK
     anónima de `afiliado.plaza_id` en ADR-096), así que se sueltan por nombre directo,
     sin descubrimiento dinámico. Sin migración de datos: no hay un mapeo 1:1 determinista
     de plaza→estación (una plaza tiene N estaciones) y la tabla solo traía datos mock de
     `seed_dev.py` (reseedable) — se vacía antes de recomponer columnas.
  6. **`seed_dev.py`:** las 8 tarifas mock se re-mapean 1:1 de su plaza original a la
     estación de esa plaza con el mismo tipo de señal (p.ej. `ta1` plaza `pl1`/fm → ahora
     estación `es6`, la única fm de esa plaza); `producto` se siembra como `"spot"` para
     las 8 (el mock no distinguía producto — valor por defecto razonable, documentado como
     hallazgo en el propio seed).
  7. **Consecuencia en Plaza (F0-01):** la sección "Tarifas vigentes" del panel de detalle
     de Plaza (que combinaba `plaza_id` + `activo` + `vigencia=vigente`) se retira por
     completo junto con su hook `useTarifasVigentesPorPlaza` — ninguno de los dos
     conceptos que la alimentaban sigue existiendo.
  8. **Consecuencia en Órdenes (F1):** `tarifaReferencia()` en
     `modules/ordenes/state/catalogosCache.ts` pasa a buscar por `estacion_id` en vez de
     `plaza_id` — más directo, ya que `OrdenEstacionDetailPanel.tsx` ya resuelve la
     `Estacion` de la `OrdenEstacion` antes de llamarla.
- **Consecuencia:** el modelo de `TarifaPlaza` se aleja de la spec BD v2 (que la definía
  por plaza y con vigencia) — desviación consciente por petición explícita del usuario,
  documentada aquí y en la ficha `docs/modulos/f0-catalogos/f0-02-tarifas.md`. El nombre
  de la entidad/tabla (`TarifaPlaza`/`tarifa_plaza`) se conserva sin cambio (mismo
  criterio que ADR-096 con `Afiliado`): renombrarla habría sido un cambio de alcance
  mayor no pedido, y el nombre desactualizado se documenta en vez de arrastrar una
  migración de renombrado.
- **Verificado:** backend — `ruff check` limpio, suite `pytest` completa en verde (61
  tests, incluye `test_f0_02_tarifas.py` reescrito: 23 casos — neta/redondeo, ausencia de
  vigencia, duplicado activo y reactivación, dependencia de Estación, enums incl.
  `producto`, búsqueda por nombre/siglas/notas, enriquecimiento). Migración `96798afba3cc`
  aplicada y verificada en round-trip (`upgrade` → `downgrade` → `upgrade`) contra RDS
  real. Frontend — `tsc --noEmit` y `eslint` limpios en todo el proyecto; suite `vitest`
  completa sin regresiones (294/306, mismos 12 fallos preexistentes de
  `auth`/`seguridad`/`apiClient`, no relacionados).

### ADR-098 — `DuracionSpot` pierde el valor `mencion` (ya vive solo como `producto`)

- **Estado:** aceptada · **Fecha:** 2026-09-21 (F0-02/F1).
- **Contexto:** el usuario, al ver el selector "Duración del spot" de la pantalla de
  Tarifas mostrando "Mención" junto a 20/30/60 segundos (captura de pantalla), reportó
  como bug: *"Quitar el valor mención en tarifas y donde se use"*. Es la ambigüedad que
  ya se había anotado como riesgo consciente en ADR-097 (`producto` y `duracion_spot`
  compartían un valor con el mismo nombre, "mención", pero significados distintos: una
  duración de spot vs. un tipo de colocación publicitaria) — el usuario confirma que
  "Mención" debe vivir SOLO como `producto`.
- **Decisión:** se retira `MENCION`/`"mencion"` del enum compartido `DuracionSpot`
  (`app/shared/enums.py`, ADR-032), usado por **tres** tablas: `TarifaPlaza` (F0-02),
  `OrdenCliente` y `OrdenEstacion` (F1). Queda `20s│30s│60s`. `ProductoTarifa` (ADR-097)
  no se toca — "Mención" sigue siendo un `producto` válido.
- **Consecuencia:** los 3 CHECK constraints (`ck_tarifa_plaza_duracion_spot`,
  `ck_orden_cliente_duracion_spot`, `ck_orden_estacion_duracion_spot`) se actualizan para
  ya no aceptar `'mencion'`. Se verificó contra RDS que ninguna fila de las tres tablas
  tenía `duracion_spot = 'mencion'` — sin datos que migrar. En frontend, `TarifaForm.tsx`
  (`DURACION_SPOT_OPCIONES`) y `OrdenClienteForm.tsx` (`OPCIONES_DURACION`, que ya
  angostaba el dropdown de 8 valores de la demo a los 4 reales del backend, F1 tanda 1)
  bajan a 3 valores.
- **Verificado:** backend — `ruff check` limpio, suite `pytest` completa en verde (61
  tests; ningún fixture usaba `duracion_spot="mencion"`, solo `producto="mencion"` en
  `test_f0_02_tarifas.py`, que no se tocó). Migración `8fb8151c75c3` aplicada y
  verificada en round-trip contra RDS real (constraint definitions leídas directo de
  `sys.check_constraints` antes/después). Frontend — `tsc --noEmit` y `eslint` limpios;
  suite `vitest` sin regresiones (294/306, mismos 12 fallos preexistentes).

### ADR-099 — `TarifaPlaza.tarifa_bruta`/`descuento_pct` como PARÁMETROS SENSIBLES

- **Estado:** aceptada · **Fecha:** 2026-09-21 (F0-02).
- **Contexto:** el usuario, mostrando una captura del panel de detalle de Tarifas junto a
  la de "Historial de cambios de comisión" de otro catálogo, pidió: *"en el catálogo de
  tarifa, cada ves que hagan un cambio en la tarifa bruta o en el descuento que se guarde
  el log de quien lo hizo de como estaba antes y ahora"*, señalando el ejemplo existente
  como guía. Esa "guía" es el mecanismo de "parámetro sensible" ya establecido para
  Agencia/Vendedor/Contrato (ADR-016: permiso por campo + `motivo_cambio` + bitácora en
  `LogCambioParametro`) y su lectura acotada (ADR-021: `GET .../{id}/historial`) — se
  investigó el mecanismo exacto antes de implementar, para replicarlo sin inventar una
  variante nueva.
- **Decisión:**
  1. **Mismo mecanismo, aplicado a `tarifa_bruta` y `descuento_pct`:** cada uno se marca
     como PARÁMETRO SENSIBLE; el alta audita ambos con `anterior=None` (sin exigir
     motivo); la edición exige `field_permissions.verificar` (hoy: solo Admin, mismo
     placeholder de F0) y `motivo_cambio` (transitorio, solo en `TarifaPlazaUpdate`) SOLO
     si el campo efectivamente cambió, y audita cada campo cambiado por separado —mismo
     patrón per-campo que Agencia (un `registrar_cambio_sensible` por campo), no el canal
     dedicado con permiso especial que usa `OrdenCliente.actualizar_comisiones`, porque
     Tarifa no tiene ese caso (edición siempre por el área Admin del catálogo, sin
     excepción de área como Dirección).
  2. **Dos campos sensibles en una entidad — SIN precedente exacto (Agencia/Vendedor/
     Contrato tienen uno cada uno):** se resolvió con UN solo "Motivo del cambio"
     compartido en la pantalla, requerido si CUALQUIERA de los dos cambió — mismo
     criterio ya usado por `OrdenClienteForm.tsx` para sus 3 % de comisión (un motivo
     compartido, validado a mano en el submit porque el schema de Zod no conoce los
     valores originales al definirse). En el backend esto se traduce en llamar
     `audit.registrar_cambio_sensible` una vez por campo que cambió, con el mismo
     `motivo` para ambas llamadas.
  3. **`GET /catalogos/tarifas/{id}/historial`** (ADR-021): mismo endpoint/formato que
     Agencia — protegido por `catalogos:leer` (lectura abierta a todas las áreas; solo la
     escritura es Admin-only).
  4. **Sin migración:** no se agrega ninguna columna — `LogCambioParametro` ya existe
     (ADR-016) y el `entidad="TarifaPlaza"` la distingue de las demás entidades
     auditadas. `motivo_cambio` es transitorio (solo en el schema `Update`, nunca en
     Create/Read, nunca persiste).
- **Consecuencia:** ninguna a nivel de esquema. `TarifaPlazaCreate` gana la PK explícita
  (`payload["tarifa_plaza_id"] = uuid4()`) antes de auditar el alta, mismo patrón que
  `Agencia._pre_create` — para poder registrar el `entidad_id` real desde la primera
  auditoría, en vez de esperar a que el repositorio genere el id por su cuenta.
- **Verificado:** backend — `ruff check` limpio, suite `pytest` completa en verde (61
  tests; `test_f0_02_tarifas.py` gana 10 casos nuevos: alta audita ambos campos con
  `anterior=None`, edición con motivo audita, un solo motivo audita los dos campos
  cambiados, edición sin motivo rechazada, edición por área no-Admin rechazada, mismo
  valor no audita, campo no sensible no audita, `motivo_cambio` no es columna, historial
  completo con alta+edición, historial de tarifa inexistente → 404). Sin migración que
  aplicar/verificar (no toca el esquema). Frontend — `tsc --noEmit` y `eslint` limpios en
  todo el proyecto; suite `vitest` sin regresiones (294/306, mismos 12 fallos
  preexistentes de `auth`/`seguridad`/`apiClient`, no relacionados).

### ADR-100 — Se elimina el checklist de Vo.Bo. de OrdenCliente: guardar pasa directo a `capturada`

- **Estado:** aceptada · **Fecha:** 2026-09-22 (F1, fase 1 del rediseño "Orden de
  Servicio y Orden de Transmisión").
- **Contexto:** el usuario pidió un rediseño grande de Órdenes (renombrar OC/OE a "Orden
  de Servicio"/"Orden de Transmisión", unificar su alta, cambiar cómo se asignan
  estaciones, etc.). Como parte del **Flujo base** (fase 1 de 5 del rediseño, la primera
  aprobada para implementar), preguntado explícitamente "¿el checklist de Vo.Bo. sigue
  igual?", el usuario contestó: *"solo rename texto en la UI"* para el resto del rediseño,
  pero para este punto específico: *"correcto la Orden ya pasa directo a capturada"* — es
  decir, se elimina el checklist por completo, no solo se renombra. El checklist
  (`OrdenClienteVoBoItem`, 10 ítems fijos, transición `recibida → capturada` gateada) era
  **100% un agregado del proyecto** (ADR-033), no algo de la spec BD v2: la spec solo
  define el enum de `estatus_orden`, sin mecanismo de aprobación intermedio.
- **Decisión:**
  1. **`OrdenClienteService.create()`** ya no acepta `revision_checklist`/`dar_vobo`: guarda
     y fija `estatus_orden = capturada` de forma incondicional. Se eliminan por completo
     `vobo_toggle()`/`dar_vobo()` del servicio, `listar_vobo()` del repositorio, y los 3
     endpoints `GET/PATCH .../vobo/*` + `POST .../dar-vobo` del router.
  2. **`recibida` sigue en el enum** (la spec lo define) pero queda **inalcanzable** por
     el flujo normal — mismo tipo de hueco ya documentado para `cancelada` (ADR-035): no
     se elimina el valor del `CHECK`/`StrEnum`, solo deja de producirse.
  3. **Migración** `51d8601f7779`: `DROP TABLE orden_cliente_vobo_item` (sin migración de
     datos — solo guardaba bitácora del propio checklist, sin nada más colgando). El
     `downgrade()` recrea la tabla con la DDL original exacta.
  4. **Frontend:** se elimina `ChecklistVoBo.tsx`, las constantes/funciones de checklist
     en `constants.ts` (`ODC_REVIEW_CHECKLIST`/`isChecklistComplete`/`checklistProgress`/
     `ChecklistItem`), el campo `revision_checklist` de `OrdenCliente`/`OrdenClienteInput`
     (`types.ts`), y todo el wiring de `dar-vobo`/`vobo` en los adaptadores
     (`escrituraApi.ts`, `ordenesApi.ts`, `toApi.ts`, `fromApi.ts`, `refrescar.ts`,
     `cargarEstadoReal.ts`). El formulario (`OrdenClienteForm.tsx`) queda con un solo
     botón "Guardar" (create) / "Guardar cambios" (edit) — sin "Dar Vo.Bo.". El gate de
     `OrdenClienteDetailPanel.tsx` que bloqueaba "+ Asignar estaciones" mientras la OC
     estuviera "sin Vo.Bo." se elimina (ya no aplica: toda OC nace `capturada`).
  5. **Solo rename de texto** (mismo criterio que ADR-095, Categoria→Giro Empresarial):
     las claves TypeScript internas del "vocabulario v5" (`orden_cliente_sin_vobo`/
     `orden_cliente_con_vobo` como identificadores, `MAPA_ESTATUS_OC` en
     `adapters/vocabulario.ts`) **no se tocan** — solo cambian los `STATUS_LABELS` que se
     muestran ("1.1 ODC sin Vo.Bo."→"1.1 Recibida", "1.2 Con Vo.Bo."→"1.2 Capturada") y
     los nombres de pantalla ("Órdenes del cliente"→"Órdenes de Servicio", "Órdenes
     internas"→"Órdenes de Transmisión", en `constants.ts`/`OrdenesExplorerPage.tsx`/
     páginas y paneles de detalle). `numero_orden_cliente` (el número de orden PROPIO del
     cliente) no se renombra: es un dato distinto al nombre de la pantalla.
- **Consecuencia:** `OrdenEstacionService.create()` exige `oc.estatus_orden` en
  `(capturada, en_transmision, en_verificacion)` — precondición ya satisfecha
  automáticamente (antes requería pasar primero por Vo.Bo.; ahora toda OC recién creada
  ya está en `capturada`). Sin cambio necesario en esa precondición.
- **Verificado:** backend — `ruff check` limpio en los archivos tocados; suite `pytest`
  completa en verde tras arreglar `test_f1_03/05/06_*.py` y `scripts/seed_dev.py`
  (`MAPEO_ESTATUS_OC` pierde la entrada `orden_cliente_sin_vobo→recibida`, ya sin ningún
  mock que la use). Migración `51d8601f7779` aplicada y verificada en round-trip completo
  (`upgrade`→`downgrade`→`upgrade`) contra la RDS real de desarrollo
  (`devapps.../GRC-OIR`): se confirmó por SQL crudo (`sys.check_constraints`,
  `sys.tables`) que cada paso deja el esquema exactamente como se espera. Frontend —
  `tsc --noEmit` y `eslint` limpios (2 warnings preexistentes, sin relación); suite
  `vitest` sin regresiones nuevas (287/299, mismos 12 fallos preexistentes de
  `auth`/`seguridad`/`apiClient`).

### ADR-101 — `OrdenEstacion`: se permite `precio_spot > OrdenCliente.precio_unitario` (margen OIR negativo)

- **Estado:** aceptada · **Fecha:** 2026-09-22 (F1, fase 1 del rediseño, junto con ADR-100).
- **Contexto:** el candado que impedía capturar una `OrdenEstacion` con `precio_spot`
  mayor al `precio_unitario` de su `OrdenCliente` (rechazaba con `DomainError`) era, igual
  que el checklist de Vo.Bo., un agregado no pedido por la spec BD v2 — la spec solo
  define las fórmulas de `porcentaje_participacion_oir`/`importe_oir` sin exigir que el
  resultado sea positivo. El usuario pidió explícitamente quitarlo, y ante la pregunta de
  qué hacer con el % OIR cuando eso pase, contestó: *"yo concidero manejar números
  negativos por ahora más adelante revisamos ese punto"*.
- **Decisión:**
  1. Se elimina el bloqueo en `OrdenEstacionService.create()`/`update()` (el
     `if data.precio_spot > oc.precio_unitario: raise DomainError(...)`).
  2. **CHECK constraints relajados** en `orden_estacion`: `ck_orden_estacion_pct_oir` pasa
     de `>= 0 AND <= 100` a solo `<= 100` (el tope superior sigue aplicando — matemáticamente
     no se puede superar con `precio_spot >= 0`); se eliminan
     `ck_orden_estacion_importe_oir`/`ck_orden_estacion_iva_oir`/`ck_orden_estacion_total_oir`
     (ya no exigen `>= 0`). El lado "emisora" (`importe_emisora`/`iva_emisora`/
     `total_emisora`) **no cambia**: `importe_emisora = importe_estacion - importe_oir` se
     vuelve MÁS grande (nunca negativo) cuando `importe_oir` se vuelve negativo, así que su
     CHECK `>= 0` se deja intacto. Los 3 CHECK de invariante de suma tampoco cambian:
     valen algebraicamente sin importar el signo.
  3. **Migración** `51d8601f7779` (compartida con ADR-100): dialect-branch SQLite/mssql
     para el drop/recreate de los 4 CHECK constraints; `downgrade()` los restaura tal cual
     estaban.
  4. **Frontend:** se elimina el mismo candado duplicado del lado cliente
     (`tarifaEstMayorQueCliente` en `OrdenEstacionForm.tsx`) — ya no bloquea "Guardar" ni
     muestra el error inline; el panel "Cálculos en vivo" sigue mostrando `% participación
     OIR` (ahora puede salir negativo, p.ej. "-50%").
- **Consecuencia:** el margen OIR negativo se propaga sin más ajuste a
  `iva_oir`/`total_oir` (mismas fórmulas, ahora con signo). Pendiente explícito del
  usuario, no resuelto aquí: si el negocio más adelante quiere limitar qué tan negativo
  puede llegar a ser (hoy no hay piso).
- **Verificado:** mismo verificado que ADR-100 (backend/frontend/migración compartidos —
  ver arriba). Casos nuevos en `test_f1_05_ordenes_escritura.py`:
  `test_crear_oe_precio_mayor_a_tarifa_cliente_permite_pct_oir_negativo` y
  `test_editar_oe_permite_tarifa_mayor_a_la_de_la_oc_con_pct_oir_negativo` (20 spots *
  1500 = 30000; % OIR = (1000-1500)/1000*100 = -50.0; importe_oir = 30000 * -50/100 =
  -15000.00). Nuevo caso en `OrdenEstacionForm.test.tsx` cubre el mismo escenario en el
  frontend (tarifa 1500 > precio_unitario 1000 → "-50%" visible, Guardar habilitado).

### ADR-102 — Asignar estaciones: tarifa del catálogo sugerida + auditoría condicional (Fase 2 del rediseño)

- **Estado:** aceptada · **Fecha:** 2026-09-22 (F1, fase 2 del rediseño "Orden de
  Servicio y Orden de Transmisión", continuación de ADR-100/ADR-101).
- **Contexto:** la especificación original del rediseño (fase 2 de 5, aprobada para
  implementar tras la fase 1) pedía: al asignar una estación a una Orden de Servicio, el
  usuario elige Estación → Producto (Spot/Mención/Control remoto/Patrocinio) → Duración,
  y el sistema auto-carga la tarifa del catálogo (`TarifaPlaza`, F0-02), editable, con el
  mismo mecanismo de bitácora que sus parámetros sensibles (`tarifa_bruta`/
  `descuento_pct`, ADR-099). Dos decisiones se resolvieron con el usuario antes de
  programar (`AskUserQuestion`, ver hilo de la conversación):
  1. **Duración:** se mantiene heredada de la Orden de Servicio (sin cambio de
     arquitectura) — NO se independiza por estación en esta fase. Solo el Producto es
     nuevo y se elige por estación.
  2. **Permiso de sobrescritura:** Ventas sigue capturando/editando `precio_spot`
     LIBREMENTE (sin candado de `field_permissions`, a diferencia de
     `TarifaPlaza.tarifa_bruta`/`descuento_pct`, hoy solo-Admin) — se audita SOLO cuando
     el valor final no coincide con la tarifa sugerida, exigiendo entonces
     `motivo_cambio_tarifa`. Mismo criterio ya usado por
     `OrdenClienteService.actualizar_comisiones` (ADR-029): el placeholder genérico
     "solo Admin" no encaja porque el capturista normal de Órdenes es Ventas.
- **Decisión:**
  1. **`catalogos/tarifa.py`:** nuevos filtros `estacion_id`/`tipo_senal`/
     `duracion_spot`/`producto` en el listado (`TarifaListParams`) — se retira la ruta
     `listar` genérica de `build_crud_router` y se registra una propia con esos query
     params (mismo patrón que Estación/Anunciante/Contrato/ConstantesSistema, ADR-015
     E-3) — evita el problema de colisión de rutas que tuvo `/clientes/vobo` antes de
     ADR-100 (un `GET /tarifas/buscar` agregado DESPUÉS de `/{item_id}` habría sido
     interceptado por esa ruta genérica).
  2. **`ordenes/orden_estacion.py`:** nueva columna `producto_tarifa` (`ProductoTarifa`
     del catálogo Tarifa), elegida por estación — **NO reutiliza** la columna `producto`
     ya existente en esta tabla (esa es "Campaña", texto libre heredado de
     `OrdenCliente.producto`, un concepto distinto). Nullable (filas sembradas antes de
     esta fase no la tienen); `OrdenEstacionCreate` sí la exige, `OrdenEstacionUpdate` es
     opcional (no fuerza a elegirla al editar una OE vieja sin este dato). Migración
     `5b3010573980`.
  3. **Tarifa sugerida + auditoría condicional:** en `create()`/`update()`, el servicio
     resuelve `Estacion.tipo_senal` (vía la FK ya cargada) + `duracion_spot` (heredada de
     la OC) + `producto_tarifa` (elegido), busca la tarifa ACTIVA para esa combinación
     exacta (reusa `TarifaRepository.existe_duplicado_activo`, mismo criterio "sin
     duplicado activo" de ADR-097) y, **solo si** `precio_spot` no coincide con
     `tarifa_neta`, exige `motivo_cambio_tarifa` (400 si falta) y registra en
     `LogCambioParametro` (`entidad="OrdenEstacion"`, `campo="precio_spot"`,
     `anterior=tarifa_neta`, `nuevo=precio_spot`) vía `audit.log_cambio_parametro`
     directo — **sin** pasar por `audit.registrar_cambio_sensible`/
     `field_permissions.verificar` (por la decisión 2 de arriba). Si no hay ninguna
     tarifa activa para la combinación, no hay nada contra qué comparar y no se audita
     nada (mismo comportamiento 100% libre que antes de esta fase).
  4. **`GET /ordenes/estaciones/{id}/historial-tarifa`:** mismo endpoint/formato que
     `GET /catalogos/tarifas/{id}/historial` (reusa `BaseService.historial()`, ya
     heredado por `OrdenEstacionService`).
  5. **Frontend:** `catalogosCache.ts` gana `producto`/`tarifa_neta` en `TarifaRef` (antes
     solo tenía 6 de los 12 campos del backend) + `tarifaReferencia()` gana un 4º
     parámetro opcional `producto` (antes solo filtraba por
     estación+tipo_señal+duración, ambiguo si hay más de un producto para la misma
     combinación); el cache ahora solo trae tarifas ACTIVAS (`activo: true` en el fetch).
     `OrdenEstacionForm.tsx` gana un select "Producto" y auto-llena `precio_spot` al
     resolver Estación+Producto (con un `ref` que recuerda la ÚLTIMA sugerencia aplicada,
     para no pisar un valor que el usuario ya escribió a mano); si el precio final
     diverge de la tarifa sugerida, exige "Motivo del cambio de tarifa" antes de dejar
     guardar. `OrdenEstacionDetailPanel.tsx` (el único consumidor previo de
     `tarifaReferencia`, ADR-097) ahora le pasa `oe.producto_tarifa` para que su cálculo
     de "desvío" ya no sea ambiguo entre productos.
- **Consecuencia:** ninguna sobre el candado de permiso existente de `TarifaPlaza`
  (`tarifa_bruta`/`descuento_pct` siguen solo-Admin, sin cambio) — este ADR crea un
  segundo criterio de auditoría (condicional, sin permiso) deliberadamente distinto,
  documentado aquí para que no se confunda con el de ADR-099 en revisiones futuras.
- **Verificado:** backend — `ruff check` limpio; suite `pytest` completa en verde (64
  tests; 6 nuevos en `test_f1_05_ordenes_escritura.py` cubren: sin tarifa en catálogo no
  audita, precio igual a la sugerida no audita, precio distinto sin motivo → 400, precio
  distinto con motivo audita con los valores correctos, mismo par de casos en `update()`).
  Migración `5b3010573980` aplicada y verificada en round-trip completo
  (`upgrade`→`downgrade`→`upgrade`) contra la RDS real de desarrollo, confirmado por SQL
  crudo (columna + CHECK). Frontend — `tsc --noEmit` y `eslint` limpios (2 warnings
  preexistentes, sin relación); suite `vitest` sin regresiones nuevas (287/299, mismos 12
  fallos preexistentes de `auth`/`seguridad`/`apiClient`).

### ADR-103 — "Material a Transmitir": audios de OrdenEstacion (Fase 3 del rediseño)

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, fase 3 del rediseño "Orden de
  Servicio y Orden de Transmisión", continuación de ADR-100/101/102).
- **Contexto:** la especificación original pedía poder subir uno o más archivos de audio
  (el material real a transmitir) a una Orden de Transmisión, descargables, con una
  regla de asignación por defecto: si solo hay un audio, se usa para todos los días; si
  hay varios, el primero es el default y cada día puede sobrescribirlo por su cuenta. El
  formato debía ser "los más conocidos en audio", tope 15 MB (ambos "modificables en un
  futuro" — palabras del usuario). Investigación previa confirmó que el mecanismo
  existente de adjuntos (`app/modules/ordenes/adjuntos.py` + `build_adjuntos_router`,
  ADR-042) asume EXPLÍCITAMENTE "un archivo por campo, sin lista" — la premisa central
  que esta fase rompe para el caso de audio, por eso es un ADR nuevo y no una enmienda al
  042. Dos decisiones se resolvieron con el usuario antes de programar
  (`AskUserQuestion`): (1) lista de formatos → mp3/wav/ogg (los 3 cuya firma de contenido
  cae en el byte 0, verificable con el mismo mecanismo `startswith` que ya usa
  `leer_adjunto`; m4a/aac quedan fuera por ahora — su firma vive en el byte 4, no vale la
  pena generalizar el chequeo para un caso no pedido); (2) flujo de captura → la sección
  se habilita EN LA MISMA pantalla justo después de "Guardar" (no en un paso de "editar"
  aparte), porque subir un audio requiere un `orden_estacion_id` real.
- **Decisión:**
  1. **Tabla nueva `OrdenEstacionAudio`** (mismo patrón que `OrdenEstacionDia`): PK, FK a
     `orden_estacion_id` (`NO ACTION`, sin excepciones — mismo criterio de todo el
     módulo), `ref` (clave S3), `nombre_archivo`, `orden` (0, 1, 2… — `orden=0` es el
     DEFAULT). Altas/bajas van por endpoints DEDICADOS
     (`POST`/`GET`/`DELETE /ordenes/estaciones/{id}/audios`), **NO** por el
     `create()`/`update()` genérico de la OE: a diferencia de
     `reporte_programados_ref`/`reporte_reales_ref` (una referencia que se reemplaza),
     aquí hay una LISTA con altas/bajas independientes — un "reemplazo completo" (como sí
     hace `dias`) invalidaría los `orden_estacion_audio_id` que ya hubiera asignados por
     día. Al borrar un audio, los que quedan se renumeran (el nuevo `orden=0` pasa a ser
     el default automáticamente) y los días que lo tenían asignado vuelven al default.
  2. **`OrdenEstacionDia` gana `orden_estacion_audio_id`** (nullable, FK a
     `OrdenEstacionAudio`): NULL = usa el default; con valor = ese día transmite un audio
     puntual distinto — "solo las excepciones", mismo criterio que `spots_programados`.
     Se asigna con `PUT /ordenes/estaciones/{id}/dias/{dia_id}/audio`, endpoint dedicado
     y separado de `dias`/`PUT /{id}` por la misma razón del punto 1.
  3. **Lista blanca y tope propios**, ninguno comparte constante con los adjuntos de
     documentos (para no afectarlos): `EXTENSIONES_AUDIO_ORDENES` (mp3/wav/ogg,
     `app/integrations/almacenamiento/documentos.py`) y `S3_MAX_AUDIO_BYTES` (15 MB,
     `app/core/config.py` — nueva variable de entorno, no reusa `S3_MAX_PDF_BYTES`).
  4. **Descarga con endpoint propio** (`GET .../audios/{audio_id}/archivo`), no el
     genérico `/ordenes/adjuntos`: ese guarda el nombre original DENTRO de la clave S3
     (`<uuid>_<nombre>`) y lo reconstruye quitando el prefijo al descargar;
     `OrdenEstacionAudio.nombre_archivo` ya lo persiste aparte, así que el endpoint nuevo
     no necesita ese truco. El objeto en S3 NO se borra al quitar un audio (mismo
     trade-off aceptado que el resto de adjuntos de Órdenes, ADR-042).
  5. **Frontend:** componente nuevo `MaterialATransmitir.tsx` (lista + subir/descargar/
     quitar), visible en `OrdenEstacionForm.tsx` SOLO en edición. `PeriodoTransmisionGrid.tsx`
     gana una columna "Audio" opcional (aparece solo si el padre pasa `audios`/
     `onAsignarAudio`) que llama al endpoint dedicado de inmediato al cambiar — no se
     acumula con "Guardar". `OrdenEstacionListPage.tsx`: al crear una OE nueva, en vez de
     volver a la lista, la pantalla pasa a modo edición de la OE recién creada (mismo
     componente, sin navegar) para que "Material a Transmitir" quede disponible de
     inmediato — decisión explícita del usuario.
- **Consecuencia:** ninguna sobre los 5 adjuntos existentes de Órdenes (ADR-042, siguen
  intactos). El "reemplazo completo" de `dias` en `update()` sigue sin tocar
  `orden_estacion_audio_id` de las filas que sobreviven (solo se recrean cuando el
  cliente manda `dias` en el body — los overrides de audio de esos días específicos se
  perderían si el usuario reemplaza el periodo completo Y tenía overrides puestos; caso
  de borde aceptado, no resuelto aquí).
- **Verificado:** backend — `ruff check` limpio; suite `pytest` nueva
  (`test_f1_07_material_a_transmitir.py`, 11 casos): lista blanca de audio, orden
  incremental al subir, renumeración + limpieza de overrides al borrar (incluida la
  variante “se borra el default” y “se borra el que tenía un día asignado”), rechazo de
  asignar un audio de OTRA OE (404), y el flujo HTTP completo (subir/listar/descargar/
  borrar + RBAC + formato no permitido). 75 tests totales en verde. Migración
  `a361d2e883be` aplicada y verificada en round-trip completo
  (`upgrade`→`downgrade`→`upgrade`) contra la RDS real de desarrollo (confirmado por SQL
  crudo: tabla + columna + FKs). Frontend — `tsc --noEmit` y `eslint` limpios (2 warnings
  preexistentes, sin relación); suite `vitest` sin regresiones nuevas (287/299, mismos 12
  fallos preexistentes de `auth`/`seguridad`/`apiClient`).

### ADR-104 — "Cancelar transmisión": cancelación de un día puntual de OrdenEstacion (Fase 4b del rediseño)

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, fase 4 del rediseño "Orden de
  Servicio y Orden de Transmisión", continuación de ADR-100/101/102/103).
- **Contexto:** el calendario de la fase 4a (generador de `periodo_transmision` con
  `react-day-picker`, sin cambio de backend) necesitaba un complemento operativo: poder
  cancelar la transmisión de UN día puntual — no la `OrdenEstacion` completa — en
  cualquier momento después de guardada la orden, sin importar su sub-estado. Tres
  decisiones se resolvieron con el usuario antes de programar (`AskUserQuestion`): (1)
  el botón "Sustitución de Material" NO es una función nueva — es el mismo selector de
  audio por día de ADR-103, solo con un ícono en vez de un combo completo (sin trabajo de
  backend); (2) "Cancelar transmisión" actúa sobre un DÍA puntual de la Orden de
  Transmisión, no sobre la OE completa; (3) la cancelación se permite en cualquier
  momento después de guardada la OE, sin candado de `estatus`.
- **Decisión:**
  1. **Columna nueva `OrdenEstacionDia.cancelada`** (`BIT NOT NULL DEFAULT 0`,
     migración `e262550019b7`). Un día cancelado NUNCA se borra ni se oculta: conserva su
     fila, su horario y sus spots originales (auditoría), pero queda excluido de las 3
     sumas de `spots_asignados` que usan `create()`/`update()` para el balance de spots
     de la OC (propia OE y OE hermanas) y del recálculo de `importe_estacion`/
     `importe_oir`/`importe_emisora` de la propia OE — libera su cupo para que otra OE
     pueda usarlo.
  2. **`cancelar_dia()` reutiliza el mecanismo YA existente de `Verificacion`+
     `Incidencia`** (el mismo que `avanzar_reales`, en vez de inventar uno paralelo):
     como `Incidencia.verificacion_id` es `NOT NULL`, cancelar crea primero una
     `Verificacion` con `spots_verificados=0` para ese día (con
     `notas_verificacion` documentando el motivo) y luego una `Incidencia` tipo
     `spot_no_emitido` (uno de los 5 tipos de la spec, hasta ahora documentado como "alta
     manual" — esta es su primera generación automática) con
     `monto_ajuste = -programado_efectivo × precio_spot`. La `UniqueConstraint` de
     `Verificacion.orden_estacion_dia_id` es, de hecho, el candado natural: un día que ya
     tiene una `Verificacion` (por cancelación previa, o porque ya pasó por el flujo
     normal 2.2→2.3) no se puede volver a cancelar — sin necesitar ninguna regla de
     `estatus` explícita, coincide exactamente con "en cualquier momento" que pidió el
     usuario.
  3. **Endpoint dedicado** `POST /ordenes/estaciones/{id}/dias/{dia_id}/cancelar`
     (body `{motivo}`, obligatorio — queda en `descripcion_incidencia`), no una bandera
     dentro del `PUT` genérico de la OE: mismo criterio de "acción con efectos
     colaterales propios, no un campo más" que ya usan `POST .../reales` y
     `PUT .../dias/{id}/audio`.
  4. **Efectos colaterales en `update()`/`avanzar_reales()` que había que blindar
     ANTES de que ocurriera un `IntegrityError` en producción** (encontrados por
     análisis del esquema, no por un bug reportado): el reemplazo completo de `dias` en
     `update()` (DELETE + recrea todo) habría violado la FK de la `Verificacion` de un
     día ya cancelado — se filtran los días cancelados tanto del DELETE como del payload
     entrante (se preservan intactos, el frontend puede seguir mandándolos de vuelta sin
     que se dupliquen). El loop de `avanzar_reales()` habría violado la
     `UniqueConstraint` de `Verificacion` al intentar crear una segunda para el mismo
     día — se salta los días con `cancelada=True`.
  5. **Frontend:** `PeriodoTransmisionGrid.tsx` gana un botón "Cancelar transmisión"
     (🚫, junto al de quitar fila) por cada día con `orden_estacion_dia_id` real y aún no
     cancelado — solo aparece si el padre pasa `onCancelarDia` (mismo criterio que la
     columna de audio de ADR-103). Al pulsarlo, revela un campo de texto en línea para el
     motivo (NO `window.prompt`, para no romper el patrón ya establecido de "Motivo del
     cambio de tarifa"/"Motivo del cambio" del resto del módulo) con "Confirmar"/
     "Cancelar". Una fila cancelada se muestra atenuada, de solo lectura, con la
     etiqueta "Cancelado" en vez de sus acciones. `OrdenesContext.tsx` gana la acción
     `cancelarDia` (mismo patrón que `avanzarAReales`: refresca la OE, agrega la
     incidencia nueva y refresca la OC — cancelar libera cupo de su balance de spots).
     `oiTotalSpots` (selectors.ts) y el total de `PeriodoTransmisionGrid`/
     `OrdenEstacionDetailPanel` excluyen los días cancelados, igual que el backend.
- **Consecuencia:** `TipoIncidencia.SPOT_NO_EMITIDO` deja de ser "solo alta manual" —
  ahora también la genera este flujo automáticamente. Ninguna migración de datos: los
  días existentes nacen con `cancelada=0` (no cancelados).
- **Verificado:** backend — `ruff check` limpio; suite `pytest` nueva
  (`test_f1_08_cancelar_transmision.py`, 8 casos): genera Verificacion+Incidencia y
  recalcula la OE, rechaza cancelar un día ya cancelado o ya verificado por el flujo
  normal (409 ambos), libera cupo para que otra OE lo use, rechaza si excedería los
  spots bonificables restantes (400), preserva un día cancelado en el reemplazo completo
  de `dias` de `update()` (regresión del punto 4), `avanzar_reales` no truena con un día
  ya cancelado en medio (regresión del punto 4, verifica exactamente 2 `Verificacion` al
  final), y asignar audio a un día cancelado sigue permitido. 83 tests totales en verde.
  Migración `e262550019b7` aplicada y verificada en round-trip completo
  (`upgrade`→`downgrade`→`upgrade`) contra la RDS real de desarrollo (confirmado por SQL
  crudo: columna `cancelada` BIT NOT NULL DEFAULT 0, y su ausencia total tras el
  downgrade). Smoke test HTTP en vivo contra la RDS real (servidor reiniciado en limpio):
  `POST .../dias/{dia_id}/cancelar` genera la `Verificacion`+`Incidencia` esperadas,
  recalcula `importe_estacion`/`importe_oir`/`importe_emisora` excluyendo el día, y un
  segundo intento sobre el mismo día responde 409 — datos de prueba limpiados después.
  Frontend — `tsc --noEmit` limpio; `eslint` limpio (mismos 2 warnings preexistentes de
  `react-refresh`, sin relación); nueva prueba unitaria (`oiTotalSpots excluye los días
  con cancelada=true`, `selectors.test.ts`); suite `vitest` sin regresiones nuevas
  (287/299, mismos 12 fallos preexistentes de `auth`/`seguridad`).

### ADR-105 — Envío de los PDFs de OrdenEstacion por correo (Fase 5 del rediseño)

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, fase 5 y última del rediseño "Orden de
  Servicio y Orden de Transmisión", continuación de ADR-100/101/102/103/104).
- **Contexto:** los 3 PDFs de OrdenEstacion (ADR-043: servicio/programados/reales) ya se
  podían VER (abrir en una pestaña nueva), pero no había forma de mandarlos directo al
  contacto de la estación/afiliado — el usuario tenía que descargar y adjuntar a mano en
  su propio cliente de correo. Cuatro decisiones se resolvieron con el usuario antes de
  programar (`AskUserQuestion`): (1) los 3 PDFs son enviables, no solo el de servicio;
  (2) el destinatario se sugiere del contacto YA capturado en Estación/Afiliado (editable
  antes de enviar, nunca bloqueante — un afiliado sin correo capturado simplemente
  arranca con el campo vacío); (3) mecanismo de envío = Amazon SES (mismo proveedor/cuenta
  que ya usa S3, ADR-027); (4) se guarda bitácora de cada envío (a quién, cuándo, qué PDF,
  si falló).
- **Decisión:**
  1. **Integración nueva `app/integrations/correo/`**, MISMO patrón anti-corrupción que
     `AlmacenamientoPort`/ADR-027: puerto `CorreoPort` (`enviar(destinatario, asunto,
     cuerpo_texto, adjuntos)`), adaptador `CorreoSES` (real, `boto3.client("ses")
     .send_raw_email` — SES no soporta adjuntos en `send_email`, se arma un MIME
     multiparte a mano) y adaptador `CorreoLocal` (default de dev/pruebas: NO envía nada
     real, solo registra el intento en el log). `get_correo()` decide por
     `CORREO_BACKEND` (`local`/`ses`), inyectado en el router vía `Depends()` — igual que
     `get_almacenamiento()`, nunca instanciado a mano dentro del servicio. Reusa
     `AWS_REGION`/`AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` (misma cuenta AWS que S3);
     variables nuevas: `SES_FROM_EMAIL`, `SES_FROM_NAME`.
  2. **`CorreoLocal` como DEFAULT, no un caso de borde**: SES en modo sandbox (el estado
     inicial de cualquier cuenta nueva) exige verificar CADA destinatario de antemano, así
     que un envío real de extremo a extremo no es viable sin acceso a la cuenta de AWS del
     cliente — decisión explícita de dejar el envío real behind a un flag hasta que el
     equipo confirme el dominio/cuenta SES de producción (sigue `[[POR LLENAR]]`, sección
     14 de `CLAUDE.md`).
  3. **Tabla nueva `LogEnvioCorreoOrdenEstacion`** (`app/modules/ordenes/envio_correo_pdf.py`):
     un registro por INTENTO (exitoso o no) — `orden_estacion_id`, `tipo_pdf`,
     `destinatario_email`, `usuario`, `exitoso`, `mensaje_error`, `fecha_envio`. Mismo
     criterio de auditoría que `LogCambioParametro`, pero en tabla propia: esto registra
     una ACCIÓN externa (se mandó o no un correo), no el cambio de valor de un campo. Si
     el envío falla, el registro se persiste IGUAL (con `exitoso=False` y el detalle) y
     LUEGO se relanza el error — la bitácora nunca se pierde solo porque SES/el adaptador
     falló.
  4. **Reusa los generadores YA existentes** de `orden_estacion_pdf.py`
     (`generar_pdf_servicio/programados/reales`, bytes en memoria) como adjunto — el mismo
     gateo por sub-estado que ya tenían sus `GET` (p.ej. "reales" antes de 2.3) sigue
     aplicando: si el PDF no se puede generar, el error se lanza ANTES de intentar
     cualquier envío, y no se genera bitácora (no hubo intento real).
  5. **Endpoint dedicado** `POST /ordenes/estaciones/{id}/pdf/{tipo}/enviar-correo` (body
     `{destinatario_email}`, validado como correo con `pydantic.EmailStr` — nueva
     dependencia `email-validator`), más `GET .../envios-correo` para el historial. Mismo
     criterio que ADR-103/104: acción con efectos colaterales propios, endpoint dedicado,
     no un campo más del `PUT` genérico de la OE.
  6. **Frontend:** `OrdenEstacionDetailPanel.tsx` — cada PDF (`FilaPdf`) gana un botón
     "✉️" junto al de ver, que revela un campo de destinatario en línea (sugerido de
     `Afiliado.contacto_email` vía `AfiliadoRef` en `catalogosCache.ts`, editable — NO
     `window.prompt`, mismo patrón que "Motivo del cambio de tarifa") y, tras enviar,
     una nota "Enviado a X el DD/MM HH:MM" con el último envío EXITOSO de ese tipo
     (`GET .../envios-correo` se carga una vez al montar el panel).
- **Consecuencia:** ninguna sobre los PDFs existentes (siguen viéndose igual, ADR-043
  intacto). El envío real a un destinatario de verdad queda pendiente de que el equipo
  active `CORREO_BACKEND=ses` con una cuenta/dominio SES fuera de sandbox — hasta
  entonces, en dev/qa el botón "Enviar" completa el flujo (bitácora incluida) pero no
  manda nada a una bandeja de entrada real.
- **Verificado:** backend — `ruff check` limpio; suite `pytest` nueva
  (`test_f1_09_envio_correo_pdf.py`, 7 casos): envío exitoso registra bitácora, envío que
  falla (adaptador falso que lanza `CorreoError`) también registra bitácora
  (`exitoso=False`) y relanza 502, "reales" antes de 2.3 responde 400 SIN generar
  bitácora (el gateo por sub-estado corre antes del intento de envío), 404 de OE
  inexistente, historial ordenado del más reciente al más antiguo, y el flujo HTTP
  completo (envío + historial, con `CorreoLocal`/un correo falso inyectado por
  dependencia — mismo patrón que `AlmacenamientoLocal` en
  `test_f1_07_material_a_transmitir.py`) incluida la validación 422 de un correo con
  formato inválido. 90 tests totales en verde. Migración `fb5e4af2dd28` aplicada y
  verificada en round-trip completo (`upgrade`→`downgrade`→`upgrade`) contra la RDS real
  de desarrollo (confirmado por SQL crudo: tabla, columnas, FK y su ausencia total tras
  el downgrade). Frontend — `tsc --noEmit` y `eslint` limpios (mismos 2 warnings
  preexistentes, sin relación); suite `vitest` sin regresiones nuevas frente al baseline
  previo.

### ADR-106 — "Asignar estaciones": Duración por estación, no heredada de la OC (corrección de ADR-102)

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, corrección de alcance sobre la Fase 2
  del rediseño "Asignar estaciones", tras revisión en vivo del usuario).
- **Contexto:** ADR-102 había decidido que `duracion_spot` de una `OrdenEstacion` se
  heredara SIN cambio de `OrdenCliente.duracion_spot` ("decisión explícita del usuario:
  no independizarla por estación en esta fase"). Al revisar el flujo terminado en vivo,
  el usuario pidió lo contrario: la secuencia de captura por estación debe ser
  **Estación → Producto → Duración → Tarifa**, con Duración como un combo propio
  (20s/30s/60s — se confirmó con el usuario que son los 3 valores que ya existen en el
  catálogo de Tarifa, no un cuarto valor "10s" que no existe en ningún lado del sistema).
  Este ADR revierte esa parte puntual de ADR-102; el resto (producto por estación,
  auditoría condicional de `precio_spot`) no cambia.
- **Decisión:**
  1. **`OrdenEstacionCreate.duracion_spot`** (nuevo campo, requerido) y
     **`OrdenEstacionUpdate.duracion_spot`** (opcional — mismo criterio que
     `producto_tarifa`: no forzar a una OE existente sin este dato a capturarlo antes de
     poder editar cualquier otra cosa). La COLUMNA `OrdenEstacion.duracion_spot` ya
     existía (con su mismo CHECK `20s│30s│60s`) — el cambio es de ORIGEN del dato
     (capturado vs. copiado de la OC), no de esquema: **ninguna migración nueva**.
  2. `create()`/`update()` dejan de copiar `oc.duracion_spot` y usan el valor de la OE
     (nuevo en `create`, o el existente/actualizado en `update`) para `_tarifa_sugerida()`
     — la búsqueda de tarifa del catálogo (ADR-102) ahora depende 100% de datos propios
     de la OE (estación, producto, duración), nunca de la OC.
  3. **Frontend — revelado progresivo** (`OrdenEstacionForm.tsx`): al CREAR, Producto
     solo aparece tras elegir Estación; Duración tras elegir Producto; Tarifa (y su
     sugerencia del catálogo) tras elegir Duración — igual que pidió el usuario. Al
     EDITAR se muestran los 4 de una vez (sin gateo), para no dejar inaccesible un campo
     de una OE existente que no lo tenía capturado (mismo criterio de `producto_tarifa`).
     "Spots bonificables" NO se gatea — sigue siempre visible/editable, sin relación con
     la secuencia de la tarifa.
  4. `OrdenEstacionDetailPanel.tsx`: la comparación contra la tarifa de referencia del
     catálogo ("Desvío contra tarifa de referencia") también pasa a usar
     `oe.duracion_spot` en vez de `oc.duracion_spot`; se agregó una fila nueva
     "Producto"/"Duración" en el desglose económico (antes ninguno de los dos se
     mostraba en el detalle).
  5. **Verificación cruzada de lo que el usuario reportó como "no hecho" y que SÍ ya
     estaba implementado** (sin cambios en esta corrección, solo confirmado): spot
     bonificable (ADR-068, intacto); candado de tarifa estación > cliente (ADR-101, ya
     removido, confirmado sin rastro en backend ni frontend); "Material a Transmitir"
     (ADR-103, audios en el MISMO bucket/adaptador S3 que los adjuntos de documentos,
     descargables, visible automáticamente justo después de guardar cada estación nueva
     — el flujo ya redirige a modo edición de la OE recién creada para exactamente ese
     propósito).
- **Consecuencia:** ninguna sobre datos existentes (`duracion_spot` de las OE sembradas
  sigue siendo la misma; el cambio solo afecta de dónde sale el valor en altas/ediciones
  NUEVAS a partir de ahora).
- **Verificado:** backend — `ruff check` limpio; 3 pruebas nuevas en
  `test_f1_05_ordenes_escritura.py` (la tarifa se busca con la duración de la OE, no la
  de la OC; sin tarifa sembrada para la duración elegida sigue libre aunque exista para
  otra duración de la misma estación; editar la duración recalcula la tarifa sugerida).
  93 tests totales en verde (ninguna regresión en los archivos que ya mandaban
  `producto_tarifa` sin `duracion_spot` — se les agregó el campo, ahora requerido, en sus
  payloads de prueba). Frontend — `tsc --noEmit` y `eslint` limpios (mismos 2 warnings
  preexistentes); suite `vitest` sin regresiones nuevas frente al baseline (287/300,
  mismos 12 fallos preexistentes) tras actualizar las pruebas de `OrdenEstacionForm`
  (agregar la selección de "Duración" al flujo) y de `OrdenEstacionDetailPanel` (mover el
  control de la duración de prueba de la OC a la OE, que es ahora la fuente real).

**Corrección adicional (misma fecha, segunda revisión en vivo del usuario):**
1. **Layout:** "Producto" y "Duración" ahora van en la MISMA fila (antes cada uno ocupaba
   su propio renglón completo) — mismo patrón `r2` que ya usaban "Tarifa"/"Spots
   bonificables" (esos dos ya estaban en una fila, confirmado; no tenían el problema).
2. **"Material a Transmitir" — reubicado al DETALLE, no solo al formulario de edición:**
   el usuario reportó (por segunda vez) no encontrarlo — la causa real: el componente
   SOLO vivía dentro de `OrdenEstacionForm.tsx` (modo edición), nunca en
   `OrdenEstacionDetailPanel.tsx` (la vista de "lista + panel de detalle", el flujo
   normal de navegación de CLAUDE.md — clic en una fila de la lista). Ahí es exactamente
   donde YA viven los botones de PDF, así que es donde el usuario lo esperaba. Se agregó
   `<MaterialATransmitir>` también al panel de detalle, con su propio estado
   (`audios`/fetch independiente del que ya tenía el formulario — cada pantalla se
   recarga la lista por su cuenta, sin compartir estado entre las dos). Se conserva
   también en el formulario de edición (no se quita; ahí sigue sirviendo además para el
   selector de audio POR DÍA de `PeriodoTransmisionGrid.tsx`, que si necesita conocer la
   lista de audios disponibles).
3. **Cobertura de prueba faltante — bitácora al modificar la tarifa:** el mecanismo YA
   estaba implementado y probado a nivel de servicio (ADR-102), pero NINGUNA prueba de
   frontend sembraba una tarifa real en `state/catalogosCache.ts` — sin eso,
   `tarifaDivergente` nunca se activaba en los tests, así que el campo "Motivo del cambio
   de tarifa" nunca se ejercitaba en la UI. Se agregaron 2 pruebas nuevas en
   `OrdenEstacionForm.test.tsx` (con una tarifa sembrada en `60s` para no interferir con
   las pruebas ya existentes que usan `30s` sin esperar ninguna tarifa del catálogo):
   coincide con la sugerida → no pide motivo; diverge → exige motivo, bloquea "Guardar"
   sin él, lo manda en el payload con él. Además, **smoke test HTTP en vivo contra la RDS
   real** (tarifa sembrada, servidor reiniciado en limpio): crear una OE con precio
   divergente SIN motivo → 400; con motivo → 201 y fila real en `log_cambio_parametro`
   (`valor_anterior`/`valor_nuevo`/`motivo_cambio` correctos); **editar** esa misma OE con
   un precio divergente distinto y su propio motivo → una SEGUNDA fila en la bitácora,
   confirmando que la auditoría también corre en `update()`, no solo en `create()` — datos
   de prueba (tarifa, OC, OE, ambas filas de la bitácora) limpiados después.
- **Verificado (esta corrección):** frontend — `tsc --noEmit` limpio; 19 pruebas en
  `OrdenEstacionForm.test.tsx` en verde (2 nuevas); suite `vitest` completa sin
  regresiones nuevas (290/302, mismos 12 fallos preexistentes). Backend sin cambios de
  código en esta corrección (solo verificación en vivo); ambos servidores reiniciados en
  limpio antes de las pruebas HTTP.

### ADR-107 — Rediseño de `PeriodoTransmisionGrid`: "Horario de transmisión" único + "Material a Transmitir" con default visible

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, corrección adicional sobre la Fase 4
  del rediseño "Orden de Servicio y Orden de Transmisión", tras una tercera revisión en
  vivo del usuario).
- **Contexto:** dos pedidos puntuales sobre la tabla de `periodo_transmision`
  (`PeriodoTransmisionGrid.tsx`): (1) "Hora inicio"/"Hora término" ocupaban 2 columnas
  completas — se piden como UNA sola columna "Horario de transmisión"; (2) la columna de
  audio (ADR-103) mostraba un guion ("—") para cualquier día sin
  `orden_estacion_dia_id` real — es decir, TODOS los días recién generados por el
  calendario (ADR-104/Fase 4) antes de guardar — en vez de mostrar qué material le toca
  por default. El usuario aclaró el comportamiento esperado: un solo audio subido → se
  usa para todas las fechas; dos o más → el primero subido es el default de todas,
  cambiable por fecha con un combo. Ese comportamiento YA existía a nivel de negocio
  (`orden_estacion_audio_id = NULL` siempre significó "usa el default", ver ADR-103) — el
  hueco era puramente de PRESENTACIÓN: no se veía.
- **Decisión:**
  1. **Columna única "Horario de transmisión":** sigue siendo 2 campos capturados
     (`hora_inicio`/`hora_termino`, sin cambio de modelo/spec) — se muestran como 2
     `<input type="time">` uno junto al otro DENTRO de una sola celda/columna, en vez de
     2 columnas de tabla separadas. `problemasDeFila` (validación) no cambia.
  2. **Columna "Material a Transmitir" (antes "Audio") — nombre resuelto SIEMPRE
     visible, sin importar si el día ya tiene `orden_estacion_dia_id`:** nueva función
     `nombreMaterial(row)` — si el día tiene su propio `orden_estacion_audio_id`, muestra
     ESE nombre; si no (incluidos los días recién generados por el calendario, sin
     guardar todavía), muestra `audios[0].nombre_archivo` (el primero subido, el
     default real). Sin ningún audio subido, muestra "—".
  3. **"Sustitución de Material" — ícono en vez de combo siempre visible:** un botón 🔄
     ("Sustitución de Material") junto al nombre, SOLO para días con
     `orden_estacion_dia_id` real (cambiar el default de un día puntual sigue siendo el
     endpoint dedicado `PUT .../dias/{id}/audio`, que necesita un id real — un día recién
     generado por el calendario, sin guardar, no tiene id todavía, así que solo se le
     muestra el nombre, sin botón, hasta que se guarde la orden). Al pulsar el ícono,
     revela el `<select>` (mismo mecanismo ya existente de ADR-103: opción "Default
     (nombre)" limpia el override con `null`, o cualquier otro audio de la lista); se
     cierra solo al elegir o al perder el foco.
  4. **Sin cambios de esquema ni de backend:** la semántica de `orden_estacion_audio_id
     = NULL` ya era "usa el default" desde ADR-103 — esta corrección es 100% frontend
     (presentación).
- **Consecuencia:** el botón "Cancelar transmisión" (ADR-104) y el botón "✕" de quitar
  fila NO cambian — ya cumplían exactamente lo pedido.
- **Verificado:** frontend — `tsc --noEmit` y `eslint` limpios (mismos 2 warnings
  preexistentes); prueba de render NUEVA (`PeriodoTransmisionGrid.render.test.tsx`, 8
  casos — no existía ninguna prueba de render de este componente antes, solo de su
  función pura `problemasDeFila`): la columna vieja de 2 horas ya no aparece, sigue
  capturando inicio/término por separado, un día sin id muestra el default sin botón, un
  día con id sin override muestra el default CON botón (y sustituir llama a
  `onAsignarAudio` con el id correcto), un día con override propio muestra SU nombre,
  un día cancelado no muestra nada, y sin audios subidos muestra "—". Suite `vitest`
  completa sin regresiones nuevas frente al baseline.

### ADR-108 — "Horario de transmisión": una sola hora (no un rango) + "Material a Transmitir" visible desde el alta

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, cuarta revisión en vivo del usuario
  sobre la Fase 4 del rediseño, corrección directa sobre ADR-107).
- **Contexto:** tras ver capturas de pantalla reales del generador por calendario y de la
  tabla ya con días generados, el usuario señaló dos cosas puntuales: (1) "Horario de
  transmisión — inicio"/"— término" seguían siendo 2 campos (el calendario NUNCA se había
  tocado en ADR-107, solo la tabla) — pidió explícitamente, dos veces, UNA sola hora, sin
  inicio ni fin; (2) al dar de alta una estación nueva (antes de guardar) la columna
  "Material a Transmitir" no aparecía en absoluto — causa: la columna requería
  `onAsignarAudio` además de `audios`, y ese primero solo existe en edición; el usuario
  interpretó la ausencia total como "no se hizo", cuando en realidad es una restricción
  arquitectónica real (no se puede asignar un audio a un día sin id todavía) que no se
  estaba comunicando en la UI.
- **Decisión:**
  1. **Un solo horario, no un rango:** `CalendarioPeriodoTransmision.tsx` pasa de 2
     estados (`horaInicio`/`horaTermino`) a uno (`horario`) y de 2 `<input type="time">` a
     uno; al generar, cada fila nueva recibe `hora_inicio = hora_termino = horario`.
     `PeriodoTransmisionGrid.tsx` hace lo mismo: el único `<input type="time">` de la
     columna "Horario de transmisión" actualiza AMBOS campos a la vez
     (`actualizarFila(idx, { hora_inicio: v, hora_termino: v })`). `hora_inicio`/
     `hora_termino` SIGUEN siendo 2 columnas del modelo (spec/ADR-030, sin migración) —
     el cambio es 100% de captura: ya no se le pide al usuario un rango, solo un punto en
     el tiempo, y ambas columnas se llenan iguales. `problemasDeFila` deja de validar
     "inicio < término" (ya no aplica: siempre son iguales por construcción).
  2. **"Material a Transmitir" visible desde el ALTA, con nota explicativa:** la columna
     ahora aparece con solo pasar `audios` (aunque venga vacía `[]`, como al crear una OE
     nueva) — ya NO requiere también `onAsignarAudio`. Sin ningún audio subido todavía,
     cada fila muestra "—" y, debajo de la tabla, una nota: *"El material a transmitir
     (audios) se sube y se asigna desde 'Material a Transmitir' después de guardar la
     orden — necesita un id real."* — para que la ausencia de funcionalidad sea EXPLICADA,
     no un vacío sin explicación. El botón "Sustitución de Material" sigue exactamente
     igual que ADR-107 (solo para un día con `orden_estacion_dia_id` real).
  3. **Sin cambios de esquema ni de backend** — ambas correcciones son 100% frontend.
- **Verificado:** frontend — `tsc --noEmit` y `eslint` limpios (mismos 2 warnings
  preexistentes). Pruebas actualizadas/nuevas: `PeriodoTransmisionGrid.test.ts` (ya no
  exige un rango válido entre horas; nueva prueba de horario vacío), 2 pruebas nuevas en
  `PeriodoTransmisionGrid.render.test.tsx` (un solo input de hora que llena ambos campos;
  la columna de material aparece vacía con su nota al crear), y `CalendarioPeriodoTransmision.test.tsx`
  NUEVO (no existía ninguna prueba de este componente antes — 3 casos: un solo campo de
  horario, no renderiza nada si `disabled`, cambiar el horario actualiza el único input).
  Suite `vitest` completa sin regresiones nuevas frente al baseline. Servidor de
  frontend reiniciado en limpio y verificado sirviendo sin errores.

  **Adenda (2026-09-27, petición del usuario):** la pantalla de "Capturar reales"
  (`RealesForm.tsx`) se había quedado con las 2 columnas "Hora inicio"/"Hora término"
  (nunca se tocó en ADR-108, solo `CalendarioPeriodoTransmision.tsx` y
  `PeriodoTransmisionGrid.tsx`). Se unificó con el mismo criterio: una sola columna
  "Horario de transmisión", un solo `<input type="time">` que llena `hora_inicio` y
  `hora_termino` con el mismo valor. Sin cambios de esquema ni de backend. Verificado:
  `tsc --noEmit` limpio, `RealesForm.test.tsx` en verde (3/3, no referenciaba las
  columnas viejas por nombre).

### ADR-109 — "Material a Transmitir" subible DURANTE la captura (antes de guardar la OE)

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, quinta revisión en vivo del usuario
  sobre la Fase 4 del rediseño, corrección directa sobre ADR-107/ADR-108).
- **Contexto:** ADR-107/108 ya dejaban visible la columna "Material a Transmitir" desde
  el alta, con una nota explicando que subir el audio requería guardar primero (ninguna
  fila tiene un `orden_estacion_id` real todavía). El usuario rechazó esa limitación:
  pidió explícitamente que se pudiera subir el material DURANTE la captura, "como hacemos
  con los PDF's que cargamos" — señalando un precedente YA implementado en el mismo
  módulo: `AdjuntoOrdenInput`/`subirAdjuntoOrden` sube el PDF de la Orden de Servicio a S3
  de inmediato al elegirlo, vía un endpoint SIN ningún id de padre
  (`POST /ordenes/adjuntos?tipo=odc`) — el archivo ya está en S3 antes de que exista la
  OrdenCliente; el `ref` que devuelve solo se manda como parte del payload final de
  "Guardar", que persiste la referencia en la columna correspondiente.
- **Decisión:**
  1. **Nuevo router `material_staging.py`** (mismo mecanismo que `adjuntos.py`, MISMA
     factory `build_adjuntos_router`, pero NO el mismo router): un audio no puede
     compartir la lista blanca/tope de los 5 tipos PDF de `adjuntos.py`
     (`EXTENSIONES_ADJUNTO_ORDENES`/`s3_max_pdf_bytes`), así que se monta un router
     SEPARADO en `/ordenes/material-staging` (`extensiones_permitidas=
     EXTENSIONES_AUDIO_ORDENES`, `max_bytes=settings.s3_max_audio_bytes` — 15 MB). La
     factory ganó 2 parámetros opcionales para esto (`max_bytes`, `prefix`), con default
     igual al comportamiento de SIEMPRE — cero cambio para sus consumidores existentes
     (`adjuntos.py` de Órdenes y de Facturación).
  2. **`OrdenEstacionCreate.audios`** (nuevo campo opcional, `list[OrdenEstacionAudioStagedIn]`,
     `ref`+`nombre_archivo` — lo que devolvió el staging): el servicio, al crear la OE,
     crea las filas REALES de `OrdenEstacionAudio` en el mismo orden de la lista (el
     primero = `orden=0` = default) — mismo criterio que `agregar_audio()` (el endpoint
     dedicado de SIEMPRE, sin cambios, sigue siendo el único camino para agregar más
     material DESPUÉS de que la OE ya existe). **`OrdenEstacionUpdate` NO gana este
     campo** — editar sigue siendo exclusivamente vía el endpoint dedicado.
  3. **Por qué esto NO contradice el razonamiento original de ADR-103** ("altas/bajas
     van por endpoints dedicados, no por create()/update() genérico — reemplazar
     `dias` completo invalidaría los overrides por día ya asignados"): ese riesgo
     únicamente existe en una EDICIÓN de una OE que YA tiene días con overrides de
     audio asignados — imposible en `create()`, donde la OE (y sus días) apenas se
     están creando. Sembrar la lista inicial en el alta es seguro por construcción.
  4. **Frontend:** `OrdenEstacionForm.tsx` reemplaza el mecanismo "guardar archivos en
     memoria y subirlos después de guardar" (que se había armado un momento antes, sin
     llegar a usarse en producción) por subida INMEDIATA al elegir el archivo —
     `subirMaterialStagingApi()` nueva en `escrituraApi.ts`, mismo patrón que
     `subirAdjuntoOrden`. El `{ref, nombre_archivo}` se guarda en estado local
     (`audiosStaging`) y se manda en `audios_staging` del `OrdenEstacionInput` — SOLO al
     crear (`toApi.ts#ordenEstacionCreateToApi`; `ordenEstacionUpdateToApi` no lo toca).
     La vista previa de la tabla (`PeriodoTransmisionGrid`) usa este mismo estado para
     mostrar el nombre real del default incluso antes de guardar la orden.
- **Consecuencia:** un archivo subido a staging y luego abandonado (el usuario cierra el
  formulario sin guardar) queda huérfano en S3 — mismo trade-off YA aceptado para el PDF
  de la Orden de Servicio (ADR-042), no es un caso nuevo de este módulo.
- **Verificado:** backend — `ruff check` limpio; 5 pruebas nuevas en
  `test_f1_07_material_a_transmitir.py` (crear con audios sembrados los persiste en
  orden; crear sin audios no crea ninguna fila — el campo es 100% opcional; sembrar y
  luego agregar más por el endpoint dedicado continúa el orden sin colisión; HTTP: subir
  a `/material-staging` sin ningún id de padre, rechaza formato no permitido, y el flujo
  completo real — subir en staging → crear la OE con ese `ref` → aparece en el listado
  normal de audios de esa OE). Suite completa en verde. Sin migración (ninguna columna
  nueva — `OrdenEstacionAudio` ya existía tal cual). Frontend — `tsc --noEmit` y
  `eslint` limpios (mismos 2 warnings preexistentes); 3 pruebas nuevas en
  `OrdenEstacionForm.test.tsx` (subir se refleja en la lista y en la tabla de inmediato;
  "Guardar" manda los refs ya subidos en el orden correcto; "Quitar" descarta uno antes
  de guardar). Suite `vitest` completa sin regresiones nuevas frente al baseline.

### ADR-110 — "Material a Transmitir" obligatorio para habilitar el calendario (por ahora)

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, corrección inmediatamente posterior a
  ADR-109, mismo módulo).
- **Contexto:** con ADR-109 el usuario ya podía subir el material durante la captura,
  pero nada impedía continuar sin subir ninguno: el calendario y la tabla de periodo
  quedaban usables igual, con solo una nota informativa. El usuario pidió que, por ahora,
  se exija al menos un audio antes de habilitar la generación de fechas: "se requiere al
  menos agregar un audio para que permita habilitar el calendario y seleccionar las
  fechas".
- **Decisión:**
  1. `OrdenEstacionForm.tsx` calcula `hayMaterial = isEdit || audiosVistaPrevia.length > 0`
     — en **edición** la regla NO aplica (una OE existente, capturada antes de esta
     regla o con sus días ya asignados, no debe quedar bloqueada retroactivamente; el
     propósito de la regla es específicamente el flujo de alta). En **alta**, exige al
     menos un audio en `audiosStaging`.
  2. `disabled={!hayMaterial}` se pasa tanto a `CalendarioPeriodoTransmision` (que con
     `disabled` no se renderiza — semántica ya existente, reusada tal cual) como a
     `PeriodoTransmisionGrid` (que con `disabled` bloquea todos los inputs de fila y
     oculta "+ Agregar día" — también semántica ya existente).
  3. Reordenamiento de la pantalla: la sección "Material a Transmitir" ahora aparece
     ANTES de "Periodo de transmisión", para que el requisito sea visible antes del
     bloque que desbloquea. Mientras no haya material se muestra una nota: "Sube al
     menos un material a transmitir (arriba) para habilitar el calendario y capturar
     fechas."
  4. Validación de guardado: `errores.push("Sube al menos un material a transmitir.")`
     si `oc && !hayMaterial` — mismo lugar que las demás validaciones de la lista de
     periodo, antes del guardado.
- **Consecuencia:** el gate es binario a nivel de sección completa (no granular por
  fila) porque así es como ya funcionaban los `disabled` de ambos componentes — no se
  tocó su API para este cambio, dado el alcance acordado ("por ahora"). Si más adelante
  se requiere granularidad (p.ej. permitir agregar días sin material pero bloquear solo
  el guardado final), se revisita como un cambio de alcance aparte.
- **Verificado:** 100% frontend, sin cambios de backend. `tsc --noEmit` limpio; `eslint`
  limpio (mismos 2 warnings preexistentes, ninguno nuevo). `OrdenEstacionForm.test.tsx`:
  se agregó el helper `asegurarMaterial()` (sube un audio de staging antes de operar el
  calendario) y se convirtieron a `async`/`await` los 22 tests y los 15 call-sites de
  `agregarDia()` que dependían de que "+ Agregar día" ya estuviera visible — 22/22 en
  verde. Suite `vitest` completa: 304/316 (12 fallas, exactamente el baseline
  preexistente de auth/seguridad/apiClient — cero regresiones nuevas).

### ADR-111 — "Sustitución de Material" también disponible en el ALTA (antes de guardar)

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, corrección inmediatamente posterior a
  ADR-110, mismo módulo).
- **Contexto:** con ADR-109/110 ya se podían subir varios audios durante la captura y el
  calendario quedaba habilitado en cuanto había al menos uno, pero el botón "Sustitución
  de Material" (🔄) seguía requiriendo un `orden_estacion_dia_id` real — es decir, solo
  funcionaba en EDICIÓN. En el alta, con 2+ audios subidos, cada día generado por el
  calendario mostraba SIEMPRE el primero (el default) sin forma de elegir otro. El
  usuario lo pidió explícitamente viendo la tabla ya funcionando: agregar el mismo botón
  junto al de eliminar, que permita elegir entre los audios ya cargados y pinte el nombre
  elegido en la columna.
- **Decisión:**
  1. **Frontend** (`PeriodoTransmisionGrid.tsx`): nuevo prop `permiteAsignacionLocal`
     (`OrdenEstacionForm.tsx` lo pasa como `!isEdit`). El botón/select de "Sustitución de
     Material" ahora aparece también para filas SIN `orden_estacion_dia_id` cuando
     `permiteAsignacionLocal` es verdadero — el cambio se guarda EN LA FILA misma
     (`actualizarFila(idx, { orden_estacion_audio_id: ref })`, sin llamar a
     `onAsignarAudio`, que sigue siendo exclusivo del camino de edición con id real).
     Durante el alta, `audiosVistaPrevia` usa el `ref` de S3 como id "de vista previa"
     (ya sembrado desde ADR-109) — es lo que queda guardado en la fila hasta el guardado.
  2. **`toApi.ts`**: `ordenEstacionCreateToApi` manda, por cada día,
     `audio_staging_ref: row.orden_estacion_audio_id || null` — el `ref` de S3 elegido
     (o `null` = usa el default). `ordenEstacionUpdateToApi` NO gana este campo (la
     sustitución en edición sigue siendo, como siempre, el endpoint dedicado e inmediato
     `PUT .../dias/{id}/audio` — sin cambio).
  3. **Backend** (`OrdenEstacionDiaCreate.audio_staging_ref: str | None`): referencia a
     uno de los `OrdenEstacionCreate.audios` de la MISMA solicitud. En `create()`, las
     filas de `OrdenEstacionAudio` ahora se crean ANTES que las de `OrdenEstacionDia`
     (con un `db.flush()` explícito entre ambos bloques, para no depender de que el
     unit-of-work de SQLAlchemy infiera el orden correcto sin `relationship()` declarada)
     — así se arma un mapa `ref → orden_estacion_audio_id` real y cada día ya nace con su
     `orden_estacion_audio_id` resuelto (o `None` si no trae `audio_staging_ref`, o si
     trae uno que no está entre `data.audios` → `DomainError`, 422).
- **Consecuencia:** en edición, agregar un día NUEVO (sin guardar todavía) y elegir un
  audio para él con este mismo botón NO se persiste al hacer "Guardar" — `update()` no
  lee ningún override de audio de `dias` (su reemplazo de días es completo pero ciego a
  audio, un límite preexistente fuera del alcance de este ADR). Por eso
  `permiteAsignacionLocal` se pasa como `!isEdit`: el botón de asignación LOCAL solo
  aparece en el alta, donde sí viaja y se persiste correctamente; en edición, sigue
  existiendo el camino de siempre (día ya guardado + `onAsignarAudio`, inmediato contra
  el backend).
- **Verificado:** backend — `ruff check` limpio; 2 pruebas nuevas en
  `test_f1_07_material_a_transmitir.py` (un día sin `audio_staging_ref` se queda con el
  default, otro con `audio_staging_ref` apunta al audio correcto; un `audio_staging_ref`
  que no existe entre los audios de la solicitud lanza `DomainError`). Suite completa en
  verde (19/19 en el archivo, sin regresiones en el resto). Sin migración (columna ya
  existente desde ADR-103). Frontend — `tsc --noEmit` y `eslint` limpios (mismos 2
  warnings preexistentes); 1 prueba nueva en `OrdenEstacionForm.test.tsx` (con 2 audios
  subidos, sustituir el de un día ya generado pinta el nombre correcto y lo manda en
  `periodo_transmision[].orden_estacion_audio_id` al guardar). Suite `vitest` completa:
  305/317 (12 fallas, mismo baseline preexistente — cero regresiones nuevas).

### ADR-112 — FIX: `ck_orden_estacion_dia_horas` seguía exigiendo un rango real, rompía TODO alta/edición desde ADR-108

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, corrección crítica detectada en vivo
  al probar el flujo completo tras ADR-111).
- **Contexto:** el usuario probó el flujo de captura completo (subir 2 audios, generar
  días, sustituir material, Guardar) y el guardado falló con "Datos de entrada
  inválidos" (422 genérico). La causa NO tenía relación con ADR-111: **ADR-108** (varias
  correcciones atrás) cambió "Horario de transmisión" de un RANGO (hora inicio / hora
  término, dos inputs) a UN SOLO valor — desde entonces el frontend manda siempre
  `hora_inicio == hora_fin` (mismo valor en ambas columnas). Pero ni el validador
  Pydantic (`OrdenEstacionDiaCreate._valida_horas`, `hora_fin <= hora_inicio` → error) ni
  el CHECK de la base (`ck_orden_estacion_dia_horas: hora_fin > hora_inicio`) se
  relajaron en ese momento — ambos seguían exigiendo una desigualdad ESTRICTA. Resultado:
  **toda alta o edición real de una OrdenEstacion desde la app ha estado fallando desde
  ADR-108**, sin que ninguna prueba lo detectara porque los fixtures de
  `test_f1_05_ordenes_escritura.py`/`test_f1_07_material_a_transmitir.py` siguen usando
  un rango real (7:00–9:00) heredado de antes de ADR-108, nunca el caso real
  (`hora_inicio == hora_fin`) que manda la app.
- **Decisión:**
  1. `OrdenEstacionDiaCreate._valida_horas`: `hora_fin <= hora_inicio` → `hora_fin <
     hora_inicio` (solo rechaza si termina ANTES de empezar; igual ya es válido).
  2. `ck_orden_estacion_dia_horas`: `hora_fin > hora_inicio` → `hora_fin >= hora_inicio`,
     vía migración `c3162961f659` (mismo patrón que ADR-101/`51d8601f7779`: rama por
     dialecto, `batch_alter_table` en SQLite, `drop_constraint`/`create_check_constraint`
     directo en SQL Server). Aplicada contra RDS (`devapps.../GRC-OIR`).
- **Consecuencia:** ninguna — la desigualdad relajada sigue rechazando el único caso que
  de verdad no tiene sentido (`hora_fin` antes de `hora_inicio`); el caso real de la app
  (iguales) y el caso legacy de pruebas (un rango de verdad) siguen ambos aceptados.
- **Verificado:** `ruff check` limpio. Migración: `alembic upgrade head` contra RDS sin
  error; round-trip completo (`upgrade head` desde vacío + `downgrade -1` → `upgrade
  head`) verificado en SQLite vía `test_migraciones_sqlite.py` (4/4 en verde, cubre
  exactamente esta migración por ser la punta). Prueba nueva de regresión en
  `test_f1_05_ordenes_escritura.py`
  (`test_crear_oe_con_hora_inicio_igual_a_hora_fin_no_falla`, el caso real que rompía).
  Suite completa del backend en verde (mismo conteo que antes + 1). **Lección**: cuando
  un ADR de frontend cambia la FORMA de un dato que un backend valida con una
  desigualdad estricta, hay que revisar también los CHECK/validators del lado del
  servidor en el mismo ADR — no solo lo que el frontend manda, sino lo que el backend
  todavía exige.

### ADR-113 — FIX: el formulario se quedaba con datos viejos tras "Guardar" (alta → edición)

- **Estado:** aceptada · **Fecha:** 2026-09-23 (F1, corrección crítica detectada en vivo
  justo después de ADR-112: con el 422 ya resuelto, el usuario probó guardar de nuevo).
- **Contexto:** el usuario reportó que, al guardar, "parece que lo guardó pero no se
  salió del formulario, pero tampoco mandó error". La OE en realidad SÍ se creaba bien en
  el backend (confirmado): el bug estaba en el frontend. `OrdenEstacionListPage.tsx`
  implementa a propósito (ADR-103) que tras crear, la pantalla NO vuelve a la lista sino
  que pasa a modo edición de la MISMA OE recién creada (`setModo("edit")`) — pero
  `<OrdenEstacionForm>` sigue siendo la MISMA instancia de React (sin `key` que cambie),
  y casi todo su estado local se inicializa con `useState(oe?.campo ?? default)`, que
  React solo evalúa UNA vez al montar. Sin remount, ese estado (`periodo`, `estacionId`,
  `productoTarifa`, `precioSpot`, etc.) se queda con los valores de ANTES de guardar —
  la OE real ya existe con folio, ids de día y de audio reales, pero el formulario sigue
  mostrando su copia local vieja. Solo lo que se lee directo del prop `oe` en cada render
  (el título, `isEdit`) se actualiza; todo lo demás queda obsoleto en silencio.
- **Decisión:** se agrega `key={modo === "edit" ? (selected?.id ?? "edit") : "new"}` al
  `<OrdenEstacionForm>` en `OrdenEstacionListPage.tsx`. Al cambiar la `key` en la
  transición alta → edición, React desmonta la instancia vieja y monta una nueva, que
  inicializa TODO su estado local desde el `oe` real (ya con folio, ids de día/audio
  reales, `periodo_transmision` recién refrescado vía `refrescarOrdenEstacion`).
- **Consecuencia:** ninguna negativa — es el patrón estándar de React para este caso
  ("estado derivado de props que debe resetear cuando cambia la identidad lógica del
  recurso"). No afecta la edición normal (entrar a editar una OE ya existente desde la
  lista) porque ahí `selected.id` no cambia de una sola vez sin pasar por "view" primero.
- **Verificado:** `tsc --noEmit`/`eslint` limpios (mismos 2 warnings preexistentes).
  Prueba nueva en `OrdenEstacionListPage.test.tsx` (mockeando `crearOrdenEstacionApi`/
  `refrescarOrdenEstacion`/`refrescarOrdenCliente` para simular el ciclo completo de
  alta): sin la `key`, el título se queda en "Nueva Orden de Transmisión" y el botón
  "Cancelar transmisión" nunca aparece (porque la fila de `periodo` sigue sin
  `orden_estacion_dia_id` real); con la `key`, el título cambia a "Editar: OE-2026-9999A"
  (el folio REAL devuelto por el mock) y el botón sí aparece — se confirmó manualmente
  revirtiendo la `key` y viendo la prueba fallar exactamente así, antes de restaurarla.
  Suite `vitest` completa: 306/318 (12 fallas, mismo baseline preexistente + 1 prueba
  nueva — cero regresiones). **Lección**: cuando una pantalla decide deliberadamente NO
  remontar/navegar tras guardar (para mantener contexto, como ADR-103), hay que revisar
  si el componente hijo tiene estado local `useState(prop ?? default)` que dependa de esa
  identidad — si la hay, necesita una `key` explícita o se queda con datos obsoletos sin
  ningún error visible.

### ADR-114 — FIX: "Network Error" al guardar — `get_db()` no debe reventar al cerrar una conexión ya muerta

- **Estado:** aceptada · **Fecha:** 2026-09-24 (F1, reportado justo después de ADR-113:
  con ese fix ya puesto, el usuario probó guardar de nuevo y esta vez el navegador mostró
  directamente "Network Error", sin ningún 4xx/5xx con detalle).
- **Contexto:** el log del backend mostraba `pyodbc.OperationalError: ... Communication
  link failure ... TCP Provider: Se ha anulado una conexión establecida por el software
  en su equipo host` (WSAECONNABORTED, código 10053) — un corte de red intermitente
  hacia RDS, NO específico de este endpoint (aparecía también en `historial_comisiones`
  y otros, endpoints sin relación entre sí — confirma que es de conectividad, no de una
  consulta particular). El problema real no era el corte en sí (inevitable de vez en
  cuando con una BD remota) sino la CONSECUENCIA: `get_db()` (dependencia de FastAPI)
  tenía `finally: session.close()` SIN try/except. Cuando la conexión ya está muerta,
  `close()` intenta un rollback implícito que también falla, lanzando una SEGUNDA
  excepción DENTRO del `finally` de un generador — en un punto que ya no está envuelto
  por el middleware de manejo de errores de FastAPI. Esa segunda excepción se escapa y
  aborta la conexión ASGI entera: el cliente nunca recibe el 500 con JSON que FastAPI ya
  iba a mandar por la excepción original, solo ve el socket cortado ("Network Error" en
  axios/el navegador).
- **Decisión:** envolver `session.close()` en un `try/except Exception: pass` — un
  cierre "best effort". No oculta nada: la sesión de todos modos se descarta aquí
  (viene de un `finally`, no hay nada más que hacer con ella) y `pool_pre_ping` ya se
  encarga de no reutilizar una conexión muerta en el siguiente request.
- **Consecuencia:** con el fix, un corte de red durante un request YA no mata la
  conexión ASGI — el cliente recibe el 500 limpio con JSON de la excepción ORIGINAL
  (p.ej. el error de RDS), en vez de un corte crudo sin ningún mensaje. El corte de red
  en sí sigue pudiendo pasar (es infraestructura, no algo que el código controle); lo
  que cambia es que deja de convertirse en un segundo fallo silencioso.
- **Verificado:** `ruff check` limpio. 2 pruebas nuevas en `test_core_db.py` (con un
  mock cuyo `close()` revienta, `get_db()` termina limpio en vez de propagar esa
  excepción; con un cierre normal, sigue cerrando igual que siempre) — se confirmó
  manualmente revirtiendo el `try/except` y viendo la primera prueba fallar exactamente
  así, antes de restaurarlo. Suite completa del backend en verde (mismo conteo + 2).

### ADR-115 — FIX: "Tarifa por spot" se quedaba con el valor de la duración ANTERIOR cuando la nueva no tenía tarifa en catálogo

- **Estado:** aceptada · **Fecha:** 2026-09-24 (F1, mismo reporte que ADR-114 — el
  usuario pidió corregirlo de una vez: "si no hay tarifa... que no ponga nada en el
  campo tarifa para que el usuario la capture, caso contrario si hay tarifa que se quede
  así como está").
- **Contexto:** el `useEffect` que auto-carga `precioSpot` desde `tarifaReferencia(...)`
  ya sabía "no pisar un valor que el usuario escribió a mano" (comparaba el precio
  actual contra la ÚLTIMA sugerencia, guardada en un `ultimaSugeridaRef`), pero cuando
  la combinación (estación/producto/duración) NO tenía tarifa, el efecto simplemente
  hacía `return` sin tocar nada — dejaba pegado el precio de la ÚLTIMA combinación que
  sí tenía tarifa, en vez de vaciar el campo para que el usuario la capturara.
- **Primer intento (con bug) y su causa real:** agregar una rama "sin tarifa → limpiar"
  pareció no funcionar — el campo seguía sin vaciarse. La causa NO era de lógica de
  negocio sino una condición de carrera con `useRef`: el callback de
  `setPrecioSpot((actual) => ...)` no se ejecuta de inmediato — React lo difiere a
  cuando procesa la cola de estado — así que si ese callback lee
  `ultimaSugeridaRef.current` directo, para cuando por fin corre, la línea siguiente del
  MISMO efecto (`ultimaSugeridaRef.current = null`, o `= sugerida`) ya se ejecutó de
  forma síncrona y el callback termina comparando contra el valor NUEVO del ref, no el
  que existía cuando se decidió actualizar. Fix real: capturar `ultimaSugeridaRef.current`
  en un `const anteriorSugerida` AL PRINCIPIO del efecto, antes de mutar el ref, y usar
  esa constante (no el ref) dentro de ambos callbacks de `setPrecioSpot`.
- **Decisión:** rama "sin tarifa" limpia el campo (`setPrecioSpot(actual => actual === ""
  || actual === anteriorSugerida ? "" : actual)`) — mismo candado que la rama "con
  tarifa" de siempre, ahora ambas usando la constante capturada en vez del ref mutable.
- **Consecuencia:** ninguna negativa; corrige además un bug LATENTE que ya existía en la
  rama "con tarifa" desde antes de este ADR (la misma condición de carrera), que no se
  había notado porque el caso más común (`actual === ""`) lo enmascaraba.
- **Verificado:** `tsc --noEmit`/`eslint` limpios (mismos 2 warnings preexistentes). 2
  pruebas nuevas en `OrdenEstacionForm.test.tsx` (cambiar de una duración CON tarifa a
  una SIN tarifa vacía el campo, y volver a la que sí tiene la reautocompleta; un precio
  tecleado a mano NO se borra al cambiar a una duración sin tarifa). Se depuró el bug
  real con logging temporal antes de escribir el fix definitivo (confirmado que
  desaparece con la captura en `const`, no con más parches sobre el ref). Suite `vitest`
  completa: 308/320 (12 fallas, mismo baseline preexistente + 2 pruebas nuevas — cero
  regresiones).

### ADR-116 — Confirmar "¿generar otra?" tras guardar el alta; "Cancelar" va a Órdenes de Servicio

- **Estado:** aceptada · **Fecha:** 2026-09-24 (F1, petición directa del usuario sobre el
  flujo de alta de OrdenEstacion).
- **Contexto:** desde ADR-103, guardar una OE nueva pasaba directo a modo edición de esa
  misma OE (para poder subir "Material a Transmitir" de inmediato, porque en ese momento
  el audio solo se podía subir con la OE ya creada). Desde ADR-109 eso ya no aplica: el
  material se sube DURANTE la captura, antes de guardar — ese motivo original para
  quedarse en el formulario ya no existe. El usuario pidió un flujo distinto: al guardar,
  preguntar si se quiere capturar otra OE (para ir asignando varias estaciones de la
  misma OC seguidas, sin volver a la lista cada vez); si no, ir derecho a la lista con la
  recién creada arriba. También pidió que "Cancelar" en el alta —que hasta ahora no hacía
  nada útil— regrese a "Órdenes de Servicio" en vez de solo cerrar el formulario; y que
  este flujo de confirmación sea EXCLUSIVO del alta — en edición, "Guardar" debe seguir
  guardando sin preguntar nada más.
- **Decisión:**
  1. `OrdenEstacionListPage.tsx`: el branch de creación de `onGuardar` ya NO hace
     `setModo("edit")` — guarda la OE recién creada en un nuevo estado `oeReciente` (esto
     dispara el modal) y recuerda la OC usada en `ocParaNuevaActual` (para poder repetir
     sobre la MISMA OC en la siguiente vuelta). El branch de EDICIÓN (`actualizarOE`) no
     cambia: sigue guardando y volviendo a "view" directo, sin ningún modal — el pedido de
     "en ediciones solo debe guardar" ya era el comportamidiento existente, no hubo que
     tocarlo.
  2. Nuevo `<ConfirmDialog>` (componente ya existente, reusado — `shared/ui`), visible
     mientras `oeReciente != null`: "¿Deseas generar otra Orden de Transmisión para esta
     misma Orden de Servicio?". "Sí, generar otra" limpia `oeReciente` y sube un contador
     `intentoNuevo` que cambia la `key` de `<OrdenEstacionForm>` (`new-${intentoNuevo}`)
     — fuerza un remount con estado en blanco (mismo mecanismo que ADR-113 para la
     transición alta→edición, aplicado aquí a "otra alta más"). "No, ir a la lista" fija
     `selectedId` a la OE recién creada y pone `modo("view")` — la lista ya ordena por
     `created_at` descendente con las nuevas al frente (mismo criterio de siempre), así
     que aparece arriba sin lógica extra.
  3. `onCancelar` de `OrdenEstacionForm.tsx` cambia de `() => void` a `(ocId?: string) =>
     void` — el formulario manda la OC actualmente elegida (`oc?.id`, puede no haber
     ninguna si se canceló antes de elegir). En el alta, `OrdenEstacionListPage.tsx` usa
     ese id para navegar a "Órdenes de Servicio" vía el `onVerOC` que ya recibía como
     prop (mismo callback que usa el resto de la pantalla); sin OC elegida, se queda en
     la lista de Transmisión. En edición, el comportamiento no cambia (vuelve a "view").
- **Consecuencia:** el botón "+ Nueva Orden de Transmisión" de la lista reinicia
  `ocParaNuevaActual` al valor del prop original — evita que una sesión de "generar
  otra" anterior deje la OC fija para una sesión de alta completamente nueva y suelta.
- **Verificado:** `tsc --noEmit`/`eslint` limpios (mismos 2 warnings preexistentes). Se
  reemplazó la prueba de ADR-113 que verificaba la transición automática a edición (ya
  no existe con este cambio) por 4 pruebas nuevas en `OrdenEstacionListPage.test.tsx`:
  el modal aparece al guardar (y ya NO pasa a modo edición); "Sí, generar otra" deja el
  formulario en blanco; "No, ir a la lista" regresa a la lista con la OE recién creada
  visible; "Cancelar" en el alta llama a `onVerOC` con la OC elegida. Suite `vitest`
  completa: 311/323 (12 fallas, mismo baseline preexistente — cero regresiones).
- **Pendiente:** el usuario reportó además que el botón "Editar" de una Orden de
  Transmisión existente aparecía inhabilitado/ausente en un caso puntual — se investigó
  la condición que lo controla (`OrdenEstacionDetailPanel.tsx`: solo se muestra si
  `oe.estatus === "asignada_afiliado"`, reflejo de `FROZEN_STATES_OE` del backend: una OE
  solo se puede corregir en `borrador`/`asignada`, antes de que existan `Verificacion`
  ligadas a sus días) y se encontró un defecto real pero DISTINTO al reportado:
  `MAPA_ESTATUS_OE` (`adapters/vocabulario.ts`) mapea `cancelada` al mismo bucket que
  `borrador`/`asignada` (`asignada_afiliado`), así que una OE CANCELADA muestra
  incorrectamente el botón "Editar" (el backend la rechazaría con 409 si se intentara
  guardar). No se encontró una forma de reproducir "un botón que debería estar
  habilitado y no lo está" sin saber el folio/estado exacto de la OE en cuestión — se le
  preguntó al usuario para poder reproducirlo antes de tocar la condición.

### ADR-117 — Toda OE nueva salta 2.1 "Asignada" y nace directo en 2.2 "Programados" (REVERTIDA)

- **Estado:** ~~aceptada~~ **REVERTIDA el mismo día (2026-09-24)** — el usuario pidió
  probar el comportamiento antes de darlo por definitivo ("necesito analizar algo
  primero") y luego confirmó explícitamente deshacerlo por completo. Se restauraron
  `orden_estacion.py::create()` (vuelve a dejar la OE en `asignada`, sin
  `spots_programados` automático) y las ~9 pruebas de backend que se habían
  quitado/reescrito para este ADR, línea por línea, contra lo que ya estaba antes de
  esta entrada — no se usó `git checkout` porque los archivos tocados mezclaban ADR-117
  con otros ADRs de la misma sesión (109/111/112/113/114/115/116/118) que SÍ se
  conservan; revertir por git habría tirado esos también. Se deja el contexto completo
  abajo, tal como se pensó, por si se retoma más adelante — nada de esto llegó a tocar
  datos reales (la conexión a RDS estuvo caída durante toda la ventana en que este ADR
  estuvo activo, así que no hay ninguna OE real creada bajo este comportamiento que
  limpiar).
- **Fecha:** 2026-09-24 (F1, petición directa del usuario sobre el
  ciclo de vida de OrdenEstacion — se conservan los 3 sub-estados visibles 2.1/2.2/2.3,
  solo cambia CUÁNDO se alcanza cada uno).
- **Contexto:** el usuario pidió que, al guardar una OE nueva, se salte 2.1 "Asignada" y
  quede directo en 2.2 "Programados" — conservando los reportes PDF ya existentes (#1
  Orden de servicio, etc.). Antes de programar, se investigaron y confirmaron
  explícitamente con el usuario DOS consecuencias que este salto trae consigo (rondas de
  preguntas por separado, ambas con la misma respuesta: "sí, acepto"):
  1. **Edición permanentemente bloqueada.** Hoy, corregir tarifa/días/estación
     (`OrdenEstacionUpdate`) solo se permite en `borrador`/`asignada`
     (`FROZEN_STATES_OE`) — nunca en `en_transmision` en adelante, porque ya existen
     `Verificacion` ligadas a los días. Si la OE nace directo en `en_transmision`,
     **nunca** pasa por un estado editable: un error de captura ya no se corrige, hay
     que cancelar la orden y crear otra. Usuario: confirmado, así lo quiere.
  2. **El paso de confirmación "Programados" pierde sus dos capacidades propias.** Hoy
     "Capturar Programados" (2.1→2.2, `avanzar_programados()`) permite (a) confirmar un
     número de spots DISTINTO al asignado para algún día, y (b) adjuntar un PDF de
     "reporte programados" (`reporte_programados_ref`). Si la OE ya nace en 2.2, este
     paso deja de ser alcanzable — `spots_programados` siempre será igual a
     `spots_asignados`, sin reporte adjunto en ese punto; cualquier diferencia real solo
     se ve hasta "Capturar Reales" (2.3), como ya funciona ahí. Usuario: confirmado,
     correcto, ya no hacen falta.
- **Decisión:**
  1. `OrdenEstacionService.create()`: el `estatus` inicial de la fila
     (`OrdenEstacion(...)`) cambia de `EstatusOrdenEstacion.ASIGNADA.value` a
     `EstatusOrdenEstacion.EN_TRANSMISION.value` — la OE nunca existe en la base como
     "asignada".
  2. Cada `OrdenEstacionDia` creada en el mismo `create()` recibe
     `spots_programados=dia.spots_asignados` (mismo default que usaba
     `avanzar_programados()` sin overrides — "confirmado tal cual lo asignado").
     `reporte_programados_ref` de la OE se queda en `None` (default de la columna, sin
     cambio).
  3. `avanzar_programados()` (el método/endpoint) **no se tocó** — sigue existiendo, con
     su guarda de siempre (`solo desde 'asignada'`), pero ahora es efectivamente
     inalcanzable (ninguna OE llega ahí desde `create()`). No se retiró el código: es
     exactamente el mismo criterio que ya aplicaba a otros estados terminales
     (`cerrada`/`cancelada`) — mecanismo defensivo que se queda, aunque en la práctica no
     se dispare.
- **Consecuencia (efecto dominó en el frontend, SIN cambios de código):** el frontend ya
  reacciona dinámicamente al `estatus` real de cada OE — no había ningún supuesto
  hardcodeado de "una OE recién creada está en 2.1". Por eso, este ADR es 100% backend:
  - El botón "Editar" (`oe.estatus === "asignada_afiliado"`) deja de aparecer de
    inmediato para OEs nuevas — coherente con que editar ya no es posible.
  - El botón "→ Capturar programados (2.2)" deja de aparecer (esa OE ya está más allá);
    en su lugar aparece directo "→ Capturar reales (2.3)".
  - "PDF #1 · Orden de servicio" sigue disponible siempre (nunca estuvo gateado por
    estatus — confirmado en `orden_estacion_pdf.py`, sin cambios). "PDF #2 · Programados"
    (gateado a `estatus !== "asignada_afiliado"`) queda disponible de inmediato, en vez de
    hasta después de un paso manual — exactamente lo que pedía "conservando los reportes
    PDF's que venimos creando".
  - El tab "2.1 Asignadas" de la lista de Órdenes de Transmisión queda vacío para
    cualquier OE creada desde este ADR en adelante (las que ya existían de antes, en
    "asignada", se quedan ahí hasta que alguien las avance normalmente).
- **Pruebas de backend retocadas/retiradas** (el estado que guardaban dejó de ser
  alcanzable — se documenta cada caso, no se "arreglaron a la fuerza"):
  - **Retiradas por completo** (probaban ÚNICAMENTE que `update()` funcionara sobre una
    OE recién creada — capacidad que ya no existe):
    `test_editar_oe_recalcula_al_cambiar_solo_spots_bonificables`,
    `test_editar_oe_en_asignada_permite_corregir_tarifa_y_dias`,
    `test_editar_oe_solo_tarifa_conserva_los_dias_existentes`,
    `test_editar_oe_permite_tarifa_mayor_a_la_de_la_oc_con_pct_oir_negativo`,
    `test_editar_oe_cambia_duracion_y_recalcula_tarifa_sugerida`,
    `test_editar_oe_precio_distinto_a_tarifa_sugerida_con_motivo_audita`/`_sin_motivo_400`
    (`test_f1_05_ordenes_escritura.py`), y `test_update_con_dias_preserva_el_dia_cancelado`
    (`test_f1_08_cancelar_transmision.py` — su regresión, "no romper la FK de un día
    cancelado al editar", ya no aplica: no hay forma de llegar a editar).
  - **Simplificadas** (ya no hace falta forzar el estatus a mano, ya nace así):
    `test_editar_oe_congelada_en_transmision_409`, `test_pdf_reales_rechaza_si_aun_no_se_captura`.
  - **Reescritas quitando el paso `avanzar_programados()` redundante** (y recalculando
    valores esperados donde ese paso SÍ traía un override real, p.ej. la incidencia de
    `test_flujo_programados_reales_genera_incidencia_y_cascada` pasó de -2/-1600.00 a
    -4/-3200.00 porque ya no se puede confirmar 8 en vez de 10):
    `test_flujo_programados_reales_genera_incidencia_y_cascada`,
    `test_cascada_solo_al_cerrar_la_ultima_oe`,
    `test_crear_oe_permitido_en_verificacion_si_quedan_spots_sin_asignar`,
    `test_cerrar_backfill_comisiones_y_flags`,
    `test_cancelar_dia_ya_verificado_por_flujo_normal_409`,
    `test_avanzar_reales_no_truena_con_un_dia_ya_cancelado`,
    `test_pdf_programados_se_genera_tras_avanzar` (renombrada
    `test_pdf_programados_se_genera_desde_que_se_crea`).
  - `test_cancelar_dia_con_bonificables_que_excederian_lo_restante_400`: capturaba
    `cantidad_spots_bonificables` vía `update()` DESPUÉS de crear — se movió a
    `_oe_payload(..., cantidad_spots_bonificables=15)` en el propio `create()` (ese campo
    sigue siendo 100% capturable en el alta, solo cambió DÓNDE se fija en la prueba).
  - `test_editar_oe_rechaza_dia_fuera_de_campania`/`_rechaza_exceder_balance_de_spots_de_la_oc`
    NO se tocaron — siguen en verde porque `StateTransitionError` (la que ahora se lanza
    primero, por estar congelada) es subclase de `DomainError` (lo que ya esperaban) — el
    `pytest.raises(DomainError)` sigue siendo válido, aunque técnicamente ya no ejercita
    la validación específica que su nombre describe (ambas rutas de `update()` son código
    muerto en la práctica). No se profundizó más ahí por alcance/tiempo.
  - Corrección de comentarios desactualizados (sin cambio de aserciones):
    `test_cerrar_con_oe_pendiente_409` ("se queda en asignada" → "en_transmision").
- **Verificado:** `ruff check` limpio en todos los archivos tocados. Suite completa del
  backend en verde (todos los archivos, incluyendo F2/F3, que no usan `avanzar_programados`
  ni dependen de este flujo — sin regresiones fuera de F1). Sin migración: ni `estatus` ni
  `spots_programados` son columnas nuevas, solo cambió CUÁNDO se llenan. Prueba de humo en
  vivo contra RDS **no se pudo completar**: la instancia real
  (`devapps.cyd2zy4jjmkm.us-west-2.rds.amazonaws.com`) estaba inalcanzable desde esta
  máquina en el momento de la verificación (`/health/db` → `"unreachable"`, timeout de
  conexión — un problema de red distinto al de ADR-114, aquí ni siquiera se logra
  conectar, no es una caída a media transacción); la cobertura automatizada (SQLite,
  ADR-028) no depende de esa conectividad y ya ejercita el flujo completo
  create→reales→cierre con las nuevas reglas.

### ADR-118 — PDF "Horarios Programados": quita Pedidos/Asignados, agrega Material a Transmitir, un solo Horario

- **Estado:** aceptada · **Fecha:** 2026-09-24 (F1, petición directa del usuario tras
  probar el reporte en vivo).
- **Contexto:** el usuario probó el PDF #2 (Horarios Programados, `generar_pdf_programados`)
  y pidió 3 cambios a su tabla de días: (1) quitar las columnas "Pedidos" y "Asignados",
  (2) agregar una columna "Material a Transmitir", (3) dejar un solo valor de horario en
  vez de "Hora Inicio"/"Hora Término" por separado — mismo criterio que ya se aplicó en la
  captura web (ADR-107/108: desde entonces `hora_inicio`/`hora_fin` se capturan siempre
  iguales, así que mostrar las dos por separado en el PDF ya no aportaba nada).
- **Decisión:**
  1. `_Contexto` (el objeto interno que arma `_cargar_contexto` para los 3 PDFs) gana
     `audios: list[OrdenEstacionAudio]` — se cargan una sola vez, ordenados por `orden`
     (0 = default). Antes no se cargaban en absoluto para ningún PDF.
  2. Nueva función `_nombre_material(dia, audios)`: mismo criterio que `nombreMaterial()`
     del frontend (`PeriodoTransmisionGrid.tsx`) — el override propio del día
     (`dia.orden_estacion_audio_id`) si tiene uno, si no el default (`audios[0]`); "—" si
     no hay ningún audio subido.
  3. `_fila_dia_programado(dia, nombre_material)` (antes recibía `programado: int`, ya
     no): la fila pasa de 5 columnas (`Fecha | Hora Inicio | Hora Término | Pedidos |
     Asignados`) a 3 (`Fecha | Horario | Material a Transmitir`), con `colWidths`
     reajustados (`[1.4, 1.1, 2.5]` en vez de `[1.7, 1.25, 1.25, 0.7, 0.75]`, dándole más
     espacio a la columna nueva por si el nombre del archivo es largo).
  4. El total de "TOTAL SPOTS" del encabezado (`total_programado`, arriba de la tabla) NO
     se tocó — sigue sumando `spots_programados`/`spots_asignados` por día, solo se quitó
     de la TABLA de abajo (ya vivía redundante en 2 lugares).
- **Consecuencia:** ninguna negativa — es un cambio puramente de presentación del PDF #2;
  no toca el modelo de datos, `generar_pdf_reales`/`generar_pdf_servicio`, ni la captura
  web (que ya mostraba exactamente este mismo criterio desde ADR-107/108/109).
- **Verificado:** `ruff check` limpio. Como el resto de este archivo (ver docstring de
  `test_f1_06_ordenes_pdf.py`), el contenido de texto del PDF no se afirma directamente
  (reportlab genera binario, sin un extractor de texto en el proyecto) — se cubre en 2
  niveles: (a) 3 pruebas unitarias puras sobre `_nombre_material` (sin audios → "—"; sin
  override → el primero subido; con override → el del día, no el default) y (b) una
  prueba de integración que sube 2 audios reales, asigna el segundo a un día por
  override, y confirma que `generar_pdf_programados` no truena con esos datos. Suite
  completa del archivo: 10/10 en verde.

### ADR-119 — "Capturar Reales" cambia testigos por "Evidencias de lo Transmitido" (audios)

- **Estado:** aceptada · **Fecha:** 2026-09-24 (F1, petición directa del usuario sobre la
  pantalla "Capturar Reales", 2.2→2.3).
- **Contexto:** el usuario pidió quitar los campos "URL de testigos" y "Ubicación
  alterna" (`testigos_url`/`testigos_ubicacion_alterna`, texto libre sin ningún
  mecanismo de carga) y sustituirlos por "Evidencias de lo Transmitido": subida de
  audios, replicando la funcionalidad YA existente de "Material a Transmitir"
  (ADR-103/ADR-109). Antes de implementar se confirmaron 2 decisiones con el usuario:
  1. Las columnas `testigos_url`/`testigos_ubicacion_alterna` en `OrdenEstacion` **NO se
     eliminan** de la base (sin migración de columnas) — se preserva cualquier dato ya
     capturado en RDS; simplemente dejan de leerse/escribirse desde el flujo de captura.
  2. "Evidencias" queda **opcional** (mismo criterio que tenían los campos de testigos
     que reemplaza) — NO se replica la regla de ADR-110 ("Material a Transmitir"
     obligatorio para crear una OE).
- **Decisión:**
  1. Tabla nueva `orden_estacion_evidencia` (modelo `OrdenEstacionEvidencia`, migración
     `0b643d77d4cc`) — mismo patrón que `OrdenEstacionAudio` pero **lista PLANA**: sin
     `orden` ni concepto de default/override por día (a diferencia de "Material a
     Transmitir", una evidencia no se "asigna" a un día en particular — es prueba
     general de lo transmitido). Ordenada por `created_at`.
  2. Servicio: `evidencias()`/`agregar_evidencia()`/`eliminar_evidencia()`/
     `obtener_evidencia()` — mismo criterio que sus contrapartes de audio
     (`leer_adjunto` con `EXTENSIONES_AUDIO_ORDENES`/`s3_max_audio_bytes`, el objeto en
     S3 no se borra al quitar la fila, ADR-042). Sin lógica de renumeración (no hay
     `orden` que renumerar). Endpoints dedicados
     `GET`/`POST /{item_id}/evidencias`, `GET /{item_id}/evidencias/{id}/archivo`,
     `DELETE /{item_id}/evidencias/{id}` — mismos permisos que audio
     (`ordenes:leer`/`ordenes:editar`). Sin variante de "staging": a diferencia de
     "Material a Transmitir" (que necesitaba subir ANTES de que la OE existiera, ADR-109),
     "Capturar Reales" siempre ocurre sobre una OE YA guardada — la subida es directa
     desde el principio.
  3. `OrdenEstacionRealesIn` ya NO acepta `testigos_url`/`testigos_ubicacion_alterna`
     (se quitaron de la clase, con docstring explicando el reemplazo); `avanzar_reales()`
     ya no los escribe. Las columnas de `OrdenEstacion` se quedan intactas (ver
     contexto) — Pydantic simplemente ignora esas claves si un cliente viejo las manda
     (sin `extra="forbid"` en ese schema), no truena.
  4. Frontend: `EvidenciasTransmitido.tsx` (nuevo, calcado de `MaterialATransmitir.tsx`,
     sin el badge "Default"/"#N" ni la recarga completa al borrar — al no haber
     `orden` que renumerar, basta con filtrar la lista en el cliente). `RealesForm.tsx`
     reemplaza la sección "Testigos y notas" por "Evidencias y notas" (el campo de notas
     de transmisión se conserva, sin cambios); carga las evidencias existentes vía
     `useEffect` keyed en `oe.id` (la OE siempre existe aquí, a diferencia del alta de
     OE — sin la complejidad de `audiosStaging`/`hayMaterial` de ADR-109/110).
     `testigos_url`/`testigos_ubicacion_alterna` se quitan de `types.ts`
     (`OrdenEstacion`), `fromApi.ts` y `toApi.ts#realesToApi`/`AvanzarARealesInput` — el
     DTO crudo (`ordenesApiDTO.ts`) SÍ los conserva (el backend los sigue devolviendo,
     por fidelidad al contrato real; solo la capa de la app deja de consumirlos).
- **Consecuencia:** ninguna negativa. Cualquier OE con `testigos_url`/
  `testigos_ubicacion_alterna` ya capturados antes de este ADR conserva esos valores en
  la base (consultables directo en RDS si algún día hicieran falta) — simplemente ya no
  se ven ni se editan desde la pantalla.
- **Verificado:** `ruff check`/`tsc --noEmit`/`eslint` limpios. Backend: nuevo archivo
  `test_f1_10_evidencias_transmitido.py` (7 pruebas: alta en orden de llegada, borrar
  una no afecta a las demás, 404 cruzado entre OEs, HTTP subir/listar/descargar/borrar,
  RBAC Nóminas sin acceso, formato no permitido 400, y que `POST .../reales` con
  `testigos_url` en el body ya no lo persiste). Migración verificada contra RDS
  (`alembic upgrade head`) y round-trip completo en SQLite
  (`test_migraciones_sqlite.py`, cubre esta migración por ser la punta). Suite completa
  del backend en verde. Frontend: nuevo `RealesForm.test.tsx` (2 pruebas: los campos de
  testigos ya no aparecen; subir una evidencia la refleja en la lista y el payload de
  "Avanzar" ya no trae `testigosUrl`/`testigosUbicacionAlterna`) — primera vez que este
  componente tiene cobertura de pruebas. Suite `vitest` completa: 313/325 (12 fallas,
  mismo baseline preexistente + 2 pruebas nuevas — cero regresiones).

### ADR-120 — "Enviar por correo"/"Imprimir" al generar cualquiera de los 3 PDFs de OrdenEstacion (bundle fijo a contactos del afiliado)

- **Estado:** aceptada · **Fecha:** 2026-09-24 (F1, petición directa del usuario).
- **Contexto:** el usuario pidió que, al generar el PDF de la Orden de Transmisión
  (cualquiera de los 3: Servicio/Programados/Reales), la pantalla proponga dos opciones
  — "Enviar por correo" o "Imprimir" — en vez de abrir el PDF directo. El envío por
  correo debía: ir a los correos cargados de los contactos de la estación, con Asunto
  fijo "Orden de Transmisión", y adjuntar el material de transmisión + el PDF de
  Programados. Antes de implementar se confirmaron con el usuario 4 decisiones (todas
  vía preguntas explícitas, no asumidas):
  1. **Vía de entrega:** el backend sigue enviando el correo directo (como ADR-105,
     SES/local), NO se abre un cliente de correo local — un `mailto:` no puede llevar
     adjuntos automáticos (limitación del navegador/SO, no del código), y adjuntar los
     audios + el PDF era un requisito explícito del usuario.
  2. **Alcance del diálogo:** aparece al generar CUALQUIERA de los 3 PDFs, y en los 3
     casos "Enviar por correo" manda SIEMPRE el mismo paquete fijo (Programados + Material
     a Transmitir), sin importar cuál PDF disparó el diálogo.
  3. **Destinatarios:** automático, a TODOS los `ContactoAfiliado` **activos** con correo
     cargado del Afiliado dueño de la Estación (la Estación no tiene contactos propios) —
     sin captura ni edición manual por parte del usuario.
  4. **Alcance de "Imprimir":** solo el PDF que se estaba generando (no los 3 juntos).
  5. **Sin contactos activos con correo:** el botón "Enviar por correo" se deshabilita de
     antemano (con explicación), no se deja fallar el intento.
- **Decisión:**
  1. `CorreoPort.enviar()` (`app/integrations/correo/`) — `destinatario` pasa de `str` a
     `str | list[str]` (adapters `local`/`ses` actualizados; SES usa `Destinations`/`To`
     con la lista completa). Cambio de la capa de integración únicamente, sin tocar el
     envío individual existente (ADR-105) que sigue mandando un solo string.
  2. `envio_correo_pdf.py`: `TipoPdfOrdenEstacion` gana un 4º valor,
     `ORDEN_TRANSMISION = "orden_transmision"` — NO es un PDF generable (no vive en
     `_GENERADORES`; el envío individual por-tipo ahora guarda ese caso explícitamente).
     Nueva función `enviar_correo_orden_transmision()`: resuelve `Estacion.afiliado_id` →
     `ContactoAfiliado` activos con `email_contacto` no vacío (400 si no hay ninguno, sin
     tocar la bitácora); genera el PDF de Programados + junta todo `OrdenEstacionAudio` de
     la OE vía `AlmacenamientoPort.obtener()`; un solo envío con TODOS los destinatarios.
     Reusa `LogEnvioCorreoOrdenEstacion` (mismo criterio de auditoría, un registro por
     intento) — `destinatario_email` se ensancha de 320 a 2000 caracteres (lista
     separada por coma; no amerita tabla hija, nunca se filtra por destinatario
     individual). Migración `a7c1f3e9b2d4` (CHECK constraint + ancho de columna, con
     rama `batch_alter_table` para SQLite). Endpoint nuevo
     `POST /ordenes/estaciones/{id}/correo-orden-transmision` (sin body,
     `ordenes:editar`).
  3. Frontend: `FilaPdf`/`BotonPdf` de `OrdenEstacionDetailPanel.tsx` se fusionan — el
     clic en "📄 PDF #N" ya NO abre el visor directo, revela un mini-diálogo con
     "✉️ Enviar por correo" (nuevo `enviarCorreoOrdenTransmisionApi`, sin captura de
     destinatario) / "🖨️ Imprimir" (mismo `previsualizarPdfOrdenEstacion` de siempre) /
     "Cancelar". `puedeEnviarCorreo` se resuelve UNA vez por OE con
     `contactoAfiliadoApi.listPorAfiliado(afiliado.id, {activo: true})` (endpoint ya
     existente de catálogos, sin crear uno nuevo) — deshabilita "Enviar por correo" con
     tooltip si no hay ningún contacto activo con correo. El "último envío" ya no se
     muestra por-PDF (el envío no es por-tipo): se muestra UNA vez para toda la OE,
     buscando el más reciente `tipoPdf === "orden_transmision" && exitoso` del historial
     ya existente (`GET /envios-correo`, sin cambios).
- **Consecuencia:** el envío individual por-tipo de ADR-105 (un PDF, un destinatario
  capturado a mano) sigue existiendo en el backend (`enviar_pdf_orden_estacion_por_correo`,
  endpoint `POST .../pdf/{tipo}/enviar-correo`) pero YA NO tiene UI propia — quedó
  reemplazado en la pantalla por este flujo. Se deja el código/endpoint viejo intacto
  (con sus pruebas) en vez de borrarlo, por si se necesita reactivar un envío puntual
  distinto al paquete fijo. Sigue pendiente `CORREO_BACKEND=ses` en producción (mismo
  `[[POR LLENAR]]` de ADR-105) — en dev el envío solo se registra en log.
- **Verificado:** `ruff check` limpio. Backend: nuevo `test_f1_11_correo_orden_transmision.py`
  (8 pruebas: manda solo a activos con correo, ignora inactivos/sin correo, 400 sin
  contactos activos, adjunta PDF Programados + N audios, falla del adaptador registra
  bitácora con `exitoso=False`, 404 de OE inexistente, HTTP envío exitoso, HTTP 400 sin
  contactos). Migración verificada con `test_migraciones_sqlite.py` (fresh + round-trip).
  Suite completa del backend en verde (todas las pruebas, sin regresiones). Frontend:
  `tsc --noEmit`/`eslint` limpios; `OrdenEstacionDetailPanel.test.tsx` actualizado (el
  test de "abre el visor con su propio tipo" ahora pasa primero por "Imprimir"). Suite
  `vitest` completa: mismo baseline preexistente de 12 fallas (auth, no relacionado) —
  cero regresiones nuevas.

### ADR-121 — Se salta "2.2 Capturar Programados" como paso manual (2.1 → 2.3 directo, sin perder edición)

- **Estado:** aceptada · **Fecha:** 2026-09-25 (F1, petición directa del usuario).
- **Contexto:** el usuario pidió saltarse "2.2 Capturar Programados" porque los datos que
  ese paso confirmaba (el `periodo_transmision`) ya se capturan completos desde el alta de
  la OE. Pidió además conservar la edición de la orden mientras no se llegue a "2.3
  Reales", y seguir permitiendo adjuntar el "reporte del afiliado" (antes solo capturable
  en ese paso 2.2). **Precedente directo: ADR-117** (mismo día, revertida) intentó algo
  parecido haciendo que la OE naciera directo en `en_transmision` — eso rompía la edición
  para siempre, porque `FROZEN_STATES_OE` congela justo desde ese estado. Se evitó
  repetir el problema con un enfoque distinto (confirmado con el usuario antes de
  programar): la OE se queda en `asignada` (que YA es editable hoy) y "Capturar Reales"
  se habilita para avanzar DIRECTO desde ahí, sin pasar por `en_transmision`.
- **Decisión:**
  1. `OrdenEstacionCreate`/`OrdenEstacionUpdate` ganan `reporte_programados_ref` (mismo
     campo/columna que ya existía, antes solo expuesto en `OrdenEstacionProgramadosIn`) —
     se puede adjuntar/corregir desde el alta o mientras la OE siga editable. Sin cambio
     de esquema (la columna ya existía).
  2. `avanzar_reales()`: la precondición pasa de exigir `estatus == en_transmision` a
     aceptar `asignada` **o** `en_transmision` — cubre tanto el flujo nuevo (salta 2.2)
     como cualquier OE que ya haya avanzado por la vía manual de siempre (que se deja
     intacta, sin UI propia — ver `avanzar_programados()`/endpoint `POST .../programados`,
     todavía funcionales por si hiciera falta un envío puntual).
  3. `generar_pdf_programados()`: se quita el rechazo cuando `estatus == asignada` — el
     PDF de Programados ya está listo desde que la OE existe (el fallback
     `spots_programados` → `spots_asignados` ya cubría la comparación).
  4. Frontend: se retira el botón "→ Capturar programados (2.2)" y toda la pantalla que
     disparaba (`ProgramadosForm.tsx`, borrado — quedaba inalcanzable) — "→ Capturar
     reales (2.3)" ahora aparece desde `asignada_afiliado` (además de
     `programados_conciliados`, por compatibilidad con OEs ya avanzadas). El PDF #2 ya no
     se oculta en `asignada_afiliado`. "Reporte del afiliado" se agrega a
     `OrdenEstacionForm.tsx` (alta/edición), reusando `AdjuntoOrdenInput` — igual que ya
     lo hacía `ProgramadosForm.tsx`.
- **Consecuencia:** el endpoint `POST .../programados` sigue vivo en el backend (con sus
  pruebas) pero sin entrada en la UI — se conserva por si se necesita reactivar un ajuste
  puntual de `spots_programados` distinto al asignado, caso que ya no tiene pantalla
  dedicada.
- **Verificado:** backend: 2 pruebas nuevas (avanzar directo desde `asignada` genera
  incidencias correctamente contra `spots_asignados`; `reporte_programados_ref` se
  guarda desde alta y se corrige por edición) + `test_pdf_programados_rechaza_si_aun_no_se_captura`
  actualizado a `test_pdf_programados_se_genera_desde_asignada`. Suite completa del
  backend en verde. Frontend: `tsc --noEmit`/`eslint` limpios, `OrdenEstacionDetailPanel.test.tsx`
  actualizado (PDF #2 ya aparece en `asignada_afiliado`). Sin regresiones nuevas.

### ADR-122 — El adaptador `local` de correo guarda un `.eml` real (revisar el mensaje sin SES/AWS)

- **Estado:** aceptada · **Fecha:** 2026-09-25 (F1, petición directa del usuario, tras
  reportar que el correo "nunca le llega" — diagnóstico: `CORREO_BACKEND` sin configurar
  usa `local` por default, que nunca envía nada real, solo lo registra en la bitácora
  como `exitoso=true`, ver ADR-105).
- **Contexto:** el usuario propuso "inventar" un remitente con `CORREO_BACKEND=ses` para
  probar cómo queda armado el correo — se explicó que esa vía SÍ llama a la API real de
  AWS SES (con las credenciales ya presentes en `.env` para S3), así que no simula, falla
  o intenta enviar de verdad. Se propuso en su lugar mejorar el adaptador `local` para
  construir el mismo mensaje MIME real y guardarlo en disco — confirmado con el usuario.
- **Decisión:**
  1. `app/integrations/correo/mime.py` (nuevo): `construir_mime()` — arma el
     `MIMEMultipart` (asunto, cuerpo, adjuntos) una sola vez, compartido por ambos
     adaptadores (antes vivía solo dentro de `CorreoSES.enviar()`).
  2. `CorreoLocal.enviar()`: además de loguear, arma el mensaje con `construir_mime()`
     (remitente de mentira, `pruebas-grc-oir@simulado.local` — en modo local nunca hace
     falta un `SES_FROM_EMAIL` real configurado) y lo guarda como
     `<STORAGE_LOCAL_ROOT>/correos_simulados/<fecha>_<destinatario>.eml` — un archivo de
     correo real, abrible con doble clic en cualquier cliente de escritorio (Outlook,
     Thunderbird...), con los adjuntos reales adentro. Nada sale a internet.
  3. `get_correo()` pasa `settings.storage_local_root` a `CorreoLocal` (antes no recibía
     nada).
- **Consecuencia:** ninguna negativa — es aditivo, no cambia el comportamiento de
  `CorreoSES` ni la bitácora. La carpeta `correos_simulados/` no se limpia sola (mismo
  criterio que el resto de `_storage_local/`); si crece mucho, se borra a mano.
- **Verificado:** nuevo `test_integraciones_correo.py` (4 pruebas: `construir_mime` con
  un destinatario y con lista, `CorreoLocal` guarda un `.eml` parseable con asunto/
  adjuntos correctos, no truena sin destinatarios). Probado además end-to-end contra el
  backend real: un envío generó un `.eml` de ~1 MB con el PDF de Programados y un audio
  adjuntos correctamente. Suite completa del backend en verde.

### ADR-123 — "Formato de Horarios Reales" junto a "Evidencias de lo Transmitido" (cualquier formato, lista negra)

- **Estado:** aceptada · **Fecha:** 2026-09-25 (F1, petición directa del usuario).
- **Contexto:** el usuario pidió un campo nuevo en "Capturar Reales", al lado de
  "Evidencias de lo Transmitido", con la misma funcionalidad (subir/listar/descargar/
  quitar) pero que aceptara CUALQUIER formato (PDF, Excel, TXT, audio...) salvo `.exe`.
  Se le explicó que esto es lo OPUESTO al criterio de todo el módulo (lista BLANCA +
  validación de contenido/magic bytes en cada campo existente) y se confirmaron 2
  decisiones antes de programar: (1) reforzar el bloqueo más allá de solo `.exe`
  (ejecutables/scripts en general) y (2) revisar el contenido real del archivo (firma de
  ejecutable de Windows, "MZ") sin importar la extensión declarada — para que un
  ejecutable renombrado no se cuele.
- **Decisión:**
  1. `app/integrations/almacenamiento/documentos.py`: nueva función `leer_adjunto_libre()`
     — único caso del módulo con LISTA NEGRA (`EXTENSIONES_PELIGROSAS`, ~40 extensiones
     de ejecutables/scripts, referencia: lista de adjuntos bloqueados de Gmail) en vez de
     blanca. Rechaza también cualquier contenido que empiece con la firma DOS/PE `"MZ"`
     (todo ejecutable/DLL de Windows), sin importar la extensión que declare el archivo.
     No fuerza ninguna extensión de salida (a diferencia de `leer_pdf`): conserva la
     extensión original del archivo subido.
  2. Tabla nueva `orden_estacion_formato_real` (modelo `OrdenEstacionFormatoReal`,
     migración `b8d4c1a5e0f7`) — mismo patrón que `OrdenEstacionEvidencia` (ADR-119):
     lista PLANA, sin `orden` ni default/override por día, ordenada por `created_at`.
  3. Servicio: `formatos_reales()`/`agregar_formato_real()`/`eliminar_formato_real()`/
     `obtener_formato_real()` — calcados de sus contrapartes de evidencia, usando
     `leer_adjunto_libre()` en vez de `leer_adjunto()`. Tope propio,
     `S3_MAX_FORMATO_REAL_BYTES` (default 20 MB, no reusa el de audio/PDF). Endpoints
     dedicados `GET`/`POST /{item_id}/formatos-reales`,
     `GET /{item_id}/formatos-reales/{id}/archivo`, `DELETE /{item_id}/formatos-reales/{id}`
     — mismos permisos que evidencias (`ordenes:leer`/`ordenes:editar`).
  4. Frontend: `FormatoHorariosReales.tsx` (nuevo, calcado de `EvidenciasTransmitido.tsx`)
     — sin `accept` en el `<input type="file">` (no hay un conjunto cerrado de formatos
     que sugerir) y con validación de lista negra en vez de blanca
     (`EXTENSIONES_PELIGROSAS_FORMATO_REAL`, solo UX — el backend es la defensa real).
     `RealesForm.tsx` lo coloca EN LA MISMA fila que `EvidenciasTransmitido` (grid de 2
     columnas), tal como se pidió.
- **Consecuencia:** ninguna negativa. Es el único punto de subida de archivos del sistema
  sin validación de contenido POSITIVA (no hay firma que revisar para "cualquier
  formato") — la defensa es la lista negra + el chequeo de "MZ", no una lista blanca con
  magic bytes como el resto del módulo. Documentado explícitamente en el código para que
  no se use como plantilla de un futuro campo que sí debería ser lista blanca.
- **Verificado:** `ruff check` limpio. Backend: nuevo `test_f1_12_formato_horarios_reales.py`
  (8 pruebas: acepta PDF/Excel/TXT, rechaza `.exe` por extensión, rechaza un ejecutable
  renombrado a `.pdf` por la firma MZ, borrar uno no afecta a los demás, 404 cruzado
  entre OEs, HTTP subir/listar/descargar/borrar, RBAC Nóminas sin acceso, HTTP `.exe` →
  400). Migración verificada con `test_migraciones_sqlite.py` (fresh + round-trip). Suite
  completa del backend en verde. Frontend: `tsc --noEmit`/`eslint` limpios;
  `RealesForm.test.tsx` con prueba nueva (sube un `.xlsx` y aparece en su propia lista).
  Suite `vitest` completa: mismo baseline preexistente de 12 fallas (auth, no
  relacionado) — cero regresiones nuevas.

### ADR-124 — Ícono "Abrir correo": descarga un `.eml` para enviarlo desde el cliente de escritorio del usuario (Outlook)

- **Estado:** aceptada · **Fecha:** 2026-09-26 (F1, petición directa del usuario).
- **Contexto:** el usuario probó el `.eml` que ya generaba ADR-122 (guardado en
  `_storage_local/correos_simulados/`) abriéndolo manualmente con Outlook. Al hacer
  doble clic, Outlook lo abre en modo LECTURA (como cualquier correo recibido) — nunca
  directo en modo borrador; es un límite fijo de cómo Windows/Outlook asocian el tipo de
  archivo `.eml`, no algo que el contenido del archivo pueda cambiar. Desde esa vista de
  lectura, "Reenviar" SÍ abre un borrador NUEVO editable (con "RV:" en el asunto y el
  mensaje original citado abajo), con "Para"/adjuntos ya resueltos y el campo "De"
  tomado de la cuenta propia del usuario en Outlook, no del `.eml` — un paso extra
  inevitable (aclarado de nuevo en 2026-09-28: el usuario volvió a preguntar por qué no
  abría directo en modo borrador; la respuesta sigue siendo la misma). Pidió exponer
  esto en la pantalla: un ícono de sobre junto a
  "Imprimir", tooltip "Abrir correo", que descargue ese `.eml` directo (sin tener que ir a
  buscarlo a la carpeta) para abrirlo con doble clic. Se confirmó con el usuario que el
  botón verde "Enviar por correo" (envío automático SES/local, ADR-120) se queda tal cual
  — este ícono es una vía ADICIONAL, no lo reemplaza.
- **Decisión:**
  1. `envio_correo_pdf.py`: se extrajo `_armar_paquete_orden_transmision()` (resuelve
     destinatarios + genera PDF Programados + junta Material a Transmitir + arma
     asunto/cuerpo) de adentro de `enviar_correo_orden_transmision()` — ahora compartida
     por esa función y la nueva `generar_eml_orden_transmision()`, que arma el mismo
     paquete con `construir_mime()` (ADR-122) pero NO llama a `correo.enviar()` — regresa
     los bytes del `.eml` crudo. Se registra en la MISMA bitácora
     (`LogEnvioCorreoOrdenEstacion`, `tipo_pdf="orden_transmision"`) siempre con
     `exitoso=True` (armar el archivo no puede "fallar" como sí puede fallar SES); 400
     si el afiliado no tiene ningún contacto activo con correo (mismo criterio que el
     envío automático — no se prepara un correo "sin destinatarios").
  2. Endpoint nuevo `POST /ordenes/estaciones/{id}/correo-orden-transmision/eml` — regresa
     el archivo con `Content-Type: message/rfc822` y
     `Content-Disposition: attachment; filename="orden_transmision_<folio>.eml"`.
  3. Frontend: en `FilaPdf` (`OrdenEstacionDetailPanel.tsx`), botón nuevo 📧 junto a
     "🖨️ Imprimir" (tooltip "Abrir correo", deshabilitado con el mismo criterio que
     "Enviar por correo" si el afiliado no tiene contactos activos) — descarga el
     `.eml` (`descargarEmlOrdenTransmisionApi`, mismo patrón `blob` + `<a download>` que
     el resto de las descargas del módulo). El doble clic para abrirlo con Outlook (o el
     cliente de correo que el usuario tenga configurado por default) ocurre en el
     sistema operativo del usuario, fuera del control de la aplicación.
- **Consecuencia:** ninguna negativa — es aditivo, no cambia `enviar_correo_orden_transmision`
  ni el botón verde existente. Que Outlook muestre "RV:" y cite el mensaje original (en
  vez de abrir un correo "limpio") es comportamiento propio de Outlook al abrir un
  `.eml` ajeno, no algo que este sistema controle o pueda cambiar.
- **Verificado:** `ruff check` limpio. Backend: 4 pruebas nuevas (`.eml` válido con
  destinatarios/adjuntos correctos, registra bitácora `exitoso=True`, 400 sin contactos
  activos, HTTP descarga con `Content-Type`/`Content-Disposition` correctos). Suite
  completa del backend en verde (incluye las pruebas ya existentes de
  `enviar_correo_orden_transmision`, sin cambios de comportamiento tras el refactor).
  Frontend: `tsc --noEmit`/`eslint` limpios; `OrdenEstacionDetailPanel.test.tsx` (10/10) y
  el módulo `ordenes` completo (182/182) sin regresiones.

### ADR-125 — Fixes de compatibilidad del `.eml` de ADR-124 (CRLF; destinatarios en el cuerpo, revertido)

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, hallazgos del usuario probando
  ADR-124 con Outlook de escritorio real).
- **Contexto:** al probar el ícono 📧 de ADR-124 con Outlook de escritorio (no solo Web),
  aparecieron 2 problemas reales que no se habían visto probando solo con Outlook Web:
  1. Al abrir el `.eml`, Outlook mostraba "(Sin asunto)" y "Es posible que este mensaje
     se haya movido o eliminado" — Outlook no lograba parsearlo en absoluto.
  2. Una vez resuelto lo anterior, "Reenviar" SÍ conserva los adjuntos pero (como
     cualquier cliente de correo, por diseño) nunca precarga "Para" — mientras que
     "Responder a todos" SÍ precarga "Para" pero NO conserva los adjuntos, y Outlook
     además falla ("No se pudieron adjuntar los siguientes archivos...") al intentar
     adjuntar el mensaje original como si fuera un archivo aparte.
- **Decisión:**
  1. **Causa del problema 1:** `Message.as_bytes()` sin política usa separador de línea
     `"\n"` (LF) — inválido contra RFC 5322, que exige `"\r\n"` (CRLF). Outlook de
     escritorio es estricto con esto (Outlook Web resultó más tolerante, por eso no se
     vio ahí). Fix: `generar_eml_orden_transmision()` ahora serializa con
     `mensaje.as_bytes(policy=email.policy.SMTP)` — la política diseñada para generar
     mensajes válidos para transmisión real, con CRLF.
  2. **Mitigación del problema 2 (probada y luego revertida a petición del usuario):**
     el problema en sí NO tiene solución completa — es un trade-off real de Outlook
     (Reenviar vs. Responder a todos, ninguno da destinatarios + adjuntos a la vez sobre
     un `.eml` que no viene de un buzón real). Se probó anteponer al cuerpo del `.eml`
     una línea "Destinatarios sugeridos (cópialos a "Para" después de Reenviar):
     correo1; correo2" para copiar/pegar — el usuario pidió QUITARLA (queda igual que el
     cuerpo del envío automático). La vía recomendada sigue siendo **"Reenviar"**
     (conserva adjuntos), no "Responder a todos" — documentada solo en el tooltip.
  3. Tooltip del ícono 📧 actualizado de "Abrir correo" a **"Usa Reenviar para enviar el
     correo"** (petición del usuario) — instrucción visible en vez de solo el nombre de
     la acción. Este SÍ se conserva (a diferencia del punto 2).
- **Consecuencia:** ninguna negativa. El botón verde "Enviar por correo" (SES/local,
  ADR-120) no se ve afectado por nada de esto — sigue mandando directo, sin pasar por
  Outlook ni por este trade-off.
- **Verificado:** `ruff check` limpio. Backend: prueba de `generar_eml_orden_transmision`
  actualizada (confirma que el cuerpo YA NO trae la línea de destinatarios, tras el
  revert); verificado a mano con bytes crudos (`xxd`) que el archivo generado usa
  `\r\n`, y que Outlook de escritorio real ya abre el mensaje original correctamente
  (asunto, destinatarios, adjuntos) tras el fix de CRLF. Suite completa del backend en
  verde. Frontend: `tsc --noEmit`/`eslint` limpios.

### ADR-126 — Cada botón de PDF manda SU PROPIO PDF (corrige el "paquete fijo" de ADR-120)

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, bug reportado por el usuario
  probando los 3 botones de PDF de la Orden de Transmisión).
- **Contexto:** ADR-120 diseñó el envío "bundle" (botón verde "Enviar por correo" y el
  ícono 📧 "Abrir correo" de ADR-124) como un paquete FIJO: sin importar cuál de los 3
  PDFs (#1 Servicio, #2 Programados, #3 Reales) disparó el diálogo, SIEMPRE adjuntaba
  el PDF de Programados. El usuario probó los 3 botones y detectó el bug: "Estas
  adjuntando en todos el mismo pdf de servicio [sic] y eso esta mal" — cada botón debe
  mandar el PDF que le corresponde (+ Material a Transmitir, si la OE tiene), igual que
  ya hacía el envío individual con destinatario manual (`enviar_pdf_orden_estacion_por_correo`,
  ADR-105).
- **Decisión:**
  1. `_armar_paquete_orden_transmision()` recibe ahora `tipo: TipoPdfOrdenEstacion` y usa
     el mismo diccionario `_GENERADORES` (servicio/programados/reales → generador,
     nombre de archivo, etiqueta) que ya usaba el envío individual — mismo gateo por
     sub-estado (p.ej. "reales" antes de 2.3 → 400).
  2. `enviar_correo_orden_transmision()` y `generar_eml_orden_transmision()` propagan
     `tipo`; los endpoints cambian de `POST /{item_id}/correo-orden-transmision(/eml)` a
     `POST /{item_id}/pdf/{tipo}/correo-orden-transmision(/eml)` (mismo patrón que
     `/pdf/{tipo}/enviar-correo`).
  3. `LogEnvioCorreoOrdenEstacion.tipo_pdf` ahora guarda el tipo REAL enviado
     (`servicio`/`programados`/`reales`) en vez del valor fijo `orden_transmision` —
     el valor `orden_transmision` del CHECK/enum se conserva solo para poder leer
     bitácora histórica generada bajo el diseño original de ADR-120, ya no se escribe.
  4. Frontend: `FilaPdf` (antes mostraba UNA línea "Orden de Transmisión enviada..." a
     nivel de OE) ahora filtra el historial por su propio `tipo` y muestra su propia
     línea "Enviado a … el …" — vuelve al patrón por-fila de ADR-105/antes de ADR-120,
     porque ahora cada fila sí manda algo distinto de las otras.
  5. El nombre del `.eml` descargado incluye el tipo
     (`orden_transmision_<tipo>_<folio>.eml`) para no pisar descargas de los 3 botones
     en la carpeta de Descargas del usuario.
- **Consecuencia:** ninguna negativa. Cambio de URL de los 2 endpoints del bundle
  (`/pdf/{tipo}/correo-orden-transmision[/eml]`) — sin consumidores externos más allá
  del propio frontend de este repo, ya actualizado en el mismo cambio.
- **Verificado:** backend — nueva prueba `test_cada_tipo_adjunta_su_propio_pdf` (servicio
  vs. programados adjuntan PDFs distintos) + pruebas existentes actualizadas a la nueva
  firma/URLs; suite completa del backend en verde (`pytest app/tests`). Frontend:
  `tsc --noEmit` limpio; suite de `vitest` del módulo `ordenes` en verde (182/182).

### ADR-127 — Un registro por spot en `periodo_transmision` (corrige overrides que se pisaban entre spots del mismo día)

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, petición del usuario tras ver que el
  generador por calendario solo permitía UN horario por fecha).
- **Contexto:** el usuario pidió que "Spots por día" en el generador por calendario ya no
  agregue una sola fila con `spots_diarios = N`, sino que genere **un registro por
  spot** (N filas para esa fecha, cada una con su propio horario editable, y que se
  puedan quitar/agregar sueltos) — así el usuario puede darle una hora distinta a cada
  spot del día, no un solo horario para todos.
  El modelo YA permitía esto sin migración: `uq_orden_estacion_dia_oe_fecha_hora` es
  `(orden_estacion_id, fecha_transmision, hora_inicio)`, no solo `(orden_estacion_id,
  fecha_transmision)` — el comentario original de la tabla ya decía "el prototipo de
  frontend sí permite legítimamente dos franjas horarias distintas el mismo día". El
  bug real, agazapado desde antes de esta sesión y solo visible ahora que existen 2+
  filas con la misma fecha: dos capas de "solo las EXCEPCIONES" (Programados→Reales)
  matcheaban por **fecha**, no por fila —backend (`avanzar_programados`/
  `avanzar_reales`: `overrides = {fecha: valor}`) y frontend (`selectors.ts`,
  `RealesForm.tsx`) — con 2 spots de la misma fecha, el segundo override pisaba al
  primero y ambas filas terminaban con el MISMO valor.
- **Decisión:**
  1. **Backend:** `OrdenEstacionDiaProgramadoIn`/`OrdenEstacionDiaRealIn` cambian su
     llave de `fecha_transmision` a `orden_estacion_dia_id`; `avanzar_programados`/
     `avanzar_reales` arman y consultan el dict de overrides por ese id. Sin migración
     (la tabla ya tenía la columna y el constraint correctos).
  2. **Frontend — lectura:** `fromApi.ts` agrega `orden_estacion_dia_id` a cada fila de
     `horarios_programados`/`horarios_reales` (ya se calculaba correctamente por id
     internamente, solo faltaba propagarlo al objeto de salida). `selectors.ts`
     (`programadoEfectivo`, `totalRealDeOE`, `diaVerificacion`) matchean por ese id.
  3. **Frontend — escritura:** el diccionario de ediciones de `RealesForm.tsx` se
     re-indexa por `orden_estacion_dia_id` (garantizado real: solo se abre sobre una OE
     ya guardada); `toApi.ts` (`realesToApi`) manda `orden_estacion_dia_id` en vez de
     `fecha_transmision`.
  4. **Generador por calendario:** "Spots por día" = N ya no genera 1 fila con
     `spots_diarios = N` — genera N filas con `spots_diarios = 1`. Para no chocar con
     `uq_orden_estacion_dia_oe_fecha_hora` desde el primer guardado, cada fila nace con
     un horario distinto (+1 minuto por fila, a partir del capturado); el usuario
     reacomoda cada una a su hora real después en la tabla (`PeriodoTransmisionGrid.tsx`,
     que ya soportaba fechas duplicadas sin cambio — nunca validó unicidad por fecha).
  5. Quitar/agregar spots sueltos de una fecha ya funcionaba (sin cambio): la grid no
     bloquea filas con fecha repetida y el botón "+ Agregar día" acepta cualquier fecha.
- **Consecuencia:** ninguna negativa. Sin cambios de esquema/migración. El valor
  `orden_transmision`-style de compatibilidad no aplica aquí (es un fix de matching, no
  de un enum).
- **Verificado:** backend — nueva prueba
  `test_avanzar_reales_con_2_spots_misma_fecha_no_se_pisan` (2 `OrdenEstacionDia` de la
  misma fecha, cada una con su propio verificado, sin pisarse) + pruebas existentes de
  Programados/Reales migradas a `orden_estacion_dia_id`; suite completa en verde
  (`pytest app/tests`). Frontend — nueva prueba en `CalendarioPeriodoTransmision.test.tsx`
  (3 spots → 3 filas, `spots_diarios=1` c/u, horarios `07:00/07:01/07:02`); fixture
  `makeRow()` ahora genera un `orden_estacion_dia_id` único por default (ajustada 1
  prueba que dependía de su ausencia); `tsc --noEmit` limpio; suite `vitest` del módulo
  `ordenes` en verde (183/183).

### ADR-128 — "Sustitución de Material": ya no repite el default en la lista

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, bug reportado por el usuario con
  captura de pantalla).
- **Contexto:** con un solo audio subido, el combo de "Sustitución de Material"
  (`PeriodoTransmisionGrid.tsx`) mostraba la opción "Default (X.mp3)" **y además** una
  segunda opción "X.mp3" idéntica — el mismo archivo listado dos veces. Causa: la opción
  "Default" ya muestra `audios[0].nombre_archivo` entre paréntesis, pero el `<select>`
  después mapeaba TODO `audios` (incluyendo `audios[0]` de nuevo) como opciones sueltas.
- **Decisión:** el mapeo de opciones usa `audios.slice(1)` — `audios[0]` (el default)
  solo aparece una vez, en la opción "Default (…)"; el resto de los audios (si hay más
  de uno) aparece como antes.
- **Consecuencia:** ninguna negativa. Con 2+ audios el combo se ve exactamente igual que
  antes (solo se quita el duplicado del primero).
- **Verificado:** nueva prueba
  `"ADR-128 (corrige un bug real): con UN solo audio subido, el combo no repite..."` en
  `PeriodoTransmisionGrid.render.test.tsx` (con 1 audio, el combo tiene exactamente 1
  `<option>`); `tsc --noEmit` limpio; suite `vitest` del módulo `ordenes` en verde
  (184/184).

### ADR-129 — Ícono de "Sustitución de Material": de emoji (🔄) a PrimeIcons (`pi-sync`)

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, petición del usuario con captura de
  pantalla del ícono).
- **Contexto:** el botón de "Sustitución de Material" usaba el emoji 🔄 — el usuario
  pidió cambiarlo y ofreció bajar un ícono de internet y pasármelo como archivo. El
  proyecto ya trae **PrimeIcons** como dependencia (viene con PrimeReact, importado
  globalmente en `main.tsx`) y TODO el resto de la app ya lo usa (`<i className="pi
  pi-plus" />`, etc.) — este botón era el único de `PeriodoTransmisionGrid.tsx` con un
  emoji en vez de un ícono del set del sistema.
- **Decisión:** en vez de un archivo descargado, se usa `<i className="pi pi-sync" />`
  (catálogo completo navegable en primereact.org/icons). Cambia también su estilo de
  `ICON_BTN_STYLE_EMOJI` (fontSize 14, pensado para compensar que un emoji A COLOR se
  dibuja más grande) a `ICON_BTN_STYLE_X` (fontSize 20) — un ícono de PrimeIcons es un
  glifo monocromo como la ✕, no un emoji a color, así que le aplica el mismo tamaño que
  ya usaba "Quitar día". Los otros 2 íconos de la fila (✕ Quitar, 🚫 Cancelar) NO se
  tocaron — fuera del alcance de esta petición.
- **Consecuencia:** ninguna negativa. Cero archivos nuevos, cero dependencias nuevas.
- **Verificado:** `tsc --noEmit` limpio; suite `vitest` del módulo `ordenes` en verde
  (184/184, ninguna prueba dependía del glifo 🔄 en sí — ya usaban
  `getByRole("button", { name: "Sustitución de Material" })`, por `aria-label`).

### ADR-130 — Cancelar UN spot ya no borra a los demás spots de la misma fecha

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, bug reportado por el usuario: "ya no
  están apareciendo elimino todas cuando cancele").
- **Contexto:** con ADR-127 (varios spots por fecha), el usuario canceló UN spot puntual
  ("Cancelar transmisión") de una fecha con 4 spots y, al guardar la edición de la OE,
  los otros 3 spots de esa misma fecha desaparecieron. Causa: `OrdenEstacionService.update()`
  preserva los días cancelados (no se pueden borrar/recrear, tienen una `Verificacion`
  enganchada) filtrando `dias_nuevos` (el payload que el frontend reenvía completo al
  guardar) contra un set `fechas_canceladas` — pero ese set solo guardaba la **fecha**,
  no la fila exacta. Con 2+ spots de la misma fecha, cancelar UNO metía esa fecha al set
  y el filtro descartaba TODAS las entradas de esa fecha del payload — incluidos los
  spots activos, que la línea de abajo (`DELETE ... WHERE cancelada = False`, correcta,
  por fila) sí había borrado. Resultado: se borraban y nunca se recreaban.
- **Decisión:** la llave pasa de `fecha_transmision` sola a la tupla `(fecha_transmision,
  hora_inicio)` — la misma llave real de cada fila (`uq_orden_estacion_dia_oe_fecha_hora`).
  Cancelar un spot puntual ya solo excluye ESA fila del filtro; los demás spots de la
  misma fecha se reinsertan normal en el `for dia in dias_nuevos` de abajo.
- **Consecuencia:** ninguna negativa. Sin cambios de esquema/migración — mismo patrón de
  fix que ADR-127 (matching por fila real, no por fecha), en un punto distinto del código
  que ese ADR no había tocado.
- **Verificado:** nueva prueba
  `test_update_con_2_spots_misma_fecha_cancelar_uno_no_borra_los_demas` (2 spots de la
  misma fecha, cancela uno, guarda reenviando ambos — el spot vivo sobrevive con sus
  spots intactos); suite completa del backend en verde (`pytest app/tests`).

### ADR-131 — PDF "Orden de servicio" ya no truena con muchos días (tabla de días fuera del marco)

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, bug reportado por el usuario: el PDF
  #1 dejó de generarse — "Network Error" en el botón "Enviar por correo").
- **Contexto:** con ADR-127 (un registro por spot), una OE puede terminar con muchas más
  filas de `OrdenEstacionDia` que antes (antes: 1 fila por día; ahora: 1 fila por spot).
  `generar_pdf_servicio()` metía la tabla de días (`tabla_dias`) DENTRO de la celda de
  otra tabla (`marco`, el recuadro con borde) junto con el resto del contenido. reportlab
  NO puede partir entre páginas el contenido de la celda de una tabla — si no cabe
  completo en lo que queda de una página, truena con `LayoutError` ("too large ... in
  frame") en vez de continuar en la siguiente. Antes de ADR-127 esto nunca se disparaba
  porque `tabla_dias` nunca creció lo suficiente.
- **Decisión:** `tabla_dias` (+ el resto del contenido: horario, observaciones, leyenda de
  facturación, pie) sale de la celda de `marco` y se agrega como flowables de nivel
  superior — mismo patrón que ya usan `generar_pdf_programados`/`generar_pdf_reales`
  (que nunca tuvieron este bug porque sus tablas de días SIEMPRE vivieron a nivel
  superior). El recuadro con borde (`marco`) ahora envuelve SOLO el encabezado
  (`tabla_estacion_plaza` + `tabla_campos`) — tamaño fijo, nunca crece con el número de
  días. Consecuencia visual: en una orden con muchos días, la tabla de días y el pie ya
  no aparecen dentro del recuadro — antes tampoco había forma de que se vieran bien
  (el PDF ni se generaba).
- **Consecuencia:** ninguna negativa de fondo — cambio de layout, no de datos. Reportes
  con pocos días (el caso típico) se ven prácticamente igual.
- **Verificado:** nueva prueba `test_pdf_servicio_no_truena_con_muchos_dias` (80 filas de
  días — el escenario real que rompía antes del fix); suite completa del backend en
  verde (`pytest app/tests`); confirmado a mano contra la OE real del reporte del usuario
  (antes 500/`LayoutError`, después 200 con PDF válido).

### ADR-132 — Calendario de generación: solo navega entre el mes de inicio y el mes de fin de la campaña

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, petición del usuario).
- **Contexto:** `CalendarioPeriodoTransmision.tsx` ya deshabilitaba los DÍAS fuera del
  rango de campaña, pero los MESES seguían siendo navegables sin límite (con las
  flechas ‹ › se podía hojear los 12 meses del año, aunque casi todos los días
  aparecieran deshabilitados). El usuario pidió que solo se pueda navegar entre el mes
  de inicio y el mes de fin de la campaña (p.ej. campaña del 20/sep al 15/oct → solo
  septiembre y octubre navegables).
- **Decisión:** `DayPicker` (react-day-picker v10) ya trae justo esto:
  `startMonth`/`endMonth` limitan la navegación, `defaultMonth` fija el mes inicial —
  se fijan los 3 a partir de `rangoCampania.inicio`/`.fin`. Si la campaña cae dentro de
  un solo mes, `startMonth === endMonth` y las flechas quedan sin efecto (no hay a
  dónde navegar).
- **Consecuencia:** ninguna negativa. Cambio de props de una librería ya instalada, sin
  tocar la lógica de generación.
- **Verificado:** 2 pruebas nuevas en `CalendarioPeriodoTransmision.test.tsx` (arranca en
  el mes de inicio, no en "hoy"; no deja navegar antes del inicio ni después del fin);
  `tsc --noEmit` limpio; suite `vitest` del módulo `ordenes` en verde (186/186).

### ADR-133 — "Sustitución de Material" también al agregar días en la EDICIÓN (y deja de perderse al guardar)

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, bug reportado por el usuario: al usar
  "+ Agregar día" en la edición de una OE, la fila nueva no ofrecía "Sustitución de
  Material").
- **Contexto:** ADR-111 había habilitado la sustitución de material para filas SIN
  `orden_estacion_dia_id` real (recién generadas, antes de guardar) **solo en el ALTA**
  (`permiteAsignacionLocal={!isEdit}`) — en la EDICIÓN, una fila agregada con
  "+ Agregar día" no tiene id todavía, así que el botón no aparecía. Al investigar se
  encontró un bug más profundo y más grave, no reportado por el usuario pero real: el
  esquema de entrada de `update()` (`OrdenEstacionDiaCreate`, el mismo que usa `dias` al
  editar) nunca llevaba `orden_estacion_audio_id`, y `update()` reemplaza TODOS los días
  no cancelados (borra + recrea) en cada "Guardar" — es decir, **cualquier** sustitución
  de material ya hecha vía el endpoint dedicado (`PUT .../dias/{id}/audio`) se perdía en
  silencio la siguiente vez que alguien guardaba la orden completa, sin importar si esa
  fila era nueva o ya existía.
- **Decisión:**
  1. `OrdenEstacionDiaCreate` gana `orden_estacion_audio_id: uuid.UUID | None` — distinto
     de `audio_staging_ref` (ese es solo para el ALTA, cuando los audios ni siquiera
     tienen id real todavía); este es para `update()`, referenciando un
     `OrdenEstacionAudio` YA real de esta misma OE. `create()` lo ignora (sigue
     resolviendo el audio por `audio_staging_ref` únicamente) — sin riesgo de choque.
  2. `update()` valida (`_get_audio_or_404`, mismo candado que `asignar_audio_dia`, 404
     si el audio es de otra OE) y persiste `orden_estacion_audio_id` en cada fila
     recreada — tanto las que ya existían como las nuevas agregadas en la misma edición.
  3. Frontend: `ordenEstacionUpdateToApi` ahora manda `orden_estacion_audio_id` de cada
     fila; `permiteAsignacionLocal` en `OrdenEstacionGrid` (vía `OrdenEstacionForm.tsx`)
     deja de depender de `isEdit` — siempre `true` (no afecta filas con id real, que ya
     mostraban el botón de todos modos vía `onAsignarAudio`).
- **Consecuencia:** ninguna negativa. Sin migración — la columna `orden_estacion_audio_id`
  de `OrdenEstacionDia` ya existía.
- **Verificado:** 3 pruebas nuevas en `test_f1_07_material_a_transmitir.py`
  (`test_update_con_dias_preserva_sustitucion_de_material_existente`,
  `test_update_agrega_dia_nuevo_con_sustitucion_de_material`,
  `test_update_con_orden_estacion_audio_id_de_otra_oe_404`); suite completa del backend
  en verde (`pytest app/tests`); `tsc --noEmit` limpio; suite `vitest` del módulo
  `ordenes` en verde (186/186).

### ADR-134 — "+ Agregar día" ya no puede chocar con el unique constraint de (fecha, hora_inicio)

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, bug reportado por el usuario: guardar
  tronaba con "Network Error" al agregar una fila con "+ Agregar día").
- **Contexto:** `agregarFila()` (`PeriodoTransmisionGrid.tsx`) calcula la fecha de la
  nueva fila como "+1 día" de la última fila, con tope en `rangoCampania.fin` — si la
  última fila ya estaba en el ÚLTIMO día de la campaña, el tope deja la fecha IGUAL a la
  de la última fila. El horario de la nueva fila copia el de la última fila SIN
  cambios. Con ADR-127 (2+ spots pueden compartir fecha, algo ya común), esta
  combinación produce una fila con la MISMA `(fecha, hora_inicio)` que otra ya
  existente — el guardado tronaba con `IntegrityError: UNIQUE constraint failed` en
  `uq_orden_estacion_dia_oe_fecha_hora` (500 del lado del backend, "Network Error" en
  el navegador).
- **Decisión:** antes de agregar la fila, si la fecha calculada ya tiene una fila con el
  mismo horario, se corre el horario +1 minuto (repitiendo hasta encontrar uno libre
  para esa fecha) — mismo criterio ya usado por el generador de calendario
  (`CalendarioPeriodoTransmision.tsx`, ADR-127). Sin colisión, el comportamiento es
  idéntico al de siempre (mismo horario que la última fila).
- **Consecuencia:** ninguna negativa. El intento fallido no dejó datos corruptos (la
  transacción de `update()` se revierte completa ante el `IntegrityError`, comportamiento
  normal de una transacción SQL).
- **Verificado:** 2 pruebas nuevas en `PeriodoTransmisionGrid.render.test.tsx`
  (reproduce el choque exacto del reporte del usuario — tope de fin de campaña — y
  confirma que corre el horario; caso normal sin choque, sin cambios de comportamiento);
  `tsc --noEmit` limpio; suite `vitest` del módulo `ordenes` en verde (188/188).

### ADR-135 — "Enviado a..." es una confirmación transitoria (10s), y el historial de PDFs ya no aplasta el resto del panel

- **Estado:** aceptada · **Fecha:** 2026-09-27 (F1, petición del usuario).
- **Contexto:** dos molestias en `OrdenEstacionDetailPanel.tsx`: (1) el mensaje "Enviado
  a X el Y" de cada `FilaPdf` quedaba fijo para siempre (viene del historial persistido,
  `envios`), sin ninguna forma de quitarlo de la vista; (2) el panel de detalle es un
  flex column de 3 franjas — `.dh` (encabezado, fijo), `.db` (cuerpo con scroll propio,
  `flex:1`) y `.df` (fila de acciones al fondo, `flex-shrink:0`, clase COMPARTIDA por
  ~50 pantallas del sistema). Como `.df` nunca se encoge, entre más PDFs con su
  "Enviado a..." se acumulaban, más alto crecía `.df` — y como `.db` es `flex:1`, le
  quitaba espacio a `.db` (la sección remarcada por el usuario en rojo: OC heredada,
  estación/plaza, periodo, económico...), que terminaba apachurrada en una cajita con
  scroll diminuto.
- **Decisión:**
  1. `FilaPdf` guarda `mostrarUltimoEnvio` (estado local, no toca `envios`) — un
     `useEffect` lo pone en `true` y arranca un `setTimeout` de 10s que lo pone en
     `false`, reiniciado cada vez que cambia `ultimoEnvio.id` (un envío nuevo lo vuelve a
     mostrar). El historial (`envios`) sigue intacto — es solo la VISTA la que se oculta.
  2. En vez de tocar la clase compartida `.df` (usada por ~50 pantallas como fila de
     botones al fondo, NUNCA debe encogerse ahí), se le pone `maxHeight`/`overflowY:
     "auto"` al contenedor INTERNO de los 3 `FilaPdf` (dentro de `.df`, sin afectar los
     botones "Capturar reales"/"Ver verificación" que quedan fuera del scroll) — esto
     acota la altura NATURAL de `.df`, y `.db` recupera todo el espacio que le
     corresponde como `flex:1`.
- **Consecuencia:** ninguna negativa. Cambio 100% de UI, sin tocar la clase compartida
  `.df` ni ningún dato persistido.
- **Verificado:** nueva prueba con fake timers en `OrdenEstacionDetailPanel.test.tsx`
  ("Enviado a..." aparece al cargar el historial, desaparece exactamente a los 10s);
  `tsc --noEmit` limpio; suite `vitest` del módulo `ordenes` en verde (189/189).

### ADR-136 — Combo "Estación" de la Orden de Transmisión: "Estación-Siglas-Frecuencia"

- **Estado:** aceptada · **Fecha:** 2026-09-28 (F1, petición del usuario).
- **Contexto:** el `<select>` de "Estación" en "Datos de la Orden de Transmisión"
  (`OrdenEstacionForm.tsx`) mostraba `"{nombre_estacion} ({frecuencia})"` — sin las
  siglas, que el catálogo de Estaciones sí captura (columna "SIGLAS" de esa pantalla).
- **Decisión:** el combo ahora muestra `"{nombre_estacion}-{siglas}-{frecuencia}"`
  (`"—"` si la estación no tiene siglas capturadas). `EstacionRef` (la proyección
  ligera que usa el módulo `ordenes`, en `state/catalogosCache.ts`) gana el campo
  `siglas?: string | null` — opcional, mismo criterio que `activo?` (no obligar a los
  fixtures de prueba a declararlo); `catalogosApi.ts` lo mapea desde el catálogo real
  de Estaciones.
- **Consecuencia:** ninguna negativa. Sin cambios de esquema — el campo ya existía en
  el catálogo de Estaciones, solo faltaba propagarlo a esta proyección.
- **Verificado:** prueba existente actualizada al nuevo formato
  (`OrdenEstacionForm.test.tsx`); `tsc --noEmit` limpio; suite `vitest` del módulo
  `ordenes` en verde (189/189).

### ADR-137 — El remitente del `.eml` sale del Usuario en sesión, no de un valor fijo en el código

- **Estado:** aceptada · **Fecha:** 2026-09-28 (F1, corrección pedida por el equipo en
  revisión de código sobre ADR-124/125).
- **Contexto:** `generar_eml_orden_transmision()` usaba una constante
  `_REMITENTE_EML_ORDEN_TRANSMISION = "uacosta@epicurus.com.mx"` como remitente del
  `.eml` — un placeholder pedido explícitamente por el usuario durante las pruebas de
  esta sesión (ya documentado en el código como `[[POR LLENAR]]`, pendiente de que el
  equipo confirmara el remitente definitivo). En revisión, el equipo pidió que se
  quitara: el remitente debe salir del **usuario con la sesión abierta**, no de un
  valor fijo para todos.
- **Decisión:** nuevo helper `resolver_usuario_email(db, username)` en
  `app/modules/usuarios/lookup.py` (mismo criterio que `resolver_usuario_id`, ya usado
  en el resto del módulo — 404 claro si el usuario no está sembrado, nunca se
  auto-crea). `generar_eml_orden_transmision()` lo llama con `usuario.username` (el
  usuario autenticado que pide el `.eml`) y arma el MIME con ese correo real.
- **Consecuencia:** ninguna negativa. En la práctica, Outlook/el cliente de escritorio
  siempre sustituye el "De" del borrador nuevo por la cuenta propia configurada en esa
  máquina, sin importar lo que traiga el archivo (confirmado ADR-124) — este cambio
  hace correcto el `.eml` crudo en sí, no cambia qué ve el destinatario final como
  remitente cuando lo abre Outlook.
- **Verificado:** prueba existente ampliada (`mensaje["From"] == "dev.admin@x.com"`,
  el email sembrado del usuario de la sesión) + nueva prueba
  `test_generar_eml_usuario_sin_registrar_404`; suite completa del backend en verde
  (`pytest app/tests`).

### ADR-138 — Tercer adaptador de correo: `CorreoSmtp` (SMTP real vía STARTTLS)

- **Estado:** aceptada · **Fecha:** 2026-09-28 (F1, el equipo pasó credenciales SMTP de
  SES para probar el botón "Enviar por correo").
- **Contexto:** el equipo compartió credenciales para probar el envío real — pero son
  credenciales **SMTP** de SES (`mail.smtp.user`/`mail.smtp.password`, host
  `email-smtp.us-west-2.amazonaws.com`, puerto 587, STARTTLS), no un access key/secret
  de IAM. `CorreoSES` (el adaptador ya implementado) habla la API de AWS vía `boto3` —
  un mecanismo de autenticación DISTINTO, incompatible con credenciales SMTP (aunque el
  usuario SMTP tenga formato `AKIA…`, es un valor derivado específico para SMTP, generado
  aparte en la consola de AWS). No se podían usar las credenciales tal cual con el
  adaptador existente.
- **Decisión:** tercer adaptador del mismo puerto (`CorreoPort`), `CorreoSmtp`
  (`app/integrations/correo/adapter_smtp.py`) — `smtplib.SMTP` + `starttls()` +
  `login()`/`sendmail()`/`quit()`, una conexión nueva por envío (transacción corta, no
  persistente). `CORREO_BACKEND=smtp` lo selecciona en `get_correo()`; requiere
  `SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD`/`SMTP_FROM_EMAIL` (falla con error de
  configuración claro si faltan, mismo criterio que `ses`). `SMTP_FROM_NAME` opcional.
  `.env` local (nunca versionado) configurado con `CORREO_BACKEND=smtp` y las
  credenciales reales para la prueba; `.env.example` documenta las 6 variables con
  placeholders `[[POR LLENAR]]`.
- **Nota de seguridad:** las credenciales llegaron pegadas en texto plano en una
  conversación — nunca se escribieron en ningún archivo versionado (solo en `.env`
  local, ya en `.gitignore`). Se avisó al usuario que, por buena práctica, convendría
  rotarlas después de las pruebas si es una cuenta compartida/productiva.
- **Consecuencia:** ninguna negativa. Tercera opción de un mismo puerto ya existente —
  sin cambios de arquitectura. `smtplib` es de la librería estándar, sin dependencia
  nueva.
- **Verificado:** 4 pruebas nuevas en `test_integraciones_correo.py` (`CorreoSmtp` hace
  login/STARTTLS/sendmail con el remitente y adjuntos correctos; un fallo de
  conexión/login se traduce a `CorreoError`; construcción sin host/credenciales falla
  claro) — todas con un cliente SMTP falso inyectado (`cliente_factory`), sin red ni
  credenciales reales. Suite completa del backend en verde (`pytest app/tests`).

### ADR-139 — El panel de detalle de OrdenEstacion se resetea al cambiar de selección en la lista

- **Estado:** aceptada · **Fecha:** 2026-09-28 (F1, bug reportado por el usuario al
  probar el envío real por SMTP: el error de una orden se veía también en las demás).
- **Contexto:** `<OrdenEstacionDetailPanel>` se renderizaba en `OrdenEstacionListPage.tsx`
  sin `key` — al seleccionar una OE distinta en la tabla, React reconciliaba la MISMA
  instancia del componente (mismo tipo, misma posición en el árbol) en vez de montar una
  nueva, y solo actualizaba las props (`oe`, `oc`, etc.). El estado LOCAL de UI de sus
  hijos — como el `error` de "Enviar por correo" en `FilaPdf`, que nunca se resetea por
  ningún `useEffect` — sobrevivía de la OE anterior: el usuario veía "No se pudo enviar
  el correo" en órdenes que nunca había tocado.
- **Decisión:** `key={selected.id}` en `<OrdenEstacionDetailPanel>` — fuerza a React a
  desmontar/montar limpio todo el panel (y cada `FilaPdf` adentro) cada vez que cambia
  la OE seleccionada. Mismo patrón de React para "resetear estado local al cambiar de
  entidad en una vista lista+detalle" — no se tocó `OrdenClienteDetailPanel.tsx` (mismo
  hueco potencial, pero fuera del alcance de lo reportado).
- **Consecuencia:** ninguna negativa. Cambio de una línea; los `useEffect` que ya
  refrescaban por `[oe.id]` (audios, envíos, contactos) siguen funcionando igual, ahora
  simplemente arrancan de cero en vez de re-ejecutarse sobre una instancia reciclada.
- **Verificado:** nueva prueba en `OrdenEstacionListPage.test.tsx` (abre el diálogo de
  PDF de una OE, selecciona otra, confirma que el diálogo YA NO aparece — sin el fix,
  seguía visible); `tsc --noEmit` limpio; suite `vitest` del módulo `ordenes` en verde
  (190/190).

### ADR-140 — Destinatarios del correo por tipo de PDF: Servicio/Reales → anunciante; Programados → afiliado

- **Estado:** aceptada · **Fecha:** 2026-09-29 (F1, petición del usuario).
- **Contexto:** los 3 botones de correo (PDF #1 Servicio, #2 Programados, #3 Reales)
  mandaban SIEMPRE a los `ContactoAfiliado` activos del afiliado dueño de la estación —
  sin importar el tipo. El usuario pidió separar por tipo: "Orden de servicio" y
  "Reales" son documentos que le interesan al ANUNCIANTE (quien contrató la pauta);
  "Programados" es un documento operativo entre OIR y la EMISORA/afiliado (quien
  transmite). El catálogo de Anunciantes ya tiene una tabla de contactos espejo de
  `ContactoAfiliado` (`ContactoAnunciante`, mismos campos — `email_contacto`, `activo`,
  CRUD completo), simplemente no se usaba en este flujo.
- **Decisión:**
  1. Backend: `_armar_paquete_orden_transmision()` bifurca por `tipo` —
     `PROGRAMADOS` sigue resolviendo `ContactoAfiliado` por `estacion.afiliado_id`
     (sin cambio); `SERVICIO`/`REALES` ahora resuelven `ContactoAnunciante` por
     `OrdenEstacion.anunciante_id` (ya existía como columna denormalizada, heredada de
     `OrdenCliente` al crear la OE — no hizo falta ningún join extra). Mensaje de error
     400 diferenciado ("El afiliado..."/"El anunciante...").
  2. Frontend: `puedeEnviarCorreo` (un solo booleano para los 3 botones) se separa en
     `puedeEnviarAfiliado`/`puedeEnviarAnunciante`, cada uno resuelto contra su propio
     catálogo (`contactoAfiliadoApi`/`contactoAnuncianteApi`) — cada `FilaPdf` recibe el
     que le corresponde según su `tipo`. `OrdenEstacion.anunciante_id` se agrega al tipo
     y a `fromApi.ts` (ya lo devolvía el backend, solo faltaba propagarlo al frontend —
     mismo patrón que `estacion_id`/`plaza_id`, ya denormalizados ahí).
- **Consecuencia:** ninguna negativa. Sin migración (la tabla y la columna ya existían).
- **Verificado:** backend — 4 pruebas nuevas (`test_servicio_y_reales_van_a_contactos_del_anunciante`
  parametrizada ×2, `test_programados_va_a_contactos_del_afiliado_no_del_anunciante`,
  `test_servicio_sin_contactos_del_anunciante_400`) + prueba existente ajustada; suite
  completa del backend en verde. Frontend — nueva prueba en
  `OrdenEstacionDetailPanel.test.tsx` (anunciante con contacto activo + afiliado sin
  ninguno → PDF #1 habilitado, PDF #2 deshabilitado con su propio mensaje); `tsc
  --noEmit` limpio; suite `vitest` del módulo `ordenes` en verde (191/191).

### ADR-141 — "Facturación directa"/"Afiliado factura" pasa de 2 checkboxes a un radio group

- **Estado:** aceptada · **Fecha:** 2026-09-29 (F1, petición del usuario).
- **Contexto:** `OrdenClienteForm.tsx` (sección "Facturación", alta de Orden de Servicio)
  mostraba `facturacion_directa_cliente`/`afiliado_factura_directo_al_cliente` como 2
  checkboxes INDEPENDIENTES — permitía los 4 estados (ninguno, uno, el otro, los dos),
  pero solo tiene sentido de negocio exactamente UNO a la vez.
- **Decisión:** un solo radio group (2 `<input type="radio" name="tipo_facturacion">`)
  — marcar uno pone el otro en `false` vía `setValue` (no hay `register` de RHF para
  radios excluyentes sobre 2 campos booleanos separados, así que se controla a mano con
  `checked`/`onChange`). Los 2 campos SIGUEN siendo columnas booleanas independientes
  del modelo (spec BD v2, sin cambio de esquema) — el radio es 100% de captura/UI.
  Default en el ALTA (sin `defaultValues`): "Facturación directa al cliente" = `true`;
  editar una orden existente conserva su valor real tal cual (incluido un `false`
  explícito heredado de antes de este cambio).
- **Consecuencia:** ninguna negativa. Sin migración, sin nueva validación de backend
  (el radio ya garantiza el invariante "exactamente uno" desde la UI).
- **Verificado:** nueva prueba en `OrdenClienteForm.test.tsx` (arranca con "Facturación
  directa" marcada por default; elegir la otra la desmarca y viceversa); `tsc --noEmit`
  limpio; suite `vitest` del módulo `ordenes` en verde (192/192).

### ADR-142 — Volver a "Sin vendedor secundario" ya limpia su % de comisión

- **Estado:** aceptada · **Fecha:** 2026-09-29 (F1, bug reportado por el usuario).
- **Contexto:** `onVendedorChange()` (`OrdenClienteForm.tsx`) solo auto-llenaba el % de
  comisión con el default del catálogo cuando SÍ encontraba un vendedor
  (`if (vendedor) setValue(pctCampo, ...)`) — al elegir "Sin vendedor secundario"
  (`id=""`), `findVendedor("")` no encuentra nada, ese `if` nunca corre, y el % que
  hubiera quedado (del catálogo o capturado a mano) del vendedor elegido por error se
  queda pegado — sin vendedor, ya no debería haber ningún % aplicándose.
- **Decisión:** cuando `findVendedor(id)` no encuentra nada (id vacío o inválido),
  `setValue(pctCampo, "")` — mismo criterio que ya usaba `onAgenciaChange` para "Sin
  agencia". Cuando SÍ hay vendedor, el comportamiento no cambia (respeta un % ya
  capturado a mano, solo auto-llena si estaba vacío).
- **Consecuencia:** ninguna negativa. Aplica igual a vendedor principal y secundario
  (aunque en la práctica el principal es obligatorio y no suele volver a "").
- **Verificado:** nueva prueba en `OrdenClienteForm.test.tsx` (elegir un vendedor
  secundario auto-llena su %; volver a "Sin vendedor secundario" lo deja vacío); `tsc
  --noEmit` limpio; suite `vitest` del módulo `ordenes` en verde (193/193).

### ADR-143 — "Reporte del afiliado" retirado del alta/edición de la Orden de Transmisión

- **Estado:** aceptada · **Fecha:** 2026-09-29 (F1, petición del usuario: "ya no se
  ocupará").
- **Contexto:** `OrdenEstacionForm.tsx` (alta/edición 2.1) tenía una sección "Reporte del
  afiliado" (campo `reporte_programados_ref`, ADR-121) — el usuario pidió quitarla.
  Ojo: existe una SEGUNDA sección con el MISMO nombre en "Capturar reales" (2.3,
  `RealesForm.tsx`, campo `reporte_reales_ref`) — **distinta**, y el usuario confirmó
  que el quite es SOLO de la de alta/edición; la de Reales sigue igual.
- **Decisión:** se quitó la sección de la pantalla (estado local, tarjeta del formulario,
  el `import` de `AdjuntoOrdenInput` que ya no se usa ahí) y se dejó de mandar el campo
  al guardar (`toApi.ts`, tanto alta como edición) — `OrdenEstacionInput.reporte_programados_ref`
  se quitó del tipo (ya no lo llena nadie). **Deliberadamente NO se tocó el backend**: ni
  la columna (`OrdenEstacion.reporte_programados_ref`), ni el schema, ni el endpoint —
  solo se quitó de la UI y de lo que el frontend manda. Motivo: es un cambio reversible
  y sin pérdida de datos; borrar la columna requeriría una migración y perdería
  cualquier archivo ya adjuntado en órdenes existentes, que el usuario no pidió. Antes
  del cambio, `toApi.ts` mandaba `reporte_programados_ref: input.reporte_programados_ref
  ?? null` INCONDICIONALMENTE en cada "Guardar" — si simplemente se hubiera dejado de
  setear el estado sin tocar `toApi.ts`, cada edición habría mandado `null` y borrado en
  silencio cualquier reporte ya adjuntado de antes; por eso también se quitó la línea de
  `toApi.ts`, no solo el campo del formulario.
- **Consecuencia:** ninguna negativa. El dato ya adjuntado en órdenes existentes
  (`OrdenEstacion.reporte_programados_ref` vía `fromApi.ts`) sigue disponible por API si
  algún día se necesita mostrarlo de solo lectura — simplemente ya no se puede
  cargar/editar desde esta pantalla.
- **Verificado:** `tsc --noEmit` limpio; suite `vitest` del módulo `ordenes` en verde
  (193/193, sin regresiones — 2 comentarios de prueba que mencionaban el campo por
  nombre se actualizaron para no describir algo que ya no existe en el DOM).

### ADR-144 — El `.eml` de "Abrir correo" SÍ puede abrir como borrador nuevo: `X-Unsent`

- **Estado:** aceptada · **Fecha:** 2026-09-29 (F1, petición directa del usuario: "que en
  lugar de ser el formato de correo recibido, sea el formato de un mensaje nuevo o un
  draft listo para enviar").
- **Contexto:** ADR-124 había concluido, tras probar el `.eml` con Outlook real, que
  abrirlo SIEMPRE en modo lectura (como un correo recibido) era "un límite fijo de cómo
  Windows/Outlook asocian el tipo de archivo `.eml`, no algo que el contenido del archivo
  pueda cambiar" — de ahí que ADR-125 documentó "usa Reenviar" como la única vía. Esa
  conclusión se hizo sin conocer `X-Unsent`: un encabezado no estándar (originado en
  Apple Mail, adoptado también por Outlook de escritorio) que, si está presente en el
  `.eml`, hace que el cliente lo abra DIRECTO en una ventana de mensaje nuevo editable
  (con botón "Enviar"), no en modo lectura.
- **Decisión:** `construir_mime()` (`app/integrations/correo/mime.py`) gana el parámetro
  `como_borrador: bool = False` — si es `True`, agrega `mensaje["X-Unsent"] = "1"`.
  `generar_eml_orden_transmision()` (el ÚNICO llamador que arma el `.eml` para que el
  usuario lo abra manualmente) pasa `como_borrador=True`. Los 3 adaptadores de envío real
  (`CorreoSes`, `CorreoSmtp`, `CorreoLocal` — este último guarda un `.eml` en disco solo
  para REVISAR el mensaje armado, ADR-122, no para que el usuario lo abra y lo mande)
  siguen llamando `construir_mime()` sin el parámetro (default `False`): un mensaje que
  de verdad se manda o ya se guardó como enviado no debe llevar "no enviado". Frontend:
  tooltip del ícono 📧 actualizado de "Usa Reenviar para enviar el correo" (ADR-125) a
  "Abre un borrador nuevo listo para enviar".
- **Consecuencia:** ninguna negativa — aditivo, no cambia el envío automático (SES/SMTP/
  Local) ni el `.eml` de revisión de `CorreoLocal`. Reemplaza la limitación documentada
  en ADR-124/125 (ya no aplica: el flujo "Reenviar" sigue funcionando si el usuario lo
  prefiere, pero ya no es necesario). Pendiente de que el usuario confirme con Outlook de
  escritorio real (igual que ADR-124/125, que solo se validaron así) — `X-Unsent` es un
  encabezado ampliamente soportado pero no parte del RFC 5322 en sí.
- **Verificado:** `ruff check`/`mypy` limpios. Backend: prueba existente de
  `generar_eml_orden_transmision` ampliada (`mensaje["X-Unsent"] == "1"`) + 2 pruebas
  nuevas de `construir_mime` (sin `como_borrador` no lo trae; con `como_borrador=True` sí
  lo trae). Suite completa de `test_integraciones_correo.py`/`test_f1_11_correo_orden_transmision.py`
  en verde. Frontend: `tsc --noEmit`/`eslint` limpios (mismo warning preexistente de
  `useEffect`, no relacionado).

### ADR-145 — Se retira "Enviar por correo" (envío real vía SES/SMTP/local); "Abrir correo" (`.eml`) queda como único flujo

- **Estado:** aceptada · **Fecha:** 2026-09-30 (F1, petición del usuario: "ya no vamos a
  implementar el botón de enviar por correo solo nos quedaremos con la funcionalidad del
  botón abrir correo... quita toda funcionalidad que hayas hecho para el botón enviar por
  correo y también quita el botón de la pantalla", con instrucción explícita de NO tocar
  "Abrir correo": "eso debe quedar como actualmente está porque está funcionando bien").
- **Contexto:** el sistema tenía DOS flujos de correo para los PDFs de OrdenEstacion: (1)
  "Enviar por correo" — envío real, vía el adaptador configurado en `CORREO_BACKEND`
  (`local`/`ses`/ADR-138 `smtp`) — y (2) "Abrir correo" (ADR-124/144) — genera un `.eml`
  para que el propio usuario lo abra y lo mande desde su cliente de escritorio. Al probar
  SES real (credenciales SMTP de ADR-138), el envío falló por estar la cuenta de AWS en
  modo *sandbox* (remitente no verificado) — verificarla requiere trabajo de IT fuera del
  alcance de este sistema. El usuario decidió no perseguir esa vía y quedarse solo con
  "Abrir correo", que ya funciona sin depender de la verificación de SES.
- **Decisión:** se retiró COMPLETO el flujo de envío real: backend —
  `enviar_pdf_orden_estacion_por_correo()`, `enviar_correo_orden_transmision()`,
  `EnvioCorreoIn` y sus 2 endpoints (`POST .../pdf/{tipo}/enviar-correo`,
  `POST .../pdf/{tipo}/correo-orden-transmision`) — y todo `app/integrations/correo/`
  salvo `mime.py` (que sigue usando `generar_eml_orden_transmision`) y el tipo `Adjunto`
  de `port.py` (se quitó el resto de ese archivo: el `CorreoPort` Protocol, ya sin
  ningún adaptador que lo implemente). Se borraron `adapter_local.py`, `adapter_ses.py`,
  `adapter_smtp.py` (ADR-138, recién creado) y `errors.py` (`CorreoError`). En
  `core/config.py`/`.env.example` se quitaron `CORREO_BACKEND`, `SES_FROM_EMAIL`,
  `SES_FROM_NAME` y los `SMTP_*` de ADR-138 — se conservan intactos `AWS_REGION`/
  `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` (compartidos con el almacenamiento S3 de
  adjuntos, ADR-027, que NO se toca). Frontend: se quitó el botón "✉️ Enviar por correo"
  y su handler (`FilaPdf` en `OrdenEstacionDetailPanel.tsx`), y las llamadas ya sin uso
  `enviarCorreoPdfOrdenEstacionApi`/`enviarCorreoOrdenTransmisionApi` de `escrituraApi.ts`.
  **"Abrir correo" NO se tocó en su comportamiento**: sigue gateado por los mismos
  catálogos de contactos activos (`ContactoAfiliado`/`ContactoAnunciante`, ADR-140) —
  internamente la prop se renombró de `puedeEnviarCorreo` a `hayContactos` (más preciso,
  ya no hay nada que "enviar") pero la lógica, el tooltip y el mensaje de error son
  idénticos a antes. La bitácora `LogEnvioCorreoOrdenEstacion` se conserva sin cambios de
  esquema (sigue siendo el registro de cada `.eml` armado).
- **Consecuencia:** el sistema ya no manda correo directamente — todo envío real lo hace
  el usuario desde su propio cliente de escritorio. Esto es aceptable porque ya era la
  ÚNICA vía confiable mientras SES siga en sandbox; si más adelante se verifica la cuenta
  y se quiere retomar el envío directo, habría que reconstruir el adaptador (este ADR no
  cierra la puerta, solo retira lo que no se estaba usando). ADR-144 sigue siendo el
  registro histórico correcto de por qué `.eml` abre como borrador editable, aunque ya no
  existan los adaptadores de envío real que mencionaba de pasada.
- **Verificado:** backend completo en verde (`test_f1_09_envio_correo_pdf.py` y
  `test_integraciones_correo.py` se borraron por completo — probaban solo lo que se
  retiró; `test_f1_11_correo_orden_transmision.py` se podó para cubrir ÚNICAMENTE
  `generar_eml_orden_transmision`, reescribiendo los casos de ADR-140/ADR-126 que antes
  usaban el envío real para que ejerzan la misma lógica compartida —
  `_armar_paquete_orden_transmision` — a través del `.eml`). Frontend: `tsc --noEmit`
  limpio, suite `vitest` del módulo `ordenes` en verde (193/193).

### ADR-146 — "Capturar Reales": Carga de Órdenes Reales Desde Layout + Formato Enviado al Cliente; se retira "Reporte del afiliado"

- **Estado:** aceptada · **Fecha:** 2026-09-30 (F1, nuevo requerimiento del usuario para
  la pantalla de captura de Reales).
- **Contexto:** el usuario pidió 2 componentes nuevos de carga de archivos en "Evidencias
  y notas" (junto a "Evidencias de lo Transmitido"/"Formato de Horarios Reales"), y que se
  quite "Reporte del afiliado" de esa misma pantalla ("ya no se ocupará").
- **Decisión:**
  1. **"Carga de Órdenes Reales Desde Layout"** (izquierda): tabla nueva
     `orden_estacion_layout_real` (mismo patrón lista-plana que `OrdenEstacionFormatoReal`
     — `ref`/`nombre_archivo`/`created_at`, sin `orden` ni default), pero **lista BLANCA**
     de extensiones (`EXTENSIONES_LAYOUT_REALES`: csv — el formato principal — más
     xlsx/xls/txt) en vez de negra. Por ahora SOLO se guarda el archivo, sin ningún
     parseo — el usuario confirmó que los requerimientos para interpretar el layout y
     actualizar la tabla de reales se definen en una fase posterior. csv/txt no tienen
     una firma binaria universal verificable (son texto plano): `_MAGIC_POR_EXTENSION` les
     asigna una tupla vacía y `leer_adjunto()` ahora trata una tupla vacía como "sin firma
     que validar" (antes habría lanzado `KeyError`) — para esos 2 formatos la única
     defensa es la lista blanca de extensión, no el contenido.
  2. **"Formato de Horarios Reales Enviado al Cliente"** (derecha): tabla nueva
     `orden_estacion_formato_real_cliente`, mismo patrón, **lista NEGRA** igual de amplia
     que "Formato de Horarios Reales" (`EXTENSIONES_PELIGROSAS`) PERO además excluye audio
     (`EXTENSIONES_PELIGROSAS_O_AUDIO = EXTENSIONES_PELIGROSAS | EXTENSIONES_AUDIO_ORDENES
     | {m4a, aac, flac, wma, aiff, opus, mid, midi}`) — a diferencia de "Formato de
     Horarios Reales", que si admite audio.
  3. Cada campo con su propio endpoint completo (`GET/POST /{id}/layout-reales`,
     `GET .../{id}/archivo`, `DELETE`; mismo cuarteto en `/formatos-reales-cliente`), su
     propio componente React (`CargaLayoutReales.tsx`/`FormatoRealesCliente.tsx`, mismo
     look que `FormatoHorariosReales.tsx`) y su propio tope de tamaño (`
     S3_MAX_LAYOUT_REALES_BYTES` 10 MB, `S3_MAX_FORMATO_REAL_CLIENTE_BYTES` 20 MB) — se
     agregan en una segunda fila 2×2 debajo de Evidencias/Formato de Horarios Reales.
  4. **"Reporte del afiliado" retirado de "Capturar Reales"** (`RealesForm.tsx`): se quitó
     el `AdjuntoOrdenInput tipo="reporte_reales"` y su estado local. Igual que ADR-143:
     `toApi.ts#realesToApi` mandaba `reporte_reales_ref: input.reporteRef ?? null`
     INCONDICIONALMENTE en cada "Avanzar a 2.3" — se quitó esa línea también (y el campo
     `reporteRef` de `AvanzarARealesInput`), para no borrar en silencio el reporte de
     órdenes que ya lo tuvieran adjuntado. Backend (`OrdenEstacion.reporte_reales_ref`,
     schema, endpoint genérico de adjuntos) queda intacto, sin tocar — mismo criterio que
     ADR-143: reversible, sin pérdida de datos, solo se dejó de mostrar/enviar desde esta
     pantalla.
- **Consecuencia:** ninguna negativa. Migración nueva (`c9e5f2a7d1b3`, 2 tablas) aplicada
  sobre SQLite y revisada a mano (mismo patrón que `b8d4c1a5e0f7`, sin necesidad de rama
  por dialecto). El parseo del layout de "Carga de Órdenes Reales Desde Layout" queda
  pendiente de requerimientos futuros del usuario — por ahora es solo almacenamiento.
- **Verificado:** backend — 14 pruebas nuevas
  (`test_f1_13_layout_reales_y_formato_real_cliente.py`) + suite completa en verde;
  `ruff check` limpio. Frontend: `tsc --noEmit` limpio, suite `vitest` del módulo
  `ordenes` en verde (196/196, +3 pruebas nuevas en `RealesForm.test.tsx`).

### ADR-147 — "Carga de Órdenes Reales Desde Layout" ya parsea el CSV y reemplaza la tabla de reales

- **Estado:** aceptada · **Fecha:** 2026-09-30 (F1, requerimiento del usuario para el
  layout que quedó pendiente en ADR-146: "como debe estar formado o lo que se espera que
  el usuario cargue en el layout... los campos son: Estacion, Fecha, Hora,
  Spots(opción, default 1)").
- **Contexto:** ADR-146 dejó el botón de carga solo guardando el archivo, sin parsear.
  El usuario definió el formato: columnas `Estacion, Fecha, Hora, Spots` (Spots
  opcional, default 1); "Estacion" es un control de que el archivo corresponde a la
  estación de esta OE (no para mezclar datos de otra estación); "esto borraría lo
  cargado cuando se cargue el archivo, sino se carga nada siguen saliendo los datos
  normalmente" — es decir, reemplazo COMPLETO de los overrides de "reales", no un merge.
  Se confirmaron con el usuario 3 decisiones de borde (`AskUserQuestion`, las 3
  opciones recomendadas): (1) un día que no viene en el archivo vuelve a "sin cambio"
  (programado); (2) una fila cuya fecha/hora no hace match con ningún día de la OE se
  ignora y se reporta, sin tumbar el resto; (3) una fila con estación distinta a la de
  esta OE, mismo criterio — se ignora y se reporta, no tumba el archivo.
- **Decisión:**
  - Backend, `_parsear_layout_reales_csv()` (`orden_estacion.py`): parsea con `csv.DictReader`
    (UTF-8, con BOM opcional), encabezados normalizados (sin acentos/mayúsculas/espacios
    — `_normalizar_texto_layout()`), valida `{estacion, fecha, hora}` como mínimo
    (`spots` es opcional). Por fila: `Estacion` se compara normalizada contra
    `Estacion.nombre_estacion` de esta OE; `Fecha`/`Hora` deben hacer match EXACTO con un
    `OrdenEstacionDia` existente (`fecha_transmision` + `hora_inicio` — únicos por OE,
    `uq_orden_estacion_dia_oe_fecha_hora`, ADR-127) — nunca se crean días nuevos, el
    periodo de transmisión ya está fijo desde la asignación. `Spots` vacío → 1;
    no-numérico o negativo → fila ignorada. Cualquier fila inválida se reporta en
    `errores` (fila + motivo) y se salta, sin abortar el resto — solo un archivo
    ilegible o sin los encabezados mínimos aborta todo (un único error con `fila=0`).
  - `agregar_layout_real()` sigue guardando el archivo SIEMPRE (sin cambio); si la
    extensión es `.csv`, además parsea y devuelve `aplicados`/`errores` en la misma
    respuesta — `OrdenEstacionLayoutRealSubidoRead {archivo, aplicados, errores}`
    (cambia la forma de la respuesta de `POST .../layout-reales`, antes devolvía el
    archivo directo). xlsx/xls/txt: `aplicados`/`errores` vacíos, sin parseo (sigue sin
    definirse ese formato).
  - Frontend: `CargaLayoutReales.tsx` recibe el resultado, muestra "Se aplicaron N
    día(s)..." y la lista de filas ignoradas con su motivo, y llama
    `onAplicado(aplicados)`. `RealesForm.tsx#onLayoutAplicado` RECONSTRUYE `overrides`
    desde cero a partir de `aplicados` (mapeando cada `orden_estacion_dia_id` contra
    `oe.periodo_transmision` para tomar fecha/hora, con el `spots` del archivo) — full
    replace, no merge, consistente con "esto borraría lo cargado". El usuario sigue
    teniendo que revisar y presionar "Avanzar a 2.3 →" para persistir, igual que una
    edición manual por fila.
- **Consecuencia:** ninguna negativa. Un archivo con estación equivocada completa (todas
  las filas ignoradas) sí resetea `overrides` a vacío igualmente (semántica de
  reemplazo total, confirmada con el usuario) — recuperable, nada de esto persiste hasta
  "Avanzar". `csv`/`txt` no tienen firma de contenido verificable (ADR-146); esta fase no
  cambia eso, la única defensa de esos 2 sigue siendo la lista blanca de extensión.
- **Verificado:** backend — 11 pruebas nuevas (`test_f1_14_layout_reales_aplicar_csv.py`:
  match exacto por fecha+hora, default de Spots, estación normalizada
  (acentos/mayúsculas/espacios), fila sin match ignorada, fecha/spots inválidos
  ignorados, encabezados faltantes, xlsx sin parsear, HTTP) + 3 pruebas de
  `test_f1_13...` ajustadas a la nueva forma de respuesta (`archivo.*` en vez de
  directo) + suite completa en verde; `ruff check` limpio. Frontend: `tsc --noEmit`
  limpio, `eslint` sin errores, suite `vitest` del módulo `ordenes` en verde (197/197,
  +1 prueba nueva que cubre reemplazo completo + fila ignorada mostrada en pantalla).

### ADR-148 — "Cancelar" en Capturar Reales borra el layout subido en esa sesión (no uno de antes)

- **Estado:** aceptada · **Fecha:** 2026-09-30 (F1, petición del usuario: "cuando cargo
  el layout y se aplican los cambios lo hace bien pero si le doy al botón de cancelar
  para no realizar ningún cambio se sigue quedando el layout cargado — debería quitarse
  si le doy cancelar y mantenerse si le doy avanzar a 2.3").
- **Contexto:** a diferencia de "Evidencias de lo Transmitido"/"Formato de Horarios
  Reales"/"Formato Cliente" (evidencia real que se conserva siempre, sin importar qué
  botón se presione después), el layout es un INSUMO de trabajo de esta captura — el
  archivo se guarda de inmediato al subirlo (mismo patrón de los otros 3), pero nada
  lo borraba si el usuario se arrepentía y daba "Cancelar" sin avanzar.
- **Decisión:** `RealesForm.tsx` recuerda (en un `useRef`, al cargar la pantalla) qué
  archivos de layout YA existían antes de abrir esta sesión de captura. El botón
  "Cancelar" ahora es async: compara `layoutReales` contra ese set inicial, borra (vía
  `DELETE /layout-reales/{id}`) solo los que se subieron DURANTE esta sesión, y
  entonces sí llama al `onCancelar` del padre. Uno que ya existía de una sesión
  anterior (ya avanzada) no se toca. "Avanzar a 2.3" no cambia: no borra nada.
- **Consecuencia:** ninguna negativa — los overrides/`diasNuevos` del layout (lo
  aplicado a la tabla) nunca necesitaron este fix: al ser estado local de React, se
  descartan solos en cuanto el componente se desmonta (nunca se persisten hasta
  "Avanzar"). El fix era puramente sobre el ARCHIVO ya guardado en S3/local + su fila
  en `orden_estacion_layout_real`.
- **Verificado:** 2 pruebas nuevas en `RealesForm.test.tsx` (sube-y-cancela borra el
  nuevo; uno preexistente al abrir la pantalla no se borra) — suite del módulo
  `ordenes` en verde (199/199), `tsc`/`eslint` limpios.

### ADR-149 — El layout suma spots por fecha+hora repetida y propone días NUEVOS cuando no existen

- **Estado:** aceptada · **Fecha:** 2026-09-30 (F1, petición del usuario, con 2
  confirmaciones vía `AskUserQuestion`): "primero... cuando se haga una carga por
  layout la información del layout debe sustituir a toda la que tenemos cargada...
  en teoría deberían aplicarse... la suma de spot's que sean iguales a la fecha y la
  hora... si tiene otra hora debe ser un nuevo registro, es como lo que hacíamos con la
  nueva orden de transmisión que se generen nuevos registros por hora aunque cambie
  por 1 minuto".
- **Contexto:** ADR-147 ya reemplazaba completo la tabla y ya ignoraba (reportando
  error) cualquier fila cuya fecha+hora no hiciera match con un día existente. El
  usuario pidió 2 ajustes sobre esa base: (1) si 2+ filas del CSV comparten la MISMA
  fecha+hora, sus `Spots` deben SUMARSE, no "pisarse" entre sí; (2) una fecha+hora que
  NO existe entre los días de la OE ya no es un error — debe ofrecerse como un DÍA
  NUEVO a crear, con el mismo criterio que asignar una hora distinta al crear la OE
  (ADR-127: una hora distinta, aunque sea por 1 minuto, es un registro distinto).
  Confirmado con el usuario (`AskUserQuestion`): el día nuevo nace con
  `spots_asignados = spots_solicitados = spots_verificados` = el valor de `Spots` del
  CSV (no hay otro dato del que tomarlo) — por construcción, nunca genera `Incidencia`.
- **Decisión:**
  - `_parsear_layout_reales_csv()` ahora agrupa las filas VÁLIDAS por `(fecha, hora)`
    exacta y SUMA sus `Spots` dentro de cada grupo, antes de decidir qué hacer con el
    grupo: si la fecha+hora coincide con un día ya existente → `aplicados` (con la
    suma); si no → `nuevos` (propuesta de día a crear, con la suma) — salvo que la
    suma dé 0, caso en el que no se puede crear un día sin spots y se reporta como
    `errores` en su lugar (`spots_solicitados` exige `> 0`, `CHECK` de la tabla).
  - Nuevo schema `OrdenEstacionDiaNuevoIn` (`fecha_transmision`, `hora_inicio`, `spots
    > 0`) y campo `dias_nuevos` en `OrdenEstacionRealesIn` — el `POST
    .../layout-reales` solo PROPONE (nada se crea al subir el archivo); `POST
    .../reales` (avanzar a 2.3) es quien de verdad crea los `OrdenEstacionDia` nuevos,
    validando lo mismo que `create()`/`update()` validan para un día nuevo: rango de
    campaña de la OC, que no exista ya un día con esa fecha+hora
    (`uq_orden_estacion_dia_oe_fecha_hora`), y el balance de spots de TODA la OC
    (`spots_asignados` sumados de todas las OE hermanas + los nuevos ≤
    `oc.total_spots`). Los días nuevos se agregan a la MISMA lista `dias` que recorre
    `avanzar_reales()` (con su `spots` también metido en `overrides`) para que el
    bucle existente (que genera `Verificacion`/`Incidencia`) los trate exactamente
    igual que cualquier día ya asignado — por eso nunca disparan `Incidencia` (verificado
    == programado, sin diferencia).
  - Frontend: `CargaLayoutReales.tsx` recibe `aplicados`/`nuevos`/`errores` y pasa
    `aplicados`+`nuevos` al padre (`onAplicado`); `RealesForm.tsx` guarda `diasNuevos`
    aparte (reemplazo completo, igual que `overrides`) y los muestra en una tabla
    propia ("Días nuevos (del layout) — se crean al avanzar a 2.3") con un botón
    "Quitar" por fila (local, antes de avanzar). Al "Avanzar a 2.3", `diasNuevos` viaja
    en el body (`dias_nuevos`) junto con los overrides de siempre.
- **Consecuencia:** un archivo cuya estación esté completamente equivocada (todas las
  filas con error) sigue reseteando `overrides`/`diasNuevos` a vacío (semántica de
  reemplazo total, ya confirmada en ADR-147) — nada de esto persiste hasta "Avanzar".
- **Verificado:** backend — 8 pruebas nuevas en `test_f1_14...` (suma de spots en
  aplicados y en nuevos, día nuevo sin incidencia, fuera de campaña, excede balance,
  fecha+hora ya existente rechazada, HTTP con `dias_nuevos`) + 2 pruebas reescritas
  (fecha/hora sin match ahora se prueba como "nuevo", no como error) + suite completa
  en verde (19/19 en el archivo); `ruff check` limpio. Frontend: `tsc --noEmit`
  limpio, `eslint` sin errores, suite `vitest` del módulo `ordenes` en verde (201/201,
  +2 pruebas nuevas: día nuevo se muestra y se manda al avanzar, "Quitar" lo excluye).

### ADR-150 — La limpieza de ADR-148 vivía solo en el clic de "Cancelar"; ahora corre al desmontar, sin importar la vía de salida

- **Estado:** aceptada · **Fecha:** 2026-09-30 (F1, petición del usuario: "se sigue
  mostrando el layout, cargué el layout pero me arrepentí y me salí de la pantalla de
  reales y aun así no quiero la carga del archivo, lo siguió dejando mal").
- **Contexto:** ADR-148 implementó la limpieza del layout subido-en-esta-sesión SOLO
  dentro del `onClick` del botón "Cancelar" (`cancelar()` async, borraba y luego
  llamaba `onCancelar`). El usuario reportó que el archivo seguía ahí después de salir
  de "Capturar Reales" — abandonó la pantalla por OTRA vía (navegar a otra sección, no
  el botón "Cancelar"), así que ese código nunca se ejecutó: React desmontó
  `RealesForm` sin pasar por el handler que yo había atado al botón.
- **Decisión:** se movió la limpieza del `onClick` a la función de limpieza de un
  `useEffect` — corre al DESMONTAR el componente, sin importar la vía de salida (botón
  "Cancelar", navegación a otra sección, cerrar la pestaña del modo "reales" desde
  donde sea). Un `avanzadoRef` (en vez de un estado) marca "no borrar": se pone en
  `true` justo al dar clic en "Avanzar a 2.3" (antes de llamar a `onAvanzar`, que es
  quien de verdad hace el `await` y solo entonces desmonta esta pantalla) y se regresa
  a `false` si `submitError` llega a aparecer (el intento falló — si el usuario
  entonces decide salir, sí se debe limpiar). Como el closure de un efecto de limpieza
  puede quedar con datos viejos, se agregó `layoutRealesRef` (espejo del estado más
  reciente de `layoutReales` vía su propio `useEffect`) para que la limpieza siempre
  lea la lista actual, no la de cuando se montó el componente. El botón "Cancelar"
  volvió a ser síncrono (ya no hay `cancelando`/"Cancelando…": la limpieza ya no
  bloquea la salida, corre de fondo tras el desmontaje).
- **Consecuencia:** ninguna negativa — mismo comportamiento observable que ADR-148
  (se borra lo de esta sesión, se conserva lo de antes, nada se borra si se avanzó con
  éxito), pero ahora a prueba de CUALQUIER forma de abandonar la pantalla, no solo el
  botón.
- **Verificado:** `RealesForm.test.tsx` — las 2 pruebas de ADR-148 se reescribieron
  usando `unmount()` de Testing Library en vez de solo el clic (el clic por sí solo ya
  no desmonta nada en una prueba aislada) + 2 pruebas nuevas: salir SIN tocar
  "Cancelar" también limpia (reproduce el bug reportado), y avanzar con éxito NO borra
  el layout recién subido. Suite del módulo `ordenes` en verde (203/203), `tsc`/`eslint`
  limpios.

### ADR-151 — El layout reemplaza la tabla PRINCIPAL completa (no una tabla aparte de "días nuevos")

- **Estado:** aceptada · **Fecha:** 2026-10-01 (F1, petición del usuario, corrigiendo
  ADR-149: "no está bien cómo se cargan en la tabla... lo que yo quiero es: 1) Si el
  usuario no decide cargar un layout se realiza el flujo normal... 2) Si decide
  cargarlo: el sistema debe borrar la información que ya tenía en la tabla, esa ya no
  deberá existir, se debe quitar, y el sistema actualiza la tabla con la información
  que sacó del archivo, respetando las columnas Día | Fecha | Horario de Transmisión |
  Spots | Resultado | Editar | X. No debes poner esa tabla a la mitad... solo debe ser
  la tabla principal").
- **Contexto:** ADR-149 construyó la propuesta de "días nuevos" como una tabla SEPARADA
  debajo de la principal, y dejaba los días del layout que no coincidían con ningún día
  existente simplemente "sin cambio" (visibles, sin tocar) en la tabla principal — dos
  cosas que el usuario pidió corregir: una sola tabla, y un reemplazo de verdad
  completo (no solo de los overrides).
- **Decisión:** nuevo estado `layoutCargado: boolean` (arranca en `false`). Mientras
  sea `false`, la tabla principal sigue exactamente el flujo de SIEMPRE: itera
  `oe.periodo_transmision` completo, con edición manual por fila (sin cambios de
  código en esa rama). En cuanto `onLayoutAplicado` recibe algo útil (`aplicados.length
  > 0 || nuevos.length > 0`), `layoutCargado` pasa a `true` y el `<tbody>` CAMBIA de
  fuente: deja de iterar `oe.periodo_transmision` y en su lugar renderiza
  `Object.values(overrides)` (los días existentes que el layout tocó — ya NO se
  recorren los que no vinieron en el archivo, así que esos simplemente dejan de
  aparecer) seguido de `diasNuevos` (las propuestas de día nuevo) — ambos con las
  MISMAS columnas/estilo que la tabla de siempre (Día | Fecha | Horario de transmisión
  | Spots | Resultado | Editar | ✕), dentro del mismo `<table>`. Se quitó por completo
  la tabla separada "Días nuevos (del layout)...". `diasNuevos` ahora es editable
  inline igual que cualquier fila (nuevo tipo local `DiaNuevoDraft = LayoutRealNuevo &
  {editing}`, con sus propios `abrirEdicionNuevo`/`cerrarEdicionNuevo`/
  `actualizarDraftNuevo`); su columna "Resultado" muestra una etiqueta fija "Nuevo" (no
  hay programado contra qué comparar). Para las filas existentes DENTRO de este modo,
  se usa un cierre de edición dedicado (`cerrarEdicionEnLayout`) que NUNCA borra el
  override aunque el valor editado coincida por casualidad con el programado original
  — a diferencia de `cerrarEdicion` (pensada para el flujo normal), aquí la fila debe
  seguir reflejando lo que trajo el archivo tal cual. `algunaEnEdicion` (que bloquea el
  botón "Avanzar a 2.3") ahora también revisa `diasNuevos`.
- **Consecuencia:** ninguna negativa — el flujo SIN layout (punto 1 del usuario) queda
  bit-a-bit idéntico a como ya funcionaba (ninguna otra prueba existente se tocó por
  esto). El cómputo de incidencias/estadísticas del panel derecho ("Al avanzar a 2.3 se
  generarán...") NO cambia: sigue recorriendo `oe.periodo_transmision` + `overrides`
  completo, independiente de qué se MUESTRE en la tabla — es correcto porque el
  backend (`avanzar_reales`) sigue generando una `Verificacion` por CADA día real de la
  OE exista o no en `overrides` (spec), así que un día "quitado" de la vista solo deja
  de mostrarse, pero se sigue verificando con su valor programado de siempre (sin
  incidencia) al avanzar — nada se pierde a nivel de datos, es puramente una decisión
  de qué mostrar en pantalla.
- **Verificado:** `RealesForm.test.tsx` — 2 pruebas nuevas (sin layout, flujo normal
  sin tocar; aplicados+nuevos conviven en una ÚNICA `<table class="cat-table">`) + 2
  pruebas existentes ajustadas al nuevo comportamiento (un día no incluido en el
  archivo ya NO se muestra, en vez de seguir como "sin cambio"; el día nuevo se busca
  por su etiqueta "Nuevo" en la tabla principal, no por el encabezado de la tabla que
  se quitó). Suite del módulo `ordenes` en verde (205/205), `tsc`/`eslint` limpios.

### ADR-152 — Un día nuevo del layout fuera de rango/duplicado se marca en la tabla ANTES de avanzar

- **Estado:** aceptada · **Fecha:** 2026-10-01 (F1, petición del usuario: "cuando iba a
  avanzar la orden a la 2.3 salió el mensaje [Hay días nuevos del layout fuera del
  rango de campaña de la orden] y no deja avanzar — podrías indicar en caso de que haya
  datos fuera de rango indicarlo en la tabla para saber qué corregir").
- **Contexto:** ADR-149 ya validaba esto en el backend al avanzar (rango de campaña de
  la OC, fecha+hora duplicada, balance de spots), pero el único aviso era el mensaje
  de error genérico de `submitError` al fallar el `POST .../reales` — el usuario no
  tenía forma de saber CUÁL de los días nuevos propuestos era el problema sin ir fila
  por fila adivinando.
- **Decisión:** `RealesForm` recibe ahora un prop opcional `oc?: OrdenCliente`
  (`OrdenEstacionListPage.tsx` lo resuelve de `state.ordenesCliente`, mismo criterio
  que ya usa para `OrdenEstacionDetailPanel`) — de ahí saca `fecha_inicio_campania`/
  `fecha_fin_campania` para poder validar SIN ir al backend. Nueva función
  `diaNuevoInvalidoMotivo()` revisa, por cada fila de `diasNuevos`: (1) si su fecha cae
  fuera del rango de campaña de la OC, (2) si su fecha+hora ya existe entre los días
  reales de esta OE o se repite con OTRO día nuevo propuesto (p.ej. tras editar la hora
  a mano). El balance de spots de TODA la OC (spots de las OE hermanas) NO se valida
  aquí — exigiría una consulta aparte al backend — esa sigue dándose solo al avanzar.
  Una fila con motivo se pinta en rojo (`--red-bg`) en vez de ámbar, con el motivo
  debajo de la etiqueta "Nuevo" (p.ej. "⚠ Fuera del rango de campaña (2025-06-01 a
  2025-06-30)."). El botón "Avanzar a 2.3" se deshabilita mientras exista alguna fila
  inválida (`hayDiasNuevosInvalidos`), con un tooltip que dice qué hacer — mismo
  criterio que ya existía para `algunaEnEdicion`.
- **Consecuencia:** ninguna negativa — el usuario corrige/quita la fila marcada ANTES
  de intentar avanzar, en vez de descubrirlo después de un 400. El `oc` es opcional
  (`RealesForm` puede renderizarse sin él, p.ej. en pruebas que no lo necesitan): sin
  `oc`, simplemente no se valida el rango de campaña (el backend lo sigue validando
  igual al avanzar).
- **Verificado:** `RealesForm.test.tsx` — 1 prueba nueva (día nuevo fuera de la
  campaña de la OC se marca en rojo con el motivo, y el botón "Avanzar a 2.3" queda
  deshabilitado) + suite del módulo `ordenes` en verde (206/206), `tsc`/`eslint`
  limpios.

### ADR-153 — La Fecha de un día nuevo del layout también se puede editar inline (no solo Hora/Spots)

- **Estado:** aceptada · **Fecha:** 2026-10-01 (F1, petición del usuario, viendo en
  pantalla justo la fila marcada en rojo por ADR-152: "quiero que me permitas también
  editar la fecha para ya no modificar el registro desde el layout").
- **Contexto:** ADR-149/151 ya dejaban editar "Hora" y "Spots" de un día nuevo
  (columna "Editar" → `<input type="time">`/`<input type="number">`), pero "Fecha" se
  mostraba como texto plano SIEMPRE, incluso en modo edición — para corregir una
  fecha fuera de rango (el caso exacto que ADR-152 acababa de marcar en rojo) el único
  camino era editar el CSV original y volver a subirlo.
- **Decisión:** en el `<tbody>` de `diasNuevos`, la celda "Fecha" se movió DENTRO del
  `d.editing ? (...) : (...)` (antes vivía fuera, se mostraba igual en ambos modos) y
  gana un `<input type="date">` que llama a `actualizarDraftNuevo(i, { fecha:
  e.target.value })` — misma función que ya usan Hora/Spots, sin cambios ahí.
- **Consecuencia:** ninguna negativa — `diaNuevoInvalidoMotivo()` (ADR-152) ya
  recalcula solo con el estado actual de `diasNuevos`, así que en cuanto se corrige la
  fecha y se cierra la edición (✓ OK), la fila deja de marcarse en rojo sin ningún
  cambio adicional.
- **Verificado:** `RealesForm.test.tsx` — 1 prueba nueva (edita la Fecha de un día
  fuera de rango a una fecha válida, confirma que desaparece la marca roja, que
  "Avanzar a 2.3" se habilita, y que la fecha corregida es la que se manda) + suite
  del módulo `ordenes` en verde (207/207), `tsc`/`eslint` limpios.

### ADR-154 — Bug de ADR-153: editar la Fecha de un día nuevo perdía el foco a medio tecleo

- **Estado:** aceptada · **Fecha:** 2026-10-01 (F1, bug reportado por el usuario
  inmediatamente después de ADR-153: "metí la fecha en el rango correcto pero no me
  dejo", con captura mostrando la fecha sin corregir y el mensaje de "fuera de rango"
  persistiendo).
- **Contexto:** la fila de cada día nuevo usaba
  `key={`nuevo-${d.fecha}-${d.hora}-${i}`}` — justo los campos que ADR-153 acababa de
  hacer editables. En cuanto el usuario cambiaba la Fecha, la `key` cambiaba a media
  edición, React desmontaba y remontaba el `<input type="date">` (es un elemento
  DISTINTO para React), y el input nativo perdía el foco/segmento activo antes de que
  el usuario terminara de teclear la fecha completa — dejando un valor intermedio.
- **Decisión:** la `key` pasa a ser `key={`nuevo-${i}`}` — estable mientras la fila
  exista, igual que ya asumen `quitarDiaNuevo`/`abrirEdicionNuevo`/
  `actualizarDraftNuevo`, que ya operan por índice internamente.
- **Consecuencia:** ninguna negativa — los días nuevos no se reordenan entre sí
  (se agregan/quitan por índice), así que una key de índice es segura aquí.
- **Verificado:** `RealesForm.test.tsx` 17/17 en verde, `tsc --noEmit` limpio.

### ADR-155 — "Carga de Órdenes Reales Desde Layout" se restringe a SOLO csv

- **Estado:** aceptada · **Fecha:** 2026-10-01 (F1, petición del usuario: "la carga del
  layout solo debe permitir cargar el formato csv quita el mensaje que colocaste que
  permita excel y txt. solo colocale que debe permitir formato csv").
- **Contexto:** ADR-146 aceptaba csv/xlsx/xls/txt como lista blanca, pero el parseo
  (ADR-147) nunca entendió más que csv — xlsx/xls/txt solo se guardaban sin procesar,
  lo que podía confundir al usuario (subir un Excel esperando que se aplicara a la
  tabla de reales, sin que pasara nada).
- **Decisión:** `EXTENSIONES_LAYOUT_REALES` pasa de `{csv, xlsx, xls, txt}` a `{csv}`
  en backend (`documentos.py`) y frontend (`ordenes/constants.ts`), con el mismo
  cambio reflejado en el `accept` del `<input type="file">` y en el subtítulo de
  `CargaLayoutReales.tsx` ("Archivo de layout para actualizar la tabla de reales —
  formato csv.").
- **Consecuencia:** un archivo `.xlsx`/`.xls`/`.txt` que antes se guardaba sin avisar
  nada ahora se rechaza de entrada, igual que cualquier otro formato fuera de la lista
  blanca.
- **Verificado:** `test_f1_13...` (`test_layout_acepta_csv` reemplaza al test que
  subía los 3 formatos; nuevo `test_layout_rechaza_xlsx_y_txt_por_no_estar_en_la_lista_blanca`),
  `test_f1_14...` (`test_xlsx_se_rechaza_por_no_estar_en_la_lista_blanca` reemplaza al
  test que esperaba que xlsx se guardara sin parsear) — suite completa de backend en
  verde, `RealesForm.test.tsx` 17/17, `tsc`/`eslint` limpios.

### ADR-156 — Los reportes PDF (servicio y reales) dejan de mostrar Inicio/Término o un rango de hora

- **Estado:** aceptada · **Fecha:** 2026-10-01 (F1, petición del usuario viendo el PDF
  "Orden de Servicio": "el reporte 1 Orden de Servicio no debe mostrar la hora con las
  columnas Inicio y Termino solo debe manejar un solo horario llamado Horario de
  Transmisión lo mismo aplica para el reporte de los reales para la columna Hora").
- **Contexto:** `generar_pdf_servicio` (`orden_estacion_pdf.py`) nunca se actualizó
  cuando ADR-108 consolidó `hora_inicio`/`hora_fin` en un solo valor capturado — su
  tabla de "Periodo de Transmisión" seguía mostrando 2 columnas ("Inicio"/"Término")
  con el MISMO valor repetido. `generar_pdf_reales` tenía el mismo problema pero en una
  sola columna ("HORA"): mostraba `"{hora_inicio} - {hora_fin}"`, un rango que en
  realidad siempre eran los mismos dos horarios.
- **Decisión:** en `generar_pdf_servicio`, la tabla de días pasa de 6 a 5 columnas —
  "Inicio"/"Término" se consolidan en "Horario de Transmisión" (un solo
  `dia.hora_inicio.strftime(...)`), con `colWidths` reajustados (las 2 columnas de
  2.3cm se combinan en una de 4.6cm). En `generar_pdf_reales`, la columna "HORA" pasa
  de `f"{_hora_24h(hora_inicio)} - {_hora_24h(hora_fin)}"` a solo `_hora_24h(hora_inicio)`.
- **Consecuencia:** ninguna negativa — `hora_inicio == hora_fin` siempre en el modelo
  (ADR-108), así que ningún reporte pierde información real, solo deja de repetirla.
- **Verificado:** `test_f1_06_ordenes_pdf.py` (11 pruebas, smoke tests de generación)
  en verde, suite completa de backend en verde, `ruff check` sin nuevas violaciones.

### ADR-157 — "Carga de Órdenes Reales Desde Layout" concilia contra lo programado: un día no mencionado se marca como faltante, no desaparece

- **Estado:** aceptada · **Fecha:** 2026-10-02 (F1, petición del usuario viendo la
  tabla de "Capturar Reales" ya funcionando bien para el caso de match: "nos falta un
  paso más validar lo que el botón OK hace actualmente... esas validaciones no las
  hemos hecho cuando cargamos el layout... [4] Corregir la carga del layout una vez
  que cargue la información concilie contra lo programado... Diferencia en spots debe
  marcar las incidencias correspondientes. Diferencia en hora solo marcar que cambio.
  Si tiene registros adicionales marcarlo como nuevo registro. Si faltan registros
  debería marcar la diferencia y generar la incidencia").
- **Contexto:** `_parsear_layout_reales_csv()` (ADR-147) solo clasificaba lo que SÍ
  venía en el archivo (`aplicados`/`nuevos`/`errores`) — nunca revisaba qué días YA
  programados se quedaban sin ninguna fila del CSV. ADR-151 "escondía" esos días de la
  tabla en vez de marcarlos, lo cual impedía generar su incidencia de faltante al
  avanzar. De los 4 casos que pidió el usuario, 3 ya funcionaban (spots distintos →
  bonif./desc. ya calculado por `distinto()`/`programadoEfectivo()`; registros
  adicionales → "Nuevo"); preguntado específicamente por el caso de "diferencia en
  hora" (¿reclasificar como 'cambio de horario' buscando el día existente por sólo la
  fecha?), el usuario confirmó explícitamente **no** hacer ese match difuso — el
  match sigue siendo SIEMPRE por fecha+hora exacta (`AskUserQuestion`: "Nunca
  reclasificar por fecha"); una hora distinta simplemente se resuelve solo con los
  otros 2 casos ya cubiertos (el horario viejo → faltante con su incidencia; el
  horario nuevo → "Nuevo").
- **Decisión:** `_parsear_layout_reales_csv()` ahora, además de procesar las filas del
  CSV, recorre `dias` (todos los días YA existentes de la OE) y por cada uno cuya
  `(fecha_transmision, hora_inicio)` NO esté entre las filas válidas del archivo, lo
  agrega también a `aplicados` con `spots=0` — exactamente como si el usuario lo
  hubiera editado a mano a 0 (reutiliza 100% el mecanismo de `distinto()`/diff/badge
  del frontend y de incidencia de `avanzar_reales`, sin ningún caso especial). Un día
  YA **cancelado** se excluye (ya tiene su propia `Verificacion` creada al cancelar,
  ADR-104; una segunda violaría `uq_verificacion_orden_estacion_dia`). `aplicados` se
  ordena al final por `(fecha_transmision, hora_inicio)` para que la tabla se siga
  viendo en orden cronológico. Sin cambios de schema/API — `aplicados` sigue siendo el
  mismo tipo, solo con más entradas; cero cambios en frontend salvo comentarios.
- **Consecuencia:** ninguna negativa — es un caso más de la misma mecánica de
  overrides que ya existía. El usuario sigue pudiendo editar/quitar manualmente una
  fila marcada como faltante antes de avanzar, igual que cualquier otra.
- **Verificado:** `test_f1_14...` — 9 pruebas existentes actualizadas (ahora esperan
  los días no tocados como faltantes en 0, en vez de una lista corta) + 3 pruebas
  nuevas (`test_dia_no_mencionado_se_marca_como_faltante_en_cero`,
  `test_dia_faltante_genera_incidencia_al_avanzar` — confirma la `Incidencia` tipo
  `faltante` al avanzar —, `test_dia_cancelado_no_se_marca_como_faltante`); suite
  completa de backend en verde. `RealesForm.test.tsx` — la prueba de ADR-151 que
  esperaba que un día no mencionado desapareciera se reescribió para esperar lo
  contrario (17/17 en verde); `tsc`/`eslint` limpios.

### ADR-158 — El catálogo Tarifas deja de capturar "Tipo de señal"; "Duración del spot" pasa a llamarse solo "Duración"

- **Estado:** aceptada · **Fecha:** 2026-10-05 (F0, petición del usuario viendo la
  pantalla de edición de tarifa: "Modificar Catálogo Tarifas se quitará el campo tipo
  de señal porque es una propiedad de la estación y no de la tarifa. también el campo
  duración del spot solo se llamara Duración también quitarlo de la lista de Tarifas
  eliminar la columna señal. Hacer pruebas del flujo completo de todas las
  pantallas.").
- **Contexto:** `TarifaPlaza.tipo_senal` (ADR-097) se capturaba de forma INDEPENDIENTE
  al "Nombre de la emisora" seleccionado — el formulario permitía, por ejemplo, elegir
  una estación FM real pero guardar "AM" en la tarifa, una inconsistencia de datos sin
  ningún beneficio: tanto la regla "sin duplicado activo" (`existe_duplicado_activo`)
  como la sugerencia de tarifa al capturar una OE (`_tarifa_sugerida`,
  `orden_estacion.py`) y su espejo en frontend (`tarifaReferencia`,
  `OrdenEstacionForm.tsx`/`OrdenEstacionDetailPanel.tsx`) YA filtraban también por
  `estacion_id`, que por sí solo determina el tipo de señal real de la emisora
  (`Estacion.tipo_senal`, que SÍ se conserva — es propiedad de la estación, no de la
  tarifa).
- **Decisión:**
  - Backend (`tarifa.py`): se elimina la columna `tipo_senal` de `TarifaPlaza` (CHECK
    `ck_tarifa_plaza_tipo_senal`, el enum local `TipoSenal` — ya redundante con el de
    `Estacion` — y el campo de los schemas Create/Update/List/Read). La combinación de
    "sin duplicado activo" pasa de (estación+tipo_senal+duración+producto) a
    (estación+duración+producto); mismo ajuste en `_tarifa_sugerida`
    (`orden_estacion.py`). Migración `ec3a357e7c0a` (drop de columna/CHECK, recompone
    `ix_tarifa_plaza_combo` sin `tipo_senal`; patrón `batch_alter_table` para SQLite,
    igual que ADR-096/ADR-097).
  - Frontend: se quita el campo "Tipo de señal" de `TarifaForm.tsx` y la columna
    "Señal" de la lista/detalle en `TarifaCatalogPage.tsx`; "Duración del spot" pasa a
    "Duración" (solo en esta pantalla — `OrdenClienteForm.tsx` tiene su propia etiqueta
    independiente, fuera de alcance de esta petición). `tarifaReferencia()`
    (`catalogosCache.ts`) y sus 2 llamadores (`OrdenEstacionForm.tsx`,
    `OrdenEstacionDetailPanel.tsx`) dejan de recibir/filtrar por tipo de señal.
  - `seed_dev.py`: la tupla `TARIFAS` deja de traer `tipo_senal` (ya es redundante con
    la estación referenciada).
- **Consecuencia:** ninguna negativa — ninguna tarifa pierde información real (el tipo
  de señal se sigue mostrando/filtrando, ahora correctamente desde `Estacion`, nunca
  duplicado ni potencialmente inconsistente). `test_f0_02_tarifas.py` pierde el test
  dedicado a "tipo_senal inválido" (ya no existe ese campo) y ajusta 2 pruebas que
  dependían de variar `tipo_senal` para no chocar como "duplicado activo" (ahora usan
  `producto`/`duracion_spot` distintos en su lugar).
- **Verificado — "flujo completo" (petición explícita del usuario):** suite completa
  de backend en verde (incluye `test_f0_02_tarifas.py` reescrito, 32/32, y
  `test_f1_05`/`test_f1_06`, que ejercitan `_tarifa_sugerida` end-to-end); migración
  probada con roundtrip `upgrade`→`downgrade`→`upgrade` sobre la BD de desarrollo;
  suite de frontend `ordenes` en verde (207/207) + `tsc`/`eslint` limpios en todo el
  repo. Además, contra el backend real ya corriendo: `GET /catalogos/tarifas` confirma
  que la respuesta ya NO trae `tipo_senal`; `POST /catalogos/tarifas` sin ese campo
  crea una tarifa correctamente, y un segundo POST con la misma
  estación+duración+producto sí la rechaza con 409 (duplicado activo), sin que
  `tipo_senal` participe en ningún lado. No se tiene navegador disponible en este
  entorno para clics manuales en pantalla — la verificación de UI se apoya en las
  pruebas de componente (`vitest`) más la API real, no en una sesión de navegador.
  Corrida la suite COMPLETA de frontend (no solo `ordenes`/`tarifa`): 4 archivos de
  `auth`/`seguridad`/`shared` (login, sesión, guard de área, `apiClient`) fallan — pero
  ya fallaban igual corridos solos, sin tocar nada de este cambio (confirmado por
  `git diff` vacío sobre esos archivos); es un problema preexistente de este entorno,
  no una regresión de ADR-158.

### ADR-159 — Catálogo nuevo "DuracionSpotCatalogo" (F0-06): CRUD standalone, sin tocar el enum DuracionSpot

- **Estado:** aceptada · **Fecha:** 2026-10-05 (F0, petición del usuario: "ahora no
  quiero que modifiques nada de loS ENUMS donde configuras el tiempo de los Spots vamos
  a crear un catalogo nuevo llamado DuracionSpots basicamente daremos de alta estos
  registros para poder ir agregandole mas tiempo etc. IdDuracion, IdProducto,
  Descripción de la duración por ahora solo 20|30|60 (para los spots) ... 1|2|3 | sin
  duración (para la mención) ... sin duración - (Control Remoto) ... sin duración -
  (Patrocinio) solo crea el catalogo por ahora no lo usaremos solo quiero ver el CRUD
  completo").
- **Contexto:** el enum compartido `DuracionSpot` (`app/shared/enums.py`, ADR-032:
  `20s|30s|60s`) sigue siendo la fuente de verdad para `TarifaPlaza`/`OrdenCliente`/
  `OrdenEstacion` — el usuario fue explícito en NO tocarlo. Lo que pide es un catálogo
  ADMINISTRABLE aparte, con duraciones en texto libre (no un enum cerrado) agrupadas por
  `producto`, para poder agregar valores nuevos ("más tiempo etc.") sin una migración
  por cada uno — justo lo que un enum+CHECK no permite. Es, conceptualmente, la misma
  decisión que ya se tomó para `producto` en `TarifaPlaza` (ADR-097: "entidad nueva,
  fuera de la spec BD v2"), aplicada ahora a una tabla propia en vez de un campo.
- **Decisión:**
  - Nombre de la clase/tabla: `DuracionSpotCatalogo` / `duracion_spot_catalogo` (NO
    `DuracionSpot`, para no chocar con el enum del mismo nombre en
    `app/shared/enums.py` — ambos conviven en el mismo backend).
  - Campos: `producto` (ENUM reusado de `ProductoTarifa`, ya existente en `tarifa.py` —
    import directo, no se duplica) + `descripcion_duracion` (texto libre, NVARCHAR(60),
    sin CHECK) + `activo`/`created_at`/`updated_at` (patrón F0 estándar).
  - Sin duplicado activo por (`producto` + `descripcion_duracion`, case-insensitive) —
    mismo criterio que `Categoria` (ADR-017) extendido a 2 campos, para que "sin
    duración" pueda repetirse en productos DISTINTOS sin chocar.
  - Replica al pie de la letra el patrón del catálogo F0 más simple ya existente
    (`Categoria`): modelo + schemas + `BaseRepository`/`BaseService`/`build_crud_router`,
    sin lógica adicional.
  - Backend: módulo nuevo `duracion_spot_catalogo.py`, registrado en
    `catalogos/router.py`; migración `2047cd2e1d53` (tabla nueva, sin FKs). Frontend:
    módulo nuevo `catalogos/duracionSpot/` (types/api/hooks/form/página), registrado en
    `catalogRegistry.tsx` (grupo "Operación", junto a Tarifas) y en los contadores de
    `CatalogosExplorerPage.tsx`.
  - **Por petición expresa, NINGÚN otro módulo lo usa todavía** — no se tocó
    `TarifaForm.tsx`/`OrdenClienteForm.tsx`/`OrdenEstacionForm.tsx` ni el enum
    `DuracionSpot`. Documentado como módulo F0-06, fuera del bloque original de 6
    módulos que F0 ya daba por completo (`f0-00-indice.md`).
  - De paso, se completó el rename "Duración del spot" → "Duración" en TODAS las
    pantallas (petición del usuario, "en todas las pantallas"): quedaba pendiente un
    solo lugar, `OrdenClienteForm.tsx` — Tarifa/OrdenEstacion ya decían solo "Duración"
    desde ADR-158/trabajo previo.
- **Consecuencia:** ninguna negativa — catálogo nuevo, aislado, sin ningún impacto en
  flujos existentes (Tarifa/Órdenes siguen usando el enum `DuracionSpot` exactamente
  igual que antes). Queda pendiente, para una petición futura, decidir si y cómo se
  conecta a las pantallas que hoy usan el enum.
- **Verificado:** `test_f0_06_duracion_spot_catalogo.py` — 11 pruebas nuevas (alta,
  duplicado mismo producto+descripción rechazado, distinto producto misma descripción
  NO duplica, edición sin/con duplicado, baja lógica, producto inválido, descripción
  vacía, búsqueda, 2 de portabilidad SQL Server); migración con roundtrip
  upgrade→downgrade→upgrade. `tsc`/`eslint` limpios en todo el repo. Verificado en vivo
  contra el backend real: se crearon los 9 registros de ejemplo exactos que pidió el
  usuario (spot 20/30/60; mención 1/2/3/sin duración; control remoto sin duración;
  patrocinio sin duración) vía `POST /catalogos/duraciones-spot`, el listado confirma
  `total: 9`, y un décimo POST duplicado (`spot`/`20` otra vez) se rechaza con 409.

### ADR-160 — El panel "Al avanzar a 2.3 se generarán" ignoraba los días nuevos del layout (no contaba sus spots como bonificación)

> Renumerado de ADR-158 a ADR-160 al fusionar esta rama con
> `fix/catalogos-correcciones-f0` (que ya usaba ADR-158/159 para la corrección de
> Tarifas y el catálogo nuevo) — el código (`RealesForm.tsx`, `RealesForm.test.tsx`) ya
> usaba ADR-160 desde que se escribió, antes de saber que esta rama se iba a fusionar;
> este documento se ajusta para que coincidan.

- **Estado:** aceptada · **Fecha:** 2026-10-05 (F1, petición del usuario: "revisar que
  en el panel derecho se calcule bien las incidencias cuando se cargan registros desde
  el layout puesto que no esta calculando bien las bonificaciones y descuentos";
  confirmado con un caso concreto: "hice pruebas y en un ejercicio en el layout se
  agregaron 2 nuevos spots y no los registró como bonificaciones").
- **Contexto:** se investigó primero con pruebas unitarias replicando varios
  escenarios de conciliación (2 días, 10 días con mezcla de bonif/desc/sin cambio/
  faltante) y el cálculo salió correcto en todos — la discrepancia NO estaba en la
  conciliación de días existentes (ADR-157), sino en que el bloque que suma
  `nBonif`/`nDesc`/`montoNeto` SOLO recorre `oe.periodo_transmision` (los días YA
  existentes); `diasNuevos` (las propuestas de día nuevo del layout, ADR-149) nunca
  entraban a esa cuenta. Por diseño el backend NO genera una `Incidencia` para un día
  nuevo (nace con `verificado == programado`, no hay nada programado contra qué
  comparar) — correcto y sin cambios —, pero esos spots SÍ son reales adicionales a lo
  ya vendido/planeado: desde la perspectiva de negocio son una bonificación, y el
  resumen de "esto se va a generar" debía reflejarlo aunque técnicamente no exista una
  fila de `Incidencia` detrás.
- **Decisión:** después del `forEach` sobre `oe.periodo_transmision`, un segundo
  `forEach` sobre `diasNuevos` (ignorando los que están en edición, mismo criterio que
  `overrides`) sube `totalReal` y, si `spots > 0`, incrementa `nBonif` y suma
  `spots * precio_spot` a `montoNeto` — un día nuevo siempre sale como bonificación
  completa (nunca como descuento: nace con spots > 0 por construcción, ADR-149 ya
  rechaza un día nuevo con 0 spots).
- **Consecuencia:** ninguna negativa — cambio puramente de presentación en el
  frontend, no toca la generación real de `Incidencia` en el backend (que sigue sin
  crear una para días nuevos, correctamente).
- **Verificado:** reproducido primero con un script de depuración ad hoc (confirmando
  que el panel mostraba 0 bonificaciones con un día nuevo de 2 spots, antes del fix) y
  luego con una prueba de regresión nueva en `RealesForm.test.tsx` (18/18 en verde) que
  confirma "1 bonificación(es)", "+$1,600.00" de impacto neto y "Reales 12" (10
  existentes + 2 del día nuevo) tras cargar un layout con un día nuevo de 2 spots.
  Suite completa de `ordenes` en verde (208/208, mismos 4 errores de red preexistentes
  sin relación), `tsc`/`eslint` limpios.

### ADR-161 — El panel de Orden de Transmisión nunca mostraba el historial de cambios de tarifa (el backend sí lo registraba)

> Renumerado de ADR-159 a ADR-161 por la misma razón que ADR-160 arriba (código ya
> escrito con ADR-161 antes de saber que esta rama se iba a fusionar con
> `fix/catalogos-correcciones-f0`).

- **Estado:** aceptada · **Fecha:** 2026-10-05 (F1, petición del usuario: "otro bug que
  encontré es que no se está registrando el log de la pantalla de órdenes de
  transmisión lo verifiqué cuando hice un cambio en la tarifa y me pidió el motivo lo
  coloqué y al guardar no se registró en el detalle ningún log de los cambios").
- **Contexto:** `OrdenEstacionService._auditar_precio_spot_si_difiere` (ADR-102) SÍ
  escribe en `LogCambioParametro` cuando `precio_spot` no coincide con la tarifa
  sugerida del catálogo y el usuario captura `motivo_cambio_tarifa` — el endpoint
  `GET /ordenes/estaciones/{id}/historial-tarifa` (mismo shape que
  `GET /catalogos/tarifas/{id}/historial`) ya existía y funcionaba. El bug NO estaba en
  el backend: `OrdenEstacionDetailPanel.tsx` simplemente NUNCA llamaba ese endpoint ni
  mostraba una sección "Historial de cambios" — a diferencia del panel de detalle de
  Tarifas, que sí la tiene (`useHistorialTarifa`). El usuario entraba el motivo, el
  backend lo auditaba correctamente, pero no había ningún lugar en pantalla donde
  verlo.
- **Decisión:** se agrega `listarHistorialTarifaOrdenEstacionApi()` en
  `adapters/escrituraApi.ts` (mismo tipo `HistorialCambio` que ya usa Tarifa, sin DTO
  propio — el shape del backend ya coincide exactamente) y una sección "Historial de
  cambios de tarifa" en `OrdenEstacionDetailPanel.tsx`, justo debajo de la nota de
  "Tarifa de referencia (catálogo...)" — mismo patrón visual (`rel-item`/`rel-name`/
  `rel-sub`) que ya usa `TarifaCatalogPage.tsx`. Se carga con un `useEffect` igual al ya
  existente para `envios` (historial de correos), con el mismo `.catch(() => {})`
  silencioso si falla.
- **Consecuencia:** ninguna negativa — solo agrega una lectura más al abrir el panel;
  no cambia nada de la lógica de auditoría del backend, que ya funcionaba bien.
- **Verificado:** `tsc`/`eslint` limpios; `OrdenEstacionDetailPanel.test.tsx` (12/12) y
  `RealesForm.test.tsx` (18/18) en verde sin cambios de comportamiento. En el momento de
  escribir este ADR no se pudo probar en vivo contra el backend real: la BD de
  desarrollo (`backend/dev_ordenes.db`, un archivo SQLite fuera de git) se comparte
  entre ramas, y había quedado en el esquema de `fix/catalogos-correcciones-f0` (que le
  quitó `tipo_senal` a `tarifa_plaza`, ver ADR-158 arriba) mientras esta rama todavía
  esperaba esa columna. Resuelto en el mismo commit que fusiona ambas ramas (ver nota al
  final de ADR-159 arriba): con el código de ADR-158/159 ya presente en esta rama,
  `alembic upgrade head` vuelve a ubicar la migración y la base queda sincronizada sin
  necesidad de tocarla a mano.

### ADR-162 — El historial de cambios de tarifa duplicaba registros: pedía motivo en CADA edición, aunque el precio no hubiera cambiado

- **Estado:** aceptada · **Fecha:** 2026-10-06 (F1, petición del usuario, con captura de
  pantalla del panel "Historial de cambios de tarifa" de ADR-161 mostrando varias
  entradas idénticas: "cuando editamos una orden de transmisión si se modificó la
  tarifa te pide el motivo pero cada vez que la editas te está pidiendo poner el motivo
  aunque ya lo hayas hecho previamente por eso ya hay varios logs").
- **Contexto:** `_auditar_precio_spot_si_difiere` (ADR-102) comparaba `precio_spot`
  ÚNICAMENTE contra la tarifa sugerida del catálogo (`tarifa.tarifa_neta`), nunca contra
  el `precio_spot` que la OE ya tenía guardado. Así, una OE cuyo precio se apartó del
  catálogo A PROPÓSITO (con su motivo ya capturado y auditado una vez) volvía a exigir
  motivo y a generar un registro nuevo en `LogCambioParametro` en CUALQUIER guardado
  posterior, aunque el usuario solo estuviera corrigiendo días/observaciones sin tocar
  el precio. El frontend (`OrdenEstacionForm.tsx`) tenía el mismo problema: `tarifaDivergente`
  también comparaba solo contra el catálogo.
- **Decisión:** se agrega el parámetro `precio_spot_anterior` a
  `_auditar_precio_spot_si_difiere` — el valor de `obj.precio_spot` ya persistido,
  capturado ANTES de sobrescribirlo en `update()` (`None` en `create()`, donde no aplica).
  Si `precio_spot == precio_spot_anterior` (sin cambio real desde el último guardado), la
  función regresa de inmediato: no pide motivo ni audita, sin importar si sigue sin
  coincidir con el catálogo — esa divergencia ya quedó justificada antes. En el
  frontend, `tarifaDivergente` ahora exige `(!isEdit || precio !== oe.precio_spot)`
  además de diferir del catálogo, con el mismo criterio.
- **Consecuencia:** ninguna negativa — un cambio REAL de `precio_spot` (a cualquier otro
  valor, incluso si también diverge del catálogo) sigue exigiendo motivo y generando su
  propio registro de auditoría, como debe ser. Los registros duplicados que ya existan
  en bases previas NO se borran (la bitácora de auditoría no se edita retroactivamente)
  — solo se evita que se sigan generando hacia adelante.
- **Verificado:** backend, 2 pruebas nuevas en `test_f1_05_ordenes_escritura.py`
  (`test_editar_oe_sin_cambiar_precio_no_vuelve_a_exigir_motivo_ni_audita`,
  `test_editar_oe_cambia_precio_de_nuevo_exige_motivo_y_audita_otra_vez`) — suite
  completa 695/695 en verde. Frontend, 2 pruebas nuevas en `OrdenEstacionForm.test.tsx`
  (ADR-162) — 27/27 en verde en ese archivo; `tsc`/`eslint` limpios en todo el repo.

### ADR-163 — El catálogo "DuracionSpotCatalogo" (F0-06) se renombra a "Producto Duración" en pantalla

- **Estado:** aceptada · **Fecha:** 2026-10-06 (F0, petición del usuario: "vamos a
  corregir el nuevo catalogo que hicimos Duración de Spots ahora renómbralo como
  Producto Duración").
- **Contexto:** solo cambia el texto visible al usuario (entrada de menú y título de la
  pantalla); el catálogo sigue siendo NUEVO y aislado (ADR-159), sin usarse todavía en
  ninguna otra pantalla.
- **Decisión:** se renombran las 2 cadenas visibles — `catalogRegistry.tsx` (`label:
  "Duración de Spots"` → `"Producto Duración"`) y el `cat-title` de
  `DuracionSpotCatalogPage.tsx`. Se deja SIN TOCAR el nombre técnico interno
  (`DuracionSpotCatalogo`/`duracion_spot_catalogo`: clase, tabla, módulo, rutas de
  archivo, endpoint `/catalogos/duraciones-spot`) — es un identificador interno, no
  texto de usuario, y renombrarlo implicaría una migración de Alembic (rename de tabla)
  sin ningún beneficio real.
- **Consecuencia:** ninguna negativa — cambio puramente cosmético, sin tocar backend,
  esquema ni rutas.
- **Verificado:** `tsc`/`eslint` limpios; no hay pruebas (de frontend ni backend) que
  dependieran del texto anterior "Duración de Spots" (confirmado por búsqueda global).

### ADR-164 — El campo "Producto" del catálogo "Producto Duración" deja de ser un selector fijo y pasa a texto libre

- **Estado:** aceptada · **Fecha:** 2026-10-06 (F0, petición del usuario: "vamos a
  modificar el catalogo ahora ya va ser diferente... el campo producto ya no es un
  selector ahora deberá permitir darlo de alta como un input").
- **Contexto:** `producto` reusaba el CHECK/enum `ProductoTarifa` de `tarifa.py`
  (`spot`/`mencion`/`control_remoto`/`patrocinio`, ADR-159) — el mismo catálogo cuyo
  propósito explícito era poder "ir agregando más" sin migración quedaba, en los hechos,
  tan cerrado como el enum de duración que lo originó. El usuario pidió soltar también
  esta restricción.
- **Decisión:**
  - Backend (`duracion_spot_catalogo.py`): se quita el `CheckConstraint` de `producto` y
    el import de `ProductoTarifa`; la columna pasa de `Unicode(20)` a `Unicode(60)`
    (mismo ancho que `descripcion_duracion`) y los 3 schemas (`Create`/`Update`/`Read`)
    cambian de `producto: ProductoTarifa` a `producto: str` (`min_length=1,
    max_length=60`). Migración `d4cf0a32e875` (dialecto SQLite vía `batch_alter_table`,
    SQL Server vía `op.drop_constraint`/`op.alter_column`, con `downgrade` simétrico que
    recrea el CHECK original) — probada con roundtrip `upgrade → downgrade → upgrade`
    sobre la BD compartida de desarrollo.
  - El criterio "sin duplicado" (`_verificar_sin_duplicado`) ahora compara `producto`
    case-insensitive también (antes solo `descripcion_duracion` lo era — `producto` no
    lo necesitaba porque el enum ya fijaba la forma exacta). Se normaliza (`_normaliza_texto`,
    renombrada de `_normaliza_descripcion`) en ambos campos antes de guardar.
  - Frontend (`DuracionSpotForm.tsx`): el `<select>` de Producto con `PRODUCTO_OPCIONES`
    se reemplaza por un `<input>` de texto libre; Zod cambia de
    `z.enum([...])` a `z.string().trim().min(1).max(60)`. `types.ts` cambia
    `producto: ProductoTarifa` a `producto: string` en los 3 tipos.
    `DuracionSpotCatalogPage.tsx` quita `productoLabel()`/`PRODUCTO_OPCIONES` (ya
    innecesarios) y muestra `producto` tal cual se capturó, tanto en la tabla como en el
    panel de detalle.
- **Consecuencia:** ninguna negativa — el catálogo sigue sin conectarse a ninguna otra
  pantalla (ADR-159); cualquier valor de `producto` ya capturado con el enum anterior
  (`spot`/`mencion`/`control_remoto`/`patrocinio`) sigue siendo válido, solo deja de ser
  la única opción.
- **Verificado:** backend, pruebas actualizadas en `test_f0_06_duracion_spot_catalogo.py`
  — se reemplaza `test_producto_invalido_rechazado` (ya no aplica: cualquier texto es
  válido) por `test_producto_es_texto_libre_acepta_valor_nuevo`,
  `test_producto_vacio_rechazado` y `test_producto_mismo_con_distinta_capitalizacion_si_duplica`
  (13/13 en ese archivo); suite completa en verde. `tsc`/`eslint` limpios.

### ADR-165 — "Descripción de la duración" del catálogo "Producto Duración" pasa a ser opcional (default "sin resultado")

- **Estado:** aceptada · **Fecha:** 2026-10-06 (F0, petición del usuario: "para los
  productos como Mención y los Otros... podemos definirle el valor sin resultado...
  debes permitirme que si solo se captura el producto y no capturo su descripción que
  automáticamente le ponga por default sin resultado eso equivaldría a nulo").
- **Contexto:** hasta ahora `descripcion_duracion` era obligatoria (`min_length=1`). El
  usuario quiere poder dar de alta un producto SIN una duración real asociada (p.ej.
  Mención, donde no siempre aplica una duración) sin tener que escribir algo a mano cada
  vez — y que ese "vacío" se reconozca de forma consistente en toda la app.
- **Decisión:** `descripcion_duracion` pasa a opcional en `Create` (`default=""`) y se
  relaja en `Update` (ya no `min_length=1`, puede limpiarse a `""`). En el servicio, tras
  normalizar espacios, una descripción vacía se reemplaza por el literal `SIN_RESULTADO`
  (constante `"sin resultado"`, exportada desde `duracion_spot_catalogo.py` para que otros
  módulos la puedan importar y compararla sin repetir el literal a mano). Aplica igual en
  alta y en edición. El frontend (`DuracionSpotForm.tsx`) deja de exigir el campo y
  muestra una nota explicando el default.
- **Consecuencia:** ninguna negativa — "sin resultado" es, para este catálogo, un valor
  tan válido como cualquier otro (participa igual en la regla de "sin duplicado" por
  producto+descripción). Su único efecto especial vive FUERA de este catálogo: ver
  ADR-166 (Tarifa lo rechaza como duración válida).
- **Verificado:** backend, 3 pruebas nuevas en `test_f0_06_duracion_spot_catalogo.py`
  (`test_descripcion_vacia_default_sin_resultado`,
  `test_descripcion_omitida_tambien_default_sin_resultado`,
  `test_update_limpia_descripcion_a_sin_resultado`) — 15/15 en ese archivo.

### ADR-166 — La pantalla de Tarifas conecta "Producto" y "Duración" al catálogo "Producto Duración" (en vez de un selector fijo)

- **Estado:** aceptada · **Fecha:** 2026-10-06 (F0, petición del usuario: "vamos a
  trabajar de aquí en adelante con ese catálogo y lo vamos a ir agregando en donde usemos
  la parte de spots... comencemos con la pantalla de tarifas... aquí se va a pintar el
  valor de Producto de nuestro Catálogo de Productos Duración. cuando seleccione el
  usuario el Producto deberá actualizar el otro combo Duración... para el catálogo de
  tarifa si el usuario seleccionó el producto y solo viene como valor en la duración sin
  resultado que mande un mensaje... y no debe permitir guardar la tarifa").
- **Contexto:** `TarifaPlaza.producto`/`duracion_spot` eran los CHECK/enum cerrados
  `ProductoTarifa`/`DuracionSpot` (`spot|mencion|control_remoto|patrocinio` /
  `20s|30s|60s`). El usuario quiere que Tarifa capture estos dos campos eligiéndolos del
  catálogo nuevo (ADR-159/164/165) en vez de una lista fija — así se puede dar de alta
  "Producto Duración" nuevos sin tocar código, y Tarifa los aprovecha de inmediato.
  Explícito: Órdenes (`OrdenEstacionForm.tsx`) se queda con su selector fijo por ahora, es
  una petición futura separada.
- **Decisión:**
  - Backend (`tarifa.py`): se quitan los `CheckConstraint` de `duracion_spot`/`producto`
    y ambas columnas se ensanchan de `Unicode(10)`/`Unicode(20)` a `Unicode(60)` (mismo
    ancho que el catálogo) — migración `f4c9c5db55eb` (SQLite vía `batch_alter_table`
    recomponiendo también el índice `ix_tarifa_plaza_combo`, SQL Server vía
    `op.drop_constraint`/`op.alter_column`; `downgrade` simétrico). Los schemas
    (`Create`/`Update`/`Read`/`TarifaListParams`, + los query params del router) cambian
    de los enums a `str`. La clase `ProductoTarifa` (`StrEnum`) NO se borra — sigue
    viviendo en `tarifa.py` porque `orden_estacion.py` la sigue usando para su propio
    schema (`producto_tarifa`), sin cambios ahí.
  - Nueva regla propia de Tarifa (no del catálogo): `_verificar_duracion_no_sin_resultado`
    rechaza (`DomainError`) un `duracion_spot` igual a `SIN_RESULTADO` (case-insensitive),
    tanto en alta como en edición — el mensaje le dice al usuario que vaya al catálogo
    Producto Duración a dar de alta una duración real. Se importa `SIN_RESULTADO` desde
    `duracion_spot_catalogo.py` (mismo literal, una sola fuente de verdad).
  - Frontend (`TarifaForm.tsx`): el select de Producto se llena con los `producto`
    distintos y activos del catálogo (`useDuracionesSpot().useList(...)`); al elegir uno
    (`onChange` limpia `duracion_spot`), el select de Duración se llena con las
    `descripcion_duracion` de ESE producto, EXCLUYENDO "sin resultado" — nunca aparece
    como opción seleccionable ahí. Si la lista resultante queda vacía, se reemplaza el
    select por un banner de error y se bloquea el envío (`submit` regresa temprano, mismo
    patrón que la validación de motivo de ADR-099). Respaldo: al editar una tarifa cuya
    combinación todavía no esté en el catálogo, su valor original se agrega igual como
    opción (para no romper la edición de datos previos a esta conexión).
- **Consecuencia:** conocida y aceptada por el usuario — mientras Órdenes no se conecte
  también a este catálogo (petición futura), cualquier producto/duración NUEVO capturado
  solo en Tarifa no será "sugerido" ahí (`_tarifa_sugerida`, `orden_estacion.py` sigue
  comparando contra los valores que su propio selector fijo puede producir). Ninguna
  tarifa ya existente se ve afectada: sus valores (el enum anterior) siguen siendo
  cadenas válidas.
- **Verificado:** backend — `test_f0_02_tarifas.py` actualizado: se reemplazan
  `test_duracion_spot_invalida_rechazada`/`test_producto_invalido_rechazado` (ya no
  aplican, no hay "valor inválido" con texto libre) por
  `test_duracion_spot_y_producto_aceptan_texto_libre`,
  `test_duracion_spot_vacia_rechazada`, `test_producto_vacio_rechazado` y 3 pruebas
  nuevas de "sin resultado" (alta, case-insensitive, edición) — 36/36 en ese archivo;
  suite completa 703/703. Frontend: `tsc`/`eslint` limpios (0 errores); suite de
  `ordenes`+`catalogos` 210/210 (mismo ruido de red preexistente sin relación).

### ADR-167 — "Orden de Servicio" (OrdenCliente) conecta "Producto" y "Duración" al catálogo "Producto Duración" — SIN obligar a capturar una duración real

- **Estado:** aceptada · **Fecha:** 2026-10-06 (F1, petición del usuario: "ese mismo
  catálogo Producto Duración lo vamos a ocupar en algunas pantallas más comenzando con la
  pantalla de Orden de Servicio... en la sección Campaña y Montos... debemos agregar como
  primer filtro el Producto una vez seleccionado el Producto deberá habilitar el combo de
  Duración... en esta fase no estamos obligados a seleccionar una duración... si el
  usuario selecciona Producto = Mención se habilita la Duración... como Mención no tiene
  un horario debe quedar el componente como seleccione... y debe permitir seguir
  capturando la información").
- **Contexto:** `OrdenCliente.duracion_spot` (36 campos de la spec BD v2 + extensiones
  aditivas) era CHECK/enum cerrado (`20s|30s|60s`) y obligatorio — no existía ningún
  campo "Producto" (spot/mención/etc.) a nivel de OrdenCliente, solo `producto` (la
  "Campaña", texto libre de la descripción de la campaña — nombre YA ocupado, sin
  relación con este concepto). El usuario pidió el mismo patrón Producto→Duración de
  Tarifa (ADR-166), pero con una diferencia clave: en Tarifa es obligatorio tener una
  duración real; aquí NO — un producto como Mención puede quedarse sin ninguna duración
  capturada, y eso no debe impedir seguir llenando el resto del formulario.
- **Decisión:**
  - Nombre del campo nuevo: `producto_tarifa` (decisión tomada con el usuario — mismo
    nombre que ya usa `OrdenEstacion` para este concepto, ADR-102; evita el choque con
    `OrdenCliente.producto`).
  - Backend (`orden_cliente.py`): se quita el `CheckConstraint` `ck_orden_cliente_duracion_spot`;
    `duracion_spot` pasa de `Unicode(10)` NOT NULL a `Unicode(60)` NULLABLE (decisión
    tomada con el usuario: columna nullable de verdad, no un literal `SIN_RESULTADO`
    fuera de su catálogo de origen); se agrega `producto_tarifa` (`Unicode(60)`
    NULLABLE, nuevo — fuera de la spec BD v2, mismo criterio que `TarifaPlaza.producto`,
    ADR-097). Migración `94ad93d7c96d` (SQLite vía `batch_alter_table`, SQL Server vía
    `op.drop_constraint`/`op.alter_column`/`op.add_column`; `downgrade` simétrico) —
    probada con roundtrip upgrade→downgrade→upgrade. Ninguna validación de dominio
    bloquea "sin resultado" aquí (a diferencia de Tarifa, ADR-166) — es un valor tan
    válido como cualquier otro para `duracion_spot`.
  - Frontend (`OrdenClienteForm.tsx`): mismo patrón de `TarifaForm.tsx` — el select de
    Producto se llena con los `producto` distintos y activos del catálogo
    `DuracionSpotCatalogo`; al elegir uno (`onChange` limpia Duración), el select de
    Duración se llena con las `descripcion_duracion` de ESE producto, EXCLUYENDO
    siempre "sin resultado" (nunca aparece como opción, igual que en Tarifa). A
    diferencia de Tarifa: si la lista de duraciones reales queda vacía, el select
    simplemente se deshabilita con el texto "Sin duración capturada para este
    producto" — NO hay banner de error ni bloqueo del envío; ambos campos son
    opcionales en el schema de Zod. Layout (petición del usuario): Producto y Duración
    en una sola fila (`r2`), y Total de spots/Spots bonificables/Precio unitario en su
    propia fila (`r3`) — antes los 4 campos (Duración + esos 3) vivían en una sola fila
    de 4 columnas (`r4`).
- **Consecuencia:** ninguna negativa — mismo impacto conocido que ADR-166: mientras
  `OrdenEstacionForm.tsx` no se conecte también al catálogo (petición futura), un
  producto/duración nuevo capturado solo aquí no tiene ningún efecto aguas abajo (ADR-106
  ya desconectó la herencia de `duracion_spot` de OrdenCliente a OrdenEstacion, así que
  esta columna es puramente informativa a nivel de campaña — no hay ningún cálculo ni
  `_tarifa_sugerida` que dependa de ella).
- **Verificado:** backend, 3 pruebas nuevas en `test_f1_05_ordenes_escritura.py`
  (`test_crear_oc_acepta_producto_tarifa_y_duracion_texto_libre`,
  `test_crear_oc_acepta_duracion_sin_resultado`, y una de `producto_tarifa` opcional —
  **renombrada/ajustada en ADR-168**, ver ahí) — suite completa 706/706 en su momento.
  Frontend, 3 pruebas nuevas en `OrdenClienteForm.test.tsx` (mock del catálogo con un
  producto con duraciones reales y uno solo con "sin resultado") — 37/37 en ese archivo;
  `tsc`/`eslint` limpios; suite de `ordenes`+`catalogos` 213/213 (mismo ruido de red
  preexistente).

### ADR-168 — "Producto" pasa a ser obligatorio en "Orden de Servicio": habilita Total de spots/Spots bonificables/Precio unitario y bloquea el guardado sin él

- **Estado:** aceptada · **Fecha:** 2026-10-06 (F1, petición del usuario, probando en vivo
  la pantalla recién conectada de ADR-167: "para poder capturar Duración (este campo se
  habilitará solo si el producto tiene capturado descripción si no tiene... que se quede
  inhabilitado solo con el valor seleccione pero nosotros sabemos que viene nulo),
  entonces Total de Spots, Spots Bonificables, Precio Unitario se deben ir habilitando
  hasta que se seleccione un producto si no no debe dejar guardar la orden de servicio").
- **Contexto:** ADR-167 dejó `producto_tarifa` y `duracion_spot` ambos opcionales, sin
  ningún campo que dependiera de la elección del producto. El usuario, al probarlo,
  confirmó que el comportamiento de Duración (deshabilitada, "Selecciona…", `null` por
  dentro, cuando el producto solo tiene "sin resultado" en el catálogo) es el correcto —
  pero pidió una regla nueva: Producto en sí SÍ debe ser obligatorio, y debe gatear el
  resto de "Campaña y montos" (Total de spots, Spots bonificables, Precio unitario), que
  antes se podían capturar sin haber elegido nada.
- **Decisión:**
  - Backend (`orden_cliente.py`): `OrdenClienteCreate.producto_tarifa` pasa de opcional
    (`str | None`) a obligatorio (`str`, `min_length=1`) — mismo criterio "requerido solo
    al CREAR, opcional en Update" que ya usa `OrdenEstacion.producto_tarifa` (ADR-106).
    `duracion_spot` sigue sin cambios (opcional, puede quedar `None`). La columna de BD
    (`producto_tarifa`, nullable desde ADR-167) NO se vuelve `NOT NULL` — forzarlo habría
    exigido decidir un valor de relleno (backfill) para filas ya existentes con el campo
    vacío (p.ej. la propia orden de prueba de ADR-167), algo que no corresponde inventar;
    la obligatoriedad vive solo en el schema de alta (capa de aplicación).
  - Frontend (`OrdenClienteForm.tsx`): el campo Zod `producto_tarifa` pasa de
    `.optional()` a `.min(1, "Selecciona un producto.")`; su etiqueta se marca
    `fl-required`. Los 3 campos (`total_spots`, `cantidad_spots_bonificables`,
    `precio_unitario`) se deshabilitan (`disabled`) mientras `producto_tarifa` esté vacío
    — se habilitan en cuanto se elige cualquier producto del catálogo.
- **Consecuencia:** ninguna negativa — las pruebas de fixtures compartidas
  (`_oc_payload` en 9 archivos de prueba de backend, `makeOC`/`makeOCInput` en frontend)
  necesitaron un `producto_tarifa="spot"` explícito en su base, igual que ya tenían
  `duracion_spot="30s"` — ningún comportamiento de negocio distinto al descrito aquí.
- **Verificado:** backend — `test_crear_oc_sin_producto_tarifa_rechazado` (nueva,
  `ValidationError` si se omite) y `test_crear_oc_sin_duracion_spot` (nueva, confirma que
  SOLO `duracion_spot` se puede omitir) reemplazan la prueba de ADR-167 que aceptaba
  omitir ambos; suite completa 707/707 (707 por los ajustes de fixtures en los 9 archivos
  afectados, sin pruebas de más ni de menos en términos netos de este ADR). Frontend, 2
  pruebas nuevas en `OrdenClienteForm.test.tsx` (campos deshabilitados sin producto +
  bloqueo de Guardar con el mensaje exacto; habilitados al elegir uno) — 39/39 en ese
  archivo; `tsc`/`eslint` limpios.

### ADR-169 — "Orden de Transmisión" (OrdenEstacion) conecta "Producto" y "Duración" al catálogo "Producto Duración"

- **Estado:** aceptada · **Fecha:** 2026-10-06 (F1, petición del usuario, tras probar
  ADR-167/168 en "Orden de Servicio": "ahora vamos a aplicar la misma funcionalidad en la
  pantalla Orden de Transmisión. Primero debe seleccionar el Producto para que se
  habilite Duración siempre y cuando haya valores, en caso de que no haya (sin
  resultados) se queda inhabilitado... pero sí me debe dejar meter tarifa y llenar los
  otros campos. Ojo si selecciono por ejemplo Spot y 20 y ese valor ya fue configurado en
  Tarifas debe traerme el valor de la tarifa, esa lógica debe seguir funcionando igual").
- **Contexto:** `OrdenEstacion.producto_tarifa`/`duracion_spot` (ADR-102/106) eran los
  mismos CHECK/enum cerrados de Tarifa (`spot|mencion|control_remoto|patrocinio` /
  `20s|30s|60s`) — `producto_tarifa` ya era NULLABLE y obligatorio solo al crear;
  `duracion_spot` era NOT NULL y también obligatorio al crear. El usuario pidió el mismo
  patrón Producto→Duración ya usado en Tarifa (ADR-166) y OrdenCliente (ADR-167), con la
  regla de OrdenCliente para Duración (opcional, no bloquea) pero SIN relajar
  `producto_tarifa` (ya era obligatorio al crear, sigue siéndolo) — y, crítico, sin tocar
  en nada la lógica de sugerencia de tarifa ya existente (`_tarifa_sugerida`/
  `tarifaReferencia`).
- **Decisión:**
  - Backend (`orden_estacion.py`): se quitan los `CheckConstraint`
    `ck_orden_estacion_duracion_spot` y `ck_orden_estacion_producto_tarifa`; ambas
    columnas se ensanchan a `Unicode(60)` y `duracion_spot` se vuelve NULLABLE (antes NOT
    NULL) — migración `1531edf8c6dc` (SQLite vía `batch_alter_table`, SQL Server vía
    `op.drop_constraint`/`op.alter_column`; `downgrade` simétrico), probada con roundtrip
    upgrade→downgrade→upgrade. `OrdenEstacionCreate.producto_tarifa` sigue `str`
    obligatorio (sin cambio); `duracion_spot` pasa de `DuracionSpot` (enum, obligatorio) a
    `str | None` (opcional). `_tarifa_sugerida()` ahora acepta `duracion_spot: str | None`
    y regresa `None` de inmediato si viene vacío (mismo criterio que ya tenía para
    `producto_tarifa is None`) — sin tarifa sugerida, `precio_spot` sigue siendo 100%
    libre, igual que siempre. La búsqueda en sí (`existe_duplicado_activo`, comparación de
    texto exacta contra `TarifaPlaza`) NO cambia: ya funcionaba con cualquier string desde
    ADR-166, así que un producto/duración MÁS ALLÁ del enum anterior (p.ej. "Jingle
    promocional"/"15") encuentra su tarifa sembrada exactamente igual que "spot"/"20s".
  - Frontend (`OrdenEstacionForm.tsx`): mismo patrón ya usado en `TarifaForm.tsx`/
    `OrdenClienteForm.tsx` — el select de Producto se llena con los valores distintos y
    activos del catálogo `DuracionSpotCatalogo`; al elegir uno (`onChange` limpia
    Duración), el select de Duración se llena con las `descripcion_duracion` de ESE
    producto, excluyendo siempre "sin resultado". Si la lista de duraciones reales queda
    vacía, el select de Duración se deshabilita con el mismo texto ya usado en
    OrdenCliente ("Sin duración capturada para este producto") — SIN bloquear nada: la
    sección "Tarifa por spot" (antes gateada por `isEdit || duracionSpot`) ahora se
    habilita con `isEdit || productoTarifa`, así que basta elegir el Producto para poder
    teclear la tarifa y seguir llenando el resto del formulario. Se quitó la validación
    `if (!isEdit && !duracionSpot) errores.push("Selecciona la duración.")` — Duración ya
    no es obligatoria, ni siquiera al crear. `tarifaReferencia()`
    (`state/catalogosCache.ts`) y `TarifaRef.producto` se ensanchan de `ProductoTarifa` a
    `string` (ya hacía falta desde ADR-166, no se había ajustado la firma todavía). Los
    tipos `ProductoTarifa`/`DuracionSpot` de `ordenes/types.ts` se eliminan por completo
    (quedaron sin ningún uso real en el módulo).
- **Consecuencia:** ninguna negativa — la sugerencia de tarifa activa para una
  combinación YA existente (p.ej. "spot"/"30s" sembrada antes de este ADR) sigue
  funcionando exactamente igual; el único cambio de comportamiento es que ahora también
  funciona para combinaciones nuevas más allá del enum anterior, y que Duración dejó de
  ser obligatoria.
- **Verificado:** backend, 3 pruebas nuevas en `test_f1_05_ordenes_escritura.py`
  (`test_crear_oe_sin_duracion_spot_no_truena_ni_sugiere_tarifa`,
  `test_crear_oe_producto_y_duracion_texto_libre_coincide_con_tarifa_sembrada`,
  `test_crear_oe_producto_y_duracion_texto_libre_precio_distinto_exige_motivo`) — suite
  completa 710/710. Frontend, 2 pruebas nuevas en `OrdenEstacionForm.test.tsx` (producto
  con solo "sin resultado" no bloquea captura/guardado; producto/duración texto libre
  coincide con una tarifa sembrada y autocarga igual que antes) — 29/29 en ese archivo;
  se agregó `QueryClientProvider` a los `render()` de `OrdenEstacionForm.test.tsx` y
  `OrdenEstacionListPage.test.tsx` (el formulario ahora usa react-query para el catálogo,
  antes no lo necesitaba) y un mock del catálogo en ambos; `tsc`/`eslint` limpios; suite
  de `ordenes`+`catalogos` 217/217.

### ADR-170 — Cambiar de Producto o Duración en "Orden de Transmisión" ahora SIEMPRE limpia la tarifa (reemplaza el criterio de ADR-115 para este flujo)

- **Estado:** aceptada · **Fecha:** 2026-10-07 (F1, petición del usuario: "cuando
  selecciono el producto ejemplo Spot y me carga la duración ej. 20 me trae su tarifa
  pero si edito la tarifa y luego cambio de duración a ej. 30 no está limpiando el campo
  tarifa, permite que se quede lo que coloqué y me ponga la tarifa que se trae si tiene...
  lo mismo cuando cambio de producto: cada vez que cambie que limpie el campo tarifa y si
  tiene tarifa configurada que la coloque").
- **Contexto:** ADR-115 había fijado el criterio opuesto para un caso distinto: "un
  precio ya tecleado a mano NO se borra al cambiar a una duración sin tarifa" — pensado
  para no perder una captura manual legítima al simplemente explorar otra duración sin
  querer. Probado en vivo, el usuario encontró que ese criterio es exactamente el
  problema: al cambiar de Producto o Duración DESPUÉS de haber editado la tarifa a mano,
  el campo se quedaba con el valor editado en vez de limpiarse y, si aplica, recargar la
  tarifa de la NUEVA combinación — confuso, porque parece que esa tarifa vieja sigue
  aplicando a la combinación nueva.
- **Decisión:** los `onChange` de los selects de Producto y Duración
  (`OrdenEstacionForm.tsx`) ahora llaman `setPrecioSpot("")` explícitamente, ADEMÁS de
  actualizar el producto/duración elegidos (Producto además limpia Duración, como ya
  hacía). Esto ocurre ANTES de que corra el efecto que autocarga la tarifa sugerida
  (`tarifaSugerida`, sin cambios) — como el campo ya está vacío para cuando ese efecto
  corre, su propia lógica de "no pisar un valor no vacío" simplemente carga la tarifa de
  la nueva combinación (o deja el campo vacío si no hay ninguna), sin importar si el
  valor anterior era tecleado a mano o una sugerencia previa. El efecto en sí NO cambió —
  sigue siendo necesario para el caso de editar una OE existente (no pisar
  `oe.precio_spot` ya guardado al montar el formulario).
- **Consecuencia:** el criterio de ADR-115 (preservar un precio tecleado a mano al
  cambiar de combinación) queda SUPERADO específicamente para los cambios de Producto/
  Duración — ya no aplica ahí. Sigue aplicando tal cual para cualquier otro caso donde
  `tarifaSugerida` no cambie por una acción directa del usuario sobre esos dos selects
  (p.ej. el precio ya guardado de una OE al editar, que no se pisa al montar el
  formulario).
- **Verificado:** frontend — se reemplaza
  `test_... un precio tecleado a mano NO se borra al cambiar a una duración sin tarifa`
  (ADR-115, ya no aplica) por dos pruebas nuevas en `OrdenEstacionForm.test.tsx`: cambiar
  de Duración limpia un precio tecleado a mano y recarga la tarifa de la nueva duración
  si existe; cambiar de Producto limpia un precio tecleado a mano. 30/30 en ese archivo;
  `tsc`/`eslint` limpios; suite de `ordenes`+`catalogos` 218/218.

### ADR-171 — Se eliminan los enums `DuracionSpot`/`ProductoTarifa` y sus equivalentes en frontend (sin uso real tras ADR-166/167/168/169)

- **Estado:** aceptada · **Fecha:** 2026-10-07 (F0/F1, petición del usuario: "si los
  ENUMS YA NO SE OCUPAN EN NINGUN LADO QUITALOS NO DEBERIA DAR ERRORES EN NINGUN LADO").
- **Contexto:** antes de ADR-166/167/168/169, el enum `DuracionSpot` (`app/shared/
  enums.py`) y el enum `ProductoTarifa` (`app/modules/catalogos/tarifa.py`) eran la
  fuente cerrada de valores para Producto/Duración en Tarifa, OrdenCliente y
  OrdenEstacion. Con las 3 pantallas conectadas al catálogo `DuracionSpotCatalogo`
  (texto libre), los campos `producto`/`duracion_spot`/`producto_tarifa` ya viajan como
  `str` de punta a punta — los enums y sus listas de opciones fijas en frontend quedaron
  sin ningún consumidor real, solo mencionados en comentarios/docstrings históricos.
  Auditoría previa (research, petición del usuario: "revisa en qué otras pantallas
  manejan duración de spot") confirmó que ninguna pantalla de producción seguía
  usándolos.
- **Decisión:** se confirma por grep cero usos reales (imports/referencias fuera de
  comentarios) antes de borrar, y se elimina:
  - Backend: `app/shared/enums.py` (archivo completo, solo contenía `DuracionSpot`) y la
    clase `ProductoTarifa` + el import `from enum import StrEnum` de
    `app/modules/catalogos/tarifa.py`. Único consumidor real (`test_f0_02_tarifas.py`)
    se ajusta a strings planos (`producto="spot"`, `duracion_spot="30s"`, etc.) en vez de
    `ProductoTarifa.SPOT`/`DuracionSpot.S30`.
  - Frontend: en `catalogos/tarifa/types.ts` se eliminan los tipos `DuracionSpot`/
    `ProductoTarifa` y las constantes `DURACION_SPOT_OPCIONES`/`PRODUCTO_OPCIONES`
    (`TarifaPlaza`/`Create`/`Update` ya eran `string` desde ADR-166, sin cambio). Sus 2
    consumidores de solo lectura se simplifican para mostrar el valor crudo en vez de
    buscar su label: `TarifaCatalogPage.tsx` (quita `duracionLabel`/`productoLabel`) y
    `OrdenEstacionDetailPanel.tsx` (quita `etiquetaProducto`/`etiquetaDuracion`). No
    hubo que tocar `OrdenEstacionForm.tsx`/`OrdenClienteForm.tsx`/`ordenes/types.ts`: ya
    habían dejado de importar estas constantes desde ADR-167/168/169.
  - Los comentarios/docstrings de ADRs anteriores que mencionan `DuracionSpot`/
    `ProductoTarifa` por nombre (ADR-097, ADR-159, ADR-163, ADR-166...) se dejan
    intactos: documentan lo que EXISTÍA en ese momento, son historia, no código vivo.
- **Consecuencia:** ninguna negativa — los 3 formularios y las 2 pantallas de solo
  lectura siguen mostrando exactamente los mismos valores (ahora como `string` crudo en
  vez de via label-lookup, que de cualquier forma ya eran los mismos textos del
  catálogo). Menos código muerto que mantener sincronizado con el catálogo.
- **Verificado:** backend, suite completa 710/710 (antes 707, +3 de ADR-169/170),
  `py_compile` limpio en los 2 archivos tocados. Frontend, `tsc --noEmit` limpio,
  `eslint` 0 errores (mismas 3 advertencias preexistentes de siempre), suite
  `ordenes`+`catalogos` 218/218 (15 archivos).

### ADR-172 — Editar "producto" en Producto Duración ahora renombra en cascada a todos los registros que lo compartían (antes solo cambiaba el registro editado)

- **Estado:** aceptada · **Fecha:** 2026-10-07 (F0, reporte de bug del usuario: "en el
  Catálogo de Producto Duración cuando se editan los registros y editas el producto por
  ejemplo tenía mención y quise modificarlo por mensión con s a la hora de guardar el
  registro te duplica el dato... eso está mal, debería dejarme modificar el registro").
- **Contexto:** `producto` (`DuracionSpotCatalogo`, F0-06) es texto libre repetido en
  cada renglón — un mismo producto (p.ej. "Mención") típicamente tiene varios renglones,
  uno por cada duración (`mención`/`1`, `mención`/`2`, `mención`/`sin resultado`...). El
  servicio ya actualizaba correctamente el renglón editado (no había ningún duplicado
  real en la base), pero al corregir el `producto` de UN SOLO renglón, los demás
  renglones del mismo producto se quedaban con la ortografía vieja — el catálogo
  terminaba con el producto "partido" en dos grafías distintas (`mención` y `mensión`
  coexistiendo), que es justo lo que el usuario reportó como "se duplica el dato".
  Confirmado con el usuario (pregunta directa) que el comportamiento esperado es
  renombrar en cascada automáticamente, sin pedir confirmación aparte.
- **Decisión:** en `DuracionSpotCatalogoService._pre_update`
  (`duracion_spot_catalogo.py`), si el payload trae `producto` y el valor normalizado
  difiere (case-insensitive) del `producto` actual del registro, se buscan con el nuevo
  `DuracionSpotCatalogoRepository.listar_por_producto(...)` todos los demás registros
  (activos o no) que comparten el valor ANTERIOR; para cada uno se valida primero que el
  renombre no choque con un registro ya existente para el producto nuevo (mismo
  `_verificar_sin_duplicado` de siempre, excluyendo al propio hermano) — si cualquiera
  chocara, se lanza `ConflictError` ANTES de tocar nada, para no dejar el renombre a
  medias; si todos pasan, se actualiza el `producto` de cada hermano vía
  `self.repo.update(...)`. El registro editado directamente sigue su flujo normal (su
  propio chequeo de duplicado + `repo.update` en `BaseService.update`), sin cambios.
- **Consecuencia:** ninguna negativa — corregir un typo en Producto ahora se ve
  reflejado de inmediato en todos los renglones de ese producto, que es el
  comportamiento intuitivo que esperaba el usuario. Si dos productos distintos
  coexistían legítimamente (p.ej. "control_remoto" y "patrocinio"), renombrar uno NUNCA
  toca al otro (el filtro es por el valor exacto anterior, case-insensitive).
- **Verificado:** backend, 4 pruebas nuevas en `test_f0_06_duracion_spot_catalogo.py`
  (renombra en cascada a hermanos; no afecta otros productos; re-guardar sin cambio real
  no toca hermanos; rechazo si el renombre chocaría con un registro existente). Suite
  completa del archivo 19/19; suite completa de backend sin regresiones.

### ADR-173 — Al crear una Orden de Transmisión ya amarrada a su Orden de Servicio, Producto/Duración se precargan con los de esta última

- **Estado:** aceptada · **Fecha:** 2026-10-07 (F1, petición del usuario: "cuando se
  guarde la orden de servicio y se pase a la pantalla de Nueva orden de transmisión,
  cuando seleccione la estación el usuario que llene el combo de producto, duración si
  selecciono una duración en la orden de servicio, en caso de que no que se inhabilite
  como actualmente lo tenemos y que llene la tarifa si existe el dato... quiero que la
  funcionalidad de la pantalla siga estando como actualmente, solo es precargar esos
  campos").
- **Contexto:** desde ADR-167/168/169, tanto "Orden de Servicio" (OrdenCliente) como
  "Orden de Transmisión" (OrdenEstacion) capturan Producto/Duración del mismo catálogo
  `DuracionSpotCatalogo`, pero de forma totalmente independiente — al crear una OE desde
  el botón "+ Asignar estaciones" de una OC, los selects de Producto/Duración de la OE
  arrancaban siempre vacíos, obligando a elegir de nuevo algo que ya se había elegido en
  la OC apenas unos segundos antes.
- **Decisión:** en `OrdenEstacionForm.tsx`, cuando el formulario llega con `ocIdFijo` (el
  flujo normal de creación amarrada a una OC) y NO es edición, los `useState` de
  `productoTarifa`/`duracionSpot` arrancan con `oc.producto_tarifa`/`oc.duracion_spot` en
  vez de `""`. Si la OC no capturó Duración (quedó `null` o es el literal "sin
  resultado"), arranca vacía. Los `useMemo` `productosDuracion`/`duracionesDelProducto`
  (su "respaldo" para un valor que no esté en el catálogo) se generalizaron para usar el
  valor ACTUAL de `productoTarifa`/`duracionSpot` en vez de solo el de `oe` (edición) —
  así el mismo mecanismo ya existente cubre también el precargado desde la OC, sin
  duplicar lógica. Nada más cambia: el gateo de Duración (deshabilitada si el producto no
  tiene duraciones reales en el catálogo), la sugerencia de tarifa (`tarifaReferencia`) y
  su autocarga, y todas las validaciones siguen exactamente igual — el usuario puede
  cambiar cualquiera de los dos campos precargados como si los hubiera elegido él mismo.
- **Consecuencia:** ninguna negativa — los campos siguen siendo 100% editables; si la
  combinación precargada (estación + producto + duración) tiene una tarifa sembrada en el
  catálogo, se autocarga sola igual que si el usuario la hubiera elegido a mano.
- **Verificado:** frontend, 4 pruebas nuevas en `OrdenEstacionForm.test.tsx` (precarga y
  autocarga de tarifa; el usuario puede cambiar los valores precargados; Duración vacía
  si la OC no capturó ninguna; Duración vacía si la OC guardó "sin resultado"). `tsc
  --noEmit` limpio, `eslint` 0 errores (mismas 3 advertencias preexistentes), suite
  `ordenes`+`catalogos` 222/222 (15 archivos).

### ADR-174 — Se elimina el contacto único legado de Anunciante/Agencia/Afiliado; Cobranza migra a `ContactoAnunciante`

- **Estado:** aceptada · **Fecha:** 2026-10-08 (F0/F3, reporte de bug del usuario: "en el
  Catálogo de Anunciantes... Agencias... Afiliados... aparece [el bloque de] contacto
  comercial [junto a Contactos]... se quedó la vieja funcionalidad que antes agregaba un
  contacto").
- **Contexto:** ADR-091/092/094 habían introducido "Contactos" (varios, entidad nueva por
  catálogo: `ContactoAnunciante`/`ContactoAgencia`/`ContactoAfiliado`) y decidido dejar el
  contacto único original (`contacto_nombre`/`contacto_email`/`contacto_telefono`, 3
  columnas planas en cada una de las 3 tablas — nunca una tabla propia) de solo lectura
  con tag "Legado", para no perder datos ya capturados. El usuario, probando en vivo, vio
  ese bloque como "la vieja funcionalidad" coexistiendo de forma confusa con "Contactos" y
  pidió quitarlo. Evaluación de impacto (petición explícita del usuario antes de tocar
  nada) encontró un bloqueador real: `CobranzaFacturasPage.tsx` ("Contacto cobranza")
  dependía 100% de esos 3 campos legado del Anunciante — el ÚNICO contacto que mostraba
  ahí, sin tag "Legado" (se veía como funcionalidad viva, con su propia prueba). Nunca se
  había migrado a la lista de Contactos nueva. El usuario confirmó: quitar los campos
  legado de catálogos Y arreglar Cobranza para que consulte el primer contacto disponible
  de la lista nueva.
- **Decisión:**
  - **Backend:** se eliminan `contacto_nombre`/`contacto_email`/`contacto_telefono` de
    los modelos y schemas (`Create`/`Update`/`Read`) de `Anunciante`, `Agencia` y
    `Afiliado` (`app/modules/catalogos/anunciante.py`/`agencia.py`/`afiliado.py`) —
    migración nueva `2d68ec72846c` (SQLite vía `batch_alter_table`, SQL Server vía
    `op.drop_column`; `downgrade` simétrico agrega las columnas de vuelta nullable; sin
    backfill — ADR-091/092/094 nunca migraron estos datos a Contactos, y no se pidió
    aquí). 2 pruebas existentes que usaban `contacto_nombre` como ejemplo de "campo no
    sensible" (`test_f0_03_agencia.py`/`test_f0_03_anunciante_marca.py`) se ajustan a
    `regimen_fiscal`/`referencia_anunciante` respectivamente; un dato suelto en
    `test_f1_11_correo_orden_transmision.py` (incidental, nunca leído por la lógica de
    correo real) se quita.
  - **Frontend — catálogos:** se quita el bloque "Contacto (Legado)" de
    `AnuncianteDetailPanel.tsx`, `AfiliadoDetailPanel.tsx` y `AgenciaCatalogPage.tsx`
    (detalle), y la columna "Contacto" de la lista de Agencias; los 3 campos se quitan de
    `anunciante/types.ts`/`agencia/types.ts`/`afiliado/types.ts`. De paso, se encontró y
    limpió un campo suelto `AfiliadoRef.contacto_email` en
    `ordenes/state/catalogosCache.ts` (se poblaba desde `catalogosApi.ts` pero ningún
    componente lo leía — el "Abrir correo" real de Órdenes ya usa `ContactoAfiliado`/
    `ContactoAnunciante`, no este campo).
  - **Frontend — Cobranza (el bloqueador):** `CobranzaFacturasPage.tsx` ("Contacto
    cobranza") deja de leer `anuncianteSel.contacto_*` y en su lugar llama
    `useContactosAnunciante().useListPorAnunciante(anuncianteId, {activo: true, size: 1})`
    — mismo hook ya usado por los paneles de catálogo — y muestra el primer contacto
    ACTIVO (orden alfabético por nombre, mismo criterio del backend), con mensaje "Sin
    contactos activos registrados" si no hay ninguno. `AnuncianteInfo` (`cobranza/types.ts`)
    pierde los 3 campos legado (ya no viajan desde el backend).
- **Consecuencia:** ninguna negativa — Cobranza sigue mostrando un contacto utilizable
  (ahora de una lista administrable con alta/edición/baja, en vez de un campo fijo sin
  mantenimiento). Si un anunciante no tiene ningún contacto activo capturado todavía,
  Cobranza lo indica explícitamente en vez de mostrar guiones.
- **Verificado:** backend, suite completa 724/724 (sin cambio neto: se ajustaron
  aserciones, no se agregaron/quitaron casos), roundtrip
  upgrade→downgrade→upgrade de la migración nueva. Frontend, `tsc --noEmit` limpio,
  `eslint` 0 errores (mismas 3 advertencias preexistentes), suite
  `ordenes`+`cobranza`+`catalogos` 233/233 (17 archivos) — incluye 1 prueba nueva en
  `CobranzaFacturasPage.test.tsx` mockeando `ContactoAnunciante` en vez del campo legado.

### ADR-174b — La carga del Layout de Reales concilia por FECHA (ya no fecha+hora exacta); marca "cambio de horario" y los registros nuevos siempre generan su bonificación

- **Estado:** aceptada · **Fecha:** 2026-10-08 (F1, petición del usuario viendo la
  pantalla de "Capturar Reales": "Para la carga del Layout reales, la solo será la
  fecha que se usará. Si aparece un registro con hora diferente debería marcar cambio
  de horario. Si tiene spots de más debería marcar bonificaciones y su correspondiente
  incidencia. Si tiene de menos debería marcar descuento y su correspondiente
  incidencia. Si aparece alguno adicional... o alguna fecha adicional genera el
  registro nuevo y la correspondiente bonificación. Si vienen de menos en la misma
  fecha marcar el descuento").
- **Contexto:** ADR-147/149/157 habían fijado el emparejamiento del layout contra lo
  programado por fecha+hora EXACTA, con una decisión explícita del usuario en su
  momento (ADR-157: "nunca reclasificar por fecha") — una hora distinta generaba
  "falta" (el horario viejo) + "nuevo" (el horario nuevo), sin ningún concepto de
  "cambio de horario". El usuario, probando más a fondo la conciliación, pidió
  revertir ese criterio. Se confirmaron 4 puntos por `AskUserQuestion` antes de tocar
  código (dado que reabría una decisión ya confirmada): (1) el emparejamiento SÍ pasa a
  ser por fecha solamente; (2) cuando una fecha tiene VARIOS horarios programados
  (el modelo ya lo permite, ADR-127) y/o el archivo trae varias filas para ella, se
  emparejan CRONOLÓGICAMENTE (1º con 1º, 2º con 2º...); (3) un registro nuevo/extra del
  layout SIEMPRE genera una Incidencia real de bonificación (no solo una etiqueta
  visual) — reemplaza el criterio de ADR-149 ("nunca genera Incidencia"), pero
  ÚNICAMENTE en este flujo (no en la captura manual de días); (4) si un registro
  cambia de hora Y ADEMÁS de spots, se generan LAS DOS incidencias, nunca solo una.
- **Decisión:**
  - **Backend (`_parsear_layout_reales_csv`, `orden_estacion.py`):** se reagrupan los
    grupos (fecha, hora)→spots válidos del archivo por FECHA, y por separado los días
    YA programados (no cancelados) también por fecha — ambos ordenados por hora. Por
    cada fecha (unión de las dos): se emparejan 1 a 1 en orden; un par con hora
    distinta se marca `cambio_horario=True`/`hora_real=<hora del archivo>` (el día
    sigue siendo el mismo registro, su `hora_inicio` programada no cambia); programados
    sobrantes → `aplicados` con `spots=0` (faltante, mecanismo de ADR-157 sin cambio);
    sobrantes del archivo → `nuevos`. `LayoutRealAplicadoRead` gana los 2 campos
    nuevos (`cambio_horario`, `hora_real`), ambos opcionales/con default, sin romper
    compatibilidad.
  - **Backend (`avanzar_reales`):** un día `dias_nuevos` ahora nace con
    `spots_programados=0` explícito (antes quedaba `None`, que el servicio resolvía
    igual a `spots_asignados` → sin diferencia nunca) — con la base en 0, el mismo
    mecanismo genérico de diff SIEMPRE produce su `Incidencia` `excedente`
    (bonificación) por el total de sus spots, sin ningún caso especial. `
    OrdenEstacionDiaRealIn` gana `hora_real: time | None` (opcional): si viene y
    difiere de `OrdenEstacionDia.hora_inicio`, se agrega una `Incidencia` `cambio_horario`
    ADICIONAL a la de spots (si también aplica) — `diferencia_spots=0` y sin
    `monto_ajuste` (puramente informativa; el impacto monetario de spots, si lo hay,
    ya lo cubre la otra incidencia, sin duplicar). Ningún cambio de esquema/migración:
    todos los campos nuevos son opcionales en schemas de request/response, no columnas
    de tablas.
  - **Frontend (`RealesForm.tsx`):** `onLayoutAplicado` refleja la hora REAL (no la
    programada) en la fila cuando `cambioHorario` viene en `true` — reutiliza el
    mecanismo de diff/badge que ya existía (`distinto()`) sin tocarlo, y manda esa hora
    aparte (`hora_real`) al avanzar. El badge de "Resultado" deja de ser excluyente
    (antes mostraba bonif. O desc. O cambio de horario, nunca dos a la vez) — ahora
    muestra bonif./desc. Y cambio de horario de forma independiente, cuando ambos
    aplican. El panel "Al avanzar a 2.3 se generarán" suma un conteo de "cambio(s) de
    horario".
- **Consecuencia:** ninguna negativa para el caso común (1 horario programado por
  fecha, el archivo trae la misma hora) — se comporta idéntico a antes. El criterio de
  ADR-157 ("nunca reclasificar por fecha") queda SUPERADO específicamente para este
  flujo de carga de layout; no se tocó ningún otro flujo (edición manual de un día en
  esta misma pantalla, captura de programados, etc.).
- **Verificado:** backend, 6 pruebas nuevas en `test_f1_14_layout_reales_aplicar_csv.py`
  (hora distinta sin tocar spots → cambio_horario puro; hora y spots distintos → las
  DOS incidencias al avanzar; emparejamiento cronológico entre 2 horarios de la misma
  fecha; más registros que programados en la misma fecha → el extra es día nuevo;
  menos registros → faltante) + 1 prueba reescrita (día nuevo ahora SÍ genera su
  incidencia de bonificación, antes esperaba que no generara ninguna) — suite completa
  de backend sin regresiones. Frontend, 2 pruebas nuevas en `RealesForm.test.tsx`
  (badge "cambio horario" solo, con hora real visible; badge doble cuando también
  cambian los spots, más el conteo en el panel lateral) — suite `ordenes` 224/224,
  `tsc`/`eslint` limpios.

### ADR-175 — Agencia gana domicilio estructurado (mismo mecanismo que ADR-059 en Anunciante)

- **Estado:** aceptada · **Fecha:** 2026-10-08 (F0, petición del usuario: "vamos a
  corregir otro bug en los catálogos de Agencia agregale la funcionalidad de la
  dirección como lo que hicimos en anunciantes").
- **Contexto:** ADR-059 había agregado domicilio estructurado (10 campos,
  autocompletado por código postal contra `asentamiento_postal`/SEPOMEX) a Anunciante
  y EmpresaFacturadora; ADR-060 dejó constancia explícita de que Agencia **todavía** no
  lo tenía. El usuario pidió cerrar ese pendiente — Agencia no tenía NINGÚN campo de
  domicilio antes (ni uno legado tipo `localizacion`, a diferencia de Anunciante), así
  que no hay nada que preservar: son 10 columnas enteramente nuevas.
- **Decisión:** réplica mecánica de ADR-059, campo por campo, mismo orden y tipos
  (`calle`/`numero_exterior`/`numero_interior`/`colonia`/`localidad`/
  `referencia_domicilio`/`municipio`/`estado`/`pais`/`codigo_postal`) en `Agencia`,
  `AgenciaCreate`, `AgenciaUpdate`, `AgenciaRead` (`agencia.py`) — migración nueva
  `b8abcebf5d8b` (10 `add_column` nullable, sin rama por dialecto: SQLite no necesita
  `batch_alter_table` para agregar columnas nullable). Frontend: `AgenciaForm.tsx`
  reutiliza **sin ningún cambio** el componente compartido `DomicilioPostalInput`
  (`@/shared/ui`, ya usado por Anunciante/EmpresaFacturadora) y el mismo patrón de
  `watch()`/`setValue()` que `AnuncianteForm.tsx`; `AgenciaCatalogPage.tsx` muestra el
  domicilio en el detalle con `formatDomicilio` (función compartida, también sin
  cambios). `agencia/types.ts` gana los 10 campos en `Agencia`/`AgenciaCreate`
  (`AgenciaUpdate` los hereda vía `Partial<AgenciaCreate>`, sin tocar).
- **Consecuencia / pendiente detectado:** ADR-060 (F2) resolvía `receptor_domicilio`
  para el archivo plano de timbrado SOLO cuando el receptor de la factura es el
  Anunciante (facturación directa) — si es la Agencia (trato vía agencia),
  `receptor_domicilio` se dejaba `None` a propósito "porque Agencia TODAVÍA no tiene
  domicilio estructurado". El usuario confirmó cerrar también este pendiente —
  **resuelto en ADR-175b**, más abajo.
- **Verificado:** backend, 2 pruebas nuevas en `test_f0_03_agencia.py` (domicilio se
  captura y se lee; sin capturar queda en `None`, con `pais="MEX"` por default),
  roundtrip upgrade→downgrade→upgrade de la migración nueva, suite completa de backend
  sin regresiones. Frontend, `tsc --noEmit` limpio, `eslint` 0 errores (mismas 3
  advertencias preexistentes) — sin pruebas de frontend nuevas porque ni Anunciante ni
  Agencia tienen suite de pruebas para sus formularios/páginas (patrón ya existente en
  el módulo `catalogos`, no introducido aquí).

### ADR-175b — El archivo de timbrado también desglosa el domicilio del receptor cuando es la Agencia (cierra el pendiente de ADR-175/ADR-060)

- **Estado:** aceptada · **Fecha:** 2026-10-08 (F2, petición del usuario: "si
  revisémoslo, como ya vamos a meter ese dato ya podría pintarlo en la facturación").
- **Contexto:** ADR-060 había dejado `receptor_domicilio` sin resolver para el caso
  "receptor = Agencia" únicamente porque Agencia no tenía domicilio estructurado
  todavía — nunca fue una exclusión de diseño, solo un dato que no existía. ADR-175
  acababa de agregarlo.
- **Decisión:** `FacturaClienteService._domicilio_de()` (`factura_cliente.py`) ya era
  100% genérico (lee los mismos 10 atributos de cualquier objeto) — no necesitó ningún
  cambio, solo se actualizó su docstring para mencionar `Agencia`. En
  `_datos_timbrado()`, la rama `elif obj.agencia_id is not None:` (receptor = Agencia)
  ahora también llama `receptor_domicilio = self._domicilio_de(agencia_receptora)`,
  exactamente el mismo patrón que ya usaba la rama del Anunciante. `DomicilioFiscal`
  (`port.py`) no cambia de forma — solo se actualizó el comentario de
  `receptor_domicilio` que documentaba la limitación ya superada.
- **Consecuencia:** ninguna negativa — una Agencia SIN domicilio capturado (registro
  viejo) sigue cayendo al texto libre de `direccion_facturacion`, exactamente como
  antes; el cambio solo agrega la ruta de éxito para Agencias que SÍ lo capturen.
- **Verificado:** backend — `test_domicilio_del_receptor_desglosado_solo_si_es_directa`
  (`test_f2_02_facturacion_escritura.py`) se ajustó (ya no afirma que el receptor
  nunca sale desglosado si es la agencia, solo que el domicilio del Anunciante —que no
  es el receptor real— nunca se filtra) + 1 prueba nueva
  (`test_domicilio_del_receptor_desglosado_si_es_via_agencia_y_la_agencia_lo_tiene`:
  con domicilio capturado en la Agencia, sale desglosado en `ExReceptorDomFiscal` y
  desaparece de `X-Campos-Faltantes`). Suite completa de backend sin regresiones,
  `ruff check` limpio en los 3 archivos tocados.

### ADR-176 — El panel "Al avanzar a 2.3" cuenta la bonificación en SPOTS, no en días afectados

- **Estado:** aceptada · **Fecha:** 2026-10-09 (F1, petición del usuario probando en
  vivo el layout de prueba de ADR-174b: "parece que va a cambiar porque estás
  contándolos por fecha... pero me comentan que deben ser por los spots... en vez de
  que salgan 4 tendría que ser 5 más las nuevas que son 7... haz el ajuste y si no es
  así revertimos ese movimiento" — y, ya en curso el ajuste: "lo demás lo debes dejar
  como lo estabas calculando, solo son las bonificaciones").
- **Contexto:** con un layout que afectaba 4 días (2 con bonificación de +2/+3 spots,
  2 registros nuevos de 2/5 spots), el panel mostraba "4 bonificación(es)" — contaba
  **días modificados** (+1 por día), no la cantidad real de spots de bonificación. El
  usuario esperaba ver la bonificación medida en spots: 5 (2+3, de los días ya
  existentes) separado de 7 (2+5, de los registros nuevos) — confirmó explícitamente
  que SOLO la bonificación cambia de criterio; descuentos y cambios de horario se
  quedan como conteo de días/filas, tal como ya funcionaban.
- **Decisión:** en `RealesForm.tsx`, `bonifSpots` reemplaza a `nBonif` — en vez de
  `nBonif++` por cada día con `diff > 0`, suma `diff` (spots reales de bonificación).
  Los registros nuevos del layout ya NO se suman a `bonifSpots`: tienen su propio
  contador `nuevosSpots` (suma de `d.spots` de `diasNuevos`), mostrado en su propia
  línea del panel ("N spot(s) en registros nuevos"). `nDesc`/`nCambioHorario` NO
  cambian: siguen siendo conteo de días/filas afectadas (`nDesc++`/`nCambioHorario++`),
  sin tocar su lógica. El "Impacto neto" en dinero no cambia — ya sumaba por spots
  (`diff * precio_spot` y `d.spots * precio_spot`), nunca por día; solo se corrigió
  cómo se DESGLOSA arriba.
- **Consecuencia:** ninguna negativa — es puramente una corrección de qué unidad
  cuenta cada línea del panel, verificado en vivo con el layout de prueba del usuario
  (18 días programados, 2 bonificaciones existentes + 2 registros nuevos): antes
  mostraba "4 bonificación(es)", ahora muestra "5 spot(s) de bonificación" +
  "7 spot(s) en registros nuevos" — exactamente los números que el usuario esperaba.
- **Verificado:** frontend, 1 prueba existente ajustada (ADR-160: un día nuevo ahora
  se reporta como "spot(s) en registros nuevos", no como "bonificación(es)") + 1 prueba
  nueva (2 días con bonificación de +2/+3 spots → el panel suma "5 spot(s) de
  bonificación", no "2 bonificación(es)") — suite `ordenes` 225/225, `tsc`/`eslint`
  limpios.

### ADR-177 — Tarifa agrega Anunciante como parte de su llave de unicidad (Anunciante + Emisora + Producto + Duración)

- **Estado:** aceptada · **Fecha:** 2026-10-09 (F0, petición del usuario: "al Catálogo de
  Tarifas se agrega el campo del Anunciante... ahora la llave de la tarifa será
  Anunciante, Emisora, Producto, Duración. El Anunciante debe ser el primer campo del
  formulario... agregar la columna anunciante en la lista... que el orden de la lista
  sea Anunciante, Emisora, Producto, Duración").
- **Contexto:** `TarifaPlaza` (F0-02) sugería precio por Emisora+Producto+Duración, sin
  distinguir anunciante — dos anunciantes distintos con la misma combinación emisora/
  producto/duración no podían tener tarifas propias simultáneas (una de las dos quedaba
  bloqueada por "duplicado activo").
- **Decisión:**
  - Backend: nuevo `anunciante_id` (FK a `Anunciante`) en `TarifaPlaza` — **NULLABLE a
    nivel BD** (las 5 tarifas ya existentes no se pueden backfillear con un anunciante
    real) pero **obligatorio en `TarifaPlazaCreate`** (decisión tomada vía
    `AskUserQuestion`: "Anunciante obligatorio; desactivar las 5 tarifas viejas"). La
    migración `20261009_1943-3bef064c9917` agrega la columna+FK+índice, recompone el
    índice combinado (`anunciante_id, estacion_id, duracion_spot, producto`) y ejecuta
    `UPDATE tarifa_plaza SET activo = 0` sobre TODAS las filas preexistentes.
  - `existe_duplicado_activo()`/`_apply_filters()` (repositorio) y `_pre_create()`/
    `_pre_update()` (servicio) se extienden para incluir `anunciante_id` en la
    combinación de unicidad y para validar que el Anunciante exista
    (`_verificar_anunciante`, mismo patrón que `_verificar_estacion`).
  - `cambiar_estado()`: reactivar una tarifa con `anunciante_id IS NULL` (una tarifa
    legada) se **rechaza** con un error de dominio — hay que editarla primero para
    asignarle un Anunciante.
  - Lista: `default_order_by` pasa a `[Anunciante.nombre_comercial,
    Estacion.nombre_estacion, TarifaPlaza.producto, TarifaPlaza.duracion_spot]`
    (antes: Estación→Producto→Duración). La búsqueda `q` se extiende con un
    `outerjoin` a `Anunciante` (outer porque las tarifas legadas no tienen anunciante y
    no deben excluirse de la lista).
  - `_tarifa_sugerida()` en `orden_estacion.py` (F1, sugerencia de tarifa al capturar
    Orden de Transmisión) también se extiende para exigir coincidencia de
    `anunciante_id` (decisión confirmada vía `AskUserQuestion`: "Sí, inclúyelo en este
    mismo ajuste") — toma el anunciante de la OC/OE padre, ya denormalizado.
  - Frontend: `TarifaForm.tsx` agrega el selector "Anunciante" como **primer campo**
    (antes de "Nombre de la emisora"); `TarifaCatalogPage.tsx` agrega la columna
    "Anunciante" como primera columna de la lista y la pasa al form; `tarifaReferencia()`
    (`state/catalogosCache.ts`, usado por `OrdenEstacionForm.tsx`/
    `OrdenEstacionDetailPanel.tsx`) gana un parámetro `anuncianteId` opcional (mismo
    criterio que el `producto` opcional ya existente).
- **Consecuencia:** las 5 tarifas preexistentes quedan desactivadas y solo pueden
  reactivarse tras editarlas para asignarles un Anunciante — decisión explícita del
  usuario, no un efecto colateral no revisado. Ninguna otra ruptura: `anunciante_id`
  nullable a nivel BD evita que la migración falle por falta de datos.
- **Verificado:** backend, suite completa de `pytest` limpia (incl. 8 pruebas nuevas en
  `test_f0_02_tarifas.py`: obligatoriedad, no-duplicado por anunciante distinto,
  anunciante inexistente, reactivación de tarifa legada rechazada, enriquecimiento
  con/sin anunciante, búsqueda por nombre de anunciante, orden de lista; + 1 fixture de
  `test_f1_05_ordenes_escritura.py` corregida — `_seed_tarifa()` no declaraba
  `anunciante_id`, lo que rompía 7 pruebas de divergencia de precio/auditoría al dejar
  de encontrar la tarifa sembrada); `ruff check` limpio; migración con roundtrip
  `upgrade`→`downgrade`→`upgrade` verificado sobre SQLite. Frontend, `tsc --noEmit` y
  `eslint` limpios, suite `ordenes` 225/225 (ajustes de fixtures en `selectors.test.ts`,
  `OrdenEstacionForm.test.tsx`, `OrdenEstacionDetailPanel.test.tsx` para declarar
  `anunciante_id` en las tarifas sembradas).

### ADR-178 — Nuevo grupo `MotivoCambio` en Constantes del Sistema: la Clave agrupa Descripciones por pantalla/sección (auto-sufijo, exclusivo de este grupo)

- **Estado:** aceptada · **Fecha:** 2026-10-09 (F0, petición del usuario: catálogo de
  motivos de cambio, reutilizable por pantallas que hoy piden un "motivo del cambio" en
  texto libre —empieza por Tarifa, F0-02—, agrupado "por pantalla o por sección" dentro
  de un nuevo grupo `MotivoCambio` con 3 claves iniciales y 2 descripciones cada una).
- **Contexto:** `ConstantesSistema` (F0-05) tiene unicidad `(grupo, clave)` a nivel BD
  (índice único) — una clave por grupo. Lo pedido (2+ registros con la MISMA clave, p.ej.
  "CambioFecha", pero distinta descripción, dentro del mismo grupo nuevo) viola esa regla
  tal cual. Se señaló el conflicto antes de programar (regla de oro #2/#9).
- **Decisión (confirmada en 2 rondas de `AskUserQuestion`):**
  1. **Cómo modelarlo:** se mantiene la Clave única a nivel BD, pero el servicio le agrega
     un **sufijo numérico secuencial automático** en vez de rechazar el alta — `"CambioFecha"`
     se guarda como `"CambioFecha_1"` la primera vez que se captura esa clave en el grupo,
     `"CambioFecha_2"` la siguiente, etc. (secuencia independiente por clave base,
     case-insensitive: `claves_del_grupo()` + `_siguiente_clave_motivo_cambio()` en
     `constantes_sistema.py`).
  2. **Alcance del auto-sufijo:** SOLO el grupo `MotivoCambio`. Los 9 grupos SAT/timbrador
     (`TipoComprobante`, `RegimenFiscal`, etc.) NO cambian — ahí la clave es un código
     fiscal real que el timbrador espera exacto; auto-sufijarlo lo volvería inválido, así
     que siguen rechazando duplicados con 409 `conflicto` como siempre.
  - `GrupoConstante` gana el valor `MOTIVO_CAMBIO = "MotivoCambio"`; migración
    `e92f9bc99f9f` ensancha el CHECK `ck_constantes_sistema_grupo` existente (sin tocar
    los índices ni la unicidad `(grupo, clave)` a nivel BD, que se preserva intacta — el
    sufijo la satisface por construcción).
  - `ConstanteForm.tsx` (frontend) muestra un aviso bajo "Clave" cuando el grupo elegido
    en ALTA es `MotivoCambio`, explicando el sufijo automático.
  - Se crearon los 6 registros iniciales pedidos por el usuario (vía la pantalla, en vivo):
    `CambioFecha_1`/`_2` ("Se cancelaron spots"/"Se redujo el periodo"),
    `CancelarTransmision_1`/`_2` ("A solicitud del cliente"/"Por error de la emisora"),
    `CambioTarifa_1`/`_2` ("Por oferta de la emisora"/"Por incremento de tarifa").
- **Consecuencia:** conectar este catálogo a las pantallas que hoy piden el motivo en
  texto libre (Tarifa y las que sigan) queda como trabajo FUTURO explícito — este cambio
  solo construye el catálogo y su regla de captura, no modifica ninguna otra pantalla.
- **Verificado:** backend, suite completa de `pytest` limpia (incl. 6 pruebas nuevas:
  autogenera sufijo, secuencia independiente por clave base, case-insensitive, los demás
  grupos siguen rechazando duplicados — regresión —, HTTP de punta a punta); `ruff check`
  limpio; migración con roundtrip `upgrade`→`downgrade`→`upgrade` verificado sobre
  SQLite (CHECK e índices sobreviven la recreación de tabla en modo batch). Frontend,
  `tsc --noEmit`/`eslint` limpios.

### ADR-179 — "Motivo del cambio" de Tarifa se conecta al catálogo MotivoCambio/CambioTarifa (primer consumidor de ADR-178)

- **Estado:** aceptada · **Fecha:** 2026-10-09 (F0, petición del usuario: "aquí vamos a
  cargar nuestros datos de CambioTarifa... para que seleccione una opción y guarde en el
  log el registro", sobre el campo "Motivo del cambio" de `TarifaForm.tsx` al editar
  `tarifa_bruta`/`descuento_pct`).
- **Contexto:** ADR-178 creó el catálogo `MotivoCambio` (grupo `CambioTarifa` con 2
  Descripciones: "Por oferta de la emisora"/"Por incremento de tarifa") como trabajo
  reutilizable; este ADR es su primer consumidor real.
- **Decisión:** `TarifaForm.tsx` consulta `useConstantes().useList({ grupo:
  "MotivoCambio", activo: true, size: 100 })` y filtra client-side las que su `clave`
  (normalizada a minúsculas) es `cambiotarifa` o empieza con `cambiotarifa_` (match de
  prefijo sobre la clave BASE sin sufijo — agnóstico a cuántos sufijos termine teniendo
  ADR-178). El campo "Motivo del cambio" se vuelve un `<select>` con esas Descripciones;
  el valor que viaja al backend (`TarifaPlazaUpdate.motivo_cambio`, y de ahí a
  `LogCambioParametro`) sigue siendo la Descripción como texto — el backend NO cambia,
  sigue aceptando cualquier string. Si el catálogo no trae ninguna opción activa para
  `CambioTarifa` (vacío o la consulta falla), el campo cae de regreso al `<input>` de
  texto libre que ya existía, para no bloquear la edición de la tarifa por eso. El campo
  (select o input) se deshabilita mientras `tarifa_bruta`/`descuento_pct` NO difieran de
  su valor original — se habilita solo al modificar alguno de los dos (corrección pedida
  en vivo tras ver el primer resultado: el select salía habilitado siempre).
- **Consecuencia:** si se desactivan las 2 constantes de `CambioTarifa` sin agregar
  otras, el formulario vuelve a comportarse como antes de este cambio (texto libre) —
  sin código nuevo para ese caso, es el mismo fallback que cubre la carga en curso/con
  error. Las demás pantallas con "motivo del cambio" en texto libre (Orden de Servicio/
  Transmisión, comisiones de vendedor/agencia...) quedan pendientes de conectar, cada
  una a su propia clave base dentro de `MotivoCambio` cuando se pida.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; el backend ya expone las 2
  constantes `CambioTarifa_1`/`CambioTarifa_2` sembradas en ADR-178 (confirmado vía
  `GET /catalogos/constantes?grupo=MotivoCambio`). Pendiente: confirmación visual en el
  navegador de que el select las muestra al editar una tarifa (sin pruebas automatizadas
  propias — mismo hueco preexistente del módulo Tarifa).

### ADR-180 — Editar fechas de campaña en Orden de Servicio exige motivo (catálogo MotivoCambio/CambioFecha), auditado en LogCambioParametro

- **Estado:** aceptada · **Fecha:** 2026-10-09 (F1, petición del usuario: "en Órdenes de
  Servicio, si el usuario intenta editar las fechas, que haga lo mismo que en Tarifa —
  pida el motivo del cambio seleccionándolo del combo [CambioFecha: 'Se cancelaron
  spots'/'Se redujo el periodo'], inhabilitado salvo que muevan la fecha, obligatorio si
  la mueven").
- **Contexto:** a diferencia de Tarifa (editada solo por Admin), `OrdenCliente` la edita
  normalmente **Ventas** vía el `PUT` general (`ordenes:editar`). El mecanismo "completo"
  de parámetro sensible (`audit.registrar_cambio_sensible`) pasa por
  `field_permissions.verificar`, hoy hardcodeado a "solo Admin" (placeholder de F0) — 
  usarlo tal cual habría bloqueado a Ventas de seguir editando fechas, rompiendo el flujo
  normal de captura. El propio código de `create()` para comisiones ya documentaba este
  mismo problema y su solución (llamar `log_cambio_parametro` directo, sin el candado de
  permiso) — se reutilizó el mismo criterio aquí.
- **Decisión:**
  - `OrdenClienteUpdate` gana `motivo_cambio_fecha: str | None` — TRANSITORIO (se hace
    `pop()` en `_pre_update`, nunca llega a `repo.update`), requerido solo si
    `fecha_inicio_campania`/`fecha_fin_campania` de verdad cambian respecto al valor
    guardado en BD (comparación contra el objeto, no contra lo que mande el cliente —
    reenviar el mismo valor, como ya hace siempre el front, nunca exige motivo). Un solo
    motivo cubre ambas fechas si las dos cambian a la vez (mismo criterio que
    `TarifaPlazaUpdate.motivo_cambio`, ADR-099, y que los 3 % de comisión de esta misma
    entidad).
  - Se audita con `audit.log_cambio_parametro` DIRECTO (no `registrar_cambio_sensible`):
    un registro por cada campo que de verdad cambió, `entidad="OrdenCliente"`. La
    validación "requiere motivo" se hace a mano en el servicio (misma forma que
    `actualizar_comisiones`), sin pasar por `field_permissions.verificar`.
  - **Efecto colateral aceptado:** `GET /ordenes/clientes/{id}/historial-comisiones` (que
    solo filtra por `(entidad, entidad_id)`, no por campo) ahora también devuelve estas
    entradas de fecha mezcladas con las de comisión — se optó por reutilizar el mismo
    balde en vez de crear un endpoint/mecanismo paralelo. El panel de detalle de
    `OrdenClienteDetailPanel.tsx` renombra su sección de "Historial de cambios de
    comisión" a "Historial de cambios" y agrega las 2 etiquetas de fecha a su mapa de
    nombres legibles.
  - Frontend: `OrdenClienteForm.tsx` agrega, en la tarjeta "Campaña y montos", un select
    "Motivo del cambio" (compartido entre Inicio/Fin de campaña) con las Descripciones
    del catálogo `MotivoCambio`/`CambioFecha*` — mismo patrón de fallback a texto libre
    que ADR-179 si el catálogo no tiene opciones. Deshabilitado mientras ninguna de las
    dos fechas difiera de su valor original (`algunaFechaCambio`, mismo criterio que
    `algunSensibleCambio` de Tarifa); se habilita y se vuelve obligatorio en cuanto el
    usuario toca alguna. El valor viaja en el MISMO `PUT` (no por un canal aparte como
    comisiones, porque aquí no hay restricción de área adicional) — `OrdenClienteInput`
    gana `motivo_cambio_fecha?: string`, `ordenClienteUpdateToApi` lo incluye en el body
    solo si viene presente.
- **Consecuencia:** ninguna ruptura de RBAC — Ventas sigue editando fechas igual que
  antes, solo que ahora el formulario le pide elegir un motivo si de verdad las mueve.
- **Verificado:** backend, suite completa de `pytest` limpia (incl. 3 pruebas existentes
  ajustadas para pasar `motivo_cambio_fecha` — ya cambiaban fechas sin motivo — y 5
  nuevas: rechazo sin motivo, mismas fechas no exige ni audita, una fecha audita solo
  esa, ambas fechas auditan las dos con el mismo motivo, editar otros campos no exige
  motivo); `ruff check` limpio. Frontend, `tsc --noEmit`/`eslint` limpios; suite
  `ordenes` 229/229 (1 prueba existente ajustada — ahora hay 2 "Motivo del cambio" en
  edición, no 1 — y 4 nuevas sobre el flujo de fecha, con un mock nuevo del catálogo
  `constantesSistema/api` para esta suite).

### ADR-181 — "Afiliado factura directo al cliente" se renombra a "Facturación a la Agencia"; autocompleta la dirección de facturación con el domicilio de la Agencia

- **Estado:** aceptada · **Fecha:** 2026-10-10 (F1, petición del usuario: cambiar la
  etiqueta y descripción del radio, "y cuando seleccione la opción Facturación a la
  Agencia que actualice la dirección de facturación por la dirección de la Agencia, sino
  selecciona esa opción que se siga trayendo la que actualmente maneja"; corrección en
  el mismo día: "si la Agencia no tiene domicilio capturado, el campo que se borre y que
  permita al usuario meter una dirección — en caso de que seleccione el otro check que
  cargue su dirección como lo venimos haciendo").
- **Contexto:** el radio "Afiliado factura directo al cliente" (ADR-141) vive sobre la
  misma columna booleana `afiliado_factura_directo_al_cliente` desde entonces; el
  cliente pidió renombrarlo sin tocar el modelo. Además, ya con Agencia teniendo
  domicilio estructurado (ADR-175), tenía sentido aprovecharlo para autocompletar
  "Dirección de facturación" al elegir esa opción, igual que ya pasaba con el
  Anunciante al elegirlo a él.
- **Decisión:**
  - Solo texto visible: título → "Facturación a la Agencia"; descripción → "La agencia
    factura al anunciante". **La columna/campo `afiliado_factura_directo_al_cliente` NO
    se renombra** (regla de oro #3) — sigue siendo el mismo booleano del modelo.
  - `onChange` de "Facturación a la Agencia": busca la Agencia ya ligada a la OC
    (`agencia_id`) y, si tiene domicilio capturado, arma una línea legible con
    `formatDomicilio` (el mismo helper de ADR-059/175) y la pone en "Dirección de
    facturación". **Si la Agencia NO tiene domicilio (o no hay ninguna ligada), VACÍA el
    campo** — a propósito, para que el usuario la capture a mano en vez de quedarse con
    la dirección del Anunciante pegada bajo esta opción (corrección del usuario sobre la
    decisión original, que dejaba el campo intacto en ese caso).
  - `onChange` de "Facturación directa al cliente": sigue igual que siempre — recalcula
    la dirección desde el Anunciante actual (`nombre_fiscal · RFC rfc_anunciante`, la
    misma fórmula que ya usaba `onAnuncianteChange`, ahora factorizada en
    `direccionDeAnunciante`). Si no hay anunciante elegido, no toca el campo.
  - ~~El tag «Heredado de anunciante»/«Heredado de agencia» junto a "Dirección de
    facturación" ahora es dinámico según cuál radio está activo.~~ **Retirado el mismo
    día, a petición del usuario**: ya no hay tag ni el texto "editable si esta venta usa
    otra" junto a la etiqueta — "Dirección de facturación" queda como etiqueta simple.
  - `AgenciaRef` (`state/catalogosCache.ts`) gana los 9 campos de domicilio (opcionales,
    `string | null | undefined`, para no romper fixtures de prueba existentes);
    `adapters/catalogosApi.ts` los puebla desde la Agencia real al cargar catálogos.
- **Consecuencia:** elegir "Facturación a la Agencia" sin que esa Agencia tenga
  domicilio capturado deja el campo en blanco (antes se quedaba con lo que ya hubiera) —
  cambio de comportamiento deliberado, pedido explícitamente por el usuario tras ver el
  resultado original.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite `ordenes` 233/233 (1
  prueba existente ajustada al nuevo texto del radio + 3 nuevas: autocompleta desde la
  Agencia, revierte al Anunciante al volver, VACÍA el campo si la Agencia no tiene
  domicilio).

### ADR-182 — "Nueva Orden de Transmisión" muestra el Anunciante heredado de su Orden de Servicio de origen

- **Estado:** aceptada · **Fecha:** 2026-10-10 (F1, petición del usuario: en la pantalla
  de Orden de Transmisión, agregar el nombre del anunciante heredado de la Orden de
  Servicio, junto al folio de esta última).
- **Contexto:** `OrdenEstacionForm.tsx` ya resuelve la OC de origen (`oc`) y ya tenía
  `anunciante_id` disponible en ella (denormalizado también en la propia OE desde
  ADR-140); solo faltaba mostrarlo.
- **Decisión:** en la tarjeta "Orden de Servicio de origen" se agrega, debajo del folio
  (o del selector), un bloque con la etiqueta "Anunciante" (tag «Heredado de la Orden de
  Servicio») y `findAnunciante(oc.anunciante_id)?.nombre_comercial` — `"—"` si el
  anunciante no está en el catálogo cargado (nunca rompe el formulario). Se muestra en
  cuanto `oc` resuelve, SIN importar cómo se resolvió.
- **Corrección el mismo día (bug real, reportado con capturas):** la primera versión
  solo lo mostraba dentro de la rama `ocIdFijo || isEdit` (OE ya amarrada a su OC, o en
  edición) — en el alta SUELTA (sin `ocIdFijo`, cuando el usuario elige la OC de origen a
  mano en el `SearchableSelect`), el bloque nunca se montaba porque vivía en la rama
  contraria del condicional. Se corrigió sacando el bloque del `if/else` de arriba y
  condicionándolo solo a `oc` (que ya resuelve igual en ambos casos) — ahora aparece
  también al elegir la OC del selector.
- **Consecuencia:** ninguna — es una adición puramente informativa, de solo lectura.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite `ordenes` 236/236 (2
  pruebas del caso ya amarrada/edición + 1 nueva de regresión para el alta suelta: elegir
  la OC del `SearchableSelect` también muestra el Anunciante).

### ADR-183 — "Motivo del cambio de tarifa" de Orden de Transmisión se conecta al catálogo MotivoCambio/CambioTarifa (mismo catálogo que ya usa Tarifa)

- **Estado:** aceptada · **Fecha:** 2026-10-10 (F1, petición del usuario: "aplica la misma
  funcionalidad que usamos para el catálogo de tarifas... usa el grupo CambioTarifa...
  aquí solo aparecerá si el usuario quiere cambiar la tarifa, se habilitará el motivo del
  cambio, de lo contrario permanecerá inhabilitado").
- **Contexto:** `OrdenEstacionForm.tsx` (alta y edición) ya exigía un motivo en texto
  libre cuando `precio_spot` divergía de la tarifa sugerida del catálogo (ADR-102/106),
  pero el campo entero se OCULTABA por completo mientras no hubiera divergencia — patrón
  distinto al que ya se adoptó para Tarifa (ADR-179) y Orden de Servicio (ADR-180/181):
  ahí el campo SIEMPRE está visible, solo deshabilitado.
- **Decisión:**
  - Reutiliza el MISMO catálogo que ya usa `TarifaForm.tsx` (Constantes del Sistema,
    grupo `MotivoCambio`, clave `CambioTarifa`/`CambioTarifa_N` — ADR-178/179): mismo
    `CLAVE_BASE_MOTIVO_TARIFA = "cambiotarifa"`, mismo filtro por prefijo, mismo fallback
    a texto libre si el catálogo no tiene opciones activas.
  - El bloque "Motivo del cambio de tarifa" deja de estar condicionado a
    `tarifaDivergente` para RENDERIZARSE — ahora siempre se muestra (en alta y en
    edición) y solo su `disabled` depende de `tarifaDivergente` (mismo criterio que ya
    exigía el motivo para poder guardar, sin cambios en esa validación).
  - Este formulario usa `useState` plano (no React Hook Form, a diferencia de
    `TarifaForm.tsx`/`OrdenClienteForm.tsx`) — el select controla `motivoCambioTarifa`
    con `value`/`onChange` directos, mismo patrón que el resto del formulario.
- **Consecuencia:** ninguna — la regla de negocio (motivo obligatorio solo si el precio
  realmente se aparta de la tarifa sugerida) no cambió, solo cómo se captura.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite `ordenes` 236/236 (5
  pruebas existentes ajustadas al nuevo patrón "siempre visible, deshabilitado" + select
  con las 2 Descripciones reales, usando un mock nuevo de `constantesSistema/api` para
  esta suite).

### ADR-183b — "Motivo del cambio de tarifa" vuelve a OCULTARSE (no solo deshabilitarse) si se toca otro campo después de divergir

- **Estado:** aceptada · **Fecha:** 2026-10-10 (mismo día, corrección sobre ADR-183 —
  petición del usuario: "mejor que el combo se muestre cuando el usuario quiera cambiar
  la tarifa... y lo habilite; si no modifica la tarifa que no muestre el componente; sin
  embargo si modifica la tarifa pero luego le cambia valores a los demás componentes
  como spots, duración o emisora, que oculte el componente de motivo de cambio").
- **Contexto:** ADR-183 (mismo día, unas horas antes) había alineado este campo al
  patrón "siempre visible, deshabilitado" de Tarifa/Orden de Servicio. El usuario probó
  el resultado y pidió explícitamente lo contrario para ESTE campo en particular: que
  vuelva a OCULTARSE por completo cuando no aplica — pero con una condición más estricta
  que antes de ADR-183 (que solo miraba `tarifaDivergente`): debe ocultarse también si,
  tras divergir, el usuario toca Estación/Producto/Duración/Spots bonificables — aunque
  el precio siga siendo numéricamente distinto de la tarifa del catálogo.
- **Decisión:**
  - Nuevo estado `tarifaEsUltimoCampoTocado` (booleano, default `false`): se pone en
    `true` SOLO en el `onChange` del propio input "Tarifa por spot"; se pone en `false`
    en los `onChange` de Estación, Producto, Duración y Spots bonificables (los 4 campos
    que el usuario mencionó/agrupó como "los demás componentes").
  - Nueva condición `requiereMotivoTarifa = tarifaDivergente && tarifaEsUltimoCampoTocado`
    — reemplaza a `tarifaDivergente` tanto para RENDERIZAR el bloque (antes se
    renderizaba siempre desde ADR-183) como para la validación "obligatorio antes de
    guardar" y para lo que se manda en `motivo_cambio_tarifa` del payload.
  - **Por qué también cambia la validación, no solo la visibilidad:** si solo se hubiera
    ocultado el campo sin tocar la validación, un precio que sigue divergiendo
    numéricamente habría seguido bloqueando "Guardar" con un error ("captura el motivo
    del cambio") sin ninguna forma visible de resolverlo — un candado invisible. Se
    decidió que tocar otro campo después de divergir "perdona" esa captura puntual (no
    se exige ni se audita motivo para ESE guardado), consistente con ocultar el control.
  - Dentro del select/select, YA NO hace falta el `disabled={!tarifaDivergente}` (ADR-183)
    porque ahora el bloque entero solo se renderiza cuando de verdad aplica — el único
    `disabled` que queda es `motivosTarifaQuery.isLoading` (mientras carga el catálogo).
- **Consecuencia:** si el usuario diverge la tarifa, elige un motivo, y LUEGO también
  ajusta Spots bonificables (u otro de los 4 campos) antes de guardar, ese guardado NO
  llevará `motivo_cambio_tarifa` aunque el precio siga siendo distinto al del catálogo —
  decisión explícita del usuario, documentada aquí para que no se lea como un bug si
  alguien la redescubre después.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite `ordenes` 237/237 (3
  pruebas de ADR-183 ajustadas de "deshabilitado" a "oculto" + 1 nueva: tocar Spots
  bonificables después de divergir oculta el motivo y permite Guardar sin él).

### ADR-184 — Generador por calendario: "Horario de transmisión" vuelve a ser un RANGO (Hora inicio/Hora fin); los spots de un día se reparten uniformemente en ese rango en vez de sumar 1 minuto

- **Estado:** aceptada · **Fecha:** 2026-10-11 (F1, petición del usuario sobre "Nueva
  Orden de Transmisión" → "Generar días desde calendario": "vuelve a ser rango de
  horario, en lugar de un solo horario... en el botón horario de transmisión vamos a
  poner de nuevo hora inicio y hora fin... el campo spots por día se queda igual... se
  capturará Hora inicio, Hora Fin y Spots por día: genera un registro con cada fecha y
  cada registro repite los horarios y los spots"; sobre Reales: "quiero que sigas
  mostrando los mismos registros... para que se sigan visualizando por fecha y hora...
  en vez de que le pongas un minuto [por spot], aplica esta regla (hora inicio − hora
  fin) / no. de spots registrados para esa fecha"; "la carga del layout va a seguir
  funcionando exactamente igual").
- **Contexto:** el modelo `OrdenEstacionDia` SIEMPRE tuvo `hora_inicio`/`hora_fin` como
  un rango genuino (el `CHECK ck_orden_estacion_dia_horas` solo exige `hora_fin >=
  hora_inicio`, nunca igualdad) — ADR-108 (2026-09-23) simplificó la CAPTURA a un solo
  punto en el tiempo (`hora_inicio == hora_fin` siempre), y ADR-127 (2026-09-27) hizo que
  "Spots por día" = N generara N filas reales (1 spot c/u), separadas por defecto sumando
  1 minuto a partir del horario capturado, para que cada spot pudiera reacomodarse en la
  tabla sin chocar con `uq_orden_estacion_dia_oe_fecha_hora`. El usuario pidió revertir
  SOLO el aspecto de "un solo horario" del generador por calendario (no de la grid ni de
  Reales), reemplazando el incremento de 1 minuto por un reparto proporcional al rango
  capturado.
- **Decisión — alcance acotado a UN solo archivo:** el cambio completo vive en
  `CalendarioPeriodoTransmision.tsx` (frontend). NINGÚN otro archivo cambia: no hay
  migración, no hay cambio de modelo/schema/servicio en el backend, `PeriodoTransmisionGrid.tsx`
  sigue con su único input "Horario de transmisión" por fila (ADR-108, sin cambio),
  `RealesForm.tsx` sigue con su única columna de horario por fila (adenda de ADR-108,
  sin cambio), y el parseo del layout CSV de reales (`_parsear_layout_reales_csv`,
  ADR-174b) no se toca — todos ellos siguen leyendo/escribiendo exactamente las MISMAS
  filas reales de `OrdenEstacionDia` de siempre (1 fila = 1 spot, con su propio
  `hora_inicio`/`hora_termino`), así que "los mismos registros" y "la carga del layout
  sigue igual" se cumplen de forma automática, sin tocarlos.
  - `CalendarioPeriodoTransmision.tsx`: los estados `horaInicio`/`horaFin` reemplazan al
    único `horario` de ADR-108 (2 `<input type="time">` en vez de 1, etiquetados "Hora
    inicio"/"Hora fin"). "Spots por día" no cambia.
  - Nueva función `repartirHoras(horaInicio, horaFin, spots)`: con 1 solo spot, regresa
    `[horaInicio]` (el rango no importa). Con 2+, calcula
    `intervalo = (minutos(horaFin) − minutos(horaInicio)) / spots` y regresa la fila *i*
    en `horaInicio + i×intervalo` (i = 0..spots−1) — reemplaza a la función `sumarMinutos`
    de ADR-127 como mecanismo de generación (esa función se conserva, ahora como
    primitiva interna de `repartirHoras`). Cada spot SIGUE siendo su propia fila real
    independiente (`spots_diarios: 1` cada una) — eso no cambió desde ADR-127.
  - **Validación nueva:** con 2+ spots, si "Hora fin" no es estrictamente posterior a
    "Hora inicio", el intervalo sería 0 y TODAS las filas caerían en la misma hora,
    violando `uq_orden_estacion_dia_oe_fecha_hora` al guardar — se bloquea el botón
    "Generar" y se muestra un mensaje explícito en vez de dejar que el guardado falle
    después, en silencio, en otra pantalla.
- **Consecuencia:** ninguna negativa — el cambio es 100% ADITIVO sobre la UX de captura;
  el resto del sistema (modelo, backend, grid, Reales, layout CSV) es indiferente a CÓMO
  se repartieron las horas entre los spots de un día, solo le importa que cada fila sea
  válida y única.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite `ordenes` 239/239 —
  `CalendarioPeriodoTransmision.test.tsx` reescrito (8 pruebas: 2 campos de hora en vez
  de 1, reparto uniforme con rango real [60 min / 3 spots → 07:00/07:20/07:40], 1 spot
  ignora el rango, bloqueo explícito con rango inválido y 2+ spots, navegación de mes
  sin cambio — ADR-132).

### ADR-185 — "Datos de la Orden de Transmisión" (la grid) agrupa visualmente por fecha — sigue guardando un registro real POR SPOT; Reales/backend/layout CSV no se tocan

- **Estado:** aceptada · **Fecha:** 2026-10-11 (mismo día, corrección sobre un primer
  intento que sí se mostró en vivo al usuario — ver "Errores de este ADR" abajo).
- **Contexto:** tras ADR-184, el generador por calendario vuelve a crear N filas reales
  por fecha (1 por spot, repartidas con `repartirHoras`), pero la grid de "Datos de la
  Orden de Transmisión" (`PeriodoTransmisionGrid.tsx`) las mostraba literalmente como N
  renglones de tabla — el usuario, viendo la captura de pantalla, lo señaló como
  incorrecto: *"esta mal quiero el mismo comportamiento de antes. solo debe mostrar un
  registro por fecha con sus columnas editables de hora Inicio - Hora Fin... Sin embargo
  así como ahorita generaste la lista donde se ve como desglosaste por registro los
  spots... ESO ESTÁ BIEN PERO ESO SE DEBE VISUALIZAR EN LA PANTALLA DE REALES cuando le
  demos clic a Guardar Orden de Transmisión y nos vayamos a Capturar reales"*. Tras una
  pregunta de aclaración que confundió al usuario, confirmó explícitamente: *"quiero que
  el comportamiento que actualmente hace la pantalla de capturar reales siga siendo igual
  ... y lo mismo el layout debe seguir igual. el único cambio que se tiene que hacer es en
  la orden de transmisión ahora solo aparecerán en la lista por Fecha ya no fecha-hora"*
  — es decir: el cambio es **puramente de presentación en esta grid**, no de qué se
  genera ni de cómo Reales lo consume.
- **Decisión:**
  1. **El generador (`CalendarioPeriodoTransmision.tsx`) NO cambia respecto a ADR-184:**
     sigue creando un registro real por spot (`spots_diarios: 1` cada uno), repartidos con
     `repartirHoras` dentro del rango Hora Inicio/Hora Fin capturado. Esto es justo lo que
     mantiene intacto el resto del sistema (ver punto 4).
  2. **`PeriodoTransmisionGrid.tsx` agrega una capa de AGRUPACIÓN VISUAL** (`GrupoFecha`,
     `agruparPorFecha`): la tabla muestra **un renglón por fecha** — Hora Inicio = la más
     temprana del grupo, Hora Fin = la más tardía, Spots = la suma — aunque por dentro
     sigan existiendo N filas reales independientes (`indices` guarda sus posiciones en
     el arreglo original para poder reemplazarlas). Editar Hora Inicio/Hora Fin del
     renglón agregado regenera las N filas del grupo con `repartirHoras` (mismo criterio
     que el generador; las filas viejas pierden su `orden_estacion_dia_id`, igual que ya
     pasaba con "Quitar día" + "+ Agregar día").
  3. **Editar "Spots" distingue 2 casos** (`actualizarRango`):
     - Si Hora Inicio ≠ Hora Fin (hay un rango real capturado): regenera con
       `repartirHoras`, igual que el punto anterior.
     - Si Hora Inicio === Hora Fin (el default histórico de "+ Agregar día", y de
       cualquier fila de un solo spot sin rango capturado): **NO reparte** — dado que no
       hay un rango que llenar, solo actualiza `spots_diarios` en el renglón existente
       (conservando su `orden_estacion_dia_id` cuando el grupo ya era de 1 sola fila).
       Esto preserva, sin romper, el comportamiento de SIEMPRE donde una sola fila puede
       legítimamente llevar `spots_diarios > 1` (p.ej. 50) sin que eso exija 50 renglones
       editables — detectado por una prueba de regresión real que se rompió al intentar
       repartir incondicionalmente (`OrdenEstacionForm.test.tsx`, "al resolver todos los
       errores, 'Guardar' llama a onGuardar con el input correcto": `+ Agregar día` → fija
       Spots en 50 → esperaba 1 sola fila con `spots_diarios: 50`, no 50 filas).
  4. **"Material a Transmitir" y "Cancelar transmisión"** (antes por fila) ahora aplican a
     TODO el grupo de la fecha a la vez — decisión de UX tomada unilateralmente para que
     la agrupación visual sea consistente (ya no se puede elegir un material distinto o
     cancelar un spot suelto del día desde esta pantalla); comunicada al usuario para que
     la corrija si la quiere distinta.
  5. **Reales (`RealesForm.tsx`), la carga del layout CSV (`_parsear_layout_reales_csv`,
     ADR-174b) y el backend NO se tocan.** Confirmado leyendo el código (no por
     inferencia): `RealesForm.tsx` consume `oe.periodo_transmision`/`oe.horarios_reales`
     ya como 1 fila por `orden_estacion_dia_id` real — sin ninguna lógica de reparto
     propia (`fromApi.ts` mapea cada `OrdenEstacionDia` 1:1 a una `PeriodoTransmisionRow`,
     sin expansión); y `Verificacion` tiene `UniqueConstraint("orden_estacion_dia_id")`
     (`backend/app/modules/ordenes/verificacion.py`) — 1:1 real con `OrdenEstacionDia`, no
     1:N por `spots_diarios`. Por eso cada spot generado por el calendario (1 fila real =
     1 id) sigue pudiendo tener su propia Verificación independiente, exactamente como
     antes de esta sesión — ambas pantallas siguen viendo "los mismos registros" tal cual
     el usuario pidió.
  - **Errores de este ADR antes de llegar aquí:** un primer intento, mostrado en vivo al
    usuario, colapsó el GENERADOR mismo a 1 fila por fecha con `spots_diarios = N` (sin
    la capa de agrupación visual) — el usuario lo rechazó porque reventaba el supuesto de
    "N filas reales = N ids reales" del que depende Reales/`Verificacion`. Un segundo
    intento (antes de confirmar con el usuario) generalizó el reparto de "Spots" a CUALQUIER
    grupo sin distinguir si había rango real — reventaba el flujo histórico de "+ Agregar
    día" con un solo spot_diarios grande, detectado por la prueba de regresión del punto 3.
- **Consecuencia:** ninguna negativa — el modelo de datos, backend, Reales y layout CSV
  quedan 100% intactos; el único cambio de comportamiento observable es la agrupación
  visual en "Datos de la Orden de Transmisión".
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios (mismos 2 warnings
  preexistentes de fast-refresh, no nuevos); suite `ordenes` 240/240 —
  `CalendarioPeriodoTransmision.test.tsx` reescrito una última vez (9 pruebas: N filas
  reales por fecha vía `repartirHoras`, 1 spot conserva el rango capturado tal cual,
  varias fechas repiten el reparto, rango inválido con 2+ spots bloquea "Generar");
  `PeriodoTransmisionGrid.test.ts`/`.render.test.tsx` con pruebas de agrupación (1
  renglón por fecha con N filas reales por dentro, Hora Inicio/Hora Fin independientes
  por grupo, y una prueba explícita de "Spots sin rango NO reparte y conserva el id
  real"). No se probó en el navegador en vivo esta vuelta — pendiente que el usuario lo
  verifique, en particular que "Capturar Reales" siga mostrando los mismos N registros
  por fecha/hora de siempre.

### ADR-186 — Corrige un bug real de ADR-185: el renglón agrupado mostraba un punto interior del reparto como "Hora Fin", no el fin de rango capturado

- **Estado:** aceptada · **Fecha:** 2026-10-11 (mismo día, el usuario probó ADR-185/184 en
  vivo sobre la orden OE-2026-0044B: capturó Hora inicio 09:05 a.m., Hora fin 11:00 p.m.,
  5 spots, y el renglón agrupado de la grid mostró Hora Fin = 08:13 p.m. — un punto
  interior del reparto, no las 11:00 p.m. capturadas. Pidió explícitamente: *"debes dejar
  la fecha inicio y fecha fin que seleccione para que se muestren en los registros... aquí
  no debes aplicar el cálculo matemático... eso se hace cuando se pasa a programados, algo
  que ya haces bien"*; además pidió un estilo más bonito para el calendario, con margen.
- **Contexto:** `repartirHoras` (ADR-184/185), con 2+ spots, hacía que CADA fila colapsara
  `hora_termino` a su propio punto (`hora_inicio === hora_termino`) — esto es correcto
  para que cada spot sea un registro real válido (`hora_fin >= hora_inicio` se cumple
  trivialmente), pero al AGRUPAR esas filas por fecha para mostrarlas (`PeriodoTransmisionGrid.tsx`,
  `agruparPorFecha`: Hora Fin = la máxima de `hora_termino` del grupo), la máxima resultaba
  ser el ÚLTIMO punto del reparto (`hora_inicio + (N-1)×intervalo`), que SIEMPRE es
  estrictamente anterior al fin de rango capturado cuando N > 1 — el dato de "hasta dónde
  capturó el usuario" se perdía en cuanto había 2+ spots.
- **Decisión:** `repartirHoras` sigue generando N puntos de `hora_inicio` distintos
  (mismo `intervalo = (hora_fin − hora_inicio) / N`, sin cambio), pero TODAS las filas
  comparten el MISMO `hora_termino = horaFin` (el fin de rango tal cual se capturó), en
  vez de que cada una colapse `hora_termino` a su propio punto. Esto no rompe nada: el
  CHECK `hora_fin >= hora_inicio` se sigue cumpliendo (cada punto es ≤ `horaFin` por
  construcción) y el unique constraint sigue intacto (`hora_inicio` sigue siendo distinto
  por fila). El efecto es que `agruparPorFecha` ahora recupera EXACTAMENTE el rango
  capturado: Hora Inicio del grupo = mínimo de `hora_inicio` = el primer punto = lo que
  tecleó el usuario; Hora Fin del grupo = máximo de `hora_termino` = `horaFin` compartido
  = también lo que tecleó. Esto aplica igual de bien a una fila recién generada (sin
  guardar) que a una ya guardada y reabierta para editar (los N registros reales de
  `OrdenEstacionDia` persisten el mismo `hora_fin` compartido) — el usuario sigue viendo
  SIEMPRE el rango que capturó, nunca un punto intermedio del reparto. "Capturar reales"
  no cambia: cada fila real conserva su propio `hora_inicio` distinto, que es lo único que
  usa para mostrarse "por fecha y hora".
- **Estilo del calendario:** `.rdp-wrapper` pasa de un `margin: 1px` inline (casi
  imperceptible) a una tarjeta propia en `theme.css` — fondo `var(--surface2)`, borde
  `var(--border)`, radio `var(--rl)`, padding 12px, y el acento de selección
  (`--rdp-accent-color`/`--rdp-accent-background-color`/`--rdp-today-color`) en el teal de
  F1 en vez del azul default de `react-day-picker`.
- **Consecuencia:** ninguna negativa — ninguna otra pantalla (Reales, layout CSV, backend)
  lee `hora_termino` de una forma que este cambio rompa; solo se usa para el CHECK de
  rango válido y para la agregación visual de esta grid.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite `ordenes` 242/242 —
  `CalendarioPeriodoTransmision.test.tsx` ajustado (con 3 spots en un rango de 60 min, las
  3 filas comparten `hora_termino` = el fin de rango, no su propio punto);
  `PeriodoTransmisionGrid.render.test.tsx` con una prueba nueva que reproduce el bug
  reportado (5 filas estilo calendario con 09:05–23:00 repartidas → el grupo muestra Hora
  Inicio=09:05, Hora Fin=23:00, nunca el último punto interior). Servidores de
  backend/frontend reiniciados — pendiente que el usuario lo verifique en vivo sobre
  OE-2026-0044B.

### ADR-187 — "Material a Transmitir" pasa de 1 default compartido a 1 material por spot (multi-select por fecha)

- **Estado:** aceptada · **Fecha:** 2026-10-11 (mismo día, petición del usuario tras
  confirmar ADR-186 en vivo): *"por default se le asignan todos lo materiales a
  transmitir en el orden en el que fueron capturados, entonces es un material por spot
  validando que no exceda el número de spots por día... Ahora en el campo Material a
  Transmitir de la tabla te debe permitir seleccionar varios materiales... Siempre
  validando que el número de materiales seleccionado no exceda el número de spots
  capturados en ese mismo registro"*. Aclarado por pregunta directa: si se seleccionan
  menos materiales que spots, se reparten cíclicamente (no se quedan spots sin material).
- **Contexto:** desde ADR-103/107, `audios[0]` (el primero subido) era EL default
  compartido por todos los días sin override propio; "Sustitución de Material" cambiaba
  ese default por UN solo audio alternativo, para TODO el día. El modelo ya soportaba lo
  pedido sin cambios: cada spot de un día (post-ADR-127/185) es su propia fila real
  `OrdenEstacionDia`, con su PROPIO `orden_estacion_audio_id` — un campo por fila, no por
  día — así que "1 material por spot" es asignar un id DISTINTO a cada fila del grupo, no
  una funcionalidad nueva de backend.
- **Decisión:**
  1. **`asignarPorPosicion(ids, cantidad)`** (`CalendarioPeriodoTransmision.tsx`, nueva):
     reparte `ids` cíclicamente entre `cantidad` posiciones — spot 1→material 1, spot
     2→material 2, spot 3→material 1 de nuevo (si solo hay 2 materiales), etc. Con
     `ids` vacío, regresa solo `null`s (sin material subido todavía).
  2. **Asignación EAGER al crear filas** (ya no queda en blanco esperando un fallback):
     el generador por calendario (`generar()`, por fecha, reinicia la posición en cada
     una) y "+ Agregar día" (`agregarFila()`, posición = cuántas filas ya existen esa
     fecha) escriben el `orden_estacion_audio_id` de cada fila nueva de inmediato, con
     `asignarPorPosicion`. Esto evita depender del fallback "sin override, usa el único
     default" del backend (`OrdenEstacionAudio`), que NO distingue posición — seguir
     dependiendo de él habría hecho que todos los spots sin tocar cayeran en el MISMO
     material, no uno por posición.
  3. **Columna "Material a Transmitir" pasa a multi-select** (`PeriodoTransmisionGrid.tsx`):
     por grupo (fecha), muestra los materiales YA asignados a sus filas reales
     (deduplicados, en el orden en que aparecen entre ellas) y permite agregar/quitar. Al
     cambiar la selección, se reparte 1 a 1 (`asignarPorPosicion`, cíclico) sobre las
     filas reales del grupo, en el MISMO orden en que se eligieron — con id real, llama a
     `onAsignarAudio` por cada fila que cambió de valor (nunca a la que no cambió); sin
     id real (alta), actualiza el estado local.
     **Corrección en el mismo día:** el primer intento reusó `MultiSearchableSelect` de
     `shared/ui/` (chips removibles + buscador siempre visible) — el usuario, viendo una
     captura de otro proyecto ("seguros"), pidió explícitamente el patrón de
     **desplegable de casillas**: campo cerrado con el resumen de lo elegido, que al
     abrirse muestra buscador + **"[Selecciona todos]"** + lista con un checkbox por
     opción. Se creó **`CheckboxMultiSelect`** (nuevo, `shared/ui/`) con ese patrón —
     mismas props que `MultiSearchableSelect` (`value`/`onChange`/`options`/`maxSelected`/
     `disabled`), así que el cambio en `PeriodoTransmisionGrid.tsx` fue solo de
     componente, sin tocar la lógica de asignación. `MultiSearchableSelect` NO se borró
     (lo sigue usando "Factura relacionada" en F2) — ambos quedan disponibles en
     `shared/ui/` para el patrón que corresponda.
  4. **Validación del tope** (prop `maxSelected` en `CheckboxMultiSelect`, de uso
     general): al llegar a `grupo.filas.length` seleccionados, las opciones NO elegidas
     se muestran deshabilitadas (checkbox `disabled`, no se pueden marcar más — sí se
     puede seguir desmarcando) y "[Selecciona todos]" solo llena hasta el cupo disponible.
  5. **Vista de solo lectura preservada** (sin id real y sin `permiteAsignacionLocal` —
     p.ej. el detalle): se sigue mostrando una VISTA PREVIA calculada por posición
     (`materialesConVistaPrevia`), nunca editable. Para el multi-select EDITABLE
     (`materialesAsignados`) se usa el valor real tal cual (puede venir vacío) — nunca
     una vista previa inventada, porque eso impedía QUITAR un material ya elegido (al
     quedar en null, la vista previa lo volvía a "rellenar" de inmediato, descubierto
     por una prueba real que fallaba al intentar reasignar).
  6. **Texto de subida actualizado** (`OrdenEstacionForm.tsx` alta, `MaterialATransmitir.tsx`
     edición): se quita el lenguaje de "Default"/"el primero es el default"; las
     etiquetas de la lista de audios subidos pasan de "Default"/`#N` a `#1`/`#2`/… (ya no
     hay un primero especial).
- **Consecuencia:** un día con 1 sola fila real (capturado sin rango, "+ Agregar día" con
  `spots_diarios` grande) solo puede llevar 1 material — el tope es `grupo.filas.length`
  (cuántas filas REALES tiene el grupo), no `grupo.spots` (el conteo capturado); para que
  un día lleve varios materiales distintos hace falta que tenga varias filas reales de
  verdad (generado con un rango real + 2+ spots, ADR-184/185). Documentado explícitamente
  para que no se lea como un bug si se redescubre.
- **Corrección en el mismo día (viendo `CheckboxMultiSelect` en vivo, 3+ materiales en un
  día):** el campo cerrado juntaba TODOS los elegidos separados por coma — con 3+
  materiales de nombre largo, la columna se volvía desproporcionadamente ancha. Fix: el
  campo cerrado muestra SOLO el primero elegido (no los demás, ni un conteo "+N"),
  abreviado a 20 caracteres + "…" (`abreviar()`, nuevo en `CheckboxMultiSelect.tsx`); el
  `title` del botón sigue llevando la lista completa (tooltip nativo al pasar el mouse).
  Las opciones de la lista del panel TAMBIÉN se abrevian igual (20 + "…"), con `title`
  propio por casilla para ver el nombre completo. Ninguna de las dos áreas depende de
  CSS para el recorte — es texto ya cortado en JS, para que no haya que lidiar con
  `text-overflow` dentro de una celda de tabla angosta.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios (1 warning preexistente de
  fast-refresh, no nuevo); suite `ordenes`+`shared/ui` 252/252 — pruebas reescritas para
  el patrón de casillas (abrir el panel vía el campo-botón, marcar/desmarcar por
  `getByLabelText`, en vez de chips): reasignar en un grupo de 2 filas reales llama a
  `onAsignarAudio` SOLO de la fila que cambió; un grupo con 1 sola fila (sin rango) tope
  en 1 material, reasignar requiere desmarcar primero; un día con id real y sin material
  arranca con el placeholder (no inventa un default); el campo cerrado con 2+ materiales
  muestra SOLO el primero; un nombre largo se abrevia a 20 + "…" tanto en el campo como
  en la casilla; `MaterialATransmitir.tsx`/`OrdenEstacionForm.tsx` sin "Default"/`#N`.
  `CheckboxMultiSelect` nuevo, sin suite propia todavía (cubierto indirectamente vía
  `PeriodoTransmisionGrid.render.test.tsx`).
- **Corrección en el mismo día (bug real, reportado en vivo):** el panel se cerraba solo
  en cuanto el usuario intentaba arrastrar la barra de scroll para bajar y ver más
  renglones de la tabla. Causa: la grid vive dentro de un contenedor con `overflow: auto`
  propio (el panel del formulario, no la ventana) — un `mousedown` sobre la barra de
  scroll de ese contenedor ANCESTRO llega con `target` = el contenedor mismo, que el
  listener de "clic afuera" (`CheckboxMultiSelect.tsx`) no reconocía como "adentro"
  (`contenedorRef.current.contains(target)` es `false` porque la relación es al revés:
  el contenedor ENVUELVE al selector, no al contrario). Primer intento de fix: ignorar el
  evento siempre que el `target` CONTIENE al propio selector
  (`target.contains(contenedorRef.current)`) — **esto introdujo una regresión real**,
  detectada en vivo al probarlo: CUALQUIER clic en el fondo del formulario (no solo en la
  barra de scroll) también tiene como `target` a ese mismo contenedor ancestro, así que
  el panel dejó de cerrarse con un clic genuino afuera, solo dentro del mismo contenedor
  con scroll. **Fix definitivo:** cuando el `target` contiene al selector, se compara la
  posición del clic (`e.clientX`/`e.clientY`) contra el `clientWidth`/`clientHeight` del
  `target` (excluye su barra de scroll, a diferencia de `offsetWidth`/`offsetHeight`) — si
  el clic cae DENTRO de esa área de contenido, es un clic de verdad sobre el ancestro
  (cierra el panel); si cae fuera de ella (en la franja de la barra de scroll), se
  ignora. **Verificado:** suite `shared/ui/__tests__/CheckboxMultiSelect.test.tsx`
  ampliada a 8 pruebas — además del caso de la barra de scroll y el hermano no
  relacionado, una prueba nueva confirma que un clic en el FONDO del mismo contenedor
  ancestro (dentro de su `clientWidth`/`clientHeight`, simulado con
  `getBoundingClientRect`/`clientWidth` de prueba, ya que jsdom no hace layout real) SÍ
  cierra el panel. Suite `ordenes`+`shared/ui` 260/260; `tsc --noEmit`/`eslint` limpios.

### ADR-188 — El calendario ya no bloquea elegir una fecha que ya tiene filas (pueden repetirse)

- **Estado:** aceptada · **Fecha:** 2026-10-12 (petición del usuario, viendo
  `CheckboxMultiSelect` funcionando bien en OE-2026-0044B): *"quitar la validación de
  repetir fechas, porque si se puede dar ese caso de que las fechas se repitan"* —
  preguntó directamente si, al repetirse, debía generar fila(s) nuevas o sumar los spots
  al registro existente de esa fecha.
- **Contexto:** desde el primer `CalendarioPeriodoTransmision.tsx` (antes de esta sesión),
  una fecha con filas ya capturadas salía deshabilitada en el `DayPicker` y `generar()` la
  descartaba en silencio de `fechasElegidas` — pensado para evitar duplicar un día sin
  querer. El usuario confirmó que SÍ hay casos legítimos de capturar más spots para una
  fecha que ya tiene registro (p.ej. una segunda tanda de spots más tarde ese mismo día).
- **Decisión:** se quita el filtro/deshabilitado por completo — **no hizo falta decidir
  entre "generar filas nuevas" o "sumar al existente"**: gracias a que la grid ya agrupa
  por fecha (ADR-185: Hora Inicio = la más temprana del grupo, Hora Fin = la más tardía,
  Spots = la suma), generar MÁS filas reales para una fecha con registros se ve
  automáticamente como "sumar spots al mismo renglón" — sin ninguna lógica de fusión
  aparte. Lo único que sí requirió código nuevo: los horarios recién generados no deben
  chocar con `hora_inicio` de las filas YA existentes de esa fecha
  (`uq_orden_estacion_dia_oe_fecha_hora`) — se corren +1 minuto hasta encontrar uno libre
  (mismo criterio que "+ Agregar día", ADR-134), considerando también lo recién agregado
  en la MISMA llamada a `generar()` (por si acaso, aunque el `DayPicker` ya impide elegir
  la misma fecha dos veces en una sola selección). Caso especial: con 1 solo spot y Hora
  inicio === Hora fin (un PUNTO, no un rango), correr solo `hora_inicio` sin tocar
  `hora_termino` rompería el CHECK `hora_fin >= hora_inicio` — en ese caso se corren
  AMBOS campos juntos, para seguir siendo el mismo punto.
- **Consecuencia:** ninguna negativa — el modelo, backend, Reales y layout CSV no
  cambian; la grid ya sabía mostrar/guardar 2+ filas reales por fecha desde ADR-127.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios (mismos 2 warnings
  preexistentes de fast-refresh); suite `ordenes`+`shared/ui` 263/263 — 3 pruebas nuevas
  en `CalendarioPeriodoTransmision.test.tsx`: una fecha con filas ya no sale deshabilitada
  en el calendario; generar sobre ella agrega una fila nueva con el horario corrido (caso
  punto, ambos campos corridos); con un rango real, solo se corre `hora_inicio` (el fin
  de rango capturado no cambia).

### ADR-189 — El tope de "Material a Transmitir" es los SPOTS capturados, no cuántas filas reales existen hoy (expande el grupo si hace falta)

- **Estado:** aceptada · **Fecha:** 2026-10-12 (bug real, reportado en vivo): el usuario
  agregó un día con "+ Agregar día", le puso Spots = 2, y el multi-select de material
  solo lo dejaba elegir 1 — quería 2 materiales distintos para esos 2 spots.
- **Contexto:** un día capturado SIN rango ("+ Agregar día", Hora Inicio === Hora Fin) se
  queda como **1 sola fila real** aunque `spots_diarios` sea grande (ADR-185/186: no
  reparte si no hay un rango real que llenar). ADR-187 había ligado el tope del
  multi-select a `grupo.filas.length` (cuántas filas reales existen), no a `grupo.spots`
  (el conteo capturado) — correcto mientras ambos coincidían (el caso normal: generado
  por calendario con rango real, 1 fila por spot), pero roto para un día sin rango con
  spots > 1, donde `grupo.filas.length` (1) queda muy por debajo de `grupo.spots` (2+).
- **Decisión:** el tope (`maxSelected` de `CheckboxMultiSelect`) pasa a ser `grupo.spots`
  siempre. `aplicarSeleccionMateriales` distingue 2 casos:
  1. Lo elegido cabe en las filas YA existentes (`seleccion.length <= grupo.filas.length`):
     comportamiento de siempre, reparte 1 a 1 sobre ELLAS sin tocar su cantidad.
  2. Se necesitan MÁS materiales distintos que filas existen: el grupo se EXPANDE a
     `grupo.spots` filas (mismo efecto que editar Hora Inicio/Hora Fin/Spots — pierden su
     `orden_estacion_dia_id`, ya aceptado desde ADR-185). Con un rango real reparte con
     `repartirHoras` (sin cambio); sin rango (un PUNTO) usa la función nueva
     **`dividirPuntoEnFilas`** (`CalendarioPeriodoTransmision.tsx`) — separa cada fila por
     1 minuto a partir del punto capturado (mismo criterio histórico de ADR-127), SOLO
     para darle a cada una su propio `hora_inicio` (y así poder llevar su propio
     material) — `repartirHoras` no sirve aquí porque, sin un rango real que repartir,
     colapsaría todos los puntos en el mismo `hora_inicio`, chocando con
     `uq_orden_estacion_dia_oe_fecha_hora`.
- **Consecuencia:** después de expandir, el grupo deja de ser un "punto" (Hora Inicio ≠
  Hora Fin, por los minutos de separación) — se ve como un rango angosto en vez de un
  único horario, reflejando honestamente que ahora SON 2+ registros reales distintos.
  Ninguna otra pantalla cambia (Reales/backend/layout CSV siguen leyendo las mismas filas
  de siempre).
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios (4 warnings preexistentes de
  fast-refresh, no nuevos); suite `ordenes`+`shared/ui` 264/264 — nueva prueba que
  reproduce el bug exacto (1 fila real, `spots_diarios=2`, elegir 2 materiales expande a
  2 filas con horarios "07:00"/"07:01" y cada una con su propio material).

### ADR-190 — `repartirHoras` podía generar `hora_inicio` repetidos (bug real: `UNIQUE constraint failed` al guardar)

- **Estado:** aceptada · **Fecha:** 2026-10-12 (bug real, reportado en vivo sobre
  OE-2026-0044B): el usuario agregó un día con "+ Agregar día", le subió Spots a 6, y
  eligió varios materiales distintos — al hacer clic en "Guardar cambios" salió
  "Network Error". El log del backend (`uvicorn`) mostró la causa real:
  `sqlite3.IntegrityError: UNIQUE constraint failed: orden_estacion_dia.orden_estacion_id,
  orden_estacion_dia.fecha_transmision, orden_estacion_dia.hora_inicio` — con DOS filas
  de la fecha 2026-10-12 insertándose con el MISMO `hora_inicio` ("20:14:00").
- **Contexto:** la secuencia real fue: (1) el día nace como 1 fila SIN rango ("+ Agregar
  día"); (2) el usuario elige un 2º material → ADR-189 lo expande a 2 filas vía
  `dividirPuntoEnFilas` ("20:13"/"20:14" — ya NO es un punto: `horaInicio ≠ horaFin`);
  (3) elige un 3er material → `aplicarSeleccionMateriales` ve que el grupo YA no es un
  punto y usa `repartirHoras("20:13", "20:14", 6 spots)` — un rango de SOLO 1 minuto para
  6 puntos. `Math.round(intervalo × i)` (intervalo = 1/6 ≈ 0.167) redondea VARIAS `i` al
  MISMO minuto (p.ej. i=0,1,2 → 0 minutos; i=3,4,5 → 1 minuto) — `repartirHoras` nunca
  verificaba que sus propios puntos fueran distintos entre sí.
- **Decisión:** `repartirHoras` ahora lleva un set de horarios `usados` dentro del mismo
  llamado — cada punto que choca con uno YA asignado en ese reparto se corre +1 minuto
  hasta encontrar uno libre (mismo criterio de colisión que ya usan `agregarFila`/
  `generar()`, ADR-134/188). Si eso empuja algún punto más allá de la `horaFin`
  capturada (rango demasiado angosto para tantos spots), el **fin efectivo de TODAS las
  filas del reparto se extiende** al punto más tardío generado — sigue siendo el MISMO
  para todas (ADR-186), solo que ahora puede ser más tardío que lo tecleado, en vez de
  dejar una fila con `hora_fin < hora_inicio` o duplicada.
- **Consecuencia:** en el caso límite (rango angosto + muchos spots), el rango mostrado
  en la grid se ve más ancho de lo que el usuario capturó — aceptado como mejor
  alternativa a que el guardado truene. Ningún llamado existente con rango suficiente
  (el caso normal) cambia de comportamiento.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios (3 warnings preexistentes de
  fast-refresh, no nuevos); suite `ordenes`+`shared/ui` 267/267 — 3 pruebas nuevas,
  unitarias sobre `repartirHoras`: reproduce el bug exacto (6 spots en 1 minuto → 6
  `hora_inicio` distintos, ya no duplicados); confirma que el fin efectivo se extiende y
  se comparte entre todas las filas; confirma que un rango con espacio de sobra no
  cambia de comportamiento.

### ADR-191 — El combo de "Estación" en Orden de Transmisión muestra "Siglas Frecuencia TIPO Nombre" (revierte ADR-136)

- **Estado:** aceptada · **Fecha:** 2026-10-12 (petición del usuario, con una captura de
  pantalla de referencia): *"En la presentación de la Estación quizás se vea mejor:
  Siglas+' '+Frecuencia+' '+'Tipo Señal'+' ' Nombre de la emisora. Quitando los espacios
  en blanco."* — la especificación original ya NO incluía la Plaza/ciudad. Primero se
  preguntó directamente y el usuario pidió mantenerla (como se veía en el ejemplo); poco
  después, en un mensaje aparte, pidió quitarla — queda fuera, como decía la
  especificación original.
- **Contexto:** ADR-136 armaba el combo como `{nombre_estacion}-{siglas}-{frecuencia}`
  (guiones, 3 partes, sin tipo de señal). El usuario pidió una presentación distinta: 4
  partes (siglas, frecuencia, tipo de señal, nombre), separadas por un solo espacio, SIN
  partes vacías colgando (de ahí "quitando los espacios en blanco" — se refiere a evitar
  que un hueco quede como espacio de más cuando falta un dato, no a quitar todos los
  separadores).
- **Decisión:** en `OrdenEstacionForm.tsx` (el `<select>` de "Estación", única pantalla
  afectada — ningún otro selector/listado del código arma este mismo formato), cada
  `<option>` arma un arreglo `[siglas, frecuencia, tipo_senal.toUpperCase(),
  nombre_estacion]`, filtra los valores vacíos (`.filter(Boolean)`) y los une con
  `.join(" ")`. `tipo_senal` ("fm"/"am"/"tv") se muestra en mayúsculas, como columna
  aparte de `frecuencia` — confirmado leyendo el catálogo real
  (`EstacionCatalogPage.tsx`) que ambos campos se capturan y muestran por separado, así
  que concatenarlos no duplica texto (a diferencia de datos de prueba viejos como
  `frecuencia: "900 AM"`, que SÍ embebían el tipo como texto libre — corregidos en el
  fixture de pruebas para reflejar el dato "limpio" esperado).
- **Consecuencia:** ninguna negativa — cambio 100% de presentación en un solo `<select>`;
  el valor que viaja (`e.id`) no cambia. La Plaza sigue viéndose, sin cambio, en el
  bloque "Datos heredados de la estación" debajo del selector, una vez elegida una
  estación.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite `ordenes`+`shared/ui`
  268/268 — prueba de ADR-136 actualizada al nuevo formato (con datos parciales, omite
  siglas faltantes sin dejar huecos); prueba nueva con los 4 datos completos confirma el
  orden exacto "XHMT 90.1 FM Multimedios Estrellas de Oro".

### ADR-192 — Los 3 PDFs de OrdenEstacion (Servicio/Programados/Reales) vuelven a mostrar Hora Inicio y Hora Fin (revierte ADR-118/155/156)

- **Estado:** aceptada · **Fecha:** 2026-10-12 (reporte del usuario: *"vamos a corregir
  nuestros 3 reportes empezando en donde deben poner la hora de transmisión que colocan
  la hora de inicio y la hora de fin"*).
- **Contexto:** ADR-108 (captura web) había consolidado `hora_inicio`/`hora_fin` en un
  solo valor capturado, y ADR-118 (PDF Programados)/ADR-155/156 (PDF Servicio/Reales)
  siguieron el mismo criterio en el backend, bajo el supuesto — válido EN ESE MOMENTO —
  de que ambos campos siempre se capturaban iguales, así que mostrar los 2 solo repetía
  el mismo valor. Ese supuesto dejó de valer desde ADR-184 en adelante (esta misma
  sesión): la captura web volvió a un rango real, y nadie actualizó
  `orden_estacion_pdf.py` para reflejarlo — quedó mostrando SOLO `hora_inicio` en los 3
  PDFs, perdiendo la hora de fin capturada.
- **Decisión:** en `backend/app/modules/ordenes/orden_estacion_pdf.py`:
  1. **Servicio** (`generar_pdf_servicio`): la tabla "Periodo de Transmisión" vuelve a 2
     columnas, "Hora Inicio"/"Hora Fin" (antes "Horario de Transmisión", 1 columna) —
     `colWidths` ajustado de 5 a 6 columnas repartiendo el ancho que antes ocupaba la
     columna única.
  2. **Programados** (`_fila_dia_programado`): el texto "Horario: …" vuelve a mostrar el
     rango completo (`hora_inicio A hora_fin`, formato 12h con AM/PM — mismo criterio que
     ya usaba el párrafo-resumen del PDF de Servicio).
  3. **Reales** (`generar_pdf_reales`): la columna "HORA" vuelve a mostrar el rango
     `inicio - fin` (formato 24h), como antes de ADR-155.
  Ningún otro dato/columna cambia; no hay PDF de Orden de Servicio separado para la OC
  (`OrdenCliente`) — el único "Orden de Servicio" en el sistema es el de la OE, ya
  corregido arriba.
- **Consecuencia:** ninguna negativa — cambio 100% de presentación en los 3 PDFs; ningún
  dato nuevo, solo se vuelve a imprimir un campo que ya existía (`hora_fin`).
- **Verificado:** backend, `ruff check` limpio en las líneas tocadas (3 errores
  preexistentes de líneas largas en el archivo, ninguno en código nuevo ni modificado);
  suite `test_f1_06_ordenes_pdf.py` 14/14 — 3 pruebas nuevas que EXTRAEN el texto real
  del PDF generado (`pypdf.PdfReader`, no solo "no truena") y confirman que Hora Inicio Y
  Hora Fin aparecen distintas en cada uno de los 3 PDFs (fixture con
  `hora_inicio=08:00`/`hora_fin=10:00`, un rango genuino de 2 horas).

### ADR-193 — Los 3 PDFs de OrdenEstacion agregan "Marca" y "Producto" (`oe.producto_tarifa`, catálogo F0-06); "Producto" se relabeled a "Campaña"

- **Estado:** aceptada · **Fecha:** 2026-10-12 (petición del usuario: *"revisar en el pdf
  de ordenes de servicio que los nuevos campos salgan bien en todos los pdf's, revisar
  que salgan los campos Marca, producto y campaña... revisar que los campos importantes
  salgan en los 3 pdf's"*). Auditoría previa (los 3 PDFs completos + modelos +
  `_cargar_contexto`) confirmó 2 problemas reales antes de tocar código.
- **Contexto — 2 hallazgos de la auditoría:**
  1. **"Marca" no aparecía en ningún PDF, y ni siquiera se cargaba en el contexto**
     (`_cargar_contexto`/`_Contexto` no tenían ninguna referencia a `Marca` — confirmado
     por grep sobre todo el archivo).
  2. **Lo que los 3 PDFs mostraban como "Producto" (Servicio) / "CAMPAÑA" (Programados,
     Reales) es, en realidad, el MISMO campo: `oc.producto`** (texto libre, preexistente
     — la "Campaña"). El Producto de VERDAD — `oe.producto_tarifa`, conectado al
     catálogo F0-06 por ADR-166/169 esta misma sesión anterior ("Producto/Duración") —
     **no aparecía en ningún PDF**. El propio modelo (`orden_estacion.py`) ya documenta
     la distinción en un comentario: "`producto_tarifa`... NO confundir con `producto`
     de arriba ('Campaña', texto libre heredado de la OC)" — el PDF nunca se había
     actualizado para reflejarla.
  - Categoría y Contrato también resultaron ausentes en los 3 PDFs (ninguno cargado en
    el contexto) — señalado al usuario, quien decidió dejarlos fuera de este cambio.
- **Decisión:**
  1. `_Contexto`/`_cargar_contexto` agregan `marca: Marca | None` — `db.get(Marca,
     oc.marca_id) if oc.marca_id else None` (campo opcional en `OrdenCliente`).
  2. **Servicio** (`tabla_campos`): la fila que decía "Producto" (`oc.producto`) se
     renombra a "Campaña"; se agregan 2 filas nuevas, "Marca" (`ctx.marca.nombre_marca`)
     y "Producto" (`oe.producto_tarifa`) — reusando 2 celdas que antes quedaban en
     blanco (columna izquierda de las filas de Importe/I.V.A.), sin agregar filas de
     más.
  3. **Programados**: nueva línea `MARCA : … PRODUCTO : …` entre "CAMPAÑA" y "No. DE
     ORDEN".
  4. **Reales**: "MARCA" rellena una celda que antes quedaba en blanco (junto a
     "DURACION"); "PRODUCTO" se agrega como fila nueva al final de la tabla de campos.
  Ningún otro campo/columna cambia.
- **Consecuencia:** ninguna negativa — cambio 100% de presentación/datos adicionales en
  los 3 PDFs; "Marca"/"Producto" muestran "—" si la OC no los capturó (ambos opcionales).
- **Verificado:** backend, `ruff check` limpio en líneas nuevas/modificadas (3 errores
  preexistentes de líneas largas en el archivo, ninguno introducido); suite
  `test_f1_06_ordenes_pdf.py` 17/17 — 3 pruebas nuevas que confirman "Marca Uno"
  (`ctx.marca`), "Pan Bimbo Integral 680g" (`oc.producto`, Campaña) y "spot"
  (`oe.producto_tarifa`, Producto) apareciendo DISTINTOS en el texto extraído de cada uno
  de los 3 PDFs; suite completa del backend sin regresiones.

### ADR-194 — PDF de Reales: los valores después de los ":" ya no van en negritas (solo la etiqueta)

- **Estado:** aceptada · **Fecha:** 2026-10-12 (petición del usuario, con una captura
  marcando en rojo los valores en negritas de "CLIENTE:", "CAMPAÑA:", "DURACION:",
  "EMISORA:", "PRODUCTO:", "PERIODO:", "TIPO DE MEDIO:", "MARCA:" y "TOTAL SPOTS
  REALES:" del PDF 3 — pidió que el valor saliera SIN negritas, dejando la negrita solo
  en la etiqueta).
- **Contexto:** `_campo_negrita`/`_campo_negrita_der` (únicas usadas por
  `generar_pdf_reales`) envolvían tanto la etiqueta COMO el valor en `<b>` — decisión
  original documentada en el comentario del código ("etiqueta Y valor en negritas...
  igual al PDF de referencia"), que el usuario ahora pide cambiar. Los PDFs de Servicio
  (`_campo`/`_campo_der`) y Programados (`_CAMPO_LINEA`, con `<b>` solo en la etiqueta
  dentro del mismo `Paragraph`) YA mostraban el valor sin negritas — el ajuste es
  exclusivo del PDF de Reales.
- **Decisión:** `_campo_negrita`/`_campo_negrita_der` dejan de envolver el valor en
  `<b>…</b>` — el valor se pasa tal cual al `Paragraph`, sin marcado. La etiqueta
  conserva su negrita.
- **Consecuencia:** ninguna negativa — cambio puramente visual, ningún dato cambia. No
  hay forma sencilla de aserto automatizado sobre "negritas o no" extrayendo texto plano
  del PDF (`pypdf` no distingue el peso de fuente al extraer) — verificado leyendo el
  código fuente del cambio y confirmando que las pruebas existentes (que sí verifican el
  CONTENIDO de cada campo) siguen en verde.
- **Verificado:** backend, `ruff check` limpio (mismos 3 errores preexistentes de líneas
  largas, ninguno nuevo); suite `test_f1_06_ordenes_pdf.py` 17/17; suite completa del
  backend sin regresiones.

### ADR-195 — La tarjeta "Orden de Servicio de origen" pone el Anunciante heredado del lado derecho

- **Estado:** aceptada · **Fecha:** 2026-10-13 (petición del usuario, con captura): el
  campo "Anunciante" (heredado de la Orden de Servicio, ADR-182) iba apilado DEBAJO del
  folio/selector de la OC, ocupando todo el ancho de la tarjeta — pidió que vaya del
  lado derecho en su lugar.
- **Decisión:** en `OrdenEstacionForm.tsx` ("Orden de Servicio de origen"), el folio/
  `SearchableSelect` de la OC y el bloque de Anunciante se envuelven en un `.r2` (grid de
  2 columnas iguales, mismo patrón ya usado en el resto del formulario) — quedan lado a
  lado en vez de apilados. Sin `oc` resuelto, la columna derecha simplemente no se
  renderiza (el grid no exige llenar la celda). Sin cambios de lógica — mismo criterio
  de ADR-182 para cuándo se muestra el Anunciante (ambos casos: OC ya amarrada o elegida
  a mano).
  - **Ajuste 1 (mismo día):** el `.r2` (2 columnas iguales) dejaba el Anunciante a la
    mitad de la tarjeta, no pegado al borde — el usuario pidió *"pegas más a la
    derecha el anunciante"*. Se cambia por `display: flex; justifyContent:
    space-between` envolviendo los mismos dos bloques: el de la izquierda (folio/
    selector) ocupa solo lo que necesita y el de Anunciante se empuja al borde derecho
    real de la tarjeta, sin depender del ancho de la columna izquierda.
  - **Ajuste 2 (mismo día):** con `space-between`, el `SearchableSelect` de la
    izquierda quedaba angosto (encogido a su contenido mínimo) — pidió *"hazlo del
    doble o triple de largo sin afectar al anunciante a la derecha"*. Se quita
    `justifyContent: space-between` y la izquierda pasa a `flexGrow: 1, minWidth: 0`
    (toma TODO el ancho que el Anunciante no ocupa, en vez de encogerse); el
    Anunciante pasa a `flexShrink: 0` (ancho natural fijo). Con un solo item
    creciendo no sobra espacio que repartir, así que el Anunciante queda en el mismo
    borde derecho de antes sin necesitar `space-between`.
- **Consecuencia:** ninguna negativa — cambio 100% de layout.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite
  `OrdenEstacionForm.test.tsx` 39/39 sin regresiones (ninguna prueba dependía de la
  posición visual del bloque); re-verificado tras el ajuste a flex (sigue 39/39, además
  de la suite completa de `src/modules/ordenes` en 254/254 — ver ADR-197).

### ADR-196 — El detalle de OE y los PDFs de Servicio/Programados vuelven a mostrar el período de transmisión agrupado por fecha (Reales, sin cambio)

- **Estado:** aceptada · **Fecha:** 2026-10-13 (petición del usuario, con 3 capturas): al
  guardar la orden y ver el detalle, y también en los PDFs de Servicio y Programados, la
  lista del período de transmisión mostraba el desglose por SPOT/hora (1 renglón por
  spot, varias filas de la misma fecha con horarios distintos) en vez de 1 renglón por
  FECHA, como ya hace la grid de captura (ADR-185) — explícitamente: *"eso va pero en la
  de los reales"* (Reales se queda igual, sin agrupar) y *"corrige el reporte de los
  reales ahí solo debe ir una sola hora de transmisión y no el rango"* (revierte el
  rango que ADR-192 había puesto en la columna "HORA" de Reales) y *"en la columna
  material a transmitir debes poner todos los materiales que se seleccionaron separados
  por coma"* (Programados).
- **Contexto:** desde ADR-185, SOLO `PeriodoTransmisionGrid.tsx` (la pantalla de
  captura) agrupaba visualmente las N filas reales de una fecha (1 por spot, ADR-127) en
  un renglón — el propio docstring del archivo ya lo advertía: *"esta pantalla es la
  ÚNICA que ahora las agrupa visualmente"*. `OrdenEstacionDetailPanel.tsx` (el detalle de
  solo lectura) y los PDFs de Servicio/Programados (`orden_estacion_pdf.py`) nunca se
  actualizaron — seguían iterando `periodo_transmision`/`ctx.dias` crudo, 1 renglón por
  spot. Además, `_nombre_material` en el backend seguía con el criterio VIEJO de ADR-107
  ("el override propio, si no el default `audios[0]`") — nunca se actualizó para ADR-187
  (1 material por spot, sin default compartido), así que el PDF de Programados solo
  mostraba 1 nombre por día en vez de todos los usados.
- **Decisión:**
  1. **Frontend:** `agruparPorFecha`/`GrupoFecha` (antes privados de
     `PeriodoTransmisionGrid.tsx`) se exportan; `OrdenEstacionDetailPanel.tsx` los reusa
     para agrupar `oe.periodo_transmision` antes de renderizar la tabla "Periodo de
     transmisión" — mismo criterio que la grid de captura (Hora Inicio = la más
     temprana, Hora Fin = la más tardía, Spots = la suma, cancelado si TODO el grupo lo
     está).
  2. **Backend — Servicio y Programados:** nueva función `_agrupar_dias_por_fecha`
     (dataclass `_GrupoFechaDia`) en `orden_estacion_pdf.py`, mismo criterio que el
     frontend. `generar_pdf_servicio` arma la tabla "Periodo de Transmisión" desde los
     grupos (ya no `ctx.dias` crudo) — "Total de Spots"/"Total de Días" y el párrafo-
     resumen de horario uniforme también se recalculan desde los grupos (antes nunca
     coincidía: con 1 fila por spot, cada una ya traía su propio `hora_inicio`, así que
     el resumen "todos comparten el mismo horario" casi nunca se imprimía).
     `generar_pdf_programados`/`_fila_dia_programado` reciben un `_GrupoFechaDia` en vez
     de una fila suelta.
  3. **Backend — `_nombre_material`:** se corrige para reflejar ADR-187 (ya no hay
     default compartido) — sin `orden_estacion_audio_id` propio, regresa `None` (nada
     que aportar), no un fallback inventado. Nueva función `_materiales_grupo`: junta los
     nombres DISTINTOS de todas las filas del grupo (ordenadas por `hora_inicio`, el
     mismo orden posicional de ADR-187), separados por coma, para la columna "Material a
     Transmitir" de Programados.
  4. **Backend — Reales (corrige ADR-192):** la columna "HORA" vuelve a mostrar UN SOLO
     horario (`hora_inicio`, el punto real de ese spot) — NO el rango `inicio - fin` que
     ADR-192 había puesto por error: desde ADR-186, `hora_fin` es el fin de rango
     COMPARTIDO entre todos los spots del día (no algo propio de un renglón individual),
     así que mostrarlo como rango en Reales confundía en vez de aclarar. "Capturar
     reales" (pantalla y PDF) sigue siendo 1 renglón por spot, SIN agrupar — a propósito,
     confirmado por el usuario.
- **Consecuencia:** ninguna negativa — el modelo de datos, el guardado y el layout CSV de
  reales no cambian; todos siguen leyendo/escribiendo exactamente el mismo arreglo de
  filas reales de siempre, 1 por spot. Solo cambia CÓMO se presentan en 3 lugares más
  (detalle, Servicio, Programados) — ahora consistente con la grid de captura.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; 2 pruebas nuevas en
  `OrdenEstacionDetailPanel.test.tsx` (varias filas de la misma fecha se ven como 1 solo
  renglón con el rango completo; un día cancelado se sigue viendo atenuado, agrupado).
  Backend, `ruff check` limpio (3 errores preexistentes de líneas largas, ninguno
  nuevo); suite `test_f1_06_ordenes_pdf.py` 19/19 — 2 pruebas de `_nombre_material`
  actualizadas al contrato nuevo (regresa `None`, no un fallback); 1 prueba reescrita
  para Reales (un solo horario, ya no el rango); 2 pruebas nuevas que reproducen el bug
  exacto (3 filas reales de la misma fecha en Servicio se ven como 1 renglón con
  08:00:00–18:00:00 y Spots=3, sin que 09:00:00/10:00:00 aparezcan sueltos; Programados
  lista "uno.mp3, dos.mp3" en un solo renglón, no 3 renglones con 1 material cada uno).
  Suite completa del frontend (`ordenes`, 254/254) y del backend sin regresiones.

### ADR-197 — "Material a Transmitir" permite elegir varios archivos de audio de un jalón (en vez de uno por uno)

- **Estado:** aceptada · **Fecha:** 2026-10-13 (petición del usuario, con captura del
  selector de archivos de Windows): el `<input type="file">` de "Material a Transmitir"
  no tenía el atributo `multiple` — el selector nativo de Windows solo dejaba marcar UN
  archivo por apertura, obligando a repetir "Elegir archivo" + subir, uno por uno, para
  cargar varios materiales de un mismo día.
- **Decisión:** se agrega `multiple` al `<input type="file">` en los DOS lugares donde
  existe esta captura (estado independiente cada uno, ver ADR-109):
  `MaterialATransmitir.tsx` (edición, OE ya guardada, sube contra
  `subirAudioOrdenEstacionApi`) y la sección "Material a Transmitir" de
  `OrdenEstacionForm.tsx` en alta (`audiosStaging`, sube contra
  `subirMaterialStagingApi`). En ambos, el handler (`onElegir`/`onElegirAudioStaging`)
  cambia de recibir un `File | undefined` a un `FileList | null`, y sube cada archivo
  **en SECUENCIA** (`for...of` + `await`, no `Promise.all`/paralelo): el orden de subida
  es el que define la posición de cada spot (ADR-187, "spot 1 → material #1, spot 2 →
  material #2…"), así que subir en paralelo podría dejarlos en un orden distinto al que
  el usuario los seleccionó en el explorador de Windows. Un archivo inválido (extensión
  no permitida, excede tamaño) o que falla en la subida NO detiene a los demás — se siguen
  subiendo uno a uno y los errores se acumulan en un solo mensaje al final
  (`"archivo1.mp3: formato no permitido (...). archivo2.wav: no se pudo subir."`).
- **Consecuencia:** ninguna negativa — el backend ya aceptaba subidas individuales
  repetidas (no hay endpoint nuevo ni cambio de contrato); esto solo cambia CUÁNTAS
  veces y con qué UI se invoca desde el front. Sin cambios de permisos/validación de
  servidor.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite completa de
  `src/modules/ordenes` 254/254 sin regresiones (no existían pruebas que fijaran el
  input en modo single-file).

### ADR-198 — El bloque "Anunciante" de la tarjeta "Orden de Servicio de origen" usa el mismo título en negritas que la tarjeta, en un solo renglón, sin el tag "Heredado"

- **Estado:** aceptada · **Fecha:** 2026-10-13 (petición del usuario, con captura): el
  "Anunciante" heredado (ADR-182, reacomodado a la derecha en ADR-195) se veía con la
  etiqueta chica gris de siempre (`.fl`, 11px) + el tag "Heredado de la Orden de
  Servicio" arriba, y el valor apilado debajo — pidió que el título "Anunciante" fuera
  negritas igual que el de la izquierda, en el mismo renglón que su valor, mismo tipo de
  letra, y sin el tag.
- **Decisión:** el título deja de usar `.fl` y pasa a `.form-card-title` (el MISMO estilo
  —13px, negrita, misma tipografía— que usa el título de la tarjeta, "Orden de Servicio
  de origen", a su izquierda), en línea (`display: flex; alignItems: baseline`) junto con
  el valor (`.fv`) en vez de apilados; se quita el `<FieldTag origin="heredado" .../>`
  por completo (el origen ya es obvio por el contexto de la tarjeta) y su import ya sin
  otro uso en el archivo.
- **Consecuencia:** ninguna negativa — cambio 100% visual, sin tocar lógica ni datos.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite
  `OrdenEstacionForm.test.tsx` 39/39 sin regresiones.

### ADR-198b — "Anunciante" sube al mismo renglón que el título de la tarjeta, sin ":"

- **Estado:** aceptada · **Fecha:** 2026-10-13 (petición del usuario, con captura): tras
  ADR-198, "Anunciante" compartía renglón con el folio/selector de la OC (un nivel más
  abajo que el título de la tarjeta) — pidió que quedara al MISMO nivel que "Orden de
  Servicio de origen" (el título), y sin los ":" después de "Anunciante".
- **Decisión:** el DOM NO se reordena — el título sigue siendo el hermano INMEDIATO del
  campo folio/selector, exactamente como antes de ADR-195/198 (`fieldByLabelText`, el
  helper de pruebas que busca "la etiqueta visible seguida de su campo" documentado en
  `domHelpers.ts`, depende de ese orden; moverlo entre ambos rompía 3 pruebas existentes
  — `"Orden de Servicio de origen" no tiene un campo inmediatamente después`). En vez de
  eso, el bloque "Anunciante" se pinta con `position: absolute; top: 0; right: 0` sobre
  la tarjeta (`position: relative`, esquina superior derecha) — visualmente queda a la
  altura del título sin alterar el flujo/orden real del documento. Se quitan los ":" del
  texto.
- **Consecuencia:** ninguna negativa — cambio 100% visual/CSS.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite
  `OrdenEstacionForm.test.tsx` 39/39 (las 3 que se habían roto con el primer intento
  vuelven a pasar).

### ADR-198c — Corrige la alineación del bloque "Anunciante" (quedaba más arriba y en línea; debe ser título arriba + valor abajo, en espejo con folio)

- **Estado:** aceptada · **Fecha:** 2026-10-13 (petición del usuario, con captura): ADR-198b
  dejó "Anunciante" más ARRIBA que "Orden de Servicio de origen" (no al mismo nivel) y
  con su valor en la MISMA línea que el título (en vez de abajo) — pidió el mismo nivel
  exacto para el título, y el valor "Refrescos del Norte" debajo, alineado con
  "OC-2026-0045".
- **Causa:** `position: absolute` posiciona contra el borde (padding box) de la tarjeta,
  SIN el padding de 18px que sí empuja al contenido normal (título/folio) — `top: 0;
  right: 0` quedaba por encima/a la derecha de donde arranca el contenido real.
- **Decisión:** `top: 18px; right: 18px` (el mismo padding de `.form-card`) en vez de
  `0`, para que el bloque arranque exactamente donde arranca el título real. El bloque
  pasa de fila (`flex` + `alignItems: baseline`) a columna: título arriba
  (`.form-card-title`, CON su `marginBottom: 14px` normal, sin forzarlo a `0`) y el
  valor (`.fv`) debajo — la misma estructura de 2 renglones que la columna izquierda
  (título de tarjeta + folio), en espejo a la derecha; `textAlign: right` para que ambos
  renglones queden alineados al borde derecho.
- **Consecuencia:** ninguna negativa — cambio 100% visual/CSS.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite
  `OrdenEstacionForm.test.tsx` 39/39 sin regresiones.

### ADR-198d — El selector de "Orden de Servicio de origen" (alta suelta) ya no se estira a todo el ancho de la tarjeta

- **Estado:** aceptada · **Fecha:** 2026-10-14 (petición del usuario, con 3 capturas): en
  edición (`isEdit`/`ocIdFijo`) la tarjeta se veía bien, pero al CREAR una OE suelta
  (sin OC fija, "Nueva Orden de Transmisión") el `SearchableSelect` de la OC se estiraba
  a TODO el ancho de la tarjeta — un selector larguísimo, incómodo.
- **Causa:** el `.fi` de `SearchableSelect` es `width: 100%` de su contenedor. Antes de
  ADR-198b, ese contenedor compartía un flex de 2 columnas con el bloque de Anunciante,
  y un `flexGrow: 1` ahí lo acotaba a "todo el espacio que el Anunciante no ocupa". Al
  mover el Anunciante a `position: absolute` (ADR-198b, para alinearlo con el título),
  ese contenedor del selector se quedó solo en el flujo normal, sin ningún hermano que
  limitara su ancho — por eso ocupaba el 100% real de la tarjeta.
- **Decisión:** `maxWidth: 420` fijo en el contenedor del folio/selector — acota el
  `SearchableSelect` sin afectar el caso ya resuelto (folio ya elegido, `.fv.mono`,
  siempre un texto corto que nunca se acerca a ese máximo).
- **Consecuencia:** ninguna negativa — cambio 100% visual/CSS; no toca el flujo de
  selección ni los datos.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite
  `OrdenEstacionForm.test.tsx` 39/39 sin regresiones.

### ADR-199 — Cambiar de Estación en el alta limpia Producto/Duración/Tarifa

- **Estado:** aceptada · **Fecha:** 2026-10-14 (petición del usuario): al crear una OE y
  cambiar de Estación (sin haber guardado todavía), Producto/Duración/Tarifa capturados
  para la estación ANTERIOR se quedaban con el valor viejo — la tarifa es específica de
  Estación+Producto+Duración (ADR-177/166), así que podían quedar valores que no
  corresponden a la nueva emisora.
- **Decisión:** `onEstacionChange` limpia `productoTarifa`/`duracionSpot`/`precioSpot`
  (mismo patrón que ya usan los `onChange` de Producto/Duración desde ADR-170), pero
  SOLO si YA había una estación elegida antes (`estacionId` previo no vacío). La PRIMERA
  selección (de "Selecciona…" a una estación) NO limpia nada — es el momento en que
  ADR-173 precarga Producto/Duración desde la Orden de Servicio de origen; limpiar ahí
  los borraría antes de que el usuario los viera. El select de Estación ya va
  deshabilitado al editar (`disabled={isEdit}`), así que este cambio solo aplica en alta.
- **Consecuencia:** ninguna negativa — ADR-173 (precarga en la primera selección) y
  ADR-170 (limpieza al cambiar Producto/Duración) siguen funcionando igual.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; prueba nueva ("elegir OTRA
  estación después de ya tener una vacía Producto, Duración y Tarifa", con una segunda
  estación `es2` sembrada en el mock); suite `OrdenEstacionForm.test.tsx` 40/40 y
  `src/modules/ordenes` completa 255/255 sin regresiones (confirma que la precarga de
  ADR-173 y el resto de los flujos de Producto/Duración/Tarifa no se rompieron).

### ADR-200 — "Dirección de facturación" (Orden de Servicio) pasa a ser SIEMPRE de solo lectura

- **Estado:** aceptada · **Fecha:** 2026-10-14 (petición del usuario, con captura): en
  "Nueva Orden de Servicio" (sección "Facturación"), el campo "Dirección de facturación"
  se podía editar a mano aunque viniera autocompletado del Anunciante/Agencia (ADR-181)
  — pidió que fuera de solo lectura, sin permitir modificar su valor.
- **Disyuntiva planteada al usuario:** hoy, si el Anunciante/Agencia elegido NO tiene
  domicilio capturado en su catálogo, el campo se VACÍA a propósito para que el usuario
  lo escriba a mano (mismo ADR-181) — hacerlo 100% de solo lectura cierra esa vía de
  captura manual. Se preguntó y el usuario confirmó **solo lectura SIEMPRE** (preferido
  sobre "solo lectura solo cuando ya trae un valor"): si falta el domicilio, se corrige
  en el catálogo de Anunciante/Agencia, no en la Orden de Servicio.
- **Decisión:** el `<textarea>` cambia de `disabled={congelado}` a `readOnly`
  incondicional — ya no depende de si la orden está congelada, nunca es editable a mano.
  `readOnly` (no `disabled`) para que el valor se siga mandando con React Hook Form
  igual que antes (los `setValue` programáticos de ADR-181 al elegir Anunciante/Agencia
  no se ven afectados, solo se bloquea la escritura del usuario) y para reusar el mismo
  estilo visual atenuado que ya define `.ftxt:read-only, .ftxt:disabled` en el tema.
- **Consecuencia:** se pierde la captura manual de la dirección de facturación cuando el
  catálogo no tiene domicilio — aceptado explícitamente por el usuario; el domicilio
  faltante se debe capturar en el catálogo de Anunciante/Agencia, no aquí.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; suite
  `OrdenClienteForm.test.tsx` 46/46 sin regresiones.

### ADR-201 — "Facturación múltiple" se separa en dos modos mutuamente excluyentes: por Anunciante (directo) y por Agencia

- **Estado:** aceptada · **Fecha:** 2026-10-15 (petición del usuario, probando en vivo con
  2 OC — una "Facturación directa al cliente" vía `Grupo Femsa`, otra "Facturación a la
  Agencia" vía `OMD México`): una factura múltiple no puede mezclar receptores (ya lo
  rechazaba el alta — "no se pueden mezclar órdenes facturadas a la agencia con otras
  facturadas directo", línea de `_receptor_de`/`create()` en `factura_cliente.py`), pero
  la bandeja de "Facturar Múltiples Órdenes" (ADR-064) no lo anticipaba: si un anunciante
  tenía órdenes directas Y vía agencia mezcladas, el combo las ofrecía juntas y el usuario
  se enteraba del choque hasta que el alta lo rechazaba. Pidió, además, clonar el flujo
  para poder agrupar por AGENCIA (no solo por anunciante).
- **Decisión:**
  1. **Backend (`factura_cliente.py`):** `OrdenesPorFacturarRepository.listar()` ahora,
     cuando recibe `anunciante_id`, SOLO trae órdenes DIRECTAS de ese anunciante
     (`facturacion_directa_cliente == True OR agencia_id IS NULL`, el mismo criterio de
     `_receptor_de`) — las "vía agencia" de ese mismo anunciante quedan fuera. Nuevo
     parámetro `agencia_id`, espejo invertido: solo trae las "vía agencia" de esa agencia
     (`agencia_id == X AND facturacion_directa_cliente == False`). `anunciantes_facturables`
     aplica el mismo filtro "solo directas" al CONTEO del combo (para que combo y bandeja
     siempre coincidan); nuevo `agencias_facturables` (y su schema `AgenciaFacturable`,
     endpoint `GET /ordenes-por-facturar/agencias`), espejo invertido.
  2. **Frontend (`ListasParaFacturarPage.tsx`):** el booleano `multiple` se reemplaza por
     `modoMultiple: "ninguno" | "anunciante" | "agencia"` — los dos checks ("Facturar
     Múltiples Órdenes por Anunciante", renombrado, y el nuevo "...por Agencia", clon del
     primero) son mutuamente excluyentes: marcar uno apaga el otro (`onElegirModo`). El
     combo de Agencia usa el mismo criterio que el de Anunciante — `useAgenciasFacturables`
     solo se activa (`enabled`) en modo "agencia"; "Seleccionar Agencia" en vez de
     "Seleccionar Anunciante". El botón "Generar Factura Múltiple" y el resumen de
     seleccionadas son compartidos entre ambos modos (nunca están activos los dos a la
     vez). `.combo-anunciante` (CSS) se renombra a `.combo-multiple` — ya es compartida.
  3. **El modo normal** (una tarjeta a la vez, sin ningún check marcado) NO cambia: sigue
     mostrando ambos tipos de orden mezclados, porque cada tarjeta se factura sola y ya
     resuelve su propio receptor correctamente (verificado en la sesión anterior).
- **Consecuencia:** ninguna negativa — el modelo de datos no cambia (mismo
  `facturacion_directa_cliente`/`agencia_id` de siempre); solo se endurece el filtro de
  2 endpoints de solo lectura y se clona una pantalla ya existente.
- **Verificado:** backend, `ruff check` limpio; 3 pruebas existentes de la bandeja/combo
  por anunciante actualizadas (`_orden(..., directa=True)` — antes usaban el default
  `directa=False`, que con el filtro nuevo las habría excluido) + 5 pruebas nuevas (bandeja
  y combo por anunciante descartan vía-agencia; bandeja y combo por agencia descartan
  directas; RBAC del combo de agencias) — suite completa del backend sin regresiones.
  Frontend, `tsc --noEmit`/`eslint` limpios; `ListasParaFacturarPage.test.tsx` 12/12 (las 5
  pruebas de facturación múltiple existentes re-etiquetadas a "por Anunciante" + 3 nuevas:
  revela combo de agencia, filtra por agencia, mutuamente excluyentes); suite de
  `facturacion` completa 96/96 sin regresiones.

### ADR-202 — "Facturas al cliente" se ordena por Fecha y No. factura, ambas descendentes

- **Estado:** aceptada · **Fecha:** 2026-10-15 (petición del usuario): la tabla de
  "Facturas al cliente" no tenía un orden definido con sentido de negocio —
  `FacturaClienteRepository` nunca pasó `default_order_by` a `BaseRepository`, así que
  caía a su *fallback* (orden por `factura_id`, un UUID sin significado cronológico).
  Pidió orden descendente por Fecha (`fecha_factura`) y, como criterio secundario
  también descendente, por No. factura (`numero_factura`) — desempata varias facturas
  capturadas el mismo día (p. ej. una factura múltiple junto con otras).
- **Decisión:** `get_factura_cliente_service()` pasa
  `default_order_by=[FacturaCliente.fecha_factura.desc(), FacturaCliente.numero_factura.desc()]`
  al construir el repositorio — a diferencia de `FacturaAgencia`/`FacturaAfiliado`/
  `FacturaVendedor` (ADR-086, que ordenan por `created_at.desc()`, el momento del alta),
  aquí se usa literalmente lo que pidió el usuario: Fecha y No. factura, no la fecha de
  captura en el sistema. Sin cambios en frontend: la tabla ya pinta `items` tal cual los
  entrega el backend, sin re-ordenar localmente.
- **Consecuencia:** ninguna negativa — cambio de solo lectura, no toca el modelo de
  datos ni el alta.
- **Verificado:** backend, `ruff check` limpio; prueba nueva (3 facturas con fechas y
  números distintos, confirma el orden exacto `fecha desc, numero_factura desc`); suite
  completa del backend sin regresiones.

### ADR-203 — Fix del adjunto XML (acepta UTF-16) y nuevo visor de PDF para "Facturas al cliente"

- **Estado:** aceptada · **Fecha:** 2026-10-15 (petición del usuario, con captura): al
  cargar un XML de prueba (editado a mano en Notepad) en "Cargar XML del CFDI", el
  backend lo rechazaba con "El contenido del archivo no corresponde a la extensión
  declarada." — bug real. Pidió además poder DESCARGAR y, sobre todo, VER/IMPRIMIR el
  PDF ya cargado con un visor como el de los PDFs de Órdenes, no solo descargarlo.
- **Causa del rechazo de XML:** `_MAGIC_POR_EXTENSION["xml"]` solo contemplaba la
  declaración `<?xml` en UTF-8 (con o sin BOM) — Notepad en Windows, en su diálogo
  "Guardar como", ofrece una opción histórica "Unicode" que en realidad escribe
  **UTF-16 LE con BOM** (y "Unicode big endian" = UTF-16 BE); en UTF-16 cada carácter
  ocupa 2 bytes, así que los bytes de "<?xml" son completamente distintos a los de
  UTF-8 — la firma nunca podía casar.
- **Decisión:**
  1. **Backend (`documentos.py`):** `_MAGIC_POR_EXTENSION["xml"]` agrega las firmas
     `BOM_UTF16_LE + "<?xml".encode("utf-16-le")` y `BOM_UTF16_BE + "<?xml".encode("utf-16-be")`
     — sigue sin aceptar un "<" suelto (HTML/texto plano con extensión `.xml` renombrada
     sigue rechazándose, prueba nueva lo confirma), solo amplía las codificaciones
     válidas de un XML real.
  2. **Frontend — visor de PDF (ADR-201 en espíritu, nuevo aquí):** se extrae la lógica
     del visor de `ordenes/adapters/pdfsApi.ts` (pestaña nueva, `<embed>`, barra con
     "Cerrar" — el visor nativo del navegador ya trae imprimir/descargar) a
     `shared/lib/visorPdf.ts` (`abrirVisorPdf(blob, titulo)`), reusada por AMBOS módulos
     en vez de duplicar el HTML del visor. Nuevo método
     `adjuntosFacturacionApi.verEnVisor(ref)` (aparte de `ver()`, que se queda igual y
     sigue forzando descarga — no se tocan sus otros 3 llamadores en
     FacturaAfiliado/Agencia/Vendedor). `AdjuntoFacturaInput.tsx` (compartido por los 4
     tipos de factura) agrega un botón "Ver" junto a "Descargar", SOLO para adjuntos
     `_pdf` (`tipo.endsWith("_pdf")`) — un XML no tiene un visor visual equivalente con
     sentido.
- **Consecuencia:** ninguna negativa — el fix de XML es aditivo (más codificaciones
  válidas, no menos seguridad); el visor reusa exactamente el mismo mecanismo ya
  verificado en Órdenes.
- **Verificado:** backend, `ruff check` limpio; 3 pruebas nuevas en
  `test_facturacion_adjuntos.py` (XML UTF-16 LE/BE aceptado; un XML falso con extensión
  `.xml` sigue rechazado); suite completa del backend sin regresiones. Frontend,
  `tsc --noEmit`/`eslint` limpios; suite de `facturacion` 96/96 y
  `OrdenEstacionDetailPanel.test.tsx` 14/14 (confirma que refactorizar el visor a
  `shared/lib/visorPdf.ts` no rompió el de Órdenes) sin regresiones.

### ADR-204 — El adjunto XML ya no exige la declaración `<?xml ...?>` (corrige ADR-203, sigue sin pasar binarios)

- **Estado:** aceptada · **Fecha:** 2026-10-15 (petición del usuario, con captura): tras
  ADR-203 (que amplió la firma a UTF-16), un XML de prueba armado a mano en Notepad
  SEGUÍA rechazándose — "quiero que cargue solo archivos xml". La causa: el archivo de
  prueba no traía el prólogo `<?xml version="1.0"?>` (el usuario escribió directo el
  elemento raíz), y la validación de ADR-203 seguía exigiendo ESA declaración exacta en
  alguna de sus 4 codificaciones — nunca contempló que el prólogo es **opcional** en la
  especificación XML.
- **Decisión:** se reemplaza la tabla de firmas fijas por `_parece_xml(contenido)`: le
  quita el BOM si lo detecta (UTF-8 o UTF-16 LE/BE — las 3 codificaciones reales vistas
  hasta ahora), decodifica un fragmento inicial con la codificación correspondiente,
  recorta espacios en blanco iniciales y solo exige que lo que quede empiece con `"<"`.
  Ya no importa si el documento trae o no el prólogo `<?xml ?>` — un XML que arranca
  directo con `<cfdi:Comprobante>` (o cualquier otro elemento raíz) pasa igual.
- **Qué se pierde (aceptado a propósito):** esta heurística ya NO distingue XML de HTML
  u otro texto plano que también empiece con `<` — se vuelve a la frontera de seguridad
  real que de verdad importa aquí (bloquear binarios/ejecutables disfrazados de `.xml`,
  ninguno de los cuales arranca con ese carácter), no "es XML válido" en sentido
  estricto. Aceptable: es un campo interno de captura de un documento de negocio (el XML
  del CFDI), no una superficie que se ejecuta o renderiza en ningún lado peligroso.
- **Consecuencia:** `test_subir_xml_falso_sigue_rechazado` (ADR-203, probaba HTML) se
  reemplaza por `test_subir_binario_renombrado_a_xml_sigue_rechazado` (prueba con la
  firma `MZ` de un ejecutable) — HTML ya NO es el caso de rechazo correcto bajo el nuevo
  criterio, documentado explícitamente arriba.
- **Verificado:** backend, `ruff check` limpio; prueba nueva (XML sin prólogo se acepta)
  + prueba reemplazada (binario con firma `MZ` sigue rechazado); suite completa del
  backend sin regresiones (13/13 en `test_facturacion_adjuntos.py`).

### ADR-205 — Cada campo de adjunto de Facturación (XML/PDF) solo admite SU propia extensión en el selector de archivos

- **Estado:** aceptada · **Fecha:** 2026-10-15 (petición del usuario, con captura): el
  botón "Cargar XML del CFDI" dejaba elegir un PDF (o cualquier otro formato) desde el
  explorador de Windows — "corrige el botón para [que] solo admita [su propia extensión,
  en vez de] admitir pdf [también]".
- **Causa:** `AdjuntoFacturaInput.tsx` (compartido por los 4 tipos de factura —
  Cliente/Afiliado/Agencia/Vendedor, 8 variantes de `tipo`, todas terminadas en
  `_pdf`/`_xml`) usaba el MISMO `accept` global (`ADJUNTO_FACTURACION_ACCEPT`, las 9
  extensiones de TODO el módulo: pdf/doc/docx/xls/xlsx/jpg/jpeg/png/xml) para los dos
  campos de cada formulario, sin importar si el campo era de XML o de PDF — y la
  validación del front (antes de llegar al backend) tampoco distinguía, aceptando
  cualquiera de las 9.
- **Decisión:** `accept` y la validación de extensión del front ahora se derivan de
  `tipo.endsWith("_pdf")` — cada campo se acota a SU propia extensión
  (`accept=".xml"` o `accept=".pdf"`, exclusivamente), igual en los 4 módulos que
  reusan el componente. El backend (`leer_adjunto`) NO se tocó: sigue aceptando
  cualquiera de las 9 extensiones del módulo sin importar `tipo` (el router genérico de
  adjuntos no vincula `extensiones_permitidas` a `tipo` — tocar eso es un cambio
  estructural más grande, fuera de lo pedido, que es específicamente sobre el selector).
- **Consecuencia:** ninguna negativa — cambio 100% de UX en el front; el backend sigue
  siendo la validación real y no cambia.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; 5 pruebas nuevas en
  `AdjuntoFacturaInput.test.tsx` (accept correcto por tipo, un PDF se rechaza en el
  campo de XML sin llegar a `subir()`, un XML válido sí sube, un DOCX se rechaza en el
  campo de PDF); suite completa de `facturacion` 101/101 sin regresiones.

### ADR-206 — El detalle de "Facturas al cliente" permite ver/descargar el PDF ya timbrado

- **Estado:** aceptada · **Fecha:** 2026-10-15 (petición del usuario, con captura): una
  vez que la factura está `timbrada` (o más adelante en el flujo: `entregada`/`cobrada`),
  el panel de detalle ("Datos del timbrado") no ofrecía forma de ver ni descargar el PDF
  ya cargado durante el registro del timbrado (`RegistrarTimbradoForm.tsx`) — solo se
  podía desde la propia pantalla de captura. Pidió un botón de descarga y otro de visor
  de solo consulta.
- **Decisión:** en la sección "Datos del timbrado" de `FacturasClientePage.tsx`, cuando
  `selected.pdf_path` existe (es opcional al registrar el timbrado — "la pantalla
  aprobada no lo marca como obligatorio", así que puede faltar), se agregan dos botones:
  **"Ver factura"** (`adjuntosFacturacionApi.verEnVisor`, el mismo visor de solo
  consulta —pestaña nueva, `<embed>`, imprimible desde ahí— que ya usa
  `AdjuntoFacturaInput`, ADR-203) y **"Descargar PDF"** (`adjuntosFacturacionApi.ver`,
  fuerza la descarga). Mismos endpoints de siempre, sin cambios de backend — ambos
  reciben directamente `selected.pdf_path` como `ref`.
- **Ajuste (mismo día, petición del usuario):** "quiero que también pueda descargar
  tanto el PDF como el XML, aunque solo pueda visualizar el PDF" — se agrega un tercer
  botón, **"Descargar XML"**, condicionado a `selected.xml_path` (independiente de si
  hay o no `pdf_path` — cada botón aparece según su propio adjunto exista). El XML
  sigue SIN botón de "Ver" (ADR-203: no es un documento visual, no tiene un visor con
  sentido) — se reutiliza la misma función genérica `descargarAdjuntoFactura(ref)` para
  PDF y XML, ya que ambas descargas son idénticas (`adjuntosFacturacionApi.ver`), solo
  cambia qué `ref` reciben.
- **Consecuencia:** ninguna negativa — cambio 100% de lectura, reusa infraestructura ya
  existente.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; 3 pruebas en
  `FacturasClientePage.test.tsx` (con `pdf_path` Y `xml_path` ofrece los 3 botones y cada
  uno llama a la función correcta con el `ref` correcto, sin "Ver XML"; sin ninguno de
  los dos no aparece nada; solo `xml_path` ofrece únicamente "Descargar XML"); suite
  completa de `facturacion` 104/104 sin regresiones.

### ADR-207 — El nombre de archivo cargado se trunca a un largo fijo (ya no por CSS) con tooltip del nombre completo

- **Estado:** aceptada · **Fecha:** 2026-10-15 (petición del usuario, con captura): al
  cargar un XML/PDF con nombre largo (p. ej. "factura_prueba_corregida.xml") en
  "Registrar respuesta del timbrado", el nombre desbordaba el `.dropzone` dentro del
  grid de 2 columnas (XML/PDF) — el truncado por CSS (`text-overflow: ellipsis`) no
  alcanzaba a contenerlo y aparecía scroll horizontal en todo el panel.
- **Decisión:** nueva función `truncarNombreArchivo()` en `AdjuntoFacturaInput.tsx` — ya
  no depende del ancho disponible (el bug original): corta la raíz del nombre a las
  primeras 5 letras + `"..."` + la extensión SIN su propio punto (`"factu...xml"`, no
  `"factu....xml"` — los `"..."` ya hacen de separador, dos puntos juntos se veía raro).
  El nombre completo (el `ref` de almacenamiento, UUID incluido) se expone en un
  `title` nativo sobre el mismo `<span>` — tooltip del navegador al pasar el mouse, sin
  JS adicional. Afecta a los 4 tipos de factura (Cliente/Afiliado/Agencia/Vendedor,
  mismo componente compartido).
- **Consecuencia:** ninguna negativa — cambio 100% visual; 3 pruebas preexistentes
  (`FacturaAfiliadoForm`/`FacturaAgenciaForm`/`FacturaVendedorForm`, cada una verificaba
  que se mostrara el `ref` COMPLETO tras subir un PDF) se actualizan para esperar el
  nombre truncado y comprobar el `title` en su lugar — ya no es el comportamiento real.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; 2 pruebas nuevas en
  `AdjuntoFacturaInput.test.tsx` (nombre largo se trunca con el `title` correcto; nombre
  corto —5 letras de raíz o menos— no se trunca); suite completa de `facturacion`
  106/106 sin regresiones.

### ADR-208 — El detalle de "Órdenes de Servicio" (F1) agrega una sección "Factura" con Ver/Descargar, una vez facturada

- **Estado:** aceptada · **Fecha:** 2026-10-16 (petición del usuario, con 3 capturas): en
  "Facturas al cliente" (F2) ya existían "Ver factura"/"Descargar PDF"/"Descargar XML"
  (ADR-206/207), pero una vez que la Orden de Servicio llega a "Facturada" (o "Cobrada")
  no había forma de verlos desde SU PROPIO detalle en Órdenes (F1) — había que ir a
  buscar la factura en Facturación. Pidió los mismos botones, en una sección propia,
  directo en el detalle de la orden.
- **Decisión:**
  1. **Nuevo hook `useFacturaDeOrden(ordenId)`** (`facturacion/hooks.ts`) — reusa
     `facturaClienteApi.list({ orden_id })` (el filtro ya existía en el backend, sin
     cambios). Puede traer más de una factura (una cancelada de un intento previo,
     ADR-047 permite refacturar): el llamador se queda con la primera cuyo
     `estado_facturacion !== "cancelada"`.
  2. **`OrdenClienteDetailPanel.tsx`** importa este hook y `adjuntosFacturacionApi`
     DIRECTO del módulo de Facturación — Ordenes (F1) depende de Facturación (F2) aquí a
     propósito, en el MISMO sentido que ya depende el backend (`factura_cliente.py`
     importa de `orden_cliente.py`, nunca al revés): es Facturación quien conoce el
     modelo de `FacturaCliente`, Ordenes solo lo consulta de solo lectura por
     `orden_id`. La consulta solo se activa (`enabled`) cuando `rootState(estatus_orden)
     >= 4` ("Facturada" 4.1/4.2 o "Cobrada" 5) — antes de eso no existe ninguna factura
     para esa orden, pedirla sería una consulta inútil.
  3. **Sección "Factura"** nueva (separada de "Documentos", que es sobre ODC/carta de
     conciliación de cierre) — mismo patrón que `FacturasClientePage.tsx`: "Ver
     factura"/"Descargar PDF" si hay `pdf_path`, "Descargar XML" si hay `xml_path`
     (independientes); si la orden ya factura pero ningún adjunto se cargó todavía, un
     mensaje muted lo explica en vez de no mostrar nada.
- **Consecuencia:** ninguna negativa — cambio de solo lectura; introduce la PRIMERA
  dependencia de Ordenes hacia Facturación en el frontend (documentada arriba, con
  justificación explícita de por qué es el sentido correcto).
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios. `OrdenClienteDetailPanel`
  y `OrdenClienteListPage` ahora usan `useQuery` (vía el nuevo hook) y sus pruebas
  necesitaban `QueryClientProvider` + mock de `@/modules/facturacion/api` (antes no lo
  llevaban, el panel no tenía ninguna consulta de red) — se agregó a ambos archivos. 4
  pruebas nuevas en `OrdenClienteDetailPanel.test.tsx` (antes de "facturada" no pide
  nada; con PDF y XML ofrece los 3 botones y cada uno llama lo correcto; sin ningún
  adjunto explica que falta cargarlos; una factura cancelada se ignora y se usa la
  vigente); suites completas de `ordenes` y `facturacion` 365/365 sin regresiones.

### ADR-209 — "Cerrar orden" quita la casilla de confirmación: cargar los documentos (o no) y el botón ya es suficiente

- **Estado:** aceptada · **Fecha:** 2026-10-16 (petición del usuario, con captura): la
  pantalla "Cerrar orden" (estado 2 → 3 de la OC) tenía una casilla "Confirmo que la
  información de cierre es correcta." que bloqueaba el botón "Cerrar orden → Estado 3"
  hasta marcarla — un paso extra que ya no se usará: con cargar los documentos (o
  aceptar cerrarla sin ellos, la advertencia ámbar existente ya avisa de eso) y darle al
  botón es suficiente.
- **Decisión:** `CierreOCForm.tsx` quita el estado `confirmado`, la casilla y su
  `<label>`, y el botón "Cerrar orden → Estado 3" deja de depender de él
  (`disabled={submitting}` a secas, sin el `title` explicativo que ya no aplica). Nada
  más cambia: la advertencia ámbar de documentos faltantes, el resumen de
  transmitido/vendido y los montos de comisión siguen igual.
- **Consecuencia:** ninguna negativa — no había ninguna prueba que cubriera este
  formulario todavía (hueco preexistente, cerrado de paso con esta misma tarea).
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios; nuevo
  `CierreOCForm.test.tsx` (2 pruebas: la casilla ya no aparece; el botón está habilitado
  desde el inicio, incluso sin documentos cargados, y `onConfirmar` recibe
  `documentosFaltantes: ["odc_cerrada", "carta_conciliacion"]`); suite completa de
  `ordenes` 261/261 sin regresiones.

### ADR-210 — "Clonar" una Orden de Transmisión (manera 1: desde el modal post-guardado; manera 2: desde la lista, solo en 2.1)

- **Estado:** aceptada · **Fecha:** 2026-10-16 (petición del usuario): al guardar una
  Orden de Transmisión (OE), el modal "¿Deseas generar otra...?" (ADR-116) ofrecía solo
  "Sí, generar otra" (en blanco) y "No, ir a la lista". Se agrega un tercer botón
  "Clonar": regresa al mismo formulario de ALTA, pero precargado con los datos de la OE
  que se acaba de guardar, para que el usuario le dé un vistazo rápido y solo "Guardar"
  o ajuste lo que cambie (p.ej. otra estación de la misma plaza con fechas/spots
  idénticos).
- **Qué SÍ se clona:** Estación, Producto, Duración, Tarifa por spot, Spots
  bonificables, Observaciones de la estación, el Período de transmisión completo
  (fecha/hora inicio/hora fin/spots de cada día ya capturado — se ve de inmediato en la
  tabla, sin que el usuario tenga que volver a teclearlo) y, desde el Fix 3 (abajo), el
  Material a Transmitir.
- **Qué NO se clona — y por qué:**
  - **El motivo del cambio de tarifa** (texto/selección de "Motivo del cambio de
    tarifa"): es un campo transitorio (`OrdenEstacionInput.motivo_cambio_tarifa`, "no
    persiste como campo propio") que el backend tampoco expone de vuelta — no hay de
    dónde copiarlo. Ver Fix 2 (abajo): si la tarifa clonada diverge del catálogo, el
    selector igual aparece de inmediato para que el usuario lo vuelva a elegir.
  - **`orden_estacion_dia_id` / `orden_estacion_audio_id` / `cancelada` / `hora_real`**
    de cada fila del período: pertenecen a la OE anterior (historial, asignación de
    audio ya resuelta) — las filas clonadas nacen como días NUEVOS, sin ese equipaje.
- **Decisión (implementación):**
  - `OrdenEstacionForm` gana una prop `clonarDesde?: OrdenEstacion`, **separada** de `oe`
    (edición) — `isEdit = oe != null` no cambia. `const origen = oe ?? (!isEdit ?
    clonarDesde : undefined)` es la única fuente de los valores iniciales de los campos
    simples; el período se inicializa aparte, despojando los 4 campos de historial
    mencionados arriba. Si llegan `oe` y `clonarDesde` a la vez, `oe` manda (no debería
    pasar en la práctica: la pantalla nunca los pasa juntos).
  - `ConfirmDialog` (`shared/ui`) gana un tercer botón opcional (`extraLabel`/`onExtra`,
    entre Cancelar y Confirmar) — los 8 llamadores existentes no los pasan, así que no
    cambia nada para ellos.
  - `OrdenEstacionListPage` guarda la OE de origen en un estado `clonarDesde`, lo pasa al
    formulario, y lo limpia (`null`) en cualquier otro camino de salida de "new"
    (generar otra en blanco, cancelar, el botón "+ Nueva Orden de Transmisión" del
    toolbar) para que nunca se arrastre a un alta que no pidió clonar nada.
  - Verificado explícitamente que esto no rompe reglas existentes: ADR-199 (cambiar de
    estación limpia Producto/Duración/Tarifa) sigue funcionando porque el clon arranca
    con `estacionId` ya lleno, así que un cambio posterior de estación limpia
    correctamente la tarifa heredada; el auto-sugerido de tarifa (ADR-183b) no
    sobrescribe la tarifa clonada al montar (`ultimaSugeridaRef` nace `null`).
- **Manera 2 (petición del usuario, agregada el mismo día): clonar desde la lista.** La
  tabla de "Órdenes de Transmisión" (`OrdenEstacionListPage.tsx`) gana una columna
  "Acciones" al final, con un botón "📋 Clonar" — **visible solo en los renglones en
  sub-estado 2.1 "Asignada al afiliado"** (`oe.estatus === "asignada_afiliado"`; antes de
  que la OE avance de sub-estado tiene más sentido partir de ella para capturar otra
  igual). El clic lleva `e.stopPropagation()` (no selecciona la fila ni abre el panel de
  detalle) y reutiliza el mismo mecanismo de la manera 1: fija la OC de origen
  (`ocParaNuevaActual = oe.orden_id`, de solo lectura, igual que el resto de altas con OC
  ya elegida) y manda `clonarDesde = oe` al formulario de alta. A diferencia de lo que
  parecía sugerir la captura que trajo el usuario (Estación en gris), el selector de
  Estación YA estaba completamente editable al clonar desde la manera 1 — se bloquea
  solo en modo EDICIÓN (`disabled={isEdit}`), que un clon nunca activa; no hizo falta
  ningún cambio ahí, solo confirmarlo con una prueba.
- **Verificado:** frontend, `tsc --noEmit`/`eslint` limpios. Pruebas nuevas: 4 en
  `OrdenEstacionForm.test.tsx` (precarga de campos simples y del período sin ids de
  historial; `isEdit` permanece `false`, `onGuardar` se llama con la firma de alta
  —`(ocId, input)`—, nunca la de edición; si llegan `oe` y `clonarDesde` juntos, `oe`
  manda) y 4 en `OrdenEstacionListPage.test.tsx` (manera 1: el botón "Clonar" del modal
  deja al usuario en el alta con los datos precargados, "Sí, generar otra" tras un clon
  no arrastra la clonación al siguiente alta en blanco; manera 2: el botón de la tabla
  solo aparece en 2.1, y al usarlo el selector de Estación sigue editable). Suite
  `ordenEstacion`/`ordenes` sin regresiones (71/71 en los 3 archivos de este módulo,
  repetida 3 veces para descartar flakiness).

**Fix (mismo día, reportado por el usuario en vivo): "Cancelar" tras clonar desde la
lista (manera 2) expulsaba a "Órdenes de Servicio" en vez de quedarse en "Órdenes de
Transmisión".** Causa: `onCancelar` del alta reusa la regla de ADR-116 ("si hay una OC
fija, cancelar regresa a Órdenes de Servicio") — correcta para el flujo que SÍ viene de
ahí ("+ Asignar estaciones"), pero la manera 2 también fija la OC (`ocParaNuevaActual =
oe.orden_id`) sin haber pasado nunca por esa pantalla. Se agrega un estado
`clonadoDesdeLista` (true solo cuando el alta se originó con el botón "📋 Clonar" de la
tabla; se resetea en cualquier otra entrada a "new" — toolbar, "generar otra", "no ir a
la lista"), que hace que "Cancelar" se quede en `setModo("view")` en vez de navegar
afuera. **Verificado:** `tsc`/`eslint` limpios; nueva prueba en
`OrdenEstacionListPage.test.tsx` (clonar desde la tabla y cancelar se queda en "Órdenes
de Transmisión", `onVerOC` nunca se llama) — confirma además que el comportamiento
ORIGINAL de ADR-116 (cancelar con OC fija vía "+ Asignar estaciones" SÍ regresa a
Órdenes de Servicio) sigue intacto. Suite `ordenes` 270/270 sin regresiones.

**Fix 2 (mismo día, reportado por el usuario en vivo): al clonar una OE cuya tarifa ya
diverge de la sugerida del catálogo, el guardado fallaba contra el backend sin forma de
corregirlo — el selector de "Motivo del cambio de tarifa" nunca aparecía.** Causa:
`requiereMotivoTarifa` (ADR-183b) depende de `tarifaEsUltimoCampoTocado` — una bandera
que solo se activa cuando el USUARIO edita la tarifa a mano; al clonar, el valor llega
precargado programáticamente, así que nada cuenta como "tocado" y la bandera se queda en
`false`. El backend, en cambio, exige el motivo en TODO alta (`OrdenEstacionCreate`) con
tarifa divergente, sin la excepción de "no tocaste nada" que sí aplica al editar (ADR-162
— ahí la divergencia ya quedó auditada en el registro existente; un clon es una entidad
NUEVA, sin ese registro previo). Resultado: Guardar pasaba la validación del frontend,
pero el backend lo rechazaba con un mensaje crudo y el campo para corregirlo seguía
oculto. **Decisión:** nuevo efecto en `OrdenEstacionForm.tsx`, solo al montar un clon,
que marca la tarifa como "tocada" si YA diverge de la sugerida en cuanto el catálogo
resuelve (`tarifaSugerida`) — así el selector aparece desde el primer render y la
validación del frontend coincide con la del backend. El motivo en sí (texto/selección)
nunca se clona — es un campo transitorio (`OrdenEstacionInput.motivo_cambio_tarifa`, "no
persiste como campo propio") que el backend tampoco expone de vuelta, así que no hay de
dónde copiarlo; el usuario simplemente vuelve a elegirlo para la OE nueva. **Verificado:**
`tsc`/`eslint` limpios; nueva prueba en `OrdenEstacionForm.test.tsx` (clonar con tarifa
divergente muestra el selector sin tocar nada, bloquea Guardar hasta elegir un motivo, y
lo manda al backend). Suite `ordenes` 271/271 sin regresiones.

**Fix 3 (mismo día, a petición del usuario): el Material a Transmitir SÍ se clona.**
El usuario preguntó por qué los audios no se podían clonar; se le explicaron 2 opciones
(exponer la referencia de S3 en el backend vs. descargar+re-subir solo desde el
frontend) y eligió la primera. **Backend:** `OrdenEstacionAudioRead`
(`backend/app/modules/ordenes/orden_estacion.py`) agrega el campo `ref: str` — ya
existía en el modelo ORM (`OrdenEstacionAudio.ref`, `Unicode(500)`), así que no hizo
falta ninguna migración, solo exponerlo en el schema de respuesta de
`GET /ordenes/estaciones/{id}/audios` (`from_attributes=True` lo toma automático). No es
un dato sensible: el mismo `ref` ya viaja al cliente desde
`POST /ordenes/material-staging` al subir un audio nuevo. **Frontend:** el `ref` se
agrega a `OrdenEstacionAudioApiDTO`/`OrdenEstacionAudio` (`types.ts`) y a
`ordenEstacionAudioFromApi`; `OrdenEstacionForm.tsx` gana un efecto (solo al montar un
clon) que llama `listarAudiosOrdenEstacionApi(clonarDesde.id)` y precarga
`audiosStaging` con esos mismos `ref` — CERO descarga/re-subida del archivo, mismo
mecanismo que ya usa ADR-109 para material recién elegido en esta misma captura. Un
mensaje "Cargando material de la Orden de Transmisión clonada…" cubre el breve instante
de la consulta; si falla, el material simplemente queda vacío (el usuario lo sube a
mano, como en cualquier alta) en vez de bloquear el formulario. El input de archivo se
deshabilita mientras esa consulta está en vuelo, para que no se pise con algo que el
usuario suba manualmente justo en ese momento. **Verificado:** backend —
`ruff` limpio, suite `pytest -k orden` 206/206 sin regresiones (incluye los 22 tests de
`test_f1_07_material_a_transmitir.py`, que no asumían un set cerrado de campos en la
respuesta). Frontend — `tsc`/`eslint` limpios; nueva prueba en `OrdenEstacionForm.test.tsx`
(clona el material vía `ref`, en el orden correcto, sin pasar por "Sin audios elegidos
todavía." ni por el input de archivo, y manda exactamente esos `ref` al backend); las
pruebas existentes de clonado que asumían "el material nunca se clona" se actualizaron
para esperar (`findByText`) a que se resuelva esa consulta antes de revisar el estado del
Material a Transmitir. Suite `ordenes` 272/272 sin regresiones (repetida 3 veces para
descartar flakiness). Nota aparte: la corrida completa de Vitest del frontend mostró 12
pruebas fallando en `apiClient`/`LoginPage`/`RequireSession`/`RequireArea` — confirmado
que son preexistentes y no relacionadas (fallan igual en aislamiento, sin tocar ningún
archivo de este cambio).

**Fix 4 (mismo día, reportado por el usuario en vivo): el material clonado aparecía en
la lista de "Material a Transmitir", pero ningún día de la tabla lo traía YA elegido en
su columna "Material a Transmitir".** Causa: las filas clonadas nacen sin
`orden_estacion_audio_id` (son días nuevos — ver arriba) y esa columna, en la vista
EDITABLE (`permiteAsignacionLocal`, que un alta siempre pasa), nunca calcula un default
por posición — a propósito, para no inventarle una selección al usuario en una captura
normal (`materialesAsignados` en `PeriodoTransmisionGrid.tsx`; el cálculo por posición,
`materialesConVistaPrevia`, es solo para la vista de SOLO LECTURA). **Decisión:** en el
mismo efecto del Fix 3, tras clonar los audios, se arma un mapa
`orden_estacion_audio_id` (REAL, de la OE anterior) → `ref` (del mismo audio ya clonado)
y se remapea cada día clonado por índice posicional — el período clonado es un mapeo 1:1
de `clonarDesde.periodo_transmision`, así que el índice `i` identifica al mismo día en
ambos arreglos. Esto preserva la asignación EXACTA que tenía la OE original (no un
reparto genérico por posición).

**Fix 4b (mismo día, reportado por el usuario sobre una OE real en vivo): el fix anterior
no bastaba — el caso MÁS COMÚN es justo el que se asumió "infrecuente".** Un día sin
`orden_estacion_audio_id` propio (p.ej. un solo spot con un solo material disponible, que
nunca necesitó elegirse a mano porque ADR-107 ya lo resuelve por default en la vista de
solo lectura) se clonaba igual de vacío, porque el remapeo del Fix 4 solo cubre
asignaciones EXPLÍCITAS. **Decisión:** mismo efecto, segunda pasada — los días que
siguen sin material tras el remapeo se agrupan por `fecha` (igual que la tabla) y se les
aplica `asignarPorPosicion` (la misma función que ya usa "Generar desde calendario" al
generar, importada de `CalendarioPeriodoTransmision.tsx`) sobre los `ref` recién clonados,
horneando así el mismo default que la vista de solo lectura ya calculaba al vuelo.
**Verificado:** `tsc`/`eslint` limpios; nueva prueba en `OrdenEstacionForm.test.tsx`
(reproduce el caso real reportado: un día sin asignación propia y un solo material
disponible — deja de mostrar "Elige material…") más la del Fix 4 original (una elección
puntual —no el default— se preserva tal cual, no se pisa con el reparto por posición).
Suite `ordenes` 274/274 sin regresiones.

### ADR-211 — El detalle de la Orden de Transmisión ya no permite subir material nuevo, solo ver/descargar/quitar

- **Estado:** aceptada · **Fecha:** 2026-10-17 (petición del usuario, con captura): la
  sección "Material a Transmitir" del detalle de una OE (`OrdenEstacionDetailPanel.tsx`)
  tenía el mismo componente compartido que el formulario de edición, incluido el selector
  de archivos ("Elegir archivos") para subir un audio nuevo directamente desde ahí. El
  usuario pidió quitar ese botón específicamente del detalle — para agregar material
  nuevo hay que entrar a "Editar".
- **Decisión:** `MaterialATransmitir.tsx` (compartido entre
  `OrdenEstacionDetailPanel.tsx` y `OrdenEstacionForm.tsx` en edición) gana una prop
  `permitirSubir?: boolean` (default `true`, así que la edición no cambia en nada) — en
  `false` oculta el `<input type="file">` y el indicador "Subiendo…", sin tocar la lista
  de audios ya subidos ni los botones "Descargar"/"Quitar" (el usuario solo pidió quitar
  el de subir). El detalle pasa `permitirSubir={false}`.
- **Verificado:** frontend, `tsc`/`eslint` limpios; nueva prueba en
  `OrdenEstacionDetailPanel.test.tsx` (el detalle muestra "Material a Transmitir" pero
  sin ningún `<input type="file">`) y otra en `OrdenEstacionForm.test.tsx` (la edición
  SÍ sigue mostrando el selector de archivos, sin regresión). Suite `ordenes` 276/276
  sin regresiones.

### ADR-212 — "Generar desde calendario" ya no cuenta el número de registros en el botón

- **Estado:** aceptada · **Fecha:** 2026-10-17 (petición del usuario, con captura): el
  botón de "Generar días desde calendario" (`CalendarioPeriodoTransmision.tsx`) decía
  "+ Generar N registros" (`fechasElegidas.length * spots`, con su propia pluralización)
  — el usuario pidió quitar ese contador.
- **Decisión:** el botón pasa a decir siempre "+ Generar registros", sin el cálculo ni la
  pluralización. No cambia nada más de la función `generar()` ni de la validación
  (`disabled` sigue dependiendo de `fechasElegidas.length === 0 || rangoInvalido`); el
  contador "N fecha(s) seleccionada(s)" arriba del botón tampoco cambia — el usuario
  solo pidió quitar el del botón mismo.
- **Verificado:** frontend, `tsc`/`eslint` limpios; las pruebas existentes de
  `CalendarioPeriodoTransmision.test.tsx` ya matcheaban el botón por
  `{ name: /Generar/ }` (regex genérico), así que no hizo falta tocarlas. Suite
  `ordenes` 276/276 sin regresiones.

### Fix (reportado por el usuario): prueba intermitente de "Clonar" en CI (GitHub Actions, PR #47) — timeout genérico de `waitFor`/`findBy*` bajo carga

- **Estado:** aceptada · **Fecha:** 2026-10-19. El usuario compartió el resultado de dos
  corridas de CI: la del PR #47 (merge de ADR-208 a ADR-210) falló en
  `OrdenEstacionListPage.test.tsx > ... > ADR-210: tras clonar, "Sí, generar otra" en el
  siguiente guardado ya no arrastra la clonación` ("Unable to find ... role 'button' and
  name 'Sí, generar otra'"); la del PR #48 (merge de ADR-211/ADR-212, mismo archivo de
  prueba sin cambios) pasó limpia. **No es que el PR #48 "arreglara" nada** — es la misma
  prueba, intermitente por diseño: el clonado dispara una consulta async
  (`listarAudiosOrdenEstacionApi`, ADR-210 Fix 3) que compite por CPU con el resto de la
  suite; en una corrida local aislada siempre pasa, pero bajo la carga de un runner de CI
  (menos núcleos que una máquina de desarrollo, corriendo ~16 archivos de `ordenes` en
  paralelo) puede tardar más de los 1000ms default de `waitFor` en resolver — la
  aserción es correcta, solo tarda un poco más en cumplirse.
- **Decisión (2 cambios, uno puntual y uno general):**
  1. La prueba específica del PR #47 gana una espera explícita
     (`await waitFor(() => expect(screen.queryByText("Cargando material de la Orden de
     Transmisión clonada…")).toBeNull())`) justo después de clonar, antes de seguir
     capturando — elimina la carrera puntual de raíz en vez de solo subirle el timeout.
  2. `vitest.setup.ts` sube el timeout default de `waitFor`/`findBy*` de TODO el repo de
     1000ms a 5000ms (`configure({ asyncUtilTimeout: 5000 })`, de
     `@testing-library/dom`) — más barato y más robusto que ir afinando prueba por
     prueba cada vez que la carga de CI exponga una aserción genuina pero lenta; no
     cambia ninguna prueba, solo cuánto esperan antes de darse por vencidas.
- **Verificado:** frontend, `tsc`/`eslint` limpios; suite `ordenes` 276/276 sin
  regresiones, repetida varias veces (incluida la prueba puntual del fix, 5 veces
  seguida) para confirmar que ya no es intermitente.

### ADR-213 — El detalle de la Orden de Transmisión ya no permite quitar material

- **Estado:** aceptada · **Fecha:** 2026-10-21 (petición del usuario, con captura): mismo
  criterio que ADR-211 — el usuario pidió quitar también el botón "Quitar" de cada audio
  en el detalle de la OE; ahí solo se ve/descarga, para eliminar uno hay que entrar a
  "Editar".
- **Decisión:** `MaterialATransmitir.tsx` gana una prop `permitirQuitar?: boolean`
  (default `true`, la edición no cambia en nada) — en `false` oculta el botón "Quitar" de
  cada renglón, sin tocar "Descargar" ni la lista en sí. El detalle pasa
  `permitirQuitar={false}` (junto a `permitirSubir={false}`, ya existente).
- **Verificado:** frontend, `tsc`/`eslint` limpios; nueva prueba en
  `OrdenEstacionDetailPanel.test.tsx` (un audio existente muestra "Descargar" pero no
  "Quitar") y otra en `OrdenEstacionForm.test.tsx` (la edición SÍ sigue mostrando
  "Quitar", sin regresión). Suite `ordenes` 278/278 sin regresiones.

### Fix (reportado por el usuario): warning de CI — "Node.js 20 is deprecated" en `actions/checkout`/`actions/setup-node`

- **Estado:** aceptada · **Fecha:** 2026-10-21. El resumen del workflow de GitHub Actions
  mostraba el warning "Node.js 20 is deprecated... actions/checkout@v4,
  actions/setup-node@v4... being forced to run on Node.js 24". **No es el `node-version:
  '20'` del proyecto** (ese sigue siendo la versión fijada en `.github/workflows/` y en
  `backend/CLAUDE.md`/`frontend/CLAUDE.md` para construir la app, no cambia) — es el
  runtime interno con el que GitHub ejecuta el CÓDIGO de la propia acción
  `actions/checkout`/`actions/setup-node`, que en `@v4` todavía está compilado contra
  Node 20; GitHub ya empezó a forzar Node 24 para correrlas de todos modos (y Node 20 se
  retira de los runners más adelante en 2026).
- **Decisión:** `actions/checkout@v4` → `@v6` y `actions/setup-node@v4` → `@v6` en
  `.github/workflows/backend.yml` y `frontend.yml` (las únicas 2 acciones que
  mencionaba el warning) — `@v6` ya está compilada nativamente sobre Node 24. No se tocó
  nada más: ni `node-version: '20'`, ni `astral-sh/setup-uv@v3`, ni las acciones de AWS
  (`aws-actions/*`), que no estaban en el warning.
- **Verificado:** diff mínimo (solo los 6 pines de versión, revisado a mano); no se puede
  correr GitHub Actions localmente, así que la verificación real queda pendiente del
  próximo push/merge a `main` — si algo rompiera, sería visible de inmediato en el
  resumen del workflow.

### ADR-214 — Cobranza de Facturas: quita las etiquetas "Heredado"/"Heredado, editable" del detalle

- **Estado:** aceptada · **Fecha:** 2026-10-22 (petición del usuario, con captura): el
  detalle de "Cobranza de Facturas" mostraba `<span className="fl-tag her">Heredado,
  editable</span>` junto a "Días de crédito" y `<span className="fl-tag her">Heredado
  </span>` junto a "Método de pago" — el usuario pidió quitarlas.
- **Decisión:** se borran ambos `<span>` en
  `CobranzaFacturasPage.tsx` (eran texto hardcodeado, no el componente compartido
  `FieldTag.tsx` — no hubo que tocar ningún otro llamador). Puramente visual: la palabra
  "editable" del tag no controlaba nada — el campo ya se podía editar vía el botón
  "Editar condiciones" (cambia el estado `modo` a `"editar"`), independiente del tag.
  El tag "Calc" de "Fecha estimada cobro" (mismo patrón hardcodeado, misma línea del
  archivo) se deja intacto — no fue parte de lo pedido.
- **Verificado:** frontend, `tsc`/`eslint` limpios; suite `cobranza` 15/15 sin
  regresiones (sin pruebas que dependieran de ese texto).

### ADR-215 — "Registrar pago del cliente": el botón se deshabilita en vivo en vez de no tener ninguna señal de qué falta

- **Estado:** aceptada · **Fecha:** 2026-10-22 (petición del usuario, con 2 capturas): el
  botón azul "Registrar pago" (`RegistrarPagoForm.tsx`) siempre estaba habilitado en el
  DOM — la validación de los 4 campos obligatorios (Fecha del pago, Monto aplicado,
  Método de pago, Referencia bancaria/cheque) solo corría AL HACER CLIC, dentro de
  `confirmar()`, mostrando un mensaje de error después del hecho. El usuario pidió que,
  mientras falten campos, el botón se vea inhabilitado — "que no desaparezca".
- **Decisión:** nuevo booleano derivado `camposCompletos` (fecha no vacía, monto
  numérico > 0 y ≤ `importe_pendiente_cobro`, método de pago elegido, referencia no
  vacía) calculado en cada render a partir del mismo estado que ya alimentaba
  `confirmar()` — se usa en `disabled={submitting || !camposCompletos}` del botón. El
  botón sigue SIEMPRE presente en el DOM (nunca estuvo envuelto en un condicional que lo
  ocultara); `confirmar()` se deja intacta como respaldo (defensa en profundidad, aunque
  un botón disabled no dispara `onClick`).
- **Verificado:** frontend, `tsc`/`eslint` limpios; nueva prueba
  `RegistrarPagoForm.test.tsx` (4 casos: nace deshabilitado pero presente; se habilita
  al completar los 4 campos y se vuelve a deshabilitar si se borra uno; un monto mayor
  al pendiente lo deja deshabilitado; con todo válido, llama a `onConfirm` con los datos
  correctos). Suite `cobranza` 15/15 sin regresiones.

### Fix (reportado por el usuario, con captura): "Referencia bancaria / cheque" se partía en 2 líneas y desalineaba el input con "Método de pago"

- **Causa:** la etiqueta "Referencia bancaria / cheque" (`RegistrarPagoForm.tsx`) era lo
  bastante larga para partirse en 2 líneas dentro de su columna del `.r2` (grid de 2
  columnas), mientras la etiqueta vecina "Método de pago" cabía en 1 — como cada celda
  del grid apila etiqueta + campo con flujo normal (no hay regla que las empareje), el
  input de "Referencia" quedaba más abajo que el de "Método de pago".
- **Decisión:** se acorta a "Referencia bancaria" — mismo texto que ya usa
  `MovimientoBancarioForm.tsx`/`MovimientosBancariosPage.tsx` en el mismo módulo (ADR:
  consistencia de término); el placeholder del campo (`"SPEI-XXXXXXXX / CHE-XXXXXX"`) ya
  deja claro que acepta ambos tipos de referencia, así que no se pierde información.
- **Verificado:** frontend, `tsc`/`eslint` limpios; suite `cobranza` 15/15 sin
  regresiones (la prueba nueva de ADR-215 ya usaba el placeholder, no la etiqueta, para
  ubicar el campo).

**Fix (mismo día, reportado por el usuario con captura): el placeholder
`"SPEI-XXXXXXXX / CHE-XXXXXX"` se recortaba en el input (el navegador no alcanzaba a
mostrarlo completo, cortando la palabra "CHE") — se acorta a `"SPEI-XXXXX /
CHE-XXXX"` (menos X por grupo) para que quepa completo. Pruebas actualizadas al mismo
texto (`RegistrarPagoForm.test.tsx`); suite `cobranza` 15/15 sin regresiones.**

### Fix (reportado por el usuario): "Editar condiciones" — "Guardar" se habilita solo si de verdad hay algo que guardar

- **Reporte del usuario:** "al editar el registro se oculta el botón de Guardar... si
  existe el botón solo que no se ve"; pidió que se muestre, pero inhabilitado, y que
  se habilite SOLO si se modifica algún campo. **Revisando el código:** el botón nunca
  estuvo envuelto en un condicional que lo ocultara del DOM (mismo patrón que ADR-215,
  "Registrar pago") — siempre se renderiza en `modo === "editar"`. Estaba, eso sí,
  SIEMPRE habilitado (solo `disabled={actualizar.isPending}`, sin ningún chequeo de si
  algo había cambiado) — probable causa real de la confusión del usuario: guardar sin
  haber tocado nada no hacía nada visible, dando la sensación de que el botón "no
  funcionaba"/"no estaba".
- **Decisión:** nuevo booleano derivado `huboCambiosEdicion`
  (`CobranzaFacturasPage.tsx`) que compara `diasCredito`/`metodoPagoEdit`/`comentarios`
  (el estado editable) contra `selected.dias_credito`/`metodo_pago_clave`/
  `comentarios_cobranza` (el registro ya cargado, que no cambia mientras se edita) — sin
  necesidad de guardar una copia aparte del valor original. El botón usa
  `disabled={actualizar.isPending || !huboCambiosEdicion}`: nace deshabilitado al entrar
  a editar (nada cambiado todavía), se habilita en cuanto algo diverge del original, y
  vuelve a deshabilitarse si se revierte al valor original (no hay nada que guardar).
- **Verificado:** frontend, `tsc`/`eslint` limpios; nueva prueba en
  `CobranzaFacturasPage.test.tsx` ("Guardar" nace deshabilitado pero presente, se
  habilita al cambiar "Días de crédito", se deshabilita de nuevo al revertirlo). Suite
  `cobranza` 16/16 sin regresiones.

### Fix real (reportado por el usuario, con capturas): "Guardar" SÍ estaba en el DOM al habilitarse — pero transparente, invisible contra el fondo

- **Causa raíz (corrige el diagnóstico de más arriba):** el fix anterior era correcto en
  su lógica (`huboCambiosEdicion`), pero el usuario reportó que, al modificar un campo,
  el botón "se escondía" — lo opuesto de lo esperado. Investigando el CSS: la pantalla
  de Cobranza (F3) se pinta con `rootClassName="phase-f3"`
  (`CobranzaExplorerPage.tsx`), que repinta los tokens `--phase*` a ámbar. Pero
  `theme.css` **nunca definió la variable base `--amber`** (sí existían `--amber-bg`/
  `--amber-text`/`--amber-border`, pero no el tono sólido) — ni `.phase-f3` traía su
  propio `--phase-hover` (a diferencia de `.phase-f5`, que sí lo tiene). Con `--amber`
  inválida, `.btn-phase { background: var(--phase); border-color: var(--phase); }`
  (botón "Guardar" habilitado) se quedaba SIN pintar — fondo transparente, se "perdía"
  contra el panel. El estado DESHABILITADO se veía bien porque `.btn:disabled` (al
  final de la cascada) pisa el `background` con un gris fijo (`var(--surface3)`),
  ajeno al token roto — por eso "deshabilitado" se veía normal y "habilitado" no.
- **Decisión:** se agrega `--amber: #ba7517;` a `:root` (mismo tono ya usado,
  hardcodeado, por `.btn-amber`) y `--phase-hover: #a06412;` a `.phase-f3` (mismo tono
  de `.btn-amber:hover`) — alinea F3 con el mismo patrón completo que ya tienen F1/F2/F5.
  Arregla CUALQUIER `.btn-phase` de las pantallas de Cobranza, no solo este botón
  puntual (el bug llevaba ahí desde que se introdujo `.phase-f3`, solo que ningún otro
  botón de esa fase había llegado a probarse en estado habilitado hasta ahora).
- **Verificado:** `npm run build` limpio (sin errores de sintaxis CSS); CSS compilado
  inspeccionado a mano (`--amber: #ba7517;` y `--phase-hover: #a06412;` presentes en el
  bundle); `tsc`/`eslint` limpios; suite `cobranza` 16/16 sin regresiones (cambio
  puramente de CSS, no afecta la lógica ya probada de `huboCambiosEdicion`).

### Fix (reportado por el usuario, con captura): los pills de "Estado" en Requisiciones "no filtraban" — en realidad, navegar a una "vista operativa" no remontaba el componente

- **Reporte del usuario:** al crear una requisición y moverla por sus estados, los pills
  "Por autorizar"/"Por pagar"/etc. de la pantalla "Requisiciones" "se seguían quedando en
  Todas" — al entrar a la sección "Por autorizar" del sidebar, la tabla igual mostraba
  todo. **Diagnóstico (verificado con `curl` directo al backend):** el backend SÍ
  respeta `estatus_requisicion` correctamente; `RequisicionesPage.tsx` y
  `CatalogToolbar.tsx` también — una prueba nueva (`RequisicionesPage.test.tsx`) con un
  mock que de verdad filtra por `params.estatus_requisicion` confirma que hacer CLIC en
  un pill SÍ pide y muestra la lista filtrada correctamente. El bug real estaba un nivel
  arriba: **`CobranzaExplorerPage.tsx`** renderizaba `entry.render()` sin ninguna `key`.
  "Requisiciones" (`key: "requisicion"`, sin `filtroInicial`) y "Por autorizar"
  (`key: "por_autorizar"`, `filtroInicial="pendiente"`) renderizan el MISMO componente
  `RequisicionesPage` — mismo tipo, misma posición en el árbol — así que React NO lo
  remonta al cambiar de sección del sidebar, solo actualiza props. Como
  `filtroEstatus` se inicializa con `useState(filtroInicial ?? "all")` (el inicializador
  de `useState` solo corre al MONTAR, nunca de nuevo por un cambio de props), el filtro
  interno se quedaba pegado al valor de la PRIMERA vez que esa instancia se montó —
  típicamente "all", si el usuario había entrado antes a "Requisiciones" a secas. El
  mismo par "Cobranza de facturas"/"Cobranzas vencidas" (`CobranzaFacturasPage`) tiene
  exactamente el mismo riesgo dentro del mismo registro.
- **Decisión:** `CobranzaExplorerPage.tsx` envuelve `entry.render()` en
  `<Fragment key={entry.key}>` — fuerza un remonte limpio cada vez que cambia la sección
  activa, sin ningún `<div>` extra que pudiera romper el layout (un `Fragment` no genera
  nodo DOM). Mismo patrón ya usado correctamente en `OrdenesExplorerPage.tsx`
  (`key={...filtroOC/filtroOI...}`) — Cobranza simplemente nunca lo tuvo. Catálogos y
  Seguridad no tienen este riesgo: cada entrada de su registro apunta a un componente
  DISTINTO, así que React ya los remonta de forma natural sin necesitar una `key`.
- **Verificado:** `tsc`/`eslint` limpios; nueva prueba `CobranzaExplorerPage.test.tsx`
  (2 casos, con un mock de `requisicionApi.list` que filtra de verdad: reproduce el bug
  ANTES del fix —ambas pruebas quedaban en timeout esperando un filtro que nunca se
  pedía— y pasa después); más la prueba nueva en `RequisicionesPage.test.tsx` que ya
  confirma que el filtrado en sí (sin el problema de montaje) funciona bien. Suite
  `cobranza` 20/20 sin regresiones.

### ADR-216 — Al pagar una Requisición se cierra ("pagada") la Factura de proveedor relacionada (Afiliado, Agencia y Vendedor)

- **Estado:** aceptada · **Fecha:** 2026-10-23 (petición del usuario, con captura): una
  factura de afiliado se quedaba en "Autorizada" (paso 3 de 4) aunque su requisición ya
  se había marcado "Pagada" — nada conectaba el pago de la requisición con el estatus de
  la factura. El usuario pidió que esto aplicara a Afiliados, Agencia **y Vendedores**.
- **Decisión de alcance (vía `AskUserQuestion`):**
  1. `Requisicion.tipo_requisicion == "comision_vendedor"` no tenía ningún FK a una
     factura (solo `vendedor_comision_id` + `orden_id`, relación 1:N sin
     `UniqueConstraint` — igual de ambigua que `FacturaAgencia`, que ya forzó un FK
     explícito en vez de resolver por folio). El usuario eligió agregar también el
     enlace para Vendedores ahora, no dejarlo pendiente: nueva columna
     `Requisicion.factura_vendedor_id` (FK opcional a `factura_vendedor.
     factura_vendedor_id`, migración `a1c4f6e8b2d7`). `tipo_requisicion ==
     "comision_agencia"` se investigó y confirmó que **no tiene ninguna factura
     asociada** (pago puro de comisión, sin invoice previo) — no aplica ningún cierre.
  2. El esquema permite, en teoría, más de una requisición por factura (sin
     `UniqueConstraint`). El usuario eligió cerrar siempre la factura al pagar la
     requisición (sin verificar si hay otras requisiciones pendientes/autorizadas sobre
     la misma factura) — la opción simple, recomendada.
- **Implementación:** `RequisicionService.transicionar()`, justo antes del commit final
  cuando `destino == "pagada"`, llama a un nuevo método privado
  `_cerrar_factura_relacionada()` que, según cuál FK tenga la requisición
  (`factura_afiliado_id` / `factura_agencia_id` / `factura_vendedor_id`), construye el
  `Service`+`Repository` correspondiente (`FacturaAfiliadoService`,
  `FacturaAgenciaService` o `FacturaVendedorService`) **compartiendo la misma `Session`**
  (`self._repo.db`) y le pide `.transicionar(..., "pagada", usuario)` — reutiliza la
  máquina de estados y validaciones que cada servicio ya tiene, en vez de escribir una
  mutación nueva. Como las 3 facturas comparten la misma clase de estatus
  (`EstatusFacturaProveedor`), no hace falta lógica distinta por tipo. Al compartir
  sesión, si la transición de la factura fallara (estado inválido), nada se habría
  comiteado todavía — atomicidad gratis, sin `try/except` manual.
- **Frontend:** `RequisicionForm.tsx` agrega un selector "Factura del vendedor
  (opcional)" (mismo patrón ya existente para Afiliado/Agencia) que solo lista facturas
  `autorizada` del vendedor elegido (`useFacturasVendedorPagables`, nuevo hook/endpoint
  en `hooks.ts`/`api.ts`); se limpia al cambiar de vendedor, igual que los otros dos.
- **Verificado:** backend — migración aplicada y con viaje redondo `downgrade`→`upgrade`
  sobre SQLite; `ruff` limpio; 5 pruebas nuevas en `test_f3_03_requisiciones_pagos.py`
  (pagar cierra factura de afiliado / agencia / vendedor-con-FK; pagar
  `comision_vendedor` sin FK y `comision_agencia` no truenan); suite completa de backend
  100% verde. Frontend — `tsc`/`eslint` limpios; suite `cobranza` 20/20 sin regresiones
  (fixtures/mocks de `RequisicionesPage.test.tsx` y `CobranzaExplorerPage.test.tsx`
  actualizados con el nuevo campo).

### Nota (ADR-216): backfill único de datos de desarrollo tras desplegar el cierre automático de facturas

- Tras levantar el aplicativo, el usuario reportó (con captura) que una factura de
  afiliado (`AFI-003`) se seguía viendo "Autorizada" aunque su requisición ya estaba
  "Pagada". **Diagnóstico:** se invocó `_cerrar_factura_relacionada()` manualmente
  contra esa requisición y SÍ cerró la factura correctamente — la lógica del ADR-216 es
  correcta. La causa real: esas 3 requisiciones (`668787`, `AFI-0005`, `AGE-001`/
  `AGE-0009`) ya estaban en `pagada` desde ANTES de que este código existiera (datos de
  prueba de sesiones anteriores en `backend/dev_ordenes.db`), así que nunca dispararon
  el cierre — el ADR-216 solo actúa sobre transiciones NUEVAS a `pagada`, no es
  retroactivo.
- **Acción (una sola vez, solo en la BD SQLite local de desarrollo):** se corrió un
  script puntual que recorre todas las `Requisicion` ya en `pagada` y les vuelve a
  aplicar `_cerrar_factura_relacionada()` (idempotente: `.transicionar()` no hace nada
  si la factura ya está en el estatus destino) — deja consistentes `AFI-003`,
  `4343f434587PY` y `AGENCIA-01`. `VND-001` (`comision_vendedor` sin
  `factura_vendedor_id`) correctamente no cambia, no tiene factura que cerrar.
- No aplica a QA/producción (dato de desarrollo únicamente); no requirió migración ni
  cambio de código adicional.

### Fix (reportado por el usuario, con captura): "Nueva requisición" no pintaba el monto de la factura elegida en "Monto de la requisición"

- **Reporte del usuario:** al elegir una "Factura de la emisora"/"Factura de la
  agencia"/"Factura del vendedor" en el alta de una Requisicion, el monto que ya se veía
  en el selector (p.ej. "AFI-004 · $290.25") no se copiaba a "Monto de la requisición" —
  había que teclearlo a mano. Pidió que se autollene (para los 3 tipos: Afiliados,
  Agencia y Vendedores) y que el campo siga siendo editable.
- **Diagnóstico:** `monto_requisicion` (spec) **siempre** fue un `<input>` normal, nunca
  `disabled` ni de solo lectura (ya era editable) — lo que faltaba era el autollenado en
  sí. Los 3 `onChange` de los selectores de factura (`RequisicionForm.tsx`) solo
  actualizaban su propio id (`facturaAfiliadoId`/`facturaAgenciaId`/
  `facturaVendedorId`), sin tocar `montoRequisicion`.
- **Decisión:** cada uno de los 3 `onChange` ahora también busca la factura elegida en
  su lista ya cargada (`facturasAfiliadoDelSeleccionado`/etc.) y, si la encuentra, hace
  `setMontoRequisicion(f.total_factura_xxx)` — sobrescribe el campo con el total exacto
  de la factura (string, mismo formato que ya maneja el input). El usuario puede seguir
  editándolo después sin restricción (p.ej. un pago parcial). Se agrega
  `<FieldTag origin="catalogo" text="Sugerido, editable" />` junto a la etiqueta "Monto
  de la requisición" (mismo patrón ya usado en "% Comisión") — oculto para
  `comision_agencia`, el único tipo sin ninguna factura de la que sugerir el monto.
- **Verificado:** `tsc`/`eslint` limpios; nueva prueba `RequisicionForm.test.tsx` (3
  casos: `pago_afiliado`, `pago_agencia`, `comision_vendedor` — cada uno confirma que
  elegir la factura pinta su total exacto en el campo, y que el campo admite edición
  posterior). Suite `cobranza` 23/23 sin regresiones.

### Fix (reportado por el usuario, con captura): el % de comisión sugerido se quedaba pegado al cambiar de vendedor/agencia

- **Reporte del usuario:** en "Nueva requisición" (`comision_vendedor`), al elegir un
  vendedor se sugería correctamente su % de comisión en el campo — pero al cambiar a
  OTRO vendedor, el campo se quedaba con el % del vendedor anterior en vez de
  actualizarse al del nuevo. Mismo patrón en `comision_agencia`.
- **Causa:** los `onChange` de "Vendedor"/"Agencia" (`RequisicionForm.tsx`) traían la
  guarda `if (v && !pctVendedor) setPctVendedor(...)` / `if (a && !pctAgencia)
  setPctAgencia(...)` — pensada para no pisar un % ya editado a mano, pero que en la
  práctica nunca se volvía a disparar una vez que el campo tenía CUALQUIER valor
  (incluido el sugerido de la primera selección), así que un segundo cambio de
  vendedor/agencia no hacía nada.
- **Decisión:** se quita la guarda — cada `onChange` ahora siempre hace
  `setPctVendedor(v?.porcentaje_comision_default ?? "")` /
  `setPctAgencia(a?.porcentaje_comision_agencia_default ?? "")`, sobrescribiendo el
  campo con el % del vendedor/agencia recién elegido (o vaciándolo si se vuelve a
  "— Selecciona —"). El campo sigue siendo editable después (mismo criterio que
  "Monto de la requisición", ADR consecutivo en este mismo documento) — el usuario puede
  ajustar el % sugerido sin que se le vuelva a pisar mientras no cambie de
  vendedor/agencia otra vez.
- **Verificado:** `tsc`/`eslint` limpios; 2 pruebas nuevas en `RequisicionForm.test.tsx`
  (cambiar de vendedor/de agencia reemplaza el % mostrado por el del nuevo catálogo, no
  lo deja pegado al anterior). Suite `cobranza` 25/25 sin regresiones.

### ADR-217 — No volver a ofrecer "lo ya usado" en los combos de Requisicion/FacturaAfiliado

- **Estado:** aceptada · **Fecha:** 2026-10-25 (petición del usuario, con captura:
  "Nueva factura de afiliado" seguía listando una OE ya facturada). Son 2 bugs
  relacionados que el usuario reportó juntos como "importante": un combo seguía
  ofreciendo algo que ya se había usado en otro registro.
- **Parte 1 — "Nueva requisición": las 3 facturas "pagables" (emisora/agencia/vendedor)
  seguían apareciendo aunque ya tuvieran una requisición creada.** Antes
  `facturasAfiliadoPagables`/`facturasAgenciaPagables`/`facturasVendedorPagables`
  (`cobranza/api.ts`) pedían directo `/facturacion/afiliados|agencias|vendedores` con
  `estatus_factura_xxx=autorizada` — sin mirar si ya existía una `Requisicion` ligada.
  **Decisión:** 3 endpoints NUEVOS en el propio módulo `cobranza`
  (`GET /cobranza/requisiciones/facturas-{afiliado,agencia,vendedor}-disponibles`,
  `RequisicionService.facturas_afiliado_disponibles()` y análogos) que, además del
  filtro de estatus, excluyen toda factura con `factura_afiliado_id`/
  `factura_agencia_id`/`factura_vendedor_id` ya apuntado por CUALQUIER `Requisicion`
  (no solo `pagada` — basta con que ya se haya usado en una `pendiente`/`autorizada`).
  Se implementa en `cobranza` (no en `facturacion`) para no invertir la dependencia
  entre fases (F3 depende de F2, nunca al revés) y para no tocar el listado genérico de
  Facturación, que SÍ debe seguir mostrando todas las facturas con fines de auditoría.
  `cobranza/api.ts` apunta ahora a estos 3 endpoints; se quita el campo
  `porcentaje_comision_agencia` de `FacturaAgenciaInfo` (no lo leía ninguna pantalla,
  y el endpoint nuevo no lo expone).
- **Parte 2 — "Nueva factura de afiliado": el combo "Folio de la Orden Interna" seguía
  ofreciendo una OE ya facturada en OTRA factura.** Esto **revierte una decisión previa**
  (`ordenes_facturables()` listaba TODAS las OE `cerrada`, "sin excluir las ya asignadas
  a otra factura: la spec permite parcialidades") — el usuario, con esta captura, pidió
  lo contrario de forma explícita. **Decisión:** el método ahora excluye las OE que ya
  tienen una `FacturaAfiliadoOrden` registrada en OTRA factura. Para no romper la
  EDICIÓN de una factura ya existente (sus propias OE no deben desaparecer del combo
  mientras se edita), el endpoint acepta `excluir_de_factura_id` (opcional): las
  asignaciones de ESA factura no cuentan como "ya facturadas". El backend de
  CREACIÓN/EDICIÓN (`_validar_ordenes_estacion`) NO cambia — sigue aceptando un alta que
  mande explícito el id de una OE ya facturada (nadie pidió quitar esa capacidad, solo
  que el combo no la sugiera); la prueba que cubre ese caso
  (`test_crear_factura_afiliado_permite_facturar_la_misma_oe_en_parcialidades`) sigue
  pasando intacta. `FacturaAfiliadoForm.tsx` manda su propio id (`facturaAfiliadoIdActual`,
  prop nueva) al hook `useOrdenesFacturablesAfiliado` solo cuando está en modo edición.
- **Verificado:** backend — `ruff` limpio en los 2 archivos tocados; nuevas pruebas en
  `test_f2_02_facturacion_escritura.py` (el combo excluye una OE ya facturada en otra
  factura; `excluir_de_factura_id` evita que la propia edición la oculte) y en
  `test_f3_03_requisiciones_pagos.py` (los 3 endpoints "disponibles" excluyen una
  factura ya usada por una requisición); suite completa de backend 100% verde. Frontend
  — `tsc`/`eslint` limpios; nueva prueba en `FacturaAfiliadoForm.test.tsx` (manda el id
  propio al editar); suites `cobranza` y `facturacion` 132/132 sin regresiones.

### Fix (reportado por el usuario, con 2 capturas): regresión de ADR-217 — la columna "Origen" de Requisiciones se quedaba en "—"; y el monto no se limpiaba al cambiar de combo

- **Reporte del usuario:** al crear una requisición de "Pago afiliado", la columna
  "Origen" (de la lista "Requisiciones de pago") mostró primero el folio de la factura
  elegida — pero al darle de nuevo a "Crear requisición", ese valor se borró y quedó en
  "—", incluso para requisiciones de días anteriores que antes sí lo mostraban. Aparte,
  al cambiar de afiliado en el alta (si el nuevo no tenía facturas en el combo), el
  campo "Monto de la requisición" se quedaba con el valor autollenado por el afiliado
  ANTERIOR en vez de limpiarse.
- **Causa raíz (bug 1) — regresión directa de ADR-217 (la sesión anterior de este mismo
  documento):** `RequisicionesPage.tsx` resolvía el folio de "Origen" con los MISMOS
  hooks `useFacturasAfiliadoPagables`/`useFacturasAgenciaPagables` que ADR-217 acababa
  de cambiar para EXCLUIR cualquier factura ya ligada a una requisición (el filtro
  correcto para el combo del ALTA, pero no para resolver nombres de requisiciones YA
  creadas). En cuanto se creaba la requisición, su propia factura desaparecía de ese
  catálogo "disponibles" y `facturaAfiliadoMap`/`facturaAgenciaMap` ya no la encontraba
  — de ahí el "—", incluso para requisiciones previas que comparten la misma factura ya
  usada por otra.
- **Decisión (bug 1):** se separan las 2 responsabilidades, que hasta ahora compartían
  el mismo hook por conveniencia: `facturasAfiliadoInfo`/`facturasAgenciaInfo`
  (`cobranza/api.ts` + `hooks.ts`, nuevos) piden directo `/facturacion/afiliados|
  agencias` con `estatus=autorizada` **sin** el filtro de "ya tiene requisición" (el
  comportamiento exacto de ANTES de ADR-217) — se usan SOLO para resolver nombres en
  `RequisicionesPage.tsx`. `useFacturasXxxPagables` (con el filtro de ADR-217) se deja
  intacto y ahora se usa EXCLUSIVAMENTE en `RequisicionForm.tsx` (el combo del alta,
  donde sí se quiere ocultar lo ya usado).
- **Causa raíz (bug 2):** los `onChange` de Afiliado/Agencia/Vendedor en
  `RequisicionForm.tsx` ya limpiaban su propia `facturaXxxId` al cambiar (para no
  arrastrar la factura del catálogo anterior), pero nunca tocaban
  `montoRequisicion` — que el autollenado de un ADR anterior en este mismo documento
  solo sobrescribía al ELEGIR una factura, nunca al cambiar de beneficiario ni al volver
  el combo de factura a "— Ninguna —".
- **Decisión (bug 2):** los 3 `onChange` de Afiliado/Agencia(`pago_agencia`)/Vendedor
  ahora también hacen `setMontoRequisicion("")`; y los 3 `onChange` de los combos de
  factura (emisora/agencia/vendedor) cambian su `if (f) setMontoRequisicion(...)` por
  `setMontoRequisicion(f ? ... : "")` — limpia el monto también al deseleccionar la
  factura ("— Ninguna —"), no solo al elegir una.
- **Verificado:** `tsc`/`eslint` limpios; nueva prueba en `RequisicionesPage.test.tsx`
  (resuelve "Origen" aunque la factura ya no esté en el combo de "disponibles" del
  alta); 3 pruebas nuevas en `RequisicionForm.test.tsx` (cambiar de afiliado/vendedor, y
  deseleccionar la factura, limpian el monto). Suite `cobranza` 29/29 sin regresiones.

### ADR-218 — Badge "Orden de servicio" en el detalle de Requisiciones (los 4 tipos)

- **Estado:** aceptada · **Fecha:** 2026-10-27 (petición del usuario, con captura): en el
  detalle de "Requisiciones de pago" (CxP) pidió desplegar la orden de servicio
  relacionada, para los 4 tipos (Agencia, Afiliado/Estación y Vendedor), **igual al
  patrón ya usado en Facturas de Cliente**: un badge chico junto a los demás (estado,
  tipo), no una tarjeta nueva — primer intento (card con anunciante/vendedor/total vía
  endpoint dedicado) revertido por completo a petición del usuario por sobre-construir
  lo pedido.
- **Decisión — mismo patrón que ADR-064 (`FacturaClientePage`):** un
  `<span className="badge b-blue mono">` con el folio de la `OrdenCliente`, y
  `+N` si hay más de una (reutiliza la convención ya existente, no una nueva).
  Resolución por tipo, toda en el FRONTEND con datos ya cargados en la página (sin
  endpoint nuevo para 3 de los 4 tipos):
  - `comision_vendedor`/`comision_agencia`: `ordenMap.get(selected.orden_id)` — ya
    disponible (catálogo `useOrdenesInfo` ya cargado en esta pantalla).
  - `pago_agencia`: `facturaAgenciaMap.get(factura_agencia_id)?.orden_id` →
    `ordenMap.get(...)` — `FacturaAgenciaInfo` ya trae `orden_id` desde ADR-216.
  - `pago_afiliado` (único caso sin atajo: `FacturaAfiliado` no tiene `orden_id` propio,
    reparte su costo entre OE de una o varias `OrdenCliente` vía `FacturaAfiliadoOrden`,
    N:M): se agrega `folio_orden` a `FacturaAfiliadoOrdenRead` (F2,
    `factura_afiliado.py` — un solo `JOIN` extra en `_datos_oe()`, campo aditivo, no
    rompe nada existente) y Cobranza **reusa el endpoint de asignaciones que F2 ya
    tenía** (`GET /facturacion/afiliados/{id}/ordenes`, nuevo hook
    `useAsignacionesFacturaAfiliado` que importa `facturaAfiliadoApi` desde el módulo
    `facturacion` — primer cruce de módulos en el frontend, mismo sentido F3→F2 que ya
    usa el backend) en vez de crear un endpoint nuevo en `cobranza`. Si hay varias
    OE de distintas Órdenes de Servicio (parcialidades, F2), se deduplican los folios y
    se listan todos (primero + `+N`).
  - Sin factura ligada (campo opcional en `pago_afiliado`/`pago_agencia`): no hay folio
    que resolver, el badge simplemente no aparece.
- **Verificado:** backend — `ruff` limpio; aserción nueva en el test ya existente de
  `test_f2_02_facturacion_escritura.py` (`folio_orden` en la respuesta de asignaciones);
  suite completa de backend 100% verde. Frontend — `tsc`/`eslint` limpios; 3 pruebas
  nuevas en `RequisicionesPage.test.tsx` (badge con una orden, badge `+N` con varias,
  sin badge y sin llamada de red si no hay factura ligada — con
  `@/modules/facturacion/api` mockeado aparte para no depender de una llamada HTTP
  real). Suite `cobranza`+`facturacion` 139/139 sin regresiones.

### ADR-219 — "Pagos vendedor" (antes "Comisión vendedor"): se simplifica al mismo patrón que "Pago agencia"

- **Estado:** aceptada · **Fecha:** 2026-10-27 (petición del usuario, con captura):
  renombrar la opción "Comisión vendedor" → "Pagos vendedor" en el alta de Requisicion,
  y que su captura quede **igual que "Pago agencia"**: quitar el combo "Orden de
  cliente" y el campo "% Comisión"; solo se elige la `FacturaVendedor` ya capturada en
  Facturación (F2), ahora **obligatoria** (antes era opcional).
- **Decisión — solo la etiqueta cambia, no el valor interno:** `tipo_requisicion` sigue
  siendo `"comision_vendedor"` en BD/API (spec BD v2, no se renombra — guardarraíl del
  CLAUDE.md); `TIPO_REQUISICION_LABEL.comision_vendedor` pasa de "Comisión vendedor" a
  "Pagos vendedor" (solo el texto que ve el usuario).
- **Backend (`RequisicionService.create()`):** la validación de FKs obligatorias para
  `comision_vendedor` cambia de `vendedor_comision_id + orden_id` a
  `vendedor_comision_id + factura_vendedor_id`. **Esto deja de ejecutar, para altas
  nuevas, el cálculo de la spec** `requisicion_comision_vendedor = OrdenCliente.total *
  porcentaje_comision_vendedor / 100` (no hay `orden_id` del que tomarlo) — es una
  desviación deliberada, a petición explícita del usuario, no una "mejora" por cuenta
  propia. Las columnas `porcentaje_comision_vendedor`/`requisicion_comision_vendedor`
  NO se renombran ni se quitan (siguen existiendo, solo quedan sin capturar por esta
  vía); el cálculo en `create()`/`_pre_update()` se deja intacto (no-op sin `orden_id`)
  por si algún registro antiguo lo trae. `comision_agencia` (el otro tipo "de comisión")
  **no cambia**, sigue exactamente igual.
- **Frontend (`RequisicionForm.tsx`):** se quita el `SearchableSelect` de "Orden de
  cliente" y el input de "% Comisión" del bloque `comision_vendedor`; "Factura del
  vendedor" deja de decir "(opcional)" y ahora valida como obligatoria junto al
  vendedor. `RequisicionesPage.tsx`: como `orden_id` ya no se captura, "Origen del
  pago" y el badge "Orden de servicio" (ADR-218) para este tipo se resuelven ahora vía
  su `FacturaVendedor` (nuevo `facturasVendedorInfo()`/`useFacturasVendedorInfo`, mismo
  criterio sin-filtro que ADR-217) en vez de `Requisicion.orden_id` directo — idéntico
  al mecanismo que ya usa `pago_agencia`. El bloque "Cálculo de comisión" del detalle
  ya no se muestra para `comision_vendedor` (`esComision` ahora solo cubre
  `comision_agencia`).
- **Verificado:** backend — `ruff` limpio; pruebas de `test_f3_03_requisiciones_pagos.py`
  reescritas (el alta ya no requiere `orden_id` ni calcula el % de comisión; rechaza sin
  `factura_vendedor_id`); suite completa de backend 100% verde. Frontend — `tsc`/
  `eslint` limpios; pruebas de `RequisicionForm.test.tsx` actualizadas (se quita la
  prueba obsoleta del % de comisión de vendedor; nuevas pruebas confirman que ya no se
  muestran "Orden de cliente"/"% Comisión" y que Guardar exige la factura); suite
  `cobranza` 33/33 sin regresiones.

### ADR-220 — "Pago afiliado"/"Pago agencia": factura obligatoria; "Comisión agencia" se quita del selector del alta

- **Estado:** aceptada · **Fecha:** 2026-10-27 (petición del usuario): continuación
  directa de ADR-219 sobre el mismo formulario de "Nueva requisición":
  1. `pago_agencia`: `factura_agencia_id` deja de ser opcional.
  2. `pago_afiliado`: `factura_afiliado_id` deja de ser opcional.
  3. `comision_agencia`: se elimina del selector "Tipo de requisición" del alta.
- **Decisión (1 y 2) — backend:** `RequisicionService.create()` ahora exige
  `factura_afiliado_id`/`factura_agencia_id` junto con `afiliado_id`/`agencia_id` para
  sus respectivos tipos (antes solo el catálogo era obligatorio, la factura se podía
  capturar después). Error de dominio claro si falta cualquiera de los dos.
- **Decisión (1 y 2) — frontend:** en `RequisicionForm.tsx`, "Factura de la emisora"/
  "Factura de la agencia" dejan de decir "(opcional)", ganan `fl-required`, su opción
  vacía cambia de "— Ninguna —" a "— Selecciona —" (mismo texto que el resto de
  selects obligatorios), y `confirmar()` valida que estén elegidas antes de guardar.
- **Decisión (3):** `comision_agencia` **sigue existiendo** en `TipoRequisicion`/el
  backend/las requisiciones ya capturadas (no se renombra ni se quita — spec BD v2,
  guardarraíl del CLAUDE.md) — solo se excluye de las opciones que ofrece el `<select>`
  "Tipo de requisición" del alta (`TIPOS_SELECCIONABLES`, nueva constante en
  `RequisicionForm.tsx` que filtra `TIPOS_REQUISICION`). El bloque de campos de
  `comision_agencia` dentro del formulario se deja intacto (código ya inalcanzable
  desde la UI, no se borra) por si se necesita reactivar. Las vistas de solo-lectura
  (filtros "Comisiones" de `RequisicionesPage.tsx`, badges, etc.) NO cambian — las
  requisiciones `comision_agencia` ya capturadas se siguen viendo y filtrando igual.
- **Verificado:** backend — `ruff` limpio; `_crear_requisicion_simple()` (helper
  compartido por 6 pruebas de la máquina de estados) actualizado para crear su propia
  orden+factura, ya no le bastaba con la agencia sola; 2 pruebas nuevas de rechazo
  (`pago_afiliado`/`pago_agencia` sin factura → 400); suite completa de backend 100%
  verde. Frontend — `tsc`/`eslint` limpios; se quita la prueba de `comision_agencia`
  que ya no podía disparase vía `fireEvent.change` en un `<select>` sin esa `<option>`
  (comportamiento real del DOM, no un bug) y se reemplaza por una que confirma que el
  selector ya no la ofrece; 2 pruebas nuevas confirman que "Pago afiliado"/"Pago
  agencia" exigen su factura. Suite `cobranza` 35/35 sin regresiones.

### Fix (reportado por el usuario): cambiar "Tipo de requisición" no limpiaba los demás campos

- **Reporte del usuario:** en "Nueva requisición", al elegir un afiliado/agencia/
  vendedor (y su factura, autollenando el monto) y luego CAMBIAR el "Tipo de
  requisición", todo lo capturado para el tipo anterior se quedaba en el estado del
  componente — invisible mientras la rama correspondiente no se renderizaba, pero
  listo para reaparecer (o irse por error en el payload) si el usuario volvía al tipo
  original o guardaba sin notar el arrastre.
- **Decisión:** el `onChange` del select "Tipo de requisición" ahora limpia, además de
  `tipo`, TODO el estado específico de un tipo: `afiliadoId`, `facturaAfiliadoId`,
  `agenciaId`, `facturaAgenciaId`, `vendedorId`, `facturaVendedorId`, `ordenId`,
  `pctAgencia` y `montoRequisicion` (autollenado, ya no válido para el tipo nuevo) —
  además de limpiar cualquier mensaje de error visible. `numeroRequisicion`/
  `numeroOcSap`/`observaciones` NO se tocan (no son específicos del tipo; el usuario ya
  los había tecleado y no hay motivo para perderlos solo por corregir el tipo).
- **Verificado:** `tsc`/`eslint` limpios; 2 pruebas nuevas en `RequisicionForm.test.tsx`
  (cambiar de `pago_afiliado` a `pago_agencia` y de regreso deja todo limpio; cambiar de
  `comision_vendedor` a `pago_afiliado` también). Suite `cobranza` 37/37 sin
  regresiones.

### ADR-221c — PDFs de OrdenEstacion: spots por día en Programados, se quita la columna "Spots" de Reales, descripción completa de la emisora en ambos

- **Estado:** aceptada · **Fecha:** 2026-10-30 (reportado por el usuario, con 3 capturas):
  1. "Horarios programados" (2.2) no mostraba el número de spots POR DÍA (solo el total
     agregado del encabezado, "TOTAL SPOTS").
  2. "Horarios reales" (2.3) sí tenía una columna "SPOTS" por renglón, pero "lo
     implementaste al revés" — cada renglón YA es un solo spot (ADR-127), así que esa
     columna siempre mostraba "1" (o "—") sin aportar nada; ese conteo tiene sentido
     agrupado por día (como en 2.2), no ahí.
  3. En ambos PDFs la descripción de la emisora venía incompleta (solo nombre + frecuencia,
     p.ej. "Rediorama 88.1") — se pidió completarla a "Siglas + Frecuencia + Tipo de Señal +
     Descripción", el mismo formato que ya usa el front en sus selectores (ADR-136/ADR-191).
- **Decisión:** en `orden_estacion_pdf.py`:
  - Nuevo helper compartido `_descripcion_estacion(estacion)` ("Siglas Frecuencia TIPO
    Nombre", partes vacías omitidas) — reemplaza el `f"{nombre} {frecuencia}"` suelto de
    Programados (línea "ESTACION:") y el `f"{nombre} / {plaza}"` de Reales (línea
    "EMISORA:" del encabezado Y la columna "EMISORA" de cada renglón del detalle).
  - `_fila_dia_programado()` agrega una columna "Spots: N" (usa `grupo.spots`, ya calculado
    por `_agrupar_dias_por_fecha` — el mismo total que ya usaba "Orden de servicio" 2.1).
  - La tabla de detalle de Reales pierde la columna "SPOTS": encabezado pasa de
    `["", "FECHA", "HORA", "SPOTS", "DESCRIPCION", "EMISORA"]` a `["", "FECHA", "HORA",
    "DESCRIPCION", "EMISORA"]`; el ancho liberado (1.8cm) se le da a "DESCRIPCION". El
    cálculo de `verificaciones`/`total_real` SIGUE existiendo (lo usa "TOTAL SPOTS REALES"
    del encabezado) — solo se quitó su uso POR RENGLÓN.
- **Verificado:** 6 pruebas nuevas en `test_f1_06_ordenes_pdf.py` (extracción de texto real
  del PDF vía `pypdf`, mismo patrón que las pruebas de ADR-192/193/196 ya existentes):
  spots por día en Programados (simple y agrupado por fecha), descripción completa de la
  estación en Programados y en Reales, y que el encabezado de la tabla de Reales ya no
  trae "SPOTS". Suite completa de `test_f1_06_ordenes_pdf.py` (24) y de backend completo
  en verde; `ruff` limpio.

### ADR-222 — `precio_spot` de OrdenEstacion YA NO puede exceder `OrdenCliente.precio_unitario` (REVIERTE ADR-101)

- **Estado:** aceptada · **Fecha:** 2026-10-30 (petición del usuario, corrige el criterio
  de ADR-221/ADR-101): tras ver el fix de ADR-221 (que solo topaba el EXTREMO que
  desbordaba la columna de BD, dejando pasar cualquier exceso moderado con % OIR
  negativo), el usuario aclaró el criterio real de negocio: *"según yo no debe exceder el
  monto de la orden de servicio y si lo excede, a la hora de guardar no debe dejar
  guardarlo — que mande el mensaje para que lo corrijan"*. Esto revierte ADR-101 por
  completo: no se trata de un límite técnico de almacenamiento (eso ya lo resolvía
  ADR-221), sino de que el negocio nunca quiso permitir el margen OIR negativo en absoluto.
- **Decisión (backend, `orden_estacion.py`):** se reemplaza `PCT_OIR_MINIMO`/
  `_validar_pct_oir_almacenable()` (ADR-221, ahora innecesarios) por
  `_validar_tarifa_no_excede_oc(precio_spot, precio_unitario_oc)`, invocada en
  `OrdenEstacionService.create()` y `.update()` ANTES de calcular `pct_oir` (ya no
  después): si `precio_spot > precio_unitario` de la OC, `DomainError` claro
  ("La tarifa por spot no puede exceder la tarifa de la orden de servicio"). Igual a la
  tarifa de la OC SÍ se permite (pct_oir = 0.0) — el rechazo es solo si la EXCEDE. El
  `CheckConstraint("porcentaje_participacion_oir <= 100")` se deja tal cual (red de
  seguridad, aunque ya matemáticamente inalcanzable con esta validación); no se agregó
  ningún `CheckConstraint` nuevo de piso — el candado vive en el servicio, como el resto
  de las validaciones de esta entidad (balance de spots, bonificables, etc.), no en el
  esquema.
- **Decisión (frontend, `OrdenEstacionForm.tsx`):** mismo cambio de criterio en el
  arreglo `errores` — de `pctOIR < -999.99` (ADR-221) a `precio > oc.precio_unitario`
  (cualquier exceso, sin importar magnitud), con mensaje que incluye ambos montos.
- **Tests reescritos** (ya no tiene sentido "permite pct_oir negativo"):
  `test_crear_oe_precio_mayor_a_tarifa_cliente_permite_pct_oir_negativo` →
  `test_crear_oe_precio_mayor_a_tarifa_cliente_se_rechaza`;
  `test_editar_oe_permite_tarifa_mayor_a_la_de_la_oc_con_pct_oir_negativo` se fusiona en
  `test_editar_oe_tarifa_mayor_a_la_de_la_oc_se_rechaza`; nuevo
  `test_crear_oe_precio_igual_a_tarifa_cliente_se_permite` (caso límite: igualar sí se
  permite). 2 fixtures que usaban `precio_spot` por encima de `precio_unitario` para
  probar algo NO relacionado (motivo de cambio de tarifa, "sin tarifa en catálogo") se
  bajan a valores dentro del límite (p.ej. 5000.00→900.00, 1500.00/1600.00→900.00/950.00),
  conservando su divergencia respecto a la tarifa sugerida del catálogo para seguir
  probando lo que probaban originalmente. Frontend: `OrdenEstacionForm.test.tsx` actualiza
  su prueba de ADR-101 al criterio inverso (bloquea Guardar, no lo permite) y ajusta las
  mismas 5 fixtures con el mismo criterio.
- **Verificado:** suite completa de backend (pytest) 100% verde; `ruff` limpio; `tsc`/
  `eslint` limpios; suite `OrdenEstacionForm.test.tsx` (50) sin regresiones.

### ADR-221 — Orden de Transmisión: "Network Error" al capturar una tarifa por spot desproporcionada (overflow de `% participación OIR`)

- **Estado:** aceptada · **Fecha:** 2026-10-30 (reportado por el usuario, con captura):
  en "Nueva Orden de Transmisión", cuando la tarifa por spot excede por mucho la tarifa
  de la orden de servicio (p.ej. $100,000.00 contra $100.00), el formulario mostraba
  "Network Error" en vez de un error de validación claro — aunque la UI ya calculaba y
  mostraba el `% participación OIR` resultante (-9980% en el ejemplo).
- **Causa raíz (3 partes, no una sola):**
  1. ADR-101 quitó a propósito el candado "`precio_spot` no puede superar la tarifa de
     la OC", dejando el `% participación OIR` sin límite inferior.
  2. `OrdenEstacion.porcentaje_participacion_oir` es `NUMERIC(5,2)` (magnitud máxima
     ±999.99). Un `% OIR` más negativo que eso desborda la columna: en SQLite (dev) el
     insert pasa silencioso, pero en SQL Server (RDS, el motor real) truena con un error
     crudo de BD (`DBAPIError`), no un `DomainError`.
  3. `app/core/errors.py` no tenía handler para excepciones sin tipo registrado: la
     resolvía el `ServerErrorMiddleware` de Starlette, que en el stack de middlewares
     queda FUERA de `CORSMiddleware` — la respuesta 500 sale sin headers CORS, el
     navegador la bloquea y axios la reporta como `"Network Error"` sin mensaje (gotcha
     conocido de FastAPI+CORS con excepciones no manejadas).
- **Decisión (backend, `orden_estacion.py`):** nueva constante `PCT_OIR_MINIMO =
  Decimal("-999.99")` y helper `_validar_pct_oir_almacenable()`, invocado en
  `OrdenEstacionService.create()` y `.update()` justo después de calcular `pct_oir`:
  si cae por debajo del mínimo, `DomainError` con mensaje claro ("la tarifa por spot es
  demasiado alta..."). **ADR-101 NO se revierte**: el negativo moderado sigue permitido
  tal cual; solo se topa el extremo que la columna no puede almacenar — sigue siendo
  "se revisará más adelante si el negocio quiere un límite de negocio más estricto"
  (nota original de ADR-101, todavía abierta).
- **Decisión (backend, red de seguridad general):** nuevo
  `CatchAllErrorMiddleware` (`app/core/errors.py`) que envuelve cualquier excepción sin
  handler y la convierte en un 500 con el sobre uniforme de error. Se registra en
  `app/main.py` **antes** que `CORSMiddleware` (`add_middleware` envuelve en orden
  inverso al de registro) para quedar DENTRO de CORS — así cualquier error futuro no
  previsto sigue trayendo los headers CORS en vez de degradar a "Network Error" en el
  navegador. No reemplaza los handlers de `DomainError`/`RequestValidationError`/
  `StarletteHTTPException` ya existentes, que siguen resolviendo sus casos tal cual.
- **Decisión (frontend, `OrdenEstacionForm.tsx`):** se espeja el mismo límite
  (`pctOIR < -999.99`) en el arreglo `errores` del formulario, con un mensaje
  explicando que la tarifa es demasiado alta — así el usuario ve el aviso y el botón
  "Guardar" se bloquea antes de llegar al servidor, en vez de descubrirlo con un error
  de red después de enviar.
- **Verificado:** backend — 2 pruebas nuevas en `test_f1_05_ordenes_escritura.py`
  (`test_crear_oe_tarifa_desproporcionada_rechaza_overflow_de_pct_oir`,
  `test_editar_oe_tarifa_desproporcionada_rechaza_overflow_de_pct_oir`); 2 pruebas
  existentes ajustaron su `precio_spot` de prueba (`12345.00` → `5000.00`, un valor que
  ya no desborda la columna — su intención original no tenía relación con la magnitud
  del `% OIR`); nuevo `test_core_errors.py` reproduce el bug con el orden de middleware
  invertido (falla sin el fix: la respuesta de error no trae el header CORS) y confirma
  que el orden correcto sí lo trae, sin afectar el comportamiento ya existente de
  `DomainError`. Suite completa de backend 100% verde. Frontend — `tsc` limpio; suite
  `ordenes` (278 pruebas) sin regresiones.

### ADR-221b — Selector de "Estación" (Nueva Orden de Transmisión): `<select>` nativo → `SearchableSelect`

- **Estado:** aceptada · **Fecha:** 2026-10-30 (petición del usuario, con captura): con
  decenas de estaciones ya en catálogo, el combo nativo obligaba a desplazarse por toda
  la lista — se pidió poder filtrar tecleando las primeras letras, como ya funciona el
  selector "Orden de Servicio de origen" en el mismo formulario.
- **Decisión:** en `OrdenEstacionForm.tsx` se reemplaza el `<select className="fsel">`
  de Estación por el componente compartido `SearchableSelect` (`shared/ui/`, ya usado ahí
  mismo para la OC) — mismo `options` (`{value, label}`) con la etiqueta ya existente
  ("Siglas Frecuencia TIPO Nombre", ADR-136/ADR-191), mismo `disabled={isEdit}` (se envuelve
  en un `<div title="...">` para conservar el tooltip de "no se puede reasignar al editar",
  ya que `SearchableSelect` no tiene prop `title`). Sin cambios de backend ni de datos.
- **Verificado:** `tsc`/`eslint` limpios. Se actualizaron las pruebas que interactuaban con
  el `<select>` nativo (24 en `OrdenEstacionForm.test.tsx`, 2 en
  `OrdenEstacionListPage.test.tsx`): el patrón pasa de `fireEvent.change(select, {target:
  {value: id}})` a teclear + `fireEvent.mouseDown` sobre la opción (mismo patrón que ya
  usaban las pruebas de la OC); las 2 aserciones que leían `.value` como el id crudo ahora
  comparan contra la ETIQUETA mostrada (`SearchableSelect` muestra el label, no el id); los
  2 tests que listaban las `<option>` sin abrir el combo ahora hacen `fireEvent.focus`
  primero (las opciones solo se renderizan con el campo abierto). Suite `ordenes` completa
  (278 pruebas) en verde.

### ADR-223 — "Nueva factura": 4 claves fiscales más en "Configuración contable" (ClaveProdServ, ClaveUnidad, MonedaSAT, TipoComprobante)

- **Estado:** aceptada · **Fecha:** 2026-10-30 (petición del usuario, con captura): el
  formulario de alta de `FacturaCliente` no capturaba 4 claves que el timbrador exige:
  Clave del producto o Servicio, Clave de unidad, Moneda y Tipo de comprobante. Se piden
  como combos nuevos en "Configuración contable", justo debajo de "Forma de pago".
- **Decisión (alcance, tras investigar):** las 5 claves mencionadas originalmente no eran
  un bloque uniforme:
  - `ClaveProdServ`/`ClaveUnidad`: pendiente YA documentado (nota de ADR-065 bis) —
    `_datos_timbrado()` las resolvía solas con `_constante_unica(...)` ("solo si hay
    exactamente una activa en el catálogo"), mecanismo frágil que deja de servir en
    cuanto el catálogo tiene 0 o más de una activa (el catálogo de este ambiente YA
    tiene varias activas por grupo). Mismo bug de fondo que `forma_pago_clave`.
  - `MonedaSAT`: `DatosTimbrado.moneda` traía un default fijo `"MXN"` en código, nunca
    se preguntaba — aditivo, sin conflicto.
  - `TipoComprobante`: no existía ningún concepto equivalente en `DatosTimbrado`; se
    captura y se guarda en la factura, pero **NO se conecta al archivo plano del
    timbrador en este cambio** — `IdDoc.Tipo` del layout trae hoy un código fijo
    observado en el ejemplo real (`_TIPO_DOCUMENTO = "33"`, el seed del catálogo lo
    etiqueta "legado del timbrador externo"), y no hay confirmado qué código usaría el
    PAC para Egreso/Pago (solo "33" = Ingreso está confirmado). Inventar ese mapeo
    podría producir un archivo fiscal mal armado para esos casos — queda como pendiente
    explícito (ver `docs/modulos/f2-facturacion/f2-facturacion.md`), no una decisión
    tomada en silencio.
  - **Serie: NO se agrega** (confirmado con el usuario) — sigue derivándose del número
    de factura (ADR-060/061), decisión que este cambio no toca.
- **Decisión (backend, `factura_cliente.py`):** 4 columnas nuevas `Unicode(20)` nullable
  en `FacturaCliente` (`clave_prod_serv`, `clave_unidad`, `moneda_sat`,
  `tipo_comprobante`) — mismo patrón sin FK que `metodo_pago_clave`/`forma_pago_clave`
  (clave de `ConstantesSistema`, sugerida por el front, la base no valida la relación).
  Requeridas en `FacturaClienteCreate`, opcionales en `Update`/nullable en BD (facturas
  viejas no las capturaron). Migración `bf4b31efeac9`. `_datos_timbrado()` cambia
  `clave_prod_serv`/`clave_unidad` de `_constante_unica(...)` a leer la columna
  directamente (mismo criterio que `uso_cfdi`/`forma_pago_clave`) y `moneda` de
  `"MXN"` fijo a `obj.moneda_sat or "MXN"` (facturas viejas sin capturar caen al mismo
  default de siempre). El helper `_constante_unica()` se elimina: ya nada lo llama.
- **Decisión (frontend, `FacturaClienteForm.tsx`):** 4 `<select>` nuevos con
  `FieldTag origin="catalogo"`, mismo patrón `useConstantes().useList({grupo, activo:
  true, size: 100})` ya usado para `UsoCFDI` — sin hooks/funciones de API dedicadas
  nuevas (innecesario, el patrón genérico ya cubre el caso).
- **Verificado:** backend — 4 pruebas nuevas (`test_claves_fiscales_adr223_*`,
  `test_clave_prod_serv_y_clave_unidad_ya_no_dependen_del_catalogo...`,
  `test_moneda_sat_reemplaza_el_default_fijo_mxn`); `test_el_endpoint_avisa_de_los_
  campos_fiscales_que_faltan` se ajusta (`ClaveProdServ` ya NO aparece como faltante,
  se captura siempre); `_payload_factura` (helper compartido por ~60 pruebas) incluye
  las 4 claves nuevas. Suite completa de backend 100% verde, `ruff` limpio, migración
  aplicada contra la BD de desarrollo. Frontend — `tsc`/`eslint` limpios; suite de
  `facturacion` (107 pruebas) sin regresiones.

### ADR-224 — "Concepto" de la factura: un renglón por orden en facturación múltiple; `observaciones_factura` deja de descartarse en silencio

- **Estado:** aceptada · **Fecha:** 2026-10-30 (petición del usuario): "Corregir el
  concepto de facturación" — debe incluir Orden del cliente, Orden de Servicio, Periodo,
  # de Spots, Costo de los Spots y Monto, con un renglón por cada orden cuando la
  factura cubre varias (facturación múltiple, ADR-064). Además: "Campo para comentarios
  adicionales (ya está, verificar que se integre en la factura)" y "corregir que el
  layout sí lleve el comentario adicional a la factura".
- **Alcance aclarado tras investigar:** "concepto de facturación" es el campo "Concepto"
  del formulario de alta (`descripcion_factura`, textarea editable, sección "Concepto y
  observaciones") — su texto SUGERIDO lo arma `descripcionSugerida()` en el frontend.
  **NO es** la fila fiscal "Detalle" del archivo del timbrador, que sigue consolidada en
  una sola línea por factura (sub-decisión ya tomada dentro de ADR-064, "Archivo del
  PAC: una sola línea de detalle consolidada") — este cambio NO la revierte; nadie pidió
  tocar esa parte, y los campos de campaña por orden ya viajan concatenados en
  `Personalizados` desde ADR-064.
- **Decisión (frontend, `FacturaClienteForm.tsx`):** `descripcionSugerida()` pasa de
  recibir una sola orden a recibir el arreglo completo (`ordenesMultiples ?? (orden ?
  [orden] : [])`) y arma UN renglón por orden, unidos con salto de línea:
  `Servicios de transmisión publicitaria — {Campaña} del {FechaIni} al {FechaFin}. {N}
  spots de {duración} a {costo del spot} c/u. Monto: {monto de la orden}. Según orden
  {No. orden cliente}. Folio: {folio_orden}.` — mismo inicio que el formato anterior
  (compatibilidad visual), con 3 datos nuevos: costo del spot, monto y folio de la OC.
  Sigue siendo una SUGERENCIA editable, como ya era antes (el backend no fuerza este
  formato ni lo reconstruye al exportar).
- **Decisión (backend, `factura_cliente.py`):** `OrdenPorFacturarRead` expone
  `precio_unitario` (ya existe en `OrdenCliente`, solo faltaba en esta lectura) — es el
  "costo del spot" REAL y exacto; no se deriva de `subtotal / total_spots` porque con
  bonificables (ADR-067) esa división ya no da la tarifa pactada real.
- **Bug confirmado y corregido (backend, `adapter_pac_v40.py`):** `observaciones_factura`
  SÍ se capturaba y SÍ llegaba resuelto hasta `DatosTimbrado.observaciones`, pero el
  adaptador del timbrador nunca lo escribía en ningún lado del archivo plano — se
  descartaba en silencio (confirmado: cero referencias a `observaciones` en todo
  `adapter_pac_v40.py`, y no existe ningún campo dedicado de "comentarios" en las 20
  secciones del layout medido, ADR-048). Nuevo helper `_concepto_completo()`: anexa
  `observaciones` al mismo texto libre que ya usan `Detalle.concepto` (ancho fijo, 49
  caracteres — se trunca igual que ya truncaba una descripción larga por sí sola) y
  `Personalizados.Descripcion1..5` (clave-valor, sin ancho fijo real — el que de verdad
  garantiza que el comentario llegue completo).
- **Verificado:** backend — 3 pruebas nuevas en `test_f2_03_timbrado_pac_v40.py`
  (observaciones en el concepto del Detalle, en Personalizados.Descripcion, y que sin
  observaciones el concepto no cambia); 1 aserción nueva en
  `test_bandeja_lista_ordenes_cerradas_sin_factura` (`precio_unitario`). Suite completa
  de backend 100% verde, `ruff` limpio. Frontend — `tsc`/`eslint` limpios; suite de
  `facturacion` (107 pruebas) sin regresiones.

### ADR-225 — "Pago Múltiple para varias facturas" en Cobranza de Facturas (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-03 (petición del usuario, con 3 capturas):
  un solo pago recibido debe poder repartirse entre varias facturas del MISMO
  anunciante o agencia, capturando Monto total del pago, Forma de pago, Fecha de
  aplicación, Fecha de depósito, Referencia, Número de pago (parcialidad, "2 de 3") y
  Cuenta contable; se van seleccionando facturas con un monto editable por renglón, con
  un tablero Monto total/Monto asignado/Monto por asignar en vivo. Restricción
  explícita del usuario: **no modificar ninguna pantalla de Facturación (F2)**, solo
  Cobranza; y que el cambio sea fácil de revertir si no convence (nada se subió a la
  rama hasta confirmarlo).
- **Decisión de arquitectura (tras investigar):** NO hace falta una tabla puente N:M
  nueva. `PagoCliente→CobranzaFactura` ya era N:1 (varios pagos sobre UNA factura, para
  pagos parciales) — "un pago, varias facturas" se modela simplemente como VARIOS
  `PagoCliente`, cada uno con su propia `cobranza_id` y su propio `monto_aplicado`,
  compartiendo un `pago_multiple_id` (UUID nuevo, solo para trazabilidad/agrupación).
  Esto es MÁS simple que el patrón de ADR-064 (factura↔órdenes), y de hecho más
  parecido al de `FacturaAfiliadoOrden.monto_asignado` (monto propio por renglón).
- **Decisión (backend, `cobranza_factura.py`):**
  - `CobranzaFactura.agencia_id` (nullable, derivado de `FacturaCliente.agencia_id` al
    crear, igual que `anunciante_id`) — filtra el picker "por Agencia". Nuevo query
    param `agencia_id` en `GET /cobranza/facturas` (mismo patrón que `anunciante_id`,
    ya existente).
  - `PagoCliente` gana 5 columnas: `forma_pago_clave` (REUTILIZA el catálogo
    `ConstantesSistema` grupo `FormaPago` que F2 ya usa para
    `FacturaCliente.forma_pago_clave` — no uno nuevo; "definir catálogo" del pedido
    original se resuelve así), `fecha_deposito`, `numero_pago` (texto libre),
    `cuenta_contable_id` (FK real, REUTILIZA `CuentaContable`, catálogo ya existente),
    `pago_multiple_id`. Los 4 primeros se agregan TAMBIÉN al pago individual
    (`PagoClienteCreate`), petición explícita del usuario ("agregarlo también a la
    individual"), como obligatorios (`forma_pago_clave`/`cuenta_contable_id`) u
    opcionales (`fecha_deposito`/`numero_pago`).
  - `metodo_pago_clave` pasa a NULLABLE en la columna (el pago múltiple no lo captura,
    nadie lo pidió ahí); el pago individual lo sigue exigiendo a nivel Pydantic.
  - Nuevo endpoint `POST /cobranza/pagos/multiples` (`PagoMultipleCreate` →
    `list[PagoClienteRead]`): valida (a) que ninguna factura se repita en el lote, (b)
    que la suma de `monto_aplicado` no exceda `monto_total_pago` (lo único que el
    pedido original exigía validar), (c) existencia de cada `cobranza_id` y de
    `cuenta_contable_id`; crea un `PagoCliente` por factura, llama
    `recalcular_tras_pago` por cada una, TODO en una sola transacción con rollback
    explícito si cualquier renglón falla (no depender de que el request termine para
    revertir). **Deliberadamente NO topa** `monto_aplicado` contra el pendiente de CADA
    factura individual — ese límite nunca existió en el pago sencillo tampoco
    (confirmado por un test ya existente, `test_borrar_un_pago_extra_sobre_una_ya_
    cobrada_si_se_permite`, que depende explícitamente de poder sobre-pagar una
    factura puntual) y el pedido del usuario solo exigía el límite contra
    `monto_total_pago`, no contra cada factura.
  - Migración `c3d8f2a914be`: SQLite no soporta `ALTER` de FKs/nulabilidad fuera de
    `batch_alter_table` (migraciones-sqlserver skill) — se rama por dialecto.
- **Decisión (frontend):** `RegistrarPagoForm.tsx` (pago individual) gana los 4 campos
  nuevos, sin cambiar de pantalla. Nuevo `PagoMultipleForm.tsx` — análogo a
  `ListasParaFacturarPage.tsx` de F2 (ADR-064/ADR-201): checkbox mutuamente excluyente
  "por Anunciante"/"por Agencia" (reutiliza `useAnunciantesInfo`/`useAgenciasInfo`, ya
  existentes en Cobranza), combo del cliente, tabla de sus facturas con checkbox +
  monto editable por renglón (precargado con el pendiente al marcar), tablero en vivo.
  `CobranzaFacturasPage.tsx` gana un botón "+ Pago múltiple" que despliega el formulario
  a PANTALLA COMPLETA dentro de la MISMA pantalla/ruta (no una página nueva) — el flujo
  de pago individual (tabla + panel de detalle) queda intacto, sin tocarse.
  "Forma de pago"/"Cuenta contable" se reutilizan de F2 vía `cobranza/hooks.ts`
  re-exportando `useCuentasContables`/`useFormasDePago` de
  `@/modules/facturacion/hooks` (mismo cruce entre módulos que `facturaAfiliadoApi` ya
  usaba) — **sin tocar ningún archivo de `frontend/src/modules/facturacion/`**, por la
  restricción explícita del usuario.
- **Verificado:** backend — bug preexistente descubierto y corregido de paso (ajeno a
  este ADR): `test_f3_02_cobranza_escritura.py` tenía su propio helper
  `_crear_y_timbrar_factura()` sin los 4 campos fiscales de ADR-223, roto desde que ese
  ADR se mergeó a `main` — se corrige aquí porque bloqueaba poder correr este archivo.
  9 pruebas nuevas (`agencia_id` derivado y filtro, campos nuevos en el pago
  individual, pago múltiple feliz con 2 facturas de distinto estatus resultante,
  rechazo por exceder `monto_total_pago`, rechazo por factura repetida, atomicidad si
  una factura del lote no existe, cuenta contable inválida, RBAC). Suite completa de
  backend 100% verde, `ruff` limpio, migración aplicada contra la BD de desarrollo.
  Frontend — `tsc`/`eslint` limpios; 2 pruebas nuevas en `RegistrarPagoForm.test.tsx`
  actualizadas (4 campos adicionales ahora exigidos para habilitar "Registrar pago"),
  nuevo `PagoMultipleForm.test.tsx` (4 pruebas: lista facturas con la ya `cobrada`
  deshabilitada, tablero en vivo, registro feliz con el payload correcto, rechazo por
  exceder el monto total) y 1 prueba nueva en `CobranzaFacturasPage.test.tsx` (el botón
  lleva a la pantalla de pago múltiple y "Cancelar" regresa). Suite completa de
  `cobranza` (42 pruebas) sin regresiones.

### ADR-226 — Columnas "Agencia" y "Número de parcialidad" en Cobranza de Facturas (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-04 (petición del usuario): la lista
  (DataTable) de "Cobranza de facturas" agrega 2 columnas: **Agencia** (ya existía
  `CobranzaFactura.agencia_id` desde ADR-225, solo faltaba mostrarla) y **Número de
  parcialidad**, CALCULADA = el `numero_pago` del ÚLTIMO `PagoCliente` registrado para
  esa cobranza.
- **Diseño:** `CobranzaFacturaRead` gana `ultimo_numero_pago` (derivado en cada lectura,
  NUNCA columna — mismo criterio que `importe_cobrado`/`numero_factura`), resuelto por
  `CobranzaFacturaService.ultimo_numero_pago()`: `SELECT numero_pago FROM pago_cliente
  WHERE cobranza_id = ? ORDER BY fecha_pago_cliente DESC, created_at DESC LIMIT 1`. Se
  ordena por `fecha_pago_cliente` (la fecha real del pago) y no por `created_at` (cuándo
  se capturó en el sistema) porque "el último pago realizado" es una noción de negocio
  sobre cuándo ocurrió el pago, no sobre el orden de captura — un pago tardío de una
  fecha anterior no debe desplazar al que de verdad es el más reciente;
  `created_at` solo desempata cuando dos renglones comparten `fecha_pago_cliente` (un
  pago múltiple, ADR-225, genera varios el mismo día). Sin migración: no es columna
  nueva, ninguna tabla cambia.
- **Frontend:** `CobranzaFacturasPage.tsx` agrega `agenciaMap` (mismo patrón que
  `anuncianteMap`, con el combo `useAgenciasInfo` — ya existía, lo usaba el picker de
  pago múltiple) y las 2 columnas al `<table>` de la lista (`oGuion` si no hay agencia o
  no hay pagos todavía). Nada más se tocó — ni el panel de detalle ni Facturación.
- **Ajuste posterior (mismo día, petición del usuario):** "Número de pago" en
  `RegistrarPagoForm.tsx` (pago individual) deja de capturarse a mano — se precarga
  CALCULADO (cantidad de `PagoCliente` ya registrados para esa cobranza + 1, vía
  `pagos.list.data?.items.length` que `CobranzaFacturasPage.tsx` ya traía para "Pagos
  recibidos") y se muestra de solo lectura (`disabled`, tag "Calc" — mismo patrón visual
  que "Fecha estimada cobro"). Deliberadamente por CONTEO, no parseando el texto libre
  del último `numero_pago` (podría no ser numérico, p.ej. "2 de 3"), para que el cálculo
  nunca falle. Solo aplica al pago individual: el pago múltiple (`PagoMultipleForm.tsx`)
  reparte UN `numero_pago` entre varias facturas con historiales distintos, así que no
  hay un "siguiente" único que sugerir — se mantiene como texto libre ahí. También se
  quitó, en el header del panel de detalle, el botón "+ Registrar pago" que duplicaba al
  del pie (quedan el del pie y el del listado "Pagos recibidos").
- **Ajuste posterior #2 (petición del usuario): backfill de `agencia_id` para
  `CobranzaFactura` preexistentes.** El usuario reportó la columna "Agencia" vacía en
  facturas que SÍ tenían agencia en F2. Causa: `agencia_id` solo se deriva en
  `crear_para_factura()` (al TIMBRAR) — las `CobranzaFactura` creadas ANTES de ADR-225
  se quedaron con `agencia_id = NULL` para siempre, nada las recalcula retroactivamente.
  Corrección: migración `608bd39dc2f2` (SOLO datos, sin DDL — mismo patrón que
  `5da59f306b51`), un `UPDATE cobranza_factura SET agencia_id = (SELECT agencia_id FROM
  factura_cliente WHERE factura_id = cobranza_factura.factura_id) WHERE agencia_id IS
  NULL`. También se quitó el link "+ Registrar pago" junto al encabezado "Pagos
  recibidos (N)" (quedaba un tercer botón redundante). Verificado contra la API:
  `A-101019090766` pasó de `"agencia_id":null` a `"agencia_id":"4fde580a-..."`
  (Mindshare México, la agencia real de su `FacturaCliente`). Suite completa de backend
  (798 pruebas) y de `cobranza` en frontend (46 pruebas) sin regresiones tras aplicar la
  migración.
- **Verificado:** backend — 3 pruebas nuevas (`ultimo_numero_pago` nulo sin pagos, toma
  el de `fecha_pago_cliente` más reciente aunque se capture fuera de orden, también lo
  alimenta el pago múltiple). Suite completa de backend 100% verde (798 pruebas),
  `ruff` limpio. Frontend — `tsc`/`eslint` limpios; 2 pruebas nuevas en
  `CobranzaFacturasPage.test.tsx` (agencia + parcialidad visibles con datos, ambas en
  "—" sin ellos). Suite completa de `cobranza` (44 pruebas) sin regresiones.

### ADR-227 — Reordenar "Pago de Múltiples Facturas" + tope por pendiente (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-04 (petición del usuario): 4 ajustes a
  `PagoMultipleForm.tsx` (ninguno toca Facturación): (1) limpiar TODOS los campos del
  pago (fecha, monto total, forma de pago, cuenta contable, fecha pago, referencia,
  facturas marcadas) al cambiar de anunciante/agencia o de modo — antes solo se
  limpiaban los montos por renglón; (2) reordenar "Datos del pago recibido": Fecha pago
  (antes "Fecha de depósito")/Fecha de aplicación, Forma de pago/Cuenta contable,
  Referencia bancaria/Monto total del pago; (3) "Número de pago" sale del formulario y
  se vuelve columna calculada "Número de Parcialidad" en la tabla de facturas
  disponibles; (4) el monto aplicado a CADA factura no puede exceder el pendiente de
  ESA factura — bloquea el guardado con mensaje hasta corregirlo.
- **Diseño — por qué "Número de Parcialidad" se movió al backend (schema, no solo
  UI):** cada factura seleccionada tiene su PROPIO historial de pagos, así que su
  "último + 1" es independiente — dos facturas del mismo lote pueden ir en parcialidades
  distintas (una en su 1er pago, otra en su 3°). El `numero_pago` COMPARTIDO a nivel de
  `PagoMultipleCreate` (como vivía desde ADR-225) no puede representar eso, así que se
  movió a `PagoMultipleItemCreate.numero_pago` (por renglón) — el frontend lo calcula
  (`CobranzaFacturaRead.siguiente_numero_pago`, nuevo campo derivado, NUNCA columna:
  cantidad de `PagoCliente` ya registrados para esa cobranza + 1, por CONTEO — mismo
  criterio de robustez que ADR-226, no se parsea el texto libre de `ultimo_numero_pago`)
  y lo manda tal cual, de solo lectura. `_info_pagos()` en el servicio combina
  `ultimo_numero_pago` + `siguiente_numero_pago` en UNA sola consulta (`COUNT(*)
  OVER()` junto al `numero_pago` más reciente) en vez de 2 separadas.
- **Por qué el tope por pendiente es SOLO frontend:** el backend (`crear_multiple`)
  deliberadamente NO topa cada renglón contra su pendiente (mismo criterio que el pago
  individual desde siempre, ver docstring de `crear_multiple` y
  `test_borrar_un_pago_extra_sobre_una_ya_cobrada_si_se_permite`) — cambiar eso ahí
  habría roto esa tolerancia ya probada y documentada. El usuario pidió la restricción
  específicamente para ESTA pantalla, así que se implementó como validación de UI en
  `PagoMultipleForm.confirmar()`, sin tocar el servicio ni sus pruebas existentes.
- **Verificado:** backend — 4 pruebas nuevas (`siguiente_numero_pago` en "1" sin pagos,
  cuenta correctamente tras 1 y 2 pagos, cada factura de un mismo lote guarda SU propio
  `numero_pago` sin desplazar al de la otra, el campo top-level viejo ahora se rechaza
  con 422). Suite completa de backend 100% verde, `ruff` limpio — sin migración nueva
  (ambos campos nuevos son derivados/ya existían como columna, ninguno es columna
  nueva). Frontend — `tsc`/`eslint` limpios; 2 pruebas nuevas en
  `PagoMultipleForm.test.tsx` (tope por pendiente, limpieza de campos al cambiar de
  modo) + 1 prueba existente actualizada al nuevo payload por renglón. Suite de
  `cobranza` (48 pruebas) sin regresiones. Las 13 fallas de `auth`/`apiClient`/
  `seguridad`/`ordenes` que aparecen en una corrida de TODO el frontend son
  preexistentes (confirmado con `git stash` contra el commit limpio) — ajenas a este
  cambio.
- **Ajustes posteriores (mismo día, petición del usuario):** (1) `PagoMultipleForm.tsx`
  ahora EXCLUYE las facturas ya `cobrada` de la tabla (antes aparecían con el checkbox
  deshabilitado — ya no tienen nada que pagar); (2) el botón "Registrar pago múltiple"
  se deshabilita EN VIVO (no solo al hacer clic) mientras exista algún renglón con monto
  aplicado mayor a su pendiente, con el mensaje visible de inmediato.
- **Verificado:** frontend — 1 prueba actualizada (la cobrada ya no aparece, antes
  esperaba el checkbox deshabilitado) y 1 ampliada (botón deshabilitado en vivo al
  exceder, vuelve a habilitarse al corregir). Suite de `cobranza` (48 pruebas) sin
  regresiones, `tsc`/`eslint` limpios.

### ADR-228 — "Pagos recibidos": orden de columnas + criterio de orden elegible (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-04 (petición del usuario): en
  `PagosClientePage.tsx` (historial global de pagos), la columna "Referencia" se mueve
  justo después de "Fecha" (orden final: Fecha, Referencia, Factura, Monto, Método). Por
  default la lista ordena por Fecha (desc) y luego Referencia (asc); se agrega un combo
  en la toolbar para cambiar el criterio a Fecha (desc) + Factura (asc).
- **Diseño:** orden 100% en el CLIENTE (mismo criterio que el resto de esta pantalla,
  que ya agrega el historial completo en el front ante la ausencia de un `GET` "todos
  los pagos" — ver docstring de `historialPagosCliente`): un `useMemo` ordena `items`
  antes de pintarlos, con un `Orden` (`"fecha_referencia" | "fecha_factura"`) en estado,
  sin tocar el backend ni otras pantallas.
- **Verificado:** frontend — nuevo `PagosClientePage.test.tsx` (3 pruebas: orden de
  columnas en el encabezado, orden por default con 2 pagos del mismo día cuya Referencia
  y Factura quedan en orden CONTRARIO entre sí para distinguir ambos criterios, y el
  cambio de criterio desde el combo). `tsc`/`eslint` limpios. Suite de `cobranza` (51
  pruebas) sin regresiones.

### ADR-229 — "Pagos no asignados" en Pagos recibidos (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-04 (petición del usuario, aclarada con
  `AskUserQuestion`): un pago recibido puede capturarse SIN saber todavía a qué factura
  corresponde, y asignarse después — capacidad nueva, antes imposible (`PagoCliente.
  cobranza_id` era `NOT NULL`).
- **Diseño:** `cobranza_id` pasa a NULLABLE (migración `5f9cb8c5698f`, nullability-only,
  `downgrade` se niega si queda algún pago sin asignar — no hay valor razonable que
  inventarle). 3 endpoints nuevos bajo `/cobranza/pagos`: `POST /no-asignados` (crea sin
  cobranza — reutiliza `PagoClienteCreate` tal cual, sin `recalcular_tras_pago`: no hay
  cobranza que recalcular todavía), `GET /no-asignados` (lista los `cobranza_id IS NULL`,
  nuevo filtro `sin_asignar` en `PagoClienteListParams`/`_apply_filters`), `POST /
  {pago_id}/asignar` (le pone `cobranza_id`, dispara el MISMO `recalcular_tras_pago` que
  un pago nuevo — puede dejar la factura `cobro_parcial` o `cobrada`; rechaza con 409 si
  el pago YA estaba asignado — no hay "reasignar"). `PagoClienteService.eliminar()` se
  ajustó: un pago sin asignar se borra directo, sin los guardarraíles de "cobrada" (no
  hay cobranza a la que afectar). Ningún endpoint/pantalla existente cambió de
  comportamiento para los pagos YA asignados.
- **Frontend (solo "Pagos recibidos", `PagosClientePage.tsx`):** pill "No asignados" en
  la toolbar (mismo patrón `fp`/`active` que `CatalogToolbar`) que cambia la fuente de
  `items` al nuevo `GET /no-asignados` (en vez del historial agregado de siempre); botón
  "+ Pago sin asignar" con un formulario nuevo y más simple,
  `PagoSinAsignarForm.tsx` (mismos campos que `RegistrarPagoForm.tsx` MENOS "Número de
  pago" — la parcialidad no aplica sin una factura concreta — y sin tope de monto contra
  un pendiente, porque no hay factura de la que leerlo); en el detalle, si el pago no
  tiene `cobranza`, un combo (`SearchableSelect`, mismas facturas que Pago Múltiple —
  excluye `cobrada`) + botón "Asignar". `PagoClienteConCobranza.cobranza` pasa a
  `CobranzaFactura | null`; la columna "Factura" muestra un badge "Sin asignar" en vez
  del folio cuando es `null`.
- **Verificado:** backend — 7 pruebas nuevas (crear sin pedir cobranza, listar trae
  solo los sin asignar, asignar recalcula y puede dejar `cobrada`, asignar uno YA
  asignado se rechaza con 409, asignar a una cobranza inexistente da 404, borrar uno sin
  asignar no pide cobranza, RBAC). Suite completa de backend 100% verde, `ruff` limpio,
  migración aplicada contra la BD de desarrollo. Frontend — `tsc`/`eslint` limpios; 3
  pruebas nuevas en `PagosClientePage.test.tsx` (filtro muestra solo los sin asignar con
  su badge, captura llama a `crearNoAsignado` con el payload correcto, asignar llama a
  `asignarPago` con el pago y la factura elegidos). Suite de `cobranza` (54 pruebas) sin
  regresiones.

### ADR-230 — "Pago de menos" crea un huérfano con el sobrante + repartirlo con Pago Múltiple (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-04 (petición del usuario): en Pago Múltiple,
  si `monto_total_pago` no se cubre por completo con las facturas seleccionadas
  (asignación parcial, ya permitida desde ADR-225), el SOBRANTE ya no se pierde: se
  guarda como su propio pago "huérfano" (sin asignar, mismo `pago_multiple_id` — visible
  en "Pagos recibidos" con el filtro de ADR-229). Ese huérfano se puede reabrir y
  repartir entre una o varias facturas con la MISMA pantalla de Pago Múltiple,
  precargada con sus datos.
- **Diseño (backend):** `PagoMultipleCreate` gana `pago_origen_id: UUID | None`.
  `crear_multiple()`: (1) si `suma_asignada < monto_total_pago`, crea un `PagoCliente`
  adicional `cobranza_id=None` con el sobrante (`quantize` a centavos), mismo
  `pago_multiple_id`; (2) si `pago_origen_id` viene, valida que ese pago exista y siga
  SIN asignar (409 si ya tiene `cobranza_id`) y lo BORRA como parte de la MISMA
  transacción, antes de crear los nuevos renglones — así "repartir un huérfano" nunca
  duplica el dinero: o se reemplaza por completo (sin sobrante) o por el huérfano
  original más uno nuevo y más chico (sobrante parcial). Todo dentro del mismo `try/
  except: rollback` ya existente — ninguna operación nueva, solo se le agregó más
  trabajo a la transacción que ya era atómica.
- **Diseño (frontend):** `PagoMultipleForm.tsx` gana la prop opcional `origenHuerfano`
  (nuevo tipo `PagoHuerfanoOrigen`): precarga fecha/forma de pago/cuenta contable/
  referencia/fecha de depósito y BLOQUEA "Monto total del pago" (es dinero ya recibido
  y documentado — no se re-captura); un banner en el header dice qué huérfano se está
  repartiendo. `limpiarCamposPago()` se ajusta: en este modo, cambiar de anunciante/
  agencia NUNCA limpia los datos del pago (son fijos), solo la selección de facturas.
  `PagosClientePage.tsx` agrega el botón "Repartir con Pago Múltiple" junto al
  "Asignar" de siempre (ADR-229) en el detalle de un huérfano, que abre
  `PagoMultipleForm` a pantalla completa (mismo patrón de `capturando`/
  `CobranzaFacturasPage`) con `origenHuerfano` armado desde el pago seleccionado.
- **Verificado:** backend — 7 pruebas nuevas (pago de menos genera el huérfano con el
  sobrante exacto, pago exacto NO genera huérfano, repartir un huérfano sin sobrante lo
  borra y crea los nuevos pagos, repartirlo PARCIALMENTE deja un huérfano nuevo y más
  chico —no el original—, repartir un pago YA asignado se rechaza con 409, origen
  inexistente da 404); 1 prueba existente ajustada (fijó `monto_total_pago` exacto para
  no generar un huérfano inesperado). Suite completa de backend 100% verde, `ruff`
  limpio — sin migración (ningún campo nuevo es columna). Frontend — `tsc`/`eslint`
  limpios; 2 pruebas nuevas en `PagosClientePage.test.tsx` (el formulario precargado
  bloquea el monto y muestra el banner; el payload de registro manda `pago_origen_id`
  con el id del huérfano). Suite de `cobranza` (57 pruebas) sin regresiones.

### ADR-231 — "Asignar" (ADR-229) con monto parcial (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-04 (petición del usuario, reportado con
  captura): el botón simple "Asignar" de un huérfano le asignaba el MONTO COMPLETO del
  huérfano a la factura elegida, aunque excediera su pendiente (p.ej. huérfano de
  $1,000.00, factura con pendiente de $486.40 — se le asignaban los $1,000.00
  completos, dejando la factura con un "pago de más" no deseado). Ahora el monto es
  EDITABLE: se precarga con el MENOR entre el pendiente de la factura y lo que queda
  del huérfano, pero el usuario puede bajarlo para asignar solo una parte.
- **Diseño:** `PagoAsignarFacturaRequest` gana `monto_aplicado: Decimal` (antes solo
  `cobranza_id`). `PagoClienteService.asignar()`: si `monto_aplicado` cubre el huérfano
  COMPLETO, se comporta igual que antes (reutiliza la misma fila, sin split). Si es
  MENOR, hace split: crea un `PagoCliente` NUEVO solo por lo asignado (con su propio
  `numero_pago` — la parcialidad calculada vía `_info_pagos()`, mismo criterio que
  ADR-226/230) y el huérfano ORIGINAL se queda (mismo id) con el restante, más chico —
  nunca se le asigna de más a la factura. Rechaza con 400 si `monto_aplicado` excede el
  monto del huérfano (restricción dura, a nivel de dominio — a diferencia del tope
  contra el PENDIENTE de la factura, que es solo una sugerencia/validación de UI, mismo
  criterio que ADR-227).
- **Verificado:** backend — 3 pruebas nuevas (asignación parcial deja el huérfano
  original más chico y crea uno nuevo para lo asignado, asignación completa reutiliza
  la misma fila sin split, exceder el monto del huérfano se rechaza con 400); 3 pruebas
  existentes ajustadas (ahora `monto_aplicado` es obligatorio en el payload). Suite
  completa de backend 100% verde, `ruff` limpio — sin migración. Frontend — `tsc`/
  `eslint` limpios; "Asignar" ahora muestra un input "Monto a asignar" (visible solo
  tras elegir factura) precargado con el tope sugerido, con su propia validación en
  vivo (excede el huérfano o el pendiente → botón deshabilitado + mensaje). 3 pruebas
  nuevas en `PagosClientePage.test.tsx` (precarga con el tope correcto, el usuario baja
  el monto y se manda tal cual, exceder el pendiente deshabilita el botón). Suite de
  `cobranza` (59 pruebas) sin regresiones.

### ADR-232 — "Facturas al cliente": se oculta el botón "Ver en Cobranza (F3)" (F2)

- **Estado:** aceptada · **Fecha:** 2026-11-05 (petición del equipo): se oculta el botón
  "Ver en Cobranza (F3) →" del panel de detalle de "Facturas al cliente" sin eliminar su
  programación, para poder reactivarlo después sin volver a escribirlo.
- **Diseño:** nueva constante `MOSTRAR_BOTON_VER_EN_COBRANZA = false` en
  `FacturasClientePage.tsx`, agregada como condición adicional (con `&&`) a la
  condición de estado ya existente (`timbrada`/`entregada`/`cobrada`) — el `onClick`,
  la navegación a `/cobranza?factura_id=...` y el resto del botón quedan intactos.
  Poner la constante en `true` reactiva el botón sin tocar nada más.
- **Verificado:** `tsc --noEmit` y `eslint` limpios; suite de `facturacion` (107
  pruebas) sin regresiones — no había pruebas que dependieran de este botón. Sin
  cambios de backend ni de esquema.

### ADR-233 — "Pagos recibidos": la búsqueda cubre fecha, referencia, factura y monto (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-05 (petición del usuario): la caja de
  búsqueda de "Pagos recibidos" solo buscaba por `referencia_pago`. Ahora busca también
  por fecha, número de factura y monto.
- **Diseño:** el filtro de `PagosClientePage.tsx` compara el texto buscado contra el
  valor YA FORMATEADO de cada campo (como se ve en la tabla: `fmtFecha` para la fecha,
  `fmtMoneda` para el monto) además del `numero_factura` de la cobranza y la referencia
  cruda; también compara contra el monto crudo (`monto_aplicado`) para que un valor sin
  signos de moneda (p.ej. "800") encuentre "$800.00". Solo cambia el filtro en memoria
  (`useMemo`) — no hay cambio de API ni de backend.
- **Verificado:** `tsc --noEmit` y `eslint` limpios; suite de `cobranza` (59 pruebas)
  sin regresiones. No se agregaron pruebas nuevas de UI para esta búsqueda porque no
  existían antes para el campo de referencia tampoco (gap preexistente, no introducido
  por este cambio).

### ADR-234 — Detalle de "Pagos recibidos": la referencia sube al encabezado, en negrita (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-05 (petición del usuario, con captura): en
  el panel de detalle de un pago, la referencia estaba hasta abajo de "Datos del pago"
  con el mismo tamaño/peso que el resto de los campos — poco visible. Ahora va en el
  ENCABEZADO del panel, a la derecha, al mismo nivel que el monto, en negrita y con un
  tamaño mayor (15px/700) para que se note de inmediato.
- **Diseño:** el `<div className="dh">` de `PagosClientePage.tsx` pasa a usar
  `dh-row` (clase ya existente en `theme.css`, usada en otras pantallas del patrón
  lista+detalle para poner un elemento a la derecha al mismo nivel que el nombre/monto):
  a la izquierda el monto (`dh-name`) y el badge/fecha (`dh-sub`) igual que antes; a la
  derecha, alineado a la derecha, la etiqueta "Referencia" y su valor en negrita. Se
  quitó el campo "Referencia" de la sección "Datos del pago" para no duplicarlo.
- **Verificado:** `tsc --noEmit` y `eslint` limpios; las 11 pruebas de
  `PagosClientePage.test.tsx` (incluida la del orden de columnas de la TABLA, que no
  cambió) siguen en verde; suite de `cobranza` (59 pruebas) sin regresiones.

### ADR-235 — "Pago Múltiple": el modo "del Anunciante" mezclaba facturas de la agencia (F3)

- **Estado:** aceptada · **Fecha:** 2026-11-05 (petición del usuario, reportado con
  captura): en "Pago de Múltiples Facturas", el modo "Pagar Múltiples Facturas del
  Anunciante" (facturación directa) mostraba TAMBIÉN las facturas de ese mismo
  anunciante que en realidad se facturaron a su agencia — la tabla de "Facturas
  disponibles" mezclaba ambos recepores.
- **Causa raíz:** `CobranzaFacturaRepository._apply_filters` filtraba `anunciante_id` y
  `agencia_id` como condiciones independientes (`WHERE col = valor` solo para el que
  venga en la petición). `CobranzaFactura.anunciante_id` NUNCA es NULL — es "el
  anunciante DE LA ORDEN", no "a quién se factura" — así que una factura facturada a la
  agencia sigue teniendo su `anunciante_id` real, y el filtro `anunciante_id = X` la
  traía igual, sin importar que también tuviera `agencia_id` capturado.
- **Diseño:** cuando la petición manda `agencia_id`, el filtro no cambia (ya era
  correcto: `agencia_id` identifica la factura sin ambigüedad). Cuando manda SOLO
  `anunciante_id` (modo "del Anunciante"), ahora también exige `agencia_id IS NULL` —
  mismo patrón ya usado en F2 para el selector de "Listas para facturar"
  (`FacturaClienteListadoRepository`, `factura_cliente.py`). Nota: el frontend
  (`PagoMultipleForm.tsx`) no cambió — ya mandaba un único filtro según el modo elegido;
  el bug vivía enteramente en el backend.
- **Límite conocido (RESUELTO el mismo día por ADR-236):** se anotó aquí que
  `OrdenCliente.facturacion_directa_cliente` no se propaga a `FacturaCliente`/
  `CobranzaFactura`, y que una orden directa con `agencia_id` capturado como referencia
  seguiría clasificándose mal. El usuario reprodujo justo ese caso en producción el
  mismo día (ver ADR-236) — no era un caso raro, era el caso real reportado.
- **Verificado:** 2 pruebas nuevas en `test_f3_02_cobranza_escritura.py`
  (`test_filtro_por_anunciante_id_excluye_facturas_de_su_agencia`,
  `test_filtro_por_agencia_id_no_se_ve_afectado_por_anunciante_id`); helper `_orden`/
  `_crear_y_timbrar_factura` gana un parámetro `directa: bool` para crear una orden sin
  agencia en las pruebas. Suite completa de backend 100% verde, `ruff` limpio. Sin
  cambios de frontend ni de esquema/migración.

### ADR-236 — `facturado_directo`: el límite conocido de ADR-235 era el bug real (F2/F3)

- **Estado:** aceptada · **Fecha:** 2026-11-05 (petición del usuario, reportado con
  captura, mismo día que ADR-235): tras el fix de ADR-235, el usuario probó de nuevo y
  la factura B-00100245 (facturada DIRECTO al anunciante "Refrescos del Norte") seguía
  apareciendo en el modo "de la Agencia" (Mindshare México) Y había dejado de aparecer
  en el modo "del Anunciante" — justo el límite conocido que ADR-235 dejó anotado como
  "caso raro": confirmado contra la BD en vivo, su orden tenía `agencia_id` = Mindshare
  capturado como referencia, aunque `facturacion_directa_cliente = True`.
- **Causa raíz:** `agencia_id` (en `OrdenCliente`, `FacturaCliente` y
  `CobranzaFactura`) es solo una REFERENCIA capturada — no distingue "a quién se
  factura". Eso solo lo sabe `OrdenCliente.facturacion_directa_cliente`
  (`_receptor_de()`, F2), y F3 nunca tuvo ese dato: ni `FacturaCliente` ni
  `CobranzaFactura` lo guardaban.
- **Diseño:** se agrega `facturado_directo: bool` (default `True`) a `FacturaCliente`
  — calculado una sola vez al crear la factura, igual que `_receptor_de()`
  (`oc.facturacion_directa_cliente or oc.agencia_id is None`) — y a `CobranzaFactura`,
  copiado de `FacturaCliente` al timbrar (mismo criterio que `agencia_id`, ADR-225).
  `CobranzaFacturaRepository._apply_filters` ya NO usa `agencia_id IS NULL`: el modo
  "del Anunciante" exige `anunciante_id = X AND facturado_directo = True`; el modo "de
  la Agencia" exige `agencia_id = Y AND facturado_directo = False` (antes no excluía
  nada además de `agencia_id = Y`, que es justo lo que dejaba pasar a B-00100245).
  Migración `2e0c8a75aad5` (agrega las 2 columnas, `server_default='1'`) +
  `4f286d68a07f` (backfill: `False` donde la orden ligada sea
  `facturacion_directa_cliente = False` CON `agencia_id` capturado; copia a
  `cobranza_factura` desde `factura_cliente` ya corregido).
- **Causa de por qué "no corregiste el error" parecía cierto al reiniciar:** además del
  bug de datos de arriba, un reinicio del backend dejó un proceso `uvicorn --reload`
  fantasma sirviendo código viejo (mismo problema de Windows ya documentado en memoria
  del proyecto) — el fix de código ya estaba bien, pero el servidor en vivo no lo
  reflejaba hasta matar TODOS los procesos `python.exe` con `uvicorn`/`multiprocessing`
  en la línea de comando, no solo el PID de `netstat`.
- **Verificado:** nueva prueba
  `test_agencia_capturada_como_referencia_no_cuenta_como_facturada_a_la_agencia`
  reproduce exactamente el caso real (orden `directa=True` con `agencia_id` capturado)
  y confirma ambos modos; helper `_orden`/`_crear_y_timbrar_factura` gana
  `con_agencia_referencia: bool`. Migraciones corridas y backfill verificado contra la
  BD de desarrollo (consulta directa confirmó `facturado_directo` correcto antes y
  después). Endpoint probado en vivo contra los 3 números de factura del reporte
  original. Suite completa de backend 100% verde (exit 0), `ruff` limpio. Sin cambios
  de frontend — el bug era 100% de backend/datos.

### ADR-237 — Nuevo formato de folio: `OS-AAAA-MM-######` / `OT-AAAA-MM-######X` (F1)

- **Estado:** aceptada · **Fecha:** 2026-11-05 (petición del usuario, con captura):
  cambia el formato del consecutivo interno de Órdenes de Servicio (antes `OrdenCliente`
  usaba el prefijo "OC") y Órdenes de Transmisión (antes `OrdenEstacion` usaba "OE").
  Nuevo: `OS-AAAA-MM-######` (Orden de Servicio) y, por derivación, `OT-AAAA-MM-######X`
  (Orden de Transmisión, "X" = letra de estación, igual mecánica que antes). Decisiones
  confirmadas con el usuario antes de programar: (1) el consecutivo sigue siendo
  **GLOBAL** (no reinicia por año ni por mes — el segmento `AAAA-MM` es solo la
  etiqueta del momento en que se creó esa orden, no particiona el conteo); (2) las
  órdenes YA EXISTENTES (`OC-AAAA-####`/`OE-AAAA-####X`) se quedan tal cual, sin
  backfill — solo las órdenes NUEVAS usan el formato nuevo.
- **Diseño:** `OrdenClienteService._siguiente_folio` (`orden_cliente.py`) ahora recibe
  también el MES de `fecha_venta` y arma `f"OS-{anio}-{mes:02d}-{maximo + 1:06d}"` (6
  dígitos, antes 4). El escaneo del consecutivo usa DOS regex (`_FOLIO_RE_NUEVO` +
  `_FOLIO_RE_VIEJO`) para seguir contando los folios viejos en el máximo — si solo
  reconociera el formato nuevo, el consecutivo se reiniciaría de golpe en la primera
  orden nueva. `OrdenEstacionService.create()` (`orden_estacion.py`) deriva el prefijo
  de la OE del folio REAL de su OC padre (si empieza con `"OS-"` → `"OT-"`, si no →
  `"OE-"` como antes) — nunca asume el formato nuevo a la fuerza, porque una OC vieja
  puede recibir una OE nueva después de este cambio. Ningún cambio de esquema: ambos
  campos (`Unicode(20)`/`Unicode(25)`) ya alcanzan para el folio más largo.
- **Verificado:** 3 pruebas nuevas en `test_f1_05_ordenes_escritura.py` —
  `test_siguiente_folio_sigue_contando_los_folios_en_formato_viejo` (mezcla un folio
  viejo con uno alto y confirma que el nuevo consecutivo continúa desde ahí, no desde
  el piso de 40), `test_crear_oe_bajo_oc_en_formato_viejo_conserva_el_prefijo_oe` (una
  OC con folio viejo recibe una OE nueva y esta conserva `"OE-"`), más el ajuste de las
  2 pruebas existentes que ya comparaban folios (ahora con el formato nuevo). Suite
  completa de backend 100% verde (exit 0), `ruff` limpio. Sin migración ni cambios de
  frontend (el frontend solo muestra `folio_orden`/`folio_orden_estacion`, no los
  genera ni los valida con una expresión regular propia).

### ADR-238 — Bug de fechas en "Campaña y montos": calendario adelantado un día y Fin sin validar contra Inicio (F1, frontend)

- **Estado:** aceptada · **Fecha:** 2026-11-05 (bug reportado por el usuario, con
  captura, en `OrdenClienteForm.tsx`, sección "Campaña y montos"). Dos defectos
  distintos en el mismo formulario:
  1. El calendario nativo del `<input type="date">` bloqueaba seleccionar el día de
     hoy y obligaba a elegir mañana. Causa: el `min` (y los `.refine()` de "no puede
     ser fecha pasada" de Zod) se calculaban con
     `new Date().toISOString().slice(0, 10)`, que convierte a UTC ANTES de cortar la
     fecha. México está en UTC-6 todo el año (sin horario de verano desde 2022), así
     que desde las 18:00 hora local el día en UTC ya es el siguiente — "hoy" se
     calculaba mal exactamente en esa ventana de 6 horas.
  2. El input de "Fin de campaña" no tenía atributo `min` en absoluto: el calendario
     nativo dejaba elegir cualquier fecha, incluida una anterior a "Inicio de
     campaña" (reproducido en la captura: inicio 06/11/2026, fin 02/11/2026, "Días
     campaña" se quedaba en "–"). La regla "fin ≥ inicio" solo existía como
     `.refine()` de Zod, que corre hasta enviar el formulario — no impedía la
     selección en el calendario.
- **Diseño:** `OrdenClienteForm.tsx` agrega `hoyLocal()`, que arma la fecha ISO a
  partir de los componentes LOCALES (`getFullYear()`/`getMonth()`/`getDate()`), nunca
  de `toISOString()`. Reemplaza las 3 apariciones de la fórmula rota: el `min` de
  "Fecha de venta", el `min` de "Inicio de campaña" y los dos `.refine()` de "no puede
  ser fecha pasada" (fecha de venta e inicio de campaña). El input de "Fin de
  campaña" ahora sí tiene `min={fechaInicio || hoyLocal()}` (`fechaInicio` es el
  `watch()` que ya existía para el cálculo de "Días campaña"), así el calendario
  nativo bloquea fechas anteriores al Inicio elegido — la validación de Zod
  (`fin >= inicio`) se conserva como respaldo al enviar.
- **Verificado:** `tsc --noEmit` y `eslint` limpios; suite `ordenes` del frontend
  278/278 verde. Se corrigieron también 5 pruebas de `OrdenClienteForm.test.tsx` que
  usaban la misma fórmula UTC rota para simular "ayer" (ahora `fechaLocalConOffset()`,
  un helper local al archivo de prueba con la misma lógica de componentes locales) o
  fechas fijas ya vencidas (`"2026-11-01"`/`"2026-12-15"`, hardcodeadas desde que se
  escribió la prueba; reemplazadas por offsets relativos a "hoy" para que no caduquen).
  Sin cambios de backend ni de esquema: el bug era enteramente de UI.

### ADR-239 — FacturaAgencia pasa de 1:1-por-factura a N:M vía `FacturaAgenciaOrden` (F2, SUSTITUYE ADR-079/082 para Agencia)

- **Estado:** aceptada · **Fecha:** 2026-11-06 (petición del usuario, con captura):
  "Nueva factura de agencia" solo permitía elegir UNA orden por factura ("Orden
  relacionada", combo de selección simple) mientras que "Nueva factura de afiliado" ya
  permitía elegir VARIAS (combo "Buscar y agregar", acumulando montos). El usuario pidió
  el mismo comportamiento para Agencia (y, en una siguiente entrega, para Vendedor):
  poder seleccionar varias órdenes e ir acumulando los totales de la comisión
  correspondiente.
  **Esto revierte una decisión arquitectónica previa, explícitamente documentada:**
  ADR-079 decía *"a diferencia de FacturaAfiliado, la relación FacturaAgencia ↔
  OrdenCliente es 1:N por diseño — una OC puede tener varias facturas de agencia
  (parcialidades), NO N:M vía tabla intermedia: por eso aquí NO se replica el combo de
  selección MÚLTIPLE de ADR-083"*. Ese "1:N" seguía siendo 1:1 **por factura** (un solo
  `orden_id` en la cabecera); lo que cambia aquí es justo eso — ahora N:M vía
  `FacturaAgenciaOrden`, mismo patrón que `FacturaAfiliadoOrden`. La relación "misma OC
  en facturas de agencia DISTINTAS" (parcialidades) **no cambia**: sigue permitida,
  solo ya no repetible DENTRO de la misma factura (antes ni siquiera existía esa
  restricción porque no había combo múltiple).
  Dos decisiones de cálculo, confirmadas con el usuario antes de programar:
  1. **Suma automática, sin captura manual:** a diferencia de `FacturaAfiliado` (donde
     Subtotal/IVA se siguen capturando a mano, reconciliados contra la factura real del
     proveedor vía las tarjetas "Asignado"/"Sin asignar"), aquí Subtotal/IVA/Total
     **dejan de capturarse** — se calculan como la suma de la comisión de cada orden
     elegida, más IVA a la tasa central. Ya no hay nada que reconciliar: no existe un
     documento externo con un monto distinto al que el sistema calcula.
  2. **Cada orden usa SU PROPIO % ya pactado:** el campo único "% de comisión" de la
     cabecera (editable, sugerido del catálogo) desaparece. Cada orden agregada usa su
     propio `OrdenCliente.porcentaje_comision_agencia_snap` (si lo tiene) o, si no, el
     default del catálogo de la agencia — igual fallback que ya existía, solo que ahora
     se resuelve POR ORDEN en vez de una sola vez para toda la factura.
- **Diseño:**
  - Backend (`factura_agencia.py`): nuevo modelo `FacturaAgenciaOrden` (puente,
    `UniqueConstraint(factura_agencia_id, orden_id)`, `porcentaje_comision_snap` +
    `comision_calculada` congelados al agregar la orden — mismas 5 columnas de forma
    que `FacturaAfiliadoOrden`, pero `comision_calculada` es DERIVADA
    (`orden.total * porcentaje / 100`), no capturada como `monto_asignado`).
    `FacturaAgencia` pierde `orden_id` y `porcentaje_comision_agencia`; `comision_agencia`
    pasa a NOT NULL (antes opcional) — es ahora la suma agregada, igual que
    `monto_factura_agencia` (se conserva como alias con ese nombre porque la pantalla ya
    lo mostraba como "Monto comisión"). Nuevo CHECK `ck_factura_agencia_iva_tasa`
    (`ROUND(iva, 2) = ROUND(monto * 0.16, 2)`) porque, a diferencia de
    `FacturaAfiliado`, aquí el IVA SÍ se calcula (ya no hay factura real de un tercero
    que reconciliar con posibles retenciones).
    `FacturaAgenciaCreate`/`Update`: `orden_id: UUID` → `ordenes_ids: list[UUID]`
    (mínimo 1 en el alta — sin órdenes no hay comisión que calcular). `_validar_ordenes()`
    + `_aplicar_ordenes()` mismo patrón que `_validar_ordenes_estacion()`/
    `_aplicar_asignaciones()` en `FacturaAfiliado`. Nuevo endpoint
    `GET /{id}/ordenes` (lista la puente, denormalizada). `ordenes-facturables` (combo)
    gana el campo `porcentaje_comision_agencia_snap` (el % propio de esa orden, para que
    el front muestre cuál se usaría antes de agregarla) junto al
    `porcentaje_comision_agencia_default` que ya tenía.
    `Agencia.porcentaje_comision_agencia_default` es NOT NULL (default 0) — siempre hay
    un `%` resoluble, aunque sea 0; no existe el caso "sin % en ninguna parte" como
    error de dominio, solo como comisión de $0.00 (test
    `test_sin_porcentaje_en_la_orden_ni_en_el_catalogo_la_comision_es_cero`).
  - 3 migraciones (mismo criterio de 3 pasos que ADR-236, con un tercero porque aquí
    además hay que ELIMINAR columnas): `b7f3a1c9d2e4` (crea `factura_agencia_orden`) →
    `d4e8f1a2c6b3` (backfill: cada `FacturaAgencia` existente pasa su `orden_id`/`%`/
    comisión de la cabecera a una fila de la puente) → `f2a9c5d7e1b8` (suelta
    `orden_id`/`porcentaje_comision_agencia` de la cabecera, vuelve `comision_agencia`
    NOT NULL, agrega el CHECK de IVA). `downgrade()` de la migración de datos es
    irreversible a propósito: una factura con VARIAS órdenes (el objetivo mismo del
    cambio) no tiene un único `orden_id` al que volver.
  - `requisicion.py` (F3): `FacturaAgenciaDisponibleRead.orden_id` se quita (ya no
    existe esa columna en `FacturaAgencia`; el campo no se usaba en el frontend, se
    confirmó por grep antes de quitarlo — `Requisicion.factura_agencia_id` referencia
    la FACTURA, nunca leyó su `orden_id`).
  - Frontend: `FacturaAgenciaForm.tsx` clona el patrón de `FacturaAfiliadoForm.tsx`
    (combo "Buscar y agregar", lista de órdenes con botón ✕, limpieza al cambiar de
    agencia con el mismo fix anti-StrictMode de ADR-088) — sin tarjetas
    "Asignado"/"Sin asignar" (no aplican: no hay nada que capturar a mano contra qué
    reconciliar). Cada renglón muestra folio, % propio, comisión de esa orden y
    anunciante; Subtotal/IVA/Total se muestran con tag "Calculado". `FacturasAgenciaPage.tsx`
    cambia la sección "Orden relacionada"/"Cálculo de comisión" por "Órdenes asignadas"
    (mismo patrón que la sección homónima de Afiliado) y la columna de lista "Orden
    relacionada" por "Órdenes asig." (conteo, igual que "OE Asig." en Afiliado).
- **Verificado:** backend — 3 migraciones aplicadas en limpio sobre SQLite (dev), suite
  completa de backend 100% verde (exit 0), `ruff` limpio. Pruebas nuevas:
  acumulación de 2 órdenes con `%` distintos cada una, rechazo de orden repetida en la
  misma factura, rechazo de alta sin ninguna orden, reasignación de agencia+órdenes al
  editar, y el caso "misma orden en facturas de agencia distintas sigue permitido"
  (parcialidades). Frontend — `tsc --noEmit`/`eslint` limpios, suite `facturacion`
  110/110 verde (incluye la reescritura completa de `FacturaAgenciaForm.test.tsx` y
  `FacturasAgenciaPage.test.tsx` al nuevo contrato multi-orden).
  **Replicado en la MISMA entrega para `FacturaVendedor`** (petición explícita del
  usuario: "hazlo para todos de una vez") — ver ADR-240.

### ADR-240 — FacturaVendedor pasa de 1:1-por-factura a N:M vía `FacturaVendedorOrden` (F2, mismo cambio que ADR-239)

- **Estado:** aceptada · **Fecha:** 2026-11-06 (petición del usuario: "hazlo para
  todos" — aplicar a `FacturaVendedor` el mismo cambio que ADR-239 hizo para
  `FacturaAgencia`, en la misma entrega, sin esperar a validar Agencia primero). Mirror
  exacto de ADR-239: nueva tabla puente `FacturaVendedorOrden`
  (`porcentaje_comision_snap`/`comision_calculada` por fila, congelados al agregar),
  `FacturaVendedor` pierde `orden_id`/`porcentaje_comision_vendedor`,
  `comision_vendedor` pasa a NOT NULL (alias de `monto_factura_vendedor`),
  `ordenes_ids: list[UUID]` reemplaza a `orden_id` en `FacturaVendedorCreate`/`Update`,
  mismo CHECK nuevo `ck_factura_vendedor_iva_tasa`. Diferencias puntuales frente a
  Agencia (ya existentes desde que se creó esta entidad): el combo filtra por
  `OrdenCliente.vendedor_principal_id` (no por `agencia_id`), el `%` propio de cada
  orden es `OrdenCliente.porcentaje_comision_vendedor_principal_snap` (no
  `..._agencia_snap`), y el catálogo de respaldo es `Vendedor.porcentaje_comision_default`
  (no `Agencia.porcentaje_comision_agencia_default`) — también NOT NULL con default 0,
  mismo caso límite ("sin % en ninguna parte → comisión $0.00, no error").
- **Diseño:** 3 migraciones mirror de las de Agencia
  (`a1b2c3d4e5f6`/`b2c3d4e5f6a7`/`c3d4e5f6a7b8`, encadenadas después de
  `f2a9c5d7e1b8`). `FacturaVendedorForm.tsx`/`FacturasVendedorPage.tsx` clonan
  exactamente `FacturaAgenciaForm.tsx`/`FacturasAgenciaPage.tsx`. Efecto colateral
  detectado y corregido: `RequisicionesPage.tsx` (F3) todavía leía
  `FacturaAgenciaInfo.orden_id`/`FacturaVendedorInfo.orden_id` (vestigio del diseño
  1:1-por-factura, para el badge "Orden de servicio" de requisiciones `pago_agencia`/
  `comision_vendedor`) — se reemplazó por el mismo patrón que ya usaba `pago_afiliado`
  (`useAsignacionesFacturaAfiliado`): nuevos hooks `useOrdenesFacturaAgencia`/
  `useOrdenesFacturaVendedor` en `cobranza/hooks.ts`, que llaman a
  `facturaAgenciaApi.ordenes`/`facturaVendedorApi.ordenes` (F2) y muestran TODOS los
  folios de la factura seleccionada, no solo uno.
- **Verificado:** backend — mismas 3 migraciones aplicadas en limpio sobre SQLite (dev)
  encima de las de Agencia, suite completa de backend 100% verde (exit 0), `ruff`
  limpio. Frontend — `tsc --noEmit`/`eslint` limpios, suites `facturacion` (172
  contando ambos módulos) y `cobranza` verdes tras el fix de `RequisicionesPage.tsx`.

### ADR-241 — "Pagos recibidos" (F3): el buscador de la toolbar también cubre el número de pago (parcialidad)

- **Estado:** aceptada · **Fecha:** 2026-11-09 (petición del usuario, probando la
  pantalla en vivo tras el restart: "corrige esta pantalla que busque por pago,
  referencia y factura"). ADR-233 ya había extendido el filtro de `PagosClientePage.tsx`
  más allá de solo `referencia_pago` (agregando fecha, factura y monto formateados/crudo),
  pero se quedó fuera `numero_pago` (columna "Número de parcialidad") — el usuario podía
  ver el número de parcialidad en la tabla pero no encontrar un pago tecleándolo.
- **Diseño:** se agrega `p.numero_pago ?? ""` al arreglo de campos comparados en el
  `useMemo` de `items` (mismo criterio: comparación insensible a mayúsculas/minúsculas,
  substring). Placeholder de la caja de búsqueda actualizado de "Buscar fecha,
  referencia, factura o monto…" a "Buscar pago, referencia, factura, fecha o monto…"
  para reflejar el campo nuevo. Sin cambios de API: sigue siendo un filtro en memoria
  sobre los datos ya traídos por `useHistorialPagosCliente`/`useNoAsignados`.
- **Verificado:** nueva prueba en `PagosClientePage.test.tsx` ("el buscador filtra por
  número de pago, referencia y factura") más la suite completa del archivo (12/12
  verdes) y `tsc --noEmit` limpio.

### ADR-242 — OrdenCliente: la agencia sugerida por el anunciante no traía su % de comisión

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario, con captura: "cuando
  el anunciante tiene asignada una agencia por default y se carga en automático en el
  combo de la agencia, no está cargando la comisión de esa agencia preseleccionada").
  `onAgenciaChange` (cuando el usuario elige la agencia a mano) sí autocargaba
  `porcentaje_comision_agencia_snap` desde `Agencia.porcentaje_comision_agencia_default`,
  pero `onAnuncianteChange` solo hacía `setValue("agencia_id", ...)` al sugerir la agencia
  del anunciante, sin tocar el % — quedaba vacío hasta que el usuario reseleccionaba la
  agencia a mano.
- **Diseño:** en `OrdenClienteForm.tsx` (`onAnuncianteChange`), al autocargar
  `agencia_id` desde `anunciante.agencia_id` (solo si el campo agencia estaba vacío, se
  sigue respetando que no sobrescribe una elección manual), también se autocarga
  `porcentaje_comision_agencia_snap` con `findAgencia(anunciante.agencia_id)
  .porcentaje_comision_agencia_default` — mismo criterio que `onAgenciaChange`, y solo si
  el % no se había capturado ya a mano.
- **Verificado:** 2 pruebas en `OrdenClienteForm.test.tsx` — la existente ("elegir un
  anunciante con agencia asociada sugiere la agencia...") extendida para afirmar el %
  autocargado, más una nueva que confirma que un % ya capturado a mano no se sobrescribe
  al cambiar de anunciante. Suite completa (47/47 verdes) y `tsc --noEmit` limpio.

### ADR-243 — OrdenCliente: no se puede dejar "Facturación a la Agencia" sin una agencia

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario, con captura: "no te
  debe permitir facturar a la agencia, si no seleccionaste una agencia" — la captura
  mostraba el combo "Agencia" en "Sin agencia (venta directa)" con el radio "Facturación
  a la Agencia" marcado). `afiliado_factura_directo_al_cliente = True` (nombre de columna
  de la spec v2, "Facturación a la Agencia" en la UI) podía quedar activo sin
  `agencia_id`: al elegir esa opción con una agencia ya puesta y luego quitarla del
  combo, el radio no reaccionaba — quedaba en un estado inconsistente de negocio (¿a
  quién factura, si no hay agencia?).
- **Diseño (3 capas, defensa en profundidad):**
  1. **UI:** en `OrdenClienteForm.tsx`, el radio "Facturación a la Agencia" ahora se
     `disabled` cuando no hay `agencia_id` (con un hint: "Selecciona una agencia para
     poder usar esta opción.") — no se puede ni elegir sin agencia.
  2. **`onAgenciaChange`:** si el usuario quita la agencia (vuelve a "Sin agencia") con
     esa opción ya activa, se revierte automáticamente a "Facturación directa al
     cliente" (recalculando `direccion_facturacion` desde el Anunciante, mismo criterio
     que el radio de esa opción).
  3. **Zod (respaldo) + backend (autoridad real):** nuevo `.refine` a nivel de objeto en
     el schema (`path: ["agencia_id"]`) y, en `OrdenClienteService` (`_pre_create`/
     `_pre_update`), nuevo helper `_validar_facturacion_agencia` que rechaza con
     `DomainError` si `afiliado_factura_directo_al_cliente` efectivo es `True` y
     `agencia_id` efectivo es `None` — cubre llamadas directas a la API y órdenes YA
     guardadas con el estado inconsistente antes de este fix (no podrán reguardarse sin
     corregirlo).
- **Verificado:** backend — 3 pruebas nuevas en `test_f1_05_ordenes_escritura.py`
  (alta rechazada sin agencia, alta aceptada con agencia, edición rechazada al quitar la
  agencia con la opción activa), suite completa de backend verde (exit 0), `ruff`
  limpio. Frontend — 3 pruebas nuevas en `OrdenClienteForm.test.tsx` (radio
  deshabilitado/habilitado, reversión automática al quitar la agencia, mensaje de error
  al reguardar una orden con el estado heredado inconsistente) más la prueba existente
  del radio group ajustada (ahora selecciona una agencia primero). Suite de `ordenes`
  completa (282/282), `tsc --noEmit`/`eslint` limpios.

### ADR-244 — OrdenCliente: "Motivo del cambio de comisión" pasa de texto libre a combo del catálogo

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario: nuevo `clave_base`
  `CambioComision` en Constantes del Sistema/`MotivoCambio`, mismo mecanismo ya usado por
  `CambioTarifa` (ADR-179/183, `TarifaForm.tsx`/`OrdenEstacionForm.tsx`) y `CambioFecha`
  (ADR-178/180, el de inicio/fin de campaña en este MISMO formulario) — el motivo de
  comisión (`motivo_cambio_comision`) era el único de los 3 que seguía siendo texto
  libre, sin selector.
- **Diseño:** en `OrdenClienteForm.tsx`, nueva constante `CLAVE_BASE_MOTIVO_COMISION =
  "cambiocomision"`, un `useConstantes().useList({ grupo: "MotivoCambio", activo: true,
  size: 100 })` filtrado por esa clave base (idéntico a `motivosCambioFecha`), y el
  `<input>` de la sección "Equipo comercial y comisiones" se reemplaza por el mismo
  patrón select-con-fallback-a-texto-libre (si el catálogo no tiene ninguna opción
  activa, sigue aceptando texto libre — no bloquea el guardado por eso). De paso se
  corrigió una inconsistencia menor: el campo nunca tenía un `disabled` basado en "¿de
  verdad cambió algún %?" (a diferencia de fecha, que sí lo tenía desde ADR-180) — nuevo
  `algunaComisionCambio` (calculado en render, mismo criterio que `algunaFechaCambio`)
  ahora deshabilita el campo mientras los 3 % sigan iguales a `defaultValues`. Sin
  cambios de esquema/backend: el campo y su validación (obligatorio solo si de verdad
  cambió un %) ya existían.
- **Datos sembrados (dev):** 3 filas en `MotivoCambio`/`CambioComision` (vía la API real,
  no en `seed_dev.py` — ni `CambioTarifa` ni `CambioFecha` se siembran ahí tampoco, el
  catálogo se captura por la pantalla): "Negociación comercial distinta al % default del
  catálogo", "Corrección de error de captura", "Comisión especial pactada por
  volumen/campaña".
- **Verificado:** `OrdenClienteForm.test.tsx` — prueba existente ajustada (ahora espera a
  que resuelva la consulta compartida de Constantes antes de interactuar con el combo) y
  nueva prueba del `disabled`/`enabled` en vivo al cambiar y revertir un %. Suite
  completa (51/51), `tsc --noEmit`/`eslint` limpios.

### ADR-245 — PDFs de OrdenEstacion: cada uno trae el comentario que le corresponde (y se quitan los textos fijos "por default")

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario, con capturas de los
  3 PDFs). Antes: PDF 1 "Orden de servicio" (`generar_pdf_servicio`) mostraba
  `oe.observaciones_estacion` bajo "Observaciones" — el comentario de la OrdenEstacion,
  no el de la OrdenCliente (que da nombre a este PDF: "orden de servicio" = OrdenCliente
  en el glosario del proyecto, la pantalla de alta se llama literalmente "Nueva Orden de
  Servicio"). PDF 2 "Horarios programados" (`generar_pdf_programados`) no mostraba NINGÚN
  comentario. PDF 2 y 3 ("Horarios reales", `generar_pdf_reales`) mostraban un párrafo
  fijo de ayuda ("Sin reporte detallado del afiliado adjunto…"/"Detalle agregado por
  día…") cada vez que no había un reporte de afiliado cargado — texto genérico que el
  usuario pidió quitar ("los comentarios que pones por default… no sirven").
- **Diseño:** en `orden_estacion_pdf.py` — (1) `generar_pdf_servicio`: el párrafo
  "Observaciones" ahora arma `" · ".join(oc.observaciones_predefinidas,
  oc.observaciones_libres)` (mismo criterio de unión que `OrdenClienteDetailPanel.tsx`),
  nunca `oe.observaciones_estacion`. (2) `generar_pdf_programados`: se agrega el mismo
  párrafo "Observaciones" pero con `oe.observaciones_estacion` — el comentario de la
  orden de transmisión (OrdenEstacion) vive aquí, no en Servicio. (3) Ambos
  (`generar_pdf_programados`/`generar_pdf_reales`): se quita el `else` que mostraba el
  texto fijo de ayuda cuando no hay `reporte_programados_ref`/`reporte_reales_ref` — sin
  reemplazo, simplemente no se menciona el adjunto si no existe (el `if` que sí muestra
  el nombre del archivo cuando SÍ está adjunto se conserva, es dato real, no relleno).
  PDF 3 (reales) sigue sin mostrar ningún comentario — a propósito, por petición del
  usuario.
- **Verificado:** 5 pruebas nuevas en `test_f1_06_ordenes_pdf.py` (Servicio muestra el
  comentario de la OC y NO el de la OE; Servicio sin comentario de OC muestra "—";
  Programados muestra el comentario de la OE; Programados ya no muestra el texto fijo
  sin adjunto; Reales no muestra ningún comentario ni el texto fijo). Suite completa del
  archivo (29/29) y `ruff` limpio.

### ADR-246 — Combos "Motivo del cambio" (Tarifa/OrdenCliente/OrdenEstacion): alta de un motivo nuevo al vuelo, directo en el catálogo

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario): "agregar un botón a
  un costado del selector... o que desde el combo se pueda 'agregar un motivo'... que dé
  de alta en el catálogo de constantes de manera automática". Se preguntó al usuario (vía
  `AskUserQuestion`) entre un botón aparte o un combo "creatable" (escribir y ofrecer
  "Crear..."), y entre acotar el permiso nuevo a Ventas o también Dirección/Admin — eligió
  combo "creatable" y "Ventas + Dirección/Admin, roles revisables más adelante".
- **Bloqueador detectado antes de programar:** el alta genérica de `ConstanteSistema`
  (`POST /catalogos/constantes`) exige `catalogos:crear`, y en la matriz RBAC Ventas solo
  tiene `READ` sobre catálogos (decisión deliberada de F0-00: "solo Admin escribe
  catálogos") — a Ventas, que es quien captura Orden de Servicio/Orden de Transmisión/
  Tarifa (donde viven los 4 combos), le tronaría 403.
- **Diseño — 3 capas:**
  1. **Backend, permiso angosto y SEPARADO de "catalogos":** nuevo módulo RBAC
     `motivos_cambio` (`app/core/security.py`) con `Area.VENTAS`/`Area.DIRECCION` en
     `WRITE` (Admin siempre WRITE vía `_nivel()`) — NO se amplía `catalogos` en general,
     solo esta acción puntual.
  2. **Backend, endpoint dedicado que fuerza el grupo:** `POST
     /catalogos/constantes/motivos-cambio` (`constantes_sistema.py`), schema
     `MotivoCambioCreate{clave_base, descripcion}` (sin campo `grupo`: nunca llega del
     cliente, se fuerza a `GrupoConstante.MOTIVO_CAMBIO` en el propio endpoint) — gateado
     con `requiere_permiso("motivos_cambio:crear")`, reutiliza
     `ConstanteSistemaService.create()` (que ya le agrega el sufijo secuencial,
     `_siguiente_clave_motivo_cambio`, ADR-178). Así el endpoint NUNCA puede dar de alta
     nada fuera de `MotivoCambio`, aunque el área tenga el permiso.
  3. **Frontend, combo "creatable":** `SearchableSelect` (`shared/ui/`) gana `onCreate`/
     `creando` — si lo escrito no coincide (case-insensitive) con ninguna opción, ofrece
     un renglón "+ Crear "...""; al elegirlo, dispara `onCreate(texto)` y cierra la
     lista (quien usa el componente decide qué hacer, normalmente una mutación). También
     se corrige que el input mostraba vacío si `value` no estaba entre `options`
     (`seleccionada?.label ?? value`, antes `?? ""`) — necesario para que, justo después
     de crear un motivo, se vea aunque la lista cacheada todavía no lo tenga.
     `useCrearMotivoCambio()` (nuevo hook en `constantesSistema/hooks.ts`) invalida la
     key `["constante"]` al resolver. Se aplica a los 4 combos existentes — reemplaza por
     completo el fallback "cae a texto libre si el catálogo está vacío" de ADR-179/180/
     183/244 (ya no hace falta: el combo cubre ambos casos) en `TarifaForm.tsx`,
     `OrdenEstacionForm.tsx` (clave `CambioTarifa`) y `OrdenClienteForm.tsx` (claves
     `CambioFecha`/`CambioComision`).
- **Verificado:** backend — 4 pruebas nuevas en `test_f0_05_constantes.py` (Ventas y
  Dirección pueden crear motivos, otra área no puede con 403, reusa el sufijo secuencial
  existente), suite completa de backend verde (exit 0), `ruff` limpio. Frontend — 6
  pruebas nuevas en `SearchableSelect.test.tsx` (filtra/selecciona, sin `onCreate` nunca
  ofrece crear, ofrece crear solo si no coincide exacto, llama a `onCreate` con el texto
  recortado y cierra la lista, `creando` bloquea un segundo click, `value` fuera de
  `options` se muestra tal cual); pruebas existentes de `OrdenClienteForm.test.tsx`/
  `OrdenEstacionForm.test.tsx` reescritas para el nuevo patrón de interacción (escribir +
  click en la opción, en vez de `fireEvent.change` directo sobre un `&lt;select&gt;`
  nativo) — ambas suites completas en verde, `tsc --noEmit`/`eslint` limpios.

### ADR-247 — "Capturar Reales" vía layout: valida hora dentro de rango (soft), quita la auditoría automática de "cambio de horario"

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario, con capturas,
  revisada y comentada ANTES de implementar — `AskUserQuestion` confirmó 2 puntos:
  marcar-sin-bloquear la hora fuera de rango, e ignorar silenciosamente una columna
  `Spots` sobrante en el layout). 4 puntos pedidos por el usuario:
  1. Fecha dentro de campaña: ya se validaba (días nuevos, ADR-149/174b). Sin cambio.
  2. Hora dentro de la ventana programada (`hora_inicio`–`hora_fin` del día): **nueva**,
     solo informativa — "que la marque y deje que continúe con el procesamiento".
  3. Ya no auditar "cambio de horario": se quita la `Incidencia` automática
     `TipoIncidencia.CAMBIO_HORARIO` que generaba `avanzar_reales` cuando el layout
     reportaba una hora distinta a `OrdenEstacionDia.hora_inicio` (ADR-174b). Motivo del
     usuario: cuando un día tiene varios spots programados a la misma `hora_inicio`
     (ADR-127), esa hora es una PROYECCIÓN, no un horario real por spot — comparar la
     hora real contra ella no era una señal confiable.
  4. Diferencias totales de spots: revisada, ya funcionaba bien (sin cambios).
  Además, confirmado con el usuario: el layout CSV que se comunica al afiliado deja de
  incluir `Spots` (`Estacion, Fecha, Hora` en vez de `Estacion, Fecha, Hora, Spots`) —
  "aún no les hemos dado el layout, no hay problema si dejamos de meter el spot" (sin
  archivos legacy que soportar). Consecuencia pedida por el usuario: la columna "Spots"
  en pantalla ya no aporta nada con un layout cargado (cada fila ya es 1 spot) y se
  retira ahí (se conserva intacta en la captura manual); "Horario de transmisión" se
  angosta (antes sin ancho fijo).
- **Diseño — backend** (`orden_estacion.py`): `TipoIncidencia.CAMBIO_HORARIO` (spec BD
  v2, `incidencia.py`) **NO se toca** — sigue disponible para alta MANUAL a futuro, que
  es justo lo que su propio diseño híbrido (ADR-031) ya preveía para ese tipo; lo que se
  quita es la generación AUTOMÁTICA desde `avanzar_reales`, que nunca debió existir bajo
  ese diseño. Se elimina `OrdenEstacionDiaRealIn.hora_real` (ya nada lo consume) y
  `LayoutRealAplicadoRead.cambio_horario`; `hora_real` en `LayoutRealAplicadoRead` pasa
  de "solo si difiere" a SIEMPRE poblado para un par emparejado (`None` solo en un día
  programado que el archivo no mencionó). Nada de esto toca el CSV parser en sí
  (`Estacion, Fecha, Hora, Spots` sigue aceptándose tal cual, `Spots` opcional — el
  cambio de layout comunicado al afiliado es un cambio de QUÉ SE DOCUMENTA/ENVÍA, no de
  qué el parser acepta).
- **Diseño — frontend** (`RealesForm.tsx`): nuevo `horaFueraDeVentana(horaReal,
  programado)` compara contra la ventana COMPLETA (`hora_inicio`–`hora_termino`), no
  solo contra el punto de inicio como hacía la vieja `horaCambio`/`cambio_horario` —
  badge renombrado "fuera de horario", solo informativo (nunca deshabilita "Avanzar a
  2.3"), y ya NO se cuenta en el panel "Al avanzar a 2.3 se generarán" (no genera
  ninguna Incidencia). `onLayoutAplicado` ya no gatea el reflejo de la hora real en
  `cambioHorario` — la fila siempre muestra `horaReal` cuando el layout trae una
  (unificado con el punto anterior: antes solo se mostraba si "cambiaba"). Columna
  "Spots" retirada condicionalmente (`{!layoutCargado && <th>...}`) de la tabla y de las
  2 filas que dependen de un layout (aplicados/nuevos) — la captura manual
  (`!layoutCargado`) no se toca. "Horario de transmisión" gana `width: 100`.
- **Reversibilidad (pregunta explícita del usuario):** sin migración de BD — el tipo de
  incidencia del modelo se queda intacto, el cambio es 100% de código de aplicación
  (servicio + UI). Revertir es un `git revert` de `orden_estacion.py`/`RealesForm.tsx` y
  archivos relacionados, sin tocar datos ya persistidos.
- **Verificado:** backend — `test_f1_14_layout_reales_aplicar_csv.py` (2 pruebas
  reescritas, 1 renombrada: ya no auditan `cambio_horario`, `hora_real` siempre
  poblado), 27/27 verdes en el archivo, suite completa de backend verde (exit 0), `ruff`
  limpio. Frontend — `RealesForm.test.tsx` (3 pruebas nuevas/reescritas: badge "fuera de
  horario" reemplaza "cambio horario", caso dentro-de-ventana no se marca, ya no
  aparece en el panel), `OrdenEstacionForm.test.tsx` ajustada (fixture sin `hora_real`),
  suites de `ordenes` y frontend completo en verde, `tsc --noEmit`/`eslint` limpios.

### ADR-248 — Facturación: checkbox "Facturado en sistema externo" al registrar el timbrado

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario, "NEW FEATURE", con
  captura de "Registrar respuesta del timbrado"): "cuando se factura en otro sistema
  (ej. OIR)... solo será un check para identificar la factura, el resto del
  funcionamiento se queda tal cual, el monto para OIR es el que ya se asignó en nuestro
  sistema. La factura cargada seguramente tendrá un monto diferente." Pedido explícito
  de ubicación: el check en "Registrar respuesta del timbrado", y que también se pueda
  consultar en el detalle de la factura.
- **Diseño:** nuevo campo `facturado_en_sistema_externo` (bool, default `False`) en
  `FacturaCliente` — desviación aditiva fuera de la spec BD v2 (mismo criterio que
  `facturado_directo`, ADR-236: un flag operativo nuevo, no un campo de la
  especificación). Se agrega a `TimbrarIn` (opcional, default `False`) y
  `FacturaClienteRead`; `FacturaClienteService.timbrar()` lo copia al modelo junto con
  los demás campos de la respuesta del PAC — **sin tocar ningún cálculo**:
  `subtotal_factura`/`iva_factura`/`total_factura` siguen siendo 100% derivados de las
  órdenes, el checkbox no los toca ni los valida contra nada del folio/archivo cargado
  (de hecho, el sistema nunca parseó montos de esos archivos — son solo evidencia).
  Frontend: checkbox en `RegistrarTimbradoForm.tsx` (patrón `check-box`/`check-box-title`/
  `check-box-desc` ya establecido en el proyecto, p.ej. `OrdenClienteForm.tsx`/
  `ListasParaFacturarPage.tsx`) y badge nuevo (`b-purple`, junto a los demás badges del
  encabezado del detalle: estado, razón social, folio de orden) en
  `FacturasClientePage.tsx`, visible siempre que `facturado_en_sistema_externo` sea
  `true` — cumple el segundo pedido del usuario ("que también se pueda consultar en
  algún lado del detalle").
- **Migración:** `d5e6f7a8b9c0` (un solo paso, sin backfill — ninguna factura ya
  timbrada pudo haber usado este flag antes de que existiera, así que `default=False`
  es correcto para el 100% de las filas existentes desde el día 1). `add_column` con
  `server_default='0'`, igual en SQLite y SQL Server, sin rama por dialecto (mismo
  criterio que `2e0c8a75aad5`, `facturado_directo`); el `downgrade` sí necesita soltar
  el DEFAULT CONSTRAINT en SQL Server antes del `DROP COLUMN`.
- **Verificado:** backend — 2 pruebas nuevas en `test_f2_02_facturacion_escritura.py`
  (default `False` al timbrar sin marcarlo; `True` cuando se manda, sin afectar
  `total_factura`), roundtrip `upgrade`→`downgrade`→`upgrade` de la migración, suite
  completa de backend verde (exit 0), `ruff` limpio. Frontend — 4 pruebas nuevas en
  `FacturasClientePage.test.tsx` (el checkbox se manda `true`/`false` según se marque o
  no al registrar el timbrado, el badge aparece/no aparece en el detalle según el
  flag), suite completa de frontend verde, `tsc --noEmit`/`eslint` limpios.

### ADR-249 — OrdenCliente: "Motivo del cambio" de comisión también exige motivo en el ALTA

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario, con captura de
  "Nueva Orden de Servicio" con 2 % ya "sobrescritos": "modifiqué los % de comisión
  pero no sale el selector... también debe aplicar cuando es una nueva orden"). Se
  confirmó con el usuario (`AskUserQuestion`) el disparador exacto: el motivo se exige
  **solo si el % capturado diverge del % sugerido del catálogo** (mismo criterio que ya
  usa el badge "sobrescrito" del frontend) — si se deja tal cual lo sugirió el
  catálogo, la captura inicial sigue sin pedir nada.
- **Contexto:** esto es una reversa PUNTUAL de **ADR-029**, que documentaba
  explícitamente "captura inicial libre por Ventas — no es 'cambio', no requiere
  motivo; editarlos DESPUÉS sí lo es". ADR-029 se mantiene vigente para el caso en que
  el % capturado SÍ coincide con el catálogo (sigue sin pedir motivo); solo cambia
  cuando diverge.
- **Diseño — backend** (`orden_cliente.py`): nuevo campo transitorio
  `OrdenClienteCreate.motivo_cambio_comision` (nunca llega a la BD, se hace `pop()` en
  `create()` antes de `self.repo.create(payload)` — mismo patrón que
  `motivo_cambio_fecha` en `OrdenClienteUpdate`). Nuevo
  `_requiere_motivo_comision_en_alta(db, payload)`: consulta `Vendedor`/`Agencia` por
  los ids capturados y compara cada % contra su `porcentaje_comision_default`/
  `porcentaje_comision_agencia_default` (tolerancia `0.01`, igual que
  `esComisionOverride` del frontend) — si CUALQUIERA diverge y no viene motivo, 400
  `error_dominio`. El motivo (compartido entre los 3 %, como ya hacía la edición) se
  usa para LAS TRES llamadas a `audit.log_cambio_parametro` en `create()` que antes
  mandaban `motivo=None` siempre.
- **Diseño — frontend** (`OrdenClienteForm.tsx`): `algunaComisionCambio` ahora es una
  rama por modo — en EDICIÓN sigue comparando contra `defaultValues` (lo guardado,
  SIN cambios); en ALTA compara contra el catálogo (`divergeDelCatalogo`, reutiliza
  `esComisionOverride`, ya existente para el badge). El combo de motivo
  (`SearchableSelect`, ADR-246) deja de estar condicionado a `isEdit` — ahora se
  muestra siempre que `canEditComisiones` (que ya es `true` en alta, `congelado` exige
  `isEdit`), habilitado/deshabilitado por el mismo `algunaComisionCambio` unificado.
  `construir()`/`construirYValidar()` dejaron de recalcular su propio `cambioComision`
  por separado (comparaba contra `null` en alta, sin sentido) — reutilizan
  `algunaComisionCambio` directamente, y el guard de envío ya no excluye el alta
  (`if (cambioComision && !motivoComision)`, antes `if (isEdit && ...)`).
  `motivoComision` ahora también se manda en el ALTA: `crearOC(input, {
  motivoComision })` (antes el alta ignoraba `opts.motivoComision` por completo) →
  `ordenClienteCreateToApi(input, motivoComision)` → `motivo_cambio_comision` en el
  body de `POST /ordenes/clientes`.
- **Verificado:** backend — 1 prueba renombrada (`..._sin_motivo_si_coincide_con_el_catalogo`,
  ya no diverge) + 2 pruebas nuevas en `test_f1_05_ordenes_escritura.py` (rechaza sin
  motivo cuando diverge, acepta y audita con motivo cuando diverge), suite completa de
  backend verde (exit 0), `ruff` limpio. Frontend — 3 pruebas nuevas en
  `OrdenClienteForm.test.tsx` (exige motivo si diverge en alta, no exige si coincide,
  el motivo capturado se manda con el alta — incluyendo el flujo "creatable" de
  ADR-246), suite completa de `ordenes` y frontend entero en verde, `tsc --noEmit`/
  `eslint` limpios.

### ADR-250 — Bug: en edición, el combo "Motivo del cambio" de comisión quedaba inerte si el % ya venía sobrescrito de una sesión anterior

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario, con captura: "generé
  un nuevo registro en motivos de cambio desde la OS pero al editar no sale el registro
  que di de alta" — dos capturas: el registro `CambioComision_4` / "Ajuste en la
  comisión" sí existía y estaba Activo en el catálogo, pero el combo de la orden se veía
  vacío con solo el placeholder).
- **Diagnóstico:** se descartó un problema de datos/caché — se confirmó por API
  (`GET /catalogos/constantes?grupo=MotivoCambio`) que las 12 entradas, incluida la
  recién creada, estaban correctas y activas. La causa real: `disabled={!algunaComisionCambio}`
  en el combo (`OrdenClienteForm.tsx`). En EDICIÓN, `algunaComisionCambio` (ADR-180/ADR-244)
  solo es `true` si el % **cambia en esa misma sesión** respecto a `defaultValues` (lo ya
  guardado) — NO si ya diverge del catálogo desde una edición previa. Si el usuario abre
  una orden donde la comisión ya quedó sobrescrita antes y no la vuelve a tocar, el combo
  queda vacío y `disabled` — y un `<input disabled>` no abre la lista al hacer clic, por
  lo que ningún motivo del catálogo "sale", ni siquiera el recién creado.
- **Confirmado con el usuario** (`AskUserQuestion`): habilitar el combo también cuando el
  % diverge del catálogo ahora mismo (mismo criterio que ya usa ADR-249 en alta), no solo
  cuando se cambia en la sesión — sin tocar la regla de cuándo el motivo es
  **obligatorio para guardar** (esa sigue siendo "cambió en esta sesión" en edición).
- **Diseño:** nuevo `algunaComisionDivergeCatalogo` (se calcula siempre, en ambos modos,
  reutilizando `divergeDelCatalogo`/`esComisionOverride`). El combo pasa a
  `disabled={!(algunaComisionCambio || algunaComisionDivergeCatalogo)}`. En ALTA no cambia
  nada (`algunaComisionCambio` ya era exactamente esa divergencia). En EDICIÓN, el combo
  ahora se habilita si cambiaste algo en esta sesión **o** si el valor ya diverge del
  catálogo, aunque no lo hayas tocado — pero guardar sin motivo sigue sin bloquearse si
  no cambiaste nada.
- **Verificado:** frontend — se ajustó la prueba ADR-244 ("arranca deshabilitado") para
  partir de un % que SÍ coincide con el catálogo (antes partía ya divergente, lo que con
  el fix la hacía empezar habilitada) y se agregó una prueba nueva que cubre exactamente
  este bug (% ya divergente de una edición previa → combo arranca habilitado, guardar sin
  tocarlo no exige motivo). Suite de `OrdenClienteForm.test.tsx` en verde (55/55),
  `tsc --noEmit`/`eslint` limpios.

### ADR-251 — Bug: el motivo capturado nunca se recargaba al reabrir para editar (comisión y tarifa)

- **Estado:** aceptada · **Fecha:** 2026-11-10 (petición del usuario, con captura, PROBANDO
  EN VIVO justo después de ADR-250: "sigue el mismo problema... ya hasta le cambié el
  porcentaje de 12 a 10 seleccionando un motivo y cuando vuelvo a editarlo no aparece
  seleccionado el motivo"). ADR-250 corrigió un bug real (el combo quedaba `disabled`,
  inerte) pero NO era la causa de fondo de este síntoma — con el combo ya habilitado, el
  problema seguía: el motivo capturado jamás se recupera al reabrir, porque nunca viajó a
  ningún lado recuperable.
- **Diagnóstico:** `motivo_cambio_comision`/`motivo_cambio_tarifa` son, por diseño,
  campos TRANSITORIOS — existen solo en memoria del formulario durante el submit, para
  alimentar `LogCambioParametro` (`audit.log_cambio_parametro`); nunca se persisten como
  columna de la orden, y nada en `OrdenClienteRead`/`OrdenEstacionRead` los expone de
  vuelta. Por eso cada vez que se reabre para editar, el combo arranca vacío — el dato SÍ
  existe (en la bitácora), pero el formulario de edición nunca lo pide. Investigación
  confirmó que esto YA se resuelve a medias: el historial completo (`GET
  .../historial-comisiones` y `GET .../historial-tarifa`, backend sin cambios, nada que
  migrar) ya se consume en los paneles de detalle de SOLO LECTURA
  (`OrdenClienteDetailPanel.tsx`/`OrdenEstacionDetailPanel.tsx`) — pero jamás llegaba a
  `OrdenClienteForm.tsx`/`OrdenEstacionForm.tsx` (los formularios de EDICIÓN).
- **Confirmado con el usuario** (`AskUserQuestion`): el combo debe PRESELECCIONARSE con el
  motivo más reciente (editable) — no solo mostrarlo como texto informativo de solo
  lectura — y el mismo fix aplica también a "Motivo del cambio de tarifa"
  (`OrdenEstacionForm.tsx`), que tiene exactamente el mismo problema estructural.
- **Diseño:**
  - `OrdenClienteForm.tsx`: nueva prop `historialComisiones?: HistorialCambio[]`
    (viene ya filtrada por `entidad_id` desde `OrdenClienteListPage.tsx`, que la toma de
    `state.historialComisiones` — ya precargado globalmente, sin ninguna consulta nueva).
    `ultimoMotivoComision` = el `motivo_cambio` del registro más reciente (`fecha_cambio`
    desc) entre los 3 campos de comisión (`CAMPOS_SNAP`) — se usa como
    `defaultValues.motivo_cambio_comision` de `useForm` (en vez de `""`), solo en edición.
  - `OrdenEstacionForm.tsx`: a diferencia de comisión, el historial de tarifa NO estaba
    precargado en ningún lado (el panel de detalle lo pide él mismo, bajo demanda) — se
    replica el mismo patrón aquí: `useEffect` que llama
    `listarHistorialTarifaOrdenEstacionApi(oe.id)` al editar, y otro `useEffect` que
    precarga `motivoCambioTarifa` con el `motivo_cambio` más reciente para `campo ===
    "precio_spot"`. Sin cambios a `tarifaEsUltimoCampoTocado`/`requiereMotivoTarifa`
    (ADR-183b/ADR-162 siguen gobernando cuándo el combo se MUESTRA y cuándo el motivo es
    obligatorio) — el fix solo cambia CON QUÉ arranca el combo cuando sí se muestra.
  - En ambos formularios, si el usuario no vuelve a tocar el campo divergente, el motivo
    precargado viaja tal cual sin reabrir la pregunta (mismo criterio ya usado para
    "varias comisiones divergen a la vez, un solo motivo compartido cubre todas"); si lo
    cambia a un valor NUEVO sin tocar el combo, el motivo viejo se reenvía con el cambio
    nuevo — comportamiento aceptado explícitamente por el usuario al elegir "preseleccionar"
    sobre "solo mostrar de lectura".
- **Verificado:** frontend — nueva prueba en `OrdenClienteForm.test.tsx` (2 entradas de
  historial con distinta fecha, se precarga la MÁS RECIENTE, no la primera del arreglo) y
  en `OrdenEstacionForm.test.tsx` (tarifa ya divergente de una edición previa + historial
  mockeado con `listarHistorialTarifaOrdenEstacionApi` → retocar la tarifa a un valor
  nuevo muestra el combo YA precargado, en vez de vacío). Se mockeó también
  `listarHistorialTarifaOrdenEstacionApi` en el `vi.mock` de `escrituraApi` de ese archivo
  (antes pegaba a la red real desde jsdom en cualquier prueba de edición, silenciado por
  el `.catch` pero ruidoso). Suites de `OrdenClienteForm`/`OrdenEstacionForm`/
  `OrdenClienteListPage` en verde (166/166), `tsc --noEmit`/`eslint` limpios. Sin cambios
  de backend ni migraciones — los endpoints de historial ya existían.

### ADR-252 — Bug: checkbox "Facturado en sistema externo" con texto sobrante; columna "Spots" de Capturar reales no se podía quitar en captura manual

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, con captura).
- **Parte 1 — `RegistrarTimbradoForm.tsx`:** el checkbox "Facturado en sistema externo"
  traía un párrafo descriptivo debajo del título ("Marca esta opción si la factura se
  timbró en otro sistema..."). El usuario pidió quitar el párrafo y dejar solo el título.
- **Parte 2 — `RealesForm.tsx` (Capturar reales):** la columna "Spots" solo se ocultaba
  con un layout cargado (ADR-247); en captura MANUAL seguía mostrándose y, peor, el
  "Editar" de cada fila incluía un input numérico que permitía cambiar el conteo de
  spots por fila a mano. El usuario pidió angostar las columnas (sin espacio sobrante) y
  quitar del todo la columna — confirmado con `AskUserQuestion` que esto incluye perder
  la capacidad de editar spots por fila en captura manual (solo queda editable la hora).
- **Diseño:** tabla con `tableLayout: "fixed"` y `width: "auto"` (en vez de heredar el
  `width: 100%` de `.cat-table`) más un ancho explícito por columna, para que no se
  estire llenando el contenedor. Columna "Spots" y su input de edición eliminados de las
  3 ramas de renderizado de filas (manual, layout aplicado, día nuevo del layout — estas
  últimas dos ya no la tenían desde ADR-247).
- **Verificado:** `RealesForm.test.tsx` 22/22 en verde sin cambios (ninguna prueba
  dependía del input de spots en captura manual), `tsc --noEmit`/`eslint` limpios. Sin
  cambios de backend.

### ADR-253 — 2 bugs reales en "Capturar reales desde layout": balance de spots mal contado y "fuera de horario" comparado contra el renglón equivocado

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, con captura de una
  prueba real: OT-2026-11-000045A, layout `Q Buenta Michoacan` con 10 registros contra
  10 spots programados en 2 días). Reporte textual: "Esta validando mal el horario en
  algunos casos" y "No esta contando bien los spots o bien esta contando los días, que
  no es necesario porque da igual que sean mas días siempre y cuando no se salgan del
  rango."
- **Bug 1 — balance de spots (`orden_estacion.py`, `avanzar_reales`):** al crear los
  días NUEVOS de un layout, el backend validaba
  `asignados_previos (cuota ASIGNADA original de TODAS las OE hermanas, incluida ESTA) +
  spots_dias_nuevos > oc.total_spots`. Esa cuota no se actualizaba con los `overrides`
  del MISMO request — un día que el layout baja a 0 por "faltante" (ADR-157) seguía
  contando con su spots ORIGINAL en la validación, así que el balance se evaluaba dos
  veces: una vez como "ya asignado" (sin el descuento) y otra al sumar los días nuevos.
  Caso real: 10 spots asignados, el layout deja 2 días en 0 (faltante) y propone 1 día
  nuevo de 1 spot → total REAL tras el avance = 9 + 1 = 10 (justo el total de la orden,
  debía aceptarse), pero la validación vieja calculaba 10 (cuota original, sin
  descuento) + 1 = 11 > 10 y rechazaba con "Los días nuevos del layout exceden el total
  de spots de la orden." **Fix:** el balance ahora usa, para las OE HERMANAS (sin tocar
  en este request), su cuota asignada tal cual; para ESTA OE, la suma de
  `overrides.get(dia_id, programado_efectivo)` de sus días existentes — lo que de
  verdad va a quedar verificado tras este mismo avance — más los spots de los días
  nuevos.
- **Bug 2 — "fuera de horario" (`RealesForm.tsx`):** comparaba la hora real contra el
  renglón PUNTUAL que le tocó en el emparejamiento cronológico (ADR-174b, por fecha,
  1º con 1º / 2º con 2º...), no contra la ventana del día completo. Tras repartir un
  rango con varios spots (`repartirHoras`/ADR-186, `CalendarioPeriodoTransmision.tsx`),
  cada renglón programado guarda su PROPIO `hora_inicio` pero TODOS comparten el
  `hora_termino` del grupo (el fin del rango capturado) — comparar contra el renglón que
  le tocó por orden cronológico (no por slot) daba resultados arbitrarios: en el caso
  real, 2 spots con desfases de 37min/1h15 quedaban marcados "fuera de horario" y otros
  2 con desfases de 48min/51min (en la MISMA orden) no, solo porque les tocó un slot más
  tardío cuyo `hora_termino` compartido seguía cubriéndolos. **Fix:** nueva función
  `ventanaDelDia(oe, fecha)` que calcula la ventana real del DÍA completo (la hora más
  temprana a la más tardía entre TODOS los spots programados de esa fecha, usando
  `programadoEfectivo`) — `horaFueraDeVentana` ahora compara contra esa ventana, no
  contra el renglón puntual emparejado.
- **Verificado:** backend — nueva prueba
  `test_avanzar_reales_dia_nuevo_no_excede_balance_si_otros_dias_bajan_por_faltante`
  (reproduce el caso real: 2 días bajan a 0 por faltante, 1 día nuevo de 85 spots sobre
  una OC de 100 con 23 ya asignados — antes se rechazaba, ahora se acepta) en
  `test_f1_14_layout_reales_aplicar_csv.py` (29/29 en verde), suite completa de backend
  100% verde. Frontend — nueva prueba en `RealesForm.test.tsx` (2 spots del mismo día,
  horas reales emparejadas con renglones distintos, una SÍ fuera de la ventana del día y
  la otra NO aunque esté antes del `hora_inicio` de "su" renglón) — 23/23 en verde,
  `tsc --noEmit`/`eslint` limpios.

### ADR-254 — Bug: el primer folio de OrdenCliente salía en 000041, no 000001

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, tras borrar todas
  las órdenes de prueba con `borrar_transacciones.sql` tal y como lo había anticipado
  otra sesión de diagnóstico).
- **Diagnóstico:** `_siguiente_folio()` (`orden_cliente.py`) tenía un piso fijo,
  `maximo = 40`, sin ningún ADR que lo justificara — existe desde el primer commit de
  F1 (agosto), aparentemente un valor arbitrario de prueba que nunca se quitó. La
  fórmula es `MAX(folio_existente, piso) + 1`, así que con la tabla vacía (sin folios
  existentes) siempre ganaba el piso: `40 + 1 = 41`. No es dato de BD — ningún script de
  limpieza puede corregirlo porque es una constante del código del backend.
- **Fix:** piso cambiado a `0`. Con la tabla vacía, el primer folio ahora es
  `OS-{año}-{mes}-000001`.
- **Verificado:** `test_crear_oc_calcula_totales_y_folio` actualizada (esperaba
  `000041`, ahora `000001`); `test_siguiente_folio_sigue_contando_los_folios_en_formato_viejo`
  sin cambios (no dependía del piso). Suite de `test_f1_05_ordenes_escritura.py` en
  verde. Sin migración — el piso no es dato persistido.

### ADR-255 — CI del backend: reactivar el bloqueo de Pytest y Ruff, limpiar deuda de lint

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario: dudas sobre 3
  "errors" en las annotations de un run de GitHub Actions — `Deploy Backend (DEV)`,
  job "Pruebas y linters" — que salía en verde a pesar de ellos).
- **Diagnóstico:** los 3 "errors" NO eran nuevos ni causados por el merge — los 3 pasos
  del job (`Ruff`, `Mypy`, `Pytest`) ya llevaban `continue-on-error: true` desde hace
  tiempo, marcados en el propio `backend.yml` como deuda TEMPORAL ("a limpiar con el
  dev", "A REVERTIR PRONTO"). GitHub genera una annotation de error por cada paso que
  truena con `exit code 1`, aunque `continue-on-error` evite que bloquee el job o el
  deploy — de ahí la aparente contradicción (job "Success" con "errors" listados).
  Verificado en local: Ruff tenía 17 errores (2 introducidos en el mismo día por el
  fix de ADR-253 — línea larga —, 15 deuda preexistente de F1: 5 archivos de test con
  la clave `"producto_tarifa"` duplicada por copy-paste, líneas largas en
  `orden_estacion_pdf.py`/`documentos.py`, un import sin ordenar y uno sin usar en
  `test_ordenes_adjuntos.py`); Pytest pasaba 100% (el comentario de "10 pruebas de F2
  fallan" ya no era cierto — alguien las arregló y nunca se actualizó el workflow);
  Mypy (no estaba instalado en el venv local, se instaló para verificar) encontró 335
  errores reales en 28 archivos, casi todos el mismo patrón trivial en tests:
  `db.get(...)`/`db.scalar(select(...))` devuelve `Modelo | None` y el test accede a un
  atributo sin verificar antes que no sea `None` (en el test ya se sabe que existe —
  no es un bug, es ruido de modo estricto) — limpiarlos todos es una tarea aparte, fuera
  de alcance de esta sesión.
- **Decisión (confirmada con el usuario):** limpiar los 17 errores de Ruff y reactivar
  su bloqueo; reactivar el bloqueo de Pytest (ya pasa 100%); dejar Mypy en
  `continue-on-error` hasta una limpieza dedicada de los 335 avisos.
- **Verificado:** `ruff check .` limpio (0 errores), suite completa de `pytest` 100%
  verde, `backend.yml` sin `continue-on-error` en los pasos de Ruff y Pytest (Mypy lo
  conserva, con el comentario actualizado apuntando a este ADR).

### ADR-256 — Cobranza: checkbox "Pagado en sistema externo" al registrar un pago del cliente

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, "NEW FEATURE", con
  captura de "Registrar pago del cliente" y "Pago de Múltiples Facturas"): "es igual que
  el de facturado en sistema externo, es solo una bandera que se carga en el pago, por
  ahora no tiene ningún efecto." Pedido explícito: tanto para el pago individual como
  para el pago múltiple.
- **Diseño:** nuevo campo `pagado_en_sistema_externo` (bool, default `False`) en
  `PagoCliente` — desviación aditiva fuera de la spec BD v2 (mismo criterio que
  `facturado_en_sistema_externo`, ADR-248: un flag operativo nuevo, no un campo de la
  especificación). Una sola tabla `PagoCliente` cubre AMBOS flujos (el pago múltiple
  comparte `pago_multiple_id` entre sus filas), así que un solo campo nuevo basta:
  - `PagoClienteCreate` (pago individual, también usado por `crear_sin_asignar`):
    campo opcional, default `False` — `PagoClienteService.crear()`/`crear_sin_asignar()`
    lo persisten vía `**data.model_dump()`, sin cambios en esos métodos.
  - `PagoMultipleCreate`: mismo campo opcional — `crear_multiple()` ya arma
    `comunes = data.model_dump(exclude={...})` y lo pasa con `**comunes` a CADA
    `PagoCliente` del lote (incluido el huérfano por sobrante, ADR-230), así que ambos
    heredan el flag sin código nuevo.
  - `PagoClienteService.asignar()` (split de un huérfano, ADR-231): el único lugar que
    arma un `PagoCliente` listando campos a mano en vez de `**comunes` — se agrega
    `pagado_en_sistema_externo=pago.pagado_en_sistema_externo` explícitamente para que
    el split no pierda el flag.
  - Frontend: checkbox en `RegistrarPagoForm.tsx` (pago individual) y
    `PagoMultipleForm.tsx` (pago múltiple), mismo patrón `check-box`/`check-box-title`
    ya establecido (ADR-248, sin descripción — ver nota de ese mismo día sobre quitarle
    el párrafo al de facturación). Sin badge en ningún detalle — a diferencia de
    ADR-248, el usuario no pidió verlo en otro lado, solo que se capture.
- **Migración:** `7b931c7fdb4e` (un solo paso, sin backfill — mismo criterio que
  `d5e6f7a8b9c0`/ADR-248: ningún pago existente se registró nunca "en sistema externo"
  bajo este concepto). `add_column` con `server_default='0'`, sin rama por dialecto; el
  `downgrade` suelta el DEFAULT CONSTRAINT en SQL Server antes del `DROP COLUMN`.
- **Verificado:** backend — 2 pruebas nuevas en `test_f3_02_cobranza_escritura.py`
  (`test_pago_individual_acepta_pagado_en_sistema_externo`:
  `True` cuando se marca, `False` por default si no; `test_pago_multiple_acepta_
  pagado_en_sistema_externo`: el flag viaja a los `PagoCliente` creados por el lote),
  roundtrip `upgrade`→`downgrade`→`upgrade` de la migración, suite completa de backend
  verde (exit 0), `ruff` limpio. Frontend — 2 pruebas nuevas en
  `RegistrarPagoForm.test.tsx` y 1 en `PagoMultipleForm.test.tsx` (el checkbox se manda
  `true`/`false` según se marque o no), ajuste de tipos en `PagosClientePage.test.tsx`
  (fixture `PagoClienteConCobranza` sin el campo nuevo, `tsc` lo marcó), suite completa
  de frontend de cobranza verde (63/63), `tsc --noEmit`/`eslint` limpios.

### ADR-257 — Bug: "Material a Transmitir" rechazaba archivos MP3 reales (firma incompleta)

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, con captura, al
  subir "0C 20260605 160845 XHFAJ FM 91.3 MHZ.mp3" en "Nueva Orden de Transmisión" →
  "Material a Transmitir"): "El contenido del archivo no corresponde a la extensión
  declarada." sobre un `.mp3` genuino.
- **Diagnóstico:** `_MAGIC_POR_EXTENSION["mp3"]` (`documentos.py`) solo reconocía 3
  firmas (`ID3`, `\xff\xfb`, `\xff\xf3`, `\xff\xf2`) de las **18 combinaciones válidas**
  del "frame sync" de MPEG audio: los primeros 11 bits en 1 (byte 0 = `0xFF`, los 3 bits
  altos del byte 1 también en 1), + 2 bits de versión MPEG (1/2/2.5 — "01" es
  reservado/no existe) + 2 de layer (I/II/III — "00" es reservado/no existe) + 1 de
  protección CRC. El archivo real reportado es MPEG1 **Layer II** (`0xFF 0xFC`, sin tag
  ID3) — formato común en sistemas de monitoreo/grabación al aire de radiodifusoras —,
  que nunca estuvo en la lista original (pensada solo para Layer III, el formato típico
  de música comprimida, no de monitoreo de transmisión).
- **Fix:** se completan las 18 combinaciones válidas (ver tabla en el comentario de
  `documentos.py`); se siguen rechazando, a propósito, los bytes con versión o layer
  "reservado" — ningún encoder real los produce, así que no se pierde ninguna defensa
  real. No se tocó `leer_adjunto()` ni la lista blanca de extensiones
  (`EXTENSIONES_AUDIO_ORDENES`), solo el conjunto de firmas válidas para `mp3`.
- **Verificado:** 2 pruebas nuevas en `test_f1_07_material_a_transmitir.py` —
  parametrizada con las 18 combinaciones válidas (todas se aceptan) y otra con 10
  combinaciones reservadas (todas se siguen rechazando) — suite completa de backend
  verde (exit 0), `ruff` limpio. Sin cambios de frontend ni de esquema.

### ADR-258 — CI del backend seguía fallando tras ADR-255: `pypdf` nunca estuvo declarado

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, con captura: el
  PR #57 desplegó con el job "Pruebas y linters" en rojo y "Build, push y deploy a DEV"
  SALTADO por completo — justo el comportamiento esperado de ADR-255, que acababa de
  quitarle `continue-on-error` a Ruff y Pytest).
- **Diagnóstico:** el venv local (`backend/.venv`) usado para verificar ADR-255 estaba
  **desincronizado de `uv.lock`** — tenía paquetes instalados con `pip install` directo
  en vez de `uv sync` (entre ellos `pypdf`, usado por `test_f1_06_ordenes_pdf.py` para
  leer de vuelta el texto de los PDFs generados y verificar su contenido), además de
  versiones más nuevas de `ruff`/`starlette`/`uvicorn`/`sqlalchemy` que las fijadas en el
  lockfile. Esto hizo que la verificación de ADR-255 ("suite completa de backend 100%
  verde") fuera un FALSO POSITIVO: pasaba en ese venv contaminado, pero `pypdf` JAMÁS
  estuvo en `pyproject.toml` ni en `uv.lock` — un `uv sync` limpio (exactamente lo que
  hace el job de CI) nunca lo instala, así que esas 18 pruebas siempre tronaron ahí con
  `ModuleNotFoundError: No module named 'pypdf'`. Antes de ADR-255 esto quedaba oculto
  por el `continue-on-error` de Pytest; al quitarlo, la falla —que ya existía— se volvió
  bloqueante por primera vez.
- **Fix:** se agrega `pypdf>=5.0` al grupo `dev` de `pyproject.toml` (es dependencia de
  PRUEBA, nunca se usa en código de producción — `reportlab` sigue siendo el único que
  genera PDFs) y se corre `uv sync` para refrescar `uv.lock` (de paso corrige un drift
  aparte: `email-validator`/`dnspython`, dependencias YA declaradas en `pyproject.toml`
  desde ADR-105, que tampoco estaban en el lockfile commiteado).
- **Lección de proceso:** verificar "suite verde" contra un venv que no se sabe si está
  sincronizado con el lockfile no prueba nada sobre lo que CI realmente va a correr. A
  partir de ahora, antes de tocar los `continue-on-error` de `backend.yml`, correr
  `uv sync` primero (reinstala exactamente lo que fija `uv.lock`, igual que el job de
  CI) y verificar DESPUÉS de eso.
- **Verificado:** `uv sync` limpio (venv reconstruido desde `uv.lock`), suite completa de
  `pytest` 100% verde (incluidas las 18 de `test_f1_06_ordenes_pdf.py`), `ruff check .`
  limpio, ambos con las versiones EXACTAS que fija el lockfile (no las que había en el
  venv contaminado).

### ADR-259 — Bug real: "Abrir correo"/PDF de Servicio y Reales tronaban con 500 si `duracion_spot` era `None`

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, con captura: al dar
  clic en "Abrir correo" e "Imprimir" de los PDFs de Servicio y Reales de una orden REAL
  — OT-2026-11-000049A — la consola mostraba `Failed to load resource: ... 500` contra
  `.../pdf/servicio` y `.../pdf/reales`; "Horarios programados" no fallaba).
- **Diagnóstico:** `duracion_spot` es OPCIONAL desde ADR-168 (se puede omitir por
  completo, p.ej. para un producto tipo "Mención"). `generar_pdf_servicio` (línea 570,
  `_campo_der("Duración", oe.duracion_spot)`) y `generar_pdf_reales` (línea 808,
  `_campo_negrita("DURACION", oe.duracion_spot)`) lo pasaban SIN envolver en `or "—"`
  como `valor` de un `Paragraph` — reportlab exige que `text` sea una cadena, y truena
  con `AttributeError: 'NoneType' object has no attribute 'split'` si recibe `None`
  (ningún `except` genérico lo atrapa, así que sube como 500 crudo). `generar_pdf_
  programados` NO tronaba con el mismo dato porque interpola `oe.duracion_spot` dentro
  de un f-string (línea 712) — `None` se convierte al texto literal `"None"`, un bug de
  despliegue silencioso (no un crash) que explica por qué solo 2 de los 3 PDFs fallaban
  para la misma orden. **No reproducible con las fixtures de prueba existentes**
  (siempre capturan `duracion_spot="30s"`) — se reprodujo primero contra una orden local
  con el dato puesto a `NULL` a propósito, confirmando el traceback exacto antes de
  tocar el código.
- **Fix:** `oe.duracion_spot or "—"` en los 2 lugares de servicio/reales (mismo criterio
  ya usado para `producto_tarifa`/`oc.producto` en ambos archivos); `oe.duracion_spot or
  '—'` también en el f-string de programados, para que muestre "—" en vez de "None".
- **Verificado:** 3 pruebas nuevas en `test_f1_06_ordenes_pdf.py` — servicio y reales con
  `duracion_spot=None` generan el PDF sin tronar (antes false-negative: las fixtures
  existentes nunca probaron este valor); programados con `duracion_spot=None` ya no
  muestra el texto "None". Suite completa de backend verde (exit 0), `ruff` limpio. Sin
  cambios de frontend ni de esquema — el campo ya era nullable desde ADR-168.

### ADR-260 — Bug: un 422 de validación solo mostraba "Datos de entrada inválidos", sin decir qué campo

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, con captura: al dar
  "Guardar" en "Nueva Orden de Servicio" en la demo, con "% comisión agencia" capturado
  pero "Motivo del cambio" vacío, solo apareció "Datos de entrada inválidos" — sin forma
  de saber qué corregir).
- **Diagnóstico:** `core/errors.py` ya manda el detalle REAL de un 422 de Pydantic en
  `detalles` (lista de `{loc, msg, type}` por cada campo rechazado) — pero `mensaje`
  siempre es el texto genérico fijo "Datos de entrada inválidos", y el frontend
  (`ApiRequestError`, `apiClient.ts`) solo exponía `detalles` como dato crudo sin
  formatear; todas las pantallas que muestran `error.message` (el patrón más común en el
  código, p.ej. `OrdenClienteListPage.tsx`) se quedaban con el texto genérico, sin el
  campo ni la razón. Nota: la captura concreta de este reporte (comisión + motivo vacío)
  no es, en sí, la causa de un 422 — `motivo_cambio_comision` es opcional a nivel de
  Pydantic (`str | None`); el verdadero campo rechazado era otro, no visible en la
  captura — exactamente el problema que describe este ADR: sin el detalle, no hay forma
  de saberlo sin instrumentar.
- **Fix:** `ApiRequestError` arma su `message` final en el propio constructor —si
  `codigo === "validacion"` y `detalles` es la lista de Pydantic, concatena
  `"campo: razón"` por cada entrada (quitando el primer elemento de `loc`, que es
  siempre `"body"`/`"query"`/`"path"`, no útil para el usuario) al `mensaje` genérico.
  Centralizado en una sola clase ya compartida por TODO el frontend — ningún formulario
  necesitó tocarse para beneficiarse. `detalles` crudo se sigue exponiendo igual, para
  quien ya lo use con un criterio propio (p.ej. `AgenciaCatalogPage.tsx` con
  `dependencias_activas`).
- **Verificado:** 3 pruebas nuevas en `apiClient.test.ts` (el mensaje se enriquece con
  campo+razón; un error sin `detalles` o de otro código conserva su mensaje tal cual;
  `detalles` crudo se sigue exponiendo). Suite completa de frontend sin nuevas fallas
  (516/528, los mismos 12 fallos preexistentes de auth/sesión quedan fuera de alcance —
  ver nota pendiente), `tsc --noEmit`/`eslint` limpios.

### ADR-261 — Bug real: `fecha_inicio_campania` = HOY se rechazaba como "fecha pasada" entre las 18:00 y medianoche (hora de México)

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, con el cuerpo
  completo de la respuesta 422 obtenido gracias a ADR-260: `mensaje: "Value error,
  fecha_inicio_campania no puede ser una fecha pasada."`, con
  `fecha_inicio_campania: "2026-11-11"` y el header `Date` de la respuesta en
  `Thu, 12 Nov 2026 00:43:07 GMT`).
- **Diagnóstico:** `OrdenClienteCreate._valida_fechas`/`OrdenClienteUpdate` comparaban
  contra `date.today()` — que usa la zona horaria del PROCESO, no la del negocio. En el
  contenedor (UTC), a las 18:43 hora de Ciudad de México (UTC-6) ya son las 00:43 UTC
  del día SIGUIENTE: `date.today()` del servidor devolvía "12-nov" mientras el usuario,
  en México, seguía legítimamente en "11-nov". Cualquier captura entre las 18:00 y las
  23:59 hora de CDMX con `fecha_inicio_campania` = HOY quedaba rechazada como "pasada" —
  una ventana de 6 horas todas las noches, exactamente el horario típico de oficina
  tarde/noche en México.
- **Fix:** nuevo helper `_hoy_mexico()` en `orden_cliente.py` —
  `datetime.now(ZoneInfo("America/Mexico_City")).date()` — en vez de `date.today()`, en
  los 3 lugares del archivo que lo usaban para decidir "hoy" sobre fechas de negocio:
  la validación de alta, la de edición (`f_ini < date.today()`) y `fecha_cierre` al
  cerrar una orden (mismo problema de fondo: quedaría fechada "mañana" si se cierra de
  noche). Nueva dependencia **`tzdata`** (grupo principal, no solo dev): Windows y
  algunas imágenes Linux "slim"/Alpine no traen la base de datos IANA de zonas horarias
  de fábrica — sin este paquete, `ZoneInfo("America/Mexico_City")` truena con
  `ZoneInfoNotFoundError` en esos entornos (confirmado: rompía la colección de pruebas
  en este Windows de desarrollo hasta agregarlo).
- **Alcance:** quedan otros `date.today()` en `orden_estacion.py`/`cobranza_factura.py`/
  `facturacion/factura_cliente.py`/`requisicion.py` con el MISMO riesgo de fondo — no se
  tocaron aquí (son defaults de valor o lógica de "vencida"/display, no gates que
  RECHACEN la entrada del usuario con un error como este; menor severidad, pero el mismo
  patrón). Pendiente evaluar si conviene centralizar `_hoy_mexico()` en `app/core/` y
  aplicarlo también ahí.
- **Verificado:** nueva prueba en `test_f1_05_ordenes_escritura.py`
  (`test_crear_oc_fecha_inicio_hoy_no_se_rechaza_si_el_servidor_ya_marca_manana_en_utc`)
  — mockea `datetime.now()` al instante EXACTO del reporte (00:43 UTC del 12-nov) y
  confirma que `fecha_inicio_campania = 2026-11-11` ya NO se rechaza (antes sí, con
  `date.today()`), más un control de que una fecha genuinamente pasada EN MÉXICO sigue
  rechazándose. Suite completa de backend verde (exit 0), `ruff` limpio.

### ADR-262 — El deploy llevaba 2 PRs sin aplicarse de verdad: Pytest tronaba en CI (no en local) por finales de línea + versión de Python sin fijar

- **Estado:** aceptada · **Fecha:** 2026-11-11 (el usuario fusionó el PR de ADR-258 a
  ADR-261 a `main`, esperó, y la demo seguía mostrando los bugs YA corregidos — pidió el
  log del job "Pruebas y linters" de GitHub Actions).
- **Diagnóstico — 2 problemas distintos, ambos preexistentes, ambos expuestos por
  ADR-255** (que le quitó el `continue-on-error` a Pytest; antes de eso, un Pytest en
  rojo JAMÁS bloqueaba el deploy, así que esto llevaba quién sabe cuánto tiempo roto sin
  que nadie lo notara):
  1. **`test_crear_oc_rechaza_fecha_inicio_pasada`/`test_editar_oc_rechaza_cambiar_
     fecha_inicio_a_pasada` (regresión mía, de ADR-261):** usaban `date.today() -
     timedelta(days=1)` para construir "una fecha claramente pasada" — pero `date.today()`
     ahí es la hora del RUNNER (UTC en CI), y la validación ahora compara contra
     `_hoy_mexico()`. Con solo 1 día de margen, si el runner corre entre las 00:00 y las
     05:59 UTC, "ayer en UTC" y "hoy en México" son LA MISMA fecha — la prueba fallaba con
     "DID NOT RAISE ValidationError" (visto en el log real de CI). Fix: 2 días de margen
     en ambas, inequívoco sin importar el huso del runner.
  2. **`test_f2_03_timbrado_pac_v40.py` (bug preexistente, nada que ver con esta sesión)
     — el archivo de referencia real del timbrador
     (`docs/referencias/ejemplo_archivo_plano_FACTURA_33_NPG_D_28_11757_V40 (2).txt`)
     está guardado en git con finales de línea LF puro, pero las pruebas lo parsean
     dividiendo por `\r\n` (CRLF, el final de línea real del formato). En Windows, con
     `core.autocrlf=true` (la configuración normal), git CONVIERTE el archivo a CRLF al
     hacer checkout — por eso nunca falló en ninguna máquina de desarrollo. Un runner de
     GitHub Actions (Linux) no hace esa conversión: el archivo se queda con LF puro, el
     `.split("\r\n")` nunca encuentra un separador real, y
     `lineas.index("================ Detalle")` truena con `ValueError: x not in
     list` — confirmado reproduciendo el checkout de Linux a mano (decodificar el blob
     commiteado tal cual, sin la conversión de Windows). Fix: nuevo `.gitattributes` en
     la raíz — `docs/referencias/*.txt text eol=crlf` — fuerza CRLF al hacer checkout en
     CUALQUIER máquina, sin depender del `core.autocrlf` de quien clona. No se tocó el
     archivo de referencia ni el test: el blob guardado sigue en LF (normal para git),
     solo cambia cómo se materializa al hacer checkout.
  - **Además:** el job de CI corrió bajo **Python 3.14** (el log del error lo mostraba:
    `.venv/lib/python3.14/site-packages/...`) — `pyproject.toml` solo fija
    `requires-python = ">=3.12"` (sin tope) y no había ningún `.python-version`, así que
    `uv` resolvía lo que encontrara disponible en el runner, una versión DISTINTA a la
    que de verdad corre en producción (`Dockerfile`: `python:3.12-slim`). Ni se sabe si
    los 2 fallos de timbrado son en parte por la diferencia de versión (además de los
    finales de línea) — pero lo correcto, pase lo que pase con esos 2, es probar
    SIEMPRE contra la misma versión que se despliega. Fix: nuevo
    `backend/.python-version` = `3.12`.
- **Verificado:** suite completa de backend 100% verde en local (con el venv
  reconstruido desde `uv.lock`, Python 3.12 fijado), `ruff` limpio. La reproducción
  manual del checkout Linux (decodificar el blob del repo tal cual, SIN la conversión de
  Windows, y aplicar el `.split("\r\n")` de la prueba) confirma el bug (`1 línea,
  marcador no encontrado`) y confirma el fix (`226 líneas, marcador encontrado` tras
  normalizar a CRLF) — sin necesitar una máquina Linux para probarlo. Pendiente: el
  próximo run de CI (en GitHub Actions, Linux real) es la confirmación definitiva.

### ADR-263 — El mismo vendedor se podía elegir como principal Y secundario en la OS

- **Estado:** aceptada · **Fecha:** 2026-11-11 (petición del usuario, con captura de
  pantalla: eligió "Carmen Aristegui" tanto en "Vendedor principal" como en "Vendedor
  secundario" sin que nada lo impidiera).
- **Diagnóstico:** los dos `<select>` de `OrdenClienteForm.tsx` (sección "Equipo
  comercial y comisiones") listaban el catálogo completo de vendedores activos sin
  excluir al ya elegido en el otro campo — ni el frontend ni el backend validaban que
  fueran distintos.
- **Fix — frontend:** cada select ahora filtra, además de `esActivo`, al vendedor
  seleccionado en el OTRO campo (`vendedores.filter((v) => v.id !== vsId)` en
  "Vendedor principal" y `v.id !== vpId` en "Vendedor secundario") — ya no aparece en
  la lista, así que no se puede repetir desde la UI.
- **Fix — backend (cierra el hueco de API directa):** nuevo
  `OrdenClienteService._validar_vendedores_distintos()`, llamado desde `_pre_create`
  (con el payload completo) y desde `_pre_update` (mezclando payload con los valores ya
  guardados en `obj`, mismo patrón que la validación de fechas de ADR-180/261) — si
  `vendedor_secundario_id == vendedor_principal_id` (y el secundario no es `None`),
  `DomainError`.
- **Verificado:** `test_crear_oc_rechaza_mismo_vendedor_principal_y_secundario` y
  `test_editar_oc_rechaza_mismo_vendedor_principal_y_secundario` (backend);
  `describe("Fix: no se puede repetir el mismo vendedor como principal y secundario")`
  (frontend, 2 pruebas) — suite completa de backend y frontend 100% verde, `ruff` y
  `tsc --noEmit` limpios.

### ADR-264 — Facturas recibidas (afiliado/agencia/vendedor): combo de órdenes y candado de "cobrada" antes de autorizar

- **Estado:** aceptada · **Fecha:** 2026-11-12 (petición del usuario, con 6 capturas:
  pantallas de "Facturas recibidas" — De afiliados/De agencias/De vendedores — y del
  flujo Recibida → En revisión → Autorizada).
- **Pedido textual, 4 partes:**
  1. En el combo de selección de órdenes, que aparezcan las que le corresponden al
     afiliado/agencia/vendedor elegido y que estén "de cerradas en adelante" (cerrada,
     facturada o cobrada), no solo `orden_cerrada`.
  2. Que una orden ya relacionada a OTRA factura no se vuelva a sugerir ("si no se
     repetirían los pagos") — el usuario creía que esta validación ya existía.
  3. **Lo más importante:** que "Autorizar" (paso 2→3, Dirección/Admin) se BLOQUEE si la
     orden de servicio todavía no está pagada por el cliente — "si no, les va a dejar
     autorizar [el pago] y luego no sale". Explícito: "Pasar a revisión" SÍ debe seguir
     libre (para que CxP capture sin bloquearse), el candado es solo en autorizar.
     Aplica igual a los 3 tipos.
  4. El texto de ayuda bajo el combo ("Opcional: solo lista las órdenes internas de
     este Afiliado...") ya no describe bien el comportamiento — ajustarlo.
- **Diagnóstico (investigado antes de tocar código, con un subagente de exploración):**
  - **Punto 1:** `FacturaAfiliadoService.ordenes_facturables()` filtra por
    `OrdenEstacion.estatus == 'cerrada'` — correcto y SIN cambios: `OrdenEstacion` no
    tiene un sub-estado posterior a `cerrada` (`FROZEN_STATES_OE` no incluye nada más
    allá); es la `OrdenCliente` PADRE la que sigue avanzando a `facturada`/`cobrada`
    mientras la OE se queda `cerrada` para siempre (confirmado leyendo
    `marcar_facturada()`/`marcar_cobrada()` en `orden_cliente.py`: ninguno de los dos
    toca `OrdenEstacion.estatus`). `FacturaAgenciaService`/`FacturaVendedorService.
    ordenes_facturables()` sí filtraban por `OrdenCliente.estatus_orden ==
    'orden_cerrada'` exacto — ahí SÍ hacía falta ampliar a `FROZEN_STATES_OC`
    (`{orden_cerrada, facturada, cobrada}`).
  - **Punto 2:** el usuario tenía razón A MEDIAS. `FacturaAfiliadoService.
    ordenes_facturables()` YA excluía del combo las OE con una `FacturaAfiliadoOrden`
    en OTRA factura — decisión tomada antes, en **ADR-217 Parte 2** ("en el combo no
    deberían aparecer las órdenes que ya tengan una factura registrada"), que
    deliberadamente dejó INTACTA la validación dura (`_validar_ordenes_estacion`):
    sigue aceptando un alta que mande explícito el id de una OE ya facturada —
    "parcialidades" sigue siendo posible si se fuerza, solo dejó de sugerirse. Pero
    `FacturaAgenciaService`/`FacturaVendedorService` NUNCA habían recibido ese mismo
    giro: sus módulos documentaban explícitamente lo contrario ("el orden puede seguir
    apareciendo en varias facturas... no cambia esa regla de ADR-079/ADR-239", "el
    backend no las excluye del combo") — confirmado leyendo el código, no asumido.
  - **Punto 3:** no existía ningún candado de este tipo en ningún lado — ni en
    `autorizar()` ni en `transicionar()` de los 3 servicios, ni usando los campos
    `OrdenCliente.estatus_pago_afiliado`/`estatus_pago_agencia` (que existen en el
    modelo pero están vestigiales: se escriben una sola vez, en `pendiente`, al crear
    la OC, y nunca se vuelven a leer ni escribir en todo el backend — confirmado con
    grep de todo el repo). La señal correcta y ya confiable para "el cliente pagó esta
    orden" es `OrdenCliente.estatus_orden == 'cobrada'` (la marca `marcar_cobrada()` de
    F1/F3, terminal, sin reversa) — no esos campos vestigiales ni ningún campo nuevo.
- **Fix:**
  1. `ordenes_facturables()` de agencia/vendedor: `OrdenCliente.estatus_orden ==
     EstatusOrden.ORDEN_CERRADA.value` → `.in_(FROZEN_STATES_OC)`. Afiliado sin cambios
     (ya correcto, ver diagnóstico).
  2. `ordenes_facturables()` de agencia/vendedor gana `excluir_de_factura_id` (mismo
     parámetro y mismo patrón que afiliado, ADR-217) y excluye del combo las órdenes con
     una `FacturaAgenciaOrden`/`FacturaVendedorOrden` en OTRA factura. La validación
     DURA (`_validar_ordenes`) NO se tocó en ninguno de los 3: sigue aceptando un alta
     que mande explícito el id de una orden ya facturada (igual que afiliado desde
     ADR-217) — confirmado que esto no rompe
     `test_la_misma_orden_puede_estar_en_facturas_de_agencia/vendedor_distintas`
     (siguen en verde, sin tocarlos).
  3. Nuevo `_validar_cobradas_antes_de_autorizar()`/`_validar_cobradas_antes_de_
     autorizar()` en los 3 servicios (`factura_afiliado.py`, `factura_agencia.py`,
     `factura_vendedor.py`), llamado al PRINCIPIO de `autorizar()` (después del check de
     área Dirección/Admin, antes de `transicionar()`): junta, por la factura, el folio y
     `estatus_orden` de cada `OrdenCliente` involucrada (en afiliado, vía el JOIN
     `OrdenEstacion.orden_id`; en agencia/vendedor, directo por `orden_id` de la
     puente) — si alguna no está `cobrada`, `DomainError` listando los folios
     pendientes ("No se puede autorizar el pago: la(s) orden(es) de servicio ... todavía
     no ha(n) sido cobrada(s) al cliente."). Una factura SIN órdenes asignadas pasa
     libre (nada que validar) — necesario para no romper
     `test_direccion_y_admin_si_autorizan`, que autoriza una factura de afiliado vacía.
     "Pasar a revisión" (`transicionar()` normal) NO lleva este candado — sigue libre,
     tal como pidió el usuario.
  4. Los 3 textos de ayuda bajo el combo se reescriben para describir de verdad el
     comportamiento (estados incluidos + exclusión de ya facturadas), en vez del texto
     genérico/desactualizado. Texto final, tras el ajuste del mismo día (petición del
     usuario, con captura: "ya no solo puede seleccionar órdenes cerradas", viendo que
     el de afiliado se había quedado diciendo solo "cerradas" mientras agencia/vendedor
     ya decían "cerradas, facturadas o cobradas") — **los 3 quedan con el mismo rango de
     estados en el texto**, aunque el filtro real de afiliado siga siendo
     `OrdenEstacion.estatus == 'cerrada'` (sin cambio de comportamiento: una OE nunca
     tiene un sub-estado posterior — ver diagnóstico del Punto 1 — así que "cerrada,
     facturada o cobrada" describe el mismo conjunto de órdenes, en términos del estado
     de la OC padre, que el usuario sí reconoce). Afiliado: "Opcional: solo lista las
     órdenes internas de este afiliado ya **cerradas, facturadas o cobradas**, y que no
     estén asignadas a otra factura de afiliado. Puedes elegir varias — la factura
     queda asignada a cada una al guardar." (agencia/vendedor, mismo texto adaptado).
  5. Frontend: `FacturaAgenciaForm`/`FacturaVendedorForm` ganan la prop
     `facturaAgenciaIdActual`/`facturaVendedorIdActual` (mismo patrón que
     `facturaAfiliadoIdActual` desde ADR-217/228) para mandar `excluir_de_factura_id` al
     editar — sin esto, al editar una factura ya guardada sus propias órdenes
     desaparecerían del combo.
- **Decisión de alcance (para no sobre-corregir):** NO se tocó la validación DURA de
  ninguno de los 3 servicios (acepta explícito un id ya usado en otra factura) ni se
  agregó un check de estado en `_validar_ordenes` de agencia/vendedor (que hoy no valida
  NINGÚN estado de la OC en el alta directa, a diferencia de afiliado) — el pedido del
  usuario fue específicamente sobre el combo de selección y sobre autorizar, no sobre
  cerrar por completo la vía de API directa; se documenta aquí como hueco conocido, no
  como algo resuelto.
- **Verificado:** suite completa de backend (pytest + ruff) y frontend (vitest + tsc)
  100% verde. Pruebas nuevas: `test_ordenes_facturables_agencia/vendedor_incluye_
  facturadas_y_cobradas`, `test_ordenes_facturables_agencia/vendedor_excluye_las_ya_
  facturadas_en_otra_factura`, `test_ordenes_facturables_agencia/vendedor_excluir_de_
  factura_id_no_oculta_sus_propias`, `test_autorizar_factura_afiliado/agencia/vendedor_
  bloquea_si_la_orden_no_esta_cobrada` (backend); `ADR-264: en edición, manda el id de
  la propia factura...` (frontend, agencia y vendedor). Tests preexistentes adaptados
  (no rotos sin razón): `test_editar_factura_agencia/vendedor_autorizada_no_permite_
  reasignar` ahora marcan la orden `cobrada` antes de autorizar, para seguir probando lo
  que probaban (que ya autorizada no se reedita) sin toparse con el candado nuevo.

### ADR-265 — "Capturar reales": la tabla dejaba un hueco en blanco a la derecha en vez de ocupar todo el ancho

- **Estado:** aceptada · **Fecha:** 2026-11-12 (petición del usuario, con captura: la
  tabla de días/horarios quedaba angosta, pegada a la izquierda, con mucho espacio en
  blanco a la derecha dentro de su columna del layout).
- **Diagnóstico:** `RealesForm.tsx` (ADR-252) le puso `tableLayout: "fixed"` a la tabla
  para angostar columnas, pero la dejó con `width: "auto"` y anchos de columna en `px`
  fijos (90+100+100+150+140 = 580px). Con `table-layout: fixed`, una tabla sin `width`
  explícito no se estira a su contenedor: toma exactamente la suma de sus columnas y
  listo — el resto de la celda `1fr` del grid (`gridTemplateColumns: "1fr 300px"`) se
  queda vacío.
- **Fix:** `width: "100%"` en la tabla, y los 5 anchos de columna pasan de `px` fijos a
  `%` (15/17/17/26/25, mismas proporciones relativas que antes) — con `table-layout:
  fixed`, las columnas ahora se reparten el 100% del ancho disponible en vez de un
  tamaño absoluto fijo.
- **Verificado:** `RealesForm.test.tsx` (23 pruebas, ninguna dependía de anchos
  absolutos) sigue en verde; `tsc --noEmit` limpio.

### ADR-266 — "Material a Transmitir": deja de ser lista blanca de audio, acepta cualquier formato salvo ejecutables/scripts

- **Estado:** aceptada · **Fecha:** 2026-11-12 (petición del usuario: "en Órdenes de
  Transmisión, cuando carga el material de transmisión quita la restricción para que
  permita subir cualquier tipo de archivo sin importar la extensión").
- **Diagnóstico:** "Material a Transmitir" (ADR-103) validaba contra la lista BLANCA
  `EXTENSIONES_AUDIO_ORDENES` (mp3/wav/ogg) en sus 2 rutas de subida — el endpoint
  "real" sobre una OE ya creada (`OrdenEstacionService.agregar_audio()`,
  `POST .../{id}/audios`) y el de "staging" durante el alta, antes de que exista la OE
  (`material_staging.py`, `POST /material-staging?tipo=audio`) — más su contraparte en
  el front (`MaterialATransmitir.tsx`/`OrdenEstacionForm.tsx`). El proyecto YA tenía el
  patrón correcto para "cualquier formato" resuelto desde ADR-123 ("Formato de Horarios
  Reales"): lista NEGRA (`leer_adjunto_libre`/`EXTENSIONES_PELIGROSAS`) — acepta
  cualquier extensión salvo ejecutables/scripts, y además rechaza cualquier contenido
  con firma de ejecutable de Windows ("MZ") sin importar la extensión declarada (un
  "virus.exe" renombrado a "cosa.mp3" no se cuela). Se optó por reutilizar ESE patrón en
  vez de quitar toda validación — mantiene la defensa real (OWASP: unrestricted file
  upload) sin bloquear ningún formato de negocio legítimo.
- **Fix:**
  - `app/shared/adjuntos_router.py` (la factory compartida con los adjuntos de
    documentos/facturación): nuevo parámetro opcional `extensiones_bloqueadas` —
    default `None` mantiene el comportamiento de SIEMPRE (lista blanca vía
    `leer_adjunto`) para esos otros consumidores; si se pasa, usa `leer_adjunto_libre`
    (lista negra) en su lugar.
  - `material_staging.py`: pasa `extensiones_bloqueadas=EXTENSIONES_PELIGROSAS` en vez
    de `extensiones_permitidas=EXTENSIONES_AUDIO_ORDENES`.
  - `OrdenEstacionService.agregar_audio()`: mismo cambio, directo con
    `leer_adjunto_libre`.
  - Frontend (`MaterialATransmitir.tsx`, `OrdenEstacionForm.tsx` — sección de staging):
    la validación de extensión pasa de lista blanca (`EXTENSIONES_AUDIO_ORDENES`) a
    lista negra (reutiliza `EXTENSIONES_PELIGROSAS_FORMATO_REAL`, ya existente para
    "Formato de Horarios Reales"); el `<input type="file">` pierde su `accept`
    restrictivo (el selector del sistema operativo ya no filtra por audio).
- **Alcance deliberado, NO tocado:** `agregar_evidencia()` ("Evidencias de lo
  Transmitido"/Capturar Reales, ADR-119) y su contraparte `EvidenciasTransmitido.tsx`
  siguen con la lista blanca de audio — el pedido fue específicamente sobre "Material a
  Transmitir", no sobre Evidencias. `EXTENSIONES_AUDIO_ORDENES` sigue viva para eso (y
  para los tests directos de `leer_adjunto` contra esa lista, que no cambiaron).
- **Verificado:** backend — 2 tests viejos que esperaban 400 con un PDF se reemplazan
  por 2 que esperan 201 (`test_http_subir_cualquier_formato_no_peligroso_se_acepta`,
  `test_http_material_staging_acepta_cualquier_formato_no_peligroso`), más 4 nuevos que
  confirman el bloqueo real (`test_http_subir_extension_peligrosa_400`,
  `test_http_subir_ejecutable_renombrado_400`,
  `test_http_material_staging_rechaza_extension_peligrosa`, y la firma `MZ`
  independiente de extensión) — suite completa y `ruff` 100% verde. Frontend — 2 tests
  nuevos en `OrdenEstacionForm.test.tsx` (acepta PDF, rechaza `.exe` sin llamar al
  backend); el helper `inputDeMaterial()` (y su gemelo en
  `OrdenEstacionListPage.test.tsx`) dejó de seleccionar el input por
  `accept*=".mp3"` (ya no existe ese atributo) y ahora usa `input[type="file"]` a secas
  (el formulario nunca renderiza más de uno a la vez) — suite completa del módulo
  `ordenes` (295 pruebas), `tsc --noEmit` y `eslint` 100% verdes.

### ADR-267 — `SearchableSelect`: el combo "Buscar y agregar" se recortaba en vez de dejar ver/hacer scroll a más órdenes

- **Estado:** aceptada · **Fecha:** 2026-11-12 (petición del usuario, con captura: en el
  combo de "Asignación a órdenes" de facturas de afiliado/agencia/vendedor, la lista
  desplegada se veía cortada a los 2-3 primeros renglones, sin poder ver el resto).
- **Diagnóstico:** `SearchableSelect.tsx` (componente COMPARTIDO, usado en 22 archivos —
  no solo facturación) renderizaba su lista desplegada (`.ssel-list`) como
  `position: absolute` DENTRO del propio formulario. `.ssel-list` ya traía su propio
  scroll interno (`max-height: 260px; overflow-y: auto`), pero eso no importa si un
  ANCESTRO la recorta primero: toda pantalla de alta/edición usa el mismo patrón de
  layout (`.detail-pane` con `overflow: hidden` + `.db`, su body, con
  `overflow-y: auto` y altura acotada por flex) — el combo vive dentro de `.db`, así que
  la lista desplegada se recortaba en el borde de `.db` antes de poder desplegar sus
  260px completos, sin importar cuántas opciones hubiera.
- **Fix:** la lista ahora se renderiza en un **portal a `document.body`**
  (`createPortal`), con `position: fixed` y coordenadas calculadas en vivo desde el
  campo de búsqueda (`getBoundingClientRect()`), recalculadas si el usuario hace scroll
  (en captura, para detectar scroll de CUALQUIER ancestro) o cambia el tamaño de
  ventana mientras el combo está abierto. Al salir del flujo normal del formulario, ya
  no la recorta ningún `overflow` acotado de ningún ancestro, en ninguna pantalla.
  Efecto secundario a resolver: el detector de "clic afuera" comparaba contra el `ref`
  del contenedor del campo — como la lista ya NO es descendiente de ese contenedor (vive
  en el portal), un clic dentro de la lista (incluida su propia barra de scroll) se
  hubiera tratado como "afuera" y cerrado el combo a medio uso (mismo bug de fondo que
  ya documentó `CheckboxMultiSelect.tsx` para scrollbars de ANCESTROS, aquí aplicado al
  propio scroll de la lista). Se agrega un segundo `ref` sobre la lista portada; el clic
  cuenta como "adentro" si cae dentro de CUALQUIERA de los dos.
- **Alcance:** solo `SearchableSelect.tsx` — es el componente que usan los combos de
  "Asignación a órdenes" de afiliado/agencia/vendedor (lo pedido). `MultiSearchableSelect.tsx`/
  `CheckboxMultiSelect.tsx` comparten la clase CSS `.ssel-list` y probablemente el mismo
  bug de fondo, pero no se tocaron — no fueron parte de lo reportado.
- **Verificado:** `SearchableSelect.test.tsx` (6 pruebas, usan `screen.getByText`/
  `getByPlaceholderText` — consultas globales al documento, compatibles con el portal
  sin cambiarlas) sigue en verde; suite COMPLETA de frontend (534 pruebas) sin
  regresiones nuevas — los 12 fallos que siguen en rojo son los de
  auth/sesión ya diferidos por el usuario antes de este cambio, no tienen relación con
  `SearchableSelect`; `tsc --noEmit` y `eslint` limpios.

### ADR-268 — OrdenCliente (OS): dejaba capturar y GUARDAR un % de comisión de agencia sin haber elegido agencia

- **Estado:** aceptada · **Fecha:** 2026-11-13 (petición del usuario, con 2 capturas: el
  campo "% comisión agencia" aceptaba texto — incluso no numérico ("d") — sin tener
  Agencia seleccionada, y el registro SÍ se guardaba).
- **Diagnóstico:** el campo `porcentaje_comision_agencia_snap` nunca estuvo condicionado
  a `agencia_id` en ningún lado:
  - **Frontend** (`OrdenClienteForm.tsx`): el `register(...)` del campo solo se
    deshabilitaba con `!canEditComisiones` (orden congelada), sin mirar `agId` — a
    diferencia del radio "Facturación a la Agencia" (`disabled={congelado || !agId}`,
    ADR-242), que sí sigue ese patrón. El esquema Zod (`numeroOpcionalPct()`) solo valida
    "vacío o número 0-100", sin ningún cruce contra `agencia_id`.
  - **Backend** (`orden_cliente.py`): `Field(ge=0, le=100)` en los 3 schemas
    (`OrdenClienteCreate`, `OrdenClienteComisionesUpdate`) y el `CHECK` de BD validan
    solo el RANGO — nada rechaza `agencia_id IS NULL` junto con
    `porcentaje_comision_agencia_snap` no nulo, ni en `_pre_create`, ni en `_pre_update`,
    ni en el canal dedicado `actualizar_comisiones` (`PATCH /comisiones`).
  - Un valor NO numérico como "d" sí queda bloqueado por Zod antes de llegar al backend
    (el `refine` de `numeroOpcionalPct()` lo rechaza) — el hueco real es con un valor
    NUMÉRICO válido (0-100) capturado sin agencia, que no topaba con ninguna validación
    en ningún lado.
- **Fix:**
  - Frontend: el campo se deshabilita también con `!agId` (mismo patrón que el radio de
    Facturación a la Agencia). Nuevo `.refine` a nivel de objeto en el esquema Zod:
    rechaza `porcentaje_comision_agencia_snap` con valor si `agencia_id` está vacío —
    respaldo para órdenes ya guardadas con ese estado inconsistente antes de este fix
    (mismo criterio que el `.refine` ya existente de "Facturación a la Agencia").
  - Backend: nuevo `OrdenClienteService._validar_comision_agencia_requiere_agencia()`,
    llamado desde `_pre_create`, `_pre_update` (con el valor EFECTIVO: payload o,
    si no cambió, el de `obj`) y `actualizar_comisiones` (ídem, contra `cambios`/`obj`) —
    `DomainError` si `agencia_id is None and porcentaje_comision_agencia_snap is not
    None`. Cubre API directa y órdenes ya guardadas con el estado inconsistente: editar
    CUALQUIER campo de una de esas órdenes (o quitarle la agencia a una que ya traía
    comisión capturada) queda bloqueado hasta corregirlo.
- **Verificado:** backend — 3 pruebas nuevas
  (`test_crear_oc_rechaza_comision_agencia_sin_agencia`,
  `test_editar_oc_quitar_agencia_con_comision_ya_capturada_400`,
  `test_comisiones_rechaza_porcentaje_agencia_si_la_orden_no_tiene_agencia`) — suite
  completa (pytest + ruff) 100% verde. Frontend — 3 pruebas nuevas en
  `OrdenClienteForm.test.tsx` (campo deshabilitado sin agencia, habilitado al elegirla,
  bloqueo al reguardar una orden con el estado inconsistente heredado) — 61 pruebas del
  archivo y `tsc --noEmit` en verde.

### ADR-269 — Facturación: nuevo estándar de "Número de factura" (FMEX-/FSOIR-), fechas de solo lectura en mes/día/año, y formato del folio fiscal

- **Estado:** aceptada · **Fecha:** 2026-11-16 (petición del usuario, con 4 capturas: el
  campo "Número de factura" de "Identificación de la factura", 2 capturas de ejemplo
  ("FMEX-9999999", "FSOIR-99999 ->PARA SAP"), y "Fecha de la factura" en el bloque
  "Fechas"). Investigado con un subagente de exploración antes de tocar código (confirmó
  en qué pantalla vive cada cosa y qué validación existía hoy, nada asumido).
- **3 pedidos, 3 fixes independientes, mismo módulo (`facturacion/facturaCliente`):**
  1. **"Número de factura" — nuevo estándar de prefijo:** antes aceptaba CUALQUIER
     letra + guion + dígitos (`^[A-Z]-[0-9]+$`, ADR-060 bis). Ahora son exactamente 2
     prefijos posibles — `FMEX-` (directa) o `FSOIR-` (para SAP) — seguidos solo de
     dígitos, sin límite de longitud: `^(FMEX|FSOIR)-[0-9]+$`. Mismo regex duplicado
     en frontend (`FacturaClienteForm.tsx`) y backend
     (`factura_cliente.py::NUMERO_FACTURA_REGEX`/`_normaliza_numero_factura`), normalizado
     a mayúsculas igual que antes. La UNICIDAD (ya existía, `_verificar_numero_factura_
     unico`, case-insensitive, en TODO el sistema no solo por orden) no cambia — es
     comparación de string, no le importa la forma del prefijo. `_serie_desde_numero()`
     (ADR-060 bis, extrae el prefijo para `IdDoc.Serie` del PAC) tampoco cambia: ya
     partía en el primer "-" sin asumir una sola letra, así que "FMEX-0001" → Serie
     "FMEX" funciona igual que antes con "F-0001" → Serie "F". **Alcance:** solo
     `FacturaCliente.numero_factura` (la factura que OIR emite al cliente) — los folios
     que OIR RECIBE de afiliado/agencia/vendedor (`factura_emisora`,
     `folio_factura_agencia`, `folio_factura_vendedor`) son números de un TERCERO, no
     tenían formato regulado antes y siguen sin tenerlo: no es la misma factura ni el
     mismo estándar, extenderles esta regla habría sido inventar alcance no pedido.
  2. **Fechas de solo lectura en mes/día/año:** confirmado con el usuario (pregunta
     directa antes de tocar nada) que el pedido era SOLO para las vistas de solo
     lectura, no para los `<input type="date">` donde se captura (esos 5 campos sí
     existen en el módulo — `fecha_factura`, `fecha_timbrado`,
     `fecha_factura_afiliado/agencia/vendedor` — pero su formato visual lo decide el
     navegador/SO, no el código; forzarlo de verdad habría exigido construir un
     selector de fecha propio desde cero, que no es lo que se pidió). Fix de una línea:
     `fmtFecha()` en `frontend/src/modules/facturacion/format.ts` pasa de
     `${dia}/${mes}/${anio}` a `${mes}/${dia}/${anio}`. Por diseño del proyecto (cada
     módulo de negocio tiene su PROPIA copia de `fmtFecha`, nunca comparte con otro —
     ver el docstring del archivo), este cambio NO afecta a `modules/ordenes` ni
     `modules/cobranza`, que siguen en día/mes/año — exactamente el alcance pedido
     ("EN TODOS LOS FORMULARIOS... EN LA PANTALLA DE FACTURA").
  3. **Folio fiscal (CFDI) — dónde se usa y su formato:** respuesta a la pregunta del
     usuario — se captura a mano en `RegistrarTimbradoForm.tsx` ("Registrar respuesta
     del timbrado", dentro de Facturas de clientes); el sistema nunca timbra (no hay
     parser/receptor automático — confirmado leyendo `app/integrations/timbrado/
     port.py`, que solo tiene un puerto de EXPORTACIÓN). Antes solo exigía "no vacío".
     Fix: valida la FORMA de UUID (8-4-4-4-12 hexadecimal con guiones,
     `^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$`),
     en frontend (antes de enviar) y backend (`TimbrarIn.folio_fiscal_sat`,
     `field_validator`) — NO exige estrictamente UUID v4 (el nibble de versión): no
     todos los PAC lo respetan, y lo que importa es no capturar basura por error de
     dedo, no imponer una variante exacta de UUID. **Ajuste del mismo día (petición
     del usuario, con captura):** el aviso de formato inválido solo se veía al dar
     clic en "Registrar timbrado" — si alguien tecleaba el folio mal y todavía no
     intentaba guardar, no había ninguna señal. Nuevo `onBlur` en el campo
     (`validarFolioAlSalir`): avisa en cuanto se sale del campo con un valor no vacío
     que no tiene forma de UUID, sin nagguear mientras todavía está escribiendo
     (`onChange` sigue limpiando el error en cada tecla, como ya hacía).
- **Migración de pruebas existentes (consecuencia de endurecer 2 regex ya en uso):**
  decenas de pruebas en `test_f2_02_facturacion_escritura.py` y
  `test_f3_02_cobranza_escritura.py` creaban facturas con números de ejemplo en el
  formato VIEJO (`"F-9001"`, `"A-1001"`, etc.) o folios fiscales no-UUID (`"X"`,
  `"FOLIO-1"`, `"F"*36`) solo para ejercitar OTRA cosa (el flujo de timbrado, la
  bandeja, etc.) — se migraron a `FMEX-####`/UUIDs válidos para que sigan probando lo
  que probaban, sin tropezar con la regla nueva. El único archivo de lectura
  (`test_f2_01_facturacion_lectura.py`) siembra sus facturas por ORM directo
  (`db.add(FacturaCliente(...))`), sin pasar por los validadores — se dejó tal cual
  a propósito, no hay nada que migrar ahí. `scripts/seed_dev.py` (los 4 `numero_factura`
  de la demo) también se actualizó al estándar nuevo.
- **Verificado:** backend — suite completa (pytest + ruff) 100% verde, incluidas
  pruebas nuevas dedicadas (`test_numero_factura_acepta_el_prefijo_fsoir_para_sap`,
  `test_numero_factura_rechaza_formato_invalido` reescrita con los casos nuevos,
  `test_timbrar_rechaza_folio_fiscal_con_formato_invalido` parametrizada,
  `test_timbrar_acepta_folio_fiscal_en_minusculas`). Frontend — suite completa (539
  pruebas, los 12 fallos en rojo son los de auth/sesión ya diferidos, sin relación con
  este cambio) con 3 pruebas nuevas (rechazo del prefijo viejo/aceptación de
  FMEX-/FSOIR-, rechazo de folio fiscal sin forma de UUID) y assertions de fecha
  existentes migradas a mes/día/año donde `fmtFecha` de facturación ya se probaba;
  `tsc --noEmit` y `eslint` limpios.

### ADR-275 — Folios de OC/OE sin ceros a la izquierda (formato de generación, no de datos existentes)

- **Estado:** aceptada · **Fecha:** 2026-11-20 (petición del usuario, con captura: lista
  de bugs de "Órdenes" — "Quitar los ceros a la izquierda de los folios de OS's y OT's",
  "Cuando se genere un nuevo folio el formato OS-2026-11-61").
- **Decisión:** `OrdenClienteService._siguiente_folio()` deja de formatear el
  consecutivo con `:06d` — pasa de `f"OS-{anio}-{mes:02d}-{maximo+1:06d}"` a
  `f"OS-{anio}-{mes:02d}-{maximo+1}"`. `OrdenEstacion.folio_orden_estacion` no requirió
  ningún cambio de código: ya se deriva textualmente del folio real de su `OrdenCliente`
  padre (reemplazo de prefijo + letra de estación, ver ADR-237), así que hereda el
  formato nuevo automáticamente. Los folios YA EXISTENTES en la base de datos **no se
  tocan** — se guardan como texto completo (no hay un consecutivo numérico separado que
  reformatear), y reescribirlos habría exigido una migración de datos sin beneficio real
  (el usuario solo pidió que los NUEVOS nazcan así, y que los viejos se VEAN sin ceros).
- **Formato de despliegue, no de datos:** nueva función `fmtFolio()`
  (`frontend/src/modules/ordenes/format.ts`) que, dado cualquier folio (con o sin
  padding), quita los ceros a la izquierda del ÚLTIMO segmento numérico (separa por
  guiones, aplica `Number()` solo a ese segmento, conserva un posible sufijo de letra) —
  se usa en cada punto donde el folio se le muestra al usuario (tablas, encabezados y
  paneles de detalle de Órdenes de Servicio, Órdenes de Transmisión, Verificaciones e
  Incidencias), nunca al construir el `search` ni al guardar.
- **Efecto colateral real, corregido en el mismo cambio — el orden por folio como texto
  deja de ser confiable:** con folios viejos (`...-000061`) y nuevos (`...-61`)
  conviviendo, comparar como STRING dejó de equivaler a "más reciente primero" (p.ej.
  `"OS-2026-11-9"` queda, por texto, DESPUÉS de `"OS-2026-11-61"`). Se cambió el
  criterio de orden de "por folio" a "por `created_at`" (monótono con el consecutivo,
  sin depender de su formato) en 6 puntos: `default_order_by` de `OrdenCliente` y
  `OrdenEstacion` (`orden_cliente.py`/`orden_estacion.py`), las 4 consultas de "órdenes
  elegibles para facturar" en `facturacion/{factura_vendedor,factura_cliente,
  factura_agencia,factura_afiliado}.py`, y el `.sort()` de `OrdenClienteListPage.tsx`
  (el de `OrdenEstacionListPage.tsx` ya ordenaba por `created_at`, no se tocó).
- **Verificado:** backend — suite completa (pytest) 100% verde, incluidas las 2 pruebas
  existentes de `_siguiente_folio()` actualizadas al formato nuevo; `ruff` limpio.
  Frontend — suite completa (372 pruebas de `ordenes`/`cobranza`, resto sin tocar) con
  los fixtures/assertions de folio migrados al formato sin padding donde correspondía;
  `tsc --noEmit` y `eslint` limpios.

### ADR-276 — "Capturar reales": nota de transmisión real en el PDF, descripción de estación en el encabezado

- **Estado:** aceptada · **Fecha:** 2026-11-20 (petición del usuario, con captura:
  "En Capturar Reales, poner el comentario de la pantalla", "en el PDF 3 debería incluir
  comentario al final las notas de transmisión... recuerdo que habíamos quitado un
  comentario duro", "también valdría la pena desplegar toda la descripción completa de
  la emisora en la parte superior").
- **Hallazgo antes de tocar código:** el cuadro de "Notas de transmisión" de
  `RealesForm.tsx` YA era un `<textarea>` editable (`oe.notas_transmision`, campo que ya
  existe de punta a punta: BD → modelo → schema → frontend) — no había ningún bug de
  código ahí; lo más probable es que el usuario viera una build vieja del frontend (se
  reinició el servidor de desarrollo para descartarlo).
- **PDF 3 ("Horarios reales de transmisión", `generar_pdf_reales` en
  `orden_estacion_pdf.py`):** antes NO mostraba ningún comentario — un cambio anterior
  había quitado a propósito un texto fijo que no aportaba nada ("sin reemplazo", ver el
  comentario ya existente en el código). Ahora, justo en ese mismo punto, se imprime
  `oe.notas_transmision` (la nota REAL que captura el usuario en pantalla) SOLO si no
  está vacía — el texto fijo removido antes sigue sin aparecer.
- **Encabezado de "Capturar reales" (`RealesForm.tsx`):** mostraba solo el folio de la
  OE; ahora agrega también la descripción completa de la estación ("Siglas Frecuencia
  TIPO_SEÑAL Nombre" — mismo formato que ya usaba el combo de Estación en
  `OrdenEstacionForm.tsx`, ADR-136/ADR-191). Se extrajo la lógica (antes duplicada
  inline) a un helper compartido `descripcionEstacion()` en `modules/ordenes/format.ts`,
  reusado por ambos componentes. `OrdenEstacionListPage.tsx` resuelve la `Estacion` (ya
  tenía `findEstacion` importado para otro uso) y la pasa como prop nueva (`estacion?`)
  a `RealesForm`.
- **Verificado:** backend — 2 pruebas nuevas (`test_pdf_reales_muestra_notas_de_
  transmision_capturadas`, `test_pdf_reales_sin_notas_de_transmision_no_muestra_la_
  etiqueta`) + suite completa 100% verde, `ruff` limpio. Frontend — `tsc --noEmit` y
  `eslint` limpios, suite de `ordenes` (372 pruebas) sin regresiones.

### ADR-277 — Bloqueo/alerta por adeudo vencido del anunciante al capturar una OrdenCliente

- **Estado:** aceptada · **Fecha:** 2026-11-20 (petición del usuario, para analizar):
  "Al generar una nueva orden y seleccione el cliente, generar una alerta: 'El cliente
  tiene adeudos vencidos'... Que no permita capturar si la suma de las facturas
  vencidas supera el monto del crédito, si el monto no es > 0 o es nulo NO validar".
- **"Vencida" reusa el criterio ya existente de F3** (badge derivado de
  `CobranzaFactura`: `estatus_cobro != 'cobrada'` y `fecha_estimada_cobro < hoy`, ver
  `f3-cobranza-pagos.md`) — no se inventó una definición nueva. Nuevo método
  `CobranzaFacturaService.adeudo_vencido(anunciante_id)`: suma
  `importe_pendiente_cobro` de todas las `CobranzaFactura` vencidas de ese anunciante
  (fila por fila, reusando `datos_factura`/`importe_cobrado` — el volumen por
  anunciante es chico, no se optimizó con una consulta agregada).
- **Endpoint nuevo** `GET /api/v1/cobranza/anunciantes/{anunciante_id}/adeudo-vencido`
  (`router_adeudo_anunciante` en `cobranza_factura.py`, permiso `cobranza:leer` — Ventas
  ya tiene lectura de Cobranza en la matriz RBAC) → `{anunciante_id,
  tiene_adeudo_vencido, suma_adeudo_vencido}`. Vive en Cobranza (F3), no en Catálogos/
  Órdenes, porque "vencida" es una noción propia de F3 — evita acoplar F0/F1 → F3 en
  tiempo de import.
- **Bloqueo real: SOLO al ALTA, no a la edición** (el requerimiento decía
  explícitamente "al generar una nueva orden") — `OrdenClienteService._pre_create` llama
  a `_validar_credito_anunciante()` (import perezoso de `cobranza_factura`, mismo patrón
  cross-módulo que ya usa F3 para leer `FacturaCliente`). Si `Anunciante.
  monto_maximo_credito` está capturado y es `> 0`, y el adeudo vencido lo supera:
  `DomainError` (400), **sin** mecanismo de `forzar`/excepción por rol — a diferencia del
  patrón "dependencias activas" de catálogos (ADR con `forzar=True`), aquí el usuario no
  pidió una vía de escape. Si `monto_maximo_credito` es `NULL` o `<= 0`: no se valida
  nada (petición explícita: "si el monto no está capturado no se toma en cuenta").
- **Frontend (alerta no bloqueante):** `OrdenClienteForm.tsx` consulta el endpoint nuevo
  (`adeudoVencidoAnuncianteApi`, `modules/cobranza/api.ts`) al elegir el anunciante y
  muestra "⚠️ El cliente tiene adeudos vencidos." junto al combo si
  `tiene_adeudo_vencido` es verdadero — el bloqueo real lo decide siempre el backend al
  guardar; esta alerta es solo informativa y no impide seguir capturando.
- **Preguntas abiertas, fuera de este alcance (no resueltas, quedan para cuando el
  equipo las confirme):** ¿aplica también a la EDICIÓN de una orden ya existente (p.ej.
  si cambia el anunciante)? ¿algún rol puede forzar el paso aunque se exceda el tope?
  ¿la suma de adeudo vencido debe incluir también lo facturado vía agencia, o solo lo
  directo? ¿el tope debe compararse solo contra el adeudo vencido HISTÓRICO (lo que
  implementa este ADR) o también sumando el importe de la orden que se está capturando?
- **Verificado:** backend — 6 pruebas nuevas en `test_f3_02_cobranza_escritura.py`
  (suma de adeudo vencido excluye lo no vencido, sin tope no bloquea, bloquea si excede,
  permite si no excede, ignora facturas no vencidas, endpoint HTTP responde la suma y
  el booleano) + suite completa 100% verde, `ruff` limpio. Frontend — 2 pruebas nuevas
  en `OrdenClienteForm.test.tsx` (muestra/no muestra la alerta), `tsc --noEmit` y
  `eslint` limpios.

### ADR-279 — Archivo plano: un renglón de Detalle por Orden de Estación, concepto por orden

- **Estado:** aceptada · **Fecha:** 2026-11-20 (petición del usuario, con captura: un
  archivo `.txt` real generado por el sistema mostrando el bug — "en el detalle de la
  factura... solo pone el detalle de la primera [orden], cuando debería de poner un
  registro por cada una" — más dos PDFs de referencia, "Formato actual" vs "Formato
  ideal", mostrando el detalle deseado desglosado por estación).
- **No era un bug accidental: reemplaza una decisión de diseño ya documentada.** El
  código de `_detalle()` (`adapter_pac_v40.py`) traía un comentario explícito: "el
  modelo factura la orden completa, no por partida" — una "decisión del equipo" sin ADR
  numerado, consolidar TODA la factura en un solo renglón sin importar cuántas órdenes o
  estaciones cubriera. Este ADR la sustituye por completo.
- **Granularidad: por Orden de Estación, no por Orden de Servicio** (confirmado con el
  usuario antes de programar) — "cantidad de spots" y "precio del spot" son datos que
  solo existen a nivel estación (`OrdenEstacion.precio_spot`), no a nivel orden.
  `ClaveProdServ`/`ClaveUnidad`/`ObjetoImp` siguen siendo el MISMO valor capturado una
  sola vez por factura (no existe ese dato por orden/estación todavía) y se repiten
  igual en cada renglón nuevo — confirmado como aceptable, no queda como pendiente de
  alcance menor.
- **Nuevo `RenglonDetalle`** (`backend/app/integrations/timbrado/port.py`): dataclass
  con `concepto`/`cantidad`/`precio_unitario`/`importe`. `DatosTimbrado.cantidad` (int
  consolidado) se eliminó; se reemplazó por `DatosTimbrado.renglones: tuple[RenglonDetalle, ...]`.
  `adapter_pac_v40.py::_detalle()` ahora itera esa tupla — un renglón de Detalle
  (con su propio `Impuesto2`/`BaseImp2` calculados sobre el IMPORTE de ESE renglón, ya
  no sobre el subtotal de toda la factura) por cada elemento.
- **`FacturaClienteService._datos_timbrado()`** (`factura_cliente.py`) arma los
  renglones con `_renglones_detalle()`: por cada `OrdenCliente` de la factura, trae sus
  `OrdenEstacion`, resuelve `Estacion` en una sola consulta por lote (mismo patrón que
  `_nombres_emisoras()`), y arma `CONCEPTO = [Siglas] [Frecuencia] [Producto] [Duración]`
  (Siglas/Frecuencia del catálogo `Estacion`; Producto/Duración de
  `OrdenEstacion.producto_tarifa`/`duracion_spot`), omitiendo partes vacías.
  `CANT` se deriva de `OrdenEstacion.importe_estacion / OrdenEstacion.precio_spot`
  (redondeado) — no existe un campo "spots facturables" persistido aparte;
  `importe_estacion` YA es ese cálculo (`spots_facturables * precio_spot`) en todo el
  ciclo de vida de la OE, así que dividir lo recupera sin reimplementar la agregación
  por día. `COSTO` = `precio_spot`, `IMPORTE` = `importe_estacion`, ambos de ESA estación.
- **`Personalizados.Campaña` ahora es un párrafo POR ORDEN, no "producto común o
  fallback a la descripción manual".** Plantilla exacta (`_concepto_orden()`):
  `[numero_orden_cliente]; PARA SU PRODUCTO: [Marca]; CAMPAÑA: [OrdenCliente.producto];
  Orden de Servicio [folio_orden] PERIODO: [fecha_inicio_campania] -
  [fecha_fin_campania]; POR CONDUCTO DE [Agencia]` — cualquier parte sin dato (marca
  nula, producto vacío, sin agencia) se OMITE completa, nunca se imprime una etiqueta
  vacía. Reemplaza por completo a `_producto_comun()` (que antes solo emitía el
  producto si TODAS las órdenes coincidían, si no caía a `descripcion_factura`) —
  esa función se eliminó. Con varias órdenes, los párrafos se apilan con un salto de
  línea real (CRLF): nuevo helper `_texto_multilinea()` en el adaptador, que a
  diferencia de `_texto()` (pensado para texto libre capturado a mano, donde un salto
  sería accidental) preserva el salto INTENCIONAL entre párrafos.
- **Aplica siempre**, no solo en facturación múltiple (confirmado con el usuario) — una
  factura de una sola orden con una sola estación también produce un solo renglón por
  este mismo camino; ya no hay dos formatos de Detalle distintos según cuántas órdenes
  cubra la factura.
- **Sin cambios:** `Totales`, `ExImpuestos` (a nivel factura), `Personalizados.
  Descripcion1..5` (sigue siendo `descripcion_factura`/`observaciones_factura`,
  capturado a mano), `Personalizados.Orden`/`Solicitud` (siguen consolidados con coma).
- **Pendiente abierto para el futuro:** `ClaveProdServ`/`ClaveUnidad`/`ObjetoImp` siguen
  siendo un solo valor por factura, no por orden/estación — si el PAC llega a exigir que
  varíen por renglón, requeriría captura nueva en el modelo (hoy no existe ese dato a
  ese nivel).
- **Verificado:** backend — suite completa (pytest) 100% verde, `ruff` limpio; pruebas
  nuevas/reescritas en `test_f2_03_timbrado_pac_v40.py` (renglones múltiples, IVA por
  renglón, Detalle vacío sin tronar) y `test_f2_02_facturacion_escritura.py` (spots
  reales y bonificables ahora a nivel estación, facturación múltiple con 2 órdenes → 3
  renglones de Detalle, párrafo de concepto por orden). Probado además a mano contra
  datos reales de la base de desarrollo (una factura de 1 orden/1 estación y una de 2
  órdenes/3 estaciones), confirmando la aritmética de cada renglón y el párrafo de
  `Personalizados.Campaña` con CRLF real entre órdenes.

### ADR-280 — Corrige 2 bugs reales de ADR-279: costo del Detalle y concepto del formulario de alta

- **Estado:** aceptada · **Fecha:** 2026-11-21 (petición del usuario, con captura: una
  pantalla de "Nueva factura" mostrando la descripción sugerida todavía con el formato
  viejo, más el archivo plano real generado mostrando el COSTO equivocado). Es una
  CORRECCIÓN sobre ADR-279 (implementado el día anterior), no un cambio de alcance
  nuevo — ADR-279 quedó incompleto en estos 2 puntos.
- **Bug 1 — `Detalle.COSTO`/`IMPORTE`/`Importe2` exponían el costo INTERNO con la
  estación, no el precio pactado con el cliente.** `_renglones_detalle()` usaba
  `OrdenEstacion.precio_spot` (lo que OIR negocia/paga a la estación/afiliado) para
  `COSTO` e `IMPORTE` — eso transparentaba al CLIENTE el margen de OIR (la diferencia
  entre lo que le cobra y lo que le paga a la estación), algo que una factura NUNCA debe
  revelar. Corregido: `COSTO`/`IMPORTE` ahora usan `OrdenCliente.precio_unitario` (el
  precio que OIR le pactó AL CLIENTE). La CANTIDAD de spots sigue derivándose de
  `OrdenEstacion.importe_estacion / OrdenEstacion.precio_spot` (ese cálculo interno
  solo recupera el número de spots, nunca se expone el precio interno en sí);
  `IMPORTE = cantidad * precio_unitario`, recalculado (ya no se reusa
  `importe_estacion` directo). `_renglones_detalle()` ahora arma primero un
  `{orden_id: OrdenCliente}` para poder resolver el `precio_unitario` de la orden dueña
  de cada `OrdenEstacion`. Ejemplo real verificado: `precio_spot=50` (estación),
  `precio_unitario=100` (cliente), 9 spots → antes COSTO=50.00/IMPORTE=450.00, ahora
  COSTO=100.00/IMPORTE=900.00.
- **Bug 2 — la sugerencia de "Concepto" del formulario de alta se había quedado con la
  plantilla VIEJA.** El backend (`Personalizados.Campaña`) ya armaba bien el párrafo
  nuevo por orden desde ADR-279, pero `FacturaClienteForm.tsx` seguía pre-cargando
  "Descripción del servicio" (`descripcion_factura`, editable por Facturación antes de
  guardar) con la plantilla vieja de `descripcionSugerida()` (ADR-224: "Servicios de
  transmisión publicitaria — [campaña] del [fechas]. [N] spots de [duración] a $[precio]
  c/u. Monto: $[subtotal]. Según orden [número]. Folio: [folio]."). Reescrita para usar
  EXACTAMENTE la misma plantilla que ya usa el backend (`_concepto_orden()`): `[No de
  Orden del Cliente]; PARA SU PRODUCTO: [marca]; CAMPAÑA: [campaña]; Orden de Servicio
  [folio] PERIODO: [fecha inicio] - [fecha fin]; POR CONDUCTO DE [agencia]` (omitiendo lo
  que no aplique), apilada con salto de línea en facturación múltiple. Para esto se
  agregó el campo `marca` (nombre de la Marca, antes solo viajaba el id) a
  `OrdenPorFacturarRead`/`OrdenesPorFacturarRepository.listar()` (nuevo `outerjoin` con
  el catálogo `Marca` vía `OrdenCliente.marca_id`) y al tipo `OrdenPorFacturar` del
  frontend. Nuevo helper `fechaDDMMAAAA()` en el formulario (formato `dd/mm/aaaa`, igual
  al que ya usa el backend para el periodo del concepto).
- **Sin cambios:** la granularidad por Orden de Estación, el concepto de cada renglón de
  `Detalle` (`Siglas Frecuencia Producto Duración`), y el párrafo de `Personalizados.
  Campaña` en sí (ya estaba bien desde ADR-279) — este ADR solo corrige QUÉ PRECIO se
  muestra en el Detalle y sincroniza la sugerencia del formulario con lo que el backend
  ya hacía.
- **Verificado:** backend — nueva prueba
  `test_el_archivo_plano_usa_el_precio_del_cliente_no_el_de_la_estacion` (con
  `precio_spot`/`precio_unitario` DISTINTOS a propósito, para probar que no se confunden)
  + la prueba de bonificables actualizada con los nuevos valores esperados + suite
  completa 100% verde, `ruff` limpio. Frontend — `ListasParaFacturarPage.test.tsx`
  actualizada a la plantilla nueva, `tsc --noEmit`/`eslint` limpios, suite completa sin
  regresiones nuevas. Probado además a mano contra datos reales de la base de
  desarrollo.

### ADR-281 — Cobranza: homologa las fechas de pago, oculta el pago individual y agrega columnas/orden/búsqueda por fecha de pago en la lista

- **Estado:** aceptada · **Fecha:** 2026-11-21 (petición del usuario, con 2 capturas: el
  formulario de "Pago múltiple" encimado con el de pago individual mostrando etiquetas de
  fecha distintas, y la lista "Cobranza de facturas" con la columna "Parcialidad"
  marcada). Son 3 cambios relacionados en la misma pantalla de Cobranza (F3).
- **Bug 1 — etiquetas de fecha INVERTIDAS en "Pago múltiple".** `PagoCliente` solo tiene
  2 columnas de fecha: `fecha_pago_cliente` (obligatoria, la fecha REAL en que pagó el
  cliente) y `fecha_deposito` (opcional, fecha de depósito bancario, ADR-225/ver F3-02).
  El pago INDIVIDUAL (`RegistrarPagoForm.tsx`) ya las etiquetaba bien: "Fecha del pago"
  (obligatoria) → `fecha_pago_cliente`, "Fecha de depósito" (opcional) → `fecha_deposito`.
  El pago MÚLTIPLE (`PagoMultipleForm.tsx`) tenía las etiquetas cambiadas entre sí: "Fecha
  pago" (sin asterisco) apuntaba en realidad a `fecha_deposito`, y "Fecha de aplicación"
  (con asterisco) apuntaba en realidad a `fecha_pago_cliente`. Era puramente un bug de
  JSX — el `state`/payload interno siempre mapeó correcto, nunca se guardó mal un dato.
  Corregido para que ambos formularios usen EXACTAMENTE las mismas 2 etiquetas ("Fecha del
  pago" / "Fecha de depósito"); el mensaje de validación también se corrigió de "Captura
  la fecha de aplicación" a "Captura la fecha del pago".
- **Cambio 2 — se oculta el pago INDIVIDUAL.** Todos los pagos del cliente se capturan
  ahora por "Pago múltiple" (aunque sea de una sola factura). Constante
  `MOSTRAR_PAGO_INDIVIDUAL = false` en `CobranzaFacturasPage.tsx` (mismo patrón ya usado
  en el proyecto para ocultar sin borrar — ver `MOSTRAR_BOTON_VER_EN_COBRANZA` en
  `FacturasClientePage.tsx` de F2) que oculta el botón "+ Registrar pago" del panel de
  detalle. `RegistrarPagoForm.tsx` y su endpoint de alta individual NO se borraron, solo
  se ocultó el botón que lo abre — reactivable cambiando esa constante a `true`.
- **Cambio 3 — columnas "Fecha de pago"/"Fecha de aplicación", orden y búsqueda en la
  lista.** `CobranzaFacturaRead` gana `fecha_pago`/`fecha_deposito` (derivados en
  lectura, nunca columnas — mismo criterio que `ultimo_numero_pago` de ADR-226): la
  `fecha_pago_cliente`/`fecha_deposito` del `PagoCliente` MÁS RECIENTE de la cobranza,
  mismo criterio de "último" que ya usaba `ultimo_numero_pago` (orden por
  `fecha_pago_cliente` desc, `created_at` desc como desempate); `None` en cualquiera de
  las dos si todavía no hay ningún pago. `_info_pagos()` (antes devolvía
  `(ultimo_numero_pago, siguiente_numero_pago)`) se extiende a una tupla de 4 elementos
  en la MISMA consulta. Pese a que la columna de la lista se llama "Fecha de aplicación"
  (nombre de negocio pedido por el usuario para esa columna, distinto al del campo en el
  formulario), internamente mapea a `fecha_deposito` — "Fecha de pago" mapea a
  `fecha_pago_cliente`. Orden de la lista: `default_order_by` pasa de solo
  `fecha_estimada_cobro` a `[fecha_estimada_cobro, <subconsulta correlacionada de la
  fecha del último pago>]` — el desempate vive en la tabla hija `PagoCliente`, así que se
  resuelve con una subconsulta escalar correlacionada (`select(...).where(...).order_by(
  ...).limit(1).correlate(CobranzaFactura).scalar_subquery()`) pasada directo como
  elemento de `default_order_by`. Búsqueda: el buscador de esta lista siempre fue 100%
  client-side (el backend no soporta `q` aquí — ver docstring de
  `CobranzaFacturaRepository._apply_filters`, mismo límite documentado en ADR-233/241
  para "Pagos recibidos"); ahora también compara contra estas 2 fechas, tanto en ISO
  crudo como en el formato que se ve en pantalla ("dd-mmm-aa").
- **Verificado:** backend — 3 pruebas nuevas en `test_f3_02_cobranza_escritura.py`
  (fechas `null` sin pagos, fechas del último pago, orden por fecha estimada + fecha de
  pago), más la corrección de un segundo punto de llamada a `_info_pagos()` en
  `PagoClienteService.asignar()` que seguía desempacando solo 2 valores tras extender la
  tupla a 4 (`ValueError: too many values to unpack`, detectado por la suite). Suite
  completa 100% verde, `ruff` limpio. Frontend — 4 fixtures de prueba actualizados con
  los campos nuevos, prueba del botón individual reescrita para confirmar que YA NO
  aparece, prueba nueva de las 2 columnas + búsqueda por fecha; `tsc --noEmit`/`eslint`
  limpios, suite completa sin regresiones nuevas (los 12 fallos preexistentes y no
  relacionados de siempre). Probado además a mano contra datos reales de la base de
  desarrollo vía `GET /cobranza/facturas`, confirmando que `fecha_pago`/`fecha_deposito`
  llegan pobladas (o `null` sin pagos) y el orden resultante.

### ADR-282 — Facturación: quita el paso "en revisión"; Cobranza: folio automático de Requisicion y reubica su alta en las pantallas de Factura

- **Estado:** aceptada · **Fecha:** 2026-11-21 (petición del usuario, con capturas —
  encabezado "EN CUENTAS POR PAGAR" aunque el cambio real toca Facturación F2 y
  Cobranza/Pagos F3). Dos decisiones de alcance se resolvieron explícitamente con el
  usuario antes de implementar (ver más abajo), el resto es desarrollo directo de lo
  pedido.
- **(a) Se quita el estatus intermedio `en_revision`.** Antes: `recibida → en_revision →
  autorizada → pagada` (con vuelta de `en_revision` a `recibida` si Dirección rechazaba,
  "Devolver a capturista"). Ahora: `recibida → autorizada → pagada` directo —
  "Autorizar"/"Devolver a capturista" aparecen juntos sobre `recibida` ("Devolver a
  capturista" sigue existiendo, ahora es la transición idempotente `recibida →
  recibida`, ya no cambia nada). **Decisión de alcance confirmada con el usuario:**
  aplica a las **3 entidades** que comparten el mecanismo (`FacturaAfiliado`,
  `FacturaAgencia`, `FacturaVendedor` — mismo enum `EstatusFacturaProveedor` y misma
  `TRANSICIONES_PROVEEDOR`, definidos una vez en `factura_afiliado.py`), no solo
  Agencia como mostraba la captura — separarlas habría roto el mecanismo compartido.
  **Este estatus venía de la especificación BD v2 formal** (no era una decisión de
  implementación): quitarlo es una desviación EXPLÍCITA, pedida por el usuario, no una
  "mejora" unilateral. Migración `backend/migrations/versions/
  20261121_1000-b7c8d9e0f1a2_f2_quita_en_revision_proveedor.py`: endurece los 3 CHECK
  (`ck_factura_{afiliado,agencia,vendedor}_estatus`), con un `UPDATE` defensivo de
  `en_revision → recibida` antes de endurecer (sin datos así en la BD de desarrollo al
  escribirla, pero una BD distinta sí podría tenerlos). El candado de edición
  (`update()`, los 3 archivos) ahora solo permite editar en `recibida`.
- **(b) `Requisicion` (F3): folio automático.** `numero_requisicion` dejó de capturarse
  a mano — `RequisicionCreate` ya no acepta ese campo (`extra="forbid"` → 422 si se
  manda). Se genera siempre en `RequisicionService._siguiente_numero_requisicion()`,
  mismo patrón que `OrdenClienteService._siguiente_folio()` (ADR-237/254/275):
  `RQ-AAAA-MM-consecutivo`, consecutivo GLOBAL (no reinicia por año/mes, `AAAA-MM` solo
  etiqueta el momento del alta), sin padding, escaneando el máximo existente por regex
  en vez de una secuencia de BD.
- **(c) Validación de elegibilidad reforzada en el servicio.** Antes, que una factura ya
  estuviera "usada" por otra requisición o no estuviera `autorizada` solo lo filtraban
  los combos `facturas-{afiliado,agencia,vendedor}-disponibles` (ADR-217) del alta
  clásica — `create()` no lo exigía. Como el nuevo alta embebida en Facturación ya NO
  pasa por esos combos (la factura ya se conoce por contexto), se agregó
  `RequisicionService._validar_factura_disponible()`: 400 `error_dominio` si la factura
  no está `autorizada`, 409 `conflicto` si ya tiene otra requisición ligada (de
  cualquier estatus). Aplica a los 3 tipos con factura de origen; `comision_agencia` no
  tiene factura, no aplica.
- **(d) Reubicación del alta a las 3 pantallas de Factura (F2).** **Decisión de alcance
  confirmada con el usuario:** los 4 tipos se mueven, cada uno a su pantalla
  correspondiente — `pago_afiliado` → Facturas de afiliado, `pago_agencia` → Facturas de
  agencia, `comision_vendedor` ("Pagos vendedor" en la UI) → Facturas de vendedor;
  `comision_agencia` (sin factura de origen, es un pago sobre `OrdenCliente` directo)
  **se queda como única excepción** en "Requisiciones de pago". Nuevo componente
  `frontend/src/modules/facturacion/components/RequisicionInlineForm.tsx`, compartido
  por `FacturasAfiliadoPage.tsx`/`FacturasAgenciaPage.tsx`/`FacturasVendedorPage.tsx`:
  visible solo cuando la factura está `autorizada`, captura Número de OC (SAP)
  opcional + Monto sugerido/editable + Observaciones de CxP (afiliado/agencia/vendedor y
  su factura ya se conocen por contexto), y llama al mismo
  `POST /cobranza/requisiciones` de siempre. **Decisión de arquitectura:** el componente
  vive en el módulo `facturacion`, NO en `cobranza` — el proyecto ya tenía la
  dependencia unidireccional `cobranza → facturacion` (en ambas capas, backend y
  frontend); ponerlo en `cobranza` la habría invertido. Para no importar nada de
  `cobranza` desde `facturacion`, se agregó en `facturacion/types.ts`/`api.ts` un tipo y
  una función LOCALES y mínimos (`RequisicionDesdeFacturaCreate`/
  `crearRequisicionDesdeFactura()`, una copia del payload del endpoint, no una
  importación) que pegan directo a `/cobranza/requisiciones` vía `apiClient`.
- **(e) "Requisiciones de pago" pasa a ser consulta.** El botón de alta ahora dice
  "+ Nueva comisión de agencia" y solo da de alta ese tipo. `RequisicionForm.tsx` se
  simplificó: ya no tiene selector de "Tipo de requisición" ni los bloques de los otros
  3 tipos — solo Agencia + Orden de cliente + % Comisión + Monto + OC SAP +
  Observaciones. Se conservan tarjetas de KPI, filtros, detalle y los botones
  "Cancelar"/"Marcar pagada" para los 3 tipos que ya no se crean aquí.
- **(f) Columna "Folio" reemplaza a "Origen".** Backend: `RequisicionRead` expone
  `folio_factura_origen` (el folio real de la factura de origen según el tipo, resuelto
  en lote por página — mismo patrón por lote que `_conteo_asignaciones` de F2, evita N+1
  contra las 3 tablas posibles); `_apply_filters` del repositorio ahora también busca
  `q` contra ese folio (`EXISTS` correlacionado, una requisición solo trae UNA de las 3
  FKs a la vez). Frontend: la columna "Origen" (resuelta en el cliente con catálogos
  `xxxInfo`, con una limitación conocida — si la factura ya no estaba en ese lote,
  mostraba el folio sin resolver) se renombró a "Folio" y usa directo el campo del
  backend, siempre correcto. La paginación de esta lista YA era real contra el backend
  desde antes (no se tocó).
- **Verificado:** backend — suite completa (`pytest app/tests`, incluida
  `test_f2_02_facturacion_escritura.py` con ~8 aserciones reescritas sin el paso
  intermedio, y `test_f3_03_requisiciones_pagos.py` con 6 pruebas nuevas: folio
  automático y su formato, rechazo 422 si se manda `numero_requisicion`, rechazo 400 si
  la factura no está `autorizada`, rechazo 409 si ya está usada, columna/búsqueda por
  folio de origen) 100% verde; migración probada de ida y vuelta (`upgrade`/`downgrade`/
  `upgrade`) sobre una copia de la BD de desarrollo sin perder datos; `ruff` limpio.
  Frontend — `tsc --noEmit`/`eslint` limpios, suite `vitest` completa 100% verde (191
  pruebas, incluidas las de las 3 páginas de Factura con el timeline de 3 fases y el
  nuevo `RequisicionInlineForm.tsx`, y `RequisicionForm.tsx`/`RequisicionesPage.tsx`
  reescritas para el alta acotada a "Comisión agencia"). Probado además a mano contra
  datos reales de desarrollo: alta de una `FacturaAfiliado` (nace en `recibida`),
  autorización directa sin paso intermedio, generación de su Requisicion con folio
  `RQ-2026-11-1`, rechazo 409 al reintentar sobre la misma factura, y búsqueda por el
  folio de la factura de origen.

### ADR-283 — Cobranza: la Requisicion nace ya "autorizada" si viene de una factura de proveedor

- **Estado:** aceptada · **Fecha:** 2026-11-24 (petición del usuario, con capturas,
  siguiendo directo al flujo que dejó andando ADR-282).
- **Disparador:** al generar una Requisicion desde el bloque embebido de Facturación
  (`pago_afiliado`/`pago_agencia`/`comision_vendedor`, ADR-282) y pasar a "Requisiciones
  de pago", el usuario notó que la fila seguía naciendo en `pendiente`, exigiendo que
  Dirección le diera clic a "Autorizar →" otra vez — redundante, porque la factura de
  origen (`FacturaAfiliado`/`FacturaAgencia`/`FacturaVendedor`) YA tuvo que estar
  `autorizada` para poder generar la requisición en primer lugar
  (`RequisicionService._validar_factura_disponible`, ADR-282). Pidió explícitamente
  quitar ese paso y que la requisición pase directo al siguiente estatus: "Marcar
  pagada".
- **Cambio:** en `RequisicionService.create()` (`backend/app/modules/cobranza/
  requisicion.py`), antes de construir el objeto, se calcula `tiene_factura_origen`
  (si trae `factura_afiliado_id`/`factura_agencia_id`/`factura_vendedor_id`) y se fija
  `estatus_requisicion = "autorizada"` directo cuando es así (antes el campo se dejaba
  en su default de modelo, siempre `"pendiente"`). `comision_agencia` (el único tipo sin
  factura de origen — nada la autorizó antes) es la única excepción: sigue naciendo en
  `pendiente` y recorriendo el canal de autorización normal de Dirección, igual que
  siempre.
- **Alcance deliberadamente acotado:** no se tocó la máquina de estados (`TRANSICIONES`)
  ni los endpoints `/estatus`/`/autorizar` — autorizar una requisición que ya está
  `autorizada` sigue siendo un no-op idempotente, como ya lo era. En el frontend no hizo
  falta tocar ningún componente: el botón "Autorizar →" de `RequisicionesPage.tsx` ya
  dependía de `estatus_requisicion === "pendiente"`, así que deja de aparecer para estos
  3 tipos como consecuencia directa de dónde arranca el estatus, no por un cambio de UI.
- **Pruebas:** `backend/app/tests/test_f3_03_requisiciones_pagos.py` — nuevas
  `test_pago_afiliado_nace_autorizada_sin_pasar_por_pendiente`,
  `test_pago_agencia_nace_autorizada_sin_pasar_por_pendiente`,
  `test_comision_agencia_sigue_naciendo_pendiente`; se actualizó
  `test_alta_comision_vendedor_ya_no_requiere_orden_ni_calcula_porcentaje` (esperaba
  `"pendiente"`, ahora `"autorizada"`); se refactorizó el helper interno
  `_crear_requisicion_simple()` (usado por 6 pruebas de la máquina de estados genérica)
  para usar `comision_agencia` en vez de `pago_agencia` — es el único tipo que sigue
  naciendo en `pendiente`, necesario para seguir probando el flujo completo
  `pendiente → autorizada → pagada`/`cancelada` desde cero.
- **Verificado:** backend — suite de Requisicion 32/32 verde, `ruff` limpio. Frontend —
  `tsc --noEmit`/`eslint` limpios (sin pruebas nuevas de frontend: el cambio es 100%
  backend, el frontend ya reaccionaba correctamente al estatus inicial).

### ADR-284 — Cobranza de facturas: la búsqueda cubre TODAS las columnas de la tabla

- **Estado:** aceptada · **Fecha:** 2026-11-24 (petición del usuario, con captura).
- **Disparador:** la búsqueda de "Cobranza de facturas" (ADR-281) solo cubría
  factura/anunciante/fecha de pago/fecha de aplicación. El usuario pidió que cubriera
  "todos los campos de la tabla sin excepción": también Agencia, Días cr., Fecha
  estimada, Total, Cobrado, Pendiente, Estado y Parcialidad.
- **Cambio:** `frontend/src/modules/cobranza/cobranzaFactura/pages/
  CobranzaFacturasPage.tsx` — el filtro client-side (recordatorio: esta lista NO tiene
  `q` en el backend, se amplía a 100 filas y se filtra en el cliente mientras se busca,
  limitación ya documentada desde antes de ADR-281) ahora arma un arreglo con los 12
  campos visibles de cada fila —incluyendo, para los campos formateados (fechas, moneda,
  estado), tanto el valor crudo como el formateado que se ve en pantalla— y compara el
  texto buscado contra CUALQUIERA de ellos (`Array.some`). Se agregó también "Vencida"
  como término buscable (el badge que aparece junto a la fecha estimada cuando aplica).
  Se actualizó el placeholder del buscador a "Buscar por cualquier campo de la tabla…".
  El orden (fecha estimada, luego fecha de pago del último pago, ADR-281) no se tocó —
  sigue vigente, se verificó que el `default_order_by` del backend no cambió.
- **Pruebas:** `frontend/src/modules/cobranza/__tests__/CobranzaFacturasPage.test.tsx`
  — nuevo bloque `describe("ADR-284: ...")` con 2 pruebas: una busca por agencia, días
  de crédito, fecha estimada (formato "dd-mmm-aa") y parcialidad; la otra busca por el
  estado ("Pendiente") y por un monto de fila (Cobrado), usando montos deliberadamente
  distintos entre los 2 renglones de prueba para que la búsqueda por monto identifique
  una fila sin ambigüedad. Se corrigió además el placeholder esperado en la prueba ya
  existente de ADR-281 (cambió de texto).
- **Verificado:** `tsc --noEmit`/`eslint` limpios; suite completa del módulo `cobranza`
  (`vitest run src/modules/cobranza`) 100% verde, 68 pruebas. Sin cambios de backend —
  nada que correr en `pytest`.

### ADR-285 — "Órdenes de Servicio"/"Órdenes de Transmisión"/"Verificaciones": paginación real contra el backend, quita el preload N+1 de raíz

- **Estado:** aceptada · **Fecha:** 2026-11-24 (petición del usuario, con captura).
- **Disparador:** *"tenemos un gran problema en la pantalla de Ordenes de Servicio se
  esta volviendo demasiado lenta para cargar la información de los registros en la
  lista: Lentitud en paginación a ordenes de servicio y ordenes de estación / Se trae el
  100% de los registros a pesar de tener paginación y se satura"*. La causa raíz NO era
  que el backend no soportara paginación real (`BaseRepository.list()` ya hacía
  `LIMIT`/`OFFSET` de verdad) — era que `cargarEstadoReal.ts` precargaba el sistema
  COMPLETO una sola vez al entrar al módulo (por cada `OrdenCliente`, su historial de
  comisiones; por cada `OrdenEstacion`, sus días y verificaciones — ~40 requests en
  paralelo con los volúmenes de siembra) hacia un `useReducer` global
  (`OrdenesContext`), y las pantallas de lista hacían pseudo-paginación con `.slice()`
  sobre ese arreglo ya completo en memoria. Se confirmó el alcance con el usuario en 3
  rondas de preguntas: (1) las 2 pantallas de lista, (2) TODAS las bandejas del sidebar
  (no solo esas 2), (3) también quitar el preload de raíz, no solo parchar las 2 listas.
- **Cambio — backend** (`backend/app/modules/ordenes/orden_cliente.py`,
  `orden_estacion.py`): nuevos filtros de `ListParams` —
  `OrdenCliente.listas_para_cerrar`/`activas`, `OrdenEstacion.tiene_incidencias` — para
  que las bandejas del sidebar cuenten con una consulta ligera (`page:1,size:1` + leer
  solo `.total`, mismo patrón que `useConteosFacturacion`) en vez de derivar el conteo de
  un arreglo ya cargado. `OrdenClienteRead` expone `oe_count` (resuelto en lote por
  página, sin N+1, mismo patrón que `FacturaAfiliadoService._conteo_asignaciones()`) para
  que la tabla de "Órdenes de Servicio" no necesite las OE completas de cada fila. `q` se
  extendió a más columnas (anunciante; estación/afiliado/OC de origen en OE). **Bug real
  encontrado y corregido de paso:** el `default_order_by` de ambas entidades estaba
  ASCENDENTE — el frontend lo compensaba con su propio `.sort()` (más reciente primero),
  que esta ronda le quita; sin este fix el orden visible se habría invertido en
  silencio. Ahora `created_at.desc()` en ambas.
- **Cambio — frontend, capa de datos** (`frontend/src/modules/ordenes/hooks.ts`, nuevo):
  reemplaza la dependencia de `OrdenesContext` para TODO lo de solo lectura de estas 3
  pantallas, con hooks de TanStack Query acotados a lo que cada pantalla necesita:
  `useOrdenesClientePagina`/`useOrdenesEstacionPagina` (una página real para la tabla),
  `useOrdenClienteSeleccionada`/`useOrdenEstacionSeleccionada` (la fila seleccionada,
  completa, vía `refrescarOrdenCliente`/`refrescarOrdenEstacion` — independiente de en
  qué página esté), `useOesDeLaOC`/`useIncidenciasDeLaOC`/`useHistorialComisionesOC`
  (acotados a una OC/OE, nunca el arreglo completo), `useConteosOrdenes` (las bandejas
  del sidebar, un query ligero por bandeja) y `useVerificacionesPagina` (como
  `useOrdenesEstacionPagina`, pero también trae verificaciones por fila — más caro, pero
  acotado a la página). `adapters/ordenesApi.ts` ganó las llamadas de una sola página
  (`paginaOrdenesClienteApi`/`paginaOrdenesEstacionApi`/`paginaIncidenciasApi`/
  `oesDeLaOCApi`) sin tocar las de `fetchAllPages` existentes (`cargarEstadoReal.ts` las
  sigue usando para lo que NO se migró esta ronda).
- **Cambio — pantallas:** `OrdenClienteListPage.tsx`/`OrdenEstacionListPage.tsx`/
  `VerificacionListPage.tsx` reescritas para paginar/buscar/filtrar contra el backend en
  vez de derivar sobre `state.ordenesCliente`/`state.ordenesEstacion`/`state.incidencias`
  completos; `OrdenesExplorerPage.tsx` usa `useConteosOrdenes()` para las bandejas.
  "Verificaciones" sigue reutilizando `verificacionDerivada()`/`diaVerificacion()`
  (`state/selectors.ts`) SIN CAMBIOS — solo cambia de dónde vienen los datos que
  alimentan al selector (antes el arreglo completo, ahora la página actual); el
  reordenado por `updated_at` (cuándo la OI llegó a 2.3, no por `created_at`) se quedó
  como un `.sort()` sobre la página ya traída (~20 filas), no sobre el sistema completo.
  El escrito (altas, "Clonar", "Guardar", avanzar a reales) sigue intacto en
  `OrdenesContext.tsx` — fuera de alcance de esta ronda, que es solo de lectura.
  `OrdenEstacionForm.tsx`: el balance de spots "ya asignados por otras OE de la misma OC"
  pasó de leer `state.ordenesEstacion` completo a `useOesDeLaOC(oc.id)`, acotado.
- **Cambio — causa raíz** (`frontend/src/modules/ordenes/adapters/cargarEstadoReal.ts`):
  se quitan los 2 fetches N+1 (historial de comisiones por OC, días+verificaciones por
  OE) — las 2 listas base completas (OC/OE, sin período/verificaciones) se conservan
  porque siguen siendo baratas (2 requests) y las necesitan el OC-picker de
  `OrdenEstacionForm` e `IncidenciaListPage` (ninguno de los dos migrado esta ronda; ninguno
  necesita período/verificaciones, solo folio/estación/id).
- **Pruebas:** `backend/app/tests/test_f1_03_ordenes_lectura.py` — 10 pruebas nuevas
  (`oe_count`, `q` extendido en ambas entidades, `listas_para_cerrar`, `activas`,
  `tiene_incidencias`, orden descendente por `created_at` en OC y en OE). Frontend:
  `OrdenClienteListPage.test.tsx`/`OrdenEstacionListPage.test.tsx`/
  `VerificacionListPage.test.tsx`/`OrdenEstacionForm.test.tsx` reescritos para mockear
  `adapters/ordenesApi.ts` (con filtrado `q`/`estatus` simulado, mismo criterio que el
  backend real) en vez de precargar `OrdenesProvider.initialState` con el arreglo
  completo; las pruebas de orden "más reciente primero" que ya probaba el frontend se
  dieron de baja (esa responsabilidad es ahora 100% del backend, cubierta ahí).
- **Verificado:** suite completa de backend 100% verde (`pytest app/tests`, confirmada 2
  veces — una corrida intermedia tuvo 1 falla intermitente preexistente y no relacionada,
  confirmada con `git stash`). `tsc --noEmit`/`eslint` limpios. Suite completa de
  frontend: 541/553 verde — las 12 fallas restantes son de `auth`/`seguridad`/
  `apiClient` (no tocados en esta ronda), confirmadas preexistentes con `git stash`.
  Manual: servidores de desarrollo reiniciados, `curl` contra `/api/v1/ordenes/clientes`
  y `/api/v1/ordenes/estaciones` con `page`/`size`/`listas_para_cerrar`/
  `tiene_incidencias` reales — paginación, filtros y orden descendente correctos.

### ADR-286 — Cobranza: cancelar un pago SÍ puede deshacer una orden/factura ya "cobrada", con motivo obligatorio (reemplaza el candado ciego de ADR-271)

- **Estado:** aceptada · **Fecha:** 2026-11-24 (petición del usuario, con captura e
  investigación de 2 agentes antes de implementar).
- **Disparador:** en "Pagos recibidos", cancelar un pago fallaba con *"requiere una nota
  de crédito que el sistema no maneja"* cuando alguna factura que ese pago tocó ya
  llegó a `cobrada`. El usuario lo reportó como "falla en pagos múltiples"; la
  investigación (lectura completa de `PagoClienteService.cancelar`, líneas 1226-1240 de
  entonces) confirmó que la regla de **ADR-271** bloqueaba igual para 1 o N facturas —
  un pago múltiple solo tiene más probabilidad de tocar alguna ya cobrada, al tocar más
  facturas por operación. Preguntado explícitamente, el usuario confirmó que quiere la
  **reversa completa** (deshacer aunque implique "des-cobrar"), más **motivo
  obligatorio** al cancelar (no existía: el endpoint no recibía body).
- **Por qué es seguro revertir "cobrada":** se investigó a fondo (lectura de
  `factura_agencia.py`/`factura_vendedor.py`/`factura_afiliado.py`) que
  `OrdenCliente.estatus_orden == "cobrada"` es solo un **gate de lectura** —
  `_validar_cobradas_antes_de_autorizar` (ADR-264) lo exige ANTES de poder `autorizar()`
  una `FacturaAgencia`/`FacturaVendedor`/`FacturaAfiliado`, pero NADA se dispara
  automáticamente cuando la orden llega a `cobrada`. Revertirla no deja nada huérfano,
  **salvo** que ya se haya autorizado/pagado una de esas 3 facturas de comisión con base
  en ese estado — ahí sí es un compromiso tomado que ya no se puede deshacer limpiamente,
  y es lo único que bloquea.
- **Cambio — la cascada ahora SÍ tiene reversa** (`backend/app/modules/cobranza/
  cobranza_factura.py`, `backend/app/modules/facturacion/factura_cliente.py`,
  `backend/app/modules/ordenes/orden_cliente.py`):
  - `CobranzaFacturaService.recalcular_tras_pago`: captura `estado_anterior` ANTES de
    sobreescribir `estatus_cobro`; si el anterior era `cobrada` y el nuevo ya no,
    invoca `FacturaClienteService.revertir_cobro` — mismo mecanismo de handoff (misma
    sesión, sin `commit` propio) que la cascada hacia adelante.
  - `FacturaClienteService.revertir_cobro` (nuevo, gemelo de `marcar_cobrada`): NO pasa
    por `_validar_transicion`/`TRANSICIONES` (`cobrada: set()` la marca terminal A
    PROPÓSITO para el camino hacia adelante — excepción deliberada para el camino hacia
    atrás, igual que ya hace `revertir_facturacion`). El estado anterior (`timbrada` vs
    `entregada`) se infiere de `fecha_entrega_factura` (nunca se borra una vez
    capturada). Llama `OrdenClienteService.revertir_cobro` por cada orden de la factura.
  - `OrdenClienteService.revertir_cobro` (nuevo, gemelo de `marcar_cobrada`): si está
    `cobrada`, vuelve a `facturada`; no valida nada por su cuenta (el punto de entrada
    único ya lo hizo).
  - `comisiones_comprometidas_de_orden` (nuevo, función de módulo en
    `factura_cliente.py`, importa `factura_agencia`/`factura_vendedor`/
    `factura_afiliado` de forma perezosa — evita invertir la dirección de dependencia
    F1→F2): el reverso exacto de `_validar_cobradas_antes_de_autorizar` (ADR-264) — para
    una orden, regresa qué comisiones (`agencia`/`vendedor`/`afiliado`) ya pasaron de
    `recibida`. `PagoClienteService.cancelar` la llama por cada orden distinta que el
    pago toca, ANTES de escribir cualquier fila (todo-o-nada sobre el grupo completo);
    si cualquiera regresa un bloqueo, `ConflictError` (409) con el detalle de qué orden y
    qué comisión(es).
  - `PagoCliente.motivo_cancelacion` (columna nueva, `Unicode(255)` nullable — migración
    `5782aa74d8d8`). `PagoClienteCancelarRequest` (`motivo: str`, `min_length=3`) es el
    nuevo body de `POST /pagos/{id}/cancelar`; se persiste en TODAS las filas del grupo
    cancelado. Expuesto en `PagoClienteRead`/`PagoGrupoDetalleRead`.
  - Hallazgo y fix de paso (bug preexistente, no relacionado, descubierto al generar la
    migración): `backend/migrations/env.py` no importaba `factura_vendedor` en su lista
    de modelos de F2 — `requisicion.py` (que sí tiene FK a `factura_vendedor_id`) se
    procesaba antes de que esa tabla existiera en el registro de SQLAlchemy, y
    `alembic revision --autogenerate` tronaba con `NoReferencedTableError` para
    CUALQUIER migración nueva, sin importar de qué módulo fuera. Se agregó el import
    faltante.
- **Cambio — frontend** (`frontend/src/modules/cobranza/pagoCliente/pages/
  PagosClientePage.tsx`, `frontend/src/shared/ui/ConfirmDialog.tsx`): `ConfirmDialog`
  gana `children`/`confirmDisabled` opcionales (retrocompatible, ningún uso existente se
  rompe) — "Cancelación de Pago" ahora incluye un `<textarea>` de motivo obligatorio
  (botón de confirmar deshabilitado hasta que tenga texto) y actualiza el mensaje de
  advertencia (ya no amenaza con rechazar por "COBRADA en su totalidad", ahora explica la
  regla real). El detalle del pago muestra "Motivo de cancelación" si el pago ya está
  cancelado. `pagoClienteApi.cancelar`/`useCancelarPago` mandan `motivo`; esta mutación
  ahora también invalida `K_FACTURACION_CLIENTES`/`K_ORDENES` (antes solo invalidaba su
  propio módulo, correcto cuando la cancelación nunca tocaba F1/F2 — ya no es el caso).
- **Pruebas:** `backend/app/tests/test_f3_02_cobranza_escritura.py` — 2 pruebas
  reescritas (antes esperaban 409 "ciego", ahora verifican la reversa completa en los 3
  niveles, incluida la variante `timbrada` vs `entregada` según `fecha_entrega_factura`)
  + 4 nuevas: bloqueo por comisión de agencia ya autorizada, rechazo por motivo vacío o
  ausente (422), pago "extra" sobre una ya cobrada que SÍ se permite cancelar (no cruza
  el umbral hacia abajo, la factura se queda cobrada igual), y pago múltiple con una
  sola de las N órdenes comprometida que rechaza TODO el grupo (todo-o-nada). Frontend:
  `PagosClientePage.test.tsx` actualizado (interacción con el textarea de motivo, nueva
  firma de `cancelarMutate`, aserciones del motivo mostrado).
- **Verificado:** suite completa de backend 100% verde (`pytest app/tests`). `ruff`
  limpio. `mypy` sin errores NUEVOS (los preexistentes de este archivo —desde antes de
  esta ronda— no cambian de naturaleza, solo se repite 1 vez más el mismo problema de
  anotación ya conocido, el método `list()` de la clase tapando al builtin). Frontend:
  suite de `cobranza`/`shared/ui` 100% verde (96 pruebas), `tsc --noEmit`/`eslint`
  limpios. Migración verificada con viaje redondo `downgrade`/`upgrade` sobre la BD de
  desarrollo.

### ADR-287 — Fix: las tablas de "Órdenes de Servicio"/"Órdenes de Transmisión" no se refrescaban tras guardar una edición (cabo suelto de ADR-285)

- **Estado:** aceptada · **Fecha:** 2026-11-24 (reporte del usuario).
- **Disparador:** el usuario reportó que, tras editar una `OrdenCliente` o una
  `OrdenEstacion` desde el panel de detalle y darle **Guardar**, la tabla de la lista se
  quedaba con los datos viejos — el cambio solo aparecía si se salía de la pantalla
  (Servicio/Transmisión) y se volvía a entrar.
- **Causa raíz:** ADR-285 migró la LECTURA de estas dos tablas a TanStack Query
  (`useOrdenesClientePagina`/`useOrdenesEstacionPagina`, `frontend/src/modules/ordenes/
  hooks.ts`), pero dejó intactos los 6 métodos de escritura de `OrdenesContext.tsx`
  (`crearOC`/`actualizarOC`/`crearOE`/`actualizarOE`/`avanzarAReales`/`cancelarDia`/
  `cerrarOC`), que siguen viviendo en un `useReducer` aparte. Tras guardar, esos métodos
  solo despachaban `REEMPLAZAR_OC`/`REEMPLAZAR_OE` sobre el `state` del reducer — un
  arreglo que, desde ADR-285, **ninguna tabla lee**. Ni un solo
  `queryClient.invalidateQueries` existía en todo el módulo `ordenes` (confirmado por
  grep). Al salir y volver a entrar, el componente se desmonta/remonta y la query arranca
  de cero contra el backend, por eso ahí sí se veía el dato correcto — era la única señal
  de que el problema era de invalidación, no del cálculo en sí.
- **Cambio** (`frontend/src/modules/ordenes/hooks.ts`,
  `frontend/src/modules/ordenes/state/OrdenesContext.tsx`): se exportan las query keys
  `K_OC`/`K_OE` (antes privadas del módulo) y cada uno de los 6 métodos de escritura
  invalida, tras su(s) `dispatch`, la(s) query key(s) que corresponde según qué entidad
  tocó (`K_OC` para los que afectan una `OrdenCliente`, `K_OE` para una `OrdenEstacion`,
  ambas para los que afectan las dos — p.ej. `crearOE`/`avanzarAReales`/`cancelarDia`,
  que también recalculan el balance de la OC padre). Se invalida por **prefijo**
  (`queryKey: [K_OC]`), no por key completa, para cubrir cualquier combinación de
  filtros/página sin enumerarla — mismo patrón ya usado en ADR-286 para
  `K_FACTURACION_CLIENTES`/`K_ORDENES` desde el módulo `cobranza`.
- **Pruebas:** `IncidenciaListPage.test.tsx` renderizaba `OrdenesProvider` sin
  `QueryClientProvider` (no hacía falta antes de este fix) — ahora `OrdenesProvider` usa
  `useQueryClient()` internamente, así que se le agregó el wrapper (mismo patrón que ya
  usan `OrdenClienteListPage.test.tsx`/`OrdenEstacionListPage.test.tsx`). Sin pruebas
  nuevas dedicadas: el fix es de invalidación de caché, no de lógica de negocio
  observable por unit test sin un backend real de por medio.
- **Verificado:** `tsc --noEmit`/`eslint` limpios (sin errores nuevos). Suite de
  `ordenes` 100% verde (297/297). Suite completa de frontend sin regresiones (541/553,
  mismos 12 fallos preexistentes de `auth`/`seguridad`/`apiClient`, confirmados desde
  antes de este cambio). Pendiente de confirmar manualmente contra el backend real: editar
  una Orden de Servicio y una de Transmisión y ver el cambio reflejado en la tabla sin
  salir de la pantalla.

### ADR-293 — Facturación: Notas de Crédito (captura + aplicación en Cobranza; timbrado sigue siendo manual)

- **Estado:** aceptada · **Fecha:** 2026-11-24 (petición del usuario, con captura, 2
  rondas de preguntas antes de implementar).
- **Disparador:** el usuario pidió agregar Notas de Crédito a "Facturas al cliente", con
  especificación concreta: botón en el detalle de una factura ya timbrada (solo si NO
  está "Facturado en sistema externo"); se lista como una factura más, con signo
  negativo; filtro nuevo en las pills; folio `NC-AAAA-MM-folio` capturado a mano; motivo
  de una lista fija (Devolución total/parcial, Descuento, Bonificación); método de pago
  siempre `PUE`; forma de pago heredada de la factura de origen; la factura de origen se
  marca pagada (total o parcial) y la NC cuenta como la parcialidad #1. Confirmado
  explícitamente: el timbrado sigue siendo 100% MANUAL esta ronda — no se toca el
  archivo plano del PAC (`adapter_pac_v40.py`) ni el webservice EGRID.
- **Decisión de diseño clave: NO se creó una entidad nueva.** `FacturaCliente` ya tenía
  `tipo_comprobante` (catálogo I/E/P, capturado pero muerto hacia el PAC desde que
  existe) y `FacturaClienteRelacionada` (N:N, ADR-062) — una NC es, simplemente, una
  `FacturaCliente` con `tipo_comprobante == "E"`, sin órdenes propias, relacionada con
  EXACTAMENTE 1 factura (su origen). Y, para el efecto en Cobranza: en vez de una tabla
  "NotaCreditoFactura" con su propia suma (lo que contemplaba un plan anterior), la NC se
  aplica como un **`PagoCliente` SINTÉTICO** más — columna nueva
  `PagoCliente.factura_egreso_id` (FK a la NC, `UNIQUE`) que lo identifica. Con esto:
  - `CobranzaFacturaService.importe_cobrado()`/`recalcular_tras_pago()` (parcial, total,
    cascada a `cobrada`) se reutilizan SIN TOCARLOS — ya suman `monto_aplicado` de
    cualquier `PagoCliente` `pagado`, sin importar su origen.
  - La NC ya aparece sola en "Pagos recibidos", con trazabilidad completa.
  - Cancelar la NC reutiliza COMPLETO ADR-286 (`PagoClienteService.cancelar`): valida
    comisiones comprometidas, revierte la cascada si hacía falta, motivo obligatorio.
- **Cambios — backend** (`backend/app/modules/facturacion/factura_cliente.py`,
  `backend/app/modules/cobranza/cobranza_factura.py`,
  `backend/app/modules/catalogos/constantes_sistema.py`):
  - `MotivoNotaCredito(StrEnum)` (4 valores fijos en código, CHECK a juego) +
    `motivo_nota_credito`/`tipo_relacion_sat` (columnas nuevas, nullables).
    `NUMERO_FACTURA_REGEX` acepta también `NC-AAAA-MM-folio`, sin tocar el patrón
    `FMEX|FSOIR` existente; validación cruzada (prefijo↔tipo_comprobante) vive en un
    `model_validator` de `FacturaClienteCreate` (`_valida_nota_credito`), no en la regex.
  - `FacturaClienteCreate.ordenes_ids` pasa de `Field(min_length=1)` a
    `default_factory=list` — con `tipo_comprobante == "E"` debe venir VACÍA (se valida en
    el mismo `model_validator`, junto con "exactamente 1 `facturas_relacionadas_ids`",
    motivo obligatorio y de la lista fija, y folio con el prefijo correcto). Campo nuevo
    `monto_nota_credito` (magnitud POSITIVA, UX natural — "cuánto se acredita"): nunca es
    columna, el servicio lo niega antes de persistir.
  - `FacturaClienteService._crear_nota_credito()` (nuevo método privado, `create()`
    dispatcha a él si `tipo_comprobante == "E"` en vez de enredar un `if` más en el
    método ya largo de siempre): receptor/empresa/anunciante/forma de pago heredados de
    la factura de origen (nunca de una orden — no hay orden); `metodo_pago_clave` fijo
    `PUE` ignorando el payload; período (`fecha_inicio/fin_transmision`, columnas NOT
    NULL) fijo a `fecha_factura` — valor inerte, el frontend nunca lo muestra para una
    NC.
  - CHECK constraints de `subtotal_factura`/`iva_factura`/`total_factura` (antes `>= 0`
    sin excepción) pasan a condicionales por `tipo_comprobante`
    (`CASE WHEN tipo_comprobante = 'E' THEN x <= 0 ELSE x >= 0 END`) — único cambio de
    esquema no aditivo de esta ronda, migrado con batch mode en SQLite (ver más abajo).
  - `FacturaClienteService.timbrar()`: si `tipo_comprobante == "E"`, en vez de
    `CobranzaFacturaService.crear_para_factura` (que le crearía su propia
    `CobranzaFactura`), resuelve la `CobranzaFactura` de la factura de origen y llama
    `PagoClienteService.aplicar_nota_credito(cobranza_id, monto=abs(total_factura),
    factura_egreso_id, forma_pago_clave=<heredada>, fecha_pago=fecha_timbrado,
    referencia=numero_factura, usuario)` — inserta el `PagoCliente` sintético
    (`metodo_pago_clave="PUE"`, `numero_pago="1"` FIJO — la NC siempre cuenta como la
    primera parcialidad, nunca se calcula con `_info_pagos`) y llama
    `recalcular_tras_pago` exactamente como cualquier pago nuevo.
  - `FacturaClienteService.cancelar()`: si `tipo_comprobante == "E"`, en vez de
    `eliminar_o_rechazar` (que no encuentra nada — la NC nunca tuvo su propia
    `CobranzaFactura` — y no hace nada) llama
    `PagoClienteService.revertir_nota_credito(factura_egreso_id, usuario,
    numero_factura)`, que busca el `PagoCliente` por `factura_egreso_id` y reutiliza
    `_cancelar_sin_commit` (ver siguiente punto). No-op si la NC nunca se timbró.
  - **Refactor necesario para la composición atómica:** `PagoClienteService.cancelar()`
    (ADR-286) hacía su propio `commit()` — componerlo dentro de la transacción de
    `FacturaClienteService.cancelar()` la habría cortado a la mitad. Se separó en
    `cancelar()` (público, hace `commit`, lo sigue usando el router tal cual) +
    `_cancelar_sin_commit()` (toda la lógica, sin el commit final) — `revertir_nota_credito`
    llama a la segunda.
  - `archivo_plano()`: rechaza con 409 si `tipo_comprobante not in (None, "I")` — el
    archivo plano del PAC solo sabe armar el layout de Ingreso (`adapter_pac_v40.py`
    sigue fijando `"33"` a mano, sin leer `tipo_comprobante`); se permite `None` para no
    romper facturas viejas que nunca capturaron el campo.
  - Catálogos (datos, sin migración de esquema): `UsoCFDI,G02` agregado; grupo nuevo
    `TipoRelacion` (`01`/`03`) — requirió agregar `TIPO_RELACION_SAT` al enum
    `GrupoConstante` (`constantes_sistema.py`), que SÍ necesitó migración (su CHECK
    `grupo IN (...)` es parte del esquema).
  - Migración (`d44def894ea8`): 2 columnas aditivas en `factura_cliente`, 1 columna +
    FK + UNIQUE en `pago_cliente`, y 2 CHECK constraints reescritos (`factura_cliente`
    montos, `constantes_sistema` grupo) — Alembic autogenerate NO detecta cambios de
    CONTENIDO en un CHECK ya existente, así que esas 2 partes se completaron a mano, con
    batch mode condicional por dialecto (SQLite) igual que el resto de migraciones de
    este proyecto.
- **Cambios — frontend:** `frontend/src/modules/facturacion/types.ts` (`esNotaCredito()`,
  `MotivoNotaCredito`/`MOTIVOS_NOTA_CREDITO`, campos nuevos). `format.ts`: mismo fix de
  negativos que ya tenía `cobranza/format.ts` (`Math.abs` + signo reinsertado tras el
  `$`) — duplicado a propósito, F2 no importa de F3. `FacturasClientePage.tsx`: pill
  "Notas de crédito" (filtro en cliente, mismo patrón que `pendientes_timbrar`); botón
  "+ Nota de crédito" condicionado a `timbrada && !facturado_en_sistema_externo &&
  !esNotaCredito`; detalle de una NC oculta "Órdenes relacionadas" y muestra
  "Motivo" en su lugar (la sección "Facturas relacionadas" ya existente se reutiliza
  TAL CUAL para "Factura de origen", solo cambia el título condicionalmente); "Archivo
  plano" oculto para cualquier `tipo_comprobante` que no sea `"I"`/`null`.
  **Decisión de alcance propia (no pedida explícitamente, simplificación deliberada):**
  se descartó un botón "+ Nueva nota de crédito" suelto en el header — la especificación
  del usuario ("al momento de seleccionar la factura") ya cubre el único punto de
  entrada real, y lanzarlo siempre con un origen ya conocido evita necesitar un
  buscador de "factura de origen" en el formulario.
  **`NotaCreditoForm.tsx` (componente nuevo, NO una variante de `FacturaClienteForm.tsx`):**
  al leer `FacturaClienteForm.tsx` se confirmó que está construido enteramente alrededor
  de una o varias `OrdenCliente` (`orden_id` obligatorio en su schema, subtotal/período
  derivados de ahí) — no tiene ningún "picker de órdenes" que ocultar, es la pantalla
  bandeja (`ListasParaFacturarPage.tsx`) la que elige la orden ANTES de montar el
  formulario. Retrofittear esa suposición para un caso sin orden era más invasivo que
  construir un formulario chico dedicado, así que se optó por eso: factura de origen
  fija (no editable, siempre llega del botón del detalle), monto positivo con negación
  en el backend, motivo de la lista fija, método de pago bloqueado en `PUE`, forma de
  pago heredada de solo lectura.
- **Pruebas:** `backend/app/tests/test_f2_04_notas_credito.py` (nuevo, 14 pruebas):
  validaciones de alta (ordenes_ids no vacío, facturas_relacionadas_ids ≠ 1, sin motivo,
  motivo fuera de lista, folio sin prefijo NC, monto ≤ 0, origen inexistente), herencia
  de receptor/empresa/forma de pago + negación de montos, archivo plano rechazado,
  timbrar aplica el pago sintético sin crear `CobranzaFactura` propia (parcial Y
  cascada completa a `cobrada`), cancelar revierte (con y sin haber timbrado antes).
  Frontend: `NotaCreditoForm.test.tsx` (nuevo, 3 pruebas: payload correcto, factura de
  origen fija, cancelar) + nuevo describe `"Notas de Crédito"` en
  `FacturasClientePage.test.tsx` (8 pruebas: filtro, negativo con signo, detalle
  condicional, visibilidad del botón en sus 4 variantes, flujo completo de alta).
- **Verificado:** suite completa de backend 100% verde (`pytest app/tests`). `ruff`
  limpio. `mypy` sin errores nuevos (los 15 preexistentes en los 3 archivos tocados no
  cambian de naturaleza). Frontend: suite completa 552/564 verde — las 12 fallas
  restantes son las mismas de `auth`/`seguridad`/`apiClient` ya confirmadas preexistentes
  en ADR-285/286, no relacionadas. `tsc --noEmit`/`eslint` limpios. Migración verificada
  con viaje redondo `downgrade`/`upgrade` sobre la BD de desarrollo; catálogos nuevos
  (`UsoCFDI/G02`, `TipoRelacion/01,03`) insertados a mano en la BD real de dev para
  poder probar manualmente (el CSV de referencia ya había divergido de los datos reales
  de esa BD en sesiones anteriores).
- **Corrección posterior (2026-11-26, reportado por el usuario al intentar
  `alembic upgrade head` contra la BD de desarrollo compartida en SQL Server):** el
  "viaje redondo" de arriba solo se había corrido contra SQLite — los 3 CHECK nuevos de
  `factura_cliente` (`ck_factura_cliente_subtotal`/`_iva`/`_total`) usaban
  `CASE WHEN tipo_comprobante = 'E' THEN subtotal_factura <= 0 ELSE ... END`, y SQL
  Server rechaza un operador de comparación como valor THEN/ELSE de un CASE ("Incorrect
  syntax near '<'" — un CASE solo regresa un escalar, no un predicado booleano; SQLite
  sí lo permite, sin tipo booleano real, por eso pasaba en local). Se reescribieron las
  3 condiciones como OR/AND (`(COALESCE(tipo_comprobante,'I') = 'E' AND ... <= 0) OR
  (COALESCE(tipo_comprobante,'I') <> 'E' AND ... >= 0)` — el `COALESCE` evita que la
  columna nullable propague NULL al OR exterior, que un CHECK trataría como "no
  violado"), tanto en la migración `d44def894ea8` como en el `CheckConstraint` espejo
  del modelo (`factura_cliente.py`). Mismo riesgo de familia que ADR-039/ADR-014: una
  migración que solo se corrió contra SQLite puede fallar en SQL Server real. **El
  mismo ADR-298 de abajo tenía el mismo patrón roto en un CHECK propio
  (`ck_factura_cliente_iva_calculado`) — corregido ahí al integrar esta rama.**

### ADR-298 — Facturación: Notas de Crédito — forma de pago/monto/IVA editables y archivo plano

- **Estado:** aceptada · **Fecha:** 2026-11-27 (petición del usuario, tras revisar
  manualmente ADR-293 en el navegador).
- **Disparador:** el usuario pegó un flujo de negocio de 4 pasos para Notas de Crédito
  (motivo, revisión de la factura de origen, CFDI Egreso con `tipo_relacion_sat`/
  `uso_cfdi`, "montos del descuento... ajustando proporcionalmente el IVA — Dejar el
  campo Editable") y preguntó si ya estaba implementado. Verificación punto por punto
  contra el código encontró 2 huecos reales frente a ADR-293: (1) el IVA se calculaba
  SIEMPRE como 16% exacto del monto, sin campo para capturarlo distinto; (2) no existía
  ningún "error en el monto facturado" en `MotivoNotaCredito`. El usuario, además, pidió
  por escrito 3 cambios de UI concretos: Método de pago visible mostrando `PUE` fijo (no
  editable, "para que el usuario no se confunda"); Forma de pago visible y
  **seleccionable** con default la de la factura de origen; IVA visible y **editable**
  con default el de la factura de origen. Al presentarle el plan con estos 4 puntos más
  el archivo plano (bloqueado desde ADR-293), confirmó proceder con los 4, aceptando
  explícitamente dejar `IdDoc.Tipo = "33"` sin confirmar para Egreso ("procesa el mismo
  archivo plano con el valor 33 pero lo reportas") — NO se agregó el motivo "error en el
  monto facturado" (fuera del pedido final, el usuario solo confirmó los 4 puntos
  listados arriba).
- **Cambios — backend** (`backend/app/modules/facturacion/factura_cliente.py`,
  `backend/app/integrations/timbrado/port.py`, `backend/app/integrations/timbrado/
  adapter_pac_v40.py`):
  - `FacturaClienteCreate.iva_nota_credito: Decimal | None` (magnitud POSITIVA, mismo
    criterio que `monto_nota_credito`) — opcional: si se manda, `_crear_nota_credito()`
    lo usa tal cual (negado) en vez de calcular 16% del monto; si se omite, calcula
    igual que antes de este ADR. Excluido del `model_dump()` de ambas rutas de `create()`
    (Ingreso Y Nota de Crédito) — se detectó y corrigió un `TypeError` real (faltaba
    excluirlo en la rama de Ingreso) durante la verificación de pruebas.
  - `_crear_nota_credito()` deja de forzar `forma_pago_clave=origen.forma_pago_clave` —
    ahora usa `data.forma_pago_clave` (lo que capture el formulario). `metodo_pago_clave`
    se queda igual, fijo `"PUE"`.
  - CHECK `ck_factura_cliente_iva_calculado`: gana una excepción para
    `tipo_comprobante = 'E'` (mismo criterio que ADR-290 en Agencia/Vendedor). **Bug real
    detectado por la suite completa, no por mí al escribirlo:** la primera versión usaba
    `tipo_comprobante = 'E' OR ROUND(...) = ROUND(...)` — con `tipo_comprobante` NULL
    (facturas viejas, nunca Nota de Crédito) esa comparación da NULL, y `NULL OR falso`
    es NULL, que un CHECK trata como "pasa" (lógica de 3 valores de SQL). Corregido
    ENTONCES a `CASE WHEN tipo_comprobante = 'E' THEN 1 = 1 ELSE ROUND(...) = ROUND(...)
    END` — mismo patrón que ya usaban los otros 3 CHECK condicionales de esta tabla
    (`subtotal`/`iva`/`total`, ADR-293) en ese momento.
    **Segundo bug real, detectado al integrar `main` (ver la corrección posterior de
    ADR-293 arriba): ese patrón CASE es justo el que SQL Server rechaza.** Se corrigió
    OTRA VEZ, ahora a `(COALESCE(tipo_comprobante, 'I') = 'E') OR (ROUND(...) =
    ROUND(...))` — el mismo `COALESCE`/OR que main ya usaba para los otros 3 CHECK,
    aplicado aquí porque este CHECK nació DESPUÉS del fix de main y nunca lo heredó.
    Migración `6ce951ef06bd` corregida en el mismo lugar (nunca se había aplicado a un
    SQL Server real, solo a SQLite local — mismo criterio que main usó para editar
    `d44def894ea8` en vez de agregar una migración correctiva nueva), re-aplicada sobre
    `dev_ordenes.db` antes de cerrar.
  - `DatosTimbrado` (puerto) gana `tipo_comprobante`/`tipo_relacion_sat` — el adaptador
    los usa SOLO para decidir el `TipoRelacion` de `folios_fiscales_relacionados` (ya
    existía desde ADR-062/293, reutilizado tal cual: una NC solo tiene 1 folio
    relacionado, el de su origen) y para avisar en `campos_faltantes()`.
  - `adapter_pac_v40.py::_relacionados()`: si `tipo_comprobante == "E"`, el `TipoRelacion`
    de cada fila es `tipo_relacion_sat` (01/03, lo capturado) en vez del `04` fijo
    (`_TIPO_RELACION_SUSTITUCION`) que sigue usando cualquier otro tipo de comprobante.
    Si no se capturó, se deja la columna vacía (nunca se inventa) y se reporta en
    `campos_faltantes()`.
  - `adapter_pac_v40.py::campos_faltantes()`: para `tipo_comprobante == "E"` siempre
    agrega un aviso de que `IdDoc.Tipo` se queda en `"33"` sin confirmar contra un
    ejemplo real de Egreso — decisión explícita del usuario (no bloquear, solo avisar).
  - `FacturaClienteService.archivo_plano()`: el 409 ya NO aplica a `tipo_comprobante ==
    "E"` — solo seguro para cualquier OTRO tipo (`"P"`, complemento de pago, fuera de
    alcance). El mensaje de `X-Campos-Faltantes` usa guiones simples, no em-dash (`—`):
    es un header HTTP, y Starlette lo codifica en Latin-1 — un em-dash rompía la
    respuesta completa con `UnicodeEncodeError` (detectado por la prueba de archivo
    plano, no al escribir el mensaje).
- **Cambios — frontend** (`NotaCreditoForm.tsx`): tarjeta "Factura de origen" cambia su
  fila "Forma de pago" (de solo lectura) por "Método de pago: PUE" (fijo, informativo).
  Nueva fila "Forma de pago" en la tarjeta de configuración contable/fiscal — `<select>`
  del catálogo `ConstantesSistema` grupo FormaPago (`useFormasDePago()`, mismo hook que ya
  usa `FacturaClienteForm.tsx`), precargado con `origen.forma_pago_clave`, editable.
  "Monto a acreditar" gana un segundo campo "IVA" junto al monto existente, ambos
  precargados con `origen.subtotal_factura`/`origen.iva_factura`, ambos editables.
  `FacturasClientePage.tsx`: el botón "Archivo plano" deja de ocultarse para
  `tipo_comprobante === "E"` (se sigue ocultando para cualquier otro tipo distinto de
  `"I"`/`null`).
- **Pruebas:** `test_f2_04_notas_credito.py` — 4 pruebas nuevas (forma de pago capturada
  y distinta de origen; IVA editable que no es 16% exacto; archivo plano generado con el
  TipoRelacion real y el folio de origen, reporta "IdDoc.Tipo"/"33"; archivo plano
  reporta TipoRelacion faltante si no se capturó), 1 prueba renombrada/ajustada (ya no
  afirma forma de pago heredada). Frontend: `NotaCreditoForm.test.tsx` ajustado (mock de
  `useFormasDePago`, aserciones de Método de pago fijo/Forma de pago-Monto-IVA
  precargados y editables).
- **Verificado:** suite completa de backend 100% verde tras corregir el bug del CHECK
  (`pytest app/tests`). `ruff` limpio en los 4 archivos tocados; `mypy` sin errores
  nuevos (el único en `factura_cliente.py` es preexistente, confirmado con `git stash`).
  Migración verificada con `alembic upgrade head` desde una base vacía, viaje redondo
  `downgrade`/`upgrade`, y aplicada sobre `dev_ordenes.db` (con backup previo). Frontend:
  144/144 del módulo `facturacion` verdes, `tsc --noEmit`/`eslint` limpios (las 12 fallas
  de `auth`/`seguridad`/`apiClient` son las mismas preexistentes de ADR-285/286/293, no
  relacionadas — confirmado de nuevo con `git stash`).
- **Fuera de alcance (confirmado explícitamente con el usuario):** el motivo "error en
  el monto facturado" NO se agregó a `MotivoNotaCredito` — el usuario solo pidió proceder
  con los 4 puntos de forma de pago/monto/IVA/archivo plano.
- **Corrección posterior (2026-12-02, reportado por el usuario: "traté de hacer una
  factura normal y ahora me tronó" — error 422 "Una Nota de Crédito no factura
  órdenes").** `FacturaClienteForm.tsx` (alta normal de `FacturaCliente` desde una o
  varias `OrdenCliente`, SIEMPRE manda `ordenes_ids` no vacío) exponía un selector
  libre de "Tipo de comprobante" alimentado del catálogo `ConstantesSistema` grupo
  `TipoComprobante` — que además de `I` (Ingreso) trae activo `E` (Egreso/Notas de
  Crédito, necesario para que `NotaCreditoForm.tsx` funcione). Elegir "E" ahí (algo
  posible por diseño, no solo por error de captura) viola SIEMPRE la regla del backend
  "una Nota de Crédito no factura órdenes", porque este formulario nunca puede mandar
  `ordenes_ids` vacío. **Fix:** se quita el selector de este formulario — una factura
  creada desde orden(es) siempre es `tipo_comprobante: "I"`, fijo en el envío (mismo
  criterio que `NotaCreditoForm.tsx` ya usa para fijar `"E"` sin ofrecerlo a elegir: la
  Nota de Crédito se da de alta aparte, sin orden, desde el detalle de la factura que
  se va a acreditar). Nota aparte para el usuario: en su base de datos local había
  además una clave `P` ("Pago · complementos de pago") activa en ese mismo catálogo —
  no viene de ningún seed ni migración del repo, probablemente capturada a mano
  mientras se probaba el Complemento de Pago (ADR-301); no es necesaria para nada del
  código actual y puede desactivarse si ya no se usa, pero no se tocó aquí al ser dato
  de su ambiente, no del código. **Verificado:** `tsc --noEmit`/`eslint` limpios,
  152/152 en `src/modules/facturacion` (ninguna prueba cubría antes este selector, así
  que no se rompió ninguna).

### ADR-295 — Facturación/Notas de Crédito: "Número de factura" propone el siguiente consecutivo, sigue editable

- **Estado:** aceptada · **Fecha:** 2026-11-27 (petición del usuario, tras levantar la
  app y revisar ADR-298 en el navegador).
- **Disparador:** 2 capturas de pantalla mostrando el campo "Número de factura" vacío
  tanto en "Nueva factura" como en "Nota de crédito", con el usuario escribiendo a mano y
  equivocándose de formato (`"FME"` → error de validación). Pidió que, para **todas** las
  facturas, notas de crédito y "complementos de pago" (confirmado explícitamente que
  éste último NO existe todavía como entidad, fuera de alcance), el sistema PROPONGA el
  siguiente número disponible, pero el campo se quede editable. Para Facturación
  específicamente: "el que manda es FSOIR" — calcular el último FSOIR registrado y
  proponer el siguiente; si el usuario prefiere FMEX, lo escribe a mano.
- **Decisión de diseño: mismo criterio que `OrdenCliente._siguiente_folio()`
  (ADR-237/254/275), no uno nuevo.** Correlativo GLOBAL (nunca reinicia por mes/año, el
  `AAAA-MM` de una NC es solo la etiqueta del momento), sin padding, escaneando TODOS los
  `numero_factura` existentes (cualquier estado, incluidas canceladas — un número usado
  nunca se reutiliza). Se reutiliza también el patrón de "ruta estática antes que
  `/{item_id}`" ya establecido por `/existe-numero-factura`.
- **Cambios — backend** (`backend/app/modules/facturacion/factura_cliente.py`): sin
  migración, sin cambios de esquema — es pura sugerencia de UI.
  - `_FSOIR_RE`/`_NC_RE` (regex nuevas, junto a `NUMERO_FACTURA_REGEX`).
  - `FacturaClienteService.siguiente_numero_factura(tipo_comprobante: str) -> str`:
    escanea `FacturaCliente.numero_factura`, toma el máximo consecutivo del patrón que
    corresponda (`FSOIR-` para Ingreso, `NC-AAAA-MM-` para Nota de Crédito, ignorando
    deliberadamente los `FMEX-...` existentes al calcular el de Ingreso) y propone
    `+1` (`NC-<año-mes de HOY>-<n+1>` o `FSOIR-<n+1>`).
  - `GET /facturacion/clientes/siguiente-numero-factura?tipo_comprobante=I|E` (ruta
    estática, mismo criterio que `/existe-numero-factura`) → `{"numero_factura": str}`.
- **Cambios — frontend** (`FacturaClienteForm.tsx`, `NotaCreditoForm.tsx`):
  `useSiguienteNumeroFactura(tipoComprobante)` (hook nuevo en `hooks.ts`, TanStack Query
  sin `staleTime` — refresca en cada montaje del formulario) + `useEffect` que llama
  `setValue("numero_factura", sugerencia)` SOLO si el campo seguía vacío
  (`!getValues("numero_factura")`) — nunca pisa lo que el usuario ya esté tecleando. El
  `<input>` no cambia de ningún otro modo: sigue siendo 100% editable, validación y
  formato de siempre.
- **Pruebas:** `test_f2_02_facturacion_escritura.py` — 3 pruebas nuevas (`FSOIR-1` con la
  BD vacía y `FSOIR-8` tras crear `FSOIR-7`; un `FMEX-9999` no afecta la sugerencia de
  FSOIR; `NC-<año-mes de hoy>-1` vacío y `NC-<año-mes de hoy>-42` tras una NC vieja con
  folio `NC-2026-01-41` — prueba el correlativo GLOBAL, no reinicia por mes). Frontend:
  `NotaCreditoForm.test.tsx` ajustado (mock de `useSiguienteNumeroFactura`, nueva
  aserción de que el campo llega precargado y aun así es editable).
- **Verificado:** suite completa de backend 100% verde (`pytest app/tests`). `ruff`
  limpio; `mypy` sin errores nuevos (el único en `factura_cliente.py` sigue siendo el
  mismo preexistente, confirmado antes en ADR-298). Frontend: 144/144 del módulo
  `facturacion` verdes, `tsc --noEmit`/`eslint` limpios.

### ADR-296 — "Registrar respuesta del timbrado": despliega la serie, precarga folio/fecha/certificado al cargar el XML ya timbrado

- **Estado:** aceptada · **Fecha:** 2026-11-27 (petición del usuario, con captura,
  reportado como "bug nuevo" al revisar "Registrar respuesta del timbrado").
- **Disparador:** captura de pantalla de "Registrar respuesta del timbrado" + 2
  puntos: (1) debe desplegarse el número de SERIE de la factura; (2) "para toda la
  captura de timbrado (FACTURA, NOTA DE CREDITO, PAGO PARCIAL aún no existe)", al
  cargar el XML debe precargar los datos del formulario (UUID, fecha del timbrado,
  certificado) — "y los campos que ya llena esos déjalos así" (no tocar nada de lo que
  ya funciona: subida real a almacenamiento, botón Descargar/Ver, checkbox "Facturado
  en sistema externo").
- **Decisión de diseño: 2 problemas distintos, 2 soluciones de tamaño distinto.**
  - **(1) "Serie de la factura"** resultó ser el PREFIJO del propio `numero_factura`
    ("NC-2026-11-04" → "NC") — el mismo dato que ya calcula
    `_serie_desde_numero()` en el backend para el archivo plano (ADR-060 bis). Se
    resolvió 100% en el FRONTEND (`numeroFactura.split("-")[0]`, ya es un prop del
    componente): sin ida y vuelta al servidor, sin endpoint nuevo.
  - **(2) Autocompletar desde el XML** necesitó un parser nuevo: el que YA existe
    (`app/integrations/facturas_proveedor/parser.py`, ADR-290) lee
    `Comprobante/@SubTotal` de una factura de PROVEEDOR (Agencia/Vendedor/Afiliado) —
    dato completamente distinto al que pide este ADR, que es el complemento
    `TimbreFiscalDigital` (UUID/FechaTimbrado/NoCertificadoSAT) que el PAC AGREGA al
    CFDI al timbrarlo. Mismo patrón "lectura pura de archivo, sin servicio detrás"
    (skill `integraciones-externas`), pero un parser y un endpoint nuevos.
- **Cambios — backend:**
  - `app/integrations/timbrado/lector_respuesta.py` (nuevo):
    `parsear_timbre_fiscal(contenido: bytes) -> ResultadoLecturaTimbre` — busca el nodo
    `TimbreFiscalDigital` por NOMBRE LOCAL (no por el URI exacto del namespace: el SAT
    tiene más de una versión de ese namespace) dentro de `Comprobante/Complemento`;
    `ok=False` (nunca una excepción) si el XML no es CFDI, no tiene Complemento, o el
    TFD no trae `UUID`/`FechaTimbrado` legibles — el usuario siempre puede seguir
    capturando a mano. Re-exportado desde `app/integrations/timbrado/__init__.py`.
  - `POST /facturacion/clientes/cfdi-timbrado/leer` (`factura_cliente.py`, ruta
    ESTÁTICA, `facturacion:editar`) — mismo criterio que `POST /facturacion/cfdi/leer`
    (ADR-290): `leer_adjunto()` + el parser nuevo, responde SIEMPRE 200.
- **Cambios — frontend:**
  - `AdjuntoFacturaInput.tsx` gana una prop HERMANA de `onArchivoXmlLeido` (la de
    ADR-290):  `onArchivoXmlLeidoTimbre` — misma lógica (lectura EN PARALELO a la
    subida, nunca la bloquea), pero llama `cfdiTimbradoApi.leer()` en vez de
    `cfdiApi.leer()`. Ningún llamador pasa las 2 props a la vez.
  - `RegistrarTimbradoForm.tsx`: despliega "Serie <strong>{serieFactura}</strong>" en
    el `cat-sub`; pasa `onArchivoXmlLeidoTimbre` al `AdjuntoFacturaInput` del campo
    XML (el de PDF no cambia). A diferencia de ADR-295 (una SUGERENCIA que no pisa lo
    ya escrito), aquí el XML es la fuente de verdad del timbrado: `onXmlTimbreLeido`
    SIEMPRE sobreescribe folio/fecha/certificado cuando la lectura es `ok: true` —
    decisión explícita, consistente con que el usuario cargó el XML precisamente para
    que esos 3 datos manden. Aplica igual a Factura y Nota de Crédito (mismo
    componente); "Complemento de Pago" queda fuera porque esa entidad no existe todavía.
- **Pruebas:** `test_f2_06_lectura_timbre.py` (nuevo, 9 pruebas: parser puro contra el
  mismo XML de ejemplo que ya usa `test_facturas_proveedor_cfdi.py` —
  `docs/referencias/cfdi_ejemplo_prueba.xml`, que ya traía su propio Complemento/TFD de
  prueba — más los casos `ok: false`; endpoint de punta a punta, incluido el 403 sin
  permiso). Frontend: `AdjuntoFacturaInput.test.tsx` (+4 pruebas, mismo patrón que las
  de `onArchivoXmlLeido`) y `RegistrarTimbradoForm.test.tsx` (nuevo, 3 pruebas: serie
  desplegada, precarga de los 3 campos, y que `ok: false` no los toca).
- **Verificado:** suite completa de backend 100% verde (`pytest app/tests`). `ruff`
  limpio; `mypy` sin errores nuevos. Frontend: 151/151 del módulo `facturacion` verdes
  (144 + 7 nuevas), `tsc --noEmit`/`eslint` limpios.

### ADR-297 — Notas de Crédito "de Timbrada hacia adelante" + Requisición de Devolución al cliente

- **Estado:** aceptada · **Fecha:** 2026-11-27 (petición del usuario, 3 capturas de
  pantalla + texto pegado, al revisar manualmente ADR-298/295/296 en la aplicación).
- **Disparador:** el usuario pidió, de una vez, 4 cosas relacionadas con Notas de
  Crédito y Requisiciones: (1) la factura de origen de una NC debe estar "de Timbrada
  hacia adelante"; (2) qué le pasa a esa factura — "si está pagada no pasa nada, así se
  queda; si está pendiente de pago se da como pagada"; (3) revisar el mensaje de
  "Cancelación de Pago" porque ya no debe decir lo que decía; (4) agregar un tipo
  "Devolución" en Requisiciones, con "todos los demás campos los de la Nota de
  Crédito". Investigación previa (sin tocar código) confirmó que HOY no existía
  ningún candado: se podía dar de alta una NC contra una factura de origen en
  CUALQUIER estado (hasta `cancelada`), y timbrarla contra una `CobranzaFactura` ya
  `cobrada` la sobre-acreditaba en silencio (`importe_pendiente_cobro` quedaba
  negativo, sin aviso ni bloqueo) — ese es el bug real detrás de los puntos 1 y 2. El
  punto 3 se resolvió con `AskUserQuestion` (4 opciones): el usuario eligió agregar una
  frase aparte al mensaje existente, sin tocar el resto.
- **Decisión de diseño:**
  - **Validación de alta:** `_crear_nota_credito()` rechaza (**400**) si
    `origen.estado_facturacion` no es `timbrada`/`entregada`/`cobrada`.
  - **Al timbrar:** si `CobranzaFactura.estatus_cobro` de origen YA es `cobrada`, en vez
    de `PagoClienteService.aplicar_nota_credito()` (el pago sintético de siempre) se
    llama `RequisicionService.crear_devolucion_desde_nota_credito()` — la
    `CobranzaFactura` de origen no se toca ("así se queda"). Si NO estaba `cobrada`,
    sigue exactamente el camino de ADR-293 (puede cascadear a `cobrada` — "se da como
    pagada").
  - **Requisición `devolucion` (5º tipo):** NO se modeló como entidad nueva — mismo
    criterio que las Notas de Crédito mismas (ADR-293: "no se modeló como entidad
    nueva"). 2 columnas aditivas (`factura_cliente_id`, `razon_social_cliente`); las
    demás FKs quedan `null`, mismo patrón que YA tenía `comision_agencia` (sin factura
    de proveedor relacionada) — por lo que la máquina de estados genérica
    (`transicionar`/`_revertir_factura_relacionada`/`_cerrar_factura_relacionada`) la
    soporta SIN ningún cambio de código, solo agregando el valor al enum. Nunca se da
    de alta por el endpoint público (`RequisicionCreate` no la valida): construcción
    directa, mismo criterio que `aplicar_nota_credito` construye su `PagoCliente`.
  - **Cancelación simétrica:** al cancelar la NC, se cancela en cascada su Requisición
    `devolucion` (si `pendiente`/`autorizada`; si `pagada`, no se toca — mismo
    criterio de "lo ya pagado no se toca" de todo este mecanismo desde ADR-292).
    Requirió el MISMO refactor que ADR-293 hizo en `PagoClienteService`: `transicionar()`
    hacía su propio `commit()`, así que se separó en `transicionar()` (público, commit)
    + `_transicionar_sin_commit()` (toda la lógica, sin commit) para poder componerla
    dentro de la transacción de `FacturaClienteService.cancelar()`.
- **Cambios — backend:**
  - `backend/app/modules/facturacion/factura_cliente.py`: validación de estado en
    `_crear_nota_credito()`; `timbrar()` rama por `cobranza_origen.estatus_cobro`;
    `cancelar()` cascada-cancela la Requisición `devolucion` ligada.
  - `backend/app/modules/cobranza/requisicion.py`: `TipoRequisicion.DEVOLUCION`
    ("devolucion"); columnas `factura_cliente_id`/`razon_social_cliente`;
    `RequisicionRead` las expone; `_enriquecer_folios()` resuelve
    `folio_factura_origen` vía `FacturaCliente.numero_factura` para este tipo;
    `transicionar()`/`_transicionar_sin_commit()` (refactor); método nuevo
    `crear_devolucion_desde_nota_credito()`.
  - Migración `662d28ca5580`: 2 columnas aditivas + FK a `factura_cliente` + CHECK
    `ck_requisicion_tipo` reescrito (autogenerate no detecta contenido de CHECK,
    mismo motivo que migraciones anteriores) — batch mode condicional en SQLite.
- **Cambios — frontend:**
  - `frontend/src/modules/cobranza/types.ts`: `"devolucion"` en `TIPOS_REQUISICION`/
    `TIPO_REQUISICION_LABEL` ("Devolución"); `factura_cliente_id`/`razon_social_cliente`
    en `Requisicion`.
  - `frontend/src/modules/cobranza/format.ts`: `badgeTipoRequisicion` gana el caso
    `devolucion` → `b-green` (color libre, no usado por ningún otro tipo).
  - `frontend/src/modules/cobranza/requisicion/pages/RequisicionesPage.tsx`:
    `beneficiario()`/`origen()` ganan la rama `devolucion` (`razon_social_cliente`/
    `folio_factura_origen` — este último YA resuelto por el backend, sin necesitar
    ningún catálogo nuevo en el cliente). Sin botón de alta ni filtro dedicado (fuera
    de lo pedido): aparece en "Todas" con sus datos.
  - "+ Nota de crédito" (`FacturasClientePage.tsx`): **sin cambios** — ya calculaba
    `timbrada` como `["timbrada","entregada","cobrada"].includes(estado)` desde antes
    de este ADR (se verificó leyendo el código: el hueco real estaba en el backend,
    no en este botón).
  - Diálogo "Cancelación de Pago" (`PagosClientePage.tsx`, Cobranza): frase nueva
    explicando que un pago de NC a una factura ya cobrada no aplica ahí (se cancela
    la Requisición de Devolución desde Requisiciones) — texto elegido por el usuario
    entre 4 opciones. Diálogo "Cancelar factura" (`FacturasClientePage.tsx`): frase
    análoga, solo para Notas de Crédito (`esNotaCredito`).
- **Pruebas:** `test_f2_04_notas_credito.py` (+5): rechaza origen no timbrada, acepta
  origen `entregada`, timbrar sobre origen `cobrada` crea la Requisición (sin
  `PagoCliente`, `CobranzaFactura` intacta), cancelar la NC cancela la Requisición en
  cascada, cancelar la NC NO toca una Requisición ya `pagada`. Frontend:
  `RequisicionesPage.test.tsx` (+1, beneficiario/origen/badge de `devolucion`); 2
  fixtures de prueba (`CobranzaExplorerPage.test.tsx`/`RequisicionesPage.test.tsx`)
  actualizados con los 2 campos nuevos del tipo `Requisicion`.
- **Verificado:** suite completa de backend 100% verde (`pytest app/tests`), incluida
  la corrección de un test de ADR-295 que creaba una NC contra una factura `preparada`
  (ya no pasaba con la validación nueva — se corrigió timbrando esa factura primero,
  no relajando la regla). `ruff` limpio; `mypy` sin errores nuevos. Migración
  verificada con `alembic upgrade head` desde una base vacía, viaje redondo
  `downgrade`/`upgrade`, y aplicada sobre `dev_ordenes.db` (con backup previo).
  Frontend: 216/216 de `cobranza`+`facturacion` verdes, `tsc --noEmit`/`eslint`
  limpios.

### ADR-288 — Fix: "Pendientes de asignar"/"Pendientes de verificar" no cargaban (vocabulario v5 enviado tal cual al backend); se quita el letrero "Filtro activo" de Órdenes de Servicio

- **Estado:** aceptada · **Fecha:** 2026-11-25 (reporte del usuario, con capturas de
  pantalla).
- **Disparador:** en "Órdenes de Transmisión", las vistas operativas del sidebar
  "Pendientes de asignar" y "Pendientes de verificar" (y, al probarlo, también las pills
  "2.1 Asignadas"/"2.2 Programados" del toolbar) mostraban la tabla vacía con
  "No se pudieron cargar las órdenes de transmisión." El usuario también pidió quitar el
  letrero ámbar "🔎 Filtro activo: ..." de "Órdenes de Servicio" (vistas "Listas para
  cerrar"/"Listas para facturar") por describir el filtro en términos técnicos que no le
  hacían sentido ("2.3 (reales conciliados)", "estado 3").
- **Causa raíz (bug de carga):** `OrdenEstacion.estatus` existe en DOS vocabularios
  distintos en el frontend — el real del backend (`EstatusOrdenEstacion`, spec:
  `borrador`/`asignada`/`en_transmision`/`en_revision`/`cerrada`/`cancelada`,
  `backend/app/modules/ordenes/orden_estacion.py:171`) y el "v5" que usa esta pantalla
  para pintar (`EstadoOI`: `asignada_afiliado`/`programados_conciliados`/
  `reales_conciliados`, traducido por `estatusOEDesdeApi` en
  `frontend/src/modules/ordenes/adapters/vocabulario.ts`). `OrdenEstacionListPage.tsx`
  mandaba el valor v5 de la pill (`filtro`) **tal cual** como query param `estatus` al
  endpoint real (`GET /ordenes/estaciones`), que lo valida contra el enum spec y rechaza
  cualquier otro valor con 422 — eso disparaba `lista.isError`. La pill "Todas" (sin
  filtro) y "2.3 Reales"/Verificaciones no se veían afectadas: "Todas" no manda
  `estatus`, y `useVerificacionesPagina` ya fuerza el valor spec correcto (`"cerrada"`)
  a mano, sin pasar por `filtro`. Los conteos del sidebar (`useConteosOrdenes`) tampoco
  se veían afectados — ya usaban los valores spec correctos de forma literal
  (`"asignada"`/`"en_transmision"`), por eso los contadores sí mostraban el número
  correcto aunque la tabla no cargara. No había ninguna prueba que ejercitara
  `filtroInicial` con un valor distinto de `"todas"` — por eso ADR-285 no lo atrapó.
- **Cambio (bug de carga):** se agrega `estatusOEHaciaApi` en `vocabulario.ts` — inverso
  documentado de `estatusOEDesdeApi` para los 3 valores que `EstadoOI` puede tomar (no
  hace falta más: la pantalla no tiene pill para `borrador`/`en_revision`/`cancelada`).
  `OrdenEstacionListPage.tsx` lo usa al armar `filtros.estatus` en vez de mandar `filtro`
  crudo.
- **Cambio (letrero):** se quita por completo el bloque del letrero "Filtro activo"
  (JSX, `FILTRO_DESCRIPCION`, `filtroDescripcion`) y la prop `onQuitarFiltroInicial` (ya
  sin uso) de `OrdenClienteListPage.tsx`/`OrdenesExplorerPage.tsx`. La pill ya activa en
  el `CatalogToolbar` (p.ej. "Listas para cerrar" resaltada en verde) sigue comunicando
  qué filtro está aplicado, y el usuario puede quitarlo con la pill "Todas" — no hacía
  falta un segundo control para lo mismo.
- **No se tocó base de datos ni backend:** el fix es 100% frontend (un mapeo de
  vocabulario y un letrero de UI); no hay migración ni cambio de esquema.
- **Pruebas:** 2 nuevas en `OrdenEstacionListPage.test.tsx` — con `filtroInicial`
  `"asignada_afiliado"` el mock de `paginaOrdenesEstacionApi` recibe `estatus: "asignada"`
  (no `"asignada_afiliado"`); al hacer clic en la pill "2.2 Programados" recibe
  `estatus: "en_transmision"`. Sin pruebas nuevas por el letrero quitado (ninguna prueba
  existente lo ejercitaba).
- **Verificado:** `tsc --noEmit`/`eslint` limpios (sin errores nuevos). Suite de
  `ordenes` 100% verde (299/299, incluye las 2 nuevas).

### ADR-289 — Fix: encabezados de "Órdenes de Servicio" mal rotulados ("Producto / Marca" mostraba Marca/Campaña; "Campaña" mostraba el Periodo)

- **Estado:** aceptada · **Fecha:** 2026-11-25 (reporte del usuario, con captura de
  pantalla y análisis propio correcto).
- **Disparador:** el usuario notó que, en la tabla de "Órdenes de Servicio", la columna
  rotulada "PRODUCTO / MARCA" en realidad despliega Marca y Campaña, y la columna
  rotulada "CAMPAÑA" en realidad despliega el Periodo (rango de fechas). El mismo
  problema ya existía en el panel de detalle ("Marca / Producto" / "Campaña").
- **Causa raíz:** no es un bug de datos — es un rótulo que quedó desactualizado.
  `OrdenCliente.producto` (texto libre) hace tiempo dejó de significar "producto" y pasó
  a ser la **descripción de la campaña** — el propio formulario
  (`OrdenClienteForm.tsx:799`) ya lo rotula "Campaña" con placeholder "Descripción de la
  campaña anunciada", y los comentarios de `types.ts:70/198` ya lo documentaban así —
  pero el encabezado de la tabla y la etiqueta del panel de detalle nunca se
  actualizaron y seguían diciendo "Producto". De forma similar, `fecha_inicio_campania`/
  `fecha_fin_campania` son el **periodo** de la campaña (mismo concepto que ya se rotula
  "Periodo" en "Órdenes de Transmisión", `OrdenEstacionListPage.tsx`) — la spec no tiene
  un campo de "nombre de campaña" separado de ese periodo; llamarlo "Campaña" a secas
  hacía parecer que faltaba un nombre que, de hecho, nunca existió.
- **Cambio** (solo rótulos, mismos datos/mismos campos de siempre):
  - `OrdenClienteListPage.tsx`: encabezados `"Producto / Marca"` → `"Marca / Campaña"`,
    `"Campaña"` → `"Periodo"`.
  - `OrdenClienteDetailPanel.tsx`: etiquetas `"Marca / Producto"` → `"Marca / Campaña"`,
    `"Campaña"` → `"Periodo"`.
- **No se tocó base de datos ni backend:** el fix es 100% de texto de UI; los campos
  (`producto`, `fecha_inicio_campania`, `fecha_fin_campania`) no cambiaron de nombre ni
  de tipo.
- **Pruebas:** ninguna prueba existente asertaba el texto viejo de estos rótulos
  (confirmado con grep antes del cambio) — sin pruebas nuevas dedicadas, es un cambio de
  copy sin lógica que ejercitar.
- **Verificado:** `tsc --noEmit`/`eslint` limpios. Suite de `ordenes` 100% verde
  (299/299, sin cambios de conteo — ningún test dependía de estos textos).

### ADR-290 — Facturación: carga de XML (CFDI) en Agencia/Vendedor/Afiliado precarga Subtotal/IVA, editables; se quita el CHECK de IVA=16% exacto

- **Estado:** aceptada · **Fecha:** 2026-11-25 (petición del usuario, con XML de prueba
  propio). Rama `fix/facturacion-correcciones-f2`.
- **Disparador:** el usuario pidió que, al cargar el XML de una factura de Agencia,
  Vendedor o Afiliado, el sistema lo lea y precargue Subtotal/IVA — quedando
  **editables** después, igual que ya funcionaba en `FacturaAfiliado`. Confirmado por
  investigación: "Cargar XML" en los 3 formularios solo subía el archivo a
  almacenamiento (`AdjuntoFacturaInput.tsx` → `adjuntosFacturacionApi.subir`); ningún
  punto del sistema leía su contenido.
- **Estado previo de Agencia/Vendedor (ADR-239/240):** Subtotal/IVA/Total eran **100%
  calculados** (suma de la comisión de cada orden elegida × su propio %, IVA a la tasa
  central) — decisión deliberada ("no se captura Subtotal manual, se vuelve un campo
  calculado"), reforzada con un CHECK en la base
  (`ck_factura_agencia_iva_tasa`/`ck_factura_vendedor_iva_tasa`:
  `ROUND(iva,2) = ROUND(monto*0.16,2)`). Esta ronda la REVIERTE PARCIALMENTE: el
  cálculo sigue existiendo como **default y referencia visible**, pero ahora se puede
  **capturar/precargar manualmente** (confirmado con el usuario, con 4 preguntas antes
  de programar: sí quitar el CHECK de 16%, sí mantener la comisión calculada como
  referencia, sí XML sintético para pruebas — no datos reales de un tercero —, RFC
  contra catálogo fuera de esta ronda).
- **Nuevo integration (skill `integraciones-externas`):**
  `backend/app/integrations/facturas_proveedor/parser.py` — `parsear_cfdi(bytes) ->
  ResultadoLecturaCfdi` (dataclass `ok/motivo/subtotal/iva/total/rfc_emisor/folio`),
  stdlib `xml.etree.ElementTree`, soporta namespace CFDI 3.3 y 4.0. El IVA se lee de
  `Comprobante/Impuestos/@TotalImpuestosTrasladados` (no se suman `Traslado` por
  concepto a mano: un CFDI puede traer otros impuestos como IEPS mezclados). Un XML
  malformado o que no sea CFDI nunca lanza excepción — regresa `ok=False` con `motivo`
  legible (el usuario siempre puede seguir capturando a mano).
- **Endpoint nuevo:** `POST /facturacion/cfdi/leer` (`backend/app/modules/facturacion/
  cfdi.py`) — multipart `archivo`, permiso `costos:editar`. SEPARADO del router
  genérico de adjuntos (`adjuntos.py`/`build_adjuntos_router`, compartido entre
  ordenes/facturación/cobranza — no se le acopla lógica de un solo módulo) y también
  independiente del almacenamiento: lee el archivo directo, sin depender de que ya se
  haya subido. Responde SIEMPRE 200 (`{ok, subtotal?, iva?, total?, rfc_emisor?,
  motivo?}`) — nunca bloquea la carga del archivo.
- **`factura_agencia.py`/`factura_vendedor.py` (mismo cambio en ambos):** `Create`/
  `Update` ganan `monto_factura_*`/`iva_factura_*` opcionales (`model_validator`: ambos
  o ninguno). Si vienen explícitos, GANAN sobre el cálculo de comisión
  (`_totales_o_override`); si no, cae al cálculo de siempre (compatibilidad hacia
  atrás total — nadie que no mande los campos nuevos nota el cambio).
- **Migración:** `d9e1f3a5b7c9` quita `ck_factura_agencia_iva_tasa`/
  `ck_factura_vendedor_iva_tasa` (SQLite vía `batch_alter_table`, SQL Server directo).
  `ck_..._total_suma` (`total = monto + iva`) se conserva en ambas tablas: sigue siendo
  válido venga el IVA de donde venga. **Nota de bitácora:** al aplicar esta migración
  se encontró que `dev_ordenes.db` tenía su `alembic_version` apuntando a una revisión
  de OTRA rama (`feature/NotasDeCredito`, trabajada antes en el mismo checkout) que no
  existe en esta rama — confirmado que el esquema real ya traía esas columnas
  adicionales de forma inofensiva (aditivas, no referenciadas por los modelos de esta
  rama); se corrigió con `alembic stamp --purge` al `down_revision` correcto de esta
  rama y luego `upgrade head`, SIN perder ningún dato (confirmado antes/después:
  mismas 1,122 OrdenCliente, mismas OE de prueba recién creadas).
- **Frontend:** `AdjuntoFacturaInput.tsx` gana prop opcional `onArchivoXmlLeido` —
  SOLO para el slot de XML (`!esPdf`), llama `cfdiApi.leer(archivo)` EN PARALELO a la
  subida normal (independiente, un fallo no la tumba). `FacturaAfiliadoForm.tsx`: ya
  tenía Subtotal/IVA editables, solo se conecta el `setValue` tras la lectura.
  `FacturaAgenciaForm.tsx`/`FacturaVendedorForm.tsx`: Subtotal/IVA pasan de `<div>`
  calculado de solo lectura a `<input>` registrado en RHF; se precargan con el cálculo
  en vivo de comisión MIENTRAS el usuario no los haya tocado a mano ni cargado un XML
  (bandera `tocado`, mismo criterio que la bandera "sobrescrito" de
  `OrdenClienteForm.tsx` para % de comisión); al EDITAR arrancan "tocados" desde el
  montaje (el valor ya guardado manda, no se recalcula solo porque cambien las
  órdenes — mismo criterio que `FacturaAfiliadoForm`). La comisión calculada se sigue
  mostrando como texto de referencia junto al campo.
- **XML de prueba:** `docs/referencias/cfdi_ejemplo_prueba.xml` — CFDI 4.0 **sintético**
  (RFC/razón social/folio inventados, sin relación con ningún contribuyente real),
  Subtotal $957.00 / IVA $153.12 / Total $1,110.12, para probar el parser y la carga
  en pantalla sin exponer datos reales de nadie.
- **Pruebas:** backend — `test_facturas_proveedor_cfdi.py` (parser puro + endpoint,
  8 pruebas, incluye XML malformado/no-CFDI/sin impuestos/permiso); 8 nuevas en
  `test_f2_02_facturacion_escritura.py` (override persiste sin el 16% exacto, ambos o
  ninguno se rechaza con 422, editar solo Subtotal/IVA sin tocar órdenes, no-regresión
  sin override). Frontend — nuevas en `AdjuntoFacturaInput.test.tsx` (5, cubre
  `onArchivoXmlLeido` en sus variantes) y en los 3 `*Form.test.tsx` (carga de XML
  precarga y sigue editable); las pruebas existentes de Agencia/Vendedor que asumían
  Subtotal como texto de solo lectura se migraron a `getByDisplayValue` (ya no
  `getByText`, el campo ahora es un input).
- **Verificado:** backend `pytest app/tests` completo 100% verde; `ruff` limpio en los
  archivos tocados (mypy limpio en los 2 archivos nuevos; los `error: ... Service.list
  is not valid as a type` en `factura_agencia.py`/`factura_vendedor.py` son
  preexistentes, confirmados con `git stash` antes de este cambio — no son
  regresión). Frontend `tsc --noEmit`/`eslint` limpios; suite de `facturacion` 100%
  verde (133/133). Manual: `curl` contra el backend real con el XML de prueba — `{"ok":
  true, "subtotal": "957.00", "iva": "153.12", ...}`.
- **Fuera de alcance de esta ronda (confirmado con el usuario):** validar el RFC del
  emisor del XML contra el catálogo de Agencia/Afiliado/Vendedor (el parser ya lo
  extrae, para cuando se aborde); lectura/autofill desde el PDF (el usuario pidió
  explícitamente "solo es con la carga del xml no del pdf").

### ADR-291 — Fix de UI: quita el letrero "Sugerido, editable" de "Monto de la requisición" (desalineaba el bloque "Generar requisición de pago")

- **Estado:** aceptada · **Fecha:** 2026-11-25 (reporte del usuario, con captura).
- **Disparador:** en el detalle de una factura autorizada (Agencia/Vendedor/Afiliado —
  las 3 comparten `RequisicionInlineForm.tsx`, ADR-282), el campo "Monto de la
  requisición" llevaba `<FieldTag origin="catalogo" text="Sugerido, editable" />` — un
  texto largo dentro de un componente pensado para etiquetas de una palabra
  ("Catálogo", "Calculado"). El texto se envolvía en 2 líneas ("SUGERIDO," / "EDITABLE"),
  lo que empujaba el input hacia abajo y lo desalineaba contra "Número de OC (SAP)" en
  la misma fila de 2 columnas (`.r2`).
- **Cambio:** se quita el `<FieldTag>` por completo — el título queda en un solo
  renglón ("Monto de la requisición") y los 2 inputs de la fila vuelven a alinearse
  (mismo criterio en los 3 formularios, al ser un único componente compartido).
- **No se tocó base de datos ni backend:** es un cambio de UI puro.
- **Verificado:** `tsc --noEmit`/`eslint` limpios. Suite de `FacturasAgenciaPage`/
  `FacturasVendedorPage`/`FacturasAfiliadoPage` 100% verde (30/30) — ninguna prueba
  dependía de ese texto.

### ADR-292 — Cascada de reversión al cancelar (pago del cliente, factura del cliente,
requisición al proveedor) — unifica y reemplaza los bloqueos "ciegos" de ADR-047/271

- **Estado:** aceptada · **Fecha:** 2026-11-25 (lote grande de bugs reportados por el
  usuario, con capturas, sobre el ciclo completo de cancelaciones).
- **Disparador:** el usuario probó cancelar en los 3 niveles (pago del cliente →
  factura del cliente → requisición al proveedor) y encontró que cada uno se bloqueaba
  por lo que pasó río abajo, en vez de revertir lo que todavía se podía revertir:
  - `PagoClienteService.cancelar` rechazaba con 409 si `comisiones_comprometidas_de_orden`
    (`factura_cliente.py`) encontraba una `FacturaAgencia`/`FacturaVendedor`/
    `FacturaAfiliado` `autorizada` **o** `pagada` para alguna orden del pago — además el
    mensaje interpolaba el UUID crudo de la orden, no un folio legible.
  - `FacturaClienteService.cancelar` (vía `CobranzaFacturaService.eliminar_o_rechazar`)
    rechazaba con 400 "requeriría una nota de crédito" si la `CobranzaFactura` ya tenía
    `importe_cobrado > 0` — el mismo espíritu de bloqueo, un nivel arriba.
  - `Requisicion.TRANSICIONES` dejaba `pagada` como **terminal** (`set()` vacío): una
    requisición ya pagada no se podía cancelar aunque el pago a proveedor nunca se
    hubiera hecho en la práctica (dato de prueba, error de captura, etc.).
  - Ninguna cancelación de `Requisicion` (ni siquiera la ya posible `autorizada→
    cancelada`) revertía la `FacturaAfiliado`/`FacturaAgencia`/`FacturaVendedor` ligada:
    quedaba huérfana, `autorizada`, sin requisición, y el combo "Buscar y agregar" de
    esa pantalla seguía excluyendo sus órdenes (ninguna fila se borraba de
    `FacturaXOrden`).
- **Decisión (confirmada con el usuario, 3 preguntas antes de programar):** cancelar
  SIEMPRE se permite y **revierte en cascada** todo lo que todavía sea reversible;
  nunca toca dinero que ya salió o entró. Un solo mecanismo, reusado en los 2 niveles:
  1. **`Requisicion.transicionar()` hacia `cancelada`** (desde `pendiente`, `autorizada`
     — ya existían — o la nueva `pagada`): si la requisición tiene una
     `factura_afiliado_id`/`factura_agencia_id`/`factura_vendedor_id`, llama un método
     nuevo "tonto" (mismo estilo que `revertir_facturacion`/`revertir_cobro`: sin
     validar, sin `commit` propio) en el servicio F2 correspondiente —
     `revertir_a_recibida(factura_id)` — que pone `estatus_factura_* = recibida` y
     **borra** todas sus filas `FacturaXOrden`/asignaciones (la factura queda vacía y
     vuelve a ser editable/reusable; sus montos NO se tocan, quedan como registro
     histórico). Desde `pagada`, `motivo` es **obligatorio** (422 claro si falta); desde
     `pendiente`/`autorizada` sigue opcional, sin cambiar ese flujo existente. Se
     persiste en `Requisicion.motivo_cancelacion` (columna nueva).
  2. **`PagoClienteService.cancelar`** ya NO rechaza por comisiones comprometidas: por
     cada orden afectada, si su `FacturaAgencia`/`FacturaVendedor`/`FacturaAfiliado`
     tiene una `Requisicion` **autorizada** ligada, la cancela en cascada (reusa el
     mecanismo del punto 1, que ya revierte la factura y vacía sus órdenes); si está
     **pagada**, no se toca (dinero que ya salió).
  3. **`FacturaClienteService.cancelar`** (vía `CobranzaFacturaService.
     eliminar_o_rechazar`) ya NO rechaza por `importe_cobrado > 0`: cancela en cascada
     TODOS los `PagoCliente` activos de esa `CobranzaFactura` (agrupados por
     `pago_multiple_id` para no cancelar 2 veces el mismo grupo), reusando el punto 2
     completo — incluida su propia cascada de Requisiciones. La `CobranzaFactura` solo
     se borra si queda sin ninguna fila `PagoCliente` (activa o cancelada); si quedó con
     filas canceladas por la cascada, se deja (rastro de auditoría, evita violar la FK).
     `motivo` ahora es **obligatorio** en este endpoint también (antes no se pedía
     porque la cancelación "simple" nunca tocaba un cobro). Se persiste en
     `FacturaCliente.motivo_cancelacion` (columna nueva).
  4. `OrdenClienteService.revertir_facturacion`: se quita el `raise` cuando
     `estatus_orden == cobrada` — para entonces la orden ya se revirtió desde `cobrada`
     hacia abajo por la cascada del punto 3, así que este `raise` ya casi no se
     alcanza; se quita por si queda algún camino residual (prueba sintética que fuerza
     el estado a mano sin pasar por la cascada real).
- **Simplificación encontrada en el diseño:** no hizo falta tocar los combos "Buscar y
  agregar" de Agencia/Vendedor/Afiliado (`factura_agencia.py`/`factura_vendedor.py`/
  `factura_afiliado.py`) ni unirlos contra `Requisicion`: como cancelar SIEMPRE vacía
  las filas `FacturaXOrden` de la factura revertida, el query existente (que ya excluye
  una orden solo por tener una fila en esa tabla puente) vuelve a ofrecerla sin ningún
  cambio.
- **Decisión de UI (confirmada con el usuario):** el botón **"+ Nueva comisión de
  agencia"** de `RequisicionesPage.tsx` (única vía para dar de alta una `Requisicion`
  tipo `comision_agencia`, sin factura de origen) se **quita sin reemplazo** — ya no se
  usa. Se borró también `RequisicionForm.tsx` (el formulario de alta libre, sin otro
  consumidor). El endpoint `POST /cobranza/requisiciones` sigue aceptando ese tipo (no
  se tocó el backend): solo desapareció el único camino de UI que lo alcanzaba.
  Nuevo botón **"Cancelar Pago a Proveedor"**, visible SOLO si
  `estatus_requisicion === "pagada"` — mismo patrón de `ConfirmDialog` + textarea de
  motivo obligatorio que ADR-286 ya estableció para "Cancelar pago"; llama al mismo
  `POST /{id}/estatus` con `{estatus: "cancelada", motivo}`. El `ConfirmDialog` de
  "Cancelar factura" (`FacturasClientePage.tsx`) gana el mismo patrón de motivo
  obligatorio.
- **Nueva columna "Órdenes" en Requisiciones** (pedido explícito): `RequisicionRead`
  gana `ordenes_folios: str | None` — folios de las órdenes relacionadas, separados por
  coma, resueltos en lote por página (`_enriquecer_ordenes()`, mismo patrón por lote que
  `_enriquecer_folios()`: una query por tabla puente — `FacturaAgenciaOrden`/
  `FacturaVendedorOrden`/`FacturaAfiliadoOrden` — más `orden_id` directo para
  `comision_agencia`). La búsqueda (`q`) de `RequisicionRepository._apply_filters` gana
  4 `EXISTS` correlacionados más (uno por tipo + el directo) contra
  `OrdenCliente.folio_orden`/`OrdenEstacion.folio_orden_estacion`, mismo criterio ya
  usado ahí para folio/beneficiario.
- **El mensaje de "en amarillo sale el UUID interno, debería salir el OS/OT"** queda
  resuelto por eliminación: ese mensaje pertenecía al bloqueo de
  `comisiones_comprometidas_de_orden` que este ADR quita por completo (ya no hay nada
  que bloquear, por lo tanto ya no hay mensaje que corregir).
- **Migración:** `e2f4a6b8c0d2` agrega `factura_cliente.motivo_cancelacion` y
  `requisicion.motivo_cancelacion` (`Unicode(255)`, nullable). Round-trip
  `upgrade`/`downgrade`/`upgrade` verificado sobre copia de `dev_ordenes.db`.
- **Verificado:** backend `pytest app/tests` completo 100% verde (incluye casos nuevos:
  cancelar un pago con comisión `autorizada` → éxito + `Requisicion` cancelada +
  factura de proveedor vuelve a `recibida` sin órdenes; con comisión `pagada` → éxito,
  esa `Requisicion` NO se toca; pago múltiple con alguna factura ya cobrada → éxito,
  reversa completa; factura con pagos ya recibidos → éxito, cascada completa;
  `Requisicion.transicionar` a `cancelada` desde `pagada` sin `motivo` → 422, con
  `motivo` → éxito; combo "Buscar y agregar" vuelve a ofrecer una orden cuya única
  factura/requisición se canceló). `ruff`/`mypy` limpios en los archivos tocados (los
  `error: ... Service.list is not valid as a type` y el `dict(Sequence[Row[...]])`
  `arg-type` son preexistentes, confirmados con `git stash` antes de este cambio — no
  son regresión). Frontend `tsc --noEmit`/`eslint` limpios; suites de `cobranza` y
  `facturacion` 100% verdes (197/197).
- **Corrección posterior (2026-12-02, reportado por el usuario con captura): al cancelar
  una requisición ("Cancelar Pago a Proveedor") el motivo capturado no aparecía en
  ningún lado del detalle.** El backend ya lo persistía y lo exponía
  (`RequisicionRead.motivo_cancelacion`, `requisicion.py:287`) — faltaba mostrarlo en el
  panel de detalle del frontend (`RequisicionesPage.tsx`), mismo patrón que
  `PagoCliente.motivo_cancelacion` ya tenía en `PagosClientePage.tsx` (ADR-286). **Fix:**
  nueva sección "Motivo de cancelación" (solo si no es null) justo debajo de las
  tarjetas Monto/Estado/Fecha pago. **Verificado:** 2 pruebas nuevas en
  `RequisicionesPage.test.tsx` (se muestra con motivo capturado; no aparece la sección
  si es null), 15/15 en ese archivo, `tsc`/`eslint` limpios.
- **Corrección posterior (2026-12-02, reportado por el usuario: "le da autorizar y
  luego generar requisición, pero ahí marca error" — después de cancelar un "Pago a
  Proveedor").** La factura revierte a `recibida` y queda vacía (como diseñó este
  ADR, justo para poder reusarse), pero al reasignar/reautorizar esa MISMA factura y
  tratar de generarle una Requisicion nueva, seguía rechazando con 409 "ya tiene una
  requisición registrada" — porque `_validar_factura_disponible()` y los 3 combos
  `facturas_*_disponibles()` (`requisicion.py`) contaban CUALQUIER `Requisicion` ligada
  a esa factura, incluida la que se acababa de **cancelar**. El usuario lo diagnosticó
  correctamente: "debe ser una requisición que no esté cancelada". **Fix:** las 4
  consultas (`_validar_factura_disponible` + `facturas_afiliado_disponibles`/
  `facturas_agencia_disponibles`/`facturas_vendedor_disponibles`) ahora excluyen
  `Requisicion.estatus_requisicion == "cancelada"` al decidir si una factura "ya está
  usada". **Verificado:** nueva prueba en `test_f3_03_requisiciones_pagos.py`
  (cancelar un Pago a Proveedor, reautorizar la misma factura, confirmar que reaparece
  en el combo `facturas-afiliado-disponibles` y que generarle una Requisicion nueva da
  201 — confirmado que la prueba SÍ falla sin el fix, vía `git stash`), 41/41 en ese
  archivo, suite completa de backend en verde, `ruff` limpio, `mypy` sin errores nuevos
  (11 preexistentes, confirmados sin cambio).

### ADR-294 — F4 Reportes: `PeriodoResultados` no se persiste; módulo 100% de solo lectura, agregado en SQL

- **Estado:** aceptada · **Fecha:** 2026-11-26 (cierre de F4, al completar la Tanda 3 —
  Dashboard operativo). Formaliza una decisión tomada desde el inicio de F4 (Tanda 1) y
  documentada mientras tanto solo en la ficha del módulo
  (`docs/modulos/f4-reportes/f4-reportes.md`), tal como esa ficha ya anunciaba desde su
  primera versión ("ADR a escribir").
- **Contexto:** la especificación BD v2 modela `PeriodoResultados` como una entidad
  persistida — un registro por mes con los totales ya calculados del Estado de
  resultados (snapshot). F4 fue aprobada explícitamente **sin** cierre de período ni
  snapshots (decisión 5 de la ficha, confirmada con el equipo antes de programar): el
  usuario quería ver el P&L y los 3 dashboards **en vivo**, siempre recalculados sobre
  F1–F3, nunca una foto congelada que pudiera desincronizarse de los datos reales si
  una orden/factura/pago se corrige después.
- **Decisión:** `PeriodoResultados` **no se crea como tabla**. Los 4 endpoints de
  `GET /api/v1/reportes/*` (`estado-resultados`, `comercial`, `cobranza`, `operativo`)
  calculan sus cifras en cada request, agregando directamente sobre las tablas de
  F1–F3 (`OrdenCliente`/`OrdenEstacion`/`OrdenEstacionDia`/`Verificacion`/`Incidencia`,
  `FacturaCliente`/`FacturaAfiliado`/`FacturaAgencia`/`FacturaVendedor`,
  `CobranzaFactura`/`PagoCliente`/`Requisicion`/`CostoAdicional`). Consecuencias
  directas de esta decisión, ya implementadas en las 3 tandas:
  - **Sin migración en todo F4** (confirmado en cada tanda): el módulo
    `backend/app/modules/reportes/` no tiene `models.py` — solo `schemas.py`
    (DTOs de lectura), `repository.py` (consultas `SELECT`/`GROUP BY` puras, nunca
    `INSERT`/`UPDATE`), `service.py` (fórmulas/ventanas de fecha) y `router.py`.
  - **Toda aritmética de dinero vive en el service, nunca en SQL** (ADR-039): el
    repository regresa filas crudas (p.ej. `FilaProrrateable`, `FilaCumplimientoEstacion`)
    y el service calcula con `Decimal`/`ROUND_HALF_UP`, para que una consulta SQL
    manual en SSMS pueda reproducir el mismo número exacto al validar.
  - **"Agregar en SQL, nunca N+1"** (decisión 10 de la ficha): toda cifra por
    renglón/estación/afiliado es un `GROUP BY` del repository, nunca un bucle en
    Python por fila de negocio — explícitamente CONTRASTA con
    `CobranzaFacturaService.adeudo_vencido` (ADR-277), que el Dashboard de cobranza
    NO reutiliza por ser fila-por-fila.
  - **4 claves RBAC separadas** (`reportes_financiero`/`_comercial`/`_cobranza`/
    `_operativo`, ADR-044), las 4 agregadas de una sola vez desde la Tanda 1 aunque
    sus endpoints llegaran después — Admin nunca se lista (ADR-040, superusuario).
  - **Exportación transversal** (`app/shared/exportacion.py`, no en el módulo): única
    utilidad `.xlsx`/`.csv` para las 4 vistas, con neutralización de
    CSV/formula-injection (ADR-025).
  - **`PhaseEntry.visibleParaArea`** (nuevo campo opcional en `phaseRegistry.ts`,
    frontend): F4 es la primera fase que oculta su tarjeta/entrada de menú por
    completo (no "Próximamente") para un área sin ningún permiso `reportes_*` — ver
    `docs/modulos/transversal/dashboard-navegacion.md`.
- **Alternativa descartada:** persistir `PeriodoResultados` con un job de cierre
  mensual (fiel a la spec v2). Se descartó porque el usuario explícitamente no pidió
  cierre/reapertura de periodos para esta fase, y un snapshot requeriría un mecanismo
  de invalidación/recálculo cada vez que F1–F3 corrigen un dato ya cerrado — complejidad
  no pedida. Si el negocio pide después un cierre formal (auditable, inmutable), se
  reabre como alcance nuevo, no como ajuste de esta fase.
- **Verificado:** las 3 tandas de F4 pasaron sin ninguna migración Alembic generada;
  `pytest app/tests/test_f4_*.py` (41 pruebas) compara cada renglón/KPI contra consultas
  SQL independientes escritas a mano, no copiadas del repository — ver
  `f4-Reportes-Plan-completo.md` y la ficha del módulo para el detalle completo de
  reglas y fórmulas por vista.

### ADR-299 — `pago_cliente.factura_egreso_id`: índice único FILTRADO, no UNIQUE de columna

- **Estado:** aceptada · **Fecha:** 2026-11-30 (bug real reportado por el usuario:
  "Pagar Múltiples Facturas de la Agencia" tronaba con "Ocurrió un error interno" al
  registrar el pago).
- **Disparador:** el log del backend mostró
  `IntegrityError: Violation of UNIQUE KEY constraint 'uq_pago_cliente_factura_egreso'.
  Cannot insert duplicate key ... The duplicate key value is (<NULL>)` al hacer
  `db.flush()` del SEGUNDO renglón de un pago múltiple normal (ninguno de los dos era
  una Nota de Crédito). `factura_egreso_id` (ADR-293) se había definido con
  `unique=True` a nivel de columna — un UNIQUE constraint liso. SQL Server, a
  diferencia de SQLite, trata NULL como un valor más para un UNIQUE constraint: solo
  admite UN NULL en toda la columna. Como el 99% de los pagos son normales
  (`factura_egreso_id IS NULL`, NO son el pago sintético de una NC), el SEGUNDO pago
  normal que se intentara insertar —de cualquier tipo, individual o múltiple— ya
  rompía. Por eso las 41+ pruebas con pytest (SQLite) nunca lo detectaron: SQLite sí
  permite varios NULLs en una columna UNIQUE.
- **Decisión:** reemplazar el UNIQUE de columna por un **índice único FILTRADO**
  (`WHERE factura_egreso_id IS NOT NULL`), mismo patrón ya usado en
  `uq_factura_cliente_orden_vigente` (F2). Dentro de los pagos sintéticos de Notas de
  Crédito sigue exigiendo unicidad (una NC nunca se aplica dos veces — la regla que la
  columna quería proteger), pero deja de contar los `NULL` de cualquier pago normal.
- **Cambios:**
  - `backend/app/modules/cobranza/cobranza_factura.py`: `PagoCliente.factura_egreso_id`
    pierde `unique=True`; se agrega `Index("uq_pago_cliente_factura_egreso",
    "factura_egreso_id", unique=True, mssql_where=..., sqlite_where=...)` en
    `__table_args__`.
  - Migración `b6f3d5964f94`: dropea el UNIQUE viejo (batch mode en SQLite) y crea el
    índice filtrado con `op.create_index(..., mssql_where=..., sqlite_where=...)`.
- **Verificado:** `alembic upgrade head` contra la BD de desarrollo (SQL Server real);
  confirmado por consulta directa a `sys.indexes`/`sys.tables` que el índice quedó con
  `filter_definition = '([factura_egreso_id] IS NOT NULL)'`; suite completa de pytest
  en verde (incluye el viaje redondo `downgrade`/`upgrade` de la última migración sobre
  SQLite, `test_migraciones_sqlite.py`).

### ADR-300 — Homologación de Agencia/Vendedor/Afiliado: recepción de facturas de proveedor

- **Estado:** aceptada · **Fecha:** 2026-12-01 (petición del usuario, con capturas de
  pantalla de las 3 pantallas: diferencias de etiqueta y de comportamiento entre
  Agencia/Vendedor/Afiliado que no tenían ninguna razón de negocio para existir).
- **Contexto:** las 3 pantallas de recepción de factura de proveedor
  (`FacturaAgenciaForm`/`FacturaVendedorForm`/`FacturaAfiliadoForm`) habían evolucionado
  cada una por su lado (ADR-079/239/240 para Agencia-Vendedor, otro historial para
  Afiliado) y divergían en textos y en qué tan completo era el resumen de totales de la
  sección "Asignación a órdenes...", sin que la spec exigiera esa diferencia.
- **Cambios (frontend, los 3 módulos):**
  1. Botón de lista "+ Nueva factura" → **"Recibir factura"**
     (`FacturasAgenciaPage.tsx`/`FacturasVendedorPage.tsx`/`FacturasAfiliadoPage.tsx`).
  2. El combo de folio (antes "Folio externo" en Agencia/Vendedor, "Folio de la
     emisora" en Afiliado) dice en los 3 **"Folio de la factura"** — el nombre del
     campo en el payload no cambia, solo la etiqueta visible.
  3. Autocarga del XML (`onArchivoXmlLeido`): además de Subtotal/IVA (ya existía),
     ahora también precarga **folio y fecha** del CFDI en los 3 formularios.
  4. Nuevo componente compartido `facturacion/components/TableroTotalesAsignacion.tsx`
     — reemplaza el resumen de totales de la sección "Asignación a órdenes..." en los
     3 forms con 4 tarjetas: Subtotal/IVA/Total asignados (de las órdenes/OE elegidas)
     y Diferencia contra el Total de la factura capturado arriba (verde si cuadra,
     rojo si no). Antes Agencia/Vendedor no tenían ningún resumen ahí y Afiliado solo
     tenía 2 tarjetas ("Asignado"/"Sin asignar", solo de Subtotal).
     - Agencia/Vendedor: Subtotal/IVA asignados = la comisión calculada de cada orden
       elegida + IVA al 16% (mismo cálculo que ya hacían, ahora también mostrado aquí).
     - Afiliado: cada OE solo trae su propio Subtotal (`importe_emisora`), sin IVA
       propio por fila — decisión del usuario (confirmada antes de programar): el IVA
       asignado se **prorratea** proporcional al Subtotal asignado vs. el Subtotal
       capturado de la factura completa (`ivaAsignado = ivaCapturado * (asignado /
       subtotalCapturado)`).
  5. Etiquetas de la sección "Asignación a órdenes...": se quita la etiqueta visual
     "Derivado" (`FieldTag origin="derivado"`) y el texto genérico "Folio de la Orden
     Interna" pasa a ser explícito según el tipo de proveedor: Afiliado → **"Folio de
     la Orden de Transmisión (OT)"**; Agencia/Vendedor → **"Folio de la Orden de
     Servicio (OS)"**.
  6. Al guardar (los 3 forms): si el Total de la factura capturado no coincide con el
     Total asignado (`Math.abs(diferencia) >= 0.01`), aparece un `ConfirmDialog`
     ("Los totales no cuadran") en vez de guardar directo — "Guardar de todos modos"
     procede; "Seguir editando" solo cierra el diálogo, deja el formulario abierto tal
     como estaba. Validación 100% de frontend (el backend nunca exigió que cuadraran).
- **Cambios (backend):** `parsear_cfdi` (`app/integrations/facturas_proveedor/parser.py`)
  ahora también extrae `Comprobante/@Fecha` (nuevo campo `fecha: date | None` en
  `ResultadoLecturaCfdi`); `LecturaCfdiRead`/endpoint `POST /facturacion/cfdi/leer`
  (`app/modules/facturacion/cfdi.py`) lo expone como `fecha: str | None` (ISO, solo la
  parte de fecha — el `dateTime` del CFDI no trae zona horaria relevante para esto).
- **Verificado:** backend — `pytest app/tests/test_facturas_proveedor_cfdi.py` (8/8,
  incluye la fecha nueva), `ruff`/`mypy` limpios en los archivos tocados, suite completa
  en verde. Frontend — `tsc --noEmit`/`eslint` limpios; 151 pruebas en verde en
  `src/modules/facturacion` (actualizadas las que asumían el resumen de 2
  tarjetas/etiquetas viejas o un guardado directo sin diálogo de confirmación).
- **Corrección posterior (2026-12-01, reportado por el usuario con captura): la
  Diferencia del tablero perdía un centavo por residuo de punto flotante.** Caso real:
  Subtotal/IVA capturados 957.00/153.12, una sola OE de Afiliado asignada por 576.00 —
  el IVA prorrateado (`153.12 * 576/957`) y la Diferencia resultante dejan un residuo de
  JS (`92.160000000000004`, `441.9599999999999` en vez de `92.16`/`441.96` exactos);
  como `fmtMoneda` TRUNCA el string a propósito (asume un `Decimal` ya limpio que viene
  del backend, no un cálculo de punto flotante hecho en el propio frontend — ver su
  docstring), el residuo se mostraba truncado como "$441.95", un centavo de menos.
  Afecta por igual a Agencia/Vendedor (`comisionTotal`/`ivaPreview` = suma/producto de
  flotantes) aunque no se reportó ahí. **Fix:** nuevo `round2()` en
  `facturacion/format.ts` (SÍ redondea, a diferencia de `fmtMoneda`) aplicado a todo
  valor calculado en JS antes de convertirlo a string en los 3 forms (`asignado`/
  `ivaAsignado`/`totalAsignado`/`diferenciaAsignacion`/`totalPreview` en Afiliado;
  `comisionTotal`/`ivaPreview`/`totalAsignado`/`diferenciaAsignacion`/`totalPreview` en
  Agencia/Vendedor) — los montos que YA llegan como string del backend (`comision`/
  `importe_emisora` de cada orden, antes de sumarlos) no lo necesitan, solo los
  resultados de sumas/productos/divisiones hechos aquí. Prueba de regresión nueva en
  `FacturaAfiliadoForm.test.tsx` que reproduce el caso EXACTO reportado (576.00 asignado
  contra 957.00/153.12 capturados → Diferencia "$441.96", confirmada que falla sin el
  fix). 152 pruebas en verde en `src/modules/facturacion`, `tsc`/`eslint` limpios.
- **Corrección posterior #2 (2026-12-02, reportado por el usuario con captura): la
  comisión de Agencia/Vendedor YA incluye IVA — el tablero le sumaba 16% encima, de
  más.** `comision_calculada = OrdenCliente.total * porcentaje_comision / 100`
  (`factura_agencia.py:161`) — "Total de la orden" YA trae el IVA del cliente incluido,
  así que la comisión resultante TAMBIÉN. El form (desde antes de ADR-300, ADR-239/240)
  trataba esa comisión como Subtotal LIMPIO y le sumaba 16% encima
  (`ivaPreview = comisionTotal * 0.16`), inflando el Total asignado por encima de lo que
  de verdad suman las órdenes elegidas — el caso del usuario: comisión $313.20, el
  tablero mostraba Total $363.31 en vez de los mismos $313.20 de la orden. Confirmado
  con el usuario antes de programar (no se asumió): la comisión es un monto YA CON IVA,
  hay que desglosarla al revés. **Fix:** en Agencia y Vendedor,
  `subtotalAsignado = comisionTotal / 1.16`, `ivaPreview = comisionTotal - subtotalAsignado`,
  `totalAsignado = comisionTotal` (tal cual, ya no se le suma `ivaPreview` otra vez — eso
  lo hubiera contado doble). El `useEffect` que precarga Subtotal/IVA capturados
  (mientras no esté `tocado`) ahora usa `subtotalAsignado`/`ivaPreview` en vez de
  `comisionTotal`/el viejo `ivaPreview`. Afiliado no se toca (su IVA ya se prorratea
  distinto, sin relación con este cálculo). **Verificado:** 7 pruebas actualizadas entre
  `FacturaAgenciaForm.test.tsx`/`FacturaVendedorForm.test.tsx` (nuevos valores
  Subtotal/IVA desglosados, nuevo conteo de coincidencias de texto — el "Total
  CALCULADO" de arriba ahora SÍ reconstruye exacto la comisión cuando nada se tocó a
  mano, antes no coincidía) + 2 en `FacturasAgenciaPage.test.tsx`/
  `FacturasVendedorPage.test.tsx` (datos de edición guardados con el criterio viejo ya
  no cuadran contra el nuevo → aparece el diálogo de confirmación, que antes no se
  disparaba ahí). 152 pruebas en verde en `src/modules/facturacion`, `tsc`/`eslint`
  limpios.
- **Corrección posterior #3 (2026-12-02, reportado por el usuario con captura: "sigue
  sin cuadrar" en Afiliado después de la corrección #1): el IVA de Afiliado se
  prorrateaba cuando en realidad YA existe el dato real.** Al investigar por qué el
  ejemplo del usuario (una sola OE de $562.90, factura capturada 957.00/153.12) seguía
  dando una Diferencia de $457.16, se encontró que `OrdenEstacion` (F1) YA persiste
  `iva_emisora`/`total_emisora` por cada Orden de Estación —
  `iva_emisora = importe_emisora * IVA_RATE` (`orden_estacion.py:1914`), siempre
  exactamente 16% — y que el tipo `OrdenEstacionFacturableAfiliado` del combo YA los
  expone. El prorrateo de la corrección anterior (ADR-300, texto original) partía de una
  premisa incorrecta ("cada OE solo trae su Subtotal, sin IVA propio") descubierta
  durante la investigación previa a ADR-300 — nunca se verificó contra el modelo real de
  F1, solo contra el tipo LOCAL del form (`OrdenSeleccionada`), que en efecto no
  guardaba el IVA de la OE (aunque el dato SÍ venía en la respuesta del combo). Prorratear
  contra el Subtotal/IVA capturados además era conceptualmente incorrecto: si la factura
  del afiliado trae retenciones (IVA real distinto al 16%, caso que el propio hint del
  formulario ya advertía), el prorrateo distorsionaba el monto real de las órdenes en vez
  de dejar que la Diferencia detectara ese desajuste de verdad. **Fix:**
  `ivaAsignado = round2(asignado * 0.16)` directo (matemáticamente idéntico a sumar el
  `iva_emisora` real de cada OE elegida, porque ese 16% es fijo por diseño del backend) —
  ya no se consulta el Subtotal/IVA capturados para este cálculo, solo para la
  Diferencia final. **Verificado:** 5 pruebas actualizadas en `FacturaAfiliadoForm.
  test.tsx` (nuevos valores IVA/Total — ahora coinciden exacto con `iva_emisora`/
  `total_emisora` de los fixtures OE_A/OE_B; nuevo conteo de coincidencias de texto; 2
  de ellas ahora necesitan capturar también el IVA real para que la Diferencia dé 0,
  antes bastaba el Subtotal porque el IVA se prorrateaba solo). 152 pruebas en verde en
  `src/modules/facturacion`, `tsc`/`eslint` limpios.
- **Corrección posterior #4 (2026-12-02, confirmado con el usuario tras revisar la
  captura anterior): Afiliado ahora SÍ auto-llena Subtotal/IVA desde las OE elegidas,
  igual que Agencia/Vendedor.** El usuario interpretó la corrección #3 como "sigue sin
  desmenuzar el costo" porque, al seleccionar una OE, el tablero de abajo sí calculaba
  bien (Subtotal/IVA/Total de esa OE), pero el "Total CALCULADO" de arriba se quedaba en
  $0.00 — Afiliado nunca auto-llenaba el Subtotal/IVA capturado desde las OE elegidas
  (diseño original: "con varias OE no habría un solo monto que copiar"). Confirmado con
  el usuario antes de programar (pregunta explícita, no se asumió): sí quiere el mismo
  auto-llenado que Agencia/Vendedor. **Fix:** mismo patrón `tocado`/`marcarTocado` que
  Agencia/Vendedor — mientras no se edite a mano ni se cargue el XML, Subtotal/IVA
  siguen el cálculo en vivo (`asignado`/`ivaAsignado`, el mismo 16% real de la
  corrección #3); en cuanto se toca cualquiera de los 2, o se carga el XML real del
  afiliado, ese valor manda (sigue editable, puede traer retenciones/exentos — nunca se
  fuerza al 16%). Al editar arranca "tocado" desde el montaje, igual que Agencia/
  Vendedor. **Verificado:** 1 prueba reescrita en `FacturaAfiliadoForm.test.tsx` (antes
  probaba expresamente que NO auto-llenaba; ahora prueba que sí, con los valores reales
  285,600.00/45,696.00), 27 pruebas en verde entre `FacturaAfiliadoForm.test.tsx`/
  `FacturasAfiliadoPage.test.tsx`, 152 en verde en todo `src/modules/facturacion`,
  `tsc`/`eslint` limpios.
- **Investigación cerrada sin cambio de código (2026-12-02):** el usuario, tras la
  corrección #4, reportó con captura que el reparto de una OE de $1,334.00 "está mal" —
  esperaba que $1,334.00 se tratara como Total (con IVA) y se desglosara hacia abajo
  (como se hizo en la corrección #2 para Agencia/Vendedor), no que se le sumara 16%
  encima para llegar a un Total mayor ($1,547.44). Se investigó si el caso era análogo
  al de Agencia/Vendedor: la comisión de Agencia/Vendedor sale de
  `OrdenCliente.total * % / 100` (`total` del cliente, confirmado CON IVA) — por eso
  SÍ había que desglosarla. En cambio `OrdenEstacion.importe_estacion` sale de
  `spots_facturables * precio_spot` (`orden_estacion.py:1910/2098/2343`), una tarifa por
  spot, NO del Total de ninguna orden. Se confirmó con el usuario (pregunta explícita)
  que `precio_spot` se captura SIN IVA, igual que `OrdenCliente.precio_unitario` — por lo
  tanto `importe_estacion`/`importe_emisora` SÍ son Subtotal limpio por diseño, y
  sumarles 16% para llegar a `iva_emisora`/`total_emisora` (F1) es correcto. Conclusión:
  el caso NO es análogo al de Agencia/Vendedor — la pantalla de Afiliado (correcciones
  #3/#4) ya calcula bien; no se tocó ni F1 (`orden_estacion.py`) ni el form de Afiliado.
  Se deja este registro para no reabrir la misma duda en una sesión futura.
- **Corrección posterior #5 (2026-12-02, reportado por el usuario con captura: "por
  consistencia debe estar con IVA").** Esta sí era una inconsistencia real, pero en
  OTRA pantalla: el **detalle** de Facturas de Afiliado (`FacturasAfiliadoPage.tsx`,
  sección "Asignación a órdenes estación", NO el form de alta/edición que corrigieron
  #3/#4) mostraba en cada renglón el `monto_asignado` de la OE TAL CUAL — que es una
  porción del SUBTOTAL (así reconcilia correctamente contra `monto_factura_afiliado`,
  el Subtotal capturado, en las tarjetas "Asignado"/"Sin asignar" de arriba) — mientras
  que el detalle de Agencia/Vendedor (`comision_calculada`, confirmado CON IVA desde la
  corrección #2) sí muestra el monto con IVA en su lista de "Órdenes asignadas". **Fix:**
  el renglón de cada OE en Afiliado ahora muestra `round2(monto_asignado * 1.16)` —
  mismo criterio que correcciones #3/#4 (el IVA por OE siempre es exactamente 16%). NO
  se tocó `monto_asignado` en sí ni la reconciliación "Asignado"/"Sin asignar" contra el
  Subtotal (sigue siendo correcta y necesaria tal cual estaba). **Verificado:** 1 prueba
  nueva en `FacturasAfiliadoPage.test.tsx` (el renglón muestra el monto con IVA,
  200,000.00→232,000.00 y 64,384.00→74,685.44; ya no aparece el Subtotal sin IVA),
  13/13 en ese archivo, 153/153 en `src/modules/facturacion`, `tsc`/`eslint` limpios.

### ADR-301 — Complemento de Pago (CFDI "P") para pagos PPD, sin layout real del PAC todavía

- **Estado:** aceptada (parcial — ver "Fuera de alcance") · **Fecha:** 2026-12-01
  (petición del usuario, "Algo Nuevo": Complementos de Pago para facturas en
  parcialidades/diferido, mismo espíritu de preparación/timbrado externo que F2).
- **Contexto:** una factura con `metodo_pago_clave == 'PPD'` (Pago en Parcialidades o
  Diferido) requiere, por cada pago que recibe, un CFDI de tipo "Pago" (Complemento de
  Pago/REP) separado — el sistema debía ofrecer prepararlo (mismo patrón anti-corrupción
  de timbrado que F2: **nunca** timbra, solo prepara y recibe/captura el folio fiscal de
  vuelta) desde "Pagos recibidos" de F3.
- **Decisión — entidad y alcance de los datos:**
  - **`ComplementoPago`** (tabla nueva, `backend/app/modules/cobranza/
    cobranza_factura.py`): 1:1 con el REPRESENTANTE de un pago "global" (`pago_cliente_id`
    — mismo criterio que `PagoGrupoRead`/`PagoClienteService._resolver_grupo`: la fila
    con el id más chico), **no** con cada fila — un pago múltiple que cubre varias
    facturas PPD es UN solo CFDI de Pago con varios "Documentos Relacionados", no uno
    por factura. Campos: `estatus_complemento_pago` (`preparado → enviado_a_timbrado →
    timbrado`, espejo de `EstadoFacturacion`), `folio_fiscal_sat`/`fecha_timbrado`/
    `serie_timbrado`/`xml_path`/`pdf_path` (llenos solo al timbrar).
  - **Sin tabla de "documentos relacionados"**: folio fiscal, número de parcialidad,
    saldo anterior/insoluto se DERIVAN en cada lectura (`ComplementoPagoService.
    _documentos_relacionados`), mismo criterio que F3 ya usa para
    `importe_cobrado`/`importe_pendiente_cobro` — nunca se guardan, así que no pueden
    desincronizarse si se cancela/recaptura un pago previo.
  - **Número de parcialidad REAL** (decisión del usuario, confirmada antes de
    programar): NO se confía en `PagoCliente.numero_pago` (texto libre, puede venir mal
    capturado o vacío) — se cuenta cronológicamente la posición de este pago entre
    TODOS los pagos `pagado` de esa factura (`fecha_pago_cliente`, `created_at` como
    desempate), sin importar si se capturaron en lotes distintos de pago múltiple.
  - **Elegibilidad**: elegible si al menos 1 factura cubierta por el pago es PPD, Y
    ninguna fila del grupo está `pagado_en_sistema_externo` (decisión del usuario,
    confirmada antes de programar: si el pago ya se registró en sistema externo, no se
    ofrece el Complemento de Pago para nada del grupo). Las facturas PUE del mismo pago
    (si las hay, decisión del usuario) se excluyen de "Documentos Relacionados" — no
    requieren este CFDI.
- **Decisión — archivo plano real: FUERA DE ALCANCE de esta ronda (decisión del
  usuario).** A diferencia de la factura normal (layout V40, reconstruido de un ejemplo
  real de producción, ADR-048), no existe todavía un ejemplo real del PAC para un CFDI
  de tipo "Pago" — construirlo a ciegas desde la especificación del SAT (CFDI de Pagos
  1.0/2.0) arriesgaba producir un archivo que el PAC rechazara o pidiera en otro
  orden/formato. Decisión explícita del usuario: pausar la construcción del layout real
  hasta conseguir un ejemplo de producción, y avanzar con el resto del flujo mientras
  tanto. `ComplementoPagoService.archivo_plano()` rechaza SIEMPRE con 409 (mismo mensaje
  claro explicando por qué), y el endpoint `GET .../archivo-plano` lo hereda — el botón
  "Archivo Plano" del frontend, en la práctica, PREPARA el `ComplementoPago` (lo crea en
  `preparado`) en vez de descargar un archivo; de ahí se puede seguir el flujo completo
  (enviar a timbrado, registrar folio fiscal/XML/PDF capturados a mano) sin bloquear la
  operación.
- **Cambios — backend:**
  - `backend/app/modules/cobranza/cobranza_factura.py`: modelo `ComplementoPago` +
    enum `EstatusComplementoPago`; schemas `DocumentoRelacionadoPagoRead`/
    `ElegibilidadComplementoPagoRead`/`ComplementoPagoRead`/`TimbrarComplementoPagoIn`;
    servicio `ComplementoPagoService` (resuelve el grupo con la MISMA lógica que
    `PagoClienteService._resolver_grupo`, duplicada a propósito para no acoplar un
    servicio a un método "privado" de otro); endpoints nuevos bajo
    `router_pagos_cliente_por_id`: `GET .../complemento-pago/elegibilidad`,
    `GET`/`POST .../complemento-pago`, `GET .../complemento-pago/archivo-plano` (409
    siempre), `POST .../complemento-pago/enviar-a-timbrado`,
    `POST .../complemento-pago/timbrar`.
  - `backend/app/modules/cobranza/adjuntos.py`: nuevos tipos
    `complemento_pago_xml`/`complemento_pago_pdf`; el router de adjuntos de F3 gana
    soporte de extensión `.xml` para TODO el router (antes solo F2 lo aceptaba para su
    propio CFDI) — reutiliza `EXTENSIONES_ADJUNTO_FACTURACION`.
  - Migración `46c08d0e4213`: tabla `complemento_pago` nueva (FK a `pago_cliente`,
    `UNIQUE` en `pago_cliente_id`, CHECK de estatus) — revisada a mano: el autogenerate
    también detectó deriva preexistente de índices/tablas de F0 en la BD local, sin
    relación con este cambio, descartada del archivo final.
- **Cambios — frontend:** botón "Archivo Plano" en el panel de detalle de "Pagos
  recibidos" (`PagosClientePage.tsx`), condicionado a la elegibilidad; preview de
  "Documentos Relacionados" calculados en vivo; botones de estado
  ("Marcar enviada a timbrado →", "Registrar respuesta del timbrado →");
  `RegistrarTimbradoComplementoPagoForm.tsx` (mismo patrón que
  `RegistrarTimbradoForm.tsx` de F2, reutiliza `POST /facturacion/clientes/
  cfdi-timbrado/leer` — format-agnóstico entre tipos de CFDI — para precargar folio
  fiscal/fecha al cargar el XML); `AdjuntoCobranzaInput.tsx` gana la misma prop opcional
  `onArchivoXmlLeidoTimbre` que `AdjuntoFacturaInput` de F2.
- **Verificado:** backend — 10 pruebas nuevas (`test_f3_04_complemento_pago.py`: factura
  PPD elegible con 1 documento relacionado, factura PUE no elegible, pago en sistema
  externo no elegible, pago múltiple con 2 facturas PPD trae 2 documentos, parcialidad
  real contada entre pagos separados — no el texto libre, crear sobre no-elegible
  rechaza, crear duplicado rechaza, archivo plano siempre rechaza con 409, flujo
  completo enviar-a-timbrado + timbrar, obtener sin crear da 404), `ruff`/`mypy` sin
  errores nuevos (12 preexistentes confirmados sin cambio vía `git stash`), suite
  completa de backend en verde, viaje redondo de la migración en SQLite. Frontend —
  `tsc --noEmit`/`eslint` limpios; 5 pruebas nuevas en `PagosClientePage.test.tsx`
  (sección oculta si no elegible, preview de documentos + botón "Archivo Plano",
  clic prepara el Complemento, estatus "preparado" ofrece "Marcar enviada a timbrado",
  estatus "enviado_a_timbrado" abre el formulario y manda el folio fiscal capturado);
  suite completa de frontend en verde.
- **Fuera de alcance de esta ronda:** el layout real del archivo plano del PAC para
  "Pago" (ver arriba — bloqueado por falta de un ejemplo real de producción).
- **Corrección posterior (2026-12-02, reportado por el usuario: "le das clic y no lo
  baja"): el botón "Archivo Plano" no descargaba nada — solo preparaba el
  `ComplementoPago`.** `archivo_plano()` rechazaba SIEMPRE con 409 (decisión original
  de este ADR) y el frontend nunca tenía un botón que de verdad llamara al endpoint de
  descarga — el ícono de "Archivo Plano" engañaba, el clic solo creaba el registro.
  Petición explícita del usuario al explicárselo: generar un archivo de EJEMPLO/PRUEBA
  mientras llega el ejemplo real del PAC, para no dejar el botón sin nada que bajar.
  **Fix:** nuevo adaptador `TimbradoExportPagoEjemplo`
  (`app/integrations/timbrado/adapter_ejemplo_rep.py`) — construido desde los nodos
  CFDI «Pagos 2.0» que documenta el SAT (`Pago`/`DoctoRelacionado`), **no** de un
  ejemplo real de este PAC; el archivo lleva un banner explícito marcándolo como
  EJEMPLO/PRUEBA y el nombre `EJEMPLO_PRUEBA_PAGO_*.txt`. Nuevo puerto
  `TimbradoExportPagoPort`/`DatosPagoTimbrado`/`DocumentoRelacionadoTimbrado` en
  `port.py` (mismo patrón anti-corrupción que `TimbradoExportPort` de factura) y
  `get_timbrado_export_pago()` en `__init__.py` como único punto de selección — en
  cuanto llegue el ejemplo real, se reemplaza ahí, igual que ya se hizo con la factura
  (ADR-048). `ComplementoPagoService.archivo_plano()` ahora arma `DatosPagoTimbrado`
  (emisor desde `EmpresaFacturadora` de la primera factura relacionada, receptor desde
  `FacturaCliente.rfc_facturacion`/`razon_social_facturacion`, un `DoctoRelacionado`
  por factura PPD cubierta) y lo exporta; sigue rechazando con 409 solo si el pago no
  cubre ninguna factura PPD (sin cambio ahí). `_documentos_relacionados()` se separó en
  `_documentos_relacionados_resueltos()` (con la `FacturaCliente` de cada una) +
  wrapper delgado para la pantalla, sin cambiar lo que ya consumía `elegibilidad()`.
  Frontend: el botón viejo se reparte en dos — "Preparar Complemento de Pago" (crea el
  registro, antes decía "Archivo Plano" sin bajar nada) y, en cuanto existe el
  Complemento, "Archivo Plano (ejemplo)" (si descarga, con el mismo aviso de campos
  faltantes que ya usa `FacturasClientePage.tsx` para la factura normal, y el
  recordatorio de que es un ejemplo en el banner de éxito). **Verificado:** backend —
  2 pruebas reescritas en `test_f3_04_complemento_pago.py` (ya no se prueba "rechaza
  siempre"; se prueba que genera el archivo con el folio fiscal/monto reales y que
  sigue rechazando 409 si el pago no es elegible), 11/11 en ese archivo, suite completa
  de backend en verde, `ruff` limpio, `mypy` sin errores nuevos (12 preexistentes
  confirmados sin cambio vía `git stash`). Frontend — 3 pruebas actualizadas + 1 nueva
  en `PagosClientePage.test.tsx` (botón de crear renombrado, botón de descarga
  aparece/descarga/muestra campos faltantes), 73/73 en `src/modules/cobranza`,
  `tsc`/`eslint` limpios.
- **Corrección posterior (2026-12-02, reportado por el usuario con captura: faltaban
  los botones para bajar la factura ya timbrada): el detalle de "Pagos recibidos" no
  ofrecía descargar el XML/PDF del Complemento de Pago una vez timbrado.** El backend
  YA los guarda (`ComplementoPago.xml_path`/`pdf_path`, capturados al "Registrar
  respuesta del timbrado") y ya existe el router genérico de adjuntos de F3
  (`adjuntosCobranzaApi.ver()`, con soporte de `complemento_pago_xml`/
  `complemento_pago_pdf` desde el propio ADR-301) — solo faltaba el botón en la
  pantalla, mismo patrón que `FacturasClientePage.tsx` ya tiene para la factura normal.
  **Fix:** en `PagosClientePage.tsx`, si `complemento.data.pdf_path`/`xml_path` existen,
  se muestran "Descargar PDF"/"Descargar XML" junto al folio fiscal. **Verificado:** 1
  prueba nueva en `PagosClientePage.test.tsx` (estatus "timbrado" con XML/PDF ofrece
  ambos botones y llama `adjuntosCobranzaApi.ver()` con la ref correcta), 24/24 en ese
  archivo, 74/74 en `src/modules/cobranza`, `tsc`/`eslint` limpios.
- **Corrección posterior (2026-12-02, pregunta explícita del usuario con el texto real
  de lo que debe traer un CFDI de Pago): al cargar el XML en "Registrar respuesta del
  timbrado", el sistema no validaba NADA de su contenido fiscal real** —
  `cfdi-timbrado/leer` (compartido con Factura/NC) solo lee el Timbre Fiscal Digital
  (UUID/fecha/certificado) para precargar esos 3 campos, nunca cruza RFC/nombre/CP/
  régimen fiscal del receptor, Uso CFDI, forma/fecha/moneda/monto del pago, ni folio
  relacionado/parcialidad/saldos contra lo que el sistema ya tiene capturado.
  Confirmado con el usuario (pregunta explícita, 3 opciones): quiere la validación
  COMPLETA de todos esos campos — informativa, nunca bloquea (el PAC ya timbró).
  **Fix:** nuevo parser `app/integrations/timbrado/lector_cfdi_pago.py`
  (`parsear_cfdi_pago`, mismo estilo que `lector_respuesta.py`/
  `facturas_proveedor/parser.py`: nunca lanza, `ok`/`motivo`, namespaces CFDI 3.3/4.0,
  nodos `Pagos`/`Pago`/`DoctoRelacionado` buscados por NOMBRE LOCAL — agnóstico a si
  el Complemento de Pago es 1.0 o 2.0, con los atributos de 2.0 primero y los de 1.0
  como respaldo). Nuevo `ComplementoPagoService.validar_xml()` (`cobranza_factura.py`):
  compara receptor (reusando `FacturaClienteService._datos_timbrado()` — mismo
  precedente de cruzar servicios entre F2/F3 que ya usa la cascada de cobro),
  forma/fecha/moneda/monto del pago (`PagoCliente`, con el monto esperado = suma de
  TODO el grupo, no solo la porción PPD — una factura PUE del mismo pago no se
  itemiza en el XML pero sí forma parte del monto total) y cada documento relacionado
  (reusa `_documentos_relacionados_resueltos()`, ya separado de
  `_documentos_relacionados()` en la corrección anterior) — acumula TODAS las
  discrepancias en una lista, nunca se detiene en la primera. Nuevo endpoint
  `POST /{pago_id}/complemento-pago/validar-xml` (reusa `leer_adjunto()`, mismo
  patrón que `cfdi-timbrado/leer`). Frontend: `AdjuntoCobranzaInput.tsx` gana la prop
  opcional `onArchivoParaValidar` (entrega el `File` crudo en paralelo a la subida,
  mismo gate que `onArchivoXmlLeidoTimbre`); `RegistrarTimbradoComplementoPagoForm.tsx`
  gana `pagoId` + un banner (verde "coincide"/ámbar con la lista de discrepancias) que
  NUNCA deshabilita "Registrar timbrado". **Verificado:** backend — nuevo
  `test_f3_05_validar_xml_complemento_pago.py` (9 pruebas: coincide exacto, RFC
  distinto, Uso CFDI distinto de CP01, FormaDePagoP="99", monto distinto, importe
  pagado de un documento distinto, falta un documento relacionado, XML sin estructura
  de Comprobante, pago no elegible sin 409), suite completa de backend en verde,
  `ruff` limpio, `mypy` sin errores nuevos (12 preexistentes). Frontend — 1 prueba
  nueva en `PagosClientePage.test.tsx` (sube XML, llama `validarXml`, muestra
  discrepancias sin deshabilitar el botón de guardar), 75/75 en `src/modules/cobranza`,
  `tsc`/`eslint` limpios.
- **Corrección posterior (2026-12-02, detectado al construir un XML de prueba con
  campos ausentes a propósito, a petición del usuario): un campo que no viene en el
  XML mostraba el mensaje con el texto literal `None` de Python** (p. ej. "Régimen
  fiscal del receptor 'None' no coincide…"), en vez de avisar claramente que el campo
  simplemente no viene. **Fix:** nuevo helper `_valor_xml()` en `cobranza_factura.py`
  — convierte `None` a `"(no viene en el XML)"` en todos los mensajes que interpolan
  un valor LEÍDO DEL XML (nunca en los valores "capturado"/esperado, que siempre
  existen); además se agregó un aviso dedicado cuando falta `FormaDePagoP` por
  completo (antes solo se comparaba su valor, nunca se avisaba de su ausencia).
  **Verificado:** nueva prueba en `test_f3_05_validar_xml_complemento_pago.py`
  (`FormaDePagoP` ausente → mensaje claro, nunca aparece el texto "None"), 10/10 en
  ese archivo. Probado también a mano con 2 archivos de ejemplo reales contra el
  backend corriendo (uno que coincide exacto con un pago real de la base de dev →
  `discrepancias: []`; otro con RFC/UsoCFDI/FormaDePago/Monto/un documento
  relacionado deliberadamente mal o ausentes → 6 avisos, ninguno con "None").
- **Corrección posterior (2026-12-02, reportado por el usuario con captura, descrito
  como "notas de crédito" pero confirmado por el texto exacto de la pantalla que era
  ESTE formulario): "Registrar respuesta del timbrado" del Complemento de Pago salía a
  pantalla COMPLETA, sin la lista de pagos al lado — a diferencia del timbrado de
  factura normal (`FacturasClientePage.tsx`), que siempre lo muestra dentro del panel
  derecho con la lista visible.** Causa: `PagosClientePage.tsx` tenía este formulario
  en un `return` temprano que se saltaba `ListDetailLayout` por completo (mismo patrón
  que ya usaba `PagoMultipleForm`/`repartiendoHuerfano`, no tocado aquí — el usuario
  solo reportó este caso). **Fix:** se mueve al mismo ternario de `detailNode` que ya
  usa `capturando`, para que se comporte igual que el resto de la pantalla y que el
  timbrado de factura normal. **Verificado:** 1 prueba actualizada en
  `PagosClientePage.test.tsx` (confirma que la tabla `tbody tr` sigue visible con el
  formulario abierto — se probó que SÍ falla sin el fix, vía `git stash`), 25/25 en ese
  archivo, 75/75 en `src/modules/cobranza`, `tsc`/`eslint` limpios.

### ADR-302 — "Número de pedido" de la Nota de Crédito se precarga de la factura de origen

Corrección (2026-12-14, reportado por el usuario con captura): al abrir "+ Nota de
crédito" desde una factura, el campo "Número de pedido" salía siempre vacío —
`NotaCreditoForm.tsx` precargaba `forma_pago_clave`/`cuenta_contable_id`/`clave_prod_serv`/
etc. desde `origen` en sus `defaultValues`, pero `numero_pedido` se había quedado fuera
de esa lista por descuido. **Fix:** se agrega `numero_pedido: origen.numero_pedido ?? ""`
a los `defaultValues` del formulario — mismo criterio que el resto de los campos
heredados: se precarga pero sigue siendo editable (el usuario puede capturar uno
distinto si la NC aplica a un pedido diferente al de la factura). **Verificado:**
`NotaCreditoForm.test.tsx` actualizado (factory `origen` con `numero_pedido: "ASE343"`,
nueva aserción del valor precargado en el input y del valor en el payload al guardar),
153/153 en `src/modules/facturacion`, `tsc --noEmit` limpio. Sin cambios de backend (el
campo ya viaja igual en el payload; solo faltaba precargarlo en el formulario).
