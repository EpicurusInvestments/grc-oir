/** Panel de detalle de OrdenEstacion: datos heredados de la OC, estación/plaza/afiliado,
 * tabla de `periodo_transmision`, desglose económico completo (OIR/emisora) y comparación
 * de `precio_spot` contra la tarifa de referencia (catálogo de Tarifas, por estación).
 */

import { useEffect, useState } from "react";

import { contactoAfiliadoApi } from "@/modules/catalogos/afiliado/api";
import { contactoAnuncianteApi } from "@/modules/catalogos/anunciante/api";
import { ApiRequestError } from "@/shared/lib/apiClient";

import type { HistorialCambio } from "@/shared/types";

import {
  descargarEmlOrdenTransmisionApi,
  listarAudiosOrdenEstacionApi,
  listarEnviosCorreoOrdenEstacionApi,
  listarHistorialTarifaOrdenEstacionApi,
} from "../../adapters/escrituraApi";
import { logEnvioCorreoFromApi, ordenEstacionAudioFromApi } from "../../adapters/fromApi";
import { previsualizarPdfOrdenEstacion, type TipoPdfOrdenEstacion } from "../../adapters/pdfsApi";
import { EstadoOIBadge } from "../../components/EstadoBadge";
import { agruparPorFecha } from "../../components/PeriodoTransmisionGrid";
import { FROZEN_STATES, IVA_RATE } from "../../constants";
import { diaDeSemana, fmtFecha, fmtFolio, fmtMonto, oGuion } from "../../format";
import { findAfiliado, findAnunciante, findEstacion, findPlaza, tarifaReferencia } from "../../state/catalogosCache";
import { oiImporte, oiTotalSpots } from "../../state/selectors";
import type { Incidencia, LogEnvioCorreo, OrdenCliente, OrdenEstacion, OrdenEstacionAudio } from "../../types";
import { MaterialATransmitir } from "./MaterialATransmitir";

// Pendientes 1812 (petición del usuario, 2026-12-23): `campo` en `LogCambioParametro`
// es el nombre interno de la bitácora — esta tabla mezcla divergencias de tarifa
// (ADR-102) con cambios de fecha/material capturados en Reales (`avanzar_reales`).
const CAMPO_LABEL: Record<string, string> = {
  precio_spot: "Tarifa",
  fecha_transmision_real: "Fecha de transmisión",
  hora_transmision_real: "Horario de transmisión",
  material_transmitido_real: "Material transmitido",
};

interface OrdenEstacionDetailPanelProps {
  oe: OrdenEstacion;
  oc: OrdenCliente | undefined;
  incidencias: Incidencia[];
  onVerOC: () => void;
  onEditar: () => void;
  onCapturarReales: () => void;
  onVerVerificacion: () => void;
}

