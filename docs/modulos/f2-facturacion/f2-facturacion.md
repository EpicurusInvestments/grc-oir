# Módulo F2 — Facturación · Fase: F2

> **Estado: REFINADA — lista para generar el plan con Claude Code.**
> Ficha de alcance de TODO el módulo `facturacion` (las 5 entidades se implementan juntas
> por su acoplamiento: FacturaCliente es el centro; FacturaAfiliado/FacturaAgencia/
> CostoAdicional dependen de ella o de la OC). Mismo criterio que F1, que terminó
> construyéndose como un solo módulo consolidado por la misma razón.
> Referencias: spec BD v2, `CLAUDE.md` (mapa de módulos, convenciones, máquinas de
> estado), `docs/arquitectura.md` (ADR-002 no-timbrado, ADR-019 estados independientes,
> ADR-030/034/042 patrones ya usados en F1, ADR-039 aritmética de dinero, ADR-040 RBAC).
> Refinada en sesión de planeación del [[fecha]], tras confirmar que F0+F1+F5-00 ya están
> en `main`.

## Propósito

Tomar las Órdenes de Cliente que F1 dejó en `orden_cerrada` y preparar su factura —
**el sistema NUNCA timbra** (ADR-002): arma toda la información, la exporta para un
timbrador externo (PAC), y registra lo que ese PAC devuelve (folio fiscal, XML, PDF).
En paralelo, registra las facturas que OIR *recibe* de afiliados y agencias (costos), y
costos adicionales de nómina/overhead — todo lo que alimentará el Estado de Resultados
de F4 y las Requisiciones de pago de F3.

## Precondición de alta

Solo se puede generar una `FacturaCliente` para una `OrdenCliente` cuyo
`estatus_orden = orden_cerrada`. Si no se cumple, `400 error_dominio`.

La relación es **N:M** desde ADR-064 (desviación de la spec autorizada por el equipo): una
factura puede cubrir varias órdenes cerradas del mismo anunciante, y vive en la tabla
puente `factura_cliente_orden`. Lo que sigue vigente es que una OC **no puede estar en dos
facturas vigentes** (las canceladas no cuentan, ADR-047); con la columna `orden_id` se fue
el índice que lo garantizaba, así que ahora lo valida el servicio con `409`.

### Facturación múltiple

El alta recibe `ordenes_ids`. Con **una** orden es el flujo de siempre; con **varias**, el
servicio exige que compartan **empresa facturadora**, **anunciante** y **receptor** — un
CFDI tiene un solo emisor y un solo receptor, así que mezclarlos es imposible de timbrar.
El receptor se compara como par `(tipo, id)` y no por `agencia_id`: dos órdenes de la misma
agencia pueden diferir en `facturacion_directa_cliente`, y entonces una se factura a la
agencia y la otra al anunciante.

**ADR-236 (petición del usuario, reportado con captura, vía F3) —
`facturado_directo`:** ese mismo booleano `(tipo, id)` que ya calculaba `_receptor_de()`
ahora se PERSISTE en `FacturaCliente.facturado_directo` (default `True`) al crear la
factura — antes solo vivía en memoria durante el alta. F3 (`CobranzaFactura`, que no
conoce `OrdenCliente`) lo necesitaba para filtrar correctamente "facturas del
anunciante" vs "facturas de la agencia" en el picker de Pago Múltiple: `agencia_id`
por sí solo no bastaba (ver `docs/arquitectura.md`, ADR-236).

De las órdenes incluidas se calcula:

| Campo | Regla |
|---|---|
| `subtotal_factura` | suma de los `subtotal` de las órdenes |
| `iva_factura` / `total_factura` | sobre esa suma, como siempre (16 %) |
| `fecha_inicio_transmision` | la más temprana de las órdenes |
| `fecha_fin_transmision` | la más tardía |

Se suman **subtotales**, no totales: sumar importes que ya traen IVA violaría los CHECK
`ck_factura_cliente_iva_calculado` y `ck_factura_cliente_total_suma`.

#### La pantalla

La bandeja "Listas para facturar" tiene **tres modos**, mutuamente excluyentes (ADR-201,
una factura múltiple no puede mezclar receptores). El **normal** factura una orden por
tarjeta — mezcla órdenes directas y vía agencia, cada una resuelve su propio receptor al
facturarla sola. Los otros dos son espejo uno del otro:

