# Plan de pruebas manuales — F1 Órdenes → F2 Facturación → F3 Cobranza

> Documento vivo de QA (2026-12-27), construido sobre el estado real del sistema en la
> rama `Feature/TarifaClientePorEstacion` (incluye ADR-280 a ADR-311: Tarifa de Cliente
> por Estación, reapertura de Capturar Reales, y el trabajo de timbrado vía EGRID
> fusionado desde `feature/Timbrado`). Reemplaza para este ciclo a
> `frontend/src/modules/ordenes/PRUEBAS-MANUALES.md` (ese archivo quedó con vocabulario y
> datos de la demo F1 anteriores a la integración con el backend real — no se borra, pero
> no es la referencia vigente).
>
> Arranca en `http://localhost:5173`. Usuario de prueba: `admin · dev.admin`.
>
> **Formato de cada caso:** título, pantalla, pasos, resultado esperado, y una casilla
> para marcar mientras se prueba. 🧪 = requiere tener Postman corriendo (Mock Server) —
> se avisa explícitamente antes de cada uno.

---

## Datos ya disponibles en la base de desarrollo (para no capturar catálogos desde cero)

| Catálogo | Ejemplos ya cargados |
|---|---|
| Anunciantes | Refrescos del Norte, Grupo Femsa, Stellantis México, Renault, OMG Diversified Services Group, entre otros (9 en total) |
| Agencias | Mindshare México, OMG México y otras (5) |
| Vendedores | 3 cargados |
| Estaciones | 7 (con sus Afiliados y Plazas) |
| Empresas facturadoras | 4 (p.ej. "Radio Oro México") |
| Tarifas de plaza | 19 |

Órdenes de Servicio (OC) ya en `orden_cerrada`, **sin factura todavía** — listas para el
Track B de abajo sin tener que construir una OC completa desde cero:

- `OS-2026-11-QA05` (`PO-CLIENTE: NUM-QA05`), Refrescos del Norte, total $2,088.00

Factura ya en `preparada` (generada de `OS-2026-11-QA06`, mismo anunciante) — lista para
el Track C (EGRID) sin tener que generarla:

- Factura **`FSOIR-16`**, Refrescos del Norte, total $2,088.00, `facturado_en_sistema_externo = No` (automático)

---

## Track A — F1 Órdenes: ciclo completo desde cero

Valida lo construido esta sesión: tarifa de venta/costo por estación, reabrir Capturar
Reales, PDFs, cierre con documentos adicionales.

### A1 · Crear una Orden de Servicio (OC) nueva
**Pantalla:** Órdenes de Servicio → "+ Nueva orden"
**Pasos:**
1. Elige Empresa facturadora, Vendedor principal, Anunciante (p.ej. "Grupo Femsa").
2. Elige Producto (catálogo), fechas de campaña (p.ej. hoy + 5 días de rango).
3. Guardar.
**Resultado esperado:** la OC nace en estado raíz "1" con folio `OS-AAAA-MM-NNN`; el
formulario YA NO pide tarifa ni total de spots (eso vive ahora en cada Orden de
Transmisión) — confirma que esa sección no aparece.
**☐ Probado**

### A2 · Derivar una Orden de Transmisión (OE/OT) con tarifa de venta y de costo distintas
**Pantalla:** Detalle de la OC → "+ Asignar estaciones"
**Pasos:**
1. Elige una estación (p.ej. XHRC-FM).
2. Captura **Tarifa venta (cliente)** distinta de **Tarifa costo (emisora)** —
   confirma que el panel de "Utilidad" calcula la diferencia.
3. Sube al menos 1 "Material a Transmitir".
4. Genera el periodo de transmisión (calendario, 3-4 días, unos cuantos spots por día).
5. Guardar.
**Resultado esperado:** la OT nace en "2.1 Asignada al afiliado"; el panel de detalle de
la OC muestra la tabla "Desglose económico por emisora" con columnas EMISORA (solo
siglas) / SPOTS / BONIF. / FAC. / PRECIO / TOTAL S/IVA / TOTAL C/IVA.
**☐ Probado**

