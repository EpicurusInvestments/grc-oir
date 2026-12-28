/** Captura de reales (2.2 → 2.3): misma parrilla "por excepción" que Programados, pero
 * comparando contra lo PROGRAMADO EFECTIVO (el override de `horarios_programados` si lo
 * hay, si no lo asignado). Al avanzar se genera una incidencia por cada día con diferencia
 * de spots — la vista previa de "esto se va a generar" ya se calcula aquí mismo.
 *
 * ADR-108 (mismo criterio que `PeriodoTransmisionGrid.tsx`, petición del usuario):
 * "Hora inicio"/"Hora término" dejan de ser 2 columnas Y 2 valores separados — una sola
 * columna "Horario de transmisión" con UN solo `<input type="time">`; `hora_inicio`/
 * `hora_termino` (columnas del modelo, sin cambio de esquema) se capturan siempre con el
 * MISMO valor.
 *
 * ADR-127 (corrige un bug real): el diccionario de overrides se indexa por
 * `orden_estacion_dia_id`, NO por `fecha` — una OE puede tener 2+ filas de
 * `periodo_transmision` con la MISMA fecha (varios spots/horarios el mismo día, ya
 * permitido por el modelo); indexar por fecha hacía que editar/quitar una fila afectara
 * a TODAS las que compartían fecha. `RealesForm` solo se abre sobre una OE ya guardada,
 * así que todo `row` siempre trae su `orden_estacion_dia_id` real.
 *
 * ADR-174b (petición del usuario): el backend ahora empareja el layout contra lo
 * programado por FECHA (ya no fecha+hora exacta, ver `_parsear_layout_reales_csv` en
 * `orden_estacion.py`). `onLayoutAplicado` refleja la hora REAL (`horaReal`, lo que de
 * verdad pasó) en la fila. Un día NUEVO del layout (registro extra en la misma fecha, o
 * una fecha sin nada programado) ahora SIEMPRE genera su Incidencia de bonificación al
 * crearse (antes, ADR-149, nunca generaba ninguna).
 *
 * ADR-247 (petición del usuario, con capturas): `horaReal` ahora SIEMPRE viene del
 * backend (antes solo si difería de la programada) — ya NO se audita ningún "cambio de
 * horario" como Incidencia automática (comparar contra una única hora programada era,
 * en la práctica, comparar contra una PROYECCIÓN: un día con varios spots programados a
 * la misma `hora_inicio`, no horarios reales distintos por spot). En su lugar, cada fila
 * se marca "fuera de horario" (solo visual, nunca bloquea "Avanzar a 2.3") si su hora
 * real cae fuera de la VENTANA completa programada para ese día
 * (`hora_inicio`–`hora_termino`, no solo distinta del punto de inicio). De paso se quita
 * la columna "Spots" de la vista con layout cargado (cada fila ya es 1 spot — la
 * columna no aporta nada ahí) y se angosta "Horario de transmisión" (solo necesita un
 * valor, no un rango).
 *
 * ADR-176 (petición del usuario, probando en vivo el layout de ADR-174b): el panel
 * "Al avanzar a 2.3 se generarán" cuenta la bonificación en SPOTS (`bonifSpots`, suma
 * de las diferencias positivas), no en días/filas afectadas — mostrar "4
 * bonificación(es)" cuando eran 4 DÍAS modificados (pero un total de spots distinto)
 * confundía. Los registros NUEVOS del layout se cuentan aparte (`nuevosSpots`, también
 * en spots) — nunca mezclados con la bonificación de los días ya existentes. Descuentos
 * y cambios de horario se dejan EXACTAMENTE igual (conteo de días/filas, no de spots) —
 * petición explícita del usuario, "solo son las bonificaciones".
 *
 * ADR-252 (petición del usuario, con captura): la columna "Spots" se quita también de la
 * captura MANUAL (antes solo se quitaba con layout cargado, ADR-247) — ya no es editable
 * por fila; solo queda editable la hora. Columnas con ancho fijo (`tableLayout: "fixed"`,
 * tabla sin `width: 100%`) para que no se estiren con espacio vacío.
 *
 * ADR-253 (corrige 2 bugs reales, petición del usuario con captura de una carga de
 * layout real): (1) "fuera de horario" comparaba la hora real contra el renglón
 * PUNTUAL que le tocó en el emparejamiento cronológico (ADR-174b) en vez de contra la
 * ventana del DÍA COMPLETO — dos renglones con desfaces similares terminaban uno
 * marcado y el otro no, según si el slot que les tocó por orden era temprano o tardío
 * en el día (ver `ventanaDelDia`). (2) el balance de "los días nuevos exceden el total
 * de spots de la orden" (backend, `orden_estacion.py`) comparaba contra la cuota
 * ASIGNADA original de esta OE en vez de contra lo que de verdad queda VERIFICADO tras
 * este mismo avance — contaba dos veces los spots que el layout bajó a 0 por faltante.
 */

import { useEffect, useRef, useState } from "react";

import { DateInput, SavingOverlay } from "@/shared/ui";

import {
  eliminarLayoutRealOrdenEstacionApi,
  listarAudiosOrdenEstacionApi,
  listarEvidenciasOrdenEstacionApi,
  listarFormatosRealesClienteOrdenEstacionApi,
  listarFormatosRealesOrdenEstacionApi,
  listarLayoutRealesOrdenEstacionApi,
} from "../../adapters/escrituraApi";
import {
  ordenEstacionAudioFromApi,
  ordenEstacionEvidenciaFromApi,
  ordenEstacionFormatoRealClienteFromApi,
  ordenEstacionFormatoRealFromApi,
  ordenEstacionLayoutRealFromApi,
} from "../../adapters/fromApi";
import { descripcionEstacion, diaDeSemana, fmtFecha, fmtFolio, fmtMonto } from "../../format";
import type { EstacionRef } from "../../state/catalogosCache";
import { programadoEfectivo } from "../../state/selectors";
import type {
  LayoutRealAplicado,
  LayoutRealNuevo,
  OrdenCliente,
  OrdenEstacion,
  OrdenEstacionAudio,
  OrdenEstacionEvidencia,
  OrdenEstacionFormatoReal,
  OrdenEstacionFormatoRealCliente,
  OrdenEstacionLayoutReal,
  PeriodoTransmisionRow,
} from "../../types";
import { CargaLayoutReales } from "./CargaLayoutReales";
import { EvidenciasTransmitido } from "./EvidenciasTransmitido";
import { FormatoHorariosReales } from "./FormatoHorariosReales";
import { FormatoRealesCliente } from "./FormatoRealesCliente";