- **«Facturar Múltiples Órdenes por Anunciante»**: combo **«Seleccionar Anunciante»** (con
  búsqueda; solo lista anunciantes con 2 o más órdenes **directas** disponibles — las "vía
  agencia" de ese mismo anunciante NO cuentan ni aparecen al elegirlo).
- **«Facturar Múltiples Órdenes por Agencia»**: combo **«Seleccionar Agencia»**, mismo
  criterio invertido — solo agencias con 2 o más órdenes **vía agencia** disponibles (las
  directas de esa agencia no cuentan).

Marcar uno de los dos checks apaga el otro. El botón **«Generar Factura Múltiple»** y el
resumen de seleccionadas son compartidos entre ambos modos.

Mientras no se elija anunciante/agencia la bandeja no lista nada: muestra la invitación a
elegirlo, porque listar todo en modo múltiple invitaría a marcar órdenes de receptores
distintos que el backend va a rechazar. Al elegir, las tarjetas se acotan y cambian su
acción: en vez de «Generar factura →» llevan la casilla **«Incluir en la factura»**. La
tarjeta marcada se distingue por borde y fondo, no solo por su casilla.

El botón **no se deshabilita** con menos de dos órdenes marcadas: valida al hacer clic y
explica qué falta («Selecciona al menos 2 órdenes… Llevas 1»). Un botón muerto sin
explicación deja al usuario adivinando.

El formulario de alta es el mismo (`FacturaClienteForm`), con una prop `ordenes`: muestra
los folios y pedidos concatenados, el periodo consolidado y el **subtotal sumado**, que es
lo que calculará el servicio. Desmarcar el check devuelve todo al modo normal.

#### «Órdenes relacionadas» en el panel de detalle

El panel de *Facturas al cliente* abre con el timeline y las tres tarjetas de importes, y
justo después lleva la sección **«Órdenes relacionadas»** (tag *Derivado*): una fila por
orden con folio, número de pedido del cliente, periodo y **su** subtotal. Con más de una
cierra con el resumen «N órdenes · suma de subtotales».

Se muestra **siempre**, también en facturas de una sola orden: una sección que aparece y
desaparece obliga a recordar por qué, y con una orden la respuesta sigue siendo útil. Si no
hubiera ninguna, lo dice en vez de dejar el hueco.

El badge del encabezado sigue siendo el identificador corto: el folio de la **primera**
orden y, si cubre varias, cuántas más (`OC-2025-0051 +1`). El detalle está en la sección.

Los datos llegan resueltos en la misma respuesta (`ordenes`), sin una consulta por renglón.

Al timbrar, el handoff con F1 promueve **todas** las órdenes a `facturada`; al cancelar,
las revierte todas. Si cualquiera está en `cobrada`, la cancelación entera se rechaza con
**400** y no quedan órdenes revertidas a medias.

En el archivo del PAC va **una sola línea de detalle consolidada** (decisión del equipo),
con los folios y números de orden concatenados por coma. El producto solo se emite si todas
las órdenes coinciden; si difieren, cae a `descripcion_factura`.

**ADR-224 (petición del usuario) — "Concepto" (`descripcion_factura`) sugiere un renglón
por orden:** sin tocar la consolidación de arriba (eso sigue igual), la SUGERENCIA del
campo "Concepto" del formulario de alta ahora arma un renglón por orden (Campaña, periodo,
spots, costo del spot vía `precio_unitario` de la OC, monto, número de orden cliente y
folio), separados por salto de línea cuando hay varias órdenes — antes solo usaba la
primera. Además, `observaciones_factura` ("Observaciones adicionales", campo YA existente)
se integra de verdad al archivo del PAC: antes se resolvía hasta `DatosTimbrado` pero el
adaptador nunca la escribía (bug real, corregido en `adapter_pac_v40.py`).

**ADR-232 (petición del equipo) — se oculta "Ver en Cobranza (F3)":** el botón del
panel de detalle de "Facturas al cliente" que navega a `/cobranza?factura_id=...`
(visible desde `timbrada`/`entregada`/`cobrada`, ADR-072) queda oculto con una
constante (`MOSTRAR_BOTON_VER_EN_COBRANZA = false`) sin borrar su lógica ni la
condición de estado — reactivarlo es solo cambiar esa constante a `true`.

## Entidades (spec BD v2, con 2 desviaciones aditivas aprobadas + 1 entidad nueva)

### FacturaCliente (33 campos spec, con 3 ajustes + 2 desviaciones aditivas)
PK `factura_id`. Órdenes que cubre vía `factura_cliente_orden` (**N:M**, ADR-064 — la spec
las ligaba con `orden_id` 1:1). FKs a `EmpresaFacturadora`/`Anunciante`/`Agencia`
(heredados de la OC), `CuentaContable` (F0-05, ya existe). Derivados de la OC: razón
social/RFC/dirección de facturación, fechas de transmisión, `subtotal_factura`.
`uso_cfdi` (desviación aditiva, ADR-065): clave SAT `c_UsoCFDI`, precargada del
`Anunciante.uso_cfdi_default` si el receptor es directo, siempre editable por factura.
`forma_pago_clave` (desviación aditiva, ADR-065 bis): clave SAT `c_FormaPago`
(`AGREGADOS.MedioPago`), capturada al dar de alta igual que `metodo_pago_clave` — antes
NO se capturaba, se resolvía sola de un catálogo global (ver más abajo). Calculados:
`iva_factura = subtotal_factura * 0.16`,
`total_factura = subtotal_factura + iva_factura`.

**Ajuste 1 — `layout_factura_id` → `layout_factura` (texto libre).** El catálogo
`LayoutFactura` nunca se construyó en F0. Se reemplaza el FK `NOT NULL` por un campo de
texto libre (nullable), sin catálogo por ahora — extensión aditiva documentada, a
revisar si el negocio pide más de una plantilla real en el futuro.

**Ajuste 2 — `metodo_pago_id` → `metodo_pago_clave` (texto).** `MetodoPago` no es tabla
propia: vive dentro de `ConstantesSistema` (grupo `FormaPago`/`MetodoPago`, ya construido
en F0-05). Se guarda la **clave** directamente (ej. `"03"`, `"PUE"`), sin FK formal —
el frontend puede seguir sugiriendo desde `ConstantesSistema` para poblar el combo, pero
la relación no se valida a nivel de base de datos.

**Ajuste 3 — `factura_relacionada_id` (self-FK único) → tabla N:N
`factura_cliente_relacionada` (ADR-062).** La pantalla de "Nueva factura" necesitaba
poder marcar VARIAS facturas del mismo anunciante como relacionadas (control de
sustituciones/canceladas, no solo un CFDI previo), y CFDI 4.0 admite varios
`CfdiRelacionado` bajo un mismo `TipoRelacion` — así que la cardinalidad de la spec se
amplió de 1 a N. `FacturaClienteCreate.facturas_relacionadas_ids: list[UUID]`; el combo
del frontend (`MultiSearchableSelect`) se filtra por `anunciante_id` de la orden y
muestra también las facturas canceladas a propósito (es el control que pidió negocio).

**Máquina de estados propia** (`estado_facturacion`, ya predefinida en `CLAUDE.md`):
```
preparada → enviada_a_timbrado → timbrada → entregada → cobrada
                                                        ↘ cancelada (desde los 4 primeros)
```
`folio_fiscal_sat`, `fecha_timbrado`, `xml_path`, `pdf_path`: NULL hasta timbrar; se
llenan al pasar a `timbrada` (vía el mismo endpoint genérico de adjuntos que F1, ver
"Adjuntos" abajo, para XML/PDF).

**ADR-248 (petición del usuario, "NEW FEATURE") — checkbox "Facturado en sistema
externo":** `FacturaCliente.facturado_en_sistema_externo` (bool, default `False`) —
solo IDENTIFICA que esta factura en realidad se facturó en otro sistema (p.ej. OIR).
No cambia ningún cálculo ni ninguna otra parte del flujo: el monto para OIR sigue
siendo `total_factura`, derivado de las órdenes por ESTE sistema. Se consulta en el
panel de detalle de la factura (badge "Facturado en sistema externo"). Sin backfill: el
default `False` es correcto para toda factura ya timbrada antes de esta feature.

> **Reutilizado (2026-12-15, petición del usuario):** originalmente se capturaba en
> "Registrar respuesta del timbrado" — desde ADR-302 (sección "Corrección posterior
> 2026-12-15") es también el checkbox que, en el panel de detalle mientras `preparada`,
> decide el flujo EGRID (automático) vs. manual, reemplazando al `timbrado_via_egrid`
> que se había creado para eso el 2026-12-13. "Registrar respuesta del timbrado" ya NO
> lo captura — ver el detalle del check más abajo, en la sección de EGRID.

**Orden de la lista (ADR-202, petición del usuario):** "Facturas al cliente" ordena por
Fecha (`fecha_factura`) y No. factura (`numero_factura`), AMBAS descendentes — a
diferencia de FacturaAgencia/FacturaAfiliado/FacturaVendedor (ADR-086, que ordenan por
`created_at`, el momento del alta), aquí es explícitamente lo que pidió el usuario.

### FacturaAfiliado (13 campos spec + 2 aditivos)
PK `factura_afiliado_id`. FK a `Afiliado`. Captura manual o carga de archivo, por **CxP**
(no Facturación — ver RBAC). `total_factura_afiliado` calculado
(`monto + iva`). Estados: `recibida → autorizada → pagada` (**ADR-282**: se quitó el
paso intermedio `en_revision` que traía la spec v2 — petición explícita del usuario,
afecta por igual a `FacturaAgencia`/`FacturaVendedor`, que comparten el mismo enum
`EstatusFacturaProveedor` y la misma `TRANSICIONES_PROVEEDOR`; ver ADR-282 en
`docs/arquitectura.md`). "Autorizar" y "Devolver a capturista" (esta última ahora es
`recibida → recibida`, idempotente) se ofrecen juntos directo sobre `recibida`.

**Alta de Requisicion embebida (ADR-282):** cuando la factura está `autorizada`, el
detalle muestra un bloque "Generar requisición de pago"
(`RequisicionInlineForm.tsx`, compartido por las 3 pantallas de este grupo) que da de
alta la `Requisicion` de F3 sin salir de esta pantalla — ver la ficha de F3 para el
detalle del endpoint y la validación de elegibilidad. **ADR-291 (fix de UI):** se quitó
el letrero "Sugerido, editable" de "Monto de la requisición" — desalineaba esa fila
contra "Número de OC (SAP)".

**`ordenes_asignadas` (ADR-084, no es columna de la tabla):** cuántas `OrdenEstacion`
tiene asignadas — se resuelve en el servicio (conteo `GROUP BY` sobre
`FacturaAfiliadoOrden`, una sola consulta por página) y se expone solo en
`FacturaAfiliadoRead` para pintar la columna "OE Asig." de la lista.

**Aditivos** (`archivo_pdf_path`/`archivo_xml_path` — ADR-070): la factura del afiliado
se sube en PDF y XML por separado, mismo mecanismo de adjuntos que ya usa el CFDI de
`FacturaCliente`. Los campos legado `archivo_nombre`/`archivo_path` (spec) siguen ahí
sin tocar, pero ningún formulario los llena desde que existen estos dos.

**Combo "Folio de la Orden Interna" en alta Y edición (ADR-070, multi-selección desde
ADR-083, también al editar desde ADR-087):** el formulario ofrece agregar VARIAS OE
`cerrada` del afiliado (`GET /afiliados/ordenes-facturables?afiliado_id=&excluir_de_
factura_id=`), una por una con búsqueda; al guardar, la factura queda asignada a cada
una (`ordenes_estacion_ids: UUID[]`, en `FacturaAfiliadoCreate` y también en
`FacturaAfiliadoUpdate`). **Desde ADR-217 el combo YA NO ofrece una OE que tenga factura
registrada en OTRA factura** (petición del usuario — revierte la idea original de
"parcialidades libres" de la spec); al editar, `excluir_de_factura_id` evita que la
propia factura se autoexcluya. El backend de creación/edición sigue aceptando mandar
explícito el id de una OE ya facturada (esa capacidad no se quitó, solo el combo dejó de
sugerirla). El monto asignado a cada una es su propio `importe_emisora`
(no una repartición del Subtotal). Subtotal/IVA se capturan a mano, sin auto-llenarse
desde las OE elegidas (con varias no hay un solo monto que copiar); la sección
"Asignación a órdenes estación" muestra en vivo **Asignado** (suma de `importe_emisora`
de las OE agregadas) y **Sin Asignar** (Subtotal capturado − Asignado), igual en alta,
edición y en el detalle de solo lectura. **Al editar** (ADR-087), el afiliado también se
puede reasignar (antes quedaba fijo) y la lista de OI llega precargada con lo ya
asignado — el backend reconcilia al guardar: agrega lo nuevo, quita lo removido, deja
intacto lo que sigue (no recalcula `monto_asignado` de lo que no se tocó).

**ADR-264 (petición del usuario, con captura) — el combo también ADMITE OE
`facturada`/`cobrada`, no solo `cerrada`** (se revisa el estado de la `OrdenCliente`
PADRE, que sigue avanzando después de que la OE queda `cerrada`; la OE en sí no tiene
sub-estado posterior). **Y `autorizar()` se bloquea si alguna OE asignada viene de una
OC que todavía no está `cobrada`** — protege el flujo de caja (OIR no le paga al
afiliado antes de haber cobrado esa orden al cliente); mensaje de dominio claro listando
los folios pendientes. Misma regla, igual aplicada a `FacturaAgencia`/`FacturaVendedor`
abajo.

**ADR-267 (bug real, petición del usuario, con captura) — el combo se recortaba y no
dejaba ver/hacer scroll a más órdenes:** no era un problema de estos 3 formularios en
particular, sino del componente compartido `SearchableSelect.tsx` (usado también fuera
de facturación) — su lista desplegada quedaba atrapada dentro del `overflow` acotado del
panel de edición. Se resolvió ahí (portal a `document.body` + posición recalculada en
vivo), sin tocar nada de este módulo. Detalle completo en `docs/arquitectura.md`
(ADR-267).

### FacturaAfiliadoOrden (5 campos spec)
Relación N:M `FacturaAfiliado` ↔ `OrdenEstacion` **cerrada** — permite repartir el costo
de una factura del afiliado entre varias OE. `monto_asignado` + `notas_asignacion`.

**`folio_orden_estacion`/`nombre_estacion` (ADR-085, no son columnas de la tabla):**
resueltos en el servicio (`JOIN OrdenEstacion → Estacion`, en lote) y expuestos solo en
`FacturaAfiliadoOrdenRead` — sin esto, la lista de asignaciones del detalle solo podía
mostrar el UUID crudo de la OE. **`folio_orden` (ADR-218, aditivo):** mismo criterio,
un `JOIN` más hasta `OrdenCliente` — lo consume Cobranza (F3) reusando este mismo
endpoint para el badge "Orden de servicio" del detalle de Requisiciones.

### FacturaAgencia (15 campos spec)
PK `factura_agencia_id`. FK a `Agencia`. Captura manual o carga, por **CxP**. Mismos
4 estados que `FacturaAfiliado`.

**ADR-239 (petición del usuario, con captura) SUSTITUYE el criterio de ADR-079 para
esta entidad:** la relación con `OrdenCliente` deja de ser 1:1-por-factura (columna
`orden_id` en la cabecera) y pasa a ser **N:M vía `FacturaAgenciaOrden`**, mismo patrón
que `FacturaAfiliadoOrden` — una factura de agencia acumula VARIAS órdenes. La validación
DURA sigue sin rechazar que la misma OC aparezca en facturas de agencia DISTINTAS
(`UniqueConstraint(factura_agencia_id, orden_id)` solo impide repetirla DENTRO de la
misma factura) — pero desde **ADR-264** el combo YA NO la sugiere si ya está en OTRA
factura de agencia (mismo giro que ADR-217 le dio a `FacturaAfiliado`; ver el bloque
ADR-264 de esa sección). `porcentaje_comision_agencia`
(columna única de la cabecera) desaparece: cada fila de la puente congela su propio
`porcentaje_comision_snap` (el `%` YA PACTADO de esa orden,
`OrdenCliente.porcentaje_comision_agencia_snap`, con el default del catálogo Agencia
como respaldo) y su `comision_calculada = OrdenCliente.total * porcentaje / 100`.
`monto_factura_agencia`/`iva_factura_agencia`/`total_factura_agencia`/`comision_agencia`
(esta última, alias del mismo valor que `monto_factura_agencia`, NOT NULL) ya NO se
capturan a mano — se CALCULAN como la suma de las comisiones de las órdenes elegidas,
más IVA a la tasa central (a diferencia de `FacturaAfiliado`, donde el IVA sigue siendo
"Manual": ahí sí hay una factura real de un tercero que reconciliar, aquí ya no).

**Combo "Buscar y agregar" (ADR-239, multi-selección — mismo patrón que el de OI en
`FacturaAfiliado` desde ADR-083):** el alta/edición ofrecen agregar VARIAS OC de la
agencia elegida, ya `orden_cerrada`, `facturada` o `cobrada` (ADR-264; antes solo
`orden_cerrada`) y que no estén ya en otra factura de agencia (ADR-264;
`GET /agencias/ordenes-facturables?agencia_id=&excluir_de_factura_id=`, que también trae
el `%` propio de cada orden). La edición hace todo lo que hace el alta: puede reasignar
agencia y editar qué órdenes tiene asignadas (`ordenes_ids: UUID[]`, reconciliado igual
que `ordenes_estacion_ids` en `FacturaAfiliado`: agrega, quita, deja intacto lo que
sigue). **`autorizar()` se bloquea (ADR-264) si alguna orden asignada no está
`cobrada`** — mismo criterio y mismo mensaje que `FacturaAfiliado`.

**`agencia`/`ordenes_asignadas` (no son columnas de la tabla):** resueltos en el
servicio en lote, expuestos solo en `FacturaAgenciaRead` — `ordenes_asignadas` (mismo
criterio que en `FacturaAfiliado`) pinta la columna "Órdenes asig." de la lista.
`folio_orden`/`numero_orden_cliente`/`anunciante`/`producto`/`orden_total` ahora viven
en `FacturaAgenciaOrdenRead` (`GET /{id}/ordenes`), una fila por orden de la factura —
ya no tiene sentido una sola de esas columnas en la cabecera.

**Aditivos** (`archivo_pdf_path`/`archivo_xml_path` — ADR-080, mismo mecanismo que
ADR-070 en `FacturaAfiliado`): la factura de la agencia se sube en PDF y XML por
separado. Los campos legado `archivo_nombre`/`archivo_path` (spec) siguen ahí sin
tocar, pero ningún formulario los llena desde que existen estos dos.

### FacturaAgenciaOrden (ADR-239, nueva — N:M `FacturaAgencia` ↔ `OrdenCliente`)
Tabla puente: `porcentaje_comision_snap` + `comision_calculada`, ambos congelados al
agregar la orden (no se recalculan solos si la orden o el catálogo cambian después).
`UniqueConstraint(factura_agencia_id, orden_id)`: la misma orden no se repite DENTRO de
una factura; la validación dura sigue sin impedir que esté en otras, pero desde
ADR-264 el combo ya no la sugiere si ya está en otra. Mismo criterio de
denormalización que `FacturaAfiliadoOrden`: `FacturaAgenciaOrdenRead` resuelve
`folio_orden`/`numero_orden_cliente`/`anunciante`/`producto`/`orden_total` en lote.
**Replicado en la MISMA entrega para `FacturaVendedor`** (petición del usuario —
"hazlo para todos de una vez"): ver ADR-240 y la sección de `FacturaVendedor` abajo.

### FacturaVendedor (entidad NUEVA — sin equivalente en la spec BD v2, ADR-082)
PK `factura_vendedor_id`. FK a `Vendedor` (**solo el principal** —
`OrdenCliente.vendedor_principal_id`, nunca el secundario, decisión confirmada con el
usuario al agregarla). Captura manual o carga, por **CxP**. Mirror funcional exacto de
`FacturaAgencia` (mismos 4 estados, mismo `EstatusFacturaProveedor`, mismo candado de
`autorizar()` solo Dirección/Admin) — incluido el cambio N:M de ADR-240 (mismo día que
ADR-239, mismo patrón, aplicado a la MISMA entrega por petición explícita del usuario):

- **ADR-240 (mirror exacto de ADR-239):** la relación con `OrdenCliente` es N:M vía
  `FacturaVendedorOrden` — una factura de vendedor acumula VARIAS órdenes, cada una con
  su propio `%` ya pactado (`OrdenCliente.porcentaje_comision_vendedor_principal_snap`,
  con el default de `Vendedor.porcentaje_comision_default` como respaldo — a
  diferencia de lo que decía una versión anterior de esta ficha, la factura de
  comisión YA NO renegocia un % propio independiente de la orden: usa el de la orden
  primero). `monto_factura_vendedor`/`iva_factura_vendedor`/`total_factura_vendedor`/
  `comision_vendedor` se CALCULAN (suma de comisiones + IVA a tasa central), ya no se
  capturan a mano. `ordenes_ids: UUID[]` reemplaza a `orden_id` en
  `FacturaVendedorCreate`/`Update`.
- Combo "Buscar y agregar" (`GET /vendedores/ordenes-facturables?vendedor_id=&excluir_
  de_factura_id=`): OC cuyo `vendedor_principal_id` sea el vendedor elegido, ya
  `orden_cerrada`, `facturada` o `cobrada` (ADR-264) y que no estén ya en otra factura
  de vendedor (ADR-264). **`autorizar()` se bloquea (ADR-264) si alguna orden asignada
  no está `cobrada`** — mismo criterio que `FacturaAfiliado`/`FacturaAgencia`.
- `vendedor`/`ordenes_asignadas` (no son columnas de la tabla): resueltos en el
  servicio en lote, mismo criterio que `FacturaAgencia`.
  `folio_orden`/`numero_orden_cliente`/`anunciante`/`producto`/`orden_total` viven en
  `FacturaVendedorOrdenRead` (`GET /{id}/ordenes`), una fila por orden de la factura.
- **Sin campos legado** `archivo_nombre`/`archivo_path`: al ser una entidad nueva, va
  directo a `archivo_pdf_path`/`archivo_xml_path` — no hay nada que arrastrar por
  compatibilidad (a diferencia de Afiliado/Agencia).
- Adjuntos propios `factura_vendedor_pdf`/`factura_vendedor_xml`
  (`facturacion/proveedor/vendedor/{pdf,xml}/`).
- Pantalla "De vendedores" en el menú, dentro de "Facturas recibidas", después de "De
  agencias".

### CostoAdicional (10 campos spec)
PK `costo_id`. `tipo_costo` ENUM (`nomina`/`overhead`). FK a `OrdenCliente` **nullable**
(NULL = costo general, no ligado a una venta). Captura por **CxP**. Sin máquina de
estados — es un registro simple.

## Cálculos (siempre en el servicio, nunca aceptados del cliente)

- `FacturaCliente`: `iva_factura = subtotal_factura * 0.16`; `total_factura = subtotal +
  iva`. `Decimal`, nunca float (ADR-015).
- `FacturaAfiliado`/`FacturaAgencia`/`FacturaVendedor`: `total_* = monto_* + iva_*`.
- `FacturaAgenciaOrden.comision_calculada = OrdenCliente.total *
  porcentaje_comision_snap / 100`, POR ORDEN (ADR-239) — `FacturaAgencia.comision_agencia`
  (=`monto_factura_agencia`) es la SUMA de esas comisiones; `iva_factura_agencia =
  monto_factura_agencia * 0.16` (a diferencia de `FacturaAfiliado`, aquí el IVA sí se
  calcula).
- `FacturaVendedorOrden.comision_calculada = OrdenCliente.total *
  porcentaje_comision_snap / 100`, POR ORDEN (ADR-240, mirror exacto de ADR-239) —
  `FacturaVendedor.comision_vendedor` es la SUMA de esas comisiones; mismo criterio de
  IVA calculado (no capturado) que `FacturaAgencia`.
- **Advertencia de ADR-039 (aplica desde el día 1 aquí):** cualquier `CHECK` de
  **igualdad** entre montos calculados por separado debe envolverse en `ROUND(x, 2)` en
  ambos lados — SQLite (desarrollo local) guarda `NUMERIC` como `float64` y una suma
  puede fallar por 1 ULP de ruido aunque la aritmética `Decimal` real sea exacta. F2 va
  a tener más aritmética de dinero que F1; no esperar a que la re-siembra lo descubra.

## El "handoff" con F1 — regla de sincronización (nueva, se define aquí)

`OrdenCliente.estatus_orden` pasa de `en_verificacion` a `facturada` **cuando
`FacturaCliente.estado_facturacion` llega a `timbrada`** (confirmado en sesión de
planeación) — no antes (con solo `preparada`/`enviada_a_timbrado` la OC se queda en
`en_verificacion`), ni se espera a `entregada`. Mecanismo: el servicio de F2, al mover
una factura a `timbrada`, debe invocar internamente la transición de la OC (mismo patrón
que F1-02 usó para promover la OC de `capturada`→`en_transmision` al derivar OI) — **no**
un nuevo endpoint HTTP, una llamada de servicio a servicio.

`OrdenCliente.estatus_orden = cobrada` es responsabilidad de **F3**, no de F2 — F2 no
lo toca.

## Exportación del archivo plano — hueco de negocio conocido, diseño aislado

El formato real que espera el PAC sigue **sin definirse** (`[[POR LLENAR]]` desde el
inicio del proyecto). Para no bloquear el resto del módulo:
- Construir un **puerto de exportación** (`TimbradoExportPort`, mismo patrón que el
  puerto de almacenamiento S3/ADR-020) con un adaptador **placeholder** que genera un
  archivo de texto con los campos ya conocidos de `FacturaCliente` en un formato
  simple y explícitamente marcado como **borrador, no el formato real del PAC**.
- Cuando llegue la especificación real, se reemplaza solo el adaptador — el resto del
  flujo (estado `preparada→enviada_a_timbrado`, captura de respuesta) no cambia.
- Dejar esto anotado como pendiente crítico a resolver antes de ir a producción, no
  antes de continuar desarrollando.

## Adjuntos

Reutilizar el mismo patrón genérico de F1 (ADR-042: `documentos.py`, lista blanca de
extensiones + magic bytes), extendiéndolo con nuevos `tipo` para: XML/PDF del CFDI
timbrado (`FacturaCliente`), y el archivo cargado de `FacturaAfiliado`/`FacturaAgencia`/
`FacturaVendedor`/`CostoAdicional`. No se replica el CRUD completo de Contrato — mismo
criterio que F1.

**ADR-203 (petición del usuario, corrige un bug real):** la firma de `xml` en
`_MAGIC_POR_EXTENSION` solo contemplaba UTF-8 (con/sin BOM) — un XML guardado como
"Unicode"/"Unicode big endian" desde Notepad (= UTF-16 LE/BE con BOM) se rechazaba. Se
agregan ambas firmas UTF-16. Además, `AdjuntoFacturaInput.tsx` (compartido por los 4
tipos de factura) agrega un botón **"Ver"** junto a "Descargar" para los adjuntos `_pdf`
— abre un visor (pestaña nueva, `<embed>`, `shared/lib/visorPdf.ts`) para visualizar e
imprimir sin descargar primero, el mismo visor que usan los PDFs de Órdenes.

**ADR-204 (petición del usuario, corrige ADR-203):** el XML seguía rechazándose porque
el prólogo `<?xml ?>` es OPCIONAL en la spec y un archivo armado a mano rara vez lo
trae. La validación de `xml` deja de ser una tabla de firmas fijas y pasa a
`_parece_xml()`: le quita el BOM que detecte (UTF-8/UTF-16 LE/BE) y solo exige que el
contenido, sin espacios iniciales, empiece con `"<"` — ya NO distingue XML de HTML
(aceptado a propósito, es un campo interno), pero sigue bloqueando binarios/ejecutables
renombrados (ninguno arranca con ese carácter).

**ADR-205 (petición del usuario, corrige un bug real):** el botón "Cargar XML del CFDI"
dejaba elegir un PDF (u otro formato) en el explorador — `AdjuntoFacturaInput.tsx`
(compartido por los 4 tipos de factura) usaba el mismo `accept` global de las 9
extensiones del módulo para TODOS los campos. Ahora `accept` y la validación del front
se derivan de `tipo.endsWith("_pdf")`: cada campo se acota a SU propia extensión
(`.xml` o `.pdf` exclusivamente). Solo cambia el front — el backend sigue aceptando
cualquiera de las 9 extensiones sin importar `tipo` (no se tocó).

**ADR-206 (petición del usuario):** el detalle de "Facturas al cliente", en "Datos del
timbrado", agrega **"Ver factura"** (visor de solo consulta, `verEnVisor`) y **"Descargar
PDF"** (`ver`, fuerza descarga) cuando `pdf_path` existe, y **"Descargar XML"** cuando
`xml_path` existe (cada botón según su propio adjunto, independientes entre sí) — ambos
opcionales al registrar el timbrado, pueden faltar. El XML no tiene botón de "Ver" (no
es un documento visual). Mismos endpoints que ya usa `AdjuntoFacturaInput` — sin
cambios de backend.

**ADR-207 (petición del usuario, corrige un bug real):** un nombre de archivo largo
desbordaba el `.dropzone` (scroll horizontal) — el truncado por CSS no alcanzaba dentro
del grid de 2 columnas. `AdjuntoFacturaInput.tsx` ahora trunca a un largo FIJO (5 letras
+ "..." + extensión, p. ej. "factu...xml"), con el nombre completo en un `title` nativo
(tooltip). Afecta a los 4 tipos de factura (mismo componente compartido).

**ADR-290 (petición del usuario): lectura de CFDI al cargar el XML, precarga
Subtotal/IVA editables en Agencia/Vendedor/Afiliado.** `AdjuntoFacturaInput.tsx` gana
una prop opcional `onArchivoXmlLeido` — solo para el slot de XML, llama al endpoint
NUEVO `POST /facturacion/cfdi/leer` (independiente del almacenamiento, no depende de
que el adjunto ya se haya subido) en paralelo a la subida normal. El parser vive en
`backend/app/integrations/facturas_proveedor/parser.py` (capa de integración, patrón
anti-corrupción). Para Agencia/Vendedor esto además revierte PARCIALMENTE ADR-239/240:
Subtotal/IVA dejan de ser 100% calculados — ahora se pueden precargar/capturar
manualmente (el cálculo de comisión se sigue mostrando como referencia), y se quitó el
CHECK de la base que forzaba IVA = Subtotal × 16% exacto. Ver ADR-290 en
`arquitectura.md` para el detalle completo (incluye nota de la corrección de
`alembic_version` de `dev_ordenes.db`, sin pérdida de datos).

## RBAC (confirmado en sesión)

| Entidad | Quién captura | Quién solo lee |
|---|---|---|
| `FacturaCliente` | Facturación | Ventas, Tesorería, CxC, CxP, Dirección, Nóminas |
| `FacturaAfiliado`, `FacturaAgencia`, `FacturaVendedor`, `CostoAdicional` | CxP | Facturación, Ventas, Tesorería, CxC, Dirección, Nóminas |

Admin es superusuario automático en todo módulo (ADR-040) — **no listarlo
explícitamente** en la matriz, ya lo resuelve `_nivel()`.

**Autorización confirmada:** el paso `recibida→autorizada` (ADR-282: antes
`en_revision→autorizada`) de `FacturaAfiliado`/`FacturaAgencia`/`FacturaVendedor` lo
ejecuta **Dirección o Admin** (mismo criterio que la edición de comisiones post-cierre
en F1) — no el propio CxP que capturó el registro.

## Convenciones técnicas obligatorias (de los ADRs de F1, aplican igual aquí)

- Infra CRUD genérica desde `app/shared/` (ADR-032), no reimplementar ni importar de
  `catalogos/`.
- Columnas de fecha/hora/texto largo con `fecha_sql()`/`hora_sql()`/`texto_largo()` de
  `core/db.py` (ADR-036) — nunca `sa.Date()`/`sa.Time()`/`sa.UnicodeText()` a secas.
- Máquinas de estado con el mismo mecanismo de seams ya usado en F1 (transiciones
  explícitas, endpoint dedicado, 409 en transición inválida, idempotente en mismo
  estado).
- PKs UUID, nombres snake_case en español tal cual la spec, `created_at`/`updated_at`/
  `created_by`.

## Integraciones

- **Timbrador externo (PAC)**: salida (archivo plano placeholder) / entrada (folio
  fiscal, XML, PDF) — ver sección de exportación arriba.
- Ninguna otra en esta fase.

## Dependencias

- F1 completo (OC en `orden_cerrada`, OE cerradas). F0 completo (Afiliado, Agencia,
  EmpresaFacturadora, CuentaContable, ConstantesSistema). F5-00 (autenticación real y
  RBAC por área ya en producción).

## Pendientes (no bloquean el arranque de F2)

- Formato real del archivo plano del PAC (ver sección dedicada arriba).
- Catálogo `LayoutFactura` real, si el negocio termina necesitando más de una plantilla.
  Mientras no exista, el campo está OCULTO en el alta y el detalle de "Facturas al
  cliente" (era texto libre sin guía — ver ADR-054); el modelo lo conserva.

## Estado de implementación

- **Tanda 1 (modelo + migración + lectura) — COMPLETA.** Las 5 entidades como tablas
  reales (`factura_cliente`, `factura_afiliado`, `factura_afiliado_orden`,
  `factura_agencia`, `costo_adicional`) en la migración `3e57e45d24cb`, encadenada a
  `a1c8e3d47b92` (F5-00). Ninguna tabla de F0/F1 se toca. 9 endpoints `GET` con
  paginación, filtros propios y búsqueda de texto. RBAC con las dos claves del ADR-044.
  Verificado: **334/334 pytest** (31 nuevas), `ruff`/`mypy` limpios sobre el módulo, SQL
  offline de `mssql` regenerado (0 `NTEXT`, 0 `DATETIME` espurio, 7 `DATE`, 8
  `DATETIME2`, 5 `NVARCHAR(max)`), y ciclo `downgrade`/`upgrade` completo contra la
  SQLite local. **No aplicada a RDS todavía.**
  - Los 4 CHECK de igualdad de montos llevan `ROUND(x, 2)` en ambos lados desde el primer
    día (ADR-039), con prueba de que un centavo de diferencia SIGUE siendo rechazado.
    Solo `FacturaCliente` lleva además el CHECK de `iva = subtotal * 0.16`: en las
    facturas de proveedor el IVA es capturado (spec: "Manual"), puede traer retenciones o
    exentos, e imponerle la tasa rechazaría facturas legítimas.
  - Las 2 UNIQUE (1:1 de `factura_cliente.orden_id` y la compuesta de
    `FacturaAfiliadoOrden`) están probadas por ambos lados: que el duplicado falla y que
    el caso legítimo pasa (varias facturas de agencia por OC; la misma OE repartida entre
    facturas de afiliado distintas). **Nota (ADR-064):** la primera de esas dos
      UNIQUE ya no existe — la relación pasó a N:M y la regla vive ahora en el servicio.
  - **Hallazgo (ADR-045):** el CHECK de formato de `periodo_contable` se escribió primero
    con `LIKE '[0-9]...'` (T-SQL) y SQLite lo rechaza todo, incluido el valor válido. Se
    cambió a `LIKE '____-__'`, portable. Lo encontró la prueba, no la revisión visual.
  - **Hallazgo colateral (fuera de F2):** `migrations/env.py` no importaba
    `constantes_sistema` ni `cuenta_contable`, así que cualquier `--autogenerate` habría
    emitido un `drop_table` de dos tablas ya aplicadas a RDS. Se agregaron los imports.
    La deriva de índices que el autogenerate reportó sobre `constantes_sistema`,
    `contrato` y `marca` se eliminó a mano de la migración de F2 (es preexistente y ajena
    a esta fase) y queda como ticket aparte.

- **Tanda 2 (escritura + máquinas de estado + handoff + puerto de timbrado) — COMPLETA.**
  17 endpoints en total (9 de lectura + 8 de escritura/transición) más el de adjuntos.
  **No requirió tocar el esquema**: `alembic check` confirma 0 operaciones pendientes de
  F2 (todo estaba previsto en la migración de la Tanda 1). Verificado: **355/355 pytest**
  (21 nuevas), `ruff`/`mypy` limpios sobre el módulo.
  - **Handoff con F1 implementado y probado.** `FacturaClienteService.timbrar` invoca
    `OrdenClienteService.marcar_facturada` — método NUEVO y aditivo en F1, el único cambio
    a `app/modules/ordenes/` — con la misma sesión y antes del commit. Las pruebas cubren:
    que `preparada` y `enviada_a_timbrado` NO mueven la orden, que `timbrada` sí la deja en
    `facturada`, que repetir el timbrado es idempotente, y que **si la OC no admite la
    transición el timbrado se revierte entero** (atomicidad).
  - **Cancelar una factura NO revierte la OrdenCliente.** Deshacer `facturada` es una
    decisión de negocio que nadie ha tomado; se dejó explícito en el código y en la prueba
    en vez de inventar un comportamiento. Ver pendientes.
  - **Puerto de timbrado** (`app/integrations/timbrado/`): `TimbradoExportPort` + un
    adaptador **placeholder** cuyo archivo lleva la advertencia *"FORMATO BORRADOR - NO ES
    EL LAYOUT REAL DEL PAC - NO ENVIAR A TIMBRAR"* en la primera línea. Una prueba verifica
    esa marca: si alguien escribe el adaptador real reutilizando el placeholder, falla.
    Deliberadamente NO imita un layout posicional ni un CFDI — un archivo que aparenta ser
    el formato real es peor que uno que evidentemente no lo es.
  - **Hallazgo (ADR-046):** la matriz de la ficha (CxP captura, Dirección solo lee) y la
    regla de autorización (Dirección autoriza) se contradicen si ambas pasan por el mismo
    endpoint: el permiso de módulo bloqueaba a Dirección antes del chequeo de área. Se
    separó `POST /{id}/autorizar` como canal dedicado con permiso de router `costos:leer`,
    igual que el canal de comisiones de F1. Lo encontró una prueba parametrizada.
  - **XML agregado a la lista blanca de adjuntos** (capa de integración compartida), sin
    ampliar en silencio lo que acepta F1: las listas por módulo ahora son explícitas.
- **Tanda 5 (layout real del PAC) — COMPLETA.** Llegó el ejemplo de producción del
  archivo plano y se implementó el adaptador real (**ADR-048**), eliminando el placeholder.
  - Estructura MEDIDA sobre el archivo: 20 secciones, CRLF, valor en la columna 17 (19 en
    `AGREGADOS`), detalle posicional de 17 columnas. Una prueba **regenera la fila de
    detalle del ejemplo byte a byte**; otra compara las 20 secciones y sus campos. Con una
    sola muestra, esa es la única evidencia dura de que el layout está bien.
  - Lo que el modelo no puede llenar se emite VACÍO y se reporta en la cabecera
    `X-Campos-Faltantes`, que la pantalla pinta como advertencia al descargar. **No se
    inventan valores fiscales**: un `ClaveProdServ` equivocado produce un CFDI que timbra
    y está mal, peor que uno que no timbra.
  - **Hallazgo (ADR-049):** al generar el primer archivo contra la base REAL, el export
    reventó — 16 columnas FK de F2 habían quedado en `NullType` porque una `ForeignKey`
    sin tipo explícito hereda el tipo de la columna referida, y esa tabla aún no estaba
    importada. Devolvían `str` en vez de `uuid.UUID`. **Las pruebas no lo veían** porque
    escriben y leen en la misma sesión, sin pasar por la base. Corregido con tipo explícito
    en las 16 y una prueba que falla si alguna columna queda sin tipo.
  - Verificado: **376/376 pytest** (11 nuevas del layout), archivo real generado desde la
    demo (5 407 bytes, 9 campos faltantes listados).

- **Tanda 4 (reversión del handoff al cancelar) — COMPLETA.** Decisión de negocio del
  equipo, documentada en **ADR-047**. Cancelar una factura devuelve la `OrdenCliente` de
  `facturada` a `orden_cerrada`, y el 1:1 pasa de `UNIQUE` a **índice único FILTRADO**
  (`WHERE estado_facturacion <> 'cancelada'`) para que esa orden pueda facturarse de
  nuevo sin borrar el registro de la cancelada.
  - `OrdenClienteService.revertir_facturacion()` — segundo y último toque a F1, gemelo
    hacia atrás de `marcar_facturada()`: sin `commit` propio, invocado desde F2 en la
    misma transacción.
  - **La regla se expresa por el estado de la ORDEN**, no por el de la factura:
    `facturada` → revierte; `cobrada` → **400** (requeriría nota de crédito, fuera de
    alcance); cualquier otro → no hace nada. Así quedan cubiertos sin enumerarlos tanto
    cancelar desde `preparada`/`enviada_a_timbrado` (el handoff nunca ocurrió) como desde
    `entregada`, que la redacción inicial de la decisión no mencionaba pero sí requiere
    reversión.
    **Actualizado en ADR-292 (F3, `docs/arquitectura.md`):** el 400 para `cobrada` deja
    de alcanzarse en la práctica — cancelar la factura ahora cancela en cascada sus
    `PagoCliente` (F3), que revierten la orden de `cobrada` hacia abajo ANTES de este
    punto; el `raise` se quitó de `revertir_facturacion()` por si queda algún camino
    residual (p. ej. una prueba que fuerza el estado a mano sin pasar por la cascada).
  - **Portabilidad verificada, no supuesta:** SQLite SÍ soporta índices parciales (desde
    3.8) y SQLAlchemy emite el mismo DDL para SQL Server y SQLite, así que no hizo falta
    una validación de unicidad de respaldo en el servicio. Lo que sí se ajustó es el
    chequeo que devuelve el 409 legible, que ahora ignora las canceladas.
  - **La bandeja "Listas para facturar" tuvo que cambiar también**, o la decisión quedaba
    a medias: la orden sería re-facturable pero invisible. El filtro va en la condición
    del `JOIN`, no en el `WHERE` (ahí convertiría el `LEFT JOIN` en `INNER`).
  - La migración `3e57e45d24cb` se editó EN SITIO tras confirmar que no se ha aplicado a
    RDS (`alembic_version = a1c8e3d47b92`, `factura_cliente` inexistente ahí). Ciclo
    `downgrade`/`upgrade` verificado.
  - Se retiró la prueba `test_cancelar_no_revierte_la_orden`, que afirmaba el
    comportamiento anterior y quedó invalidada por esta decisión.
  - Verificado: **364/364 pytest** (6 nuevas), `ruff`/`mypy` limpios, DDL comprobado en
    los dos dialectos.

- **Segunda revisión contra la pantalla aprobada** (capturas comparadas, 2026-08-25). Se
  alinearon las diferencias de formato que quedaban:
  - **Sidebar:** grupos y etiquetas del prototipo — «Facturación al cliente», «Facturas
    recibidas» (De afiliados / De agencias) y «Costos».
  - **Facturas al cliente:** botón «+ Generar factura desde orden cerrada» (no «Nueva
    factura»), subtítulo del prototipo, buscador por número/pedido/razón social, **4
    filtros** (Todas · Pendientes timbrar · Timbradas · Cobradas) en vez de uno por estado,
    y la tabla de **8 columnas** (número, pedido, razón social receptor, empresa emisora,
    fecha, total, folio fiscal —con «— sin timbrar —» cuando falta— y estado).
  - **Panel de detalle:** dejó de ser una lista plana. Abre con los badges de estado y
    receptor, el **timeline** del ciclo de vida (Prep. → Enviada → Timbrada → Entregada →
    Cobrada) y las **tres tarjetas** de Subtotal / IVA / Total, y luego las secciones con
    sus tags de origen. Las acciones usan los textos del prototipo («Marcar enviada a
    timbrado →», «Registrar respuesta del timbrado →», «Marcar entregada →», y el
    «Pasa a CxC (Fase 3)» deshabilitado en `entregada`).
  - **Generar factura:** era un formulario plano; ahora es el *form full-screen* por
    secciones del prototipo — bloque ámbar de **datos heredados de la orden**, y tarjetas
    de Identificación, Receptor (con el aviso de «vía agencia» o «facturación directa»),
    Concepto (con la **descripción pre-cargada**), Montos (Subtotal heredado · IVA y Total
    calculados) , Configuración contable y Fechas.
  - Para que el formulario pueda pre-cargar, la bandeja devuelve además empresa emisora,
    spots, duración y el receptor ya resuelto; y la lista de facturas devuelve el **nombre**
    de la empresa emisora, resuelto en una sola consulta por página (sin N+1).
  - **Una diferencia deliberada con el prototipo:** ahí el **Subtotal** es un input
    editable; aquí es de solo lectura con su tag «Heredado». Es la base de los importes
    calculados y viene de lo que F1 cerró: editarlo rompería la correspondencia entre la
    factura y su orden. El receptor SÍ quedó editable, como el prototipo lo marca.
  - Se agregaron al tema los estilos que faltaban (`.mc-*`, `.heredado-*`, `.form-card`,
    `.receptor-nota`, el token `--amber-border`), portados del prototipo.

- **Ajustes contra la pantalla aprobada** (revisión de `Fase_2_-_Facturacion.html` con
  capturas reales, 2026-08-24):
  1. **Bandeja "Listas para facturar"** (faltaba): ítem propio en el sidebar de Ingresos
     con contador en rojo (`urgent`), endpoint
     `GET /facturacion/ordenes-por-facturar` y pantalla de tarjetas —malla, no tabla, como
     el mockup: cada renglón es una decisión ("¿facturo esta?"), no un dato que se compare
     en columnas. «Generar factura →» REUTILIZA `FacturaClienteForm` con la orden fija (se
     muestra el folio, sin selector), no un segundo formulario en paralelo. El endpoint
     vive en F2 y solo LEE el modelo de F1. Desde la Tanda 4 el `JOIN` ignora las
     facturas canceladas, así que una orden cuya factura se canceló REAPARECE aquí.
     Para que la bandeja sea demostrable se agregó una **11.ª OrdenCliente** a la siembra,
     cerrada y sin factura: la única otra orden cerrada (`oc6`) ya tiene factura sembrada,
     así que la pantalla habría salido siempre vacía.
  2. **Badge «Cobrada»**: era teal y debía ser oscuro. **No hizo falta tocar
     `theme.css`**: la clase `.b-dark` ya es exactamente `background: var(--text)` con
     `--text: #181816` —el mismo valor del mockup— y F1 ya la usa para su propio estado
     `cobrada`. El error estaba en el mapeo de `format.ts`; se corrigió ahí, sin tocar
     ningún otro badge.

- **Tanda 3 (frontend + siembra de demo) — COMPLETA.** Módulo
  `frontend/src/modules/facturacion/` con el patrón de pantalla del proyecto (explorador
  con sidebar + lista y panel de detalle), ruta `/facturacion` y **F2 habilitada** en
  `phaseRegistry.ts` con su acento azul (`.phase-f2`, tokens `--blue`/`--blue-border`
  nuevos en `theme.css`). 4 pantallas: Facturas al cliente, de afiliado, de agencia y
  Costos adicionales.
  - **Las acciones se ofrecen solo cuando la transición es válida** desde el estado
    actual: la UI no muestra un botón que el backend rechazaría con 409. Es UX — el
    servidor valida siempre. Hay pruebas por estado que lo verifican.
  - **El botón «Autorizar» NO se oculta por área.** El front no conoce la matriz RBAC; si
    el área no alcanza, el backend responde 403 y el mensaje se pinta tal cual. Ocultarlo
    daría la falsa impresión de que la acción no existe.
  - El sidebar agrupa en **«Ingresos»** y **«Costos»**, que no es cosmética: refleja las
    dos claves de RBAC del ADR-044 (Facturación captura lo primero, CxP lo segundo).
  - El formulario de "Registrar timbrado" (`RegistrarTimbradoForm.tsx` — pantalla
    completa desde ADR-051, ya no un `Dialog` chico) **avisa explícitamente que la orden
    pasará a `facturada`**, porque el handoff ocurre fuera de la vista de esta pantalla.
    Ahí mismo ya se pueden cargar de verdad el XML y el PDF del CFDI (`AdjuntoFacturaInput`,
    opcionales), conectados al endpoint de adjuntos que ya existía sin usarse. También
    captura `serie_timbrado` (columna aditiva NULL, migración `4f2e15c90f71` — ver ADR-051).
  - El botón «+ Generar factura desde orden cerrada» de «Facturas al cliente» YA NO abre
    un alta embebida (esa rama se eliminó): navega a «Listas para facturar» — el único
    punto de alta real, con la orden ya fija — y se inhabilita cuando esa bandeja está
    vacía (ver ADR-053). El salto entre secciones lo permite un `goTo` nuevo en
    `facturacionRegistry`/`FacturacionExplorerPage`, disponible para cualquier otra
    sección que lo necesite.
  - El detalle de «Facturas al cliente» muestra el folio de la `OrdenCliente` de
    origen como badge en el header (junto al estado y la razón social) — antes solo
    aparecía el número de PEDIDO del cliente (`numero_pedido`), que no es lo mismo.
    `folio_orden` viaja denormalizado en `FacturaClienteRead`, resuelto también tras
    cada transición para que no desaparezca al timbrar/entregar/cancelar (ver
    ADR-055).
  - `hooks.ts`: timbrar invalida ADEMÁS la caché de órdenes (`ordenes`), o la pantalla de
    F1 quedaría mostrando un estado viejo tras el handoff.
  - **Siembra de demo** en `scripts/seed_dev.py`: 4 FacturaCliente (una por estado del
    ciclo), 2 de afiliado con su reparto entre OE cerradas, 2 de agencia y 3 costos, más
    las 3 CuentaContable y las 4 ConstantesSistema que F2 necesita y que la siembra no
    cubría. **Los montos no se inventan**: se derivan de la OC/OE ya sembradas, así que
    los CHECK de suma exacta se cumplen por construcción. Los estados se eligieron para
    respetar la invariante del handoff (una OC está en `facturada` si y solo si su factura
    llegó al menos a `timbrada`) — verificado con una consulta sobre la base sembrada.
  - Verificado: `tsc --noEmit` limpio, `eslint` limpio sobre el módulo, **141 pruebas de
    frontend pasan** (136 + 5 nuevas). Los 19 fallos que quedan son preexistentes y ajenos
    a F2 (`window.localStorage` indefinido con Node 26 frente al Node 20 que fija el
    proyecto), en los mismos 4 archivos de siempre.

- **Corrección posterior: el botón «Archivo plano» se oculta en facturas `cancelada`.**
  El backend ya bloqueaba con 409 (`ConflictError`) exportar el archivo de una factura
  cancelada — regla correcta, no se tocó —, pero el frontend nunca leyó ese mensaje de
  dominio: la descarga usa `responseType: "blob"` y el interceptor de `apiClient.ts`
  solo sabe parsear errores JSON, así que en un 409 con blob cae al mensaje genérico de
  axios (`"Request failed with status code 409"`). Mismo defecto latente en las otras
  descargas blob del proyecto (adjuntos/PDFs de OE, contratos), sin arreglar aún. Para
  esta pantalla se optó por evitar la confusión ocultando el botón directamente en vez
  de arreglar el interceptor: es la única acción sin gate de estado en el detalle de
  «Facturas al cliente» (todas las demás ya se condicionan por `estado_facturacion`).

- **Corrección posterior: formato y unicidad de `numero_factura` (bug real).** No
  existía NINGUNA validación: se podían capturar dos facturas con el mismo número, y el
  texto era libre (sin relación con la convención LETRA-NÚMEROS que ya asumía
  `_serie_desde_numero`, ADR-060 bis). Se agregó en ambas capas:
  - **Backend:** validador de Pydantic en `FacturaClienteCreate`/`FacturaClienteUpdate`
    (`_normaliza_numero_factura`) — normaliza a mayúsculas y exige `^[A-Z]-[0-9]+$` (una
    sola letra, un guion, solo dígitos, sin límite de longitud); rechaza con 422 si no
    coincide. Unicidad GLOBAL (no solo por orden) verificada en `create()`/`update()`
    contra `func.upper(numero_factura)` — así también choca contra un registro viejo
    guardado en minúsculas — con 409 `conflicto` nombrando el número duplicado.
  - **Frontend:** mismo regex (con `/i`) en el `zod` de `FacturaClienteForm`, normalizado
    a mayúsculas al enviar — mismo patrón que el RFC en
    Anunciante/Afiliado/EmpresaFacturadoraForm (valida case-insensitive, uppercase solo
    al hacer submit, no mientras se teclea).
  - Sin exención para canceladas: a diferencia de la 1:1 OC↔factura (ADR-047), un número
    de factura no se libera al cancelar — representa un folio ya usado.
  - Se tuvieron que renombrar ~35 números de factura de prueba en
    `test_f2_02_facturacion_escritura.py` que usaban etiquetas descriptivas
    (`"F-REL-A"`, `"F-BANDEJA"`, etc.) que ya no cumplen el formato — quedaron como
    `"F-9NNN"` sin significado mnemotécnico, el nombre de la función de prueba ya lo da.

- **ADR-269 (petición del usuario, con captura) — el prefijo deja de ser "cualquier
  letra":** el regex de arriba (`^[A-Z]-[0-9]+$`) CAMBIA a `^(FMEX|FSOIR)-[0-9]+$` —
  solo esos 2 prefijos exactos (`FMEX-` para factura directa, `FSOIR-` para la que va a
  SAP), el resto de la regla (normaliza a mayúsculas, unicidad global, sin exención
  para canceladas) no cambia. Mismo ADR agrega: fechas de solo lectura de TODO este
  módulo en mes/día/año (`fmtFecha()` de `facturacion/format.ts`, no toca `ordenes` ni
  `cobranza`, cada uno con su propia copia) y validación de FORMA de UUID para el folio
  fiscal del timbrado (`RegistrarTimbradoForm.tsx` + `TimbrarIn.folio_fiscal_sat`),
  antes solo "no vacío". Detalle completo en `docs/arquitectura.md` (ADR-269).

- **ADR-295 (petición del usuario) — "Número de factura" PROPONE un valor, pero sigue
  siendo editable:** al abrir "Nueva Factura" se precarga con el siguiente consecutivo
  `FSOIR-######` disponible (escaneando solo los `FSOIR-...` existentes — los `FMEX-...`
  se ignoran para este cálculo, "el que manda es FSOIR"); al abrir "Nota de Crédito" se
  precarga con el siguiente `NC-<año-mes de hoy>-######`. Mismo criterio de correlativo
  GLOBAL que `OrdenCliente._siguiente_folio()` (ADR-237/254/275): nunca reinicia por
  mes/año, sin padding. Nuevo endpoint
  `GET /facturacion/clientes/siguiente-numero-factura?tipo_comprobante=I|E`
  (`FacturaClienteService.siguiente_numero_factura()`); sin cambios de esquema. Si el
  usuario quiere usar un `FMEX-...` en vez de la sugerencia, lo escribe a mano — el campo
  nunca deja de ser editable.

- **ADR-296 (petición del usuario) — "Registrar respuesta del timbrado" despliega la
  serie y precarga folio/fecha/certificado al cargar el XML:** aplica igual a Factura y
  Nota de Crédito (mismo componente, `RegistrarTimbradoForm.tsx`; "Complemento de Pago"
  queda fuera porque no existe todavía). La SERIE es el prefijo del propio
  `numero_factura` ("NC"/"FSOIR"/"FMEX"), calculada en el frontend sin ida y vuelta al
  servidor. Al cargar el XML YA TIMBRADO (el que regresa el PAC), un parser nuevo
  (`app/integrations/timbrado/lector_respuesta.py`, distinto del que ya existía para
  leer Subtotal/IVA de facturas de PROVEEDOR) lee su Timbre Fiscal Digital — nuevo
  endpoint `POST /facturacion/clientes/cfdi-timbrado/leer` — y SIEMPRE sobreescribe
  folio fiscal/fecha de timbrado/certificado (el XML es la fuente de verdad del
  timbrado, no una sugerencia que respeta lo ya escrito). Lo demás del formulario
  (subida real del archivo, botón Descargar/Ver, checkbox "Facturado en sistema
  externo") no se tocó.

- **ADR-297 (petición del usuario) — Notas de Crédito "de Timbrada hacia adelante" +
  Devolución al cliente si la factura de origen ya estaba cobrada:** la factura de
  origen de una NC ahora debe estar `timbrada`, `entregada` o `cobrada` (antes se
  aceptaba cualquier estado, hasta `cancelada`) — **400** si no. Al timbrar la NC: si
  la `CobranzaFactura` de origen YA está `cobrada`, ya NO se le aplica el
  `PagoCliente` sintético de siempre (la sobre-acreditaba — `importe_pendiente_cobro`
  quedaba negativo, sin aviso: bug real detectado al revisar este ADR) — en su lugar
  se crea una `Requisicion` tipo `devolucion` (ver la ficha de F3) y la `CobranzaFactura`
  de origen "se queda así". Si NO estaba cobrada, sigue exactamente igual que antes.
  Al **cancelar** esa NC, la Requisición `devolucion` se cancela en cascada (salvo que
  ya esté `pagada` — mismo criterio de siempre: lo ya pagado no se toca). Los diálogos
  de "Cancelación de Pago" (Cobranza) y "Cancelar factura" ganan una frase explicando
  este caso. Detalle técnico completo en `docs/arquitectura.md` (ADR-297).

- **Corrección posterior: `regimen_fiscal_emisor`/`regimen_fiscal_receptor` y
  `AGREGADOS.UsoCFDI` ya NO salen de `ConstanteSistema` (ADR-065, bug real).** Al
  completar el catálogo de constantes SAT (ver `f0-05-constantes-sistema.md`), los
  grupos `RegimenFiscal` y `UsoCFDI` pasaron de 1 a varias activas, y
  `_constante_unica(...)` — que exige EXACTAMENTE una activa o reporta el campo como
  faltante — dejó de resolver nada para NINGUNA factura. Además, la regla de
  `RegimenFiscal` usaba la MISMA constante para emisor y receptor, que casi nunca
  comparten régimen fiscal. Se corrigió en dos partes (migraciones `7d5f9c4589c0` y
  `ebdf80f59dd1`, detalle completo en
  `f0-03-catalogos-comerciales.md`/`f0-04-catalogos-facturacion-finanzas.md`):
  - `regimen_fiscal` como columna propia en `EmpresaFacturadora` (emisor), `Anunciante` y
    `Agencia` (receptor, según cuál de las dos sea el receptor real de esta factura) — se
    timbra DIRECTO de la columna, sin pasar por la factura.
  - `uso_cfdi_default` en `Anunciante` (solo sugerencia, precarga el formulario si el
    receptor es directo) + `uso_cfdi` como columna real de `FacturaCliente`
    (`FacturaClienteCreate.uso_cfdi`, resuelta en `create()` como
    `data.uso_cfdi or uso_cfdi_default` — igual patrón que
    `razon_social_facturacion`/`rfc_facturacion`). Si el receptor es la Agencia no hay
    default que sugerir (columna solo en Anunciante): se captura a mano, siempre editable
    por factura sin importar quién sea el receptor.
  - Ambos siguen sugeridos desde `ConstantesSistema`, sin FK formal (patrón
    `metodo_pago_clave`), pero ya ninguno depende de que el catálogo tenga una sola
    activa. `ClaveProdServ`, `ClaveUnidad` y `FormaPago` siguen con el mecanismo viejo —
    mismo riesgo de ambigüedad, pendiente de una corrección equivalente si vuelve a
    hacer falta.

- **Corrección posterior: `AGREGADOS.MedioPago` ya NO sale de `ConstanteSistema`
  (ADR-065 bis, bug real).** El mismo problema volvió a aparecer: al completar el
  catálogo, `ClaveProdServ` (1→4 activas), `ClaveUnidad` (1→3) y `FormaPago` (1→5)
  dejaron de resolver nada. Se resolvió distinto según el caso:
  - `ClaveProdServ`/`ClaveUnidad` describen el tipo de servicio que OIR factura, que NO
    varía por factura — se optó por curar el dato (dejar una sola activa por grupo,
    las mismas que ya funcionaban antes de completar el catálogo) en vez de tocar
    código. Sin migración.
  - `FormaPago` (efectivo/transferencia/tarjeta) SÍ varía por cliente/pago — a
    diferencia de los otros dos, ni siquiera se capturaba antes: `_datos_timbrado()`
    lo resolvía solo del catálogo, mientras que `MetodoPago` (PUE/PPD) sí se captura
    por factura desde siempre. Se corrigió agregando `FacturaCliente.forma_pago_clave`
    (columna real, obligatoria en `FacturaClienteCreate`, migración `a9b3cdeef9e7`) —
    mismo patrón que `metodo_pago_clave`, sin FK formal. Las facturas viejas quedan con
    `NULL` (no se les inventa un valor); las nuevas lo exigen desde el alta.
  - Con esto, de los 5 campos que dependían de "una sola activa", solo
    `ClaveProdServ`/`ClaveUnidad` lo siguen haciendo — y esos dos ya no deberían
    variar, porque describen el negocio, no la factura individual.

- **Corrección posterior: `Detalle.CANT` ya no es "1" fijo — spots reales (ADR-066,
  bug real).** El archivo de referencia real de producción usado para construir el
  layout (ADR-048) también trae `CANT="1"` pese a ser una campaña con muchos spots, así
  que este cambio se confirmó explícitamente con el usuario antes de alejarse de esa
  referencia. `Detalle.CANT` ahora es la suma de `total_spots` de las órdenes de la
  factura; `Detalle.COSTO` se deriva como `subtotal / cantidad` (no es columna propia,
  puramente de presentación) para que `IMPORTE = COSTO × CANT` cuadre — `IMPORTE` sigue
  siendo el subtotal completo, sin cambios. Detalle completo en `docs/arquitectura.md`.

- **Corrección posterior: `Detalle.CANT` pasa de "spots reales" a "spots facturables"
  (ADR-069, bug real tras Spots Bonificables/ADR-067).** Al agregarse Spots Bonificables
  a `OrdenCliente` (F1), `subtotal` dejó de ser `total_spots × precio_unitario` y pasó a
  ser `spots_facturables × precio_unitario` — pero `Detalle.CANT` seguía sumando
  `total_spots` (con bonificables incluidos), así que `Detalle.COSTO` (`subtotal /
  cantidad`) salía diluido por debajo de `precio_unitario` en cualquier orden con
  bonificables. `cantidad` ahora suma `total_spots − cantidad_spots_bonificables` de
  cada orden; `COSTO`/`IMPORTE` (`adapter_pac_v40.py::_detalle()`) no se tocaron — al
  corregir solo lo que alimenta `cantidad`, `COSTO` vuelve a reconstruir el
  `precio_unitario` real. Detalle completo en `docs/arquitectura.md`.

- **Corrección posterior: `Detalle` deja de ser UN solo renglón consolidado — ahora un
  renglón POR Orden de Estación (ADR-279, bug real, petición del usuario con
  captura).** Lo anterior (ADR-066/ADR-069, arriba) seguía produciendo un único
  renglón de `Detalle` para TODA la factura, sin importar cuántas órdenes/estaciones
  cubriera — era una decisión de diseño documentada en el código, no un descuido. Ya
  no: `Detalle` trae un renglón por cada `OrdenEstacion` de cada orden de la factura,
  con `CONCEPTO = [Siglas] [Frecuencia] [Producto] [Duración]` de esa estación,
  `CANT` derivado de `OrdenEstacion.importe_estacion / precio_spot`, `COSTO =
  precio_spot` e `IMPORTE = importe_estacion` — todo a nivel estación, ya no
  consolidado. `ClaveProdServ`/`ClaveUnidad`/`ObjetoImp` siguen siendo un solo valor
  por factura, repetido igual en cada renglón (ver "Pendientes/dudas" más abajo).
  Además, `Personalizados.Campaña` deja de ser "el producto si todas las órdenes
  coinciden, si no la descripción manual" — ahora es un párrafo POR ORDEN (número de
  orden, marca, campaña, folio y periodo, agencia si aplica), apilado con salto de
  línea real cuando la factura cubre varias órdenes. Aplica siempre, no solo en
  facturación múltiple. Detalle completo en `docs/arquitectura.md` (ADR-279).

- **Corrección posterior: `Detalle.COSTO`/`IMPORTE` traían el precio INTERNO con la
  estación, no el del cliente (ADR-280, bug real, petición del usuario con captura).**
  Lo de arriba (ADR-279) usaba `OrdenEstacion.precio_spot` para `COSTO`/`IMPORTE` —
  eso transparentaba al CLIENTE el margen de OIR (la diferencia entre lo que le cobra
  y lo que le paga a la estación/afiliado). Corregido: `COSTO`/`IMPORTE` ahora usan
  `OrdenCliente.precio_unitario` (el precio PACTADO CON EL CLIENTE); la cantidad de
  spots sigue derivándose de `importe_estacion / precio_spot` (ese cálculo interno
  solo recupera el número de spots, nunca el precio en sí) y `IMPORTE = cantidad *
  precio_unitario`. Junto con esto, la sugerencia de "Descripción del servicio" del
  formulario de alta (`FacturaClienteForm.tsx::descripcionSugerida()`, antes ADR-224)
  se reescribió para usar la MISMA plantilla nueva que `Personalizados.Campaña`
  (`_concepto_orden()`) — se había quedado con el formato viejo pese a que el backend
  ya estaba corregido desde ADR-279. Para eso, la bandeja "órdenes por facturar"
  (`OrdenPorFacturarRead`/`OrdenPorFacturar`) ahora también trae el nombre de la Marca
  (antes solo el id). Detalle completo en `docs/arquitectura.md` (ADR-280).

- **Rediseño del detalle de "Facturas de afiliado" + edición conectada (petición del
  usuario, sin ADR — solo frontend, ningún cambio de esquema/servicio).** El panel de
  detalle (`FacturasAfiliadoPage.tsx`) tenía un diseño más viejo/plano que el resto de
  las pantallas de F2; se llevó al mismo patrón que "Facturas al cliente"/"Facturas de
  agencia": tarjetas `mc-row` (Subtotal/IVA/Total), sección "Datos generales" (razón
  social, folio, fecha, archivo si existe) y "Asignación a órdenes estación" con el
  resumen Asignado/Sin asignar + la lista ya existente de asignaciones. El botón
  "Editar" (visible en el mockup aprobado, `docs/referencias/pantallas/Fase_2_-_Facturacion.html`)
  se conectó de verdad: el backend YA tenía `PUT /afiliados/{id}` sin usar desde el
  frontend (`FacturaAfiliadoService.update` — 409 si la factura ya está
  `autorizada`/`pagada`, mismo candado que respeta el botón, deshabilitado en esos
  casos). `FacturaAfiliadoForm` gana un modo `isEdit` (afiliado fijo, no reasignable
  por esta vía, igual que el backend). **Fuera de alcance, a propósito** (confirmado
  con el usuario): "+ Asignar OE" queda solo visual — crear asignaciones nuevas
  (`POST /afiliados/{id}/ordenes`, que también ya existe en el backend sin usar) es
  tarea aparte. Verificado: 7 pruebas nuevas (`FacturasAfiliadoPage.test.tsx`); `tsc`,
  `eslint` y la suite `vitest` del módulo `facturacion` en verde.

  > **Superado por ADR-087:** el afiliado fijo en edición y el combo de OI solo en el
  > alta fueron decisiones de ESTE momento — el usuario después pidió lo contrario
  > ("hacer todo como en la creación"). Ver ADR-087 más abajo.

- **Timeline de Facturas de afiliado + se quita "Marcar pagada" del detalle (petición
  del usuario, solo frontend).** Se agregó un timeline al detalle (mismo patrón que el
  de "Facturas al cliente"), con las fases REALES de `ESTATUS_PROVEEDOR` — recibida →
  en_revision → autorizada → pagada, ya en orden — sin inventar ni combinar estados
  (el usuario pidió inicialmente 3 fases agrupadas, pero se confirmó usar las 4 reales).
  Aparte, se quitó el botón "Marcar pagada" (transición `autorizada → pagada` por
  `POST /estatus`) del detalle — esa transición queda pendiente de resolverse por otro
  canal (p.ej. Requisiciones en F3), no por este botón operativo. Verificado: 3 pruebas
  nuevas del timeline (orden de las fases, "done"/"current" en `autorizada` y en
  `recibida`); suite completa del módulo en verde (43/43).

  > **Actualizado por ADR-282:** el timeline ya solo tiene 3 fases (`recibida →
  > autorizada → pagada`) — se quitó `en_revision` de `ESTATUS_PROVEEDOR`. Las pruebas
  > del timeline se reescribieron para 3 pasos, no 4.

- **Combo "Folio de la Orden Interna" en el alta de FacturaAfiliado + PDF/XML por
  separado (ADR-070, petición del usuario).** Corrección de terminología: el estado
  "2.3 Reales Conciliados" pedido no existe en el backend real (solo en un mockup
  obsoleto) — la OI en esa etapa queda `cerrada`, y se confirmó filtrar por ahí. Nuevo
  endpoint `GET /afiliados/ordenes-facturables?afiliado_id=` lista las OE `cerrada` del
  afiliado (en ese momento, sin excluir las ya asignadas a otra factura: la spec permite
  parcialidades — **decisión revertida después por ADR-217**, petición del usuario: el
  combo ya no ofrece una OE ya facturada en otra). Al elegir un folio en el combo
  (`SearchableSelect`, búsqueda por folio), se precargan
  Subtotal/IVA con `importe_emisora`/`iva_emisora` de esa OE — quedan editables — y al
  guardar, `FacturaAfiliadoCreate.orden_estacion_id` hace que el backend cree la
  `FacturaAfiliadoOrden` en la misma transacción (auto-asignación, confirmada con el
  usuario). Además, `FacturaAfiliado` gana `archivo_pdf_path`/`archivo_xml_path`
  (columnas nuevas) para subir la factura del afiliado en PDF y XML por separado,
  reutilizando el mecanismo de adjuntos ya usado por el CFDI de `FacturaCliente` — el
  combo y la auto-asignación solo aplican al alta, no a la edición. Verificado: 6
  pruebas nuevas de backend + 7 de frontend (`FacturaAfiliadoForm.test.tsx`); suites
  completas (pytest + ruff; tsc + eslint + vitest) en verde.

- **El combo del alta de FacturaAfiliado pasa a multi-selección; Asignado/Sin Asignar en
  vivo (ADR-083, petición del usuario).** El combo "Folio de la Orden Interna" ya
  permite agregar VARIAS OI (una por una, con búsqueda; cada una se puede quitar de la
  lista); `FacturaAfiliadoCreate.ordenes_estacion_ids: UUID[]` reemplaza al campo
  singular — el backend asigna la factura a cada una en la misma transacción, cada una
  con SU PROPIO `importe_emisora` como `monto_asignado` (no una repartición del
  Subtotal). Se retiró la auto-precarga de Subtotal/IVA desde la OE elegida (con varias
  seleccionadas no hay un solo monto que copiar): ahora se capturan libremente, y la
  nueva sección "Asignación a órdenes estación" del formulario de alta muestra en vivo
  **Asignado** (suma de `importe_emisora` de las OI agregadas) y **Sin Asignar**
  (Subtotal capturado − Asignado, a 2 decimales con `fmtMoneda`) — mismo patrón visual
  que ya tenía el detalle de solo lectura. Cambiar de afiliado con OI ya elegidas las
  limpia (antes solo se filtraban las opciones del combo; la selección previa quedaba
  colgada). Verificado: pruebas de backend nuevas/actualizadas (alta con varias OI,
  rechazo de la misma OE repetida en el mismo alta) + `FacturaAfiliadoForm.test.tsx`
  reescrito (10 pruebas); suites completas (pytest + ruff; tsc + eslint + vitest) en
  verde (53/53 en frontend).

- **Columnas faltantes en la lista de Facturas de afiliado (ADR-084, petición del
  usuario comparando contra el mockup).** La tabla solo mostraba Folio emisora /
  Afiliado / Total / Estatus; ahora agrega Fecha, Subtotal y **OE Asig.** (cuántas
  OrdenEstacion tiene asignadas). Este último es un campo NUEVO —
  `FacturaAfiliadoRead.ordenes_asignadas: int` —, resuelto en el servicio con una sola
  consulta `GROUP BY` por página (nunca N+1, mismo patrón que `_nombres_emisoras` en
  `factura_cliente.py`); se recalcula también en el alta, la edición y las
  transiciones/autorización, para que nunca se muestre en 0 por accidente antes del
  siguiente GET. De paso, se confirmó que todos los montos de la pantalla ya usaban
  `fmtMoneda` (2 decimales) — el único ajuste fue quitar `{ truncar: true }` del Total de
  la lista, que no aportaba nada (`truncar` cambia el redondeo, no la cantidad de
  decimales). Verificado: 2 pruebas nuevas de backend (conteo correcto en alta/detalle/
  lista, y en 0 sin asignaciones) + 1 prueba nueva de frontend para las columnas;
  suites completas (pytest + ruff; tsc + eslint + vitest) en verde.

- **El detalle de "Asignación a órdenes estación" mostraba el UUID crudo de la OE
  (ADR-085, petición del usuario comparando contra el alta).** Cada asignación se veía
  como `3f6e53ba…` en vez de folio + estación, a diferencia del formulario de alta
  (ADR-083), que sí muestra `OE-2026-0041A` / `XHLE-TV` porque esos datos vienen del
  combo. `FacturaAfiliadoOrdenRead` gana `folio_orden_estacion`/`nombre_estacion`,
  resueltos en el servicio con un `JOIN` en lote (mismo patrón que `ordenes_asignadas`,
  ADR-084) — nunca N+1. El renglón de cada asignación en el detalle ahora se ve igual
  que en el alta. Verificado: se extendió una prueba de backend existente para
  comprobar folio/estación reales + 1 prueba nueva de frontend; suites completas
  (pytest + ruff; tsc + eslint + vitest) en verde.

- **La lista de Facturas de afiliado no tenía un orden estable (ADR-086, petición del
  usuario).** Al no pasarle `default_order_by`, `BaseRepository.list()` caía al orden de
  la PK (`factura_afiliado_id`, un UUID) — se veía prácticamente aleatorio. Ahora ordena
  por `created_at DESC` (el momento REAL del alta, no `fecha_factura_afiliado` — una
  factura nueva sube hasta arriba aunque su fecha de campaña sea antigua), con el id
  como segundo criterio para que la paginación no quede indeterminada si dos altas caen
  en el mismo instante. Verificado: 1 prueba nueva (dos altas con fechas de factura
  invertidas a propósito, para confirmar que ordena por `created_at` y no por la fecha
  capturada); suite completa (pytest + ruff) en verde. Sin cambios de frontend.

- **La edición de FacturaAfiliado ya hace todo lo que hace el alta (ADR-087, petición
  del usuario).** Antes el afiliado quedaba fijo y el combo de OI solo aplicaba al alta
  (decisión de ADR-070/083); ahora `FacturaAfiliadoUpdate` acepta `afiliado_id` (se
  re-deriva `razon_social_afiliada` del nuevo) y `ordenes_estacion_ids`, que
  **reconcilia** las asignaciones: agrega lo nuevo, quita lo que ya no está (primer
  DELETE real de `FacturaAfiliadoOrden`), deja intacto lo que sigue sin recalcular su
  monto. El mismo formulario se usa para alta y edición — la sección "Asignación a
  órdenes estación" ahora se precarga con lo ya asignado
  (`asignacionesIniciales`) y se puede editar igual que en el alta. De paso se corrigió
  un bug latente que esto expuso: el combo Afiliado no reflejaba el valor inicial en el
  DOM cuando el catálogo (`useAfiliados`, async) tardaba en cargar — inofensivo antes
  porque el select estaba deshabilitado y su valor nunca se mandaba; ahora sí se manda,
  así que se agregó `value` controlado para que siempre muestre el afiliado correcto.
  Verificado: 5 pruebas nuevas de backend (el endpoint `PUT` no tenía ninguna antes) +
  3 de `FacturaAfiliadoForm.test.tsx` + 2 reescritas en `FacturasAfiliadoPage.test.tsx`;
  suites completas (pytest + ruff; tsc + eslint + vitest) en verde.

- **Fix inmediato a lo anterior: las OI ya asignadas no cargaban al editar (ADR-088,
  reporte del usuario).** El `useEffect` que limpia la selección al cambiar de afiliado
  usaba un `useRef` de "¿ya corrió una vez?" para no dispararse en el montaje — pero
  `<StrictMode>` (activo en `main.tsx`) monta cada componente dos veces a propósito en
  desarrollo, y la SEGUNDA pasada sí encontraba el `useRef` ya "usado", así que borraba
  la precarga sin que el usuario tocara nada. Se cambió a comparar contra el afiliado
  con el que se montó el formulario (capturado una sola vez), no contra "cuántas veces
  corrió el efecto" — así da igual cuántas veces se dispare con el mismo valor.
  Verificado: el test de precarga ahora envuelve el render en `<StrictMode>` a
  propósito (antes no lo hacía y por eso no atrapó el bug); se confirmó manualmente que
  fallaba con el código viejo. Suite `vitest` del módulo en verde.

- **Facturas de agencia se lleva a la misma paridad que Facturas de afiliado (ADR-079,
  petición del usuario).** Capturar la agencia, elegir la orden **de esa agencia**
  (combo simple — la relación sigue 1:N, no N:M como Afiliado), traer el % de comisión
  de la agencia con eso calcular el monto en vivo, columnas homologadas
  (Folio/Agencia/Orden relacionada/Fecha/Subtotal/Total/Estatus) con 2 decimales sin
  redondear, orden por más reciente (`created_at`), y timeline con las 4 fases (el mapa
  de estatus en sí ya estaba completo, compartido con Afiliado — faltaba la
  visualización). `FacturaAgenciaRead` se enriquece con agencia/orden denormalizados;
  `FacturaAgenciaUpdate` (nueva) permite reasignar agencia/orden al editar — antes esta
  entidad no tenía NINGUNA edición conectada en el frontend. Fuera de alcance a
  propósito EN ESE MOMENTO: no se agregó subida de PDF/XML (el usuario no lo había
  pedido todavía — ver ADR-080, inmediatamente después). Verificado:
  7 pruebas nuevas de backend + 2 archivos de prueba nuevos de frontend (15 pruebas,
  una con `<StrictMode>` para blindar contra la regresión de ADR-088); suites completas
  (pytest + ruff; tsc + eslint + vitest) en verde (72/72 en frontend).

- **Fix inmediato a lo anterior: PDF/XML de FacturaAgencia (ADR-080, petición del
  usuario).** Réplica exacta del mecanismo de ADR-070: `FacturaAgencia` gana
  `archivo_pdf_path`/`archivo_xml_path` (migración `ef082485b930`, nullable, sin
  `server_default`); el enum de adjuntos gana `factura_agencia_pdf`/`factura_agencia_xml`
  con sus propios prefijos de almacenamiento — no hizo falta tocar
  `app/shared/adjuntos_router.py`, la lista de tipos permitidos para subir/descargar es
  el propio dict de prefijos del módulo. `FacturaAgenciaForm`/`FacturasAgenciaPage`
  importan los mismos componentes (`AdjuntoFacturaInput`/`ArchivoDescargable`) que ya
  usa Afiliado, con el mismo patrón de props y de sección "Archivo" en el detalle.
  Verificado: round-trip de la migración contra la RDS real; 2 pruebas nuevas de
  backend (captura/edición de las rutas, prefijo correcto por tipo en el endpoint
  compartido de adjuntos) + 2 de frontend (sube PDF con el tipo correcto, se muestra en
  el detalle); suites completas (pytest + ruff; tsc + eslint + vitest) en verde
  (74/74 en frontend).

- **Se quita "Marcar pagada" del detalle de FacturaAgencia (ADR-081, reporte del
  usuario).** Al construir la pantalla en ADR-079 se replicó por descuido la versión
  vieja del detalle de Afiliado (con el botón), en vez de la ya corregida hace varias
  entradas atrás en este mismo changelog — esa transición queda pendiente de otro canal
  (Requisiciones en F3), no de un botón aquí. Solo cambio de frontend; el endpoint
  `POST /agencias/{id}/estatus` con destino `pagada` sigue existiendo. Verificado: 1
  prueba nueva; suite `vitest` del módulo en verde (75/75).

- **`FacturaVendedor`: entidad nueva, paridad exacta de FacturaAgencia pero para la
  comisión del vendedor principal (ADR-082, petición del usuario).** El usuario pidió
  una sección "Vendedor" debajo de "Agencias" en el menú, idéntica en funcionalidad a
  Facturas de Agencia pero para la comisión del vendedor de la orden — señalando que
  `OrdenCliente` ya captura `vendedor_principal_id`/`vendedor_secundario_id` con su
  propio % cada uno, y que el catálogo `Vendedor` ya tiene
  `porcentaje_comision_default`, igual que `Agencia`. A diferencia de los cambios
  anteriores de este bloque, esta ES una entidad nueva (fuera de las 33 de la spec BD
  v2): antes de escribir código se confirmaron dos decisiones con el usuario —
  **solo vendedor principal** (el secundario no factura comisión por este canal) y
  **1:N con OrdenCliente** (igual que Agencia, parcialidades permitidas). Mirror línea
  por línea de `FacturaAgencia` en todo lo demás: mismo `EstatusFacturaProveedor`/
  `TRANSICIONES_PROVEEDOR`, mismo candado de `autorizar()` (Dirección/Admin), combo
  "Orden relacionada" filtrado por `vendedor_principal_id`, % sugerido desde el
  catálogo (no desde la snapshot congelada de F1), denormalización de vendedor/orden en
  lote, PDF/XML por separado desde el día uno (sin campos legado
  `archivo_nombre`/`archivo_path` — al ser nueva no hay nada que arrastrar), y sin botón
  "Marcar pagada" desde el inicio (ADR-081 ya incorporado de entrada). Entrada "De
  vendedores" en el registry, dentro de "Facturas recibidas", después de "De agencias".
  Verificado: 11 pruebas nuevas de backend (cálculo de comisión, sugerencia desde
  catálogo, denormalización, combo filtrado solo por principal, edición reasignando
  vendedor/orden, validaciones 400/409, orden de lista, PDF/XML) + suite completa
  (pytest + ruff) en verde; 2 archivos de prueba nuevos de frontend (18 pruebas, con
  `<StrictMode>` para blindar el efecto de reset-on-change contra la regresión de
  ADR-088); suites completas (tsc + eslint + vitest) en verde (93/93 en el módulo
  `facturacion`).

- **Todo campo de dinero en pantalla trunca a 2 decimales, nunca redondea (ADR-090,
  auditoría de TODO el sistema, no solo F2).** `fmtMoneda` ya tenía un `truncar`
  opcional desde ADR-084, pero nadie lo usaba: ~10 sitios de este módulo (KPIs no hay,
  pero sí los previews en vivo de `FacturaClienteForm`/`FacturaAfiliadoForm`/
  `FacturaAgenciaForm`/`FacturaVendedorForm`) hacían `valor.toFixed(2)` — que SÍ
  redondea — antes de pasarle el string a `fmtMoneda`, dejando el truncado interno sin
  nada que hacer. Se quita el parámetro opcional (el truncado ya es el único
  comportamiento) y se corrigen los previews para pasar el valor crudo. Alcance
  confirmado con el usuario: solo presentación, ningún cálculo de IVA/comisión/total
  cambia. Detalle completo en `docs/arquitectura.md` (ADR-090).

## Notas de Crédito (ADR-293/ADR-298, petición del usuario, con captura)

`FacturaCliente` con `tipo_comprobante == "E"` — reutiliza la entidad existente, no se
creó ninguna tabla nueva (ni para la NC en sí, ni para su efecto en Cobranza). Detalle
técnico completo en `docs/arquitectura.md` (ADR-293, ADR-298); resumen operativo:

- **Alta:** botón "+ Nota de crédito" en el detalle de una factura YA TIMBRADA (no
  marcada "Facturado en sistema externo"). Sin órdenes propias — receptor, empresa
  emisora y anunciante/agencia se heredan de la factura de ORIGEN
  (`facturas_relacionadas_ids[0]`, exactamente 1). Motivo de una lista fija
  (`MotivoNotaCredito`: devolución total/parcial, descuento, bonificación — **no**
  incluye "error en el monto facturado", pedido explícitamente fuera por el usuario al
  revisar ADR-298). Método de pago siempre `PUE` (fijo, se muestra informativo en el
  formulario para que no se confunda con editable). Folio propio:
  `NC-AAAA-MM-folio`, capturado a mano (sin consecutivo automático).
- **Forma de pago, Monto e IVA editables (ADR-298):** `forma_pago_clave` se precarga en
  el formulario con la de la factura de origen pero es **seleccionable** — ya NO se
  fuerza del lado del servicio (antes de ADR-298 se ignoraba lo que mandara el payload).
  "Monto (sin IVA)" e "IVA" se precargan con `subtotal_factura`/`iva_factura` de la
  factura de origen y son **editables** (petición explícita del usuario: "dejar el
  campo editable", para acreditaciones parciales/proporcionales donde el IVA no es
  exactamente 16% del monto). Ambos se capturan en POSITIVO; el servicio los niega antes
  de persistir (`subtotal_factura`/`iva_factura`/`total_factura` quedan negativos — "para
  efecto de reportes"). Si no se manda `iva_nota_credito`, se calcula igual que antes
  (16% exacto del monto). El CHECK `ck_factura_cliente_iva_calculado` solo exige el 16%
  exacto para `tipo_comprobante != 'E'` — una Nota de Crédito queda exenta.
- **Timbrado:** sigue siendo 100% MANUAL (mismo `RegistrarTimbradoForm` de cualquier
  factura) — timbrar NUNCA lo hace el sistema (ADR-002), solo cambia quién prepara el
  archivo plano (ver el punto siguiente).
- **Archivo plano (ADR-298):** YA se genera para una Nota de Crédito (antes rechazaba con
  409, "fuera de alcance"). "Documentos Relacionados" lleva el folio fiscal de la factura
  de origen con el `TipoRelacion` REAL capturado (`tipo_relacion_sat`, 01/03) en vez del
  `04` fijo que usa ADR-062 para facturas relacionadas normales — si no se capturó, se
  reporta como campo faltante (nunca se inventa). `IdDoc.Tipo` se queda en `"33"`, igual
  que una factura de Ingreso — **sin confirmar contra un ejemplo real de Egreso/Nota de
  Crédito del PAC** (ADR-048 solo reconstruyó el layout de Ingreso); se reporta siempre
  como supuesto en `X-Campos-Faltantes`, a petición explícita del usuario
  ("procesa con 33 pero repórtalo"). Cualquier OTRO `tipo_comprobante` (p.ej. "P") sigue
  rechazándose con 409.
- **Efecto en Cobranza:** al timbrarse, se aplica como un `PagoCliente` SINTÉTICO sobre
  la `CobranzaFactura` de la factura de origen (columna `factura_egreso_id`, nunca crea
  su propia `CobranzaFactura`) — reutiliza completa la máquina de `recalcular_tras_pago`
  (la factura de origen queda `cobro_parcial` o `cobrada`, cascada a F1 incluida, según
  cubra o no el 100%). Siempre cuenta como la **parcialidad #1** (`numero_pago` fijo, no
  calculado). Aparece sola, con trazabilidad completa, en "Pagos recibidos".
- **Cancelación:** reutiliza COMPLETO ADR-292 — ya no bloquea si alguna comisión de
  agencia/vendedor/afiliado ya se comprometió con base en el cobro que la NC completó
  (la cancela/revierte en cascada si estaba `autorizada`; si ya estaba `pagada`, no la
  toca), y revierte la cascada de cobro que la NC produjo igual.
- **Catálogos nuevos:** `UsoCFDI,G02` (devoluciones/descuentos/bonificaciones) y el
  grupo `TipoRelacion` (`01`/`03`) — se capturan (`tipo_relacion_sat`) y, desde ADR-298,
  SÍ viajan al archivo plano (solo el `TipoRelacion` de "Documentos Relacionados"; el
  resto del layout sigue sin leer `tipo_comprobante`/`tipo_relacion_sat`).
- **Número de pedido (ADR-302):** se precarga con el de la factura de origen —
  editable, igual que forma de pago. Detalle en `docs/arquitectura.md` (ADR-302).

## Homologación Agencia/Vendedor/Afiliado: recepción de factura de proveedor (ADR-300)

Detalle técnico completo en `docs/arquitectura.md` (ADR-300); resumen operativo — las 3
pantallas (`FacturaAgenciaForm`/`FacturaVendedorForm`/`FacturaAfiliadoForm`) comparten
ahora el mismo texto y el mismo tablero de totales:

- Botón de lista: **"+ Recibir factura"** (antes "+ Nueva factura").
- Campo de folio: **"Folio de la factura"** en los 3 (antes "Folio externo" en
  Agencia/Vendedor, "Folio de la emisora" en Afiliado).
- Autocarga del XML: Subtotal/IVA (ya existía) + **folio y fecha** (nuevo).
- Sección "Asignación a órdenes...": el combo dice "Folio de la Orden de Transmisión
  (OT)" en Afiliado o "Folio de la Orden de Servicio (OS)" en Agencia/Vendedor (se
  quitó el tag visual "Derivado"), y un tablero nuevo de 4 tarjetas (Subtotal/IVA/Total
  asignados + Diferencia contra el Total de la factura) reemplaza lo que antes solo
  existía en Afiliado (2 tarjetas, solo de Subtotal). En Afiliado el IVA asignado se
  **prorratea** (no hay IVA propio por OE): `iva_capturado × (subtotal_asignado /
  subtotal_capturado)`.
