/** Alta/edición de FacturaVendedor — paridad exacta de `FacturaAgenciaForm`, pero la
 * comisión es del VENDEDOR PRINCIPAL de la orden (no de la agencia ni del secundario).
 *
 * ADR nuevo (petición del usuario, con captura, 2026-11-06) — mismo cambio que ADR-239
 * hizo para `FacturaAgenciaForm`: el combo "Orden relacionada" de selección simple se
 * reemplaza por el patrón "Buscar y agregar" multi-selección, para acumular VARIAS
 * órdenes en una sola factura.
 *
 * Subtotal/IVA/Total se CALCULAN por default (suma de la comisión de cada orden
 * elegida, más IVA a la tasa central). Cada orden usa SU PROPIO % ya pactado
 * (`porcentaje_comision_vendedor_snap` de esa orden, o si no el default del catálogo
 * del vendedor) — ya no hay un solo campo "% de comisión" para toda la factura.
 *
 * Fix (petición del usuario, ADR nuevo): Subtotal/IVA ahora SON editables — mismo
 * criterio que `FacturaAgenciaForm.tsx` (ver su docstring para el detalle completo de
 * `tocado`/precarga desde XML).
 *
 * La edición hace todo lo que hace el alta: el vendedor se puede reasignar y esta misma
 * sección edita qué órdenes tiene asignadas.
 *
 * PDF/XML por separado (mismo mecanismo que ADR-070/ADR-079): `AdjuntoFacturaInput`
 * con `tipo="factura_vendedor_pdf"`/`"factura_vendedor_xml"`.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";

import { ConfirmDialog, DateInput, FieldTag, SavingOverlay, SearchableSelect } from "@/shared/ui";

import { AdjuntoFacturaInput } from "../../facturaCliente/components/AdjuntoFacturaInput";
import { TableroTotalesAsignacion } from "../../components/TableroTotalesAsignacion";
import { fmtMoneda, fmtPorcentaje, round2 } from "../../format";
import { useOrdenesFacturablesVendedor, useVendedores } from "../../hooks";
import type { FacturaVendedorCreate, FacturaVendedorOrden, FacturaVendedorUpdate } from "../../types";

const montoOpcional = z
  .string()
  .optional()
  .refine((v) => !v || (!Number.isNaN(Number(v)) && Number(v) >= 0), "Debe ser un monto válido.");

const schema = z
  .object({
    vendedor_id: z.string().min(1, "Selecciona el vendedor."),
    folio_factura_vendedor: z.string().trim().max(50).optional(),
    fecha_factura_vendedor: z.string().min(1, "La fecha es obligatoria."),
    monto_factura_vendedor: montoOpcional,
    iva_factura_vendedor: montoOpcional,
  })
  .superRefine((v, ctx) => {
    if (!!v.monto_factura_vendedor !== !!v.iva_factura_vendedor) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "Si capturas Subtotal o IVA manual, captura ambos.",
        path: ["iva_factura_vendedor"],
      });
    }
  });

type Valores = z.infer<typeof schema>;

/** Fila de la sección "Órdenes asignadas" — sea una OC recién agregada del combo (% y
 *  comisión calculados en vivo) o una ya asignada de antes (congelados por el backend). */
interface OrdenSeleccionada {
  orden_id: string;
  folio_orden: string;
  anunciante: string | null;
  total: string;
  porcentaje: string;
  comision: string;
}

interface Props {
  isEdit?: boolean;
  defaultValues?: Valores;
  /** Id de la factura en edición — se manda como `excluir_de_factura_id` al combo de
   *  órdenes para que sus propias asignaciones no desaparezcan (ADR-264, mismo criterio
   *  que `facturaAfiliadoIdActual` en FacturaAfiliadoForm). */
  facturaVendedorIdActual?: string;
  /** Órdenes ya guardadas, al editar — precargan la sección (mismo criterio que
   *  `ordenesIniciales` en `FacturaAgenciaForm`). */
  ordenesIniciales?: FacturaVendedorOrden[];
  archivoPdfPathInicial?: string | null;
  archivoXmlPathInicial?: string | null;
  submitting?: boolean;
  submitError?: string | null;
  onSubmit: (data: FacturaVendedorCreate | FacturaVendedorUpdate) => void;
  onCancel: () => void;
}