export function OrdenEstacionDetailPanel({
  oe,
  oc,
  incidencias,
  onVerOC,
  onEditar,
  onCapturarReales,
  onVerVerificacion,
}: OrdenEstacionDetailPanelProps) {
  const estacion = findEstacion(oe.estacion_id);
  const afiliado = estacion ? findAfiliado(estacion.afiliado_id) : undefined;
  const anunciante = findAnunciante(oe.anunciante_id);
  const plaza = findPlaza(oe.plaza_id);

  const totalSpots = oiTotalSpots(oe);
  const importe = oiImporte(oe);
  const importeOIR = (importe * (oe.porcentaje_participacion_oir || 0)) / 100;
  const ivaOIR = importeOIR * IVA_RATE;
  const totalOIR = importeOIR + ivaOIR;
  const importeEmisora = importe - importeOIR;
  const ivaEmisora = importeEmisora * IVA_RATE;
  const totalEmisora = importeEmisora + ivaEmisora;

  // ADR-106: la duración es propia de la OE, ya no heredada de la OC.
  // ADR-158: ya no filtra por tipo de señal — se retiró de TarifaPlaza.
  // ADR-169: sin duración capturada (producto sin duración real en el catálogo) no hay
  // nada que buscar, igual que el backend (`_tarifa_sugerida`).
  const tarRef =
    estacion && oe.duracion_spot
      ? tarifaReferencia(estacion.id, oe.duracion_spot, oe.producto_tarifa ?? undefined, oe.anunciante_id)
      : undefined;
  const tarifaRefNeta = tarRef ? tarRef.tarifa_bruta * (1 - tarRef.descuento_pct / 100) : null;
  const desvioPct = tarifaRefNeta && tarifaRefNeta > 0 ? (oe.precio_spot / tarifaRefNeta - 1) * 100 : null;

  const incidenciasDeLaOE = incidencias.filter((i) => i.orden_interna_id === oe.id);

  // ADR-105/ADR-120/ADR-126: historial de correos generados (".eml") — se recarga al
  // cambiar de OE. El último generado se muestra por-tipo dentro de cada `FilaPdf`
  // (mismo `tipoPdf` que ese botón).
  const [envios, setEnvios] = useState<LogEnvioCorreo[]>([]);
  useEffect(() => {
    let cancelado = false;
    listarEnviosCorreoOrdenEstacionApi(oe.id)
      .then((dtos) => {
        if (!cancelado) setEnvios(dtos.map(logEnvioCorreoFromApi));
      })
      .catch(() => {});
    return () => {
      cancelado = true;
    };
  }, [oe.id]);

  // ADR-161 (petición del usuario): "hice un cambio en la tarifa y me pidió el
  // motivo... al guardar no se registró en el detalle ningún log" — el backend SÍ lo
  // registraba (`GET .../historial-tarifa`, mismo mecanismo que el historial de
  // Tarifas), pero este panel nunca lo pedía ni lo mostraba.
  const [historialTarifa, setHistorialTarifa] = useState<HistorialCambio[]>([]);
  useEffect(() => {
    let cancelado = false;
    listarHistorialTarifaOrdenEstacionApi(oe.id)
      .then((dtos) => {
        if (!cancelado) setHistorialTarifa(dtos);
      })
      .catch(() => {});
    return () => {
      cancelado = true;
    };
  }, [oe.id]);

  // ADR-120/ADR-140/ADR-145: "Abrir correo" se deshabilita si el lado que corresponde a
  // ese tipo de PDF no tiene ningún contacto ACTIVO con correo cargado — el backend
  // necesita al menos un destinatario para armar el `.eml` (400 si no hay ninguno), así
  // que se avisa antes de intentar. Servicio/Reales dependen del ANUNCIANTE
  // (`ContactoAnunciante`); Programados depende del AFILIADO (`ContactoAfiliado`).
  const [hayContactosAfiliado, setHayContactosAfiliado] = useState(false);
  useEffect(() => {
    let cancelado = false;
    if (!afiliado) {
      setHayContactosAfiliado(false);
      return;
    }
    contactoAfiliadoApi
      .listPorAfiliado(afiliado.id, { activo: true, size: 100 })
      .then((page) => {
        if (!cancelado) {
          setHayContactosAfiliado(page.items.some((c) => (c.email_contacto ?? "").trim() !== ""));
        }
      })
      .catch(() => {
        if (!cancelado) setHayContactosAfiliado(false);
      });
    return () => {
      cancelado = true;
    };
  }, [afiliado]);

  const [hayContactosAnunciante, setHayContactosAnunciante] = useState(false);
  useEffect(() => {
    let cancelado = false;
    if (!anunciante) {
      setHayContactosAnunciante(false);
      return;
    }
    contactoAnuncianteApi
      .listPorAnunciante(anunciante.id, { activo: true, size: 100 })
      .then((page) => {
        if (!cancelado) {
          setHayContactosAnunciante(page.items.some((c) => (c.email_contacto ?? "").trim() !== ""));
        }
      })
      .catch(() => {
        if (!cancelado) setHayContactosAnunciante(false);
      });
    return () => {
      cancelado = true;
    };
  }, [anunciante]);

  // ADR-103 (corrección): "Material a Transmitir" vive aquí, en el detalle — igual que
  // los PDFs — para que se pueda subir/descargar/quitar audio sin tener que entrar a
  // "Editar" primero. Se recarga al cambiar de OE.
  const [audios, setAudios] = useState<OrdenEstacionAudio[]>([]);
  useEffect(() => {
    let cancelado = false;
    listarAudiosOrdenEstacionApi(oe.id).then((dtos) => {
      if (!cancelado) setAudios(dtos.map(ordenEstacionAudioFromApi));
    });
    return () => {
      cancelado = true;
    };
  }, [oe.id]);

  return (
    <>
      <div className="dh">
        <div className="dh-row">
          <div>
            <div className="dh-name">{fmtFolio(oe.folio_orden_interna)}</div>
            <div className="dh-sub">
              <EstadoOIBadge estatus={oe.estatus} />
              {estacion && <span className="badge b-blue">{descripcionEstacion(estacion)}</span>}
            </div>
          </div>
          {/* Corrige errores de captura: el backend real solo lo permite en
              'borrador'/'asignada' (spec), que en este vocabulario v5 caen ambos en
              "asignada_afiliado" — el único sub-estado antes de empezar a transmitir. */}
          {oe.estatus === "asignada_afiliado" && (
            <button type="button" className="btn btn-sm" onClick={onEditar}>
              Editar
            </button>
          )}
        </div>
      </div>

      <div className="db">
        <div className="sec">Datos heredados de la Orden de Servicio</div>
        {oc ? (
          <div className="rel-item" onClick={onVerOC} style={{ cursor: "pointer" }}>
            <div>
              <div className="rel-name">{fmtFolio(oc.folio_orden)}</div>
              <div className="rel-sub">{oc.producto}</div>
            </div>
            <span className="fv link">Ver OC →</span>
          </div>
        ) : (
          <div className="fv muted">La Orden de Servicio ya no existe.</div>
        )}

        <div className="sec">Estación / plaza / afiliado</div>
        <div className="r2">
          <div>
            <div className="fl">Estación</div>
            <div className="fv">{estacion ? descripcionEstacion(estacion) : "—"}</div>
          </div>
          <div>
            <div className="fl">Plaza</div>
            <div className="fv">{plaza?.nombre_plaza ?? "—"}</div>
          </div>
        </div>
        <div className="fl">Afiliado</div>
        <div className="fv">{afiliado?.nombre_afiliado ?? "—"}</div>

        <div className="sec">Periodo de transmisión</div>
        <table className="cat-table" style={{ fontSize: 12 }}>
          <thead>
            <tr>
              <th className="td-center">Día</th>
              <th className="td-center">Fecha</th>
              <th className="td-center">Horario</th>
              <th className="td-center">Spots</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {/* ADR-196 (corrige un bug real): antes mostraba `oe.periodo_transmision`
                SIN agrupar — 1 renglón por SPOT (hora_inicio/hora_termino distintos
                por fila), en vez de 1 renglón por FECHA como ya hace la grid de edición
                (ADR-185). Reusa `agruparPorFecha` para que el detalle de solo lectura
                se vea igual que la pantalla de captura. */}
            {agruparPorFecha(oe.periodo_transmision).map((grupo) => (
              <tr key={grupo.fecha} style={grupo.cancelada ? { opacity: 0.55 } : undefined}>
                <td className="td-2 td-center" style={{ fontSize: 11 }}>
                  {diaDeSemana(grupo.fecha)}
                </td>
                <td className="td-mono td-center">{fmtFecha(grupo.fecha)}</td>
                <td className="td-mono td-center">
                  {grupo.horaInicio}–{grupo.horaFin}
                </td>
                <td className="td-center td-mono">{grupo.spots}</td>
                <td className="td-center" style={{ fontSize: 11, color: "var(--red-text)", fontWeight: 600 }}>
                  {grupo.cancelada ? "Cancelado" : ""}
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <td colSpan={3} style={{ textAlign: "right", fontWeight: 600, fontSize: 11, padding: "8px 16px" }}>
                Total
              </td>
              <td className="td-center" style={{ fontFamily: "var(--mono)", fontWeight: 600 }}>
                {totalSpots}
              </td>
              <td />
            </tr>
          </tfoot>
        </table>

        <div className="sec">Desglose económico</div>
        <div className="r2">
          <div>
            <div className="fl">Producto</div>
            <div className="fv">{oe.producto_tarifa ?? "—"}</div>
          </div>
          <div>
            <div className="fl">Duración</div>
            <div className="fv">{oe.duracion_spot ?? "—"}</div>
          </div>
        </div>
        {/* Pendientes 1812 (petición del usuario, 2026-12-23): antes solo mostraba
            "Tarifa por spot" (en realidad el COSTO, `precio_spot`) sin dejar ver la
            tarifa VENTA (`precio_unitario_cliente`) en ningún lado de este panel — ya
            existían ambas en el formulario de edición ("Cálculos Venta"/"Cálculos
            Costo"), pero no en este detalle de solo lectura. */}
        <div className="r2">
          <div>
            <div className="fl">Tarifa venta</div>
            <div className="fv mono">{fmtMonto(oe.precio_unitario_cliente)}</div>
          </div>
          <div>
            <div className="fl">Tarifa costo</div>
            <div className="fv mono">{fmtMonto(oe.precio_spot)}</div>
          </div>
        </div>
        <div className="fl">Importe (spots × tarifa costo)</div>
        <div className="fv mono" style={{ fontSize: 16, fontWeight: 600 }}>
          {fmtMonto(importe)}
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginBottom: 11 }}>
          <div style={{ background: "var(--purple-bg)", borderRadius: "var(--r)", padding: "9px 11px" }}>
            <div style={{ fontSize: 10, fontWeight: 600, color: "var(--purple-text)", textTransform: "uppercase", marginBottom: 6 }}>
              OIR (margen)
            </div>
            <Linea label="Importe" valor={importeOIR} />
            <Linea label="IVA" valor={ivaOIR} />
            <Linea label="Total" valor={totalOIR} fuerte />
          </div>
          <div style={{ background: "var(--surface2)", borderRadius: "var(--r)", padding: "9px 11px" }}>
            <div style={{ fontSize: 10, fontWeight: 600, color: "var(--text2)", textTransform: "uppercase", marginBottom: 6 }}>Afiliado</div>
            <Linea label="Importe" valor={importeEmisora} />
            <Linea label="IVA" valor={ivaEmisora} />
            <Linea label="Total" valor={totalEmisora} fuerte />
          </div>
        </div>

        {tarifaRefNeta != null && desvioPct != null && (
          <div className="fv muted" style={{ fontSize: 11, marginTop: -6 }}>
            Tarifa de referencia (catálogo, {estacion?.tipo_senal.toUpperCase()}): {fmtMonto(tarifaRefNeta)} ·{" "}
            <span style={{ color: desvioPct >= 0 ? "var(--green-text)" : "var(--red-text)", fontWeight: 600 }}>
              {desvioPct >= 0 ? "+" : ""}
              {desvioPct.toFixed(1)}% vs. catálogo
            </span>
          </div>
        )}

        {historialTarifa.length > 0 && (
          <>
            {/* Pendientes 1812 (petición del usuario, 2026-12-23): esta lista ya no es
                solo de tarifa — "Capturar Reales" también audita aquí el cambio de
                fecha/material de un día (mismo mecanismo, ver `avanzar_reales`).
                `CAMPO_LABEL` distingue cada tipo frente al resto. */}
            <div className="sec">Historial de cambios</div>
            {historialTarifa.map((h) => (
              <div className="rel-item" key={h.log_cambio_parametro_id}>
                <div>
                  <div className="rel-name">
                    <span className="muted" style={{ fontWeight: 400 }}>{CAMPO_LABEL[h.campo] ?? h.campo}:</span>{" "}
                    {oGuion(h.valor_anterior)} → <span className="mono">{oGuion(h.valor_nuevo)}</span>
                  </div>
                  <div className="rel-sub">
                    {fmtFechaHora(h.fecha_cambio)} · {h.usuario}
                    {h.motivo_cambio ? ` · ${h.motivo_cambio}` : ""}
                  </div>
                </div>
              </div>
            ))}
          </>
        )}

        {oe.observaciones_estacion && (
          <>
            <div className="sec">Observaciones</div>
            <div className="fv muted">{oGuion(oe.observaciones_estacion)}</div>
          </>
        )}

        {incidenciasDeLaOE.length > 0 && (
          <>
            <div className="sec">Incidencias</div>
            {incidenciasDeLaOE.map((i) => (
              <div key={i.id} className="fv" style={{ fontSize: 12, marginBottom: 8 }}>
                <span className={`badge ${i.tipo === "bonificacion" ? "b-teal" : "b-red"}`}>{i.tipo}</span>{" "}
                <span style={{ color: "var(--text2)" }}>
                  {fmtFecha(i.fecha_transmision)} · {i.spots_asignados} → {i.spots_reales} spots · {fmtMonto(i.monto_ajuste)}
                </span>
                <div className="muted" style={{ fontSize: 11, marginTop: 2 }}>
                  {i.nota_excepcion}
                </div>
              </div>
            ))}
          </>
        )}

        {/* ADR-211/ADR-213 (petición del usuario): en el detalle ya no se permite subir
            ni quitar material — solo ver/descargar; para eso hay que entrar a "Editar". */}
        <MaterialATransmitir
          ordenEstacionId={oe.id}
          audios={audios}
          onAudiosChange={setAudios}
          permitirSubir={false}
          permitirQuitar={false}
        />
      </div>

      <div className="df" style={{ flexWrap: "wrap" }}>
        {/* ADR-135 (petición del usuario): esta sección (los 3 PDF + su historial de
            envío) ya NO puede crecer libremente — antes, entre más PDFs con "Enviado
            a..." acumulaban, más le quitaba espacio al `.db` de arriba (flex:1), que se
            veía apachurrado. Con un `maxHeight` + scroll propio, `.df` queda con una
            altura acotada y `.db` recupera todo su espacio. */}
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 8,
            marginRight: "auto",
            maxHeight: 190,
            overflowY: "auto",
            paddingRight: 4,
          }}
        >
          <FilaPdf
            oe={oe}
            tipo="servicio"
            etiqueta="PDF #1 · Orden de servicio"
            hayContactos={hayContactosAnunciante}
            envios={envios}
          />
          {/* ADR-121: ya no gateado por sub-estado — los horarios "programados" se
              capturan desde el alta (2.2 ya no es un paso manual separado). */}
          <FilaPdf
            oe={oe}
            tipo="programados"
            etiqueta="PDF #2 · Programados"
            hayContactos={hayContactosAfiliado}
            envios={envios}
          />
          {oe.estatus === "reales_conciliados" && (
            <FilaPdf
              oe={oe}
              tipo="reales"
              etiqueta="PDF #3 · Reales"
              hayContactos={hayContactosAnunciante}
              envios={envios}
            />
          )}
        </div>
        {/* ADR-121: "Capturar Programados" (2.2) ya no es un paso manual — se salta
            directo a "Capturar Reales" desde "asignada_afiliado" (los datos que 2.2
            capturaba ya se capturan desde el alta). Pendientes 1812 (petición del
            usuario, 2026-12-23): mientras la OT no esté cerrada, el mismo botón se
            reetiqueta "Editar Reales" en `programados_conciliados` — ya no es la
            primera captura, es volver a entrar a ajustar antes de "Avanzar a 2.3"
            (que sigue cerrando la OT exactamente igual que hoy). */}
        {oe.estatus === "asignada_afiliado" && (
          <button type="button" className="btn btn-sm btn-teal" onClick={onCapturarReales}>
            → Capturar reales (2.3)
          </button>
        )}
        {oe.estatus === "programados_conciliados" && (
          <button type="button" className="btn btn-sm btn-teal" onClick={onCapturarReales}>
            ✎ Editar Reales
          </button>
        )}
        {/* Pendientes 1812 (petición del usuario, 2026-12-23): la OT ya avanzó a 2.3
            (`reales_conciliados`, "cerrada" en backend) pero eso ya NO es terminal — se
            puede seguir editando la captura de Reales mientras la ORDEN (OC) no se haya
            cerrado (`FROZEN_STATES`, mismo corte que usa el resto de la pantalla). Solo
            cuando la OC cierra se quita "Editar Reales" y queda nada más la vista de
            solo lectura. */}
        {oe.estatus === "reales_conciliados" && !(oc && FROZEN_STATES.includes(oc.estatus_orden)) && (
          <button type="button" className="btn btn-sm btn-teal" onClick={onCapturarReales}>
            ✎ Editar Reales
          </button>
        )}
        {oe.estatus === "reales_conciliados" && (
          <button type="button" className="btn btn-sm" onClick={onVerVerificacion}>
            Ver verificación →
          </button>
        )}
      </div>
    </>
  );
}

