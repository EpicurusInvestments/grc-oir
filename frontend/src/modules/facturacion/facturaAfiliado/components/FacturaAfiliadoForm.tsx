/** Alta/edición de FacturaAfiliado (React Hook Form + Zod).
 *
 * El IVA se CAPTURA, no se calcula por el backend: la factura de la emisora puede traer
 * retenciones o conceptos exentos, así que imponerle el 16% a la fuerza rechazaría
 * facturas legítimas (la spec lo marca "Manual"). El TOTAL sí lo calcula el backend —
 * aquí solo se previsualiza.
 *
 * "Asignación a órdenes estación": permite elegir VARIAS OI del afiliado ya elegido (una
 * por una, con búsqueda) — cada una aporta su propio `importe_emisora` (Subtotal real de
 * esa OE, `OrdenEstacion.iva_emisora` siempre 16% exacto del suyo) al tablero de
 * totales.
 *
 * Fix (petición del usuario, corregido 2026-12-02 — reportado con captura: "no está
 * desmenuzando el costo"): Subtotal/IVA de la factura AHORA SÍ se auto-llenan con la
 * suma de las OI elegidas — mismo criterio `tocado` que ya usan Agencia/Vendedor (ver
 * su docstring): mientras el usuario no los edite a mano ni cargue el XML, siguen el
 * cálculo en vivo; en cuanto toca cualquiera de los 2, o carga el XML real del
 * afiliado, ese valor manda (puede traer retenciones/exentos, por eso sigue editable y
 * nunca se fuerza al 16%). Al EDITAR arranca "tocado" desde el montaje — el valor ya
 * guardado manda, no se reemplaza solo porque cambien las OE elegidas.
 *
 * La edición hace todo lo que hace el alta (petición del usuario): el afiliado se puede
 * reasignar y esta misma sección edita qué OI tiene asignadas — las que ya estaban
 * (`asignacionesIniciales`) se precargan en la lista y se pueden quitar igual que las
 * nuevas; al guardar se manda la lista completa (`ordenes_estacion_ids`) y el backend
 * reconcilia: agrega lo nuevo, quita lo que ya no está, deja intacto lo que sigue.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";

import { ConfirmDialog, DateInput, FieldTag, SavingOverlay, SearchableSelect } from "@/shared/ui";

import { AdjuntoFacturaInput } from "../../facturaCliente/components/AdjuntoFacturaInput";
import { TableroTotalesAsignacion } from "../../components/TableroTotalesAsignacion";
import { fmtMoneda, round2 } from "../../format";
import { useAfiliados, useOrdenesFacturablesAfiliado } from "../../hooks";
import type {
  FacturaAfiliadoCreate,
  FacturaAfiliadoOrden,
  FacturaAfiliadoUpdate,
} from "../../types";

const monto = z
  .string()
  .min(1, "Obligatorio.")
  .refine((v) => !Number.isNaN(Number(v)) && Number(v) >= 0, "Debe ser un monto válido.");

const schema = z.object({
  afiliado_id: z.string().min(1, "Selecciona el afiliado."),
  factura_emisora: z.string().trim().min(1, "El folio de la emisora es obligatorio.").max(50),
  fecha_factura_afiliado: z.string().min(1, "La fecha es obligatoria."),
  monto_factura_afiliado: monto,
  iva_factura_afiliado: monto,
});

type Valores = z.infer<typeof schema>;

/** Fila de la sección "Asignación a órdenes estación" — sea una OI recién agregada del
 *  combo (`importe_emisora` en vivo) o una ya asignada de antes (`monto_asignado`
 *  comprometido, no se recalcula solo porque el importe de la OE haya cambiado). */
interface OrdenSeleccionada {
  orden_estacion_id: string;
  folio_orden_estacion: string;
  nombre_estacion: string | null;
  importe_emisora: string;
}