- Al guardar: si el Total capturado no cuadra con el Total asignado, un diálogo de
  confirmación avisa la diferencia antes de guardar ("Guardar de todos modos" /
  "Seguir editando") — validación de frontend, el backend nunca lo exigió.

## Campos del `Detalle` fijos "en duro" en el layout V40 — de dónde salen y por qué

Al revisar el `Detalle` del archivo plano campo por campo (petición del usuario), quedaron
4 constantes verdaderas del negocio, ninguna es un hueco pendiente de llenar:

| Campo | Constante / fuente | Archivo:línea | Por qué está fijo |
|---|---|---|---|
| `Impuesto2` | `_IMPUESTO_IVA = "002"` | `adapter_pac_v40.py:212` (usado en 379 y 455) | Código SAT `c_Impuesto` = IVA. El sistema **solo** calcula IVA — no hay IEPS ni otro impuesto en el modelo (`FacturaCliente` no tiene otro campo de impuesto). |
| `TipoFact2` | `_TIPO_FACTOR_TASA = "Tasa"` | `adapter_pac_v40.py:213` (usado en 380 y 458) | Código SAT `c_TipoFactor`. El IVA aquí siempre se expresa como **tasa** (16%), nunca como "Cuota" ni "Exento" — no existe ningún estado "factura exenta" en el modelo. |
| `TasaOCuot2` | `datos.tasa_iva` — **no** es constante | `port.py:75` ← `IVA_RATE` (`factura_cliente.py:78`) ← `settings.iva_rate` (`core/config.py:58`, `0.16`) | Sí sale de un dato real, centralizado en configuración (no repetido en código) — si el SAT cambia la tasa, se actualiza en un solo lugar y se propaga a toda factura nueva. |
| `ObjetoImp` | `_OBJETO_IMPUESTO_SI = "02"` | `adapter_pac_v40.py:214` (usado en 384) | Código SAT `c_ObjetoImp` = "Sí objeto de impuesto". El sistema **siempre** calcula IVA sobre cada factura — no existe el caso "no objeto de impuesto". |