### A3 · Capturar Reales (primera vez) — genera incidencia automática
**Pantalla:** Detalle de la OT → "→ Capturar reales (2.3)"
**Pasos:**
1. En un día, cambia los spots verificados a un valor distinto del programado.
2. Revisa el panel "Al avanzar a 2.3 se generarán".
3. Clic en **"Guardar"** (ya no dice "Avanzar a 2.3 →").
**Resultado esperado:** la OT pasa a "2.3 Reales conciliados"; aparece una Incidencia
(bonificación o descuento) en la pantalla "Incidencias".

**Nota (2026-12-27):** desde ADR-127 (1 fila por spot) ya NO existe un campo "spots
verificados" editable — el botón "Editar" de cada fila solo cambia fecha/horario/
material, nunca genera diff de spots por sí solo. La única vía que sí produce una
incidencia hoy es "Carga de Órdenes Reales Desde Layout" (archivo con días/spots
distintos a lo programado). **Pospuesta a propósito** (petición del usuario) — se
prueba junto con el Track del layout, no aquí.
**☐ Probado (pospuesta — ver nota)**

### A4 · Reabrir Capturar Reales y editar fecha/horario/material (ADR-307/308/310)
**Pantalla:** Detalle de la OT (ya en 2.3) → botón **"✎ Editar Reales"**
**Pasos:**
1. Edita un día: cambia la fecha a otra libre, el horario (captura segundos,
   p.ej. `13:23:04`), y la "Versión del material" si hay más de uno.
2. Guardar.
3. Vuelve a abrir "✎ Editar Reales" sobre ese mismo día.
**Resultado esperado:** los segundos capturados NO se pierden (siguen en `:04`, no
`:00`); el "Historial de cambios" del panel de la OT registra fecha/horario/material.
**☑ Probado (2026-12-27)** — sobre `OT-2026-12-4C`: 2 filas movidas a `29-dic-26`
(`10:03:32` y `22:06:01`, una con material distinto) marcadas "cambio de fecha"/"fuera
de horario"/"dif. material"; al reabrir "Editar Reales" los segundos se conservan
exactos (no se redondean a `:00`).

### A5 · Cerrar la Orden de Servicio
**Precondición:** TODAS las OT de la OC en "2.3 Reales conciliados" (repite A2-A3 para
cualquier otra OT que hayas creado, o usa una OC con una sola OT).
**Pantalla:** Detalle de la OC → "Cerrar orden →"
**Pasos:**
1. Captura notas a facturación.
2. Adjunta al menos un "Documento adicional".
3. Confirmar cierre.
**Resultado esperado:** la OC pasa a **`orden_cerrada`** — a partir de aquí ya aparece
en "Listas para facturar" (F2).
**☑ Probado (2026-12-27)** — `OS-2026-12-4`: notas a facturación + "Por conducto de la
Agencia" + documento adicional (`dashboard_comercial.xlsx`) capturados; panel derecho
muestra Vendido 27 / Transmitido (real) 27, ajuste por incidencias $0.00 (consistente
con A3 pospuesta: sin incidencias capturadas todavía) y montos de comisión calculados;
"Cerrar orden → Estado 3" confirmado.

---

## Track B — F2 Facturación: timbrado MANUAL (archivo plano)

Usa `OS-2026-11-QA05` (ya en `orden_cerrada`, sin factura) o la OC que acabas de cerrar
en A5.

### B1 · Generar la factura desde la orden cerrada
**Pantalla:** "Listas para facturar" → selecciona la orden → "+ Generar factura desde
orden cerrada"
**Pasos:** revisa Receptor/Concepto/Montos (deben heredarse de la orden), confirma uso
CFDI y forma/método de pago, Guardar.
**Resultado esperado:** factura nueva en estado **`preparada`**.
**☑ Probado (2026-12-27)** — `FSOIR-3` generada desde `OS-2026-12-4` (Volkswagen de
México, PO-CLIENTE-13): Subtotal $35,400.00 + IVA $5,664.00 = Total $41,064.00,
Receptor/Órdenes relacionadas heredados correctamente.