interface Props {
  isEdit?: boolean;
  defaultValues?: Valores;
  /** Id de la factura en edición — se manda como `excluir_de_factura_id` al combo de
   *  OE para que sus propias asignaciones no desaparezcan (petición del usuario: solo
   *  se excluyen las OE ya facturadas en OTRA factura). */
  facturaAfiliadoIdActual?: string;
  /** Asignaciones ya guardadas, al editar — precargan la sección "Asignación a órdenes
   *  estación" (el `useState` de abajo solo las toma como valor inicial, no se
   *  resincroniza si la prop cambia después del primer render). */
  asignacionesIniciales?: FacturaAfiliadoOrden[];
  /** Adjuntos ya guardados, al editar (el `useState` de abajo solo toma un valor
   *  inicial — no se resincroniza si `defaultValues` cambia después del primer render,
   *  mismo criterio que el resto del formulario). */
  archivoPdfPathInicial?: string | null;
  archivoXmlPathInicial?: string | null;
  submitting?: boolean;
  submitError?: string | null;
  onSubmit: (data: FacturaAfiliadoCreate | FacturaAfiliadoUpdate) => void;
  onCancel: () => void;
}

const hoy = () => new Date().toISOString().slice(0, 10);

export function FacturaAfiliadoForm({
  isEdit,
  defaultValues,
  facturaAfiliadoIdActual,
  asignacionesIniciales,
  archivoPdfPathInicial = null,
  archivoXmlPathInicial = null,
  submitting,
  submitError,
  onSubmit,
  onCancel,
}: Props) {
  const afiliados = useAfiliados();
  const {
    register,
    control,
    handleSubmit,
    watch,
    setValue,
    formState: { errors },
  } = useForm<Valores>({
    resolver: zodResolver(schema),
    defaultValues: defaultValues ?? { fecha_factura_afiliado: hoy(), iva_factura_afiliado: "0" },
  });

  // "Asignación a órdenes estación": lista de OI elegidas, fuera del schema de Zod a
  // propósito — es auxiliar, no un dato que RHF valide. Al editar arranca con lo ya
  // asignado (`asignacionesIniciales`); el `monto_asignado` comprometido se muestra
  // como si fuera el "importe_emisora" de esa fila (mismo campo que usan las nuevas).
  const [ordenesSeleccionadas, setOrdenesSeleccionadas] = useState<OrdenSeleccionada[]>(() =>
    (asignacionesIniciales ?? []).map((a) => ({
      orden_estacion_id: a.orden_estacion_id,
      folio_orden_estacion: a.folio_orden_estacion,
      nombre_estacion: a.nombre_estacion,
      importe_emisora: a.monto_asignado,
    })),
  );
  const [archivoPdfPath, setArchivoPdfPath] = useState<string | null>(archivoPdfPathInicial);
  const [archivoXmlPath, setArchivoXmlPath] = useState<string | null>(archivoXmlPathInicial);

  // Fix (petición del usuario, corregido 2026-12-02): mismo criterio exacto que
  // `FacturaAgenciaForm.tsx` — mientras `tocado` sea `false`, Subtotal/IVA siguen el
  // cálculo en vivo de las OE elegidas; en cuanto el usuario edita cualquiera de los 2
  // a mano, o carga el XML, se congela. Al EDITAR arranca en `true` desde el montaje.
  const tocado = useRef(isEdit);
  const marcarTocado = () => {
    tocado.current = true;
  };

  const afiliadoId = watch("afiliado_id");
  const ordenesFacturables = useOrdenesFacturablesAfiliado(afiliadoId || null, facturaAfiliadoIdActual);

  // Fix: cambiar de afiliado limpia las OI ya elegidas — eran del afiliado ANTERIOR y
  // ya no tiene sentido dejarlas (además de que ninguna pertenecería al nuevo). Se
  // compara contra el afiliado CON EL QUE SE MONTÓ el formulario (capturado una sola
  // vez), no contra "la primera vez que corrió el efecto": `watch()` de RHF puede
  // tardar un tick en reflejar `defaultValues`, así que un `useRef` de "¿ya corrió?"
  // alcanzaba a disparar el primer `setOrdenesSeleccionadas([])` de verdad y borraba
  // las `asignacionesIniciales` recién precargadas al editar.
  const afiliadoIdDeMontaje = useRef(defaultValues?.afiliado_id ?? "");
  useEffect(() => {
    if (afiliadoId === afiliadoIdDeMontaje.current) return;
    setOrdenesSeleccionadas([]);
  }, [afiliadoId]);

  const agregarOrdenEstacion = (id: string) => {
    if (!id) return;
    const oe = (ordenesFacturables.data ?? []).find((o) => o.orden_estacion_id === id);
    if (oe) {
      setOrdenesSeleccionadas((prev) => [
        ...prev,
        {
          orden_estacion_id: oe.orden_estacion_id,
          folio_orden_estacion: oe.folio_orden_estacion,
          nombre_estacion: oe.nombre_estacion,
          importe_emisora: oe.importe_emisora,
        },
      ]);
    }
  };

  const quitarOrdenEstacion = (id: string) => {
    setOrdenesSeleccionadas((prev) => prev.filter((o) => o.orden_estacion_id !== id));
  };

  // Solo ofrece las que todavía no se eligieron — una vez agregada, desaparece del buscador.
  const opcionesDisponibles = (ordenesFacturables.data ?? []).filter(
    (oe) => !ordenesSeleccionadas.some((sel) => sel.orden_estacion_id === oe.orden_estacion_id),
  );

  const asignado = round2(ordenesSeleccionadas.reduce((s, oe) => s + Number(oe.importe_emisora), 0));
  const subtotalCapturado = Number(watch("monto_factura_afiliado")) || 0;
  const ivaCapturado = Number(watch("iva_factura_afiliado")) || 0;

  // Fix (petición del usuario, corregido 2026-12-02 — reportado con captura que seguía
  // sin cuadrar): cada OE YA trae su propio IVA real (`OrdenEstacion.iva_emisora`,
  // siempre exactamente 16% de su propio `importe_emisora` — ver
  // `orden_estacion.py:1914`, `iva_emisora = importe_emisora * IVA_RATE`), así que el
  // IVA asignado NO se prorratea contra el Subtotal/IVA capturados arriba — eso
  // distorsionaba el monto real de las órdenes si la factura del afiliado trae
  // retenciones/exentos (IVA distinto al 16%, el propio hint de abajo lo advierte);
  // justo ESE caso es el que la Diferencia debe DETECTAR, no esconder prorrateando.
  // Se calcula directo: 16% del Subtotal asignado (matemáticamente igual a sumar el
  // `iva_emisora` real de cada OE elegida, porque ese 16% es fijo por diseño del
  // backend). `round2()`: una multiplicación de flotantes puede dejar un residuo
  // (`92.16` calculado como `92.160000000000004`), y sin redondear, la Diferencia de
  // abajo terminaba un centavo mal porque `fmtMoneda` trunca el string a propósito
  // (asume un Decimal ya limpio del backend, no un cálculo de punto flotante del
  // propio frontend).
  const ivaAsignado = round2(asignado * 0.16);
  const totalAsignado = round2(asignado + ivaAsignado);

  // Mientras no esté `tocado`, Subtotal/IVA siguen el cálculo en vivo de las OE
  // elegidas — mismo criterio que Agencia/Vendedor.
  useEffect(() => {
    if (tocado.current) return;
    setValue("monto_factura_afiliado", asignado.toFixed(2));
    setValue("iva_factura_afiliado", ivaAsignado.toFixed(2));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asignado, ivaAsignado]);

  const m = Number(watch("monto_factura_afiliado") ?? 0);
  const i = Number(watch("iva_factura_afiliado") ?? 0);
  const totalPreview = Number.isNaN(m) || Number.isNaN(i) ? null : String(round2(m + i));
  const diferenciaAsignacion = round2(subtotalCapturado + ivaCapturado - totalAsignado);

  // Fix (petición del usuario): ver docstring de `FacturaAgenciaForm.tsx` — mismo
  // criterio exacto: si el total capturado no cuadra con el total asignado, confirmar
  // antes de guardar ("Seguir editando" solo cierra ESTE diálogo).
  const [confirmando, setConfirmando] = useState<FacturaAfiliadoCreate | FacturaAfiliadoUpdate | null>(
    null,
  );

  const onValid = (v: Valores) => {
    const ordenesEstacionIds = ordenesSeleccionadas.map((oe) => oe.orden_estacion_id);
    const final: FacturaAfiliadoCreate | FacturaAfiliadoUpdate = isEdit
      ? ({
          afiliado_id: v.afiliado_id,
          factura_emisora: v.factura_emisora,
          fecha_factura_afiliado: v.fecha_factura_afiliado,
          monto_factura_afiliado: v.monto_factura_afiliado,
          iva_factura_afiliado: v.iva_factura_afiliado,
          archivo_pdf_path: archivoPdfPath,
          archivo_xml_path: archivoXmlPath,
          ordenes_estacion_ids: ordenesEstacionIds,
        } satisfies FacturaAfiliadoUpdate)
      : ({
          ...v,
          archivo_pdf_path: archivoPdfPath,
          archivo_xml_path: archivoXmlPath,
          ordenes_estacion_ids: ordenesEstacionIds,
        } satisfies FacturaAfiliadoCreate);
    if (Math.abs(diferenciaAsignacion) >= 0.01) {
      setConfirmando(final);
      return;
    }
    onSubmit(final);
  };

  return (
    <form
      onSubmit={handleSubmit(onValid)}
      style={{ display: "flex", flexDirection: "column", height: "100%", minHeight: 0 }}
    >
      <SavingOverlay visible={!!submitting} />
      <div className="dh">
        <div className="dh-name">{isEdit ? "Editar factura de afiliado" : "Nueva factura de afiliado"}</div>
      </div>

      <div className="db">
        <div className="form-card">
          <div className="fl fl-required">
            Afiliado <FieldTag origin="catalogo" />
          </div>
          {/* ADR-221b: `SearchableSelect` resuelve el label de la opción ya elegida en
              CADA render (no solo al montar) — ya no hace falta el workaround de
              `value` explícito para cuando el catálogo async todavía no había cargado. */}
          <Controller
            control={control}
            name="afiliado_id"
            render={({ field }) => (
              <SearchableSelect
                value={field.value}
                onChange={field.onChange}
                options={(afiliados.data ?? []).map((a) => ({ value: a.id, label: a.etiqueta }))}
              />
            )}
          />
          {errors.afiliado_id && <div className="fe">{errors.afiliado_id.message}</div>}

          <div className="r2">
            <div>
              <div className="fl fl-required">Folio de la factura</div>
              <input className="fi" style={{ fontFamily: "var(--mono)" }} {...register("factura_emisora")} />
              {errors.factura_emisora && <div className="fe">{errors.factura_emisora.message}</div>}
            </div>
            <div>
              <div className="fl fl-required">Fecha de la factura</div>
              <Controller
                control={control}
                name="fecha_factura_afiliado"
                render={({ field }) => <DateInput value={field.value} onChange={field.onChange} />}
              />
              {errors.fecha_factura_afiliado && (
                <div className="fe">{errors.fecha_factura_afiliado.message}</div>
              )}
            </div>
          </div>

          <div className="r2">
            <div>
              <div className="fl fl-required">Subtotal</div>
              <input
                className="fi"
                inputMode="decimal"
                {...register("monto_factura_afiliado", { onChange: marcarTocado })}
              />
              {errors.monto_factura_afiliado && (
                <div className="fe">{errors.monto_factura_afiliado.message}</div>
              )}
            </div>
            <div>
              <div className="fl fl-required">IVA</div>
              <input
                className="fi"
                inputMode="decimal"
                {...register("iva_factura_afiliado", { onChange: marcarTocado })}
              />
              {errors.iva_factura_afiliado && (
                <div className="fe">{errors.iva_factura_afiliado.message}</div>
              )}
            </div>
          </div>
          <div className="derivado-hint" style={{ marginTop: -6, marginBottom: 10, display: "block" }}>
            Se precargan con la suma de las órdenes elegidas abajo (editable); se puede
            precargar también desde el XML de la factura. Se captura tal como viene en la
            factura real: puede no ser el 16% (retenciones, exentos).
          </div>

          <div className="r2">
            <div>
              <div className="fl">Archivo PDF</div>
              <AdjuntoFacturaInput
                tipo="factura_afiliado_pdf"
                placeholder="Cargar PDF de la factura"
                value={archivoPdfPath}
                onChange={setArchivoPdfPath}
              />
            </div>
            <div>
              <div className="fl">Archivo XML</div>
              <AdjuntoFacturaInput
                tipo="factura_afiliado_xml"
                placeholder="Cargar XML de la factura"
                value={archivoXmlPath}
                onChange={setArchivoXmlPath}
                onArchivoXmlLeido={(r) => {
                  if (!r) return;
                  marcarTocado();
                  if (r.subtotal != null) setValue("monto_factura_afiliado", r.subtotal);
                  if (r.iva != null) setValue("iva_factura_afiliado", r.iva);
                  if (r.folio != null) setValue("factura_emisora", r.folio);
                  if (r.fecha != null) setValue("fecha_factura_afiliado", r.fecha);
                }}
              />
            </div>
          </div>

          <div className="fl">
            Total <FieldTag origin="calculado" />
          </div>
          <div className="fv mono" style={{ fontSize: 16, fontWeight: 600 }}>
            {fmtMoneda(totalPreview)}
          </div>
        </div>

        <div className="form-card">
          <div className="form-card-title">Asignación a órdenes estación</div>
          <div className="fl">Folio de la Orden de Transmisión (OT)</div>
          <SearchableSelect
            value=""
            onChange={agregarOrdenEstacion}
            disabled={!afiliadoId}
            placeholder="Buscar por folio y agregar…"
            emptyOptionLabel="— Ninguna —"
            emptyResultsLabel={
              !afiliadoId
                ? "Selecciona primero un afiliado."
                : opcionesDisponibles.length === 0 && ordenesSeleccionadas.length > 0
                  ? "Ya agregaste todas las órdenes internas disponibles de este afiliado."
                  : "Este afiliado no tiene órdenes internas disponibles para facturar."
            }
            options={opcionesDisponibles.map((oe) => ({
              value: oe.orden_estacion_id,
              label: oe.nombre_estacion
                ? `${oe.folio_orden_estacion} — ${oe.nombre_estacion}`
                : oe.folio_orden_estacion,
            }))}
          />
          <div className="derivado-hint" style={{ marginTop: -6, marginBottom: 11, display: "block" }}>
            Opcional: solo lista las órdenes internas de este afiliado ya{" "}
            <strong>cerradas, facturadas o cobradas</strong>, y que no estén asignadas a otra
            factura de afiliado. Puedes elegir varias — la factura queda asignada a cada una al
            guardar.
          </div>

          <TableroTotalesAsignacion
            subtotal={asignado}
            iva={ivaAsignado}
            total={totalAsignado}
            diferencia={diferenciaAsignacion}
          />

          {ordenesSeleccionadas.length === 0 ? (
            <div className="fv muted" style={{ fontSize: 12 }}>
              Sin órdenes internas agregadas todavía.
            </div>
          ) : (
            ordenesSeleccionadas.map((oe) => (
              <div
                key={oe.orden_estacion_id}
                style={{
                  border: "1px solid var(--border)",
                  borderRadius: "var(--r)",
                  padding: "9px 11px",
                  marginBottom: 5,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>
                    {oe.folio_orden_estacion}
                  </span>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span style={{ fontFamily: "var(--mono)", fontSize: 13, fontWeight: 600 }}>
                      {fmtMoneda(oe.importe_emisora)}
                    </span>
                    <button
                      type="button"
                      className="btn btn-xs"
                      onClick={() => quitarOrdenEstacion(oe.orden_estacion_id)}
                      title="Quitar de esta factura"
                    >
                      ✕
                    </button>
                  </div>
                </div>
                {oe.nombre_estacion && (
                  <div style={{ fontSize: 11, color: "var(--text3)" }}>{oe.nombre_estacion}</div>
                )}
              </div>
            ))
          )}
        </div>

        {submitError && <div className="state-msg error">{submitError}</div>}
      </div>

      <div className="df">
        <button type="button" className="btn btn-sm" onClick={onCancel} disabled={submitting}>
          Cancelar
        </button>
        <button type="submit" className="btn btn-sm btn-primary" disabled={submitting}>
          {isEdit ? "Guardar cambios" : "Guardar"}
        </button>
      </div>

      <ConfirmDialog
        visible={!!confirmando}
        title="Los totales no cuadran"
        message={
          `El total de la factura (${fmtMoneda(totalPreview)}) no coincide con el total ` +
          `asignado a las órdenes elegidas (${fmtMoneda(String(totalAsignado))}), una diferencia de ` +
          `${fmtMoneda(String(diferenciaAsignacion))}. ¿Deseas guardarla así de todos modos?`
        }
        confirmLabel="Guardar de todos modos"
        cancelLabel="Seguir editando"
        onConfirm={() => {
          if (confirmando) onSubmit(confirmando);
          setConfirmando(null);
        }}
        onCancel={() => setConfirmando(null)}
      />
    </form>
  );
}