**Si el negocio alguna vez agrega un escenario distinto** (otro impuesto, una factura
exenta de IVA), estos 3 primeros dejarían de ser constantes seguras y habría que
capturarlos por factura — pero eso no existe hoy como estado posible en `OrdenCliente`
ni `FacturaCliente`, así que anticiparlo sin que el negocio lo pida sería inventar un
campo sin uso real.

## Timbrado real vía EGRID (ADR-302, petición del usuario 2026-12-05)

El botón **"Timbrar"** (`estado === "preparada"`) reemplaza, de cara al usuario, tanto
"Archivo plano" como "Marcar enviada a timbrado": en vez de descargar el archivo V40
para subirlo a mano al PAC, el sistema llama directo a las APIs de **EGRID**
(`POST /clientes/{id}/timbrar-egrid`). Sigue sin timbrar (CLAUDE.md §6): EGRID
firma el CFDI, el sistema solo prepara el JSON y recibe la respuesta.

- **Check "Facturado en sistema externo" por factura, controla EGRID/manual
  (2026-12-13, petición del usuario; reusa el campo ya existente desde 2026-12-15)** —
  el flujo manual original vuelve a estar disponible AL LADO del automático, elegible
  por factura con `FacturaCliente.facturado_en_sistema_externo` (default `False`,
  editable solo en `preparada` vía `PUT /clientes/{id}`). Apagado (default): botón
  "Timbrar" → EGRID. Prendido: vuelven "Archivo plano" + "Marcar enviada a timbrado →",
  igual que antes de ADR-302 — el folio fiscal se captura a mano con "Registrar
  respuesta del timbrado" (que ya NO captura este check — se decide antes, en
  `preparada`). El scheduler (`consultar_estatus_timbrado.py`) filtra por este campo,
  para no intentar confirmar en EGRID una factura que nunca se le mandó. Detalle y
  razones de diseño (por qué se reusa este campo en vez del `timbrado_via_egrid`
  original, semántica invertida) en ADR-302, sección "Corrección posterior
  (2026-12-15)".