### B2 · Forzar el flujo manual
**Pantalla:** Detalle de la factura
**Pasos:** marca el checkbox **"Facturado en sistema externo"**.
**Resultado esperado:** aparecen los botones "Archivo plano" / "Marcar enviada a
timbrado →" / "Registrar respuesta del timbrado →".
**☑ Probado (2026-12-27)** — checkbox marcado en `FSOIR-3`, aparece el aviso "Lista
para timbrar manualmente" + los 2 botones.

### B3 · Descargar el archivo plano
**Pasos:** clic en "Archivo plano".
**Resultado esperado:** se descarga el archivo (layout V40); si faltan campos fiscales
que el modelo todavía no captura, aparece una advertencia listándolos.
**☑ Probado (2026-12-27)** — archivo plano descargado con Conducto/Campaña/Periodo/
Descripciones poblados desde la orden (campaña "JETTA GGLI TURBO", "POR CONDUCTO DE
ORIONWW").

### B4 · Marcar enviada a timbrado
**Pasos:** clic en "Marcar enviada a timbrado →".
**Resultado esperado:** pasa a `enviada_a_timbrado`.
**☑ Probado (2026-12-27)**

### B5 · Registrar la respuesta del timbrado (captura manual del folio fiscal)
**Pasos:** clic en "Registrar respuesta del timbrado →"; captura folio fiscal/serie/
fecha a mano (o sube el XML de ejemplo en `docs/referencias/cfdi_ejemplo_prueba.xml`
para que se precarguen esos campos solo).
**Resultado esperado:** pasa a **`timbrada`**; la Orden de Servicio de origen pasa a
`facturada`; se crea automáticamente su `CobranzaFactura` en F3 (pendiente).
**☑ Probado (2026-12-27)** — folio fiscal/fecha/XML/PDF capturados, `FSOIR-3` pasa a
**Timbrada** (wizard 3/5), datos del timbrado visibles en el detalle.

### B6 · Marcar entregada
**Pasos:** clic en "Marcar entregada →".
**Resultado esperado:** pasa a `entregada`, queda fijada `fecha_entrega_factura`.
**☑ Probado (2026-12-27)** — `FSOIR-3` en **Entregada**, Fecha entrega `28-dic-26`,
datos del timbrado (folio SAT, fecha, XML/PDF) visibles y descargables.

---

## Track C — F2 Facturación: timbrado AUTOMÁTICO vía EGRID 🧪

**Antes de empezar (una sola vez):**
1. Abre Postman → importa `backend/scripts/egrid_testing/postman_mock_server_collection.json`.
2. Conviértela en **Mock Server** (clic derecho en la colección → "Mock collection" —
   el propio "Overview/Docs" de la colección trae el paso a paso exacto). Copia la URL
   que te da (tipo `https://xxxx.mock.pstmn.io`).
3. **Te aviso aquí** cuándo actualizar `backend/.env` con esa URL en
   `EGRID_BASE_URL_FACTURACION`/`EGRID_BASE_URL_CANCELACION` y `EGRID_MODO=real`, y
   cuándo reiniciar el backend — no lo hagas todavía, lo hacemos juntos en el momento.

### C1 · Timbrar la factura `FSOIR-16` vía EGRID 🧪
**Pantalla:** Detalle de la factura `FSOIR-16` (Refrescos del Norte, `preparada`)
**Precondición:** checkbox "Facturado en sistema externo" **desmarcado**, Postman Mock
Server activo y backend apuntando a él.
**Pasos:** clic en "Timbrar".
**Resultado esperado:** si el Mock Server responde "aceptado" → pasa a
`enviada_a_timbrado`. Si el ejemplo activo en Postman es de rechazo → se queda en
`preparada` con un banner mostrando el motivo exacto (409).
**☐ Probado**

### C2 · Correr el job que consulta el estatus de timbrado 🧪
**Dónde:** terminal del backend (te paso el comando exacto en el momento):
```bash
python -m app.jobs.run consultar_estatus_timbrado
```
**Resultado esperado:** si el Mock Server ya trae folio fiscal, la factura pasa a
`timbrada` (mismo efecto que el registro manual: OC → `facturada`, se crea su
`CobranzaFactura`).
**☐ Probado**

### C3 · Cancelar la factura timbrada vía EGRID (asíncrono) 🧪
**Pasos:** en el detalle de la factura ya `timbrada`, clic en "Cancelar".
**Resultado esperado:** pasa a `pendiente_cancelado_pac` (badge ámbar) — NO es
instantáneo.
**☐ Probado**

### C4 · Primera corrida del job de cancelación — sigue pendiente 🧪
```bash
python -m app.jobs.run consultar_estatus_cancelacion
```
**Resultado esperado:** si el ejemplo activo en Postman todavía dice "en proceso", la
factura sigue en `pendiente_cancelado_pac`.
**☐ Probado**

### C5 · Cambiar el ejemplo activo en Postman y volver a correr el job 🧪
**Pasos:** en el Mock Server de Postman, cambia el ejemplo guardado de la respuesta de
cancelación a "cancelado" (te indico exactamente cuál cuando lleguemos aquí), corre de
nuevo:
```bash
python -m app.jobs.run consultar_estatus_cancelacion
```
**Resultado esperado:** la factura pasa a `cancelada`.
**☐ Probado**

### C6 · Simular una caída de EGRID (sin Postman)
**Pasos:** apuntar temporalmente `EGRID_BASE_URL_FACTURACION` a un dominio inválido
(p.ej. `https://no-existe.invalid`), reiniciar el backend, intentar "Timbrar" sobre otra
factura `preparada`.
**Resultado esperado:** 409 limpio con mensaje legible ("No se pudo conectar con
EGRID..."), la app no truena, el estado de la factura no cambia, aparece el banner de
error.
**☐ Probado**

---

## Track D — F3 Cobranza

Usa las facturas que quedaron `timbrada` en B5/C2.

### D1 · Verificar la Cobranza creada automáticamente
**Pantalla:** "Cobranza de facturas"
**Resultado esperado:** aparece una fila por cada factura timbrada, estatus
`pendiente`, con fecha estimada de cobro.
**☑ Probado (2026-12-28)** — `FSOIR-3` aparece pendiente, Total $41,064.00, Pendiente
$41,064.00, Fecha estimada `26-feb-27` (60 días de crédito heredados del anunciante).

### D2 · Registrar un pago múltiple (completo)
**Pantalla:** "Cobranza de facturas" → "+ Pago múltiple"
**Pasos:** monto = total exacto de 1 o 2 facturas, selecciona las facturas a cubrir,
método/forma de pago, fecha de pago, cuenta contable.
**Resultado esperado:** la suma asignada debe cuadrar EXACTO con el monto capturado
(si no cuadra, debe bloquear guardar); las facturas cubiertas pasan a `cobrada`.
**☑ Probado (2026-12-28)** — pago de $41,064.00 (Efectivo, Volkswagen de México) contra
`FSOIR-3`: Monto asignado $41,064.00 / Monto por asignar $0.00; `FSOIR-3` pasa a
**Cobrada**, Cobrado $41,064.00, Pendiente `—`.

### D3 · Registrar un pago PARCIAL
**Pasos:** repite D2 pero con un monto menor al total de la factura elegida.
**Resultado esperado:** la factura queda en `cobro_parcial`, con el pendiente
recalculado.
**☑ Probado (2026-12-28)** — pago de $2,000.00 contra `FSOIR-1` (Renault, total
$4,176.00): queda en **Parcial**, Cobrado $2,000.00, Pendiente $2,176.00 (48%
cobrado). De paso se confirmó también la validación de D2 ("no cuadra" bloquea
guardar cuando Monto total del pago ≠ suma aplicada).

### D4 · Pago sin asignar + asignación posterior
**Pantalla:** "+ Pago sin asignar"
**Pasos:** registra un pago sin elegir factura; luego desde su detalle, "Asignar" a una
o varias facturas (split).
**Resultado esperado:** el pago queda disponible hasta asignarse; tras asignar, se
refleja igual que D2/D3.
**☑ Probado (2026-12-28)** — pago sin asignar de $1,710.00 registrado (estatus "Sin
asignar"), luego asignado a `FSOIR-1` desde su detalle vía buscador de factura; pasa a
"Pagado" y se refleja en `FSOIR-1` (acumulado $3,710.00 de $4,176.00, Saldo $466.00) —
la factura resultó ser PPD: ya muestra la sección "Complemento de Pago" (relevante
para D6).

### D5 · "Pagos recibidos" — ver agrupado y cancelar
**Pantalla:** "Pagos recibidos"
**Pasos:** localiza el pago de D2 (una fila por pago global, no por factura), clic en
"Cancelación de Pago", captura un motivo.
**Resultado esperado:** se cancela el pago completo y revierte en cascada (la/s
factura/s vuelven a `pendiente`/`cobro_parcial` según corresponda).
**☑ Probado (2026-12-28)** — se canceló el pago de $41,064.00 (`QER400090900`) sobre
`FSOIR-3` con motivo capturado; `FSOIR-3` vuelve a **Pendiente**, Cobrado $0.00,
Pendiente $41,064.00. El modal de confirmación advirtió correctamente sobre reversión
de comisiones autorizadas y el caso especial de pagos vía Nota de Crédito.

### D6 · Complemento de Pago (si alguna factura es PPD) 🧪 (EGRID) / manual
**Pantalla:** detalle de un pago que cubre una factura PPD
**Pasos:** "Preparar Complemento de Pago" → prueba primero "Archivo Plano (ejemplo)"
(marcado como EJEMPLO/PRUEBA, no hay layout real del PAC todavía para CFDI "Pago");
luego, si quieres cubrir también el camino EGRID, repite el patrón de timbrado
automático del Track C con el botón "Timbrar" de esta sección (job dedicado:
`consultar_estatus_timbrado_complemento_pago`).
**Resultado esperado:** mismo patrón que Track B/C, aplicado al Complemento de Pago.
**☑ Probado — vía MANUAL (2026-12-28)** — sobre el pago de $1,710.00 de `FSOIR-1`
(Parcialidad 2, saldo anterior $2,176.00 → insoluto $466.00): "Archivo Plano (ejemplo)"
descargado, "Registrar respuesta del timbrado" con folio fiscal/XML capturados (aviso
no bloqueante "El XML no coincide en 1 punto(s): el Complemento no trae el nodo Pagos"
— esperado, es un XML de ejemplo genérico, ADR-301); pasa a **Timbrado**. **Pendiente:**
la vía EGRID (checkbox "Timbrar vía EGRID (automático)" ya visible en estatus
"Preparado") — se prueba junto con el Track C.

---

## Notas para quien siga este documento

- `backend/scripts/seed_dev.py` está roto contra el esquema actual (`FacturaAgencia` ya
  no acepta `orden_id`) — no lo corras para "regenerar datos de cero" sin arreglarlo
  primero; ya hay suficientes datos de ejemplo cargados en `dev_ordenes.db` (ver tabla
  de arriba).
- El botón de pago individual en Cobranza está oculto a propósito (`MOSTRAR_PAGO_INDIVIDUAL
  = false`, ADR-281) — todos los pagos se capturan vía "+ Pago múltiple", aunque cubran
  una sola factura. No es un bug si no lo encuentras.
- El checkbox "Facturado en sistema externo" tiene semántica invertida desde ADR-302:
  **marcado = manual, desmarcado (default) = automático vía EGRID.**