/** ADR-120/ADR-145: al hacer clic en un PDF, en vez de abrirlo directo se propone
 * "Imprimir" (abre el PDF, como antes — el propio visor nativo del navegador ya trae su
 * botón de imprimir) o "Abrir correo" (arma un `.eml` con el PDF + Material a Transmitir
 * ya adjuntos, que el usuario abre y envía desde su propio cliente de correo). "Abrir
 * correo" se deshabilita si el lado que le toca a este tipo de PDF (afiliado o
 * anunciante, ADR-140) no tiene ningún contacto activo con correo cargado. */
function FilaPdf({
  oe,
  tipo,
  etiqueta,
  hayContactos,
  envios,
}: {
  oe: OrdenEstacion;
  tipo: TipoPdfOrdenEstacion;
  etiqueta: string;
  hayContactos: boolean;
  envios: LogEnvioCorreo[];
}) {
  const [abierto, setAbierto] = useState(false);
  const [abriendoCorreo, setAbriendoCorreo] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // ADR-126: el bundle ahora manda el PDF de ESTE botón, así que el último `.eml`
  // generado se filtra por el mismo `tipoPdf` (ya no por el valor fijo "orden_transmision").
  const ultimoEnvio = envios.find((e) => e.tipoPdf === tipo && e.exitoso);
  // ADR-140: el mensaje de "sin contactos" depende de a quién le toca este tipo de PDF
  // (Servicio/Reales → anunciante; Programados → afiliado).
  const sinContactosMensaje =
    tipo === "programados"
      ? "El afiliado no tiene contactos activos con correo cargado."
      : "El anunciante no tiene contactos activos con correo cargado.";
  // ADR-135 (petición del usuario): "Enviado a..." ya no queda fijo para siempre — se
  // muestra como confirmación y se oculta solo a los 10s (reaparece si se manda otro
  // correo, por el `useEffect` reiniciando el timer cada vez que cambia `ultimoEnvio`).
  const [mostrarUltimoEnvio, setMostrarUltimoEnvio] = useState(true);
  useEffect(() => {
    if (!ultimoEnvio) return;
    setMostrarUltimoEnvio(true);
    const t = setTimeout(() => setMostrarUltimoEnvio(false), 10_000);
    return () => clearTimeout(t);
  }, [ultimoEnvio?.id]);

  const imprimir = () => {
    setError(null);
    previsualizarPdfOrdenEstacion(oe.id, tipo, oe.folio_orden_interna)
      .then(() => setAbierto(false))
      .catch((e) => setError(e instanceof ApiRequestError ? e.message : "No se pudo abrir el PDF."));
  };

  // ADR-124/ADR-126/ADR-144: descarga el ".eml" con el PDF de ESTE botón (+ Material a
  // Transmitir, si tiene, a los contactos activos del afiliado) — el usuario lo abre
  // con doble clic en su cliente de correo de escritorio (Outlook, etc.), que gracias al
  // encabezado X-Unsent lo abre directo como mensaje nuevo editable (con "Enviar"), no
  // en modo lectura, y lo manda él mismo.
  const abrirCorreo = async () => {
    setAbriendoCorreo(true);
    setError(null);
    try {
      await descargarEmlOrdenTransmisionApi(
        oe.id,
        tipo,
        `orden_transmision_${tipo}_${oe.folio_orden_interna}.eml`,
      );
    } catch (e) {
      setError(e instanceof ApiRequestError ? e.message : "No se pudo generar el correo.");
    } finally {
      setAbriendoCorreo(false);
    }
  };

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => {
            setError(null);
            setAbierto((v) => !v);
          }}
        >
          📄 {etiqueta}
        </button>
        {abierto && (
          <>
            <button type="button" className="btn btn-sm" onClick={imprimir}>
              🖨️ Imprimir
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={abriendoCorreo || !hayContactos}
              title={hayContactos ? "Abre un borrador nuevo listo para enviar" : sinContactosMensaje}
              aria-label="Abrir correo"
              onClick={abrirCorreo}
            >
              {abriendoCorreo ? "Abriendo…" : "📧 Abrir correo"}
            </button>
            <button type="button" className="btn btn-sm" onClick={() => setAbierto(false)}>
              Cancelar
            </button>
          </>
        )}
      </div>
      {error && <div className="fe">{error}</div>}
      {ultimoEnvio && mostrarUltimoEnvio && (
        <div className="fv muted" style={{ fontSize: 11 }}>
          Enviado a {ultimoEnvio.destinatarioEmail} el {fmtFechaHora(ultimoEnvio.fechaEnvio)}
        </div>
      )}
    </div>
  );
}