- **Factura/NC solamente** — Complemento de Pago sigue con su "Archivo Plano
  (ejemplo)" de ADR-301; la documentación de EGRID no trae el JSON de un CFDI "Pago".
- **Cancelar una factura ya timbrada ya NO es instantáneo.** Pasa por
  `EstadoFacturacion.PENDIENTE_CANCELADO_PAC` hasta que el scheduler (ver
  `docs/modulos/jobs.md`) confirme con EGRID que el SAT la canceló — o la regrese a
  `timbrada`/`entregada` si el receptor rechaza la solicitud. Cancelar desde
  `preparada`/`enviada_a_timbrado` (nunca se timbró) sigue siendo instantáneo.
- **Adaptador mock por default** (`EGRID_MODO=mock`, `.env.example`): no hay token
  real de EGRID todavía. El real (`app/integrations/egrid/adapter_real.py`) ya está
  completo, listo para activarse con una sola variable de entorno.
- **EGRID caído no truena la app (petición del usuario, 2026-12-16)**: cualquier
  excepción de transporte de `httpx` (no solo timeout/sin conexión) y una respuesta
  2xx con cuerpo no-JSON se traducen a `ok=False` con un motivo claro — nunca se
  escapan. `timbrar_via_egrid()` deja la factura/NC en `preparada` con
  `ultimo_error_timbrado` y un 409 limpio; el flujo manual sigue disponible de
  inmediato. Detalle en ADR-302, sección "Corrección posterior 2026-12-16".
