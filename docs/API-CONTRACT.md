# API-CONTRACT — Sistema GRC-OIR

> Contrato de la API para humanos. La fuente TÉCNICA exacta es el OpenAPI que genera
> FastAPI (http://localhost:8000/docs); este documento agrega lo que el OpenAPI no
> cuenta: reglas de negocio, permisos requeridos, ejemplos y notas de uso.
> Documento VIVO: cada endpoint nuevo o modificado se registra aquí EN EL MISMO PR.

## Convenciones generales

- Base: `/api/v1`. Formato: JSON. OpenAPI en `/docs` y `/openapi.json`.
- **Autenticación (desde F5-00):** la API espera `Authorization: Bearer <token>`, donde el
  token lo emite `POST /api/v1/auth/login` y vive 8 h (configurable). El proveedor se elige
  con `AUTH_PROVIDER` (ADR-041):
  - `local` (**default**) — login con email + contraseña contra la tabla `usuario`.
  - `dev_headers` — modo desarrollo: el usuario se resuelve por los headers `X-Dev-User` /
    `X-Dev-Area` (área ∈ ventas │ facturacion │ tesoreria │ cxc │ cxp │ direccion │ nominas │
    admin; default admin desde `.env`). **Solo con `APP_ENV=development`**; fuera de ahí
    responde **401** (falla cerrada, ADR-008). Con este proveedor NO hay `/auth/login`.
  - `azure_ad` — interfaz preparada, implementación diferida: responde **500**
    `configuracion_invalida` con un mensaje claro.
  Sin token (o con token expirado/alterado) cualquier endpoint protegido responde **401**
  `no_autenticado`; `detalles.motivo` distingue `expirado` │ `invalido` │ `revocado`.
- **RBAC por área:** cada endpoint exige `requiere_permiso("<modulo>:<accion>")` con
  `accion ∈ leer|crear|editar`. La matriz área×módulo vive como datos en
  `core/security.py`. En catálogos (F0): solo **admin** escribe; las demás áreas leen.
- **Errores:** estructura uniforme `{ "error": { "codigo", "mensaje", "detalles" } }`.
  Códigos: `validacion` (422), `sin_permiso` (403), `no_autenticado` (401),
  `no_encontrado` (404), `transicion_invalida` (409), `conflicto` (409),
  `dependencias_activas` (409), `error_dominio` (400),
  `configuracion_invalida` (500 — el servidor está mal configurado, no el request).
- **Paginación de listas (catálogos):** por página con `?page` (≥1, default 1) y `?size`
  (1–100, default 20). Respuesta: `{ items, total, page, size, pages }`. Filtros:
  `?activo` (true|false|omitir=todos) y `?q` (búsqueda de texto).
- Los campos de origen "Calculado" (spec BD v2) NUNCA se aceptan en el request:
  los calcula el servidor. Los estados solo cambian por las transiciones permitidas.

## Salud (sin /api/v1)

- `GET /health` → `{ "status": "ok" }` (no toca BD; para liveness).
- `GET /health/db` → prueba la conexión a SQL Server (RDS) bajo demanda; útil para
  validar `.env` y red. Devuelve `{ "status": "ok", "db": "reachable" }` o
  `{ "status": "error", "db": "unreachable", ... }` (200 en ambos: es diagnóstico).

## Plantilla para documentar un endpoint

### `MÉTODO /api/v1/<ruta>`
- **Módulo / Fase:** ...
- **Permiso requerido:** `<modulo>:<accion>` (áreas autorizadas según matriz RBAC)
- **Qué hace (negocio):** ...
- **Validaciones clave:** ...
- **Efectos secundarios:** (auditoría, cambios de estado, archivos generados)
- **Request ejemplo:**
```json
{ }
```
- **Response ejemplo:**
```json
{ }
```
- **Errores posibles:** 400 (validación), 403 (sin permiso), 409 (transición inválida)...

---

## Endpoints

[[Esta sección se llena conforme se desarrollan los módulos. Mantener agrupado por
módulo: Catálogos, Usuarios, Órdenes, Facturación, Cobranza, Pagos, Reportes, Seguridad.]]

### Autenticación (F5-00) — login, sesión y cierre

Base `/api/v1/auth`. Estos endpoints **no** pasan por la matriz RBAC: `login` es público
(es lo que otorga la sesión) y `me` solo exige una sesión válida, sin permiso de módulo.

| Método y ruta | Permiso | Qué hace |
|---|---|---|
| `POST /auth/login` | — (público) | Valida credenciales y emite el token de sesión |
| `GET /auth/me` | sesión válida | Identidad y área del usuario en sesión |
| `POST /auth/logout` | — | 204. El token es *stateless*: la sesión se cierra al descartarlo en el cliente |

#### `POST /api/v1/auth/login`
- **Módulo / Fase:** auth / F5-00 (adelanto de F5)
- **Permiso requerido:** ninguno (público)
- **Qué hace (negocio):** autentica con **email + contraseña** contra la tabla `usuario` y
  devuelve un JWT con la identidad y el área. Solo disponible con `AUTH_PROVIDER=local`;
  con otro proveedor responde 500 `configuracion_invalida`.
- **Validaciones clave:** email 3–160 caracteres (se normaliza a minúsculas y sin espacios);
  contraseña 1–200. El usuario debe estar `activo` y tener contraseña establecida.
- **Efectos secundarios:** ninguno (no persiste sesión: el token es *stateless*).
- **Request ejemplo:**
```json
{ "email": "dev.admin@grcoir.com", "password": "••••••••" }
```
- **Response ejemplo (200):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expira_en": "2026-08-12T20:00:00Z",
  "usuario": {
    "usuario_id": "00000000-0000-0000-0000-000000000001",
    "nombre_usuario": "dev.admin",
    "email": "dev.admin@grcoir.com",
    "area": "admin"
  }
}
```
- **Errores posibles:** **401** `no_autenticado` con el mensaje genérico
  `"Usuario o contraseña incorrectos."` — es **el mismo** para usuario inexistente,
  contraseña incorrecta, usuario inactivo y usuario sin contraseña (no se revela si un
  correo está dado de alta); 422 (validación); 500 `configuracion_invalida` (proveedor sin
  login local, o `SECRET_KEY` de ejemplo fuera de `development`).

#### `GET /api/v1/auth/me`
- **Permiso requerido:** sesión válida (`Authorization: Bearer <token>`)
- **Qué hace (negocio):** devuelve la identidad vigente. El área y el estado `activo` se
  **releen de la base en cada petición**, no del token: desactivar a un usuario o cambiarle
  el área invalida su sesión de inmediato, sin esperar a que expire.
- **Response ejemplo (200):**
```json
{ "usuario_id": "0000...0001", "nombre_usuario": "dev.admin",
  "email": "dev.admin@grcoir.com", "area": "admin" }
```
- **Errores posibles:** 401 `no_autenticado` con `detalles.motivo` ∈ `expirado` │
  `invalido` │ `revocado`. En modo `dev_headers`, `usuario_id` y `email` van en `null`
  (ese proveedor no consulta la tabla `usuario`).

### Gestión de usuarios (F5-00) — solo Admin

Base `/api/v1/usuarios`. Permiso base `usuarios`, que en la matriz RBAC existe **solo para
Admin, incluso en lectura**: el padrón de usuarios no es un catálogo consultable por las
demás áreas. Cualquier otra área recibe **403** `sin_permiso` en todos los verbos.

| Método y ruta | Permiso | Qué hace |
|---|---|---|
| `GET /usuarios` | `usuarios:leer` | Lista paginada (`?page&size&activo&q`) → `Page<UsuarioRead>` |
| `GET /usuarios/{id}` | `usuarios:leer` | Un usuario |
| `POST /usuarios` | `usuarios:crear` | Alta (contraseña opcional) |
| `PUT /usuarios/{id}` | `usuarios:editar` | Edita nombre, email, área, roles |
| `POST /usuarios/{id}/estado` | `usuarios:editar` | Activa / desactiva (baja lógica) |
| `POST /usuarios/{id}/password` | `usuarios:editar` | (Re)establece la contraseña |

**`UsuarioRead` nunca incluye `password_hash`.** En su lugar expone `tiene_password`
(booleano) para que la UI marque a los usuarios que aún no pueden iniciar sesión.

#### `POST /api/v1/usuarios`
- **Validaciones clave:** `email` único **case-insensitive** (se normaliza a minúsculas) →
  409 `conflicto`; `area` ∈ el ENUM de áreas → 422; `nombre_usuario` con espacios
  normalizados. `password` es **opcional**: sin ella el usuario queda dado de alta pero
  **no puede entrar** hasta que se le establezca una (fail-closed).
- **Política de contraseñas:** mínimo **10 caracteres** y máximo **72 bytes**. El máximo se
  cuenta en *bytes*, no en caracteres (cada acento o `ñ` cuenta 2 en UTF-8), porque bcrypt
  ignora lo que exceda: se **rechaza** con 422 en vez de recortar en silencio.
- **Request ejemplo:**
```json
{ "nombre_usuario": "Beto Cobranza", "email": "beto@grcoir.com",
  "area": "cxc", "password": "••••••••••" }
```
- **Response ejemplo (201):**
```json
{ "usuario_id": "3f2a...", "nombre_usuario": "Beto Cobranza",
  "email": "beto@grcoir.com", "area": "cxc", "roles_adicionales": null,
  "activo": true, "created_at": "2026-08-12T10:00:00", "tiene_password": true }