type Draft = PeriodoTransmisionRow & { editing: boolean };
type DiaNuevoDraft = LayoutRealNuevo & { editing: boolean };

// Siempre se llama (programado, candidato) — ese orden importa para "Versión del
// material" (Pendientes 1812): el candidato trae `orden_estacion_audio_id_real` (lo que
// de verdad se capturó), que se compara contra el `orden_estacion_audio_id` PROGRAMADO
// del otro lado, no contra el mismo campo (ninguno de los dos trae `_real` seteado).
function distinto(programado: PeriodoTransmisionRow, candidato: PeriodoTransmisionRow): boolean {
  return (
    programado.fecha !== candidato.fecha ||
    programado.hora_inicio !== candidato.hora_inicio ||
    programado.hora_termino !== candidato.hora_termino ||
    programado.spots_diarios !== candidato.spots_diarios ||
    (candidato.orden_estacion_audio_id_real != null &&
      candidato.orden_estacion_audio_id_real !== (programado.orden_estacion_audio_id ?? null))
  );
}

// Pendientes 1812 (petición del usuario, 2026-12-23): un horario programado
// capturado sin segundos ("HH:MM", por ejemplo desde "Generar días desde
// calendario") llega aquí incompleto. Se completa con ":00" tanto para el
// input editable (`step="1"` solo muestra segundos editables si el valor YA
// trae "HH:MM:SS") como para la columna de solo lectura de esta tabla, para
// que los segundos se vean desde que se despliega la pantalla, no solo al
// editar.
function conSegundos(hora: string): string {
  return hora.length === 5 ? `${hora}:00` : hora;
}

// ADR-247 (petición del usuario): la hora real de una fila se marca "fuera de horario"
// si cae fuera de la VENTANA completa programada para ese día (inicio–término), no solo
// si difiere del punto de inicio (eso era comparar contra una proyección, no un rango
// real — ver el comentario de cabecera). Solo informativo, nunca bloquea el avance.
function horaFueraDeVentana(horaReal: string, ventana: { hora_inicio: string; hora_termino: string }): boolean {
  return horaReal < ventana.hora_inicio || horaReal > ventana.hora_termino;
}

// ADR-253 (corrige un bug real, petición del usuario con captura): "fuera de horario" NO
// debe compararse contra el renglón programado que le tocó a esta hora real en el
// emparejamiento cronológico (ADR-174b), sino contra la ventana del DÍA COMPLETO (la hora
// más temprana a la más tardía entre TODOS los spots programados de esa fecha). Por qué:
// tras repartir un rango con varios spots (`repartirHoras`/ADR-186), cada renglón guarda
// su PROPIO `hora_inicio` pero TODOS comparten el `hora_termino` del grupo — comparar
// contra el renglón puntual que le tocó por orden cronológico (no por slot) daba
// resultados arbitrarios: un spot real emparejado con un slot TEMPRANO del día (p.ej.
// 10:00) se marcaba "fuera de horario" por llegar 1h15 después, mientras otro emparejado
// con un slot TARDÍO (p.ej. 13:00 o 16:00) pasaba colado con el mismo tipo de desfase,
// solo porque el `hora_termino` compartido (19:00) seguía cubriéndolo. El reporte real: 2
// spots con desfaces de 37min/1h15 marcados "fuera de horario" y otros 2 con desfaces
// de 48min/51min sin marca, en la MISMA orden — la única ventana que tiene sentido
// comparar es la del día, no la del slot que le tocó por casualidad en el reparto.
function ventanaDelDia(
  oe: OrdenEstacion,
  fecha: string,
): { hora_inicio: string; hora_termino: string } | null {
  const filas = oe.periodo_transmision.filter((r) => r.fecha === fecha && !r.cancelada);
  if (filas.length === 0) return null;
  return filas.reduce<{ hora_inicio: string; hora_termino: string }>(
    (acc, row) => {
      const p = programadoEfectivo(oe, row);
      return {
        hora_inicio: p.hora_inicio < acc.hora_inicio ? p.hora_inicio : acc.hora_inicio,
        hora_termino: p.hora_termino > acc.hora_termino ? p.hora_termino : acc.hora_termino,
      };
    },
    (() => {
      const primero = programadoEfectivo(oe, filas[0]);
      return { hora_inicio: primero.hora_inicio, hora_termino: primero.hora_termino };
    })(),
  );
}

// ADR-152 (petición del usuario): antes de "Avanzar a 2.3", avisa en la MISMA tabla
// por qué un día nuevo del layout no se podrá crear — el backend valida lo mismo al
// avanzar (rango de campaña, duplicado, balance de spots), pero esperar a ese 400
// genérico no le dice al usuario CUÁL fila corregir. El balance de spots de TODA la OC
// (spots de las OE hermanas) no se valida aquí — requeriría una consulta aparte al
// backend — así que esa validación sigue dándose solo al avanzar.
function diaNuevoInvalidoMotivo(
  d: LayoutRealNuevo,
  index: number,
  oc: OrdenCliente | undefined,
  oe: OrdenEstacion,
  diasNuevos: readonly LayoutRealNuevo[],
): string | null {
  if (oc && (d.fecha < oc.fecha_inicio_campania || d.fecha > oc.fecha_fin_campania)) {
    return `Fuera del rango de campaña (${fmtFecha(oc.fecha_inicio_campania)} a ${fmtFecha(oc.fecha_fin_campania)}).`;
  }
  const yaExiste =
    oe.periodo_transmision.some((r) => r.fecha === d.fecha && r.hora_inicio === d.hora) ||
    diasNuevos.some((d2, i2) => i2 !== index && d2.fecha === d.fecha && d2.hora === d.hora);
  if (yaExiste) {
    return "Ya existe un día con esa fecha y hora en esta orden.";
  }
  return null;
}