- **Fecha real de timbrado**: ningún endpoint de EGRID la regresa — el job usa la
  fecha de su propia corrida.
- **Descarga automática de XML/PDF (2026-12-09, petición del usuario, provisional)**:
  el job ahora SÍ descarga y guarda el XML/PDF (`obtener_documento()`,
  `ApiGetDataVM/api/GetInfo`) justo antes de timbrar, con el mismo mecanismo de
  almacenamiento que la carga manual. **Duda de alcance sin resolver con EGRID**: ese
  endpoint está documentado por rango de fechas y con campos de "proveedor" — pinta
  para el módulo de Facturas de proveedor, no para el CFDI propio; se usa adaptado
  (por `uuid`) mientras se confirma. Detalle en ADR-302, sección "Corrección posterior
  (2026-12-09)".
- Detalle completo del diseño: ver ADR-302 en `docs/arquitectura.md`.

## Pendientes / dudas

- ~~Formato real del archivo plano del PAC~~ **RESUELTO** en la Tanda 5 (ADR-048): el
  layout V40 está implementado y verificado contra el ejemplo de producción. Lo que sigue
  abierto es OTRA cosa, ver los dos puntos siguientes.
- **Codificación del archivo plano.** Se asume CP1252 (`TIMBRADO_ENCODING`), pero el
  ejemplo llegó con sus acentos ya corruptos, así que no se pudo deducir del archivo.
  **Confirmar con el PAC antes de producción.**