const MESES_ABREV = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

// ADR-272: DD-MMM (p.ej. "13-feb"), no mes/día ni el día/mes que da `toLocaleString` en es-MX.
function fmtFechaHora(iso: string): string {
  const d = new Date(iso);
  const dia = String(d.getDate()).padStart(2, "0");
  const fecha = `${dia}-${MESES_ABREV[d.getMonth()]}`;
  const hora = d.toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
  return `${fecha}, ${hora}`;
}

// Pendientes 1812 (petición del usuario, 2026-12-23): "en la estación poner Siglas +
// Tipo" — mismo formato que ya usa el PDF #1 (`titulo_estacion` en
// `orden_estacion_pdf.py`, p.ej. "XHHO FM"), no nombre + frecuencia; si falta el
// siglas (dato opcional del catálogo) se cae al criterio anterior.
function descripcionEstacion(estacion: {
  nombre_estacion: string;
  siglas?: string | null;
  frecuencia?: string | null;
  tipo_senal: string;
}): string {
  return estacion.siglas
    ? `${estacion.siglas} ${estacion.tipo_senal.toUpperCase()}`
    : `${estacion.nombre_estacion} (${estacion.frecuencia ?? "—"})`;
}

function Linea({ label, valor, fuerte }: { label: string; valor: number; fuerte?: boolean }) {
  return (
    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 2 }}>
      <span style={{ color: "var(--text2)" }}>{label}</span>
      <span style={{ fontFamily: "var(--mono)", fontWeight: fuerte ? 600 : 400, fontSize: fuerte ? 14 : 12 }}>{fmtMonto(valor)}</span>
    </div>
  );
}