const hoy = () => new Date().toISOString().slice(0, 10);

export function FacturaVendedorForm({
  isEdit,
  defaultValues,
  facturaVendedorIdActual,
  ordenesIniciales,
  archivoPdfPathInicial = null,
  archivoXmlPathInicial = null,
  submitting,
  submitError,
  onSubmit,
  onCancel,
}: Props) {
  const vendedores = useVendedores();
  const {
    register,
    control,
    handleSubmit,
    watch,
    setValue,
    formState: { errors },
  } = useForm<Valores>({
    resolver: zodResolver(schema),
    defaultValues: defaultValues ?? { fecha_factura_vendedor: hoy() },
  });

  // Fix (petición del usuario): ver docstring de `FacturaAgenciaForm.tsx` — mismo
  // criterio exacto, solo cambian los nombres de campo.
  const tocado = useRef(isEdit);
  const marcarTocado = () => {
    tocado.current = true;
  };

  const [ordenesSeleccionadas, setOrdenesSeleccionadas] = useState<OrdenSeleccionada[]>(() =>
    (ordenesIniciales ?? []).map((o) => ({
      orden_id: o.orden_id,
      folio_orden: o.folio_orden,
      anunciante: o.anunciante,
      total: o.orden_total ?? "0",
      porcentaje: o.porcentaje_comision_snap,
      comision: o.comision_calculada,
    })),
  );
  const [archivoPdfPath, setArchivoPdfPath] = useState<string | null>(archivoPdfPathInicial);
  const [archivoXmlPath, setArchivoXmlPath] = useState<string | null>(archivoXmlPathInicial);

  const vendedorId = watch("vendedor_id");
  const ordenesFacturables = useOrdenesFacturablesVendedor(vendedorId || null, facturaVendedorIdActual);

  // Fix (mismo criterio que el combo de agencia en FacturaAgenciaForm): cambiar de
  // vendedor limpia las órdenes ya elegidas — eran del vendedor ANTERIOR. Se compara
  // contra el vendedor CON EL QUE SE MONTÓ el formulario, no "¿ya corrió el efecto?"
  // (React StrictMode monta cada componente dos veces en desarrollo, ver ADR-088).
  const vendedorIdDeMontaje = useRef(defaultValues?.vendedor_id ?? "");
  useEffect(() => {
    if (vendedorId === vendedorIdDeMontaje.current) return;
    setOrdenesSeleccionadas([]);
  }, [vendedorId]);

  const agregarOrden = (id: string) => {
    if (!id) return;
    const oc = (ordenesFacturables.data ?? []).find((o) => o.orden_id === id);
    if (oc) {
      const porcentaje =
        oc.porcentaje_comision_vendedor_snap ?? oc.porcentaje_comision_vendedor_default ?? "0";
      const comision = String((Number(oc.total) * Number(porcentaje)) / 100);
      setOrdenesSeleccionadas((prev) => [
        ...prev,
        {
          orden_id: oc.orden_id,
          folio_orden: oc.folio_orden,
          anunciante: oc.anunciante,
          total: oc.total,
          porcentaje,
          comision,
        },
      ]);
    }
  };

  const quitarOrden = (id: string) => {
    setOrdenesSeleccionadas((prev) => prev.filter((o) => o.orden_id !== id));
  };

  // Solo ofrece las que todavía no se eligieron en ESTA factura — una vez agregada,
  // desaparece del buscador. El backend (ADR-264) ya excluye del combo las que estén en
  // OTRA factura de vendedor, así que esto solo cubre la selección en curso.
  const opcionesDisponibles = (ordenesFacturables.data ?? []).filter(
    (oc) => !ordenesSeleccionadas.some((sel) => sel.orden_id === oc.orden_id),
  );

  // Fix (petición del usuario, confirmado con el negocio 2026-12-01, bug real reportado
  // con captura): ver docstring de `FacturaAgenciaForm.tsx` — mismo criterio exacto,
  // solo cambian los nombres de campo. `comision_calculada` ya trae IVA incluido
  // (se calcula sobre `OrdenCliente.total`, que ya incluye el IVA del cliente), así que
  // se DESGLOSA al revés en vez de sumarle 16% encima: Subtotal = comisión ÷ 1.16, IVA =
  // la diferencia, Total = la comisión tal cual.
  const comisionTotal = round2(ordenesSeleccionadas.reduce((s, o) => s + Number(o.comision), 0));
  const subtotalAsignado = round2(comisionTotal / 1.16);
  const ivaPreview = round2(comisionTotal - subtotalAsignado);

  useEffect(() => {
    if (tocado.current) return;
    setValue("monto_factura_vendedor", subtotalAsignado.toFixed(2));
    setValue("iva_factura_vendedor", ivaPreview.toFixed(2));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subtotalAsignado, ivaPreview]);

  const montoCapturado = watch("monto_factura_vendedor");
  const ivaCapturado = watch("iva_factura_vendedor");
  const totalPreview = round2((Number(montoCapturado) || 0) + (Number(ivaCapturado) || 0));
  // El Total asignado es la comisión tal cual (ya trae IVA incluido) — no se le suma
  // `ivaPreview` otra vez, eso sería contarlo doble.
  const totalAsignado = comisionTotal;
  const diferenciaAsignacion = round2(totalPreview - totalAsignado);

  // Fix (petición del usuario): ver docstring de `FacturaAgenciaForm.tsx` — mismo
  // criterio exacto, solo cambian los nombres de campo.
  const [confirmando, setConfirmando] = useState<FacturaVendedorCreate | FacturaVendedorUpdate | null>(
    null,
  );

  const onValid = (v: Valores) => {
    const ordenesIds = ordenesSeleccionadas.map((o) => o.orden_id);
    const payload = {
      ...v,
      monto_factura_vendedor: v.monto_factura_vendedor || undefined,
      iva_factura_vendedor: v.iva_factura_vendedor || undefined,
      archivo_pdf_path: archivoPdfPath,
      archivo_xml_path: archivoXmlPath,
      ordenes_ids: ordenesIds,
    };
    const final = isEdit ? (payload as FacturaVendedorUpdate) : (payload as FacturaVendedorCreate);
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
        <div className="dh-name">{isEdit ? "Editar factura de vendedor" : "Nueva factura de vendedor"}</div>
      </div>

      <div className="db">
        <div className="form-card">
          <div className="fl fl-required">
            Vendedor <FieldTag origin="catalogo" />
          </div>
          <Controller
            control={control}
            name="vendedor_id"
            render={({ field }) => (
              <SearchableSelect
                value={field.value}
                onChange={field.onChange}
                options={(vendedores.data ?? []).map((v) => ({ value: v.id, label: v.etiqueta }))}
              />
            )}
          />
          {errors.vendedor_id && <div className="fe">{errors.vendedor_id.message}</div>}

          <div className="r2">
            <div>
              <div className="fl">Folio de la factura</div>
              <input className="fi" style={{ fontFamily: "var(--mono)" }} {...register("folio_factura_vendedor")} />
            </div>
            <div>
              <div className="fl fl-required">Fecha de la factura</div>
              <Controller
                control={control}
                name="fecha_factura_vendedor"
                render={({ field }) => <DateInput value={field.value} onChange={field.onChange} />}
              />
              {errors.fecha_factura_vendedor && (
                <div className="fe">{errors.fecha_factura_vendedor.message}</div>
              )}
            </div>
          </div>

          <div className="r2">
            <div>
              <div className="fl">Subtotal</div>
              <input
                className="fi"
                inputMode="decimal"
                {...register("monto_factura_vendedor", { onChange: marcarTocado })}
              />
              {errors.monto_factura_vendedor && (
                <div className="fe">{errors.monto_factura_vendedor.message}</div>
              )}
            </div>
            <div>
              <div className="fl">IVA</div>
              <input
                className="fi"
                inputMode="decimal"
                {...register("iva_factura_vendedor", { onChange: marcarTocado })}
              />
              {errors.iva_factura_vendedor && (
                <div className="fe">{errors.iva_factura_vendedor.message}</div>
              )}
            </div>
          </div>
          <div className="derivado-hint" style={{ marginTop: -6, marginBottom: 10, display: "block" }}>
            Comisión calculada: {fmtMoneda(String(comisionTotal))} (ya incluye IVA) — Subtotal{" "}
            {fmtMoneda(String(subtotalAsignado))} + IVA {fmtMoneda(String(ivaPreview))}, suma de la comisión
            de cada orden elegida abajo (cada una con su propio %). Se precarga aquí, editable; también se
            puede precargar desde el XML de la factura.
          </div>

          <div className="fl">
            Total <FieldTag origin="calculado" />
          </div>
          <div className="fv mono" style={{ fontSize: 16, fontWeight: 600 }}>
            {fmtMoneda(String(totalPreview))}
          </div>

          <div className="r2" style={{ marginTop: 10 }}>
            <div>
              <div className="fl">Archivo PDF</div>
              <AdjuntoFacturaInput
                tipo="factura_vendedor_pdf"
                placeholder="Cargar PDF de la factura"
                value={archivoPdfPath}
                onChange={setArchivoPdfPath}
              />
            </div>
            <div>
              <div className="fl">Archivo XML</div>
              <AdjuntoFacturaInput
                tipo="factura_vendedor_xml"
                placeholder="Cargar XML de la factura"
                value={archivoXmlPath}
                onChange={setArchivoXmlPath}
                onArchivoXmlLeido={(r) => {
                  if (!r) return;
                  marcarTocado();
                  if (r.subtotal != null) setValue("monto_factura_vendedor", r.subtotal);
                  if (r.iva != null) setValue("iva_factura_vendedor", r.iva);
                  if (r.folio != null) setValue("folio_factura_vendedor", r.folio);
                  if (r.fecha != null) setValue("fecha_factura_vendedor", r.fecha);
                }}
              />
            </div>
          </div>
        </div>

        <div className="form-card">
          <div className="form-card-title">Asignación a órdenes</div>
          <div className="fl">Folio de la Orden de Servicio (OS)</div>
          <SearchableSelect
            value=""
            onChange={agregarOrden}
            disabled={!vendedorId}
            placeholder="Buscar por folio y agregar…"
            emptyOptionLabel="— Ninguna —"
            emptyResultsLabel={
              !vendedorId
                ? "Selecciona primero un vendedor."
                : opcionesDisponibles.length === 0 && ordenesSeleccionadas.length > 0
                  ? "Ya agregaste todas las órdenes disponibles de este vendedor."
                  : "Este vendedor no tiene órdenes disponibles donde sea el principal."
            }
            options={opcionesDisponibles.map((oc) => ({
              value: oc.orden_id,
              label: oc.anunciante ? `${oc.folio_orden} — ${oc.anunciante}` : oc.folio_orden,
            }))}
          />
          <div className="derivado-hint" style={{ marginTop: -6, marginBottom: 11, display: "block" }}>
            Solo lista las órdenes donde este vendedor es el principal, ya{" "}
            <strong>cerradas, facturadas o cobradas</strong>, y que no estén asignadas a otra
            factura de vendedor. Puedes elegir varias — cada una aporta su propia comisión, con
            el % ya pactado en ella.
          </div>

          <TableroTotalesAsignacion
            subtotal={subtotalAsignado}
            iva={ivaPreview}
            total={totalAsignado}
            diferencia={diferenciaAsignacion}
          />

          {ordenesSeleccionadas.length === 0 ? (
            <div className="fv muted" style={{ fontSize: 12 }}>
              Sin órdenes agregadas todavía.
            </div>
          ) : (
            ordenesSeleccionadas.map((o) => (
              <div
                key={o.orden_id}
                style={{
                  border: "1px solid var(--border)",
                  borderRadius: "var(--r)",
                  padding: "9px 11px",
                  marginBottom: 5,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>
                    {o.folio_orden}
                  </span>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span style={{ fontFamily: "var(--mono)", fontSize: 13, fontWeight: 600 }}>
                      {fmtMoneda(o.comision)}
                    </span>
                    <button
                      type="button"
                      className="btn btn-xs"
                      onClick={() => quitarOrden(o.orden_id)}
                      title="Quitar de esta factura"
                    >
                      ✕
                    </button>
                  </div>
                </div>
                <div style={{ fontSize: 11, color: "var(--text3)" }}>
                  {fmtPorcentaje(o.porcentaje)} sobre {fmtMoneda(o.total)}
                  {o.anunciante ? ` · ${o.anunciante}` : ""}
                </div>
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
          `El total de la factura (${fmtMoneda(String(totalPreview))}) no coincide con el total ` +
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