- **`ClaveProdServ`/`ClaveUnidad`/`ObjetoImp` siguen siendo un solo valor por factura,
  no por orden/estación (ADR-279).** Desde que `Detalle` tiene un renglón por Orden de
  Estación, cabría que estos 3 campos variaran por renglón (una estación con un
  producto/servicio distinto al resto) — hoy se repite el MISMO valor capturado una
  vez por factura en cada renglón, porque ese dato no existe a nivel orden/estación en
  el modelo. Si el PAC llega a exigir que varíen por renglón, requeriría captura nueva.
- **`TipoComprobante` (ADR-223): se captura por factura pero NO está conectado al
  archivo plano.** `IdDoc.Tipo` del layout trae hoy un código fijo
  (`_TIPO_DOCUMENTO = "33"`, observado en el ejemplo real) que corresponde a "factura
  de ingreso" — el catálogo `TipoComprobante` ya tiene ese mismo "33" seedeado como
  "legado del timbrador externo", confirmando que es ESE el slot, pero no hay
  confirmado qué código usaría el PAC para Egreso/Pago (solo Ingreso="33" está
  verificado). **Antes de conectar el combo al layout, confirmar con el PAC/timbrador
  los códigos legacy de Egreso y Pago** — mapear a ciegas podría generar un archivo
  fiscal mal armado para esos casos.