interface RealesFormProps {
  oe: OrdenEstacion;
  oc?: OrdenCliente;
  /** ADR-276 (petición del usuario): descripción completa de la estación para el
   * encabezado — antes solo se mostraba el folio. Opcional por si el padre no la
   * resolvió (se omite el bloque en vez de reventar). */
  estacion?: EstacionRef;
  submitting?: boolean;
  submitError?: string | null;
  onAvanzar: (
    horariosReales: PeriodoTransmisionRow[],
    extra: { notasTransmision: string | null; diasNuevos: LayoutRealNuevo[] },
  ) => void;
  onCancelar: () => void;
}

export function RealesForm({ oe, oc, estacion, submitting, submitError, onAvanzar, onCancelar }: RealesFormProps) {
  const [overrides, setOverrides] = useState<Record<string, Draft>>(() => {
    const inicial: Record<string, Draft> = {};
    (oe.horarios_reales ?? []).forEach((row) => {
      inicial[row.orden_estacion_dia_id!] = { ...row, editing: false };
    });
    return inicial;
  });
  const [notas, setNotas] = useState(oe.notas_transmision ?? "");
  // ADR-149/ADR-151 (petición del usuario): días propuestos por el layout que NO
  // existían en esta OE — se crean de verdad solo al "Avanzar a 2.3". Igual que
  // `overrides`, cargar un layout nuevo REEMPLAZA completo esta lista. `editing` se
  // agrega aquí (no viene del backend) para poder editarlos inline igual que las
  // filas existentes, dentro de la MISMA tabla (ADR-151: ya no van en una tabla aparte).
  const [diasNuevos, setDiasNuevos] = useState<DiaNuevoDraft[]>([]);
  // ADR-151/ADR-157 (petición del usuario): mientras no se cargue ningún layout, la
  // tabla sigue el flujo de SIEMPRE (`oe.periodo_transmision`, edición manual por
  // fila). En cuanto un layout aporta algo (aplicados o nuevos), la tabla se
  // RECONSTRUYE completa a partir de lo que trajo el archivo — PERO ya no "esconde"
  // los días que no vinieron en él (ADR-151 lo hacía; ADR-157 lo corrigió): el backend
  // concilia contra lo programado y manda esos días también en `aplicados`, con
  // `spots=0` — se siguen viendo en la tabla, con su incidencia de faltante marcada.
  const [layoutCargado, setLayoutCargado] = useState(false);

  // Pendientes 1812 (petición del usuario, 2026-12-21): "Versión del material" — lista
  // de "Material a Transmitir" de esta OE, para el selector de cada fila (mismo criterio
  // que Evidencias/Formato de Horarios Reales, abajo).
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
  const audioDefaultId = audios.find((a) => a.orden === 0)?.id ?? null;
  const nombreAudio = (id: string | null | undefined): string => {
    const real = id ?? audioDefaultId;
    if (!real) return "— Sin material —";
    return audios.find((a) => a.id === real)?.nombre_archivo ?? "—";
  };

  // ADR-119: "Evidencias de lo Transmitido" — requiere el `orden_estacion_id` real de
  // esta OE (siempre lo hay: `RealesForm` solo se abre sobre una OE ya guardada).
  const [evidencias, setEvidencias] = useState<OrdenEstacionEvidencia[]>([]);
  useEffect(() => {
    let cancelado = false;
    listarEvidenciasOrdenEstacionApi(oe.id).then((dtos) => {
      if (!cancelado) setEvidencias(dtos.map(ordenEstacionEvidenciaFromApi));
    });
    return () => {
      cancelado = true;
    };
  }, [oe.id]);

  // ADR-123: "Formato de Horarios Reales" — junto a Evidencias, mismo criterio (requiere
  // el `orden_estacion_id` real de esta OE, siempre disponible aquí).
  const [formatosReales, setFormatosReales] = useState<OrdenEstacionFormatoReal[]>([]);
  useEffect(() => {
    let cancelado = false;
    listarFormatosRealesOrdenEstacionApi(oe.id).then((dtos) => {
      if (!cancelado) setFormatosReales(dtos.map(ordenEstacionFormatoRealFromApi));
    });
    return () => {
      cancelado = true;
    };
  }, [oe.id]);

  // ADR-146: "Carga de Órdenes Reales Desde Layout" — mismo criterio que arriba.
  const [layoutReales, setLayoutReales] = useState<OrdenEstacionLayoutReal[]>([]);
  // ADR-148/ADR-150 (petición del usuario): a diferencia de Evidencias/Formato de
  // Horarios Reales/Formato Cliente (evidencia real que se conserva siempre), un
  // layout es un INSUMO de trabajo para esta sesión de captura — si el usuario sube
  // uno y la pantalla se cierra SIN "Avanzar a 2.3" (por cualquier vía: el botón
  // "Cancelar", navegar a otra sección, etc.), el archivo subido EN ESTA SESIÓN se debe
  // borrar también; uno que ya existía al abrir la pantalla (de una sesión anterior ya
  // avanzada) no se toca. `layoutRealesRef` espeja el estado más reciente para que el
  // cleanup de abajo (que corre al DESMONTAR, con un closure potencialmente viejo) lea
  // el valor real, no el de cuando se creó el efecto.
  const layoutRealesIdsInicialesRef = useRef<Set<string> | null>(null);
  const layoutRealesRef = useRef<OrdenEstacionLayoutReal[]>([]);
  useEffect(() => {
    layoutRealesRef.current = layoutReales;
  }, [layoutReales]);
  useEffect(() => {
    let cancelado = false;
    listarLayoutRealesOrdenEstacionApi(oe.id).then((dtos) => {
      if (!cancelado) {
        const mapeados = dtos.map(ordenEstacionLayoutRealFromApi);
        setLayoutReales(mapeados);
        layoutRealesIdsInicialesRef.current = new Set(mapeados.map((l) => l.id));
      }
    });
    return () => {
      cancelado = true;
    };
  }, [oe.id]);

  // ADR-150: la limpieza de "Cancelar" vivía SOLO en el click de ese botón — si el
  // usuario salía de "Capturar Reales" de cualquier OTRA forma (navegar a otra
  // sección, por ejemplo) el layout subido en la sesión se quedaba sin borrar. Ahora
  // corre al DESMONTAR el componente, sin importar la vía de salida — salvo que
  // `avanzadoRef` esté en `true` (se puso al dar "Avanzar a 2.3"; si el intento falla,
  // `submitError` lo regresa a `false` para que si después cancelan sí se limpie).
  const avanzadoRef = useRef(false);
  useEffect(() => {
    if (submitError) avanzadoRef.current = false;
  }, [submitError]);
  useEffect(() => {
    return () => {
      if (avanzadoRef.current) return;
      const idsIniciales = layoutRealesIdsInicialesRef.current ?? new Set<string>();
      layoutRealesRef.current
        .filter((l) => !idsIniciales.has(l.id))
        .forEach((l) => {
          void eliminarLayoutRealOrdenEstacionApi(oe.id, l.id);
        });
    };
  }, [oe.id]);

  // ADR-146: "Formato de Horarios Reales Enviado al Cliente" — mismo criterio que arriba.
  const [formatosRealesCliente, setFormatosRealesCliente] = useState<OrdenEstacionFormatoRealCliente[]>([]);
  useEffect(() => {
    let cancelado = false;
    listarFormatosRealesClienteOrdenEstacionApi(oe.id).then((dtos) => {
      if (!cancelado) setFormatosRealesCliente(dtos.map(ordenEstacionFormatoRealClienteFromApi));
    });
    return () => {
      cancelado = true;
    };
  }, [oe.id]);

  const abrirEdicion = (programado: PeriodoTransmisionRow) => {
    const diaId = programado.orden_estacion_dia_id!;
    setOverrides((prev) => ({ ...prev, [diaId]: { ...(prev[diaId] ?? programado), editing: true } }));
  };
  const cerrarEdicion = (programado: PeriodoTransmisionRow) => {
    const diaId = programado.orden_estacion_dia_id!;
    setOverrides((prev) => {
      const draft = prev[diaId];
      if (!draft) return prev;
      if (!distinto(programado, draft)) {
        const copia = { ...prev };
        delete copia[diaId];
        return copia;
      }
      return { ...prev, [diaId]: { ...draft, editing: false } };
    });
  };
  const quitarOverride = (diaId: string) => {
    setOverrides((prev) => {
      const copia = { ...prev };
      delete copia[diaId];
      return copia;
    });
  };
  const actualizarDraft = (diaId: string, patch: Partial<PeriodoTransmisionRow>) => {
    setOverrides((prev) => ({ ...prev, [diaId]: { ...prev[diaId], ...patch } }));
  };

  // ADR-147/ADR-149/ADR-151/ADR-157 (petición del usuario): cargar un layout REEMPLAZA
  // completo `overrides`/`diasNuevos` (nunca se hace merge con lo anterior) — pero
  // desde ADR-157 el backend ya manda en `aplicados` un override `spots=0` por cada
  // día programado que el archivo no tocó (conciliación completa contra lo
  // programado), así que en la práctica la tabla sigue mostrando TODOS los días: los
  // que el archivo confirmó (con su spots real), los que no mencionó (en 0, marcados
  // como faltante) y los que propone como nuevos (`diasNuevos`).
  const onLayoutAplicado = (aplicados: LayoutRealAplicado[], nuevos: LayoutRealNuevo[]) => {
    const overridesNuevos: Record<string, Draft> = {};
    aplicados.forEach((a) => {
      const programado = oe.periodo_transmision.find(
        (row) => row.orden_estacion_dia_id === a.ordenEstacionDiaId,
      );
      if (!programado) return;
      overridesNuevos[a.ordenEstacionDiaId] = {
        ...programado,
        spots_diarios: a.spots,
        editing: false,
        // ADR-247 (petición del usuario): la fila SIEMPRE refleja la hora REAL que
        // reportó el layout (lo que de verdad pasó, que es lo que esta pantalla
        // captura) — ya no depende de si difiere de la programada; el backend ya no
        // hace nada con ella (no se manda, no genera Incidencia).
        ...(a.horaReal ? { hora_inicio: a.horaReal, hora_termino: a.horaReal } : {}),
      };
    });
    setOverrides(overridesNuevos);
    setDiasNuevos(nuevos.map((n) => ({ ...n, editing: false })));
    if (aplicados.length > 0 || nuevos.length > 0) setLayoutCargado(true);
  };

  const quitarDiaNuevo = (index: number) => {
    setDiasNuevos((prev) => prev.filter((_, i) => i !== index));
  };
  const abrirEdicionNuevo = (index: number) => {
    setDiasNuevos((prev) => prev.map((d, i) => (i === index ? { ...d, editing: true } : d)));
  };
  const cerrarEdicionNuevo = (index: number) => {
    setDiasNuevos((prev) => prev.map((d, i) => (i === index ? { ...d, editing: false } : d)));
  };
  const actualizarDraftNuevo = (index: number, patch: Partial<LayoutRealNuevo>) => {
    setDiasNuevos((prev) => prev.map((d, i) => (i === index ? { ...d, ...patch } : d)));
  };
  // ADR-151: para las filas "existentes" DENTRO de la tabla en modo layout, cerrar
  // edición nunca borra el override (a diferencia de `cerrarEdicion`, pensada para el
  // flujo normal) — en este modo la fila debe seguir reflejando lo que trajo el
  // archivo tal cual, aunque coincida por casualidad con el valor programado original.
  const cerrarEdicionEnLayout = (diaId: string) => {
    setOverrides((prev) => ({ ...prev, [diaId]: { ...prev[diaId], editing: false } }));
  };

  const algunaEnEdicion =
    Object.values(overrides).some((o) => o.editing) || diasNuevos.some((d) => d.editing);
  const hayDiasNuevosInvalidos = diasNuevos.some(
    (d, i) => diaNuevoInvalidoMotivo(d, i, oc, oe, diasNuevos) !== null,
  );

  let totalProgramado = 0;
  let totalReal = 0;
  let nModif = 0;
  // ADR-176 (petición del usuario, corrige el criterio anterior): SOLO la bonificación
  // cuenta SPOTS, no días/filas afectadas — "4 bonificación(es)" por 4 días modificados
  // confundía cuando el total real de spots de bonificación era otro. `bonifSpots` SUMA
  // la magnitud de la diferencia de cada día ya existente (no +1 por día); los
  // registros NUEVOS se cuentan aparte (`nuevosSpots`), nunca mezclados con la
  // bonificación de los ya existentes. El resto (descuentos) se deja exactamente como
  // ya se calculaba (conteo de días/filas afectadas, petición explícita del usuario).
  // ADR-247: "fuera de horario" ya NO se cuenta aquí — no genera ninguna Incidencia, así
  // que no pertenece al panel "Al avanzar a 2.3 se generarán" (se marca por fila, ver
  // `horaFueraDeVentana`, más abajo en la tabla).
  let bonifSpots = 0;
  let nDesc = 0;
  let montoNeto = 0;
  oe.periodo_transmision.forEach((row) => {
    const programado = programadoEfectivo(oe, row);
    const ov = overrides[row.orden_estacion_dia_id!];
    totalProgramado += programado.spots_diarios;
    const real = ov && !ov.editing ? ov : programado;
    totalReal += real.spots_diarios;
    if (ov && !ov.editing && distinto(programado, ov)) {
      nModif++;
      const diff = ov.spots_diarios - programado.spots_diarios;
      if (diff > 0) bonifSpots += diff;
      else if (diff < 0) nDesc++;
      montoNeto += diff * (oe.precio_spot || 0);
    }
  });
  // ADR-160/ADR-174b (petición del usuario): un día NUEVO propuesto por el layout
  // SIEMPRE genera su Incidencia de bonificación en el backend (ADR-174b reemplaza el
  // criterio de ADR-149: nace con `spots_programados=0`, nada estaba programado para
  // compararlo). ADR-176: sus spots se muestran en su PROPIO contador (`nuevosSpots`),
  // no sumados a `bonifSpots` — el impacto neto en dinero sí los sigue incluyendo
  // (`montoNeto`), solo cambia cómo se DESGLOSA en el panel.
  let nuevosSpots = 0;
  diasNuevos.forEach((d) => {
    if (d.editing) return;
    totalReal += d.spots;
    if (d.spots > 0) {
      nuevosSpots += d.spots;
      montoNeto += d.spots * (oe.precio_spot || 0);
    }
  });

  const avanzar = () => {
    // Marca "no borrar al desmontar" ANTES de llamar a `onAvanzar` (el padre hace el
    // `await` real y solo entonces desmonta esta pantalla) — ver el efecto de limpieza
    // de arriba (ADR-150).
    avanzadoRef.current = true;
    const horariosReales: PeriodoTransmisionRow[] = Object.values(overrides)
      .filter((o) => !o.editing)
      .map((o) => ({
        fecha: o.fecha,
        hora_inicio: o.hora_inicio,
        hora_termino: o.hora_termino,
        spots_diarios: o.spots_diarios,
        orden_estacion_dia_id: o.orden_estacion_dia_id,
        orden_estacion_audio_id_real: o.orden_estacion_audio_id_real,
      }));
    onAvanzar(horariosReales, {
      notasTransmision: notas.trim() || null,
      diasNuevos: diasNuevos.map(({ fecha, hora, spots }) => ({ fecha, hora, spots })),
    });
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", minHeight: 0 }}>
      <SavingOverlay visible={submitting} />
      <div className="cat-header">
        <div>
          <div className="cat-title">Capturar reales — {fmtFolio(oe.folio_orden_interna)}</div>
          <div className="cat-sub">
            {estacion ? `${descripcionEstacion(estacion)} · ` : ""}
            {oe.periodo_transmision.length} días · {nModif} modificado(s) · Programados {totalProgramado} spots → Reales {totalReal}
          </div>
        </div>
      </div>

      <div style={{ flex: 1, overflow: "auto", padding: 22, display: "grid", gridTemplateColumns: "1fr 300px", gap: 24, alignContent: "start" }}>
        <div>
          {/* ADR-265 (petición del usuario, con captura): `width: "auto"` con
              `tableLayout: "fixed"` hacía que la tabla se encogiera al ancho exacto de
              sus columnas (suma de los `px` de cada `th`), dejando un hueco en blanco a
              la derecha en vez de ocupar el ancho disponible de su columna del grid
              (`1fr`). `width: "100%"` + anchos en `%` (en vez de `px`) hace que las
              columnas se repartan todo el ancho disponible. */}
          <table className="cat-table" style={{ fontSize: 12, width: "100%", tableLayout: "fixed" }}>
            <thead>
              <tr>
                <th className="td-center" style={{ width: "10%" }}>Día</th>
                <th className="td-center" style={{ width: "13%" }}>Fecha</th>
                {/* ADR-247 (petición del usuario): angostada — solo necesita un valor
                    (HH:MM:SS), no un rango. Pendientes 1812 (petición del usuario,
                    2026-12-23): etiqueta abreviada — "Horario de transmisión" no cabía
                    en el 13% y se veía cortado. */}
                <th className="td-center" style={{ width: "13%" }}>Horario</th>
                {/* Pendientes 1812 (petición del usuario, 2026-12-21): "Versión del
                    material" — qué audio de verdad se transmitió este día. */}
                <th className="td-center" style={{ width: "19%" }}>Versión del material</th>
                <th className="td-center" style={{ width: "22%" }}>Resultado</th>
                <th style={{ width: "23%" }} />
              </tr>
            </thead>
            <tbody>
              {!layoutCargado &&
                oe.periodo_transmision.map((row) => {
                  const diaId = row.orden_estacion_dia_id!;
                  const programado = programadoEfectivo(oe, row);
                  const ov = overrides[diaId];
                  const modificado = ov && !ov.editing && distinto(programado, ov);
                  const fila = ov ?? programado;
                  const diff = modificado ? fila.spots_diarios - programado.spots_diarios : 0;
                  // ADR-247: un día puede quedar fuera de horario Y tener diferencia de
                  // spots a la vez — las dos marcas se muestran juntas, no son
                  // excluyentes entre sí. Ver `horaFueraDeVentana` (solo informativo).
                  const ventana = ventanaDelDia(oe, row.fecha);
                  const horaFuera = modificado && !!ventana && horaFueraDeVentana(fila.hora_inicio, ventana);
                  // Pendientes 1812: "Diferencia en material" — solo tiene sentido
                  // comparar cuando de verdad se capturó una versión real distinta.
                  const difMaterial =
                    modificado &&
                    fila.orden_estacion_audio_id_real != null &&
                    fila.orden_estacion_audio_id_real !== (programado.orden_estacion_audio_id ?? null);
                  // Pendientes 1812 (petición del usuario, 2026-12-23): "cambio de fecha"
                  // — mismo criterio que "dif. material", pero en la columna Resultado
                  // (antes esta fila se veía "en blanco" ahí cuando el único cambio real
                  // era la fecha, sin spots ni horario fuera de ventana).
                  const difFecha = modificado && fila.fecha !== programado.fecha;

                  return (
                    <tr key={diaId} style={modificado ? { background: "var(--amber-bg)" } : undefined}>
                      <td className="td-2 td-center" style={{ fontSize: 11 }}>
                        {diaDeSemana(row.fecha)}
                      </td>
                      {ov?.editing ? (
                        <>
                          <td>
                            <DateInput
                              style={{ marginBottom: 0 }}
                              value={fila.fecha}
                              onChange={(v) => actualizarDraft(diaId, { fecha: v })}
                            />
                          </td>
                          <td>
                            <input
                              type="time"
                              step="1"
                              className="fi"
                              style={{ marginBottom: 0 }}
                              value={conSegundos(fila.hora_inicio)}
                              onChange={(e) =>
                                actualizarDraft(diaId, {
                                  hora_inicio: e.target.value,
                                  hora_termino: e.target.value,
                                })
                              }
                            />
                          </td>
                          <td>
                            <select
                              className="fi"
                              style={{ marginBottom: 0 }}
                              value={fila.orden_estacion_audio_id_real ?? fila.orden_estacion_audio_id ?? audioDefaultId ?? ""}
                              onChange={(e) =>
                                actualizarDraft(diaId, { orden_estacion_audio_id_real: e.target.value || null })
                              }
                            >
                              {audios.length === 0 && <option value="">— Sin material —</option>}
                              {audios.map((a) => (
                                <option key={a.id} value={a.id}>
                                  {a.nombre_archivo}
                                </option>
                              ))}
                            </select>
                          </td>
                          <td className="td-center">—</td>
                          <td>
                            <button type="button" className="btn btn-xs btn-teal" onClick={() => cerrarEdicion(programado)}>
                              ✓ OK
                            </button>
                          </td>
                        </>
                      ) : (
                        <>
                          <td className="td-mono td-center">{fmtFecha(fila.fecha)}</td>
                          <td className="td-mono td-center">{conSegundos(fila.hora_inicio)}</td>
                          <td style={{ fontSize: 11 }}>
                            {nombreAudio(fila.orden_estacion_audio_id_real ?? fila.orden_estacion_audio_id)}
                            {difMaterial && (
                              <div>
                                <span className="badge b-amber">dif. material</span>
                              </div>
                            )}
                          </td>
                          <td className="td-center">
                            {!modificado ? (
                              <span style={{ fontSize: 11, color: "var(--green-text)" }}>sin cambio</span>
                            ) : (
                              <div style={{ display: "flex", flexDirection: "column", gap: 2, alignItems: "center" }}>
                                {diff > 0 && <span className="badge b-teal">+{diff} bonif.</span>}
                                {diff < 0 && <span className="badge b-red">{diff} desc.</span>}
                                {horaFuera && <span className="badge b-amber">fuera de horario</span>}
                                {difFecha && <span className="badge b-amber">cambio de fecha</span>}
                              </div>
                            )}
                          </td>
                          <td>
                            <div style={{ display: "flex", gap: 4 }}>
                              <button type="button" className="btn btn-xs" onClick={() => abrirEdicion(programado)}>
                                Editar
                              </button>
                              {modificado && (
                                <button type="button" className="btn btn-xs btn-danger" onClick={() => quitarOverride(diaId)}>
                                  ✕
                                </button>
                              )}
                            </div>
                          </td>
                        </>
                      )}
                    </tr>
                  );
                })}

              {/* ADR-151/ADR-157 (petición del usuario): con un layout cargado, la tabla
                  deja de mostrar `oe.periodo_transmision` tal cual — se reconstruye
                  COMPLETA a partir de lo que trajo el archivo (`overrides` = aplicados,
                  `diasNuevos` = propuestas de día nuevo). Un día que no viene en el
                  archivo YA NO desaparece (ADR-151 lo escondía; ADR-157 lo corrigió):
                  el backend lo manda en `overrides` con spots=0, así que sigue en la
                  tabla marcado como descuento/faltante, con su incidencia. */}
              {layoutCargado &&
                Object.values(overrides).map((ov) => {
                  const diaId = ov.orden_estacion_dia_id!;
                  const original = oe.periodo_transmision.find((r) => r.orden_estacion_dia_id === diaId);
                  if (!original) return null;
                  const programado = programadoEfectivo(oe, original);
                  const modificado = !ov.editing && distinto(programado, ov);
                  const diff = modificado ? ov.spots_diarios - programado.spots_diarios : 0;
                  const ventana = ventanaDelDia(oe, original.fecha);
                  const horaFuera = modificado && !!ventana && horaFueraDeVentana(ov.hora_inicio, ventana);
                  const difMaterial =
                    modificado &&
                    ov.orden_estacion_audio_id_real != null &&
                    ov.orden_estacion_audio_id_real !== (programado.orden_estacion_audio_id ?? null);
                  const difFecha = modificado && ov.fecha !== programado.fecha;

                  return (
                    <tr key={diaId} style={{ background: "var(--amber-bg)" }}>
                      <td className="td-2 td-center" style={{ fontSize: 11 }}>
                        {diaDeSemana(ov.fecha)}
                      </td>
                      {ov.editing ? (
                        <>
                          <td>
                            <DateInput
                              style={{ marginBottom: 0 }}
                              value={ov.fecha}
                              onChange={(v) => actualizarDraft(diaId, { fecha: v })}
                            />
                          </td>
                          <td>
                            <input
                              type="time"
                              step="1"
                              className="fi"
                              style={{ marginBottom: 0 }}
                              value={conSegundos(ov.hora_inicio)}
                              onChange={(e) =>
                                actualizarDraft(diaId, {
                                  hora_inicio: e.target.value,
                                  hora_termino: e.target.value,
                                })
                              }
                            />
                          </td>
                          <td>
                            <select
                              className="fi"
                              style={{ marginBottom: 0 }}
                              value={ov.orden_estacion_audio_id_real ?? ov.orden_estacion_audio_id ?? audioDefaultId ?? ""}
                              onChange={(e) =>
                                actualizarDraft(diaId, { orden_estacion_audio_id_real: e.target.value || null })
                              }
                            >
                              {audios.length === 0 && <option value="">— Sin material —</option>}
                              {audios.map((a) => (
                                <option key={a.id} value={a.id}>
                                  {a.nombre_archivo}
                                </option>
                              ))}
                            </select>
                          </td>
                          <td className="td-center">—</td>
                          <td>
                            <button type="button" className="btn btn-xs btn-teal" onClick={() => cerrarEdicionEnLayout(diaId)}>
                              ✓ OK
                            </button>
                          </td>
                        </>
                      ) : (
                        <>
                          <td className="td-mono td-center">{fmtFecha(ov.fecha)}</td>
                          <td className="td-mono td-center">{conSegundos(ov.hora_inicio)}</td>
                          <td style={{ fontSize: 11 }}>
                            {nombreAudio(ov.orden_estacion_audio_id_real ?? ov.orden_estacion_audio_id)}
                            {difMaterial && (
                              <div>
                                <span className="badge b-amber">dif. material</span>
                              </div>
                            )}
                          </td>
                          <td className="td-center">
                            {!modificado ? (
                              <span style={{ fontSize: 11, color: "var(--green-text)" }}>sin cambio</span>
                            ) : (
                              <div style={{ display: "flex", flexDirection: "column", gap: 2, alignItems: "center" }}>
                                {diff > 0 && <span className="badge b-teal">+{diff} bonif.</span>}
                                {diff < 0 && <span className="badge b-red">{diff} desc.</span>}
                                {horaFuera && <span className="badge b-amber">fuera de horario</span>}
                                {difFecha && <span className="badge b-amber">cambio de fecha</span>}
                              </div>
                            )}
                          </td>
                          <td>
                            <div style={{ display: "flex", gap: 4 }}>
                              <button type="button" className="btn btn-xs" onClick={() => abrirEdicion(ov)}>
                                Editar
                              </button>
                              <button type="button" className="btn btn-xs btn-danger" onClick={() => quitarOverride(diaId)}>
                                ✕
                              </button>
                            </div>
                          </td>
                        </>
                      )}
                    </tr>
                  );
                })}

              {layoutCargado &&
                diasNuevos.map((d, i) => {
                  // ADR-152: avisa en esta misma fila si al avanzar el backend la
                  // rechazaría (fuera de campaña, o ya existe esa fecha+hora) — antes
                  // de que el usuario intente "Avanzar a 2.3" y solo vea un error
                  // genérico sin saber cuál renglón corregir.
                  const motivoInvalido = diaNuevoInvalidoMotivo(d, i, oc, oe, diasNuevos);
                  // La key NO debe incluir `fecha`/`hora`: son justo los campos que se
                  // editan en esta fila (ADR-153), y una key que cambia a medio tecleo
                  // remonta el `DateInput`, perdiendo el foco antes de confirmar.
                  return (
                    <tr
                      key={`nuevo-${i}`}
                      style={{ background: motivoInvalido ? "var(--red-bg)" : "var(--amber-bg)" }}
                    >
                      <td className="td-2 td-center" style={{ fontSize: 11 }}>
                        {diaDeSemana(d.fecha)}
                      </td>
                      {d.editing ? (
                        <>
                          <td>
                            <DateInput
                              style={{ marginBottom: 0 }}
                              value={d.fecha}
                              onChange={(v) => actualizarDraftNuevo(i, { fecha: v })}
                            />
                          </td>
                          <td>
                            <input
                              type="time"
                              step="1"
                              className="fi"
                              style={{ marginBottom: 0 }}
                              value={conSegundos(d.hora)}
                              onChange={(e) => actualizarDraftNuevo(i, { hora: e.target.value })}
                            />
                          </td>
                          {/* Pendientes 1812: un día nuevo del layout no tiene "programado"
                              contra qué comparar material — sin selector aquí, a propósito. */}
                          <td className="td-center">—</td>
                          <td className="td-center">—</td>
                          <td>
                            <button type="button" className="btn btn-xs btn-teal" onClick={() => cerrarEdicionNuevo(i)}>
                              ✓ OK
                            </button>
                          </td>
                        </>
                      ) : (
                        <>
                          <td className="td-mono td-center">{fmtFecha(d.fecha)}</td>
                          <td className="td-mono td-center">{conSegundos(d.hora)}</td>
                          <td className="td-center">—</td>
                          <td className="td-center">
                            <span className="badge b-purple">Nuevo</span>
                            {motivoInvalido && (
                              <div style={{ color: "var(--red-text)", fontSize: 10, marginTop: 3 }}>
                                ⚠ {motivoInvalido}
                              </div>
                            )}
                          </td>
                          <td>
                            <div style={{ display: "flex", gap: 4 }}>
                              <button type="button" className="btn btn-xs" onClick={() => abrirEdicionNuevo(i)}>
                                Editar
                              </button>
                              <button type="button" className="btn btn-xs btn-danger" onClick={() => quitarDiaNuevo(i)}>
                                ✕
                              </button>
                            </div>
                          </td>
                        </>
                      )}
                    </tr>
                  );
                })}
            </tbody>
          </table>

          <div className="sec">Evidencias y notas</div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
            <EvidenciasTransmitido
              ordenEstacionId={oe.id}
              evidencias={evidencias}
              onEvidenciasChange={setEvidencias}
            />
            <FormatoHorariosReales
              ordenEstacionId={oe.id}
              formatos={formatosReales}
              onFormatosChange={setFormatosReales}
            />
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginTop: 16 }}>
            <CargaLayoutReales
              ordenEstacionId={oe.id}
              layouts={layoutReales}
              onLayoutsChange={setLayoutReales}
              onAplicado={onLayoutAplicado}
              // Pendientes 1812 (petición del usuario, 2026-12-27): si ya se capturaron
              // reales (se reabrió "Capturar Reales" — ADR-307), cargar OTRO layout
              // reemplaza TODO lo ya capturado — advierte y pide confirmación antes.
              // En la primera captura (todavía no hay nada que perder) no pregunta nada.
              yaHayRealesCapturados={oe.estatus === "reales_conciliados"}
            />
            <FormatoRealesCliente
              ordenEstacionId={oe.id}
              formatos={formatosRealesCliente}
              onFormatosChange={setFormatosRealesCliente}
            />
          </div>
          <div className="fl" style={{ marginTop: 10 }}>
            Notas de transmisión
          </div>
          <textarea className="ftxt" rows={2} value={notas} onChange={(e) => setNotas(e.target.value)} />
        </div>

        <div className="info-panel">
          <div className="info-panel-title">Al avanzar a 2.3 se generarán</div>
          {bonifSpots + nDesc + nuevosSpots === 0 ? (
            <div className="fv muted" style={{ fontSize: 12 }}>
              Ninguna incidencia — lo real coincide con lo programado.
            </div>
          ) : (
            <>
              {bonifSpots > 0 && (
                <div className="fv" style={{ fontSize: 12 }}>
                  • {bonifSpots} spot(s) de bonificación
                </div>
              )}
              {nDesc > 0 && (
                <div className="fv" style={{ fontSize: 12 }}>
                  • {nDesc} descuento(s)
                </div>
              )}
              {nuevosSpots > 0 && (
                <div className="fv" style={{ fontSize: 12 }}>
                  • {nuevosSpots} spot(s) en registros nuevos
                </div>
              )}
              <div className="fl" style={{ marginTop: 6 }}>
                Impacto neto
              </div>
              <div className="fv mono" style={{ fontSize: 16, fontWeight: 600, color: montoNeto >= 0 ? "var(--green-text)" : "var(--red-text)" }}>
                {montoNeto >= 0 ? "+" : ""}
                {fmtMonto(montoNeto)}
              </div>
            </>
          )}
        </div>
      </div>

      <div className="df" style={{ flexDirection: "column", alignItems: "stretch", gap: 8 }}>
        {submitError && (
          <div className="state-msg error" style={{ margin: 0, textAlign: "left" }}>
            {submitError}
          </div>
        )}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          <button type="button" className="btn btn-sm" onClick={onCancelar} disabled={submitting}>
            Cancelar
          </button>
          {/* Pendientes 1812 (petición del usuario, 2026-12-27): "Avanzar a 2.3 →" ya no
              describe lo que hace el botón desde ADR-307 — reabrir "Capturar Reales" y
              volver a presionarlo NO avanza nada (la OE ya está cerrada), solo guarda la
              edición. "Guardar" es correcto en ambos casos (primera captura o reedición). */}
          <button
            type="button"
            className="btn btn-sm btn-teal"
            onClick={avanzar}
            disabled={submitting || algunaEnEdicion || hayDiasNuevosInvalidos}
            title={
              algunaEnEdicion
                ? "Cierra las filas que estás editando antes de avanzar."
                : hayDiasNuevosInvalidos
                  ? "Corrige o quita los días nuevos marcados en rojo antes de avanzar."
                  : undefined
            }
          >
            Guardar
          </button>
        </div>
      </div>
    </div>
  );
}
