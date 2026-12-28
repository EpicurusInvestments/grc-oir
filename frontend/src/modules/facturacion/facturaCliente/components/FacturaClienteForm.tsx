/** Alta de FacturaCliente — formulario largo por secciones.
 *
 * Estructura de la pantalla aprobada `Fase_2_-_Facturacion.html`: bloque ámbar con los
 * datos heredados de la orden y luego tarjetas por sección (Identificación, Receptor,
 * Concepto, Montos, Configuración contable, Fechas). No es el panel de detalle: es el
 * "form full-screen" que el `frontend/CLAUDE.md` reserva justo para la preparación de una
 * factura.
 *
 * Lo que el backend DERIVA de la orden (periodo, subtotal, emisor) se muestra pero no se
 * captura. El receptor sí es editable —la pantalla aprobada lo marca así— y viaja como
 * override opcional. Los IMPORTES calculados (IVA y total) se previsualizan aquí y los
 * recalcula el servicio: el front nunca los manda.
 */

import { zodResolver } from "@hookform/resolvers/zod";
import { type FocusEvent, useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";

import { useConstantes } from "@/modules/catalogos/constantesSistema/hooks";
import { DateInput, FieldTag, MultiSearchableSelect, SavingOverlay, SearchableSelect } from "@/shared/ui";

import { facturaClienteApi } from "../../api";
import { fmtFecha, fmtMoneda, oGuion } from "../../format";
import {
  useCuentasContables,
  useFacturasDelAnunciante,
  useFormasDePago,
  useMetodosDePago,
  useOrdenesFacturables,
  useSiguienteNumeroFactura,
} from "../../hooks";
import { ESTADO_FACTURACION_LABEL, type FacturaClienteCreate, type OrdenPorFacturar } from "../../types";

// ADR-269 (petición del usuario, con captura): estándar nuevo — el prefijo ya NO es
// "cualquier letra", son exactamente estos 2 (según cuál sistema recibe la factura):
// "FMEX" (directa) o "FSOIR" (para SAP), guion y solo dígitos (sin límite de longitud),
// p.ej. "FMEX-001246" o "FSOIR-99999". La `i` acepta minúsculas al teclear: se
// normalizan a mayúscula al enviar (mismo patrón que el RFC en
// AnuncianteForm/AfiliadoForm/EmpresaFacturadoraForm).
const NUMERO_FACTURA_REGEX = /^(FMEX|FSOIR)-[0-9]+$/i;

const schema = z.object({
  orden_id: z.string().min(1, "Selecciona la orden a facturar."),
  numero_factura: z
    .string()
    .trim()
    .min(1, "El número de factura es obligatorio.")
    .max(30)
    .regex(
      NUMERO_FACTURA_REGEX,
      "Formato inválido: debe empezar con FMEX- o FSOIR-, seguido solo de números (ej. FMEX-001246).",
    ),
  numero_pedido: z.string().trim().max(50).optional(),
  referencia_adicional: z.string().trim().max(150).optional(),
  facturas_relacionadas_ids: z.array(z.string()).default([]),
  razon_social_facturacion: z.string().trim().min(1, "La razón social es obligatoria.").max(200),
  rfc_facturacion: z.string().trim().min(1, "El RFC es obligatorio.").max(13),
  direccion_facturacion: z.string().trim().optional(),
  // Clave SAT (c_UsoCFDI): se precarga del default del anunciante (si factura directa),
  // pero siempre editable — sin FK formal (mismo patrón que metodo_pago_clave).
  uso_cfdi: z.string().trim().max(5).optional(),
  descripcion_factura: z.string().trim().min(1, "La descripción es obligatoria."),
  observaciones_factura: z.string().trim().optional(),
  fecha_factura: z.string().min(1, "La fecha de la factura es obligatoria."),
  cuenta_contable_id: z.string().min(1, "Selecciona la cuenta contable."),
  metodo_pago_clave: z.string().min(1, "Selecciona el método de pago."),
  forma_pago_clave: z.string().min(1, "Selecciona la forma de pago."),
  // ADR-223 (petición del usuario): 4 claves fiscales más que el timbrador exige —
  // mismo patrón sin FK que metodo_pago_clave/forma_pago_clave (clave de
  // ConstantesSistema, sugerida por el combo).
  clave_prod_serv: z.string().min(1, "Selecciona la clave de producto o servicio."),
  clave_unidad: z.string().min(1, "Selecciona la clave de unidad."),
  moneda_sat: z.string().min(1, "Selecciona la moneda."),
  info_cuenta_pago: z.string().trim().optional(),
});

type Valores = z.infer<typeof schema>;

interface Props {
  /** Orden ya elegida (alta desde la bandeja): sus datos pre-cargan el formulario.
   *  En facturación múltiple es la PRIMERA de `ordenes` — de ella salen los datos
   *  compartidos (emisora, receptor, vendedor), que el backend ya validó idénticos. */
  orden?: OrdenPorFacturar | null;
  /** Facturación múltiple (ADR-064): todas las órdenes que cubrirá la factura. Si viene,
   *  el periodo y el subtotal se muestran CONSOLIDADOS, como los calculará el servicio. */
  ordenes?: OrdenPorFacturar[];
  submitting?: boolean;
  submitError?: string | null;
  onSubmit: (data: FacturaClienteCreate) => void;
  onCancel: () => void;
}

const hoy = () => new Date().toISOString().slice(0, 10);

/** `dd/mm/aaaa` a partir de un ISO `aaaa-mm-dd` — mismo formato que usa el archivo
 *  plano para el PERIODO del concepto (`_concepto_orden()` en el backend, ADR-279/280),
 *  distinto del `fmtFecha` general de este módulo ("dd-mmm-aa"). */
function fechaDDMMAAAA(iso: string): string {
  const [anio, mes, dia] = iso.slice(0, 10).split("-");
  return `${dia}/${mes}/${anio}`;
}

/** Concepto sugerido (ADR-280, petición del usuario): replica EXACTAMENTE la misma
 *  plantilla que arma `_concepto_orden()` en el backend para `Personalizados.Campaña`
 *  del archivo plano — un párrafo por orden, con las partes sin dato omitidas (marca
 *  nula, campaña vacía, sin agencia), unidos con salto de línea cuando la factura cubre
 *  varias órdenes (facturación múltiple, ADR-064). */
function descripcionSugerida(ordenes: OrdenPorFacturar[]): string {
  return ordenes
    .map((o) => {
      const partes = [
        o.numero_orden_cliente,
        o.marca ? `PARA SU PRODUCTO: ${o.marca}` : null,
        o.producto ? `CAMPAÑA: ${o.producto}` : null,
        `Orden de Servicio ${o.folio_orden} PERIODO: ` +
          `${fechaDDMMAAAA(o.fecha_inicio_campania)} - ${fechaDDMMAAAA(o.fecha_fin_campania)}`,
      ];
      if (o.agencia) partes.push(`POR CONDUCTO DE ${o.agencia}`);
      return partes.filter((p): p is string => !!p).join("; ");
    })
    .join("\n");
}

/** Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): precarga
 *  "Observaciones adicionales" con "Por conducto de <agencia>" para cada orden que
 *  marcó el checkbox en el Cierre — editable después (el usuario puede quitarla o
 *  ajustarla), igual que el resto de las sugerencias de este formulario. */
function observacionesSugeridas(ordenes: OrdenPorFacturar[]): string {
  return ordenes
    .filter((o) => o.facturacion_por_conducto_agencia && o.agencia)
    .map((o) => `Por conducto de ${o.agencia}`)
    .join("\n");
}

export function FacturaClienteForm({
  orden = null,
  // Se renombra al desestructurar: `ordenes` ya es, dentro de este componente, el combo de
  // órdenes facturables que se usa cuando el alta NO viene de la bandeja.
  ordenes: ordenesMultiples,
  submitting,
  submitError,
  onSubmit,
  onCancel,
}: Props) {
  const ordenes = useOrdenesFacturables();
  const cuentas = useCuentasContables();
  const metodos = useMetodosDePago();
  const formas = useFormasDePago();
  const siguienteNumero = useSiguienteNumeroFactura("I");
  const facturasDelAnunciante = useFacturasDelAnunciante(orden?.anunciante_id);
  const { useList } = useConstantes();
  const usosCfdi = useList({ grupo: "UsoCFDI", activo: true, size: 100 });
  // ADR-223: mismo patrón sin FK que `usosCfdi` — el combo sugiere desde
  // `ConstantesSistema`, la base no valida la relación.
  const clavesProdServ = useList({ grupo: "ClaveProdServ", activo: true, size: 100 });
  const clavesUnidad = useList({ grupo: "ClaveUnidad", activo: true, size: 100 });
  const monedas = useList({ grupo: "MonedaSAT", activo: true, size: 100 });

  const {
    register,
    control,
    handleSubmit,
    setValue,
    getValues,
    setError,
    trigger,
    watch,
    formState: { errors },
  } = useForm<Valores>({
    resolver: zodResolver(schema),
    defaultValues: {
      orden_id: orden?.orden_id ?? "",
      numero_pedido: orden?.numero_orden_cliente ?? "",
      razon_social_facturacion: orden?.receptor_razon_social ?? "",
      rfc_facturacion: orden?.receptor_rfc ?? "",
      direccion_facturacion: orden?.receptor_direccion ?? "",
      uso_cfdi: orden?.receptor_uso_cfdi_default ?? "",
      descripcion_factura: descripcionSugerida(ordenesMultiples ?? (orden ? [orden] : [])),
      observaciones_factura: observacionesSugeridas(ordenesMultiples ?? (orden ? [orden] : [])),
      fecha_factura: hoy(),
      facturas_relacionadas_ids: [],
    },
  });

  // Precarga "Número de factura" con la sugerencia FSOIR (ADR-295, petición del
  // usuario) SOLO si el usuario no había escrito nada todavía — nunca pisa lo que ya
  // esté tecleando. Si quiere usar FMEX en vez de la sugerencia, lo escribe a mano.
  useEffect(() => {
    if (siguienteNumero.data && !getValues("numero_factura")) {
      setValue("numero_factura", siguienteNumero.data);
    }
  }, [siguienteNumero.data, getValues, setValue]);

  const ordenId = watch("orden_id");
  const facturasRelacionadasIds = watch("facturas_relacionadas_ids");

  // Validación en vivo del número de factura: formato al teclear (onChange, vía
  // `trigger` sobre el propio campo) y, aparte, duplicado al perder el foco (onBlur).
  // El duplicado se anuncia con `setError(..., {type:"manual"})` en el MISMO lugar que
  // el error de formato — un `trigger` posterior (el próximo keystroke) lo reemplaza
  // solo, sin tener que limpiarlo a mano.
  const [verificandoNumero, setVerificandoNumero] = useState(false);
  const onBlurNumeroFactura = async (e: FocusEvent<HTMLInputElement>) => {
    const valor = e.target.value.trim();
    if (!valor || !NUMERO_FACTURA_REGEX.test(valor)) return; // el error de formato ya se ve
    setVerificandoNumero(true);
    try {
      const existe = await facturaClienteApi.existeNumeroFactura(valor);
      if (existe) {
        setError("numero_factura", {
          type: "manual",
          message: `Ya existe una factura con el número «${valor.toUpperCase()}». Captura uno distinto.`,
        });
      }
    } catch {
      // Verificación best-effort: si falla (red, etc.) no se bloquea al usuario — el
      // alta lo vuelve a validar igual al guardar.
    } finally {
      setVerificandoNumero(false);
    }
  };

  // IVA y total son PREVISUALIZACIÓN: los calcula el servicio sobre el subtotal heredado.
  // Con varias órdenes el subtotal es la SUMA, igual que hará el backend.
  const incluidas = ordenesMultiples ?? (orden ? [orden] : []);
  const subtotal = incluidas.reduce((suma, o) => suma + Number(o.subtotal), 0);
  const iva = subtotal * 0.16;
  const total = subtotal + iva;

  return (
    <form
      onSubmit={handleSubmit(({ orden_id, numero_factura, ...resto }) =>
        // La API recibe `ordenes_ids` (ADR-064): en facturación múltiple van todas las
        // órdenes marcadas; si no, la única elegida en el combo o traída de la bandeja.
        onSubmit({
          ...resto,
          numero_factura: numero_factura.toUpperCase(),
          ordenes_ids: ordenesMultiples
            ? ordenesMultiples.map((o) => o.orden_id)
            : [orden_id],
          // Fijo (petición del usuario, bug real: el catálogo TipoComprobante trae más
          // claves activas que "I" — p.ej. "E" de Nota de Crédito — y este formulario
          // SIEMPRE manda ordenes_ids no vacío, así que cualquier otro valor viola la
          // regla del backend "una Nota de Crédito no factura órdenes". Una factura
          // creada desde una o varias órdenes siempre es de Ingreso; la Nota de
          // Crédito se da de alta aparte, sin orden, desde `NotaCreditoForm.tsx`
          // (mismo criterio: ahí "E" también va fijo, nunca se ofrece a elegir).
          tipo_comprobante: "I",
        } as FacturaClienteCreate),
      )}
      style={{ maxWidth: 900 }}
    >
      <SavingOverlay visible={!!submitting} />

      {orden && (
        <div className="heredado-block">
          <div className="heredado-title">
            {ordenesMultiples
              ? `Datos heredados de ${ordenesMultiples.length} órdenes`
              : "Datos heredados de la orden"}
          </div>
          <div className="heredado-grid">
            <div className="heredado-row">
              <span className="heredado-lbl">
                {ordenesMultiples ? "Órdenes origen" : "Orden origen"}
              </span>
              <span className="heredado-val mono">
                {incluidas.map((o) => o.folio_orden).join(", ")}
              </span>
            </div>
            <div className="heredado-row">
              <span className="heredado-lbl">Pedido</span>
              <span className="heredado-val mono">
                {incluidas.map((o) => o.numero_orden_cliente).join(", ")}
              </span>
            </div>
            <div className="heredado-row">
              <span className="heredado-lbl">Empresa emisora</span>
              <span className="heredado-val">{oGuion(orden.empresa_emisora)}</span>
            </div>
            <div className="heredado-row">
              <span className="heredado-lbl">Vendedor</span>
              <span className="heredado-val">{oGuion(orden.vendedor)}</span>
            </div>
            <div className="heredado-row">
              <span className="heredado-lbl">Período transmisión</span>
              <span className="heredado-val mono">
                {/* Con varias órdenes el periodo ABARCA de la más temprana a la más
                    tardía: es lo que calculará el servicio. Las fechas son ISO, así que
                    ordenarlas como texto es correcto. */}
                {fmtFecha(incluidas.map((o) => o.fecha_inicio_campania).sort()[0])} →{" "}
                {fmtFecha(incluidas.map((o) => o.fecha_fin_campania).sort().slice(-1)[0])}
              </span>
            </div>
            <div className="heredado-row">
              <span className="heredado-lbl">
                {ordenesMultiples ? "Subtotal sumado" : "Subtotal"}
              </span>
              <span className="heredado-val mono">{fmtMoneda(String(subtotal))}</span>
            </div>
          </div>
        </div>
      )}

      {/* ── Identificación ── */}
      <div className="form-card">
        <div className="form-card-title">Identificación de la factura</div>

        {!orden && (
          <>
            <div className="fl fl-required">Orden a facturar</div>
            <SearchableSelect
              value={ordenId ?? ""}
              onChange={(v) => setValue("orden_id", v, { shouldValidate: true })}
              placeholder={ordenes.isLoading ? "Cargando órdenes…" : "Busca por folio o número…"}
              options={(ordenes.data ?? []).map((o) => ({
                value: o.orden_id,
                label: `${o.folio_orden} · ${o.numero_orden_cliente}`,
              }))}
            />
            {!ordenes.isLoading && (ordenes.data?.length ?? 0) === 0 && (
              <div className="fe">No hay órdenes cerradas pendientes de facturar.</div>
            )}
            {errors.orden_id && <div className="fe">{errors.orden_id.message}</div>}
          </>
        )}

        <div className="r2">
          <div>
            <div className="fl fl-required">Número de factura</div>
            <input
              className="fi mono"
              placeholder="Ej. FMEX-001246"
              {...register("numero_factura", {
                onChange: () => trigger("numero_factura"),
                onBlur: onBlurNumeroFactura,
              })}
            />
            {verificandoNumero && (
              <div className="fv muted" style={{ fontSize: 11, marginTop: -6 }}>
                Verificando…
              </div>
            )}
            {errors.numero_factura && <div className="fe">{errors.numero_factura.message}</div>}
          </div>
          <div>
            <div className="fl">Número de pedido</div>
            <input className="fi mono" {...register("numero_pedido")} />
          </div>
        </div>
        <div className="fl">Referencia adicional</div>
        <input
          className="fi"
          placeholder="Referencia para reconciliación con cliente"
          {...register("referencia_adicional")}
        />

        <div className="fl">Factura relacionada (si aplica)</div>
        <MultiSearchableSelect
          value={facturasRelacionadasIds ?? []}
          onChange={(v) => setValue("facturas_relacionadas_ids", v)}
          disabled={!orden}
          placeholder={
            !orden
              ? "Elige primero la orden a facturar…"
              : facturasDelAnunciante.isLoading
                ? "Cargando facturas del anunciante…"
                : "Busca por número de factura…"
          }
          emptyResultsLabel="Este anunciante no tiene otras facturas."
          options={(facturasDelAnunciante.data?.items ?? []).map((f) => ({
            value: f.factura_id,
            label: `${f.numero_factura} · ${ESTADO_FACTURACION_LABEL[f.estado_facturacion]}`,
          }))}
        />
      </div>

      {/* ── Receptor ── */}
      <div className="form-card">
        <div className="form-card-title">Receptor de la factura</div>
        {orden && (
          <div className="receptor-nota">
            {orden.facturacion_directa_cliente || !orden.agencia
              ? `Facturación directa al cliente — la factura va a ${orden.anunciante}.`
              : `Vía agencia — la factura va a la agencia ${orden.agencia}.`}
          </div>
        )}
        <div className="fl fl-required">
          Razón social <FieldTag origin="heredado" />
        </div>
        <input className="fi" {...register("razon_social_facturacion")} />
        {errors.razon_social_facturacion && (
          <div className="fe">{errors.razon_social_facturacion.message}</div>
        )}
        <div className="r2">
          <div>
            <div className="fl fl-required">RFC</div>
            <input className="fi mono" maxLength={13} {...register("rfc_facturacion")} />
            {errors.rfc_facturacion && <div className="fe">{errors.rfc_facturacion.message}</div>}
          </div>
          <div />
        </div>
        <div className="fl">Dirección</div>
        <textarea className="ftxt" {...register("direccion_facturacion")} />

        <div className="fl">Uso de CFDI</div>
        <Controller
          control={control}
          name="uso_cfdi"
          render={({ field }) => (
            <SearchableSelect
              value={field.value ?? ""}
              onChange={field.onChange}
              emptyOptionLabel="— Sin capturar —"
              options={(usosCfdi.data?.items ?? []).map((c) => ({ value: c.clave, label: `${c.clave} · ${c.descripcion}` }))}
            />
          )}
        />
        {errors.uso_cfdi && <div className="fe">{errors.uso_cfdi.message}</div>}
      </div>

      {/* ── Concepto ── */}
      <div className="form-card">
        <div className="form-card-title">Concepto y observaciones</div>
        <div className="fl fl-required">
          Descripción del servicio (aparece en el cuerpo de la factura)
        </div>
        <textarea
          className="ftxt"
          style={{ minHeight: 80 }}
          {...register("descripcion_factura")}
        />
        {errors.descripcion_factura && (
          <div className="fe">{errors.descripcion_factura.message}</div>
        )}
        <div className="fl">Observaciones adicionales</div>
        <textarea
          className="ftxt"
          placeholder="Notas que aparecen en la factura…"
          {...register("observaciones_factura")}
        />
        {/* Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): nota
            capturada en el Cierre (F1) — se muestra, no se edita aquí. */}
        <div className="fl">
          Notas a Facturación <FieldTag origin="heredado" />
        </div>
        <div className="fv" style={{ whiteSpace: "pre-wrap" }}>
          {orden?.notas_facturacion || <span className="muted">— Sin notas —</span>}
        </div>
      </div>

      {/* ── Montos ── */}
      <div className="form-card">
        <div className="form-card-title">Montos</div>
        <div className="r3">
          <div>
            <div className="fl">
              Subtotal <FieldTag origin="heredado" />
            </div>
            {/* Solo lectura: es la base de los calculados y viene de la orden. Editarlo
                rompería la correspondencia con lo que F1 cerró. */}
            <div className="fv mono big">{fmtMoneda(orden?.subtotal ?? null)}</div>
          </div>
          <div>
            <div className="fl">
              IVA <FieldTag origin="calculado" />
            </div>
            <div className="fv mono big">{fmtMoneda(String(iva))}</div>
          </div>
          <div>
            <div className="fl">
              Total <FieldTag origin="calculado" />
            </div>
            <div className="fv mono big" style={{ color: "var(--blue-text)" }}>
              {fmtMoneda(String(total))}
            </div>
          </div>
        </div>
      </div>

      {/* ── Configuración contable ── */}
      <div className="form-card">
        <div className="form-card-title">Configuración contable</div>
        <div className="fl fl-required">
          Cuenta contable <FieldTag origin="catalogo" />
        </div>
        <Controller
          control={control}
          name="cuenta_contable_id"
          render={({ field }) => (
            <SearchableSelect
              value={field.value}
              onChange={field.onChange}
              options={(cuentas.data ?? []).map((c) => ({ value: c.id, label: c.etiqueta }))}
            />
          )}
        />
        {errors.cuenta_contable_id && <div className="fe">{errors.cuenta_contable_id.message}</div>}

        <div className="fl fl-required">
          Método de pago <FieldTag origin="catalogo" />
        </div>
        {/* Se guarda la CLAVE, no un FK: MetodoPago vive en ConstantesSistema. */}
        <select className="fsel" {...register("metodo_pago_clave")}>
          <option value="">— Selecciona —</option>
          {(metodos.data ?? []).map((m) => (
            <option key={m.id} value={m.id}>
              {m.etiqueta}
            </option>
          ))}
        </select>
        {errors.metodo_pago_clave && <div className="fe">{errors.metodo_pago_clave.message}</div>}

        <div className="fl fl-required">
          Forma de pago <FieldTag origin="catalogo" />
        </div>
        {/* Se guarda la CLAVE, no un FK: FormaPago vive en ConstantesSistema. */}
        <select className="fsel" {...register("forma_pago_clave")}>
          <option value="">— Selecciona —</option>
          {(formas.data ?? []).map((f) => (
            <option key={f.id} value={f.id}>
              {f.etiqueta}
            </option>
          ))}
        </select>
        {errors.forma_pago_clave && <div className="fe">{errors.forma_pago_clave.message}</div>}

        {/* ADR-223 (petición del usuario): 4 claves fiscales más que el timbrador exige
            — mismo patrón sin FK que Método/Forma de pago arriba. */}
        <div className="fl fl-required">
          Clave del producto o servicio <FieldTag origin="catalogo" />
        </div>
        <Controller
          control={control}
          name="clave_prod_serv"
          render={({ field }) => (
            <SearchableSelect
              value={field.value}
              onChange={field.onChange}
              options={(clavesProdServ.data?.items ?? []).map((c) => ({ value: c.clave, label: `${c.clave} · ${c.descripcion}` }))}
            />
          )}
        />
        {errors.clave_prod_serv && <div className="fe">{errors.clave_prod_serv.message}</div>}

        <div className="fl fl-required">
          Clave de unidad <FieldTag origin="catalogo" />
        </div>
        <Controller
          control={control}
          name="clave_unidad"
          render={({ field }) => (
            <SearchableSelect
              value={field.value}
              onChange={field.onChange}
              options={(clavesUnidad.data?.items ?? []).map((c) => ({ value: c.clave, label: `${c.clave} · ${c.descripcion}` }))}
            />
          )}
        />
        {errors.clave_unidad && <div className="fe">{errors.clave_unidad.message}</div>}

        <div className="fl fl-required">
          Moneda <FieldTag origin="catalogo" />
        </div>
        <select className="fsel" {...register("moneda_sat")}>
          <option value="">— Selecciona —</option>
          {(monedas.data?.items ?? []).map((c) => (
            <option key={c.clave} value={c.clave}>
              {c.clave} · {c.descripcion}
            </option>
          ))}
        </select>
        {errors.moneda_sat && <div className="fe">{errors.moneda_sat.message}</div>}

        <div className="fl">Información cuenta de pago (aparece en factura)</div>
        <textarea
          className="ftxt"
          placeholder="Ej. BBVA · CLABE 012180001234567890 · Titular…"
          {...register("info_cuenta_pago")}
        />
      </div>

      {/* ── Fechas ── */}
      <div className="form-card">
        <div className="form-card-title">Fechas</div>
        <div className="r2">
          <div>
            <div className="fl fl-required">Fecha de la factura</div>
            <Controller
              control={control}
              name="fecha_factura"
              render={({ field }) => <DateInput value={field.value} onChange={field.onChange} />}
            />
            {errors.fecha_factura && <div className="fe">{errors.fecha_factura.message}</div>}
          </div>
          <div>
            <div className="fl">Fecha de entrega</div>
            <div className="fv muted" style={{ fontSize: 12 }}>
              Se registra al marcar la factura como entregada.
            </div>
          </div>
        </div>
      </div>

      {submitError && <div className="state-msg error">{submitError}</div>}

      <div className="df">
        <button type="button" className="btn btn-sm" onClick={onCancel} disabled={submitting}>
          Cancelar
        </button>
        <button type="submit" className="btn btn-sm btn-primary" disabled={submitting}>
          Crear factura (preparada)
        </button>
      </div>
    </form>
  );
}