- **Interceptor de `apiClient.ts` no parsea errores en descargas `blob`.** Cualquier
  endpoint con `responseType: "blob"` (archivo plano de F2; adjuntos, PDFs y contratos
  de F1/F0) pierde el mensaje de dominio del backend en un error y muestra el genérico
  de axios. Se evitó puntualmente en «Archivo plano» ocultando el botón en `cancelada`
  en vez de arreglarlo; sigue pendiente arreglar el interceptor una sola vez para las
  demás pantallas.
- **(Resuelto, ADR-061)** Campos fiscales que el modelo no capturaba y el PAC exigía:
  régimen fiscal (ya se resolvía solo con UNA constante activa), serie (ya NO es
  catálogo — se deriva del propio `numero_factura`, ADR-061), `ClaveProdServ`/
  `ClaveUnidad`/`UsoCFDI`/forma de pago SAT (sembrados con valores reales de
  producción, un único activo por grupo). Verificado en vivo: 0 campos faltantes.
  **Régimen fiscal, UsoCFDI y FormaPago dejaron de depender de esto** (ver ADR-065/065
  bis arriba). **(Resuelto, ADR-223)** `ClaveProdServ`/`ClaveUnidad` también dejaron de
  depender de tener una única constante activa: sí llegaron a variar en este ambiente
  (4 y 3 activas respectivamente) y se les dio el mismo tratamiento de columna real que
  `FormaPago` — se capturan por factura en "Configuración contable".
  **(Resuelto, ADR-060)** Los domicilios DESGLOSADOS de emisor/receptor y
  `AGREGADOS.LugarExpedicion` (código postal de expedición) ya salen del domicilio
  estructurado por CP de Anunciante/EmpresaFacturadora (ADR-059) — el receptor solo si
  esta factura es de facturación DIRECTA (sin agencia), porque `Agencia` todavía no
  captura domicilio así. La pantalla sigue listando lo que falte al descargar.
- **Catálogo `LayoutFactura` real**, si el negocio termina necesitando más de una
  plantilla (hoy `layout_factura` es texto libre).
- **Deriva de índices en tablas de F0** (ver hallazgo colateral arriba): decidir si se
  corrige con una migración dedicada o si se alinean los modelos a lo que ya existe en
  RDS. `alembic check` sigue reportando esas 3 operaciones (y solo esas).
- ~~¿Cancelar una factura timbrada debe revertir la `OrdenCliente`?~~ **RESUELTO** en la
  Tanda 4 (ADR-047): sí revierte, y el 1:1 pasó a índice único filtrado para permitir
  refacturar. La excepción histórica era una orden ya `cobrada` (400, requeriría nota de
  crédito) — **superada en ADR-292 (F3):** ahora cancela en cascada los cobros (F3) y la
  orden se revierte igual; la nota de crédito real sigue fuera de alcance.
- **¿Quién dispara `FacturaCliente → cobrada`?** La transición existe en la máquina pero
  en F2 nadie la invoca; es de F3 (Cobranza), igual que `OrdenCliente → cobrada`.