```

#### `PUT /api/v1/usuarios/{id}` y `POST /api/v1/usuarios/{id}/estado`
- **Efectos secundarios (auditoría):** cambiar `area` o `activo` escribe en
  **`LogCambioParametro`** (entidad `Usuario`, con valor anterior/nuevo, quién y cuándo).
  Son los dos campos que otorgan o quitan acceso al sistema. `activo` se audita en **ambos
  sentidos**, no solo la baja. Si el valor no cambia, no se registra nada.
- **Guardarraíl anti-auto-bloqueo:** un usuario **no puede desactivarse a sí mismo ni
  cambiarse su propia área** → 400 `error_dominio`. Sin esto, el último Admin puede dejar
  al sistema sin quien administre usuarios, y recuperarlo exigiría entrar a la base a mano.
  Sí puede hacerlo sobre *otro* Admin.
- **Efecto en las sesiones:** desactivar a un usuario **invalida su sesión en curso** de
  inmediato (el estado se relee de la base en cada petición, ver ADR-041) y le impide
  volver a iniciar sesión.

#### `POST /api/v1/usuarios/{id}/password`
- **Qué hace (negocio):** establece o reemplaza la contraseña. Endpoint separado de la
  edición del perfil a propósito: cambiar una contraseña es un acto explícito, no un efecto
  colateral de guardar un formulario.
- **Validaciones clave:** misma política que en el alta (10 caracteres / 72 bytes).
- **Efecto:** la contraseña anterior deja de funcionar de inmediato. Las **sesiones ya
  emitidas siguen vivas** hasta expirar, porque el token es *stateless* (limitación
  conocida documentada en ADR-041).
- **Efectos secundarios (traza):** el reseteo **no** va a `LogCambioParametro` (esa tabla
  guarda valor anterior/nuevo de parámetros de negocio; un reseteo no tiene valores que
  mostrar ahí). Queda registrado en el **log de seguridad** (`core/security_log.py`,
  logger `grcoir.seguridad`): quién reseteó, a quién, desde qué IP y cuándo — **nunca** la
  contraseña ni el hash. La bitácora de seguridad formal (tabla + pantalla) es de F5 pleno.
- **Request ejemplo:**
```json
{ "password": "••••••••••" }
```

### Catálogos — patrón CRUD estándar (F0-00)

F0-00 no expone todavía ninguna entidad (no hay tablas; la primera llega en F0-01). Pero
deja la factory `build_crud_router(...)`: **cada catálogo de F0-01+ expondrá estos 5
endpoints** bajo `/api/v1/catalogos/<recurso>` (p.ej. `/catalogos/plazas`). Permiso base
`catalogos`; el patrón es idéntico para todos:

| Método y ruta | Permiso | Qué hace |
|---|---|---|
| `GET /catalogos/<recurso>` | `catalogos:leer` | Lista paginada (`?page&size&activo&q`) → `Page` |
| `GET /catalogos/<recurso>/{id}` | `catalogos:leer` | Obtiene uno (404 si no existe) |
| `POST /catalogos/<recurso>` | `catalogos:crear` | Crea (201). Solo admin en F0 |
| `PUT /catalogos/<recurso>/{id}` | `catalogos:editar` | Edita. Solo admin en F0 |
| `POST /catalogos/<recurso>/{id}/estado` | `catalogos:editar` | Baja/alta lógica `{ "activo": bool, "forzar": bool }`. Nunca borra físico |

- **Response de lista (`Page`):**
```json
{ "items": [ { "...": "..." } ], "total": 42, "page": 1, "size": 20, "pages": 3 }
```
- **`forzar` en el cambio de estado:** por defecto `false`. Si una baja (`activo:false`)
  tiene dependientes activos, el servicio responde **409 `dependencias_activas`** con el
  conteo en `detalles`; el cliente confirma con el usuario y reintenta con `forzar:true`.
- **Errores posibles:** 401 (sin auth / fuera de development sin SSO), 403 (área sin
  permiso), 404 (no encontrado), 422 (validación), 409 (`conflicto`/`dependencias_activas`).

### Catálogos operativos (F0-01) — Plaza · Afiliado · Estación

Tres catálogos sobre el patrón CRUD estándar. PKs `UNIQUEIDENTIFIER`; textos `NVARCHAR`;
`created_at`/`updated_at` en las tres entidades (`DATETIME2`). Escritura solo **admin**
en F0. Desde ADR-096, Afiliado y Estación son independientes entre sí en cuanto a plaza —
ya no hay una cadena Plaza ← Afiliado ← Estación: Plaza se referencia directo desde
Estación (y desde TarifaPlaza, F0-02), y Afiliado no referencia una plaza en absoluto.

**`/catalogos/plazas`** — campos: `plaza_id`, `nombre_plaza` (req.), `estado`, `activo`,
`created_at`, `updated_at`. Búsqueda `?q` sobre nombre y estado.
- **Derivado (solo lectura):** `estaciones_count` = nº de estaciones en la plaza (**todas**,
  activas e inactivas). No se acepta en Create/Update; se calcula en el servicio con una
  consulta agregada por lote (sin N+1).
- **Baja con dependientes:** no se puede desactivar una plaza con **estaciones activas**
  sin `forzar:true` (→ 409 `dependencias_activas`, `detalles: { estaciones_activas }`).
  Antes también bloqueaba por "afiliados activos" — eliminado en ADR-096 junto con
  `Afiliado.plaza_id`.

**`/catalogos/afiliados`** — campos: `afiliado_id`, `nombre_afiliado` (req.),
`razon_social_afiliado` (req.), `rfc_afiliado` (req., **único**), `activo`, timestamps.
**Sin `plaza_id`** (ADR-096, petición del usuario — lo tuvo hasta 2026-09-21): la plaza
es propiedad de la Estación, no del Afiliado.
- **Derivado (solo lectura):** `estaciones_count` = nº de estaciones del afiliado
  (**todas**, mismo criterio que Plaza). No se acepta en Create/Update; se calcula en el
  servicio por lote (sin N+1).
- **RFC:** formato oficial mexicano de **12-13 caracteres** (12 = persona moral, 13 =
  física); se normaliza a mayúsculas. Único: RFC repetido → **409 `conflicto`**.
- **Baja con dependientes:** afiliado con **estaciones activas** → 409 `dependencias_activas`
  (`detalles: { estaciones_activas }`) salvo `forzar:true`.
- Búsqueda `?q` sobre nombre, razón social y RFC.
- **ADR-174: ya no tiene `contacto_*`** (contacto único legado que desde ADR-094 era de
  solo lectura — eliminado por completo; el reemplazo es `ContactoAfiliado`).

**`/catalogos/contactos-afiliado`** (entidad NUEVA, fuera de la spec BD v2 — ADR-094) —
campos: `contacto_afiliado_id`, `afiliado_id` (req., FK), `nombre_contacto` (req.),
`puesto_contacto`, `telefono_contacto`, `email_contacto`, `activo`, timestamps.
- Mismo patrón que `/catalogos/contactos-anunciante`/`contactos-agencia` (ADR-091, F0-03):
  CRUD estándar + `_verificar_afiliado` en alta/edición (404 si no existe).
- **`GET /catalogos/contactos-afiliado/afiliado/{afiliado_id}`** (`catalogos:leer`):
  contactos de un afiliado, paginado (`?page&size&activo`). Alimenta la sección anidada
  "Contactos" del afiliado.
- Sin dependientes: la baja es directa (sin confirmación).

**`/catalogos/estaciones`** — campos: `estacion_id`, `afiliado_id` (req., FK),
`plaza_id` (req., FK, **selección libre** desde ADR-094), `nombre_estacion` (req.),
`siglas` (opcional, **campo nuevo** ADR-094), `frecuencia`, `tipo_senal` (`fm|am|tv`,
CHECK), `activo`, timestamps.
- **Plaza y Afiliado son independientes (ADR-094, revierte ADR-005):** ambos son
  **obligatorios** en `POST` y capturables en `PUT`; cada uno se valida contra su catálogo
  por separado (`_verificar_afiliado`/`_verificar_plaza`) → **404** si no existe. La plaza
  ya NO se deriva de nada — es propiedad exclusiva de la Estación (ADR-096: el Afiliado ni
  siquiera tiene `plaza_id`).
- **Derivados (solo lectura):** `afiliado_nombre`, `plaza_nombre` — calculados por lote
  (sin N+1). No se aceptan en Create/Update.
- **Filtros de lista:** `GET /catalogos/estaciones?afiliado_id=&plaza_id=` (además de los
  estándar `page&size&activo&q`) — alimentan la pantalla propia "Estaciones".
- **`GET /catalogos/estaciones/afiliado/{afiliado_id}`** (`catalogos:leer`): estaciones de
  un afiliado, paginado (`?page&size&activo&q`). Se conserva como endpoint de solo
  lectura para la sección informativa de estaciones dentro del detalle del afiliado
  (la gestión completa vive en la pantalla "Estaciones", no ahí).
- Sin dependientes: la baja es directa (sin confirmación).

Ejemplo alta de estación (Plaza y Afiliado, ambos explícitos):
```json
{
  "afiliado_id": "3f...",
  "plaza_id": "9a...",
  "nombre_estacion": "La que buena",
  "siglas": "XEW",
  "frecuencia": "97.7",
  "tipo_senal": "fm"
}
```

### Tarifas (F0-02) — TarifaPlaza

Catálogo de tarifas de referencia por **anunciante + estación + duración de spot +
producto**, sobre el patrón CRUD estándar (escritura solo **admin** en F0). Depende de
Estación y, desde ADR-177, de Anunciante. **ADR-097 (petición del usuario):** el diseño
original de F0-02 era por **plaza** y con **vigencia** — ambos se eliminaron; ver
ADR-097 en `docs/arquitectura.md`. **ADR-158 (petición del usuario):** ya NO tiene
`tipo_senal` — es propiedad de la Estación referenciada (`Estacion.tipo_senal`), no de
la tarifa. **ADR-166 (petición del usuario):** `duracion_spot`/`producto` dejan de ser
los CHECK/enum cerrados y pasan a texto libre, elegidos del catálogo Producto Duración
(F0-06). **ADR-177 (petición del usuario):** se agrega `anunciante_id` como PRIMER
componente de la llave de unicidad.

**`/catalogos/tarifas`** — campos: `tarifa_plaza_id`, **`anunciante_id` (FK, NULLABLE a
nivel BD pero OBLIGATORIO en el alta — ADR-177; `null` solo en tarifas capturadas ANTES
de este campo)**, `estacion_id` (req., FK), `duracion_spot` (req., 1–60 caracteres,
**texto libre desde ADR-166** — antes CHECK `20s|30s|60s`; el literal "sin resultado"
del catálogo Producto Duración está EXPLÍCITAMENTE PROHIBIDO aquí, 400 `error_dominio`),
`producto` (req., 1–60 caracteres, **texto libre desde ADR-166** — antes CHECK
`spot|mencion|control_remoto|patrocinio`), **`tarifa_bruta` (req., ≥0, PARÁMETRO
SENSIBLE, ADR-099)**, **`descuento_pct` (req., 0–100, PARÁMETRO SENSIBLE, ADR-099)**,
**`tarifa_neta` (Calculado)**, `notas`, `activo`, `created_at`, `created_by`,
`updated_at`. **Ya NO tiene** `vigencia_desde`/`vigencia_hasta` (ADR-097) ni
`tipo_senal` (ADR-158).
- **Montos como string:** `tarifa_bruta`, `descuento_pct` y `tarifa_neta` viajan como
  **string** en el JSON (entrada y salida) para preservar la precisión `Decimal` (E-4). El
  servidor acepta también número, pero devuelve string.
- **Campo calculado `tarifa_neta`:** `tarifa_bruta * (1 - descuento_pct/100)`, redondeado a
  2 decimales. **NO se acepta en Create/Update** (no está en el request); lo calcula y
  persiste el servidor, y lo recalcula en cada edición.
- **`tarifa_bruta`/`descuento_pct` son sensibles (ADR-099):** alta y edición pasan por el
  mecanismo de auditoría descrito en "Parámetros sensibles y auditoría" (abajo) —
  `motivo_cambio` requerido al modificar CUALQUIERA de los dos (un solo motivo cubre
  ambos, no uno por campo).
- **Derivado (solo lectura):** `estacion_nombre` (nombre de la estación referenciada) y
  (ADR-177) `anunciante_nombre` (nombre del anunciante referenciado, `null` junto con
  `anunciante_id`), calculados por lote (sin N+1). No se aceptan en Create/Update.
- **`created_by`:** username del capturista (texto, no FK; la entidad Usuario llega en
  F0-04). Lo fija el servidor desde el usuario autenticado, no el cliente.
- **`anunciante_id` obligatorio al crear, y requisito para reactivar (ADR-177):** el
  servidor verifica que el Anunciante exista (400 `error_dominio` si no). Reactivar
  (`PATCH` a `activo: true`) una tarifa **legada** (`anunciante_id = NULL`) se rechaza
  con 400 `error_dominio` — hay que editarla primero para asignarle un Anunciante.
- **Sin duplicado activo (409 `conflicto`, ADR-097 — reemplaza la validación de
  solapamiento por vigencia; combinación ajustada por ADR-158/ADR-177):** al crear,
  editar o **reactivar** una tarifa activa, no puede existir OTRA tarifa activa con la
  misma combinación (**anunciante_id** + estación + duracion_spot + producto).
  `detalles` incluye la tarifa en conflicto.
- **Filtros de lista:** `?activo`, `?q` (busca en nombre/siglas de la estación, notas y,
  desde ADR-177, nombre comercial del anunciante), y (ADR-102, F1 los usa para sugerir
  `precio_spot` al asignar una estación) `?estacion_id`, `?duracion_spot`, `?producto`,
  `?anunciante_id` (ADR-177) — coincidencia EXACTA de cada uno (no búsqueda parcial;
  ADR-158 quitó `?tipo_senal`). Ruta propia (`listar_tarifas`), no la genérica de
  `build_crud_router`.
- **Búsqueda `?q`:** coincidencia parcial case-insensitive sobre **nombre de la estación,
  siglas de la estación, notas y (ADR-177) nombre comercial del anunciante** (coincide en
  cualquiera). Resuelta con un JOIN a `estacion` y un `outerjoin` a `anunciante` en el
  repositorio (sin N+1; el outer evita excluir tarifas legadas sin anunciante); `ilike`
  portable a SQL Server.
- **Orden de lista (ADR-177):** Anunciante → Emisora → Producto → Duración (por nombre,
  vía JOIN; antes: Emisora → Producto → Duración).

**`GET /catalogos/tarifas/{id}/historial`** (`catalogos:leer`) — historial de auditoría de
UNA tarifa: lee `LogCambioParametro` filtrado por (`entidad="TarifaPlaza"`, `entidad_id=id`),
ordenado del **más reciente al más antiguo**. Mismo shape de respuesta que Agencia (ver
"Parámetros sensibles y auditoría"). 404 si la tarifa no existe.

Ejemplo alta de tarifa (sin `tarifa_neta`; `anunciante_id` obligatorio desde ADR-177):
```json
{
  "anunciante_id": "7f...", "estacion_id": "1a...", "duracion_spot": "30", "producto": "Spot",
  "tarifa_bruta": "9000.00", "descuento_pct": "10",
  "notas": "Tarifa general FM CDMX"
}
```
Ejemplo de rechazo por "sin resultado" (400 `error_dominio`):
```json
{ "estacion_id": "1a...", "duracion_spot": "sin resultado", "producto": "Mención", "tarifa_bruta": "500.00" }
→ { "error": { "codigo": "error_dominio", "mensaje": "No se puede guardar la tarifa con la duración «sin resultado». Ve al catálogo Producto Duración y da de alta una duración real para este producto antes de continuar.", ... } }
```
Fragmento de la respuesta (montos como string; `tarifa_neta` calculada + derivados):
```json
{
  "tarifa_plaza_id": "9c...", "anunciante_id": "7f...", "anunciante_nombre": "Televisa Publicidad",
  "tarifa_bruta": "9000.00", "descuento_pct": "10",
  "tarifa_neta": "8100.00", "estacion_nombre": "XHRC-FM",
  "created_by": "admin", "activo": true
}
```
Ejemplo edición del monto (requiere `motivo_cambio`):
```json
{ "tarifa_bruta": "9500.00", "motivo_cambio": "Ajuste de temporada" }
```

### Producto Duración (F0-06) — DuracionSpotCatalogo

**ADR-159 (petición del usuario):** catálogo NUEVO, fuera de la spec BD v2, agregado
DESPUÉS de que F0 ya se diera por completa (ver `f0-00-indice.md`). En su origen estaba
desconectado del enum `DuracionSpot` que usaban Tarifa/Órdenes. **ADR-166: Tarifa
(F0-02) lo consume** para sus selects de Producto/Duración (ahí Duración SÍ es
obligatoria). **ADR-167/168: "Orden de Servicio" (OrdenCliente, F1) también** — ahí
`producto_tarifa` es obligatorio pero `duracion_spot` no, y "sin resultado" no está
prohibido como valor. **ADR-169: "Orden de Transmisión" (OrdenEstacion, F1) también** —
mismo criterio que OrdenCliente (`producto_tarifa` obligatorio, `duracion_spot`
opcional, sin bloquear nada). **ADR-171: con las 3 pantallas conectadas al catálogo,
los enums `DuracionSpot`/`ProductoTarifa` quedaron sin ningún uso real y se eliminaron**
(backend `app/shared/enums.py`, `ProductoTarifa` de `tarifa.py`; frontend los tipos y
constantes `DURACION_SPOT_OPCIONES`/`PRODUCTO_OPCIONES` de `tarifa/types.ts`).

**`/catalogos/duraciones-spot`** — campos: `duracion_spot_catalogo_id`, `producto`
(req., 1–60 caracteres, **texto libre, sin CHECK** — ADR-164: antes reusaba el CHECK
`spot|mencion|control_remoto|patrocinio` de `ProductoTarifa`, ya no),
`descripcion_duracion` (**opcional desde ADR-165**, ≤60 caracteres, **texto libre, sin
CHECK** — a propósito, para poder agregar valores nuevos sin migración; si se deja
vacía/omitida, el servidor la guarda como el literal `"sin resultado"`, equivale a
nulo), `activo`, `created_at`, `updated_at`.
- **Sin duplicado activo (409 `conflicto`):** para la misma combinación `producto` +
  `descripcion_duracion` (AMBOS comparados case-insensitive, ADR-164), no puede existir
  otro registro activo. Dos productos DISTINTOS sí pueden compartir la misma descripción
  (p. ej. "sin duración" para "control remoto" y para "patrocinio").
- **Filtros de lista:** `?activo`, `?q` (busca en `descripcion_duracion`).
- Patrón CRUD estándar (escritura solo **admin** en F0), igual que `Categoria`.

Ejemplo alta:
```json
{ "producto": "spot", "descripcion_duracion": "20" }
```
Ejemplo alta sin duración (se guarda como "sin resultado"):
```json
{ "producto": "mencion" }
→ { "producto": "mencion", "descripcion_duracion": "sin resultado", ... }
```

### Parámetros sensibles y auditoría (F0-03) — mecanismo transversal

Algunos campos de la spec están marcados como **PARÁMETRO SENSIBLE** (p.ej.
`porcentaje_comision_agencia_default`, `dias_credito_default`,
`porcentaje_comision_contrato`; y, fuera de la spec, `TarifaPlaza.tarifa_bruta`/
`descuento_pct` — ADR-099). Al **crear o modificar** uno de ellos, el servicio aplica
—una sola vez, en `core/`— el mecanismo de campo sensible (ver ADR-016):

1. **Permiso por campo:** `field_permissions.verificar(...)`. Por ahora **solo `admin`**
   puede escribir estos campos; cualquier otra área → **403 `sin_permiso`** aunque tuviera
   permiso de escritura del catálogo.
2. **Motivo del cambio:** en **edición**, si el valor cambia, el request DEBE incluir
   `motivo_cambio` (string no vacío); su ausencia → **400 `error_dominio`**. En el **alta**
   NO se exige motivo (es la captura inicial).
3. **Bitácora:** se registra una fila en `LogCambioParametro` (entidad, entidad_id, campo,
   valor anterior/nuevo, usuario, ip, fecha, motivo) en la **misma transacción** que el
   cambio. Editar un campo NO sensible, o "cambiarlo" al mismo valor, **no** genera bitácora.

Notas de request: `motivo_cambio` es un campo **transitorio** del cuerpo de edición (no es
columna ni se devuelve en el `Read`). Los porcentajes viajan como **string** (precisión
`Decimal`, criterio E-4). `LogCambioParametro` se administra desde una pantalla en F5, pero
la tabla y el registro operan desde F0-03.

### Catálogos comerciales (F0-03) — Agencia · Anunciante · Marca · Contrato

Cadena comercial (Agencia ← Anunciante ← Marca/Contrato) sobre el patrón CRUD estándar
(escritura solo **admin** en F0). *Tanda 1: Agencia (Anunciante, Marca y Contrato llegan en
las siguientes tandas).*

**`/catalogos/agencias`** — campos: `agencia_id`, `nombre_agencia` (req., **único**),
`rfc_agencia` (req.), **`porcentaje_comision_agencia_default` (PARÁMETRO SENSIBLE)**,
`activo`, `created_at`, `updated_at`. **ADR-174: ya no tiene `contacto_*`** (contacto
único legado, eliminado por completo — el reemplazo es `ContactoAgencia`, abajo).
**ADR-175:** domicilio ESTRUCTURADO (`calle`, `numero_exterior`, `numero_interior`,
`colonia`, `localidad`, `referencia_domicilio`, `municipio`, `estado`, `pais`,
`codigo_postal`) — mismo mecanismo de autocompletado por `GET /codigos-postales/{cp}`
que ya usan Anunciante/EmpresaFacturadora (ADR-059); Agencia no tenía ningún campo de
domicilio antes. **ADR-065:** `regimen_fiscal` (clave SAT, catálogo `c_RegimenFiscal`,
sugerida desde `ConstantesSistema` grupo `RegimenFiscal` sin FK formal) — el régimen de
la agencia cuando actúa como RECEPTOR de la factura (trato vía agencia). Los 11 campos
(10 de domicilio + `regimen_fiscal`) son nullable y NO son sensibles (solo
`porcentaje_comision_agencia_default` lo es).
- **`nombre_agencia` único (case-insensitive):** los nombres se normalizan colapsando
  espacios; la unicidad ignora mayúsculas/minúsculas (la BD `GRC-OIR` usa collation
  `SQL_Latin1_General_CP1_CI_AS`, case-insensitive; el servicio además compara con `LOWER()`
  para responder **409 `conflicto`** antes del insert).
- **RFC:** mismo formato oficial mexicano de **12-13 caracteres** que F0-01 (se reutiliza el
  regex); se normaliza a mayúsculas.
- **`porcentaje_comision_agencia_default`:** `NUMERIC(5,2)`, rango 0–100 (CHECK
  `ck_agencia_comision`), viaja como **string**. Es sensible: alta y edición pasan por el
  mecanismo de auditoría descrito arriba (`motivo_cambio` requerido al modificarlo).
- **Baja con dependientes:** no se puede desactivar una agencia con **anunciantes activos**
  sin `forzar:true` (→ 409 `dependencias_activas`, `detalles: { anunciantes_activos }`).
- **Derivado (solo lectura):** `anunciantes_count` = nº de anunciantes de la agencia
  (**todos**), calculado por lote (JOIN + COUNT agrupado, sin N+1).
- Búsqueda `?q` sobre nombre y RFC.

**`GET /catalogos/agencias/{id}/historial`** (`catalogos:leer`) — historial de auditoría de
UNA agencia: lee `LogCambioParametro` filtrado por (`entidad="Agencia"`, `entidad_id=id`),
ordenado del **más reciente al más antiguo**. Devuelve una lista de
`{ log_cambio_parametro_id, entidad, entidad_id, campo, valor_anterior, valor_nuevo,
usuario, ip, motivo_cambio, fecha_cambio }`. 404 si la agencia no existe.
- **Alcance:** lectura acotada a una entidad para la sección "Historial de cambios" del
  panel; la **administración completa** de auditoría es de F5 (ver ADR-021).

Ejemplo alta de agencia:
```json
{
  "nombre_agencia": "Publicidad Total", "rfc_agencia": "PTO950101ABC",
  "porcentaje_comision_agencia_default": "15.00"
}
```
Ejemplo edición del % sensible (motivo requerido):
```json
{ "porcentaje_comision_agencia_default": "12.50", "motivo_cambio": "Renegociación anual" }
```

**`/catalogos/anunciantes`** — campos: `anunciante_id`, **`agencia_id` (FK NULL = directo)**,
`nombre_comercial` (req.), `nombre_fiscal` (req., el que va en la factura),
`rfc_anunciante` (req.), `localizacion` (legado, texto libre, se conserva intacto),
**domicilio ESTRUCTURADO (ADR-059):** `calle`, `numero_exterior`, `numero_interior`,
`colonia`, `localidad`, `referencia_domicilio`, `municipio`, `estado`, `pais` (default
`"MEX"`), `codigo_postal` — mismo mecanismo de autocompletado que Agencia/
EmpresaFacturadora, ver `GET /catalogos/codigos-postales/{cp}` abajo; todos nullable,
la captura real es 100% con estos campos, `localizacion` coexiste sin migrarse,
**`regimen_fiscal`** (ADR-065, clave SAT sugerida desde `ConstantesSistema` grupo
`RegimenFiscal`, sin FK formal — régimen del anunciante como RECEPTOR de una factura
directa sin agencia), **`uso_cfdi_default`** (ADR-065, ídem, grupo `UsoCFDI` — SOLO
sugerencia que precarga `FacturaCliente.uso_cfdi` si el receptor es directo; si el
receptor es la Agencia no hay default, se captura a mano por factura),
`referencia_anunciante`, **`dias_credito_default` (PARÁMETRO SENSIBLE, entero ≥0)**,
**`monto_maximo_credito` (PARÁMETRO SENSIBLE, ADR-277, Decimal string nullable — tope de
crédito; `NULL` o `<=0` no valida nada al capturar una `OrdenCliente`, ver la ficha de
F1)**, `activo`, timestamps. **ADR-174: ya no tiene `contacto_*`** (contacto único
legado, eliminado por completo — el reemplazo es `ContactoAnunciante`, abajo).
- **Vía agencia / Directo:** `agencia_id` NULL ⇒ el anunciante es directo (sin agencia). Si
  se envía, debe existir (→ 404 si no). Filtro de lista **`?relacion=todas|via_agencia|directo`**
  (dimensión independiente de `?activo`).
- **`dias_credito_default`:** entero ≥0 (CHECK `ck_anunciante_dias_credito`). Es sensible:
  alta y edición pasan por el mecanismo de auditoría (motivo requerido al modificarlo).
- **`monto_maximo_credito`** (ADR-277): Decimal nullable, viaja como string. También
  sensible — mismo mecanismo de auditoría (motivo requerido al modificarlo); `NULL` =
  sin tope capturado (no se inventa un default numérico).
- **RFC:** mismo formato 12-13 que Agencia/Afiliado (no único).
- **Derivados (solo lectura):** `agencia_nombre` (`nombre_agencia` de la agencia, o `null`
  si es directo) y `marcas_count` (nº de marcas del anunciante, **todas**). Calculados por
  lote (sin N+1); no se aceptan en Create/Update.
- **Baja con dependientes:** anunciante con **marcas activas** → 409 `dependencias_activas`
  (`detalles: { marcas_activas }`) salvo `forzar:true`. *(La validación por contratos
  activos se añade en la tanda 3.)*
- Búsqueda `?q` sobre nombre comercial, nombre fiscal y RFC.
- **`GET /catalogos/anunciantes/agencia/{agencia_id}`** (`catalogos:leer`): anunciantes de
  una agencia, paginado con los filtros `?page&size&activo&q`. Alimenta la sección
  "Anunciantes representados" del panel de detalle de Agencia.
- **`GET /catalogos/anunciantes/{id}/historial`** (`catalogos:leer`): historial de auditoría
  del anunciante (cambios de `dias_credito_default` y, ADR-277, `monto_maximo_credito`),
  más reciente primero. Mismo formato y alcance acotado que el de Agencia (ver ADR-021).

Ejemplo alta directo (sin agencia) con días de crédito:
```json
{
  "nombre_comercial": "Refrescos del Valle", "nombre_fiscal": "Refrescos del Valle SA de CV",
  "rfc_anunciante": "RVA950101AB1", "dias_credito_default": 30
}
```

**`/catalogos/marcas`** — campos: `marca_id`, `anunciante_id` (req., FK), `nombre_marca`
(req.), `activo`, `created_at`, `updated_at`. **Se administra anidada dentro del Anunciante**
(no tiene entrada de sidebar propia), igual que Estación dentro de Afiliado.
- CRUD estándar + **`GET /catalogos/marcas/anunciante/{anunciante_id}`** (`catalogos:leer`):
  marcas de un anunciante, paginado con los filtros `?page&size&activo&q`. Alimenta el panel
  anidado de la pantalla de anunciantes.
- El `anunciante_id` debe existir (→ 404 si no). Sin campos sensibles.

**`/catalogos/contratos`** — campos: `contrato_id`, `anunciante_id` (req., FK),
`numero_contrato` (req.), `nombre_contrato` (req.), `fecha_inicio_contrato` (req.),
`fecha_fin_contrato` (req.), `monto_contrato` (Decimal, string), **`porcentaje_comision_contrato`
(PARÁMETRO SENSIBLE, Decimal string, nullable)**, `condiciones_comerciales`,
`estado_contrato` (ENUM, **solo lectura vía CRUD**), `archivo_contrato_path`,
`observaciones_contrato`, `activo`, `created_by`, timestamps.
- **Fechas:** `fecha_fin_contrato >= fecha_inicio_contrato` → 422 (schema) o 400
  `error_dominio` (servicio, en edición parcial con valores efectivos).
- **`porcentaje_comision_contrato`:** NUMERIC(5,2) nullable (CHECK `NULL o 0..100`).
  Sobreescribe el % default de la agencia cuando tiene valor. Es sensible: se audita en el
  **alta solo si se captura** un valor, y en la edición cuando cambia (motivo requerido,
  solo Admin). Viaja como **string**.
- **`created_by`:** username del capturista (texto, no FK; lo fija el servidor).
- **`estado_contrato`:** `vigente|suspendido|finalizado|cancelado`. **NO** se cambia por el
  `PUT` genérico (no está en Create/Update); se crea en `vigente` y se transiciona por el
  endpoint dedicado (abajo). Es una dimensión **independiente** de `activo` (baja lógica).
- **Adjuntos (PDF):** `archivo_contrato_path` = prefijo `contratos/<numero_contrato>/`
  (recalculado si cambia el número). La subida/descarga real está **implementada** (ADR-027);
  ver endpoints de adjuntos abajo. Backend de almacenamiento por `STORAGE_BACKEND` (local|s3).
- **Derivados (solo lectura):** `anunciante_nombre` (`nombre_comercial`) y `anunciante_rfc`
  (`rfc_anunciante`) del anunciante, calculados por lote (sin N+1).
- **Filtro por estado:** la lista acepta **`?estado=vigente|suspendido|finalizado|cancelado`**
  (además de `?activo` y `?q`). Alimenta las pills Todos/Vigentes/Finalizados de la pantalla.
- Búsqueda `?q` sobre número y nombre del contrato.
- **`GET /catalogos/contratos/{id}/historial`** (`catalogos:leer`): historial de auditoría
  del contrato (cambios de `porcentaje_comision_contrato`), más reciente primero. Mismo
  formato y alcance acotado que Agencia/Anunciante (ADR-021).

**`GET /catalogos/contratos/anunciante/{anunciante_id}`** (`catalogos:leer`) — contratos de
un anunciante, paginado con `?page&size&activo&q`. Alimenta la sección "Contratos" del panel
de detalle de Anunciante.

**`POST /catalogos/contratos/{id}/estado-contrato`** (`catalogos:editar`) — transiciona
`estado_contrato` validando la **máquina de estados**. Cuerpo: `{ "estado": "suspendido" }`.
- Transiciones permitidas: `vigente→{suspendido,finalizado,cancelado}`,
  `suspendido→{vigente,cancelado}`, `finalizado→{cancelado}`, `cancelado→∅` (terminal).
- Transición no permitida → **409 `transicion_invalida`** (`detalles` lista las permitidas).
  Transicionar al mismo estado es idempotente (no cambia nada). No afecta `activo`.

**Adjuntos (PDF) del contrato** (ADR-027) — bucket **privado**; los PDF se sirven SIEMPRE
por el backend (nunca URL pública). El cliente maneja solo el **nombre** de archivo; la clave
S3 la compone el servidor a partir del prefijo del propio contrato (bloquea *path traversal*).
El backend de almacenamiento (local o S3) se elige por `STORAGE_BACKEND`.

- **`GET /catalogos/contratos/{id}/adjuntos`** (`catalogos:leer`) — lista los PDF del
  contrato. Devuelve `[{ "nombre", "tamano_bytes", "modificado_en" }]`.
- **`POST /catalogos/contratos/{id}/adjuntos`** (`catalogos:editar`) — sube un PDF.
  `multipart/form-data` con el campo **`archivo`**. Valida tipo (extensión `.pdf` + *magic
  bytes* `%PDF-`) y tamaño (`S3_MAX_PDF_BYTES`, default 10 MB). Respuesta **201** con
  `{ "nombre", "tamano_bytes", "modificado_en" }`. Un nombre repetido **sobrescribe**.
  Errores: **400 `archivo_no_pdf`** (no es PDF), **413 `archivo_muy_grande`** (excede tamaño).
- **`GET /catalogos/contratos/{id}/adjuntos/{nombre}`** (`catalogos:leer`) — descarga/sirve el
  PDF (`application/pdf`, `Content-Disposition: inline`). El nombre se sanea.
- **`DELETE /catalogos/contratos/{id}/adjuntos/{nombre}`** (`catalogos:editar`) — elimina el
  PDF. Respuesta **204** (idempotente).
- Común: contrato inexistente → **404 `no_encontrado`**; almacenamiento no disponible →
  **502 `almacenamiento_no_disponible`**.

Ejemplo alta de contrato (sin `estado_contrato` ni `archivo_contrato_path`):
```json
{
  "anunciante_id": "3f...", "numero_contrato": "C-2026-001", "nombre_contrato": "Campaña anual",
  "fecha_inicio_contrato": "2026-01-01", "fecha_fin_contrato": "2026-12-31",
  "monto_contrato": "500000.00", "porcentaje_comision_contrato": "8.50"
}
```

### Catálogos de facturación/finanzas (F0-04) — EmpresaFacturadora · Vendedor · Categoria

Catálogos de apoyo (menú "Soporte") sobre el patrón CRUD estándar (escritura solo **admin**
en F0). `MetodoPago`/`CuentaContable` se difieren a F0-05 y `LayoutFactura` se omite (ADR-022).

**`/catalogos/empresas-facturadoras`** — campos: `empresa_facturadora_id`, `nombre_empresa`
(req.), `rfc_empresa` (req., **único**), `direccion_empresa` (legado, texto largo
NVARCHAR(MAX), se conserva intacto), **domicilio ESTRUCTURADO (ADR-059):** `calle`,
`numero_exterior`, `numero_interior`, `colonia`, `localidad`, `referencia_domicilio`,
`municipio`, `estado`, `pais` (default `"MEX"`), `codigo_postal` — mismo mecanismo de
autocompletado que Agencia/Anunciante (ver `GET /catalogos/codigos-postales/{cp}`
abajo), todos nullable, la captura real es 100% con estos campos,
**`regimen_fiscal`** (ADR-065, clave SAT sugerida desde `ConstantesSistema` grupo
`RegimenFiscal`, sin FK formal — régimen del EMISOR, se timbra directo de esta columna),
`activo`, `created_at`, `updated_at`.
- **RFC** formato MX 12-13 (reutiliza el regex de F0-01); único → RFC repetido = **409
  `conflicto`**. Búsqueda `?q` sobre nombre y RFC.

**`GET /catalogos/codigos-postales/{codigo_postal}`** (`catalogos:leer`, ADR-059) —
mecanismo TRANSVERSAL de autocompletado de domicilio, compartido por Agencia/Anunciante/
EmpresaFacturadora. Fuente: catálogo SEPOMEX propio sembrado en la BD (tabla
`asentamiento_postal`, solo lectura vía API — sin alta/edición/baja, se siembra con
`backend/scripts/cargar_codigos_postales.py`), NO una API externa en vivo. Devuelve
`list[{ codigo_postal, asentamiento, tipo_asentamiento, municipio, estado, ciudad, pais
}]` — **puede haber varias** colonias para un mismo CP (el front las ofrece en un
selector) o **ninguna** (CP no sembrado/no existente — la captura sigue siendo 100%
manual, nunca bloquea el formulario). Sin filtros ni paginación.

**`/catalogos/vendedores`** — campos: `vendedor_id`, `nombre_vendedor` (req.),
`email_vendedor`, **`porcentaje_comision_default` (PARÁMETRO SENSIBLE, string 0–100)**,
`activo`, `created_at`, `updated_at`.
- El % es sensible: **mismo mecanismo que F0-03** (permiso por campo → motivo requerido al
  cambiar → `LogCambioParametro`; alta audita con `anterior=null`). Viaja como string.
- **`GET /catalogos/vendedores/{id}/historial`** (`catalogos:leer`): historial de cambios
  del % (más reciente primero; alcance acotado, ADR-021).
- Búsqueda `?q` sobre nombre y correo.

**`/catalogos/categorias`** — campos: `categoria_id`, `nombre_categoria` (req., **único
case-insensitive**), `descripcion_categoria` (texto largo), `activo`, `created_at`,
`updated_at`. Nombre duplicado (ignorando mayúsculas/espacios) → **409 `conflicto`**.

**Usuario (modelo base, sin endpoints en F0-04):** la tabla `usuario` y su seed (1 admin
`dev.admin`) se crean para el RBAC; su **pantalla y endpoints** son de F5 (ADR-023).

### Constantes del sistema y cuenta contable (F0-05) — ConstantesSistema · CuentaContable

Último módulo de F0. Catálogos SAT/timbrador (menú **"Configuración"**) que F2 consume al
preparar el archivo plano del timbrador, y catálogo contable (menú **"Soporte"**). Escritura
solo **admin**; lectura para todas las áreas (para el operador son de solo lectura).

**`/catalogos/constantes`** — campos: `constante_sistema_id`, `grupo` (req., uno de los 10
grupos), `clave` (req.), `descripcion` (req.), `valor` (opcional), `activo`, `created_at`,
`updated_at`. Grupos válidos: `TipoComprobante`, `Serie`, `RegimenFiscal`, `ClaveProdServ`,
`ClaveUnidad`, `UsoCFDI`, `FormaPago`, `MetodoPago`, `MonedaSAT` (los 9 SAT/timbrador) y
**`MotivoCambio`** (ADR-178, el único NO fiscal — grupo inválido → **422**).
- **Unicidad `(grupo, clave)`** case-insensitive: la misma clave puede repetirse entre grupos,
  pero no dentro de uno → duplicado en el mismo grupo = **409 `conflicto`**. `grupo`/`clave` no
  se editan (identidad natural): el `PUT` solo cambia `descripcion` y `valor`.
- **Excepción, SOLO en el grupo `MotivoCambio` (ADR-178):** ahí la Clave agrupa varias
  Descripciones seleccionables de una misma pantalla/sección (p.ej. "CambioFecha" con 2+
  motivos) — por diseño NO es única. En vez de responder 409, el servidor le agrega un
  sufijo numérico secuencial antes de guardar: `clave="CambioFecha"` → se persiste como
  `"CambioFecha_1"` la primera vez, `"CambioFecha_2"` la siguiente, etc. (secuencia
  independiente por cada clave base, case-insensitive). Los demás 9 grupos NO cambian.
- **`GET /catalogos/constantes?grupo=<grupo>`**: además de `page/size/activo/q`, filtra por
  grupo. Búsqueda `?q` sobre clave, descripción y grupo.
- **`GET /catalogos/constantes/conteos?solo_activos=<bool>`** (`catalogos:leer`): conteo por
  grupo para las pills (devuelve los 10 grupos, con 0 si están vacíos).

**`POST /catalogos/constantes/importar`** (`catalogos:crear`, solo **admin**) — carga masiva
CSV. `multipart/form-data`: `archivo` (.csv), `commit` (bool, default `false`),
`modo_duplicados` (`actualizar` | `omitir` | `rechazar`, default `actualizar`).
- **Flujo dry-run → confirmar (stateless):** con `commit=false` devuelve el reporte de qué se
  haría **sin escribir**; el cliente re-sube el mismo archivo con `commit=true` para aplicar.
  El archivo se procesa en memoria y **no se persiste** en el servidor.
- **Columnas:** `grupo,clave,descripcion,valor,activo` (encabezado; UTF-8 con/ sin BOM;
  delimitador `,` o `;`). **Validación estructural** (columnas faltantes, vacío, no-UTF-8) →
  **400 `archivo_invalido`**; exceso de tamaño/filas (2 MB / 5 000 por defecto, configurables)
  → **413 `archivo_muy_grande`**; extensión ≠ `.csv` → **400 `archivo_invalido`**.
- **Import parcial:** las filas válidas entran; las inválidas se reportan con su motivo.
  Duplicados: `actualizar` (upsert, idempotente), `omitir` o `rechazar`; duplicado **dentro
  del archivo** → segunda fila rechazada. Las filas válidas se aplican en **una transacción**.
- **Reporte (200):** `{ commit, total_filas, creadas, actualizadas, omitidas, rechazadas,
  errores_estructura, filas: [ { numero, grupo, clave, estado, motivo } ] }` donde `estado` ∈
  `creada | actualizada | omitida | rechazada`.

**`POST /catalogos/constantes/motivos-cambio`** (ADR-246, permiso **angosto**
`motivos_cambio:crear` — **ventas** y **dirección**, NO el `catalogos:crear` general de
arriba) — alta rápida de un motivo nuevo desde los 4 combos "Motivo del cambio"
(Tarifa/Orden de Servicio × fecha y comisión/Orden de Transmisión × tarifa), sin pasar por
la pantalla de Constantes del Sistema. Body: `{ clave_base, descripcion }` — **sin**
`grupo`: el servidor lo fuerza siempre a `MotivoCambio`, nunca llega del cliente (así el
endpoint no puede dar de alta nada fuera de ese grupo, aunque el área tenga el permiso).
Responde **201** con el `ConstanteSistemaRead` completo (`clave` ya con el sufijo
secuencial, p.ej. `clave_base="CambioComision"` → `clave="CambioComision_3"` si ya había 2).

**`/catalogos/cuentas-contables`** — campos: `cuenta_contable_id`, `codigo_cuenta` (req.,
**único case-insensitive**), `nombre_cuenta` (req.), `tipo_cuenta` (req., ENUM:
`ingreso | costo | gasto | activo | pasivo`; inválido → **422**), `activo`, `created_at`,
`updated_at`. Código duplicado → **409 `conflicto`**. Patrón CRUD estándar (sin carga CSV por
ahora; el helper de importación quedó reutilizable — ADR-025). Búsqueda `?q` sobre código y nombre.

## Órdenes (F1)

Permiso base `ordenes`. **Matriz RBAC** (propuesta §9, columna "Órdenes"): **Ventas**
captura (`ordenes:crear`/`editar`, implica `leer`); **Facturación, Tesorería, CxC, CxP,
Dirección/Finanzas** solo leen (`ordenes:leer`); **Nóminas** sin acceso (403 en
cualquier endpoint). **Admin es superusuario en TODOS los módulos** (desviación
explícita de la matriz de la propuesta, decisión del equipo — ver `app/core/security.py`,
`_nivel()`): tiene captura sobre Órdenes aunque la propuesta original solo le daba
lectura, además del canal de comisiones (ver abajo), que también puede usar Dirección.

Estas 4 entidades NO usan el patrón CRUD estándar de catálogos: no tienen `activo` (baja
lógica) — usan sus propias máquinas de estado (`estatus_orden`, `estatus`).

### Lectura (Tanda 3)

**`GET /ordenes/clientes`** (`ordenes:leer`) — lista paginada de `OrdenCliente`.
Filtros: `?q` (folio/número de orden/**anunciante**, ADR-285), `?estatus_orden`,
`?anunciante_id`, `?agencia_id`, `?vendedor_principal_id`, `?contrato_id`,
`?listas_para_cerrar` (ADR-285: bandeja "listas para cerrar" del sidebar — todas sus OE
`cerrada`, al menos una OE), `?activas` (ADR-285: excluye `facturada`/`cobrada`/
`cancelada`). Orden por defecto: `created_at` **descendente** (ADR-285 — antes
ascendente, lo compensaba el frontend con su propio `.sort()`, ya quitado). Campos: los
36 de la spec BD v2 + 4 extensiones aditivas (comisiones snapshot ADR-029, campos de
cierre ADR-034, `oe_count` ADR-285 — conteo de OE hijas, resuelto en lote por página) —
ver docstring de `app/modules/ordenes/orden_cliente.py`. Montos/% como **string**
(ADR-015).
- **`GET /ordenes/clientes/{id}`** — uno (404 si no existe).
- **`GET /ordenes/clientes/{id}/historial-comisiones`** — historial de cambios a parámetros
  sensibles de la OC (más reciente primero; mismo mecanismo `LogCambioParametro` que los
  catálogos, `entidad="OrdenCliente"`). A pesar del nombre (histórico, de cuando solo
  auditaba comisiones — ADR-029), desde **ADR-180** también incluye cambios a
  `fecha_inicio_campania`/`fecha_fin_campania` (ver `PUT /ordenes/clientes/{id}` abajo) —
  el filtro es por `(entidad, entidad_id)`, no por campo, así que ambos tipos comparten
  el mismo endpoint/respuesta.

**`GET /ordenes/estaciones`** (`ordenes:leer`) — lista paginada de `OrdenEstacion`.
Filtros: `?q` (folio/**estación/afiliado/OC de origen**, ADR-285), `?orden_id` (OE de una
OC — lo usa el panel de detalle de OrdenCliente), `?estacion_id`, `?plaza_id`,
`?anunciante_id`, `?estatus`, `?tiene_incidencias` (ADR-285: pills "Con incidencias"/"Sin
incidencias" de Verificaciones). `estatus` es un ciclo de vida **propio e independiente**
del de la OC (ver ADR-030). Orden por defecto: `created_at` **descendente** (ADR-285,
mismo fix que OrdenCliente).
- **`GET /ordenes/estaciones/{id}`** — uno (404 si no existe).
- **`GET /ordenes/estaciones/{id}/dias`** — periodo de transmisión día a día
  (`OrdenEstacionDia`, ADR-030: `spots_solicitados`/`asignados`/`programados`), ordenado
  por `fecha_transmision`.
- **`GET /ordenes/estaciones/{id}/historial-tarifa`** (ADR-102) — veces que `precio_spot`
  se apartó de la tarifa sugerida del catálogo; mismo shape/endpoint que
  `GET /catalogos/tarifas/{id}/historial` (`entidad="OrdenEstacion"`).
- **"Material a Transmitir" — audios (ADR-103):**
  - **`GET /ordenes/estaciones/{id}/audios`** — lista los audios subidos, ordenados
    (`orden=0` es el DEFAULT).
  - **`POST /ordenes/estaciones/{id}/audios`** (`ordenes:editar`, `multipart/form-data`,
    campo `archivo`) — sube un audio (mp3/wav/ogg, ≤ `S3_MAX_AUDIO_BYTES` = 15 MB) y lo
    agrega a la lista; **400** (`archivo_no_permitido`) si el formato/tamaño no cumple.
  - **`GET /ordenes/estaciones/{id}/audios/{audio_id}/archivo`** (`ordenes:leer`) —
    descarga el audio (`Content-Disposition: attachment`, nombre original).
  - **`DELETE /ordenes/estaciones/{id}/audios/{audio_id}`** (`ordenes:editar`, 204) —
    quita el audio de la lista (el objeto en S3 no se borra); los que quedan se
    renumeran y cualquier día que lo tuviera asignado vuelve al default.
  - **`PUT /ordenes/estaciones/{id}/dias/{dia_id}/audio`** (`ordenes:editar`) — body
    `{orden_estacion_audio_id: string | null}`; asigna (o quita) el audio de UN día
    puntual, independiente de `dias`/`PUT /{id}` (ver ADR-103 para el porqué).
- **"Evidencias de lo Transmitido" — audios (ADR-119):** mismo patrón que "Material a
  Transmitir", pero **lista PLANA** (sin `orden` ni default/override por día — la OE
  siempre existe cuando se captura, no hay staging).
  - **`GET /ordenes/estaciones/{id}/evidencias`** — lista las evidencias subidas.
  - **`POST /ordenes/estaciones/{id}/evidencias`** (`ordenes:editar`,
    `multipart/form-data`, campo `archivo`) — sube una evidencia (mp3/wav/ogg, ≤
    `S3_MAX_AUDIO_BYTES` = 15 MB); **400** (`archivo_no_permitido`) si no cumple.
  - **`GET /ordenes/estaciones/{id}/evidencias/{evidencia_id}/archivo`**
    (`ordenes:leer`) — descarga (`Content-Disposition: attachment`, nombre original).
  - **`DELETE /ordenes/estaciones/{id}/evidencias/{evidencia_id}`** (`ordenes:editar`,
    204) — quita la evidencia (el objeto en S3 no se borra); no afecta a las demás.
- **"Formato de Horarios Reales" (ADR-123):** junto a Evidencias en la misma pantalla —
  misma lista PLANA, pero acepta CUALQUIER formato salvo ejecutables/scripts (único
  endpoint del sistema con lista NEGRA en vez de blanca; además rechaza cualquier
  contenido con firma de ejecutable de Windows, "MZ", sin importar la extensión).
  - **`GET /ordenes/estaciones/{id}/formatos-reales`** — lista los archivos subidos.
  - **`POST /ordenes/estaciones/{id}/formatos-reales`** (`ordenes:editar`,
    `multipart/form-data`, campo `archivo`) — sube un archivo de cualquier formato, ≤
    `S3_MAX_FORMATO_REAL_BYTES` (20 MB); **400** (`archivo_no_permitido`) si la extensión
    es de ejecutable/script, o si el contenido es un ejecutable de Windows.
  - **`GET /ordenes/estaciones/{id}/formatos-reales/{formato_real_id}/archivo`**
    (`ordenes:leer`) — descarga (`Content-Disposition: attachment`, nombre original).
  - **`DELETE /ordenes/estaciones/{id}/formatos-reales/{formato_real_id}`**
    (`ordenes:editar`, 204) — quita el archivo (el objeto en S3 no se borra); no afecta
    a los demás.
- **"Carga de Órdenes Reales Desde Layout" (ADR-146/ADR-147/ADR-148/ADR-149/ADR-150):** junto a
  Evidencias/Formato de Horarios Reales en la misma pantalla — misma lista PLANA, pero
  lista BLANCA de extensiones (csv — el formato principal — xlsx, xls, txt).
  - **`GET /ordenes/estaciones/{id}/layout-reales`** — lista los archivos subidos.
  - **`POST /ordenes/estaciones/{id}/layout-reales`** (`ordenes:editar`,
    `multipart/form-data`, campo `archivo`) — sube csv/xlsx/xls/txt, ≤
    `S3_MAX_LAYOUT_REALES_BYTES` (10 MB); **400** (`archivo_no_permitido`) si la
    extensión no es una de esas 4. csv/txt no tienen firma de contenido verificable
    (texto plano) — la lista blanca de extensión es la única defensa para esos 2.
    Responde `{archivo, aplicados, nuevos, errores}`
    (`OrdenEstacionLayoutRealSubidoRead`): el archivo se guarda siempre; si es `.csv`,
    **ADR-147/ADR-149** lo parsea (columnas `Estacion, Fecha, Hora` — **ADR-247,
    petición del usuario: el layout que se comunica al afiliado ya no incluye
    `Spots`**, cada fila del archivo representa un spot; `Spots` se sigue aceptando
    como columna OPCIONAL por robustez si algún archivo todavía la trae, pero no se
    documenta ni se exige — default 1), agrupa las filas VÁLIDAS por `fecha_transmision`
    + `hora_inicio` exactas y SUMA sus `Spots` dentro de cada grupo (`Estacion` debe
    coincidir normalizada con la de esta OE). **ADR-174b** (reemplaza el criterio de
    emparejamiento de ADR-147/149/157, que era por fecha+hora EXACTA): cada grupo se
    reagrupa por FECHA solamente y se empareja, dentro de cada fecha, CRONOLÓGICAMENTE
    contra los días YA programados de esa fecha (ambos lados ordenados por hora, 1º
    con 1º, 2º con 2º...):
    - Un par emparejado → `aplicados`
      (`{orden_estacion_dia_id, fecha_transmision, hora_inicio, spots, hora_real}` —
      `hora_inicio` es la PROGRAMADA, sin cambio; `hora_real` SIEMPRE trae la hora que
      reportó el archivo para ese par — **ADR-247**, antes solo si diferían de la
      programada. Ya NO se audita ningún "cambio de horario" como `Incidencia`
      automática al avanzar — comparar contra una única `hora_inicio` programada era,
      en la práctica, comparar contra una PROYECCIÓN (un día con varios spots
      programados a la misma hora, no horarios reales distintos por spot). El
      frontend decide, comparando `hora_real` contra la VENTANA completa programada
      de ese día (`hora_inicio`–`hora_fin`), si vale la pena marcarla "fuera de
      horario" — solo visual, nunca bloquea el avance).
    - Programados de esa fecha que sobran (el archivo trajo menos registros de los
      programados) → `aplicados` con `spots=0` (faltante, ADR-157, sin cambio, sin
      `hora_real`).
    - Grupos del archivo que sobran (más registros de los programados para esa fecha,
      o una fecha sin ningún día programado) → `nuevos`
      (`{fecha_transmision, hora_inicio, spots}` — propuesta de día NUEVO a crear al
      avanzar a 2.3; nada se crea aquí). Si la suma da 0, no se puede crear un día
      sin spots y se reporta en `errores` en su lugar.

    `errores` trae `{fila, motivo}` por cada fila ignorada (estación distinta, valor
    inválido) — NUNCA tumba el resto del archivo; un archivo ilegible o sin los
    encabezados mínimos devuelve un único error con `fila=0`. xlsx/xls/txt:
    `aplicados`/`nuevos`/`errores` vacíos (sin parseo definido todavía). El frontend
    usa `aplicados`+`nuevos` para REEMPLAZAR COMPLETO lo cargado en "Capturar Reales"
    — un día que no viene en el archivo vuelve a su valor programado; el usuario igual
    debe presionar "Avanzar a 2.3" para persistir (incluidos los días nuevos).
  - **`GET /ordenes/estaciones/{id}/layout-reales/{layout_real_id}/archivo`**
    (`ordenes:leer`) — descarga (`Content-Disposition: attachment`, nombre original).
  - **`DELETE /ordenes/estaciones/{id}/layout-reales/{layout_real_id}`**
    (`ordenes:editar`, 204) — quita el archivo (el objeto en S3 no se borra); no afecta
    a los demás. **ADR-148/ADR-150**: el frontend llama esto automáticamente, al
    desmontar la pantalla de "Capturar Reales" sin haber avanzado, por cada layout
    subido EN ESA SESIÓN (no uno de una sesión anterior ya avanzada) — sin importar
    la vía de salida (botón "Cancelar" o cualquier otra).
- **"Formato de Horarios Reales Enviado al Cliente" (ADR-146):** mismo patrón que
  "Formato de Horarios Reales" — lista NEGRA igual de amplia, PERO además excluye audio
  (mp3/wav/ogg y variantes comunes: m4a, aac, flac, wma, aiff, opus, mid, midi).
  - **`GET /ordenes/estaciones/{id}/formatos-reales-cliente`** — lista los archivos
    subidos.
  - **`POST /ordenes/estaciones/{id}/formatos-reales-cliente`** (`ordenes:editar`,
    `multipart/form-data`, campo `archivo`) — sube cualquier formato salvo
    ejecutables/scripts/audio, ≤ `S3_MAX_FORMATO_REAL_CLIENTE_BYTES` (20 MB); **400**
    (`archivo_no_permitido`) si no cumple.
  - **`GET /ordenes/estaciones/{id}/formatos-reales-cliente/{formato_real_cliente_id}/archivo`**
    (`ordenes:leer`) — descarga (`Content-Disposition: attachment`, nombre original).
  - **`DELETE /ordenes/estaciones/{id}/formatos-reales-cliente/{formato_real_cliente_id}`**
    (`ordenes:editar`, 204) — quita el archivo (el objeto en S3 no se borra); no afecta
    a los demás.
- **`POST /ordenes/estaciones/{id}/dias/{dia_id}/cancelar`** (`ordenes:editar`, ADR-104)
  — "Cancelar transmisión" de UN día puntual, en cualquier momento (sin candado de
  `estatus`). Body `{motivo: string}` (obligatorio, 1–500 caracteres). Marca el día como
  `cancelada=true` (nunca se borra), genera una `Verificacion` (`spots_verificados=0`) y
  una `Incidencia` tipo `spot_no_emitido` con `monto_ajuste` negativo, y recalcula
  `importe_estacion`/`importe_oir`/`importe_emisora` de la OE excluyendo ese día (libera
  su cupo en el balance de spots de la OC). Responde `OrdenEstacionRead` actualizado.
  Errores: **404** si el día no existe o no pertenece a esa OE; **409**
  (`estado_invalido`) si el día ya tiene una `Verificacion` (ya cancelado, o ya pasó por
  el flujo normal `POST .../reales`); **400** (`dominio`) si cancelarlo dejaría los spots
  bonificables de la OE por encima de los spots restantes.

**`GET /ordenes/verificaciones`** (`ordenes:leer`) — lista **plana** (no solo anidada bajo
una OE) de `Verificacion`, una fila por día verificado — refleja la pantalla
"Verificaciones" del frontend. Filtros: `?orden_estacion_id` (JOIN vía
`orden_estacion_dia`), `?reconciliada`.
- **`GET /ordenes/verificaciones/{id}`** — una (404 si no existe).

**`GET /ordenes/incidencias`** (`ordenes:leer`) — lista **plana** de `Incidencia` —
refleja la pantalla "Incidencias" del frontend. Filtros: `?q` (descripción),
`?orden_estacion_id`, `?tipo_incidencia` (`faltante|excedente|cambio_horario|
cambio_fecha|spot_no_emitido`), `?resolucion` (`pendiente|aceptada|credito_cliente|
descuento_afiliado|sin_resolucion`).
- **`GET /ordenes/incidencias/{id}`** — una (404 si no existe).
- Sin alta manual ni edición de `resolucion` todavía (Tanda 5): el frontend no tiene
  pantalla para eso hoy (ver docstring de `incidencia.py`, ADR-031) — se difiere hasta
  que exista un consumidor real.

### Escritura (Tanda 5)

**`POST /ordenes/clientes`** (`ordenes:crear`) — alta de "Orden de Servicio"
(OrdenCliente). El servicio calcula
`anio_venta`/`mes_venta`/`total_dias_campania`/`subtotal`/`iva`/`total` y el
`folio_orden` (correlativo global `OC-{año}-####`, nunca se acepta del cliente); valida
que `contrato_id`/`marca_id` (si vienen) pertenezcan al `anunciante_id` de la orden.
**ADR-100:** nace DIRECTO en `capturada` — no hay checklist ni paso intermedio (`recibida`
sigue en el enum por la spec, pero queda inalcanzable por este flujo). Los 3 % de
comisión pueden capturarse aquí libremente (Ventas) — es alta, no "cambio", así que por
default no pide motivo (ADR-029). **ADR-249 (petición del usuario) — excepción puntual:**
si alguno de los 3 % capturados diverge del sugerido del catálogo
(`Vendedor.porcentaje_comision_default`/`Agencia.porcentaje_comision_agencia_default`,
tolerancia `0.01`), SÍ exige `motivo_cambio_comision` (campo TRANSITORIO, no es columna,
compartido entre los 3 % igual que en edición) — **400 `error_dominio`** si falta. Se
audita en `LogCambioParametro` con ese motivo (antes siempre `motivo=None` en el alta).
Si todos coinciden con el catálogo, sigue sin pedir nada (ADR-029 intacto para ese caso).
**ADR-167/168:** `producto_tarifa` (**req.**, 1–60 caracteres, **NUEVO** — no confundir
con `producto`, la "Campaña" en texto libre; ADR-168: obligatorio al crear, igual que
`OrdenEstacion.producto_tarifa`, ADR-106) y `duracion_spot` (opcional, ≤60 caracteres,
**texto libre desde ADR-167** — antes CHECK `20s|30s|60s` y obligatorio) se eligen del
catálogo Producto Duración (F0-06), mismo origen que Tarifa (ADR-166) pero SIN ninguna
validación que rechace "sin resultado" en `duracion_spot` — a diferencia de Tarifa, es un
valor tan válido como cualquier otro aquí (y, de cualquier forma, nunca aparece como
opción seleccionable en el formulario).
- **`PUT /ordenes/clientes/{id}`** (`ordenes:editar`) — edición normal. **409** si la
  orden está en un estado congelado (`orden_cerrada`/`facturada`/`cobrada`). Recalcula
  totales si cambian `total_spots`/`precio_unitario` o las fechas de campaña. **No**
  acepta los 3 campos de comisión (`extra="forbid"` — 422 si se incluyen).
  - **`motivo_cambio_fecha` (ADR-180, petición del usuario):** campo TRANSITORIO (no es
    columna) requerido solo si `fecha_inicio_campania`/`fecha_fin_campania` de verdad
    cambian respecto al valor guardado (un solo motivo cubre ambas, mismo criterio que
    `TarifaPlazaUpdate.motivo_cambio`, ADR-099) — **400 `error_dominio`** si falta.
    Auditado en `LogCambioParametro` (`entidad="OrdenCliente"`, un registro por campo que
    de verdad cambió) **sin** pasar por el candado de permiso de campo (que bloquearía a
    Ventas, única área que edita OC) — mismo criterio que las comisiones en el alta.
    Reenviar el mismo valor que ya tenía la orden NO exige motivo ni audita nada.
- **`PATCH /ordenes/clientes/{id}/comisiones`** (`ordenes:leer` — ver nota de permisos
  abajo) — ÚNICO canal para editar los 3 % de comisión DESPUÉS del alta (propuesta §9:
  *"el % de comisión de un vendedor puede editarse solo por Dirección, aunque Ventas
  tenga captura sobre el resto de la orden"*). **403** si el área no es Dirección/Admin;
  **400** si algún valor cambia sin `motivo_cambio`. Auditado en `LogCambioParametro`
  (`entidad="OrdenCliente"`).
- **`POST /ordenes/clientes/{id}/cerrar`** (`ordenes:editar`) — transición a
  `orden_cerrada`. Body: `{odc_cerrada_ref, carta_conciliacion_ref}` (ambos opcionales).
  409 si la orden no está en `en_transmision`/`en_verificacion`, si no tiene ninguna
  OrdenEstacion, o si alguna no está `cerrada`. Rellena (backfill) cualquier % de
  comisión que siga `null` con el default vigente del catálogo (Vendedor/Agencia) —
  **no** se audita (completar un vacío, no una edición). Calcula
  `cierre_sin_odc_cerrada`/`cierre_sin_carta_conciliacion` de si los refs vinieron `null`.

**`POST /ordenes/estaciones`** (`ordenes:crear`) — asigna una estación a una
"Orden de Servicio" (OrdenCliente), dando de alta su "Orden de Transmisión"
(OrdenEstacion). Hereda de la OC (`anunciante_id`, `vendedor_id`, `agencia_id`,
`categoria_id`, `producto`, `contrato_id`) y de la `Estacion` (`plaza_id`) — ninguno se
acepta del cliente. Body: `orden_id`, `estacion_id`,
`producto_tarifa` (req., 1–60 caracteres, **texto libre desde ADR-169** — antes CHECK
`spot|mencion|control_remoto|patrocinio`; ADR-102: **NO** es el `producto` heredado de la
OC, se elige por estación del catálogo Producto Duración, F0-06),
`duracion_spot` (opcional desde ADR-169, ≤60 caracteres, **texto libre** — antes CHECK
NOT NULL `20s|30s|60s`; **ADR-106:** capturada POR ESTACIÓN, ya **no** se hereda de
`OrdenCliente.duracion_spot` — corrige el alcance original de ADR-102; puede quedar sin
capturar si el producto no tiene ninguna duración real en el catálogo, sin bloquear
nada),
`precio_spot`, `observaciones_estacion`, `dias` (mín. 1: `fecha_transmision`,
`hora_inicio`, `hora_fin`, `spots_asignados`, `spots_solicitados` opcional),
`motivo_cambio_tarifa` (opcional, transitorio), `reporte_programados_ref` (opcional —
**ADR-121:** el backend lo acepta en `create`/`update`, mismo campo que antes solo vivía en
`POST .../programados`. **ADR-143:** el frontend de alta/edición (`OrdenEstacionForm.tsx`)
ya no muestra esta sección ni la manda al guardar — "ya no se ocupará" — pero el campo,
schema y endpoint del backend siguen intactos sin cambios). Calcula
`porcentaje_participacion_oir = (precio_unitario_OC − precio_spot) / precio_unitario_OC
× 100` (1 decimal) y los 7 importes/IVA/totales. **ADR-101:** `precio_spot` puede superar
la tarifa cliente de la OC — el margen OIR (`porcentaje_participacion_oir`/`importe_oir`/
`iva_oir`/`total_oir`) simplemente se vuelve negativo (`precio_spot >= 0` sigue siendo el
único piso; el tope superior de 100% en `porcentaje_participacion_oir` se mantiene).
**ADR-102/ADR-106:** busca la tarifa ACTIVA de `TarifaPlaza` para (`estacion_id`,
`duracion_spot` de ESTA OE, `producto_tarifa` — ADR-158: ya NO filtra también por
`Estacion.tipo_senal`, redundante con `estacion_id`; **ADR-177:** también filtra por
`anunciante_id`, heredado de la OC/OE padre); si `precio_spot` no coincide con
su `tarifa_neta`, exige `motivo_cambio_tarifa` (**400** si falta) y audita en
`LogCambioParametro` (`entidad="OrdenEstacion"`, `campo="precio_spot"`) — **sin** el
candado de permiso de `TarifaPlaza.tarifa_bruta`/`descuento_pct` (Ventas sigue capturando
libre). Sin tarifa activa para la combinación, no se audita nada.
`PUT /ordenes/estaciones/{id}` acepta `duracion_spot` como OPCIONAL (mismo criterio que
`producto_tarifa`: no forzar a capturarlo en una OE que aún no lo tenía).
**400** si el balance de spots (esta OE + hermanas) excede `oc.total_spots`, o si algún
día cae fuera del rango de campaña. Si la OC estaba en `capturada`, la promueve a
`en_transmision`.
- **`POST /ordenes/estaciones/{id}/programados`** (`ordenes:editar`) — 2.1→2.2. Body:
  `dias` (**solo excepciones** — los días no listados quedan `spots_programados =
  spots_asignados`; cada excepción identifica su fila por `orden_estacion_dia_id`, **no**
  por `fecha_transmision` — ver ADR-127: una OE puede tener 2+ días con la misma fecha,
  varios spots/horarios el mismo día), `reporte_programados_ref`. 409 si la OE no está en
  `asignada`. **ADR-121:** paso ya NO obligatorio ni con pantalla propia — la pantalla
  ahora ofrece saltar directo de 2.1 a "Capturar Reales" (ver siguiente endpoint); este
  sigue funcionando por compatibilidad, para un ajuste puntual de `spots_programados`
  distinto al asignado.
- **`POST /ordenes/estaciones/{id}/reales`** (`ordenes:editar`) — 2.2→2.3 (o **2.1→2.3
  directo, ADR-121**: acepta la OE en `asignada` o en `en_transmision`). Body: `dias`
  (solo excepciones respecto al programado EFECTIVO — `spots_programados` si se pasó por
  `/programados`, si no `spots_asignados`; cada excepción identifica su fila por
  `orden_estacion_dia_id`, **no** por `fecha_transmision`, mismo criterio de ADR-127 que
  arriba), `notas_transmision`, `reporte_reales_ref` (el backend lo sigue aceptando sin
  cambios; **ADR-146**: el frontend de "Capturar Reales" ya no muestra esta sección
  ("Reporte del afiliado") ni la manda al avanzar — mismo criterio que ADR-143 con
  `reporte_programados_ref`). **ADR-247** (reemplaza ADR-174b): cada excepción en
  `dias` YA NO acepta `hora_real` — se quitó el campo del todo, junto con la
  `Incidencia` automática `cambio_horario` que generaba (ver el endpoint de layout,
  arriba, para el reemplazo: la hora real se refleja solo en la vista previa del
  layout, sin auditarse como incidencia). `dias_nuevos` (**ADR-149**, opcional —
  `{fecha_transmision, hora_inicio, spots > 0}[]`): crea días que NO existían, propuestos
  por "Carga de Órdenes Reales Desde Layout" cuando el archivo trae más registros para
  una fecha de los que había programados, o una fecha sin ningún día programado
  (ADR-174b). Cada uno nace con `spots_solicitados = spots_asignados = spots` y
  **`spots_programados = 0`** (reemplaza el criterio de ADR-149: antes nacía igual a sus
  propios spots y nunca generaba `Incidencia`) — SIEMPRE genera su `Incidencia`
  `excedente` (bonificación) por el total de sus spots, mismo mecanismo genérico que
  cualquier otro día. 400
  (`error_dominio`) si la fecha cae fuera de la campaña de la OC, si ya existe un día con
  esa fecha+hora, o si excede el balance de spots de TODA la OC (`spots_asignados`
  sumados de las OE hermanas + los nuevos > `oc.total_spots`).
  **ADR-119:** ya NO acepta `testigos_url`/
  `testigos_ubicacion_alterna` — la pantalla de captura los reemplazó por "Evidencias de
  lo Transmitido" (endpoints dedicados, arriba); esas 2 columnas siguen existiendo en
  `OrdenEstacion` (dato histórico preservado) pero ya no se escriben desde aquí. Crea
  **una `Verificacion` por CADA día** de la OE (spec — no solo los listados); genera una
  `Incidencia` automática (`faltante`/`excedente`, `monto_ajuste = diferencia ×
  precio_spot`, `resolucion="pendiente"`) por cada día con diferencia de spots —
  **ADR-247**: ya NO genera ninguna `Incidencia` `cambio_horario` (ver arriba). 409 si
  la OE no
  está en `asignada` ni en `en_transmision`. Si TODAS las OE de la OC quedan `cerrada`, la
  OC pasa de `en_transmision` a `en_verificacion` automáticamente.

**Adjuntos de Órdenes (ADR-042)** — antes "simulados" (solo se capturaba el nombre del
archivo). Un endpoint genérico para los 5 campos de documento
(`archivo_orden_original_path`, `odc_cerrada_ref`, `carta_conciliacion_ref`,
`reporte_programados_ref`, `reporte_reales_ref`):
- **`POST /ordenes/adjuntos?tipo={odc|cierre_odc|cierre_carta|reporte_reales|
  reporte_programados}`** (`ordenes:editar`, `multipart/form-data`, campo `archivo`) —
  valida extensión (lista blanca: `pdf, doc, docx, xls, xlsx, jpg, jpeg, png` — **sin**
  ejecutables/scripts), *magic bytes* acordes a la extensión, y tamaño máximo
  (`S3_MAX_PDF_BYTES`). Sube al mismo bucket que Contrato (`S3_BUCKET_CONTRATOS`) bajo un
  prefijo propio por `tipo`. Devuelve `{ref, nombre_archivo}` — `ref` es la clave real a
  guardar en el campo `_ref` correspondiente (vía el alta/edición normal de la orden, o el
  body de `/cerrar`, `/programados`, `/reales`, según el campo). **400**
  (`archivo_no_permitido`) si la extensión no está en la lista o el contenido no coincide
  con la extensión declarada; **413** si excede el tamaño.
- **`GET /ordenes/adjuntos?ref=...`** (`ordenes:leer`) — descarga/sirve el archivo a
  través del backend (bucket privado, nunca URL pública). **404** si `ref` no empieza con
  uno de los prefijos de Órdenes (guardarraíl: no sirve para leer `contratos/...`).

**PDFs de Orden interna (ADR-043)** — 3 documentos generados AL VUELO (no se guarda
ningún archivo; cada descarga refleja el estado más reciente), sin spec previa:
- **`GET /ordenes/estaciones/{id}/pdf/servicio`** (`ordenes:leer`) — "Orden de
  servicio": tarifa, periodo asignado (2.1), importe/IVA/total. Siempre disponible desde
  que la OE existe.
- **`GET /ordenes/estaciones/{id}/pdf/programados`** (`ordenes:leer`) — "Horarios
  programados": pedidos vs. confirmados por día (2.2). **400** (`error_dominio`) si la OE
  sigue en `asignada` (2.2 no capturado).
- **`GET /ordenes/estaciones/{id}/pdf/reales`** (`ordenes:leer`) — "Horarios reales de
  transmisión": lo verificado por día (2.3). **400** (`error_dominio`) si la OE no llegó
  a `cerrada` (2.3 no capturado).

Los 3 devuelven `application/pdf`. El nombre de empresa/domicilio del encabezado y pie
sale de `EmpresaFacturadora` (vía `OrdenCliente.empresa_facturadora_id`), no es un texto
fijo. El encabezado incluye los logos de OIR y Grupo Radio Centro, leídos de
`backend/app/assets/logos/` (sustituibles sin tocar código — ver ADR-044).

**Correo de la Orden de Transmisión — `.eml` (ADR-105/120/124/126/140/144/145):**
ADR-145 (petición del usuario) retiró el envío real por correo que existía antes (vía
SES/SMTP/local) — la cuenta de SES sigue en modo *sandbox* (remitente no verificado,
trabajo de IT fuera de alcance) y el usuario decidió no perseguirlo. El ÚNICO flujo de
correo que queda es "Abrir correo": arma un `.eml` para que el usuario lo abra con su
propio cliente de escritorio y lo mande él mismo. En la pantalla, al generar cualquiera
de los 3 PDFs se propone "Imprimir" (el `GET` de vista previa de arriba, sin cambios) o
"Abrir correo" (este endpoint).
- **`POST /ordenes/estaciones/{id}/pdf/{tipo}/correo-orden-transmision/eml`**
  (`ordenes:editar`) — `tipo` = `servicio` │ `programados` │ `reales`. Sin body. Resuelve
  los destinatarios automáticamente según `tipo` (**ADR-140**): `servicio`/`reales` →
  TODOS los `ContactoAnunciante` **activos** con `email_contacto` cargado del Anunciante
  de la orden (quien contrató la pauta); `programados` → TODOS los `ContactoAfiliado`
  **activos** con `email_contacto` cargado del Afiliado dueño de la Estación (quien
  transmite). **400**, `error_dominio`, si no hay ninguno del lado que corresponda —
  nunca se prepara un envío sin destinatarios. **400** también si la OE no ha llegado al
  sub-estado que ese PDF requiere (mismo gateo que la descarga individual, p.ej. "reales"
  antes de 2.3). Asunto fijo `"Orden de Transmisión"`; adjunta el PDF de `tipo` + TODO el
  Material a Transmitir de la OE (si tiene). Regresa el archivo `.eml` crudo
  (`Content-Type: message/rfc822`, `Content-Disposition: attachment;
  filename="orden_transmision_<tipo>_<folio>.eml"`, con el encabezado `X-Unsent: 1` —
  ADR-144) para que el usuario lo abra con doble clic en su cliente de correo de
  escritorio (Outlook, etc.), directo como mensaje NUEVO editable (no en modo lectura).
  Se registra en `LogEnvioCorreoOrdenEstacion` — `{log_envio_correo_id,
  orden_estacion_id, tipo_pdf, destinatario_email, usuario, exitoso, mensaje_error,
  fecha_envio}` — con `tipo_pdf` = el `tipo` pedido y `destinatario_email` como lista
  separada por coma, siempre `exitoso=true` (armar el archivo no puede fallar como sí
  podía fallar un envío real).
- **`GET /ordenes/estaciones/{id}/envios-correo`** (`ordenes:leer`) — historial de `.eml`
  generados para esta OE (los 3 tipos de PDF mezclados), del más reciente al más antiguo.

**Nota de permisos — `PATCH /clientes/{id}/comisiones`:** su permiso de ROUTER es
deliberadamente `ordenes:leer` (no `editar`): Dirección solo tiene lectura del módulo
"Órdenes" en la matriz, así que un permiso `editar` la dejaría fuera por completo. La
autorización REAL (solo Dirección o Admin) se valida DENTRO del servicio — separación
intencional entre "quién puede llegar al endpoint" (RBAC de módulo) y "quién puede
ejecutar la acción sensible" (chequeo de área específico de esta entidad).

**Errores posibles (todo el módulo):** 401 (sin auth), 403 (área sin permiso, o sin
autorización sensible en `/comisiones`), 404 (no encontrado), 409 (`transicion_invalida`
— máquina de estados), 422 (validación de payload/filtros), 400 (`error_dominio` —
reglas de negocio: balances, tarifas, pertenencia contrato/marca-anunciante).

## Facturación (F2)

Prefijo `/facturacion`. **Ojo con los permisos: NO son uniformes dentro del módulo.**
`_nivel()` de `core/security.py` resuelve el RBAC por MÓDULO, no por entidad, y la matriz
de F2 pide áreas de captura distintas por entidad — así que el módulo usa **dos claves de
permiso** (las mismas que el mapa del `CLAUDE.md` §4 predefine para F2; ver ADR-044):

| Sub-recurso | Permiso | Captura | Lectura |
|---|---|---|---|
| `/facturacion/clientes` | `facturacion:*` | Facturación | todas las demás áreas |
| `/facturacion/afiliados`, `/agencias`, `/costos` | `costos:*` | CxP | todas las demás áreas |

Admin no aparece en ninguna matriz: `_nivel()` le da WRITE en todo módulo (ADR-040).

### Lectura (Tanda 1)

Todas las listas devuelven el `Page<T>` estándar (`items`/`total`/`page`/`size`/`pages`) y
aceptan `page`, `size` y `q` (búsqueda de texto), más los filtros propios de cada una.

- **`GET /facturacion/clientes`** (`facturacion:leer`) — facturas al cliente. Filtros:
  `orden_id`, `anunciante_id`, `agencia_id`, `empresa_facturadora_id`,
  `estado_facturacion`. `q` busca en número de factura, razón social y folio fiscal.
- **`GET /facturacion/clientes/{id}`** (`facturacion:leer`) — 404 si no existe.
- **`GET /facturacion/clientes/existe-numero-factura`** (`facturacion:leer`) — ruta
  ESTÁTICA registrada antes que la dinámica `/{id}` (mismo criterio que `/conteos` en
  ConstantesSistema, F0-05, o FastAPI intentaría parsear el texto como UUID y
  respondería 422). Query params `numero_factura` (obligatorio) y `excluir_id` opcional
  (la factura propia, al editar). Responde `{"existe": bool}`; validación EN VIVO del
  formulario de alta, al perder el foco del campo «Número de factura», antes de
  intentar guardar todo el formulario.
- **`GET /facturacion/clientes/siguiente-numero-factura`** (`facturacion:leer`, ADR-295,
  petición del usuario) — ruta ESTÁTICA, mismo criterio que la anterior. Query param
  `tipo_comprobante` (`"I"` default, o `"E"` para Nota de Crédito). Responde
  `{"numero_factura": str}`: para `"I"` escanea los `FSOIR-######` existentes (ignora
  `FMEX-...` a propósito) y propone el consecutivo GLOBAL siguiente (mismo criterio que
  `OrdenCliente._siguiente_folio()`, ADR-237/254/275: nunca reinicia, sin padding); para
  `"E"` escanea los `NC-AAAA-MM-######` y propone `NC-<año-mes de HOY>-<consecutivo
  global siguiente>`. Es SOLO una sugerencia para precargar el formulario de alta — el
  campo se queda editable, no reserva ni bloquea el número.
- **`GET /facturacion/afiliados`** (`costos:leer`) — facturas recibidas de afiliados.
  Filtros: `afiliado_id`, `estatus_factura_afiliado`. `q` busca en el folio de la emisora
  y la razón social.
- **`GET /facturacion/afiliados/{id}`** (`costos:leer`).
- **`GET /facturacion/afiliados/{id}/ordenes`** (`costos:leer`) — el reparto de esa
  factura entre las `OrdenEstacion` a las que se asignó (`FacturaAfiliadoOrden`). Devuelve
  una lista simple, no paginada: son pocas por factura.
- **`GET /facturacion/agencias`** (`costos:leer`) — facturas recibidas de agencias.
  Filtros: `agencia_id`, `estatus_factura_agencia`. `q` busca en el folio externo.
- **`GET /facturacion/agencias/{id}`** (`costos:leer`).
- **`GET /facturacion/agencias/{id}/ordenes`** (`costos:leer`, ADR-239) — las órdenes
  acumuladas en esa factura (`FacturaAgenciaOrden`), cada una con su propio `%` y
  comisión. Mismo criterio que `/afiliados/{id}/ordenes`: lista simple, no paginada.
- **`GET /facturacion/vendedores`** (`costos:leer`) — facturas recibidas de vendedores
  (comisión del vendedor PRINCIPAL). Filtros: `vendedor_id`, `estatus_factura_vendedor`.
  `q` busca en el folio externo.
- **`GET /facturacion/vendedores/{id}`** (`costos:leer`).
- **`GET /facturacion/vendedores/{id}/ordenes`** (`costos:leer`, ADR-240) — mismo
  criterio que `/agencias/{id}/ordenes` (`FacturaVendedorOrden`).
- **`GET /facturacion/costos`** (`costos:leer`) — costos adicionales. Filtros:
  `tipo_costo` (`nomina`|`overhead`), `orden_id`, `periodo_contable` (`YYYY-MM`). `q`
  busca en la descripción.
- **`GET /facturacion/costos/{id}`** (`costos:leer`).

### Estados

`FacturaCliente.estado_facturacion`: `preparada → enviada_a_timbrado → timbrada →
entregada → cobrada`, con rama a `cancelada` desde los 4 primeros. El paso a `cobrada` lo
hará **F3**: F2 declara el estado pero no lo dispara.

`FacturaAfiliado.estatus_factura_afiliado`, `FacturaAgencia.estatus_factura_agencia` y
`FacturaVendedor.estatus_factura_vendedor` (mismo enum compartido `EstatusFacturaProveedor`):
`recibida → autorizada → pagada` (**ADR-282**, petición del usuario: se quitó el paso
intermedio `en_revision` que traía la spec v2 — desviación explícita y pedida, no una
mejora unilateral). **`recibida → autorizada` exige área Dirección o Admin** (chequeo
explícito en el servicio, no la matriz de módulo — mismo patrón que
`/ordenes/clientes/{id}/comisiones`): quien captura no autoriza.

`CostoAdicional` no tiene máquina de estados.

### Reglas de negocio del esquema

- **N:M OC ↔ FacturaCliente** (`factura_cliente_orden`, ADR-064): una factura puede cubrir
  varias órdenes. Lo que sigue prohibido es que una `OrdenCliente` esté en **dos facturas
  vigentes** → 409 `conflicto`; las canceladas no cuentan (ADR-047). Ojo: esa regla ya
  **no** la sostiene el esquema —no es expresable sobre la tabla puente, porque
  `estado_facturacion` vive en `factura_cliente`— sino el servicio, tanto al dar de alta
  como al armar la bandeja.
- **N:M OC ↔ FacturaAgencia/FacturaVendedor** (`factura_agencia_orden`/
  `factura_vendedor_orden`, ADR-239/ADR-240 — SUSTITUYEN el criterio 1:1-por-factura de
  ADR-079/082): una factura de agencia o de vendedor acumula varias órdenes; la misma
  OC sí puede repartirse entre facturas distintas de la misma entidad (parcialidades),
  igual criterio que abajo para `FacturaAfiliadoOrden`. Ambos cambios se hicieron en la
  misma entrega (petición del usuario).
- **Una OE no se asigna dos veces a la misma factura de afiliado**
  (`uq_factura_afiliado_orden_factura_oe`); la misma OE sí puede repartirse entre facturas
  distintas (parcialidades de la emisora). Misma regla para `FacturaAgenciaOrden`/
  `FacturaVendedorOrden` (`uq_factura_agencia_orden_factura_oc`/
  `uq_factura_vendedor_orden_factura_oc`), con OC en vez de OE.
- **Montos**: `total_* = monto/subtotal + iva` con CHECK de igualdad envuelto en
  `ROUND(x, 2)` (ADR-039). En `FacturaCliente` además `iva_factura = subtotal * 0.16`,
  porque ahí el IVA es derivado; en `FacturaAfiliado` el IVA sigue siendo **capturado**
  (la spec lo marca "Manual": la factura real del afiliado puede traer retenciones o
  exentos). En `FacturaAgencia`/`FacturaVendedor` (ADR-239/240) el IVA TAMBIÉN pasó a
  calcularse a la tasa central — ya no hay una factura real de un tercero que
  reconciliar, es 100% lo que el sistema calculó de las órdenes elegidas.
- **Dos desviaciones aditivas** respecto a la spec (catálogos que nunca se construyeron en
  F0): `layout_factura` es texto libre nullable (no FK a `LayoutFactura`) y
  `metodo_pago_clave` es texto sin FK (`MetodoPago` vive en `ConstantesSistema`, grupo
  `MetodoPago`; el frontend sugiere desde ahí, la base no valida la relación).

**Errores posibles (todo el módulo):** 401 (sin auth), 403 (área sin permiso, o sin
autorización sensible al autorizar una factura de proveedor), 404 (no encontrado), 409
(`transicion_invalida` / `conflicto`), 422 (validación de payload/filtros), 400
(`error_dominio` — reglas de negocio: OC no cerrada, OE no cerrada).

### Escritura y transiciones (Tanda 2)

#### FacturaCliente

- **`POST /facturacion/clientes`** (`facturacion:crear`) — alta. Recibe **`ordenes_ids`**
  (lista): una sola orden es el flujo de siempre; varias son **facturación
  múltiple** (ADR-064). Los ids repetidos se deduplican. Obligatoria (mínimo 1) cuando
  `tipo_comprobante` es `"I"` (o se omite); debe venir **vacía** cuando es `"E"` (Nota de
  crédito — ADR-293, ver más abajo), validado con un `model_validator` cruzado, no con
  un mínimo estático de `Field`.

  Rechaza con **400 `error_dominio`**: si alguna orden no existe; si alguna no está en
  `orden_cerrada` —y las nombra **todas**, no solo la primera—; si no comparten
  `empresa_facturadora` (un CFDI tiene un solo emisor); si no son del mismo anunciante; o si
  no comparten receptor (no se pueden mezclar órdenes facturadas a la agencia con otras
  facturadas directo al anunciante). Y con **409 `conflicto`** si alguna orden ya está en
  una factura vigente, indicando en `detalles.ordenes` qué folio choca con qué factura.

  Hereda de las órdenes empresa/anunciante/agencia, razón social y RFC del receptor
  (anunciante o agencia según `facturacion_directa_cliente`) y dirección. Calcula:
  `subtotal_factura` = **suma de los subtotales** de las órdenes, `iva_factura` y
  `total_factura` sobre esa suma, y el periodo de transmisión **de la fecha de inicio más
  temprana a la de fin más tardía**. Los campos derivados y calculados **no se aceptan del
  cliente** (`extra="forbid"` → 422).

  La lectura devuelve **`ordenes`**: la lista de órdenes que cubre, con folio, número de
  orden del cliente, periodo y subtotal ya resueltos. `orden_id` y `folio_orden` siguen
  presentes como escalares de la **primera** orden (por folio), que es el identificador
  corto que usan la tabla y el encabezado del panel.

  **Notas de crédito (`tipo_comprobante = "E"`, ADR-293/ADR-298, petición del usuario,
  con captura):** no se modeló como entidad nueva — es una `FacturaCliente` más, con el
  monto en negativo. Con `tipo_comprobante = "E"` el payload exige: `ordenes_ids` vacía;
  **exactamente 1** id en `facturas_relacionadas_ids` (la factura de origen, reutilizando
  `FacturaClienteRelacionada` — ADR-062); `motivo_nota_credito` (uno de
  `devolucion_total`/`devolucion_parcial`/`descuento`/`bonificacion`, lista fija);
  `monto_nota_credito` (la magnitud a acreditar, **positiva** — el servicio la niega
  antes de persistir en `subtotal_factura`/`iva_factura`/`total_factura`); y
  `numero_factura` con el formato `NC-AAAA-MM-folio` (p.ej. `NC-2026-11-0071`) — el
  usuario sigue pudiendo escribirlo a mano, pero el frontend lo precarga con una
  sugerencia (ADR-295, `GET /facturacion/clientes/siguiente-numero-factura`).
  `tipo_relacion_sat` (clave SAT, p.ej. `01`/`03`) es opcional y hoy solo se guarda — no
  viaja todavía al archivo plano del PAC más que como el `TipoRelacion` de "Documentos
  Relacionados" (ver `/archivo-plano` abajo); el resto del layout sigue sin leerlo.
  `iva_nota_credito` (ADR-298, petición del usuario: "dejar el campo editable") es
  **opcional**, misma magnitud positiva que `monto_nota_credito` — si se manda, el
  servicio lo usa tal cual (negado) en vez de calcular el 16% exacto del monto; si se
  omite, calcula igual que antes.

  **La factura de origen debe estar `timbrada`, `entregada` o `cobrada`** (ADR-297,
  petición del usuario: "de Timbrada hacia adelante") — **400** en cualquier otro estado
  (antes se aceptaba cualquier estado, hasta `cancelada`).

  Receptor, `empresa_facturadora_id`, `anunciante_id`/`agencia_id` y
  `facturado_directo` se heredan de la **factura de origen** (no de una orden — una NC no
  tiene órdenes). `metodo_pago_clave` se fija siempre a `"PUE"` (no editable, ignorando
  lo que mande el payload). `forma_pago_clave` (ADR-298, petición del usuario: "sí es
  seleccionable") **SÍ se captura del payload** — el frontend la precarga con la de la
  factura de origen como default, pero el usuario la puede cambiar; antes (ADR-293) se
  forzaba siempre a la de origen. `uso_cfdi` default `"G02"` si no se especifica.

  **Al timbrar una NC contra una factura de origen YA `cobrada`** (ADR-297): en vez de
  aplicarle un `PagoCliente` sintético (que la sobre-acreditaría — bug real corregido
  con este ADR), se crea una `Requisicion` tipo `devolucion` (ver F3 más abajo) — la
  `CobranzaFactura` de origen no se toca. Si NO estaba cobrada, sigue igual que antes
  (pago sintético, puede cascadear a `cobrada`). Al **cancelar** esa NC, la Requisición
  `devolucion` se cancela en cascada (salvo que ya esté `pagada`).

  Al **timbrar** una Nota de crédito (mismo endpoint `/timbrar` de abajo, mismo flujo
  manual), en vez de crear su propia `CobranzaFactura` el sistema aplica un `PagoCliente`
  **sintético** sobre la `CobranzaFactura` de la factura de origen (columna nueva
  `factura_egreso_id`, única, que identifica la fila como "venida de" esa NC) —
  reutilizando sin cambios `recalcular_tras_pago` (parcial/total/cascada a `cobrada`) y
  apareciendo sola, con trazabilidad completa, en "Pagos recibidos" como la
  **parcialidad 1**. Al **cancelar** una Nota de crédito ya timbrada, se revierte ese
  mismo `PagoCliente` sintético reusando íntegro el mecanismo de **ADR-292**
  (motivo obligatorio; ya no bloquea por comisión de proveedor comprometida, la
  cancela/revierte en cascada). Ver la ficha de F3 para el detalle del lado de Cobranza.
- **`PUT /facturacion/clientes/{id}`** (`facturacion:editar`) — edición de los campos
  capturables. **409** una vez `timbrada`: el contenido ya salió al SAT. Incluye
  `facturado_en_sistema_externo` (bool — **ADR-248**/**ADR-302**, petición del
  usuario): además de identificar que la factura se facturó en otro sistema, decide el
  flujo de timbrado por factura — apagado (default) = automático vía EGRID
  (`POST .../timbrar-egrid`), prendido = manual (`archivo-plano` + `enviar-a-timbrado`
  + `timbrar`). **409** si se intenta cambiar fuera de `preparada`.
- **`GET /facturacion/clientes/{id}/archivo-plano`** (`facturacion:leer`) — exporta la
  factura al **layout real del PAC (V40)** vía el puerto `TimbradoExportPort`. Texto plano
  con CRLF, codificado según `TIMBRADO_ENCODING` (hoy `cp1252`). **409** si la factura está
  cancelada. **409** también si `tipo_comprobante` no es `"I"` ni `null` (p.ej. una Nota de
  crédito, `"E"` — ADR-293): el layout de Egreso no está implementado todavía, el
  timbrado de esos documentos sigue siendo 100% manual. `null` se deja pasar por
  compatibilidad con facturas capturadas antes de que este campo se usara de verdad.

  Devuelve la cabecera **`X-Campos-Faltantes`** (expuesta por CORS) con los campos que el
  PAC exige y que el modelo todavía no captura, separados por `;`. Vacía = archivo
  completo. Con contenido, el archivo se genera igual —para poder revisarlo— pero el PAC
  lo rechazaría, y la pantalla lo advierte. Ver ADR-048 y la ficha del módulo.
- **`POST /facturacion/clientes/{id}/enviar-a-timbrado`** (`facturacion:editar`).
- **`POST /facturacion/clientes/{id}/timbrar`** (`facturacion:editar`) — body:
  `folio_fiscal_sat`, `fecha_timbrado`, y opcionalmente `xml_path`/`pdf_path` (claves de
  almacenamiento devueltas por el endpoint de adjuntos). Ya NO acepta
  `facturado_en_sistema_externo` (petición del usuario, 2026-12-15 — ver `PUT`, arriba:
  se decide antes, mientras `preparada`, no al registrar la respuesta del timbrado).
  **Promueve la `OrdenCliente` a `facturada`** en la MISMA transacción (handoff con F1).
  Si la OC no admite esa transición, el 409 aborta también el timbrado: no queda factura
  timbrada con la orden desincronizada.
- **`POST /facturacion/clientes/{id}/entregar`** (`facturacion:editar`) — body opcional
  `fecha_entrega_factura` (default: hoy).
- **`POST /facturacion/clientes/{id}/cancelar`** (`facturacion:editar`) — desde
  cualquier estado no terminal. Body obligatorio `{"motivo": "..."}` (`min_length=3`,
  **422** si falta o viene vacío, **ADR-292**) — se persiste en
  `FacturaCliente.motivo_cancelacion`. **Revierte el handoff** (ADR-047): si la
  `OrdenCliente` está en `facturada`, vuelve a `orden_cerrada` en la MISMA transacción y
  reaparece en la bandeja «Listas para facturar»; si está en `cobrada`, **ya NO se
  rechaza (ADR-292, sustituye el 400 original)** — en vez de eso cancela en cascada
  TODOS los `PagoCliente` activos de su `CobranzaFactura` (ver "Cancelación" del
  handoff F2↔F3 más abajo) y la orden termina revertida a `orden_cerrada` igual; en
  cualquier otro estado la orden no se toca. La factura cancelada **no se borra**: sigue
  listándose con estado `cancelada`, y la orden puede recibir una factura nueva porque el
  1:1 es un índice único FILTRADO que excluye las canceladas.

  Si la factura es una **Nota de crédito** (`tipo_comprobante = "E"`, ADR-293) y ya
  estaba timbrada, este endpoint no toca ninguna `OrdenCliente` (una NC no tiene
  órdenes): en su lugar revierte el `PagoCliente` sintético que la NC había aplicado
  sobre la `CobranzaFactura` de la factura de origen, reusando íntegro
  `PagoClienteService` de F3 (ADR-292 — ya NO bloquea si hay una comisión de
  agencia/vendedor/afiliado comprometida sobre esa orden: si está `autorizada` cancela
  en cascada su `Requisicion`, si está `pagada` no la toca; siempre revierte en cascada
  el `cobro_parcial`/`cobrada` que la NC había producido). Si la NC nunca se timbró,
  cancelarla es un no-op seguro sobre Cobranza.

Todas las transiciones son **idempotentes** (repetir el destino actual devuelve 200 sin
efectos) y responden **409 `transicion_invalida`** ante un salto no permitido.

#### Bandeja "Listas para facturar"

- **`GET /facturacion/ordenes-por-facturar`** (`facturacion:leer`) — órdenes en
  `estatus_orden = orden_cerrada` que **todavía no están en ninguna `FacturaCliente`
  vigente** (`NOT EXISTS` sobre `factura_cliente_orden`; las **canceladas no cuentan**, así
  que una OC cuya factura se canceló vuelve a la bandeja — ADR-047). Es el atajo operativo
  del día a día de Facturación. Acepta `page`, `size`, `q` (folio, número de orden y
  anunciante), **`anunciante_id`** y **`agencia_id`** (ADR-201, mutuamente excluyentes),
  que es como la facturación múltiple acota la bandeja. Con `anunciante_id` solo trae
  órdenes **directas** de ese anunciante (`facturacion_directa_cliente = True OR
  agencia_id IS NULL`); con `agencia_id` solo las **vía agencia** de esa agencia
  (`agencia_id = X AND facturacion_directa_cliente = False`) — una factura múltiple no
  puede mezclar receptores, así que cada filtro descarta de raíz las órdenes del otro tipo.
  El `total` SIN filtros es el contador que la pantalla pinta en el sidebar.

- **`GET /facturacion/ordenes-por-facturar/anunciantes`** (`facturacion:leer`) — llena el
  combo de facturación múltiple **por Anunciante**: anunciantes con al menos `minimo`
  órdenes **directas disponibles** (ADR-201; por defecto **2**; con una sola no hay nada
  que agrupar — las "vía agencia" de ese anunciante no cuentan). Devuelve `anunciante_id`,
  `anunciante` y `ordenes` (cuántas tiene listas). Sin paginar a propósito: es un combo con
  búsqueda en el cliente, no una lista.

- **`GET /facturacion/ordenes-por-facturar/agencias`** (`facturacion:leer`) — espejo de
  `/anunciantes` (ADR-201): llena el combo de facturación múltiple **por Agencia**,
  agencias con al menos `minimo` órdenes **vía agencia disponibles** (las directas de esa
  agencia no cuentan). Devuelve `agencia_id`, `agencia` y `ordenes`.

  Devuelve los NOMBRES ya resueltos (`anunciante`, `agencia`, `vendedor`) además de los
  datos de la orden, para que la vista no dispare tres consultas de catálogo por renglón.
  `agencia: null` significa trato directo con el anunciante.

  **Vive en F2, no en `ordenes`**, aunque la entidad principal sea `OrdenCliente`: la
  pregunta que responde es de Facturación y el criterio que la define (la ausencia de una
  fila en `factura_cliente`) es un concepto de F2. Solo LEE el modelo de F1; no toca su
  servicio ni su router. Cuelga de su propio prefijo y no de `/clientes/...` porque ahí
  `{item_id}` capturaría el segmento literal e intentaría leerlo como UUID (422).

  Las facturas **canceladas se ignoran** (el filtro va en la condición del `JOIN`), así que
  una orden cuya factura se canceló vuelve a aparecer aquí y puede facturarse de nuevo
  (ADR-047).

#### FacturaAfiliado / FacturaAgencia / FacturaVendedor

- **`POST /facturacion/afiliados`**, **`POST /facturacion/agencias`**,
  **`POST /facturacion/vendedores`** (`costos:crear`) — captura de CxP.
  `total_* = monto + iva` calculado. En afiliado, `razon_social_afiliada` se hereda del
  catálogo; `monto_factura_afiliado`/`iva_factura_afiliado` siguen siendo **Manual**
  (reconcilian contra la factura real del afiliado, posibles retenciones).
  En agencia (ADR-239, SUSTITUYE ADR-079) y vendedor (ADR-240, SUSTITUYE ADR-082,
  mismo día y mismo patrón), `ordenes_ids: UUID[]` (mínimo 1) reemplaza al antiguo
  `orden_id` único: `monto_*`/`iva_*`/`total_*`/`comision_*` se CALCULAN **por
  default** como la suma de `OrdenCliente.total * porcentaje_comision_snap / 100` de
  cada orden elegida (cada una con su propio `%`, el de la orden o si no el default
  del catálogo Agencia/Vendedor), más IVA a la tasa central. **400** si `ordenes_ids`
  viene vacío, repite el mismo id, o alguno no existe.
  **Fix (ADR-290, petición del usuario):** `monto_factura_agencia`/
  `iva_factura_agencia` (y sus equivalentes de vendedor) ahora son **opcionales** en el
  payload — si se mandan los 2 (p. ej. precargados desde el XML del proveedor vía
  `POST /facturacion/cfdi/leer`, ver abajo, o a mano), GANAN sobre el cálculo; si se
  manda solo uno, **422**. `total_*` siempre se deriva de ellos (`monto + iva`), nunca
  se acepta del cliente. Ya NO hay un CHECK de base que fuerce `IVA = Subtotal × 16%`
  exacto en estas 2 entidades (se quitó, un XML real puede traer redondeos/
  retenciones) — quedan igual que `FacturaAfiliado`, donde `monto_factura_afiliado`/
  `iva_factura_afiliado` siempre fueron **Manual** (reconcilian contra la factura real
  del afiliado, posibles retenciones).
- **`PUT .../{id}`** (`costos:editar`) — **409** si ya está `autorizada` o `pagada`.
  En afiliado recalcula el total si cambian sus insumos. En agencia/vendedor,
  `ordenes_ids` reconcilia EXACTAMENTE como pide la lista (agrega, quita, deja intacto
  lo que sigue — mismo criterio que `ordenes_estacion_ids` de Afiliado) y recalcula
  monto/iva/total/comisión contra el nuevo conjunto, salvo que el mismo payload mande
  `monto_*`/`iva_*` explícitos (ADR-290) — en ese caso esos valores ganan, incluso si
  `ordenes_ids` también cambió en la misma petición.
- **`POST .../{id}/estatus`** (`costos:editar`) — transiciones **operativas** de CxP:
  `recibida → recibida` (idempotente — es el "Devolver a capturista" del frontend, ya no
  cambia nada de estado desde ADR-282) y `autorizada → pagada`. Pedir `autorizada` por
  aquí da **403** y remite al canal dedicado. No hay transición directa de vuelta a
  `recibida` por este endpoint — eso solo ocurre indirectamente (ADR-292, F3): al
  cancelar la `Requisicion` ligada a esta factura, `revertir_a_recibida()` la regresa a
  `recibida` y le borra sus filas `FacturaXOrden`/asignaciones.
- **`POST .../{id}/autorizar`** (`costos:leer`) — **canal dedicado** para
  `recibida → autorizada` (**ADR-282**: antes era `en_revision → autorizada`, ya no hay
  paso intermedio). El permiso del router es `leer` a propósito, porque Dirección
  **no** tiene captura sobre `costos`; la autorización real (solo **Dirección/Admin**) se
  valida dentro del servicio → **403** para cualquier otra área, incluida la CxP que
  capturó. Mismo diseño que `PATCH /ordenes/clientes/{id}/comisiones` en F1. Ver ADR-046.

#### FacturaAfiliadoOrden / FacturaAgenciaOrden / FacturaVendedorOrden y CostoAdicional

- **`POST /facturacion/afiliados/{id}/ordenes`** (`costos:editar`) — reparte una porción
  del costo a una `OrdenEstacion`. **400** si la OE no está `cerrada`; **409** si esa OE ya
  está asignada a esta factura. `FacturaAgenciaOrden`/`FacturaVendedorOrden`
  (ADR-239/240) no tienen un endpoint equivalente de "agregar una sola": se gestionan
  completo vía `ordenes_ids` en el alta y la edición (no hay un monto libre que
  capturar aparte, el de cada fila siempre se deriva de `%` × `OrdenCliente.total`).
- **`POST /facturacion/costos`**, **`PUT /facturacion/costos/{id}`** (`costos:crear` /
  `costos:editar`). `periodo_contable` valida `YYYY-MM` con mes 01–12 en el schema
  (**422**): el CHECK de la tabla solo puede garantizar la forma, ver ADR-045. `orden_id`
  es opcional (NULL = costo general) y, si viene, debe existir (**400**).

#### Adjuntos de facturación

- **`POST /facturacion/adjuntos?tipo={cfdi_xml|cfdi_pdf|factura_afiliado|factura_agencia|
  respaldo_costo}`** (`costos:editar`) — sube el archivo y devuelve su `ref` (clave de
  almacenamiento). Lista blanca de extensiones + *magic bytes*; F2 acepta además **XML**
  (el CFDI), que F1 no acepta. La `ref` se guarda en la entidad por su propio endpoint.
- **`GET /facturacion/adjuntos?ref=...`** (`costos:leer`) — descarga. Solo sirve objetos
  de los prefijos de facturación: una `ref` de `contratos/` u `ordenes/` da 404.
- **`POST /facturacion/cfdi/leer`** (`costos:editar`, ADR-290, petición del usuario) —
  multipart `archivo` (el XML recién elegido, sin pasar primero por `/adjuntos`: lee
  directo, independiente de si ya se subió o no). Lee el CFDI y responde **SIEMPRE
  200** con `{ok, subtotal?, iva?, total?, rfc_emisor?, folio?, motivo?}` — un XML
  malformado o que no sea CFDI da `ok: false` con `motivo` legible, nunca un error
  HTTP (el usuario siempre puede seguir capturando Subtotal/IVA a mano). El frontend
  usa esto para precargar `monto_*`/`iva_*` en Agencia/Vendedor/Afiliado al cargar el
  XML (ver arriba) — endpoint de solo LECTURA, no guarda nada.
- **`POST /facturacion/clientes/cfdi-timbrado/leer`** (`facturacion:editar`, ADR-296,
  petición del usuario) — ruta ESTÁTICA (mismo criterio que `/existe-numero-factura`),
  multipart `archivo` (el XML YA TIMBRADO que regresa el PAC). Lee el **Timbre Fiscal
  Digital** del CFDI (distinto de `/cfdi/leer`: ese lee `Comprobante/@SubTotal` de una
  factura de PROVEEDOR; este lee `Complemento/TimbreFiscalDigital` de la propia
  factura/Nota de Crédito) y responde **SIEMPRE 200** con
  `{ok, folio_fiscal_sat?, fecha_timbrado?, serie_timbrado?, motivo?}` — un XML sin
  timbrar o que no sea CFDI da `ok: false` con `motivo` legible, nunca un error HTTP
  (el usuario siempre puede seguir capturando los 3 campos a mano). El frontend usa
  esto en "Registrar respuesta del timbrado" para precargar folio fiscal/fecha de
  timbrado/certificado al cargar el XML — endpoint de solo LECTURA, no guarda nada.

## Cobranza y Pagos (F3)

Prefijo `/cobranza`. Igual que F2, **dos claves de permiso** (mismos dos nombres que
predefine `CLAUDE.md` §4 — ADR-044), una por dominio de negocio dentro del mismo módulo
de código:

| Sub-recurso | Permiso | Captura | Lectura |
|---|---|---|---|
| `/cobranza/facturas`, `/facturas/{id}/pagos`, `/pagos/{id}`, `/adjuntos` | `cobranza:*` | CxC | Ventas, Facturación, Tesorería, CxP, Dirección, Nóminas |
| `/cobranza/requisiciones` | `pagos:*` | CxP | Ventas, Facturación, Tesorería, CxC, Dirección, Nóminas |
| `/cobranza/movimientos-bancarios` | `pagos:leer` (todo el archivo) | **Tesorería** — chequeo real en el servicio, ver más abajo | el resto vía `pagos:leer` normal |

Admin no aparece en ninguna matriz: `_nivel()` le da WRITE en todo módulo (ADR-040).

### Estados

`CobranzaFactura.estatus_cobro`: solo 3 valores almacenados —
`pendiente → cobro_parcial → cobrada` — **sin endpoint de transición**: se recalcula
automáticamente cada vez que se crea o borra un `PagoCliente`, comparando
`SUM(PagoCliente.monto_aplicado)` contra `FacturaCliente.total_factura`. `vencida` es un
**badge derivado** (`fecha_estimada_cobro` < hoy y no `cobrada`), calculado en cada
lectura — nunca una columna ni un valor de este CHECK (mismo patrón que
Vigente/Expirada de `TarifaPlaza`, F0-02).

`Requisicion.estatus_requisicion`: `pendiente → autorizada → pagada`, rama a `cancelada`
desde `pendiente`/`autorizada`/**`pagada`** (ADR-292: `pagada` dejó de ser terminal).
**`pendiente → autorizada` exige Dirección o Admin** (chequeo explícito en el servicio,
no la matriz de módulo — mismo patrón que `FacturaAfiliado.autorizar` en F2 y
`/ordenes/clientes/{id}/comisiones` en F1). Cancelar desde `pagada` exige **`motivo`**
en el body (**422** si falta o viene vacío); desde `pendiente`/`autorizada` sigue siendo
opcional, sin cambio. Cualquier cancelación con `factura_afiliado_id`/
`factura_agencia_id`/`factura_vendedor_id` ligada revierte esa factura de proveedor a
`recibida` y la vacía de órdenes (ver "Requisicion" más abajo, ADR-292).

`MovimientoBancario` no tiene máquina de estados: solo el booleano `conciliado`, que
pasa de `false` a `true` una sola vía (botón "Conciliar" del mockup) y es idempotente.
Sin matching automático en esta versión.

### El handoff con F2 (ADR-072)

`CobranzaFactura` es 1:1 con `FacturaCliente` y se crea/destruye/completa desde el
handoff, nunca por un endpoint propio de alta:

- **Creación**: automática cuando `POST /facturacion/clientes/{id}/timbrar` promueve
  `FacturaCliente` a `timbrada` (misma transacción). No hay `POST /cobranza/facturas`.
- **Cancelación (ADR-292, sustituye el 400 original)**: `POST /facturacion/clientes/
  {id}/cancelar` invoca la reversión ANTES de tocar el estado de la factura. Si la
  `CobranzaFactura` tiene `importe_cobrado = 0`, se elimina y la cancelación continúa
  (comportamiento original, sin cambio). Si ya tiene `importe_cobrado > 0`, ya NO se
  rechaza: cancela en cascada TODOS los `PagoCliente` activos que la componen
  (agrupados por `pago_multiple_id`, vía `PagoClienteService.cancelar` — mismo
  `motivo` del body, con el prefijo "Cancelado en cascada al cancelar la factura: ..."),
  lo que a su vez dispara la reversión `CobranzaFactura → FacturaCliente →
  OrdenCliente` y, si alguna orden tenía una comisión de proveedor autorizada, la
  cascada de `Requisicion` (ver "Requisicion" más abajo). Si tras la cascada no queda
  ninguna fila `PagoCliente` (ni activa ni cancelada), la `CobranzaFactura` se borra
  igual que antes; si quedó con filas canceladas, se deja (rastro de auditoría).

  **Excepción — Notas de crédito (`tipo_comprobante = "E"`, ADR-293):** no son 1:1 con
  una `CobranzaFactura` propia (no facturan órdenes, no hay `OrdenCliente` que
  promover). Al timbrarse, en vez de crear una `CobranzaFactura` nueva se inserta un
  `PagoCliente` sintético (`factura_egreso_id` apuntando a la NC) sobre la
  `CobranzaFactura` de la factura **de origen**, y se recalcula su `estatus_cobro` con el
  mismo `recalcular_tras_pago` de siempre. Al cancelarse, se revierte ese `PagoCliente`
  vía `PagoClienteService.revertir_nota_credito` (reusa el mismo mecanismo de ADR-292:
  ya no bloquea por comisión de proveedor comprometida, la cancela/revierte en
  cascada), nunca la ruta de "eliminar `CobranzaFactura`" de arriba.
- **Cierre del ciclo**: cuando `estatus_cobro` llega a `cobrada`, la cascada sube sola —
  `FacturaCliente.estado_facturacion = cobrada` y `OrdenCliente.estatus_orden = cobrada`
  en TODAS las órdenes de la factura, misma transacción. No hay endpoint para esto: lo
  dispara `POST /cobranza/facturas/{cobranza_id}/pagos` (o el `DELETE` de un pago que
  deje la suma por debajo del total, que revierte el CHECK del lado contrario — ver
  guardarraíl abajo). Detalle completo en ADR-072.

### CobranzaFactura / PagoCliente

- **`GET /cobranza/facturas`** (`cobranza:leer`) — filtros `factura_id`, `anunciante_id`,
  `estatus_cobro`. La lectura incluye `importe_cobrado`, `importe_pendiente_cobro` y
  `vencida` ya calculados (nunca columnas): ver "Estados" arriba.
- **`GET /cobranza/facturas/{id}`** (`cobranza:leer`) — 404 si no existe.
- **`PUT /cobranza/facturas/{id}`** (`cobranza:editar`) — edita `dias_credito` (recalcula
  `fecha_estimada_cobro`), `metodo_pago_clave` o `comentarios_cobranza`.
  `estatus_cobro`/`fecha_cobro`/los importes **no son editables**: son calculados.
- **`GET /cobranza/facturas/{cobranza_id}/pagos`** (`cobranza:leer`) — pagos de esa
  cobranza.
- **`POST /cobranza/facturas/{cobranza_id}/pagos`** (`cobranza:crear`) — alta de un
  `PagoCliente`. Recalcula `estatus_cobro`/`fecha_cobro` del padre en la misma
  transacción; si el pago completa el total, dispara la cascada del handoff (arriba).
- **`GET /cobranza/pagos/no-asignados`** (`cobranza:leer`) — pagos con `cobranza_id
  IS NULL` (`Page<PagoClienteRead>`). Pill "No asignados" de "Pagos recibidos".
- **`POST /cobranza/pagos/no-asignados`** (`cobranza:crear`, `201`, ADR-229) — captura
  un pago recibido SIN elegir factura todavía (`PagoSinAsignarForm.tsx`, sin "Número de
  pago" ni tope contra pendiente); se asigna después con el endpoint de abajo.
- **`POST /cobranza/pagos/{pago_id}/asignar`** (`cobranza:editar`, ADR-229/231) — asigna
  una `CobranzaFactura` (`cobranza_id` + `monto_aplicado`) a un pago capturado sin
  asignar; solo aplica una vez (un pago ya asignado no se reasigna por aquí).
  `monto_aplicado` puede ser MENOR al monto total del huérfano — el resto se queda en el
  propio huérfano (más chico), no se le asigna de más a la factura.
- **`DELETE /cobranza/pagos/{pago_id}`** (`cobranza:editar`, `204`) — SOLO pagos sin
  asignar (ADR-035/271): si el pago ya tiene `cobranza_id`, rechaza con **400** (usar
  `POST .../cancelar`).
- **`POST /cobranza/pagos/{pago_id}/cancelar`** (`cobranza:editar`, `204`,
  ADR-271/286/292) — cancela TODO el pago "global" de una sola vez (todas las filas que
  comparten `pago_multiple_id`, o la única fila si es individual): baja **lógica**
  (`estatus_pago='cancelado'`), nunca borra. Body obligatorio `{"motivo": "..."}`
  (`min_length=3`, **422** si falta o viene vacío) — se persiste en
  `PagoCliente.motivo_cancelacion`. Recalcula CADA `CobranzaFactura` afectada en la misma
  transacción; **ADR-286**: SÍ puede deshacer una factura/orden ya `cobrada` (revierte la
  cascada `CobranzaFactura → FacturaCliente → OrdenCliente`). **ADR-292 (sustituye el
  409 original):** ya NO se rechaza si alguna orden involucrada tiene una
  `FacturaAgencia`/`FacturaVendedor`/`FacturaAfiliado` comprometida — en vez de eso,
  por cada orden afectada con una comisión **`autorizada`**, cancela en cascada la
  `Requisicion` ligada (motivo con el prefijo "Cancelado en cascada al cancelar el
  pago: ...", ver "Requisicion" abajo — revierte esa factura de proveedor a `recibida`
  y la deja vacía de órdenes); si la comisión ya está **`pagada`**, no se toca (dinero
  que ya salió). **409** solo si el pago ya estaba `cancelado`.

### Requisicion

- **`tipo_requisicion`** gana un 5º valor (**ADR-297**, petición del usuario):
  **`devolucion`** — pago PENDIENTE de OIR hacia el CLIENTE de una Nota de Crédito
  aplicada a una factura que ya estaba cobrada en su totalidad. El sistema la crea
  SOLA al timbrar esa NC (`FacturaClienteService.timbrar`) — nunca se da de alta por
  `POST /cobranza/requisiciones` (ese endpoint no la valida, sigue aceptando solo los
  4 tipos de siempre). Columnas propias: `factura_cliente_id` (FK a la NC) y
  `razon_social_cliente` (heredado de la NC al crearla — misma razón social que ya
  traía la factura de origen); el resto de las FKs (`afiliado_id`/`agencia_id`/
  `vendedor_comision_id`/las 3 `factura_*_id` de proveedor) quedan `null`, igual que ya
  hacía `comision_agencia` con las suyas. `monto_requisicion` = el total de la NC (en
  positivo); `folio_factura_origen` (ver abajo) resuelve al `numero_factura` de la NC.
  Transiciones de estatus y cancelación: **el mismo motor genérico** que los otros 4
  tipos (`pendiente → autorizada → pagada`, rama a `cancelada`) — sin código nuevo ahí,
  ya tolera "ninguna factura de proveedor relacionada" desde que existe
  `comision_agencia`.
- **`GET /cobranza/requisiciones`** (`pagos:leer`) — filtros `tipo_requisicion`,
  `estatus_requisicion`, `afiliado_id`, `agencia_id`, `vendedor_comision_id`. `q` busca en
  número de requisición, número de OC de SAP, el folio de la factura de
  origen (**ADR-282**: `FacturaAfiliado.factura_emisora`/
  `FacturaAgencia.folio_factura_agencia`/`FacturaVendedor.folio_factura_vendedor`, vía
  `EXISTS` correlacionado) y (**ADR-292**) el folio de las órdenes relacionadas
  (`OrdenCliente.folio_orden`/`OrdenEstacion.folio_orden_estacion`, vía las 3 tablas
  puente más `orden_id` directo para `comision_agencia`) — **`devolucion` no se agregó
  todavía a esta búsqueda** (fuera de lo pedido en ADR-297). La lectura expone
  **`folio_factura_origen`** (ese mismo folio, resuelto en lote por página en el
  servicio — `null` para `comision_agencia`, que no tiene factura ligada; para
  `devolucion` es el `numero_factura` de la NC) y (**ADR-292**) **`ordenes_folios`**:
  folios de las órdenes relacionadas separados por coma, también resueltos en lote
  (`null` si no hay ninguna, incluida siempre `devolucion`).
- **`GET /cobranza/requisiciones/{id}`** (`pagos:leer`).
- **`POST /cobranza/requisiciones`** (`pagos:crear`) — alta por CxP. **`numero_requisicion`
  NO se acepta en el payload** (**ADR-282**, `extra="forbid"` → **422** si se manda): es
  "Calculado", el servicio lo genera siempre con el formato `RQ-AAAA-MM-consecutivo`
  (mismo patrón que el folio de `OrdenCliente`, ADR-237/254/275 — consecutivo GLOBAL, sin
  padding, `AAAA-MM` solo etiqueta el momento del alta). `tipo_requisicion`
  exige FKs distintas (**400 `error_dominio`** si faltan): `pago_afiliado` →
  `afiliado_id` + `factura_afiliado_id`; `pago_agencia` → `agencia_id` +
  `factura_agencia_id`; `comision_vendedor` → `vendedor_comision_id` +
  `factura_vendedor_id`; `comision_agencia` → `agencia_id` + `orden_id`. **ADR-282**: para
  los 3 tipos con factura de origen, el servicio además valida que esa factura esté
  `autorizada` (**400 `error_dominio`** si no) y que NINGUNA otra `Requisicion` (de
  cualquier estatus) la tenga ya ligada (**409 `conflicto`** si sí) — antes esto solo lo
  filtraban los combos `facturas-*-disponibles` del alta clásica; ahora se exige también
  en el servicio porque el alta embebida en cada pantalla de Factura (F2, ver la ficha de
  ese módulo) ya no pasa por esos combos. **ADR-283:** el estatus inicial depende del
  tipo — `pago_afiliado`/`pago_agencia`/`comision_vendedor` (con factura de origen, ya
  validada `autorizada` arriba) nacen directo en **`autorizada`**, no en `pendiente`
  (la autorización de Dirección ya ocurrió al autorizar esa factura en Facturación,
  volver a pedirla aquí sería redundante); `comision_agencia` (sin factura de origen)
  es la única excepción y sigue naciendo en `pendiente`.
  Hereda `razon_social_afiliada` del catálogo. Sugiere `porcentaje_comision_vendedor`/
  `porcentaje_comision_agencia_req` desde el catálogo (`Vendedor`/`Agencia`) si se omiten,
  y calcula `requisicion_comision_vendedor`/`requisicion_comision_agencia` sobre
  `OrdenCliente.total`. Calcula `diferencia_afiliada = monto_requisicion -
  FacturaAfiliado.total_factura_afiliado` cuando hay `factura_afiliado_id` — **puede ser
  negativa** (sin CHECK `>= 0`, a propósito: es monitoreo de márgenes, no una validación).
  `monto_requisicion` siempre es captura manual, nunca se fuerza a igualar las
  comisiones calculadas.
- **`PUT /cobranza/requisiciones/{id}`** (`pagos:editar`) — **400 `error_dominio`** si ya
  no está `pendiente` (editar una requisición ya autorizada alteraría lo aprobado sin que
  Dirección lo revise otra vez). Recalcula los campos derivados si cambian sus insumos.
- **`POST /cobranza/requisiciones/{id}/estatus`** (`pagos:editar`) — canal **operativo**:
  `pendiente → cancelada`, `autorizada → pagada` (body opcional
  `fecha_pago_requisicion`, default hoy), `autorizada → cancelada`, y (**ADR-292**)
  `pagada → cancelada` (body `{"motivo": "..."}` obligatorio, **422** si falta — es el
  botón "Cancelar Pago a Proveedor" del frontend). Cualquier cancelación con una
  factura de proveedor ligada la revierte a `recibida` y le borra sus filas
  `FacturaXOrden`/asignaciones (sin tocar `monto_factura_*`/`iva_factura_*`, quedan como
  registro histórico). Pedir `autorizada` por aquí da **403** y remite al canal
  dedicado.
- **`POST /cobranza/requisiciones/{id}/autorizar`** (`pagos:leer`) — **canal dedicado**
  para `pendiente → autorizada` (ADR-046): el permiso del router es `leer` a propósito,
  porque Dirección no tiene `pagos:editar`; la autorización real (**Dirección/Admin**) se
  valida dentro del servicio → **403** para cualquier otra área, incluida la CxP que
  capturó. Mismo diseño que `FacturaAfiliado.autorizar` en F2.

Todas las transiciones son **idempotentes** y responden **409 `transicion_invalida`**
ante un salto no permitido.

### MovimientoBancario — primer módulo donde Tesorería captura (ADR-073)

Todo el archivo pide `pagos:leer` en el ROUTER (el nivel que Tesorería ya tenía como
lectora) — la captura real exige `área in (TESORERIA, ADMIN)` **dentro del servicio**,
mismo canal dedicado del ADR-046 aplicado por primera vez a una captura ordinaria (no a
una autorización jerárquica). Cualquier otra área recibe **403** al intentar `POST`/
`conciliar`, aunque el router los deje pasar el chequeo de nivel.

- **`GET /cobranza/movimientos-bancarios`** (`pagos:leer`) — filtros `tipo_movimiento`
  (`cargo`|`abono`), `conciliado`, `fecha_desde`/`fecha_hasta`. `q` busca en referencia y
  descripción.
- **`GET /cobranza/movimientos-bancarios/{id}`** (`pagos:leer`).
- **`POST /cobranza/movimientos-bancarios`** (`pagos:leer` en el router, Tesorería/Admin
  en el servicio) — captura manual, uno por uno (sin carga de archivo en esta versión).
  **409 `conflicto`** si ya existe un movimiento con la misma
  `fecha_movimiento`+`monto_movimiento`+`referencia_bancaria` (con `referencia_bancaria`
  NULL, compara solo fecha+monto) — probable carga duplicada.
- **`POST /cobranza/movimientos-bancarios/{id}/conciliar`** (`pagos:leer` en el router,
  Tesorería/Admin en el servicio) — botón "Conciliar" del mockup. Pasa `conciliado` de
  `false` a `true`, idempotente, **sin transición de vuelta** (una sola vía). Sin
  matching automático contra `CobranzaFactura`/`PagoCliente` en esta versión — puramente
  informativo para el estado de cuenta.

### Complemento de Pago (CFDI "P", ADR-301/ADR-302) — `cobranza:leer`/`cobranza:editar`

Todo bajo `/cobranza/pagos/{pago_id}/complemento-pago*`, donde `pago_id` es el
`pago_cliente_id` de CUALQUIER fila del grupo (pago individual o múltiple) — el
servicio siempre resuelve al REPRESENTANTE del grupo.

- **`GET .../complemento-pago/elegibilidad`** — `{elegible, documentos_relacionados}`.
- **`GET .../complemento-pago`** — **404** si todavía no se preparó.
- **`POST .../complemento-pago`** — crea el `ComplementoPago` (`estatus:
  'preparado'`, `timbrado_via_egrid: true` por default). **409** si no es elegible o ya
  existe uno.
- **`PUT .../complemento-pago`** (petición del usuario, 2026-12-16) — body
  `{timbrado_via_egrid: boolean}`, único campo capturable hoy. **409** si se intenta
  cambiar fuera de `preparado`.
- **`GET .../complemento-pago/archivo-plano`** — descarga el archivo de EJEMPLO/PRUEBA
  (ADR-301, todavía no es el layout real del PAC). Cabecera `X-Campos-Faltantes` igual
  que Factura. **409** si el pago no es elegible.
- **`POST .../complemento-pago/validar-xml`** (multipart, campo `archivo`) — compara el
  XML cargado contra lo capturado. Solo informa, nunca bloquea.
- **`POST .../complemento-pago/enviar-a-timbrado`** — flujo manual: pasa a
  `enviado_a_timbrado` sin llamar a EGRID.
- **`POST .../complemento-pago/timbrar-egrid`** (petición del usuario, 2026-12-16) —
  manda el Complemento directo a EGRID, mismo mecanismo que
  `POST /facturacion/clientes/{id}/timbrar-egrid`. **409** si `timbrado_via_egrid` está
  apagado, o si EGRID rechaza el envío (el motivo queda en `ultimo_error_timbrado`).
  **Decisión explícita del usuario**: reusa el mismo JSON de Factura/NC — ver ADR-302,
  "Corrección posterior 2026-12-16".
- **`POST .../complemento-pago/timbrar`** — registra la respuesta del PAC (folio
  fiscal, XML, PDF) y pasa a `timbrado`. Lo confirma también, automáticamente, el job
  `consultar_estatus_timbrado_complemento_pago.py` (`docs/modulos/jobs.md`) cuando el
  Complemento se mandó vía EGRID.

### Adjuntos de cobranza

- **`POST /cobranza/adjuntos?tipo={comprobante_pago|estado_cuenta}`**
  (`cobranza:leer`) — sube el archivo y devuelve su `ref`. Aunque `comprobante_pago` es
  de CxC y `estado_cuenta` es de Tesorería, ambas acciones usan `cobranza:leer` (no
  `pagos:*`): es la única clave que las 8 áreas satisfacen a la vez (CxC vía `WRITE`,
  las otras 7 —incluida Tesorería— vía su `READ` en la matriz de `cobranza`). El
  guardarraíl fino de quién puede ASIGNAR el archivo a un `MovimientoBancario` vive en
  el endpoint de `MovimientoBancario`, no aquí.
- **`GET /cobranza/adjuntos?ref=...`** (`cobranza:leer`) — descarga. Quita el prefijo
  UUID del nombre (a diferencia de F2, que lo preserva por su deuda histórica — ver
  ADR-071).

**Errores posibles (todo el módulo):** 401 (sin auth), 403 (área sin permiso de router, o
sin la autorización real de Dirección/Tesorería dentro del servicio), 404 (no
encontrado), 409 (`transicion_invalida` / `conflicto` — incluido el guardarraíl de
"no des-cobrar" y el duplicado de `MovimientoBancario`), 422 (validación de
payload/filtros), 400 (`error_dominio` — FKs faltantes según `tipo_requisicion`,
cancelación de una factura ya cobrada, edición de una requisición no-`pendiente`).

## Reportes (F4)

Prefijo `/reportes`. Módulo **100% de solo lectura**: ningún endpoint escribe, no hay
`Create`/`Update`. 4 claves RBAC separadas (`reportes_financiero`/`_comercial`/
`_cobranza`/`_operativo`, ADR-044), todas de solo lectura — Admin no se lista (ADR-040).
Detalle completo de reglas y fórmulas en `docs/modulos/f4-reportes/f4-reportes.md`.

### Estado de resultados (Tanda 1 — `reportes_financiero`, Dirección)

P&L mensual **sin IVA**, base caja. `PeriodoResultados` de la spec v2 **no se persiste**
(desviación consciente — todo se calcula en vivo; ADR a formalizar al cerrar F4).

- **`GET /reportes/estado-resultados?periodo=YYYY-MM`** (`reportes_financiero:leer`) —
  `periodo` opcional (default: mes en curso, resuelto en hora de **México**,
  `America/Mexico_City`, no UTC — ADR-261). Formato validado con patrón estricto
  (`^\d{4}-(0[1-9]|1[0-2])$`); inválido → **422**. Responde el periodo pedido (todos los
  renglones), el periodo anterior (para la tendencia), la tendencia ya calculada, y el
  histórico de 6 meses terminando en el periodo pedido (orden cronológico).
  - *Facturado en el periodo* = `SUM(FacturaCliente.subtotal_factura)` con
    `estado_facturacion IN (timbrada, entregada, cobrada)` — excluye borradores
    (`preparada`/`enviada_a_timbrado`) y `cancelada`. Las Notas de Crédito
    (`tipo_comprobante='E'`, ADR-293) se netean solas: su `subtotal_factura` ya vive
    negativo.
  - *Cobrado en el periodo* = pagos de cliente `pagado`, no huérfanos y que **no** sean
    el pago sintético de una Nota de Crédito (`factura_egreso_id IS NULL`), prorrateados
    a sin-IVA (`monto_aplicado × subtotal_factura / total_factura`, redondeado fila por
    fila antes de sumar).
  - Costos directos (afiliados/agencias/comisiones vendedores/comisiones agencias): cada
    uno con *Facturado* (informativo) y *Pagado* (`Requisicion` en `pagada`, prorrateado
    a sin-IVA contra la factura de proveedor ligada — o contra la `OrdenCliente` para
    `comision_agencia`, que no tiene factura). `Requisicion.monto_requisicion`
    **confirmado que SÍ incluye IVA** (confirmado con el equipo, 2026-11-26).
  - Costos indirectos (Nóminas/Overhead): `SUM(CostoAdicional.monto_costo)` por
    `tipo_costo` y `periodo_contable` — **sin IVA, sin prorrateo** (confirmado).
  - `utilidad_bruta` = Cobrado − suma de los 4 "Pagado"; `utilidad_neta` = `utilidad_bruta`
    − Nóminas − Overhead. Márgenes/porcentajes `null` (nunca división por cero) cuando su
    denominador es 0.
- **`GET /reportes/estado-resultados/exportar?periodo=YYYY-MM&formato=xlsx|csv`** —
  mismo permiso. Exporta la tabla de 3 secciones + totales del periodo pedido. Responde
  bytes con `Content-Disposition: attachment`. Registra la exportación en el log de
  seguridad (`EventoSeguridad.EXPORTACION_REPORTE`, `app/core/security_log.py`) —
  usuario, periodo, formato; nunca el contenido.

### Dashboard comercial (Tanda 2 — `reportes_comercial`, Dirección/Ventas)

- **`GET /reportes/comercial?ventana=ytd|mes|trimestre&periodo=YYYY-MM`** — `ventana`
  default `mes`; `periodo` opcional (default: mes en curso, hora de México). `ventana`
  resuelve la ventana de fechas así: `mes` = el mes de `periodo`; `trimestre` = el
  trimestre calendario que contiene a `periodo` (ene-mar/abr-jun/jul-sep/oct-dic);
  `ytd` = 1 de enero del año de `periodo` hasta el fin de ese mes.
  - *Ventas* = `SUM(OrdenCliente.total)` con `estatus_orden <> 'cancelada'`,
    `fecha_venta` en la ventana. *Ticket promedio* = ventas / órdenes (`null` si 0
    órdenes). *Comisiones vendedores* = suma de la comisión de TODAS las órdenes en
    ambos roles (ver abajo).
  - **Top vendedores:** "Ventas" cuenta SOLO las órdenes donde el vendedor es
    PRINCIPAL (nunca se duplica una orden por tener 2 vendedores); "Comisión total"
    suma la comisión como principal (`total × porcentaje_comision_vendedor_principal_snap
    / 100`) **y** como secundario (`total ×
    porcentaje_comision_vendedor_secundario_snap / 100`) de TODAS sus órdenes en
    cualquiera de los 2 roles — el mismo `Vendedor` es una sola fila, nunca dos.
  - **Top anunciantes / Top categorías (Giro Empresarial):** `GROUP BY`
    `anunciante_id`/`categoria_id`; `categoria_id IS NULL` se agrupa como
    "Sin categoría".
  - **Top agencias:** incluye "Trato directo" (`agencia_id IS NULL`, comisión siempre
    0). El % de comisión mostrado es el promedio PONDERADO real (comisión total /
    ventas totales de esa agencia), no un promedio simple de los `%_snap` de cada
    orden.
  - **Evolución mensual:** 6 meses terminando en el mes de `periodo` (no en la
    ventana elegida).
  - Los 4 cortes "Top" regresan máximo 10 filas, ordenadas por su monto descendente.
- **`GET /reportes/comercial/exportar?ventana=...&periodo=...&formato=xlsx|csv`** —
  mismo permiso. `.xlsx` con una hoja por sección (Resumen, Top vendedores/anunciantes/
  categorías/agencias, Evolución mensual); `.csv` con las mismas secciones
  concatenadas en un solo archivo (separadas por fila en blanco, con su propio título).

### Dashboard de cobranza (Tanda 2 — `reportes_cobranza`, Dirección/Facturación/Tesorería/CxC/CxP)

"Al corte" de **hoy** — no es un periodo seleccionable como el P&L. **Montos CON IVA**
(a diferencia del Estado de resultados): es dinero real a recibir.

- **`GET /reportes/cobranza?mes=YYYY-MM&ventana_dso_dias=90`** — `mes` solo afecta el
  KPI "Cobrado del mes" (default: mes en curso); `ventana_dso_dias` (default 90, 1-3650)
  es la ventana del DSO.
  - **Aging:** UNA consulta agregada (`CobranzaFactura` JOIN `FacturaCliente` LEFT JOIN
    `PagoCliente`, `GROUP BY` por factura, `estatus_cobro <> 'cobrada'`) trae el saldo
    (`total_factura − SUM(pagos pagado)`) y `fecha_estimada_cobro` de cada factura
    abierta; las 5 cubetas (corriente/1-30/31-60/61-90/90+, por `hoy −
    fecha_estimada_cobro`) se clasifican en Python sobre ese resultado YA agregado —
    nunca una consulta por factura (a diferencia de
    `CobranzaFacturaService.adeudo_vencido`, ADR-277, que esta vista explícitamente
    NO reutiliza).
  - **DSO** = saldo por cobrar ÷ ventas facturadas (`total_factura`, con IVA) en los
    últimos `ventana_dso_dias` días terminando hoy, × `ventana_dso_dias`. `null` si no
    hubo ventas en la ventana (no división por cero). Global y por anunciante.
  - **Cobrado del mes:** `SUM(PagoCliente.monto_aplicado)` `pagado` en el mes de `mes`
    — excluye `cancelado` y el pago sintético de una Nota de Crédito (ADR-293), pero a
    propósito **SÍ incluye pagos huérfanos** (`cobranza_id IS NULL`, ADR-229): a
    diferencia del "Cobrado" del P&L (que los excluye porque necesita una factura de
    la que derivar el sin-IVA), un pago sin asignar todavía sigue siendo dinero real
    ya recibido.
  - **Cobranza por anunciante:** todas las filas con saldo > 0 (sin tope Top-N),
    ordenadas por saldo descendente.
- **`GET /reportes/cobranza/exportar?mes=...&ventana_dso_dias=...&formato=xlsx|csv`** —
  mismo permiso. Secciones: Resumen, Aging, Cobranza por anunciante, Evolución mensual.

### Dashboard operativo (Tanda 3 — `reportes_operativo`, TODAS las áreas)

Única vista de F4 sin restricción real de área (es la única que ve Nóminas). Mismo
patrón de ventana que el Dashboard comercial (`ytd`/`mes`/`trimestre`, reutiliza la
misma resolución de fechas).

- **`GET /reportes/operativo?ventana=ytd|mes|trimestre&periodo=YYYY-MM`** — `ventana`
  default `mes`; `periodo` opcional (default: mes en curso, hora de México).
  - **Día "ya medido":** un `OrdenEstacionDia` cuenta para cumplimiento/incidencias
    solo si YA tiene una fila `Verificacion` (INNER JOIN por `orden_estacion_dia_id`) y
    NO está `cancelada` — `Verificacion.reconciliada` NO se usa como filtro (es un
    campo muerto en el código actual, siempre `True`; ver `verificacion.py`). Un día
    futuro sin verificar no penaliza el %; un día cancelado (ADR-104) tampoco cuenta
    como incumplimiento, pero SÍ genera su propia incidencia `spot_no_emitido`
    automáticamente.
  - **Cumplimiento por estación:** `GROUP BY Estacion`, `ordenado = SUM(spots_asignados)`,
    `ejecutado = SUM(spots_verificados)` de esos días ya medidos. `cantidad_spots_bonificables`
    (a nivel `OrdenEstacion`) **NO se resta** (decisión 9 de la ficha, "por ahora" — el
    modelo no separa esos spots a nivel de día). `pct_cumplimiento` = `null` y la
    estación se excluye del listado si `ordenado = 0` (nunca división por cero);
    `cumplimiento_general_pct` es GLOBAL (`SUM(ejecutado)` / `SUM(ordenado)` de todas
    las estaciones), no un promedio de los porcentajes por estación.
  - **Incidencias por afiliado:** `Incidencia` JOIN `OrdenEstacion` → `Estacion` →
    `Afiliado`, `GROUP BY` afiliado y `tipo_incidencia` (los 5 valores exactos:
    `faltante`/`excedente`/`cambio_horario`/`cambio_fecha`/`spot_no_emitido`), filtrado
    por `fecha_incidencia` en la ventana. "OE totales del afiliado" (denominador de la
    tasa) = `COUNT(DISTINCT OrdenEstacion)` con al menos un día ya medido en la
    ventana — el MISMO conjunto que cumplimiento, para que numerador y denominador
    midan lo mismo. `tasa_pct = total / oe_totales × 100`; `alerta = true` si
    `tasa_pct > 10`.
  - **Afiliados activos** (KPI) = `COUNT(DISTINCT Afiliado)` con al menos un día ya
    medido en la ventana (mismo conjunto de arriba) — NO es el total de afiliados del
    catálogo.
  - **Composición de incidencias:** los 5 tipos agregados globalmente (no por
    afiliado) sobre el mismo filtro de `fecha_incidencia`; `pct` = % del total de
    incidencias de la ventana (`null` si no hubo ninguna).
- **`GET /reportes/operativo/exportar?ventana=...&periodo=...&formato=xlsx|csv`** —
  mismo permiso. Secciones: Resumen, Cumplimiento por estación, Incidencias por
  afiliado, Composición de incidencias.

### Exportación a Excel/CSV (transversal, `app/shared/exportacion.py`)

Utilidad reutilizable por las 4 vistas de F4 (y cualquier exportación futura, no solo
este módulo). Neutraliza CSV/formula-injection (ADR-025): un texto que empiece con
`= + - @` o tab/retorno de carro se antepone con un apóstrofe en `.csv` (fuerza texto al
abrir en Excel/Sheets); en `.xlsx` la celda se fija con tipo de dato string explícito
(sin apóstrofe visible — no hace falta). Celdas numéricas son número real en `.xlsx`
(`number_format` de 2 decimales), nunca texto — incluidos los conteos enteros (spots,
órdenes, OE): se ven con ".00" a propósito, mismo formato uniforme para toda celda
numérica de las 4 vistas.

**Errores posibles (los 4 endpoints de F4):** 401 (sin auth), 403 (área sin la clave
`reportes_*` correspondiente), 422 (`periodo`/`mes` con formato inválido, `formato`
fuera de `xlsx|csv`, `ventana` fuera de `ytd|mes|trimestre`, `ventana_dso_dias` fuera
de 1-3650 — todo validado por Pydantic en el router, antes de llegar al service).
