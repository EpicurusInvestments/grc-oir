/** Alta de OrdenEstacion — pantalla completa (patrón form full-screen). Puede llegar ya
 * "amarrada" a una OrdenCliente (desde su detalle, botón "+ Asignar estaciones") o abrirse
 * suelta desde la lista de Órdenes de Transmisión, en cuyo caso primero hay que elegir la
 * Orden de Servicio de origen entre las elegibles (capturada o ya en estado 2; no
 * congeladas).
 *
 * Balance de spots en vivo + constructor de `periodo_transmision`, igual que en el
 * prototipo aprobado: nada se calcula "a mano", todo sale de `state/selectors.ts`.
 *
 * ADR-169 (petición del usuario): "Producto" y "Duración" se llenan desde el catálogo
 * `DuracionSpotCatalogo` ("Producto Duración", F0-06) — mismo patrón ya usado en Tarifa
 * (ADR-166) y "Orden de Servicio" (OrdenCliente, ADR-167/168): el select de Producto
 * lista los valores distintos y activos del catálogo; al elegir uno, el select de
 * Duración lista las `descripcion_duracion` de ESE producto, excluyendo siempre el
 * literal "sin resultado" (nunca se muestra como opción). Si no queda ninguna duración
 * real, el select de Duración se deshabilita ("Sin duración capturada para este
 * producto") pero SIN bloquear nada — Tarifa y el resto de los campos se habilitan en
 * cuanto se elige un Producto (antes dependían de Duración). La sugerencia de tarifa
 * del catálogo (`tarifaReferencia`) sigue funcionando igual: sigue siendo una
 * comparación de texto exacta contra `TarifaPlaza`, que también es texto libre desde
 * ADR-166.
 *
 * ADR-173 (petición del usuario): al CREAR una OE que llega ya amarrada a su OC
 * (`ocIdFijo`, el flujo normal desde "+ Asignar estaciones"), Producto/Duración
 * arrancan precargados con los de esa Orden de Servicio en vez de vacíos — el resto de
 * la pantalla (validaciones, habilitado/deshabilitado de Duración, sugerencia de
 * tarifa) no cambia en nada, el usuario sigue pudiendo editarlos como siempre.
 *
 * ADR-177 (petición del usuario): `tarifaReferencia` ahora también filtra por
 * Anunciante (`oc.anunciante_id`, heredado de la Orden de Servicio) — la llave de la
 * tarifa pasa a Anunciante+Emisora+Producto+Duración.
 *
 * ADR-182 (petición del usuario): la tarjeta "Orden de Servicio de origen" muestra
 * también el nombre del Anunciante (`findAnunciante(oc.anunciante_id)`, heredado —
 * `oc.anunciante_id` ya viene denormalizado en la Orden de Servicio) en cuanto `oc`
 * resuelve — tanto si llega ya amarrada (`ocIdFijo`/edición) como si se elige a mano en
 * el `SearchableSelect` (alta suelta).
 *
 * ADR-183 (petición del usuario): "Motivo del cambio de tarifa" deja de ser texto libre
 * y pasa a un select con las Descripciones del catálogo Constantes del Sistema, grupo
 * `MotivoCambio`, clave `CambioTarifa`/`CambioTarifa_N` — el MISMO catálogo que ya usa
 * `TarifaForm.tsx` (ADR-179). Cae a texto libre si el catálogo no tiene opciones activas.
 *
 * ADR-183b (petición del usuario, corrige el criterio de visibilidad de ADR-183): a
 * diferencia de Tarifa/Orden de Servicio (donde el campo queda SIEMPRE visible, solo
 * deshabilitado), aquí el campo se MUESTRA (siempre habilitado al mostrarse) SOLO si lo
 * ÚLTIMO que el usuario tocó fue la tarifa misma y de verdad diverge
 * (`tarifaEsUltimoCampoTocado`) — tocar después Estación, Producto, Duración o Spots
 * bonificables lo OCULTA de nuevo. Para no dejar un candado invisible (campo oculto pero
 * bloqueando Guardar sin forma de capturarlo), la obligatoriedad/auditoría del motivo
 * (`requiereMotivoTarifa`) sigue EXACTAMENTE la misma condición que su visibilidad:
 * tocar otro campo después de divergir "perdona" esa captura puntual (no se exige ni se
 * manda motivo), no solo oculta el control.
 */

import { useEffect, useMemo, useRef, useState } from "react";

import { useConstantes, useCrearMotivoCambio } from "@/modules/catalogos/constantesSistema/hooks";
import { useDuracionesSpot } from "@/modules/catalogos/duracionSpot/hooks";
import { SIN_RESULTADO } from "@/modules/catalogos/duracionSpot/types";
import { ApiRequestError } from "@/shared/lib/apiClient";
import type { HistorialCambio } from "@/shared/types";
import { MoneyInput, SavingOverlay, SearchableSelect } from "@/shared/ui";

import {
  asignarAudioDiaApi,
  listarAudiosOrdenEstacionApi,
  listarHistorialTarifaOrdenEstacionApi,
  subirMaterialStagingApi,
} from "../../adapters/escrituraApi";
import { ordenEstacionAudioFromApi } from "../../adapters/fromApi";
import { asignarPorPosicion, CalendarioPeriodoTransmision } from "../../components/CalendarioPeriodoTransmision";
import { PeriodoTransmisionGrid, problemasDeFila } from "../../components/PeriodoTransmisionGrid";
import { AUDIO_ORDEN_MAX_BYTES, EXTENSIONES_PELIGROSAS_FORMATO_REAL } from "../../constants";
import { descripcionEstacion, fmtFolio, fmtMonto, fmtPct } from "../../format";
import {
  esActivo,
  findAfiliado,
  findAnunciante,
  findEstacion,
  findPlaza,
  estaciones,
  tarifaReferencia,
} from "../../state/catalogosCache";
import { useOrdenes } from "../../state/OrdenesContext";
import type {
  OrdenCliente,
  OrdenEstacion,
  OrdenEstacionAudio,
  OrdenEstacionInput,
  PeriodoTransmisionRow,
} from "../../types";
import { MaterialATransmitir } from "./MaterialATransmitir";

const esSinResultado = (v: string) => v.trim().toLowerCase() === SIN_RESULTADO;

// ADR-183: clave base (sin sufijo) del grupo MotivoCambio reservada para esta tarifa —
// MISMO catálogo que ya usa TarifaForm.tsx (ADR-179) para editar tarifa_bruta/descuento_pct.
const CLAVE_BASE_MOTIVO_TARIFA = "cambiotarifa";

interface OrdenEstacionFormProps {
  /** Si viene fija (desde el detalle de una OC), aquí ya no se puede cambiar de OC. */
  ocIdFijo?: string;
  /** OE ya existente a corregir (edición). Si viene, el form arranca precargado y
   *  bloquea OC/estación — el backend real no permite reasignarlas por esta vía, solo
   *  corregir tarifa/días/observaciones (ver `FROZEN_STATES_OE` del backend). */
  oe?: OrdenEstacion;
  /** ADR-210 (petición del usuario): "Clonar" — al CREAR, precarga todos los campos con
   *  los de esta OE (Estación, Producto, Duración, Tarifa, Spots bonificables,
   *  Observaciones, el Período de transmisión completo y el Material a Transmitir), pero
   *  SIN activar modo edición (se crea una OE NUEVA, con su propio id). Ignorado si `oe`
   *  también viene (edición tiene prioridad — no debería pasar ambos a la vez). El
   *  Material a Transmitir se clona vía `audios_staging` (mismo mecanismo de ADR-109):
   *  se piden sus `ref` de S3 con `listarAudiosOrdenEstacionApi(clonarDesde.id)` y se
   *  mandan de vuelta tal cual al crear — SIN descargar/re-subir el archivo. Si esa
   *  consulta falla, el material simplemente se queda vacío (como cualquier alta nueva,
   *  el usuario lo sube a mano) en vez de bloquear el formulario. */
  clonarDesde?: OrdenEstacion;
  submitting?: boolean;
  submitError?: string | null;
  /** ADR-109: devuelve la OE creada/actualizada (con su id REAL) para que el propio
   *  formulario pueda subir el material a transmitir "pendiente" justo después de
   *  guardar — `undefined` si `onGuardar` falló (el formulario simplemente no sube
   *  nada; el error ya lo muestra `submitError`, que sigue siendo responsabilidad del
   *  padre). */
  onGuardar: (ocId: string, input: OrdenEstacionInput) => Promise<OrdenEstacion | undefined>;
  /** Al CREAR, manda la OC de origen elegida (si ya hay una) para que el padre pueda
   *  regresar a "Órdenes de Servicio" ubicada ahí — `undefined` en edición (no aplica,
   *  ahí Cancelar solo vuelve al detalle de la propia OE). */
  onCancelar: (ocId?: string) => void;
}

const OC_ELEGIBLE = (oc: OrdenCliente) => oc.estatus_orden === "orden_cliente_con_vobo" || oc.estatus_orden === "orden_interna";

export function OrdenEstacionForm({ ocIdFijo, oe, clonarDesde, submitting, submitError, onGuardar, onCancelar }: OrdenEstacionFormProps) {
  const isEdit = oe != null;
  // ADR-210: fuente de los valores iniciales — al editar, la propia OE; al clonar (solo
  // si NO se está editando), la OE de origen de "Clonar". `periodo` se trata aparte más
  // abajo (las filas clonadas no pueden traer ids/audio de la OE anterior).
  const origen = oe ?? (!isEdit ? clonarDesde : undefined);
  const { state, cancelarDia } = useOrdenes();
  const [ocId, setOcId] = useState<string>(ocIdFijo ?? origen?.orden_id ?? "");
  const [estacionId, setEstacionId] = useState(origen?.estacion_id ?? "");
  // ADR-173 (petición del usuario): al CREAR una OE ya amarrada a una OC (llega con
  // `ocIdFijo`, el flujo normal desde "+ Asignar estaciones" de la Orden de Servicio),
  // Producto/Duración se precargan con los que esa OC capturó — el usuario los puede
  // cambiar igual, es solo el valor inicial. Si la OC no capturó Duración (quedó sin
  // seleccionar o es el literal "sin resultado"), arranca vacía — el que el select se
  // deshabilite o no sigue siendo el mismo criterio de siempre (si el producto tiene
  // duraciones reales en el catálogo), sin ningún cambio ahí.
  const ocOrigen = !isEdit && ocIdFijo ? state.ordenesCliente.find((o) => o.id === ocIdFijo) : undefined;
  const [productoTarifa, setProductoTarifa] = useState(origen?.producto_tarifa ?? ocOrigen?.producto_tarifa ?? "");
  const duracionInicial = origen?.duracion_spot ?? ocOrigen?.duracion_spot ?? "";
  const [duracionSpot, setDuracionSpot] = useState(
    duracionInicial && !esSinResultado(duracionInicial) ? duracionInicial : "",
  );
  const [precioSpot, setPrecioSpot] = useState(origen ? String(origen.precio_spot) : "");
  const [motivoCambioTarifa, setMotivoCambioTarifa] = useState("");
  // Bug corregido (petición del usuario, con captura — mismo fix que en
  // OrdenClienteForm.tsx/ADR-250): al reabrir para editar, el motivo de un cambio de
  // tarifa anterior nunca se recargaba aquí (solo vivía en `LogCambioParametro`, ya
  // consumido en el panel de SOLO LECTURA de `OrdenEstacionDetailPanel.tsx` vía
  // `historial-tarifa`, nunca en este formulario). Se trae el mismo historial y se
  // precarga el motivo MÁS RECIENTE para `precio_spot` — editable, no se exige de nuevo
  // si no se vuelve a tocar la tarifa (eso sigue gobernado por `requiereMotivoTarifa`,
  // sin cambios).
  const [historialTarifa, setHistorialTarifa] = useState<HistorialCambio[]>([]);
  useEffect(() => {
    if (!oe) return;
    let cancelado = false;
    listarHistorialTarifaOrdenEstacionApi(oe.id)
      .then((dtos) => {
        if (!cancelado) setHistorialTarifa(dtos);
      })
      .catch(() => {});
    return () => {
      cancelado = true;
    };
  }, [oe]);
  useEffect(() => {
    const ultimo = [...historialTarifa]
      .filter((h) => h.campo === "precio_spot" && h.motivo_cambio)
      .sort((a, b) => b.fecha_cambio.localeCompare(a.fecha_cambio))[0];
    if (ultimo?.motivo_cambio) setMotivoCambioTarifa(ultimo.motivo_cambio);
  }, [historialTarifa]);
  // ADR-183b (petición del usuario): "Motivo del cambio de tarifa" solo se MUESTRA si lo
  // último que el usuario tocó fue la tarifa misma (y de verdad diverge) — tocar después
  // cualquier otro campo de esta sección (Estación, Producto, Duración, Spots
  // bonificables) lo OCULTA, aunque el precio siga divergiendo numéricamente.
  const [tarifaEsUltimoCampoTocado, setTarifaEsUltimoCampoTocado] = useState(false);
  const [spotsBonificables, setSpotsBonificables] = useState(origen ? String(origen.cantidad_spots_bonificables) : "0");
  // Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): tarifa de VENTA
  // (lo que se le cobra al cliente) — antes vivía una sola vez en toda la Orden de
  // Servicio, ahora se captura aquí, por estación, igual que la de costo de arriba.
  const [precioUnitarioCliente, setPrecioUnitarioCliente] = useState(
    origen ? String(origen.precio_unitario_cliente) : "",
  );
  const [spotsBonificablesCliente, setSpotsBonificablesCliente] = useState(
    origen ? String(origen.cantidad_spots_bonificables_cliente) : "0",
  );
  const [observaciones, setObservaciones] = useState(origen?.observaciones_estacion ?? "");
  // ADR-210: al clonar, las filas se copian SIN `orden_estacion_dia_id` (no existen
  // todavía — son días NUEVOS), SIN `orden_estacion_audio_id` (el audio de la OE
  // anterior no aplica aquí) y SIN `cancelada` (historial de la OE anterior, no de
  // esta). Al editar, se usa la propia OE tal cual, como siempre.
  const [periodo, setPeriodo] = useState<PeriodoTransmisionRow[]>(() => {
    if (oe) return oe.periodo_transmision;
    if (clonarDesde) {
      return clonarDesde.periodo_transmision.map((p) => ({
        fecha: p.fecha,
        hora_inicio: p.hora_inicio,
        hora_termino: p.hora_termino,
        spots_diarios: p.spots_diarios,
      }));
    }
    return [];
  });
  // ADR-103: "Material a Transmitir" solo existe en edición (subir un audio necesita un
  // orden_estacion_id real) — se recarga cada vez que cambia la OE en edición.
  const [audios, setAudios] = useState<OrdenEstacionAudio[]>([]);
  useEffect(() => {
    if (!oe) {
      setAudios([]);
      return;
    }
    let cancelado = false;
    listarAudiosOrdenEstacionApi(oe.id).then((dtos) => {
      if (!cancelado) setAudios(dtos.map(ordenEstacionAudioFromApi));
    });
    return () => {
      cancelado = true;
    };
  }, [oe]);

  // ADR-109: al CREAR, todavía no hay `orden_estacion_id` real contra el que colgar un
  // `OrdenEstacionAudio` — pero SÍ se puede subir el ARCHIVO a S3 de inmediato (mismo
  // mecanismo ya usado para el PDF de la Orden de Servicio: un endpoint "staging" sin
  // ningún id de padre, `POST /ordenes/material-staging`). Se guarda el `ref` devuelto
  // (no el `File`) y se manda en `audios_staging` al crear la OE — el servicio crea las
  // filas reales en ESE mismo orden. Al EDITAR, el material se sigue subiendo con el
  // endpoint dedicado de siempre vía `MaterialATransmitir` (más abajo) — no aplica aquí.
  const [audiosStaging, setAudiosStaging] = useState<{ ref: string; nombre_archivo: string }[]>([]);
  const [errorAudioStaging, setErrorAudioStaging] = useState<string | null>(null);
  const [subiendoAudioStaging, setSubiendoAudioStaging] = useState(false);
  const audiosInputRef = useRef<HTMLInputElement>(null);

  // ADR-210 (petición del usuario): al CLONAR, el Material a Transmitir de la OE de
  // origen se clona también — se piden sus `ref` de S3 (ya expuestos por el backend,
  // mismo campo que devuelve el alta de un audio nuevo) y se precargan en
  // `audiosStaging`, igual que si el usuario los acabara de subir él mismo en ESTA
  // captura (incluido el orden — `OrdenEstacionAudioRead.orden`/posición de la lista).
  // No se descarga ni re-sube ningún archivo. Si la consulta falla, el material
  // simplemente se queda vacío — no bloquea el formulario, el usuario lo sube a mano.
  const [cargandoAudiosClon, setCargandoAudiosClon] = useState(() => clonarDesde != null);
  useEffect(() => {
    if (!clonarDesde) return;
    let cancelado = false;
    listarAudiosOrdenEstacionApi(clonarDesde.id)
      .then((dtos) => {
        if (cancelado) return;
        const ordenados = [...dtos].sort((a, b) => a.orden - b.orden);
        setAudiosStaging(ordenados.map((dto) => ({ ref: dto.ref, nombre_archivo: dto.nombre_archivo })));
        // Fix (reportado por el usuario): el material clonado aparecía en la lista de
        // arriba, pero ningún día de la tabla lo traía YA elegido en su columna "Material
        // a Transmitir" — las filas clonadas nacen sin `orden_estacion_audio_id` (son
        // días nuevos, ver más arriba) y esta columna, a diferencia de la vista de solo
        // lectura, NO calcula un default por posición cuando se puede editar
        // (`materialesAsignados`, `PeriodoTransmisionGrid.tsx` — a propósito, para no
        // inventarle una selección al usuario en una captura normal). Al clonar sí hay
        // algo que traer, en 2 pasos:
        //  1) El `orden_estacion_audio_id` (id REAL, de la OE anterior) de cada día
        //     clonado se remapea al `ref` (id de staging) del MISMO audio ya clonado
        //     arriba — por índice posicional, ya que el período clonado es un mapeo 1:1
        //     de `clonarDesde.periodo_transmision`.
        //  2) ADR-107: un día SIN `orden_estacion_audio_id` propio no significa "sin
        //     material" — usa el DEFAULT por posición (mismo criterio que
        //     `materialesConVistaPrevia`, la vista de solo lectura, y que "Generar desde
        //     calendario" ya hornea al generar). Como la vista EDITABLE nunca lo calcula
        //     sola, se hornea aquí también — agrupado por fecha, igual que la tabla.
        const refPorAudioIdViejo = new Map(dtos.map((dto) => [dto.orden_estacion_audio_id, dto.ref]));
        const refsOrdenados = ordenados.map((dto) => dto.ref);
        setPeriodo((prev) => {
          if (prev.length !== clonarDesde.periodo_transmision.length) return prev;
          const remapeado = prev.map((row, i) => {
            const audioIdViejo = clonarDesde.periodo_transmision[i]?.orden_estacion_audio_id;
            const ref = audioIdViejo ? refPorAudioIdViejo.get(audioIdViejo) : undefined;
            return ref ? { ...row, orden_estacion_audio_id: ref } : row;
          });
          if (refsOrdenados.length === 0) return remapeado;
          const indicesSinMaterialPorFecha = new Map<string, number[]>();
          remapeado.forEach((row, i) => {
            if (row.orden_estacion_audio_id) return;
            const indices = indicesSinMaterialPorFecha.get(row.fecha) ?? [];
            indices.push(i);
            indicesSinMaterialPorFecha.set(row.fecha, indices);
          });
          if (indicesSinMaterialPorFecha.size === 0) return remapeado;
          const resultado = [...remapeado];
          for (const indices of indicesSinMaterialPorFecha.values()) {
            const porPosicion = asignarPorPosicion(refsOrdenados, indices.length);
            indices.forEach((idx, pos) => {
              const ref = porPosicion[pos];
              if (ref) resultado[idx] = { ...resultado[idx], orden_estacion_audio_id: ref };
            });
          }
          return resultado;
        });
      })
      .catch(() => {
        /* El material clonado queda vacío; el usuario lo sube de nuevo, como en cualquier alta. */
      })
      .finally(() => {
        if (!cancelado) setCargandoAudiosClon(false);
      });
    return () => {
      cancelado = true;
    };
    // Solo al montar: `clonarDesde` es estable durante toda la vida de este formulario
    // (ver `OrdenEstacionListPage.tsx`, que remonta con una `key` distinta en vez de
    // cambiar la prop sobre la misma instancia).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ADR-197 (petición del usuario, mismo criterio que `MaterialATransmitir.tsx`): se
  // pueden elegir varios archivos de un jalón en vez de uno por uno; se suben EN ORDEN
  // (no en paralelo) porque ese orden define la posición de cada spot (ADR-187). Un
  // archivo inválido o que falla no detiene a los demás.
  //
  // Pendientes 1812 (corrige un bug real, petición del usuario con captura): mismo
  // fix que `MaterialATransmitir.tsx` — el `FileList` de una selección múltiple
  // (Ctrl/Shift-clic) no respeta el orden de clics; se ordenan por nombre antes de
  // subir para que el #1/#2... sea predecible.
  const onElegirAudioStaging = async (archivos: FileList | null) => {
    setErrorAudioStaging(null);
    if (!archivos || archivos.length === 0) return;
    const ordenados = Array.from(archivos).sort((a, b) =>
      a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }),
    );
    const errores: string[] = [];
    setSubiendoAudioStaging(true);
    try {
      for (const archivo of ordenados) {
        // ADR-266 (petición del usuario, con captura): ya NO es lista blanca de audio —
        // mismo criterio que `MaterialATransmitir.tsx` (acepta cualquier formato salvo
        // ejecutables/scripts; el backend revalida siempre).
        const ext = archivo.name.split(".").pop()?.toLowerCase() ?? "";
        if ((EXTENSIONES_PELIGROSAS_FORMATO_REAL as readonly string[]).includes(ext)) {
          errores.push(`${archivo.name}: formato ejecutable/script no permitido (.${ext}).`);
          continue;
        }
        if (archivo.size > AUDIO_ORDEN_MAX_BYTES) {
          errores.push(
            `${archivo.name}: excede el tamaño máximo permitido (${Math.round(AUDIO_ORDEN_MAX_BYTES / 1024 / 1024)} MB).`,
          );
          continue;
        }
        try {
          const dto = await subirMaterialStagingApi(archivo);
          setAudiosStaging((prev) => [...prev, { ref: dto.ref, nombre_archivo: dto.nombre_archivo }]);
        } catch (e) {
          errores.push(`${archivo.name}: ${e instanceof ApiRequestError ? e.message : "no se pudo subir"}.`);
        }
      }
    } finally {
      setSubiendoAudioStaging(false);
      if (audiosInputRef.current) audiosInputRef.current.value = "";
    }
    if (errores.length > 0) setErrorAudioStaging(errores.join(" "));
  };
  const quitarAudioStaging = (idx: number) =>
    setAudiosStaging((prev) => prev.filter((_, i) => i !== idx));

  // Vista previa para la tabla: en edición, los audios YA subidos a la OE; al crear, los
  // que ya se subieron a S3 en este mismo formulario (staging) — para que el default se
  // vea de inmediato, sin esperar a guardar la orden.
  const audiosVistaPrevia: OrdenEstacionAudio[] = isEdit
    ? audios
    : audiosStaging.map((a, i) => ({ id: a.ref, nombre_archivo: a.nombre_archivo, orden: i, ref: a.ref }));
  // ADR-110 (petición del usuario): "Material a Transmitir" pasa a ser OBLIGATORIO
  // para CREAR — se necesita al menos un audio subido antes de poder generar/capturar
  // fechas. Editar una OE que ya tenía días capturados de ANTES de esta regla no debe
  // quedar bloqueada retroactivamente solo porque no tiene material (todavía) — por
  // eso `isEdit` exime la regla aquí.
  const hayMaterial = isEdit || audiosVistaPrevia.length > 0;

  const onAsignarAudio = (diaId: string, audioId: string | null) => {
    if (!oe) return;
    const anterior = periodo.find((r) => r.orden_estacion_dia_id === diaId)?.orden_estacion_audio_id ?? null;
    // Optimista: el endpoint es dedicado e inmediato (no se acumula con "Guardar"), así
    // que se refleja en la fila de inmediato en vez de esperar una recarga completa; si
    // la llamada falla, se revierte al valor anterior.
    setPeriodo((rows) =>
      rows.map((r) => (r.orden_estacion_dia_id === diaId ? { ...r, orden_estacion_audio_id: audioId } : r)),
    );
    asignarAudioDiaApi(oe.id, diaId, audioId).catch(() => {
      setPeriodo((rows) =>
        rows.map((r) => (r.orden_estacion_dia_id === diaId ? { ...r, orden_estacion_audio_id: anterior } : r)),
      );
    });
  };

  const [errorCancelarDia, setErrorCancelarDia] = useState<string | null>(null);
  const onCancelarDia = async (diaId: string, motivo: string) => {
    if (!oe) return;
    setErrorCancelarDia(null);
    // Optimista, igual que `onAsignarAudio` — si el backend rechaza (p.ej. excedería los
    // spots bonificables restantes), se revierte y se muestra el motivo del rechazo.
    setPeriodo((rows) => rows.map((r) => (r.orden_estacion_dia_id === diaId ? { ...r, cancelada: true } : r)));
    try {
      await cancelarDia(oe.id, diaId, motivo);
    } catch (e) {
      setPeriodo((rows) => rows.map((r) => (r.orden_estacion_dia_id === diaId ? { ...r, cancelada: false } : r)));
      setErrorCancelarDia(e instanceof ApiRequestError ? e.message : "No se pudo cancelar la transmisión de ese día.");
    }
  };

  const ocsElegibles = state.ordenesCliente.filter(OC_ELEGIBLE);
  const oc = ocId ? state.ordenesCliente.find((o) => o.id === ocId) : undefined;

  const estacion = estacionId ? findEstacion(estacionId) : undefined;
  const afiliado = estacion ? findAfiliado(estacion.afiliado_id) : undefined;
  const plaza = estacion ? findPlaza(estacion.plaza_id) : undefined;

  // ── Producto/Duración desde el catálogo "Producto Duración" (ADR-169) ─────────
  const catalogoDuraciones = useDuracionesSpot().useList({ activo: true, size: 100 });
  const entradasDuracion = useMemo(
    () => catalogoDuraciones.data?.items ?? [],
    [catalogoDuraciones.data],
  );

  const productosDuracion = useMemo(() => {
    const vistos = new Map<string, string>();
    for (const e of entradasDuracion) vistos.set(e.producto.trim().toLowerCase(), e.producto);
    // Respaldo: el producto ya elegido (de una OE existente al editar, o precargado
    // desde la OC de origen al crear — ADR-173) que todavía no esté en el catálogo no
    // debe perder su valor.
    if (productoTarifa && !vistos.has(productoTarifa.trim().toLowerCase())) {
      vistos.set(productoTarifa.trim().toLowerCase(), productoTarifa);
    }
    return [...vistos.values()].sort((a, b) => a.localeCompare(b, "es"));
  }, [entradasDuracion, productoTarifa]);

  const duracionesDelProducto = useMemo(() => {
    const delProducto = entradasDuracion.filter(
      (e) => e.producto.trim().toLowerCase() === productoTarifa.trim().toLowerCase(),
    );
    const vistos = new Map<string, string>();
    for (const e of delProducto) {
      if (esSinResultado(e.descripcion_duracion)) continue;
      vistos.set(e.descripcion_duracion.trim().toLowerCase(), e.descripcion_duracion);
    }
    // Mismo respaldo que arriba: la duración ya elegida (de una OE existente al editar,
    // o precargada desde la OC de origen al crear — ADR-173) que todavía no esté en el
    // catálogo para ESTE producto no debe perder su valor. Cambiar de producto siempre
    // limpia `duracionSpot` (ver su `onChange`), así que esto nunca arrastra una
    // duración de un producto distinto al ya seleccionado.
    if (duracionSpot && !esSinResultado(duracionSpot) && !vistos.has(duracionSpot.trim().toLowerCase())) {
      vistos.set(duracionSpot.trim().toLowerCase(), duracionSpot);
    }
    return [...vistos.values()];
  }, [entradasDuracion, productoTarifa, duracionSpot]);

  // ADR-102/ADR-106: tarifa ACTIVA del catálogo para (estación, duración — capturada POR
  // ESTACIÓN, ya no heredada de la orden —, producto). Sin ella no hay nada que
  // sugerir/auditar: precio_spot sigue siendo 100% libre, igual que antes.
  // ADR-158: ya no filtra por tipo de señal — se retiró de TarifaPlaza (es propiedad de
  // la Estación, ya implícita en `estacion.id`).
  const tarifaSugerida = useMemo(() => {
    if (!estacion || !productoTarifa || !duracionSpot) return undefined;
    return tarifaReferencia(estacion.id, duracionSpot, productoTarifa, oc?.anunciante_id);
  }, [estacion, productoTarifa, duracionSpot, oc?.anunciante_id]);

  // ADR-183: Descripciones del catálogo Constantes del Sistema (grupo MotivoCambio,
  // clave CambioTarifa/CambioTarifa_N — ADR-178, mismo que ya usa Tarifa, ADR-179) para
  // el select de "Motivo del cambio de tarifa".
  const motivosTarifaQuery = useConstantes().useList({ grupo: "MotivoCambio", activo: true, size: 100 });
  const motivosCambioTarifa = useMemo(() => {
    const items = motivosTarifaQuery.data?.items ?? [];
    return items.filter((c) => {
      const clave = c.clave.trim().toLowerCase();
      return clave === CLAVE_BASE_MOTIVO_TARIFA || clave.startsWith(`${CLAVE_BASE_MOTIVO_TARIFA}_`);
    });
  }, [motivosTarifaQuery.data]);
  // ADR-246 (petición del usuario): combo "creatable" — si el motivo escrito no está en
  // el catálogo, se ofrece crearlo ahí mismo (alta automática, grupo MotivoCambio, clave
  // CambioTarifa_N). Reemplaza el fallback a texto libre de ADR-183.
  const crearMotivoTarifa = useCrearMotivoCambio();

  // Auto-carga `precioSpot` con la tarifa sugerida SOLO si el campo está vacío o todavía
  // tiene la ÚLTIMA sugerencia sin tocar — así no pisa un valor que el usuario ya escribió
  // a mano (ni el que ya traía una OE existente al editar). ADR-170 (petición del
  // usuario): cambiar de Producto o Duración ahora limpia `precioSpot` explícitamente
  // (ver los `onChange` de ambos selects) ANTES de que este efecto corra — así, aunque
  // el usuario haya editado la tarifa a mano, cambiar de combinación siempre la
  // reemplaza por la nueva sugerencia (o la deja vacía si no hay ninguna), en vez de
  // arrastrar el valor editado.
  const ultimaSugeridaRef = useRef<string | null>(null);
  useEffect(() => {
    // ADR-115 (fix): el valor "anterior" se captura en un `const` ANTES de mutar el ref —
    // el callback de `setPrecioSpot` no corre de inmediato (React lo difiere a cuando
    // procesa la cola de estado), así que si el callback leyera `ultimaSugeridaRef.current`
    // directo, para entonces el ref ya habría sido reescrito por la línea de abajo (mismo
    // efecto, ejecutada síncrona) y SIEMPRE vería el valor NUEVO en vez del viejo —
    // rompía justo el caso de "sin tarifa": el campo nunca se vaciaba porque la
    // comparación terminaba comparando contra `null` en vez del precio realmente
    // sugerido antes.
    const anteriorSugerida = ultimaSugeridaRef.current;
    if (!tarifaSugerida) {
      // Esta combinación (estación/producto/duración) no tiene tarifa en el catálogo: el
      // campo debe quedar VACÍO para que el usuario la capture — no debe arrastrar el
      // valor de la ÚLTIMA combinación que sí tenía tarifa. Un valor tecleado a mano
      // (que no coincide con la última sugerencia) se respeta.
      setPrecioSpot((actual) => (actual === "" || actual === anteriorSugerida ? "" : actual));
      ultimaSugeridaRef.current = null;
      return;
    }
    const sugerida = String(tarifaSugerida.tarifa_neta);
    setPrecioSpot((actual) => (actual === "" || actual === anteriorSugerida ? sugerida : actual));
    ultimaSugeridaRef.current = sugerida;
  }, [tarifaSugerida]);

  // ADR-210 (fix, reportado por el usuario): al CLONAR una OE cuya tarifa ya diverge de
  // la sugerida del catálogo (la OE original la tenía ajustada a mano, con su propio
  // motivo ya auditado), nada cuenta como "tocado" al montar — `requiereMotivoTarifa`
  // seguía en `false`, así que el selector de motivo ni siquiera se mostraba, pero el
  // backend SÍ exige el motivo en todo alta con tarifa divergente (a diferencia de
  // editar, aquí no hay un motivo previo en el registro que ya la justifique) y
  // rechazaba el guardado con un error sin forma de corregirlo. Se marca la tarifa como
  // "tocada" en cuanto se detecta la divergencia al clonar, para que el selector
  // aparezca desde el primer render — SOLO al montar, nunca en renders posteriores
  // (los cambios del usuario ya los maneja la lógica normal de "último campo tocado").
  const clonoTarifaDivergenteRef = useRef(false);
  useEffect(() => {
    if (clonoTarifaDivergenteRef.current) return;
    if (!clonarDesde || !tarifaSugerida) return;
    clonoTarifaDivergenteRef.current = true;
    if ((Number(precioSpot) || 0) !== tarifaSugerida.tarifa_neta) setTarifaEsUltimoCampoTocado(true);
  }, [clonarDesde, tarifaSugerida, precioSpot]);

  // Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): ya no hay un
  // balance de spots contra `OrdenCliente.total_spots` que mostrar (ya no es un
  // presupuesto capturado, es un rollup — ver `orden_cliente.py`/`selectors.ts`). Se
  // quita la sección "Distribución de spots por estación" de este formulario.
  // ADR-104: un día cancelado libera su cupo — no cuenta para el importe.
  const totalEstaOI = periodo.reduce((s, p) => (p.cancelada ? s : s + (p.spots_diarios || 0)), 0);

  const precio = Number(precioSpot) || 0;
  const bonificablesRaw = Number(spotsBonificables) || 0;
  const bonificablesExcede = bonificablesRaw > totalEstaOI;
  // ADR-068: los bonificables reducen el Importe, no los spots asignados.
  const spotsFacturables = Math.max(totalEstaOI - bonificablesRaw, 0);
  const importe = spotsFacturables * precio;

  // Lado VENTA (al cliente) — misma fórmula que el costo de arriba, con la tarifa propia
  // de esta estación.
  const precioVenta = Number(precioUnitarioCliente) || 0;
  const bonificablesClienteRaw = Number(spotsBonificablesCliente) || 0;
  const bonificablesClienteExcede = bonificablesClienteRaw > totalEstaOI;
  const spotsFacturablesCliente = Math.max(totalEstaOI - bonificablesClienteRaw, 0);
  const subtotalVenta = spotsFacturablesCliente * precioVenta;
  const montoUtilidad = subtotalVenta - importe;
  const pctUtilidad = subtotalVenta > 0 ? (montoUtilidad / subtotalVenta) * 100 : 0;

  // ADR-222 (petición del usuario, revierte ADR-101): la tarifa de costo YA NO puede
  // superar la tarifa de VENTA de esta misma estación (antes comparaba contra
  // `OrdenCliente.precio_unitario`, una sola tarifa para toda la orden) — ver el error
  // más abajo que bloquea "Guardar".

  // ADR-102: solo se exige motivo cuando el precio final se APARTA de la tarifa
  // sugerida — coincidir con ella (o no tener ninguna tarifa capturada) no audita nada.
  // ADR-162: en edición, además debe haber CAMBIADO respecto al precio ya guardado
  // (`oe.precio_spot`) — si no se tocó, la divergencia con el catálogo ya se justificó
  // antes; volver a pedir el motivo en cada edición solo duplicaba el log de auditoría.
  const tarifaDivergente =
    tarifaSugerida != null &&
    precio !== tarifaSugerida.tarifa_neta &&
    (!isEdit || precio !== oe!.precio_spot);
  // ADR-183b (petición del usuario): el motivo solo se EXIGE (y se manda) si lo último
  // que el usuario tocó fue la tarifa misma — tocar después Estación/Producto/Duración/
  // Spots bonificables "perdona" la divergencia para esta captura (ya no se le pide ni
  // se audita), evitando que el campo quede oculto pero bloqueando Guardar sin forma de
  // capturarlo.
  const requiereMotivoTarifa = tarifaDivergente && tarifaEsUltimoCampoTocado;

  const errores: string[] = [];
  if (!oc) errores.push("Selecciona la Orden de Servicio de origen.");
  if (oc && !estacionId) errores.push("Selecciona una estación.");
  // Solo obligatorio al CREAR (mismo criterio que el backend: `OrdenEstacionCreate.producto_tarifa`
  // es requerido, `OrdenEstacionUpdate.producto_tarifa` es opcional) — así una OE existente sin
  // este dato (sembrada antes de ADR-102) sigue editable sin forzar a elegirlo primero.
  if (oc && !isEdit && !productoTarifa) errores.push("Selecciona el producto.");
  // ADR-169 (petición del usuario): Duración ya NO es obligatoria — un producto sin
  // ninguna duración real en el catálogo (p.ej. Mención) puede quedarse sin capturar,
  // sin bloquear el resto de la Orden de Transmisión.
  if (oc && (!precioSpot.trim() || precio <= 0)) errores.push("Captura una tarifa por spot mayor a 0.");
  if (oc && (!precioUnitarioCliente.trim() || precioVenta <= 0)) errores.push("Captura una tarifa de venta mayor a 0.");
  if (requiereMotivoTarifa && !motivoCambioTarifa.trim()) {
    errores.push("El precio no coincide con la tarifa sugerida del catálogo: captura el motivo del cambio.");
  }
  // ADR-110: "Material a Transmitir" es obligatorio — sin al menos un audio no tiene
  // sentido capturar fechas (no habría qué transmitir ese día).
  if (oc && !hayMaterial) errores.push("Sube al menos un material a transmitir.");
  if (periodo.length === 0) errores.push("Captura al menos un día de transmisión.");
  periodo.forEach((p, i) => {
    const problemas = oc ? problemasDeFila(p, { inicio: oc.fecha_inicio_campania, fin: oc.fecha_fin_campania }) : [];
    if (problemas.length > 0) errores.push(`Día ${i + 1}: ${problemas[0]}`);
  });
  if (bonificablesExcede) errores.push(`Los spots bonificables (${bonificablesRaw}) no pueden exceder los spots asignados de esta OI (${totalEstaOI}).`);
  if (bonificablesClienteExcede) errores.push(`Los spots bonificables al cliente (${bonificablesClienteRaw}) no pueden exceder los spots asignados de esta OI (${totalEstaOI}).`);
  // ADR-222 (petición del usuario, revierte ADR-101): la tarifa de COSTO ya NO puede
  // exceder la tarifa de VENTA de esta misma estación (antes comparaba contra
  // `OrdenCliente.precio_unitario`, una sola tarifa para toda la orden) — antes se
  // permitía (margen OIR negativo) y una tarifa desproporcionada terminaba tronando en
  // el backend con un "Network Error" poco claro (bug reportado 2026-10-30). Se valida
  // aquí también para avisar ANTES de guardar, mismo criterio que
  // `_validar_costo_no_excede_venta` en `orden_estacion.py`.
  if (oc && precioVenta > 0 && precio > precioVenta) {
    errores.push(
      `La tarifa de costo ($${precio.toLocaleString("es-MX")}) no puede exceder la tarifa de venta de esta estación ($${precioVenta.toLocaleString("es-MX")}).`
    );
  }

  const listo = errores.length === 0;

  const onEstacionChange = (id: string) => {
    // ADR-199 (petición del usuario): CAMBIAR de una estación a otra, en el alta (el
    // select va deshabilitado al editar, `disabled={isEdit}` arriba — esto nunca corre
    // ahí), limpia Producto/Duración/Tarifa — la tarifa es específica de
    // Estación+Producto+Duración (ADR-177/166), así que arrastrar los valores de la
    // estación anterior podía dejar una tarifa que no corresponde a la nueva emisora.
    // Mismo criterio que ya usan los `onChange` de Producto/Duración (ADR-170).
    // Solo aplica si YA había una estación elegida (`estacionId` previo no vacío): la
    // PRIMERA selección (de "Selecciona…" a una estación) no debe limpiar nada, porque
    // ahí es cuando ADR-173 precarga Producto/Duración desde la OC de origen — limpiar
    // en ese momento los borraría antes de que el usuario los viera.
    //
    // Bug corregido (petición del usuario, 2026-12-21): en el flujo CLONADO
    // (`clonarDesde`), `estacionId` YA llega poblado desde el montaje (ADR-210) — con la
    // condición original (`if (estacionId)` a secas) esto se disparaba desde el PRIMER
    // cambio de estación que hiciera el usuario, perdiendo Producto/Duración/Tarifa
    // clonados sin que nada los volviera a llenar. Al clonar, cambiar de estación debe
    // CONSERVARLOS: la tarifa sugerida del catálogo (`tarifaSugerida`, más arriba) ya se
    // recalcula sola en cuanto cambia `estacionId` (sigue dependiendo de Estación+
    // Producto+Duración) y actualiza `precioSpot` automáticamente si hay una sugerencia
    // distinta para la estación nueva — no hace falta limpiar nada a mano aquí.
    if (estacionId && !clonarDesde) {
      setProductoTarifa("");
      setDuracionSpot("");
      setPrecioSpot("");
    }
    setEstacionId(id);
    setTarifaEsUltimoCampoTocado(false);
  };

  const guardar = async () => {
    if (!oc || !listo) return;
    const input: OrdenEstacionInput = {
      estacion_id: estacionId,
      plaza_id: estacion!.plaza_id,
      producto_tarifa: productoTarifa || undefined,
      duracion_spot: duracionSpot || undefined,
      precio_spot: precio,
      cantidad_spots_bonificables: bonificablesRaw,
      precio_unitario_cliente: precioVenta,
      cantidad_spots_bonificables_cliente: bonificablesClienteRaw,
      periodo_transmision: periodo,
      observaciones_estacion: observaciones.trim(),
      motivo_cambio_tarifa: requiereMotivoTarifa ? motivoCambioTarifa.trim() : undefined,
      // ADR-109: ya subidos a S3 (staging) — el backend crea las filas reales al crear
      // la OE, en este mismo orden.
      audios_staging: !isEdit && audiosStaging.length > 0 ? audiosStaging : undefined,
    };
    await onGuardar(oc.id, input);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", minHeight: 0 }}>
      <SavingOverlay visible={submitting} />
      <div className="cat-header">
        <div className="cat-title">
          {oe
            ? `Editar: ${fmtFolio(oe.folio_orden_interna)}`
            : clonarDesde
              ? `Nueva Orden de Transmisión (clonada de ${fmtFolio(clonarDesde.folio_orden_interna)})`
              : "Nueva Orden de Transmisión"}
        </div>
      </div>

      <div style={{ flex: 1, overflow: "auto", padding: 22, display: "grid", gridTemplateColumns: "1fr 320px", gap: 24, alignContent: "start" }}>
        <div>
          <div className="form-card" style={{ position: "relative" }}>
            {/* ADR-198b/c (petición del usuario): "Anunciante" (título) va en la MISMA
                fila que "Orden de Servicio de origen" y su valor va debajo, al mismo
                nivel que el folio/selector — misma estructura de 2 renglones que la
                columna izquierda, en espejo. Se posiciona con `position: absolute`
                (esquina superior derecha de la tarjeta, que lleva `position:
                relative`) en vez de reordenar el DOM: el título debe seguir siendo el
                hermano INMEDIATO del campo folio/selector — así lo espera
                `fieldByLabelText` (helper de pruebas que busca "la etiqueta visible
                seguida de su campo", documentado en `domHelpers.ts`) — insertarlo entre
                ambos rompía esas pruebas.
                `top`/`right: 18px` (no `0`) porque `position: absolute` se posiciona
                contra el borde de la tarjeta, SIN el padding de 18px que sí respeta el
                contenido normal (título/folio) — con `0` quedaba más arriba/más a la
                derecha que ellos. El título conserva el `marginBottom: 14px` normal de
                `.form-card-title` (no se fuerza a 0) para que su valor quede separado
                exactamente igual que el folio lo está de su propio título. */}
            <div className="form-card-title">Orden de Servicio de origen</div>
            {/* ADR-198d (petición del usuario): al CREAR suelto (sin `ocIdFijo`), el
                `SearchableSelect` de la OC se estiraba a TODO el ancho de la tarjeta
                (su `.fi` es `width: 100%` del contenedor) — antes lo acotaba el
                `flexGrow: 1` en un flex de 2 columnas junto al Anunciante; al mover el
                Anunciante a `position: absolute` (ADR-198b) ese contenedor se quedó
                sin hermano que lo limitara. `maxWidth` fijo lo acota sin afectar el
                caso ya resuelto (folio en texto, `.fv.mono`, siempre corto). */}
            <div style={{ maxWidth: 420 }}>
              {ocIdFijo || isEdit ? (
                <div className="fv mono">{oc ? fmtFolio(oc.folio_orden) : null}</div>
              ) : (
                <>
                  <SearchableSelect
                    value={ocId}
                    onChange={setOcId}
                    options={ocsElegibles.map((o) => ({ value: o.id, label: `${o.folio_orden} — ${o.numero_orden_cliente}` }))}
                  />
                  {ocsElegibles.length === 0 && (
                    <div className="fv muted" style={{ fontSize: 12 }}>
                      No hay Órdenes de Servicio elegibles (no deben estar congeladas).
                    </div>
                  )}
                </>
              )}
            </div>
            {oc && (
              <div style={{ position: "absolute", top: 18, right: 18, textAlign: "right" }}>
                <div className="form-card-title">Anunciante</div>
                <div className="fv" style={{ marginBottom: 0 }}>
                  {findAnunciante(oc.anunciante_id)?.nombre_comercial ?? "—"}
                </div>
              </div>
            )}
          </div>

          {oc && (
            <>
              <div className="form-card">
                <div className="form-card-title">Datos de la Orden de Transmisión</div>
                <div className="fl fl-required">Estación</div>
                {/* ADR-221b (petición del usuario): `<select>` nativo → `SearchableSelect`
                    — con decenas de estaciones, poder filtrar tecleando (siglas/frecuencia/
                    nombre) es más rápido que desplazarse por la lista completa. */}
                <div title={isEdit ? "La estación no se puede cambiar al editar — crea una OE nueva si es otra estación." : undefined}>
                  <SearchableSelect
                    value={estacionId}
                    onChange={onEstacionChange}
                    disabled={isEdit}
                    options={estaciones.filter(esActivo).map((e) => ({
                      value: e.id,
                      label: descripcionEstacion(e),
                    }))}
                  />
                </div>
                {estacion && (
                  <div className="heredado-block" style={{ marginTop: 4 }}>
                    <div className="heredado-title">Datos heredados de la estación</div>
                    <div className="heredado-grid">
                      <div className="heredado-row">
                        <span className="heredado-lbl">Plaza</span>
                        <span className="heredado-val">{plaza?.nombre_plaza ?? "—"}</span>
                      </div>
                      <div className="heredado-row">
                        <span className="heredado-lbl">Afiliado</span>
                        <span className="heredado-val">{afiliado?.nombre_afiliado ?? "—"}</span>
                      </div>
                    </div>
                  </div>
                )}

                {/* ADR-106: revelado progresivo Estación → Producto → Duración → Tarifa
                    (al CREAR); al editar se muestran todos de una vez, para no dejar
                    inaccesible el campo de una OE existente que aún no lo tenía capturado.
                    Producto y Duración van en la misma fila (petición del usuario).
                    ADR-169: ambos salen del catálogo Producto Duración. */}
                {(isEdit || estacionId) && (
                  <div className="r2" style={{ marginTop: 10 }}>
                    <div>
                      <div className="fl fl-required">
                        Producto{" "}
                        <span style={{ color: "var(--text3)", fontWeight: 400 }}>
                          (catálogo Producto Duración)
                        </span>
                      </div>
                      <select
                        className="fsel"
                        value={productoTarifa}
                        disabled={catalogoDuraciones.isLoading}
                        onChange={(e) => {
                          setProductoTarifa(e.target.value);
                          setDuracionSpot("");
                          // ADR-170 (petición del usuario): cambiar de producto SIEMPRE
                          // limpia la tarifa (aunque se haya editado a mano) — el efecto
                          // de abajo la vuelve a autocargar si la nueva combinación tiene
                          // una tarifa configurada en el catálogo.
                          setPrecioSpot("");
                          setTarifaEsUltimoCampoTocado(false);
                        }}
                      >
                        <option value="">{catalogoDuraciones.isLoading ? "Cargando…" : "Selecciona…"}</option>
                        {productosDuracion.map((p) => (
                          <option key={p} value={p}>
                            {p}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <div className="fl">Duración</div>
                      <select
                        className="fsel"
                        value={duracionSpot}
                        disabled={!productoTarifa || duracionesDelProducto.length === 0}
                        onChange={(e) => {
                          setDuracionSpot(e.target.value);
                          // ADR-170 (petición del usuario): cambiar de duración SIEMPRE
                          // limpia la tarifa (aunque se haya editado a mano), igual que
                          // al cambiar de producto.
                          setPrecioSpot("");
                          setTarifaEsUltimoCampoTocado(false);
                        }}
                      >
                        <option value="">
                          {!productoTarifa
                            ? "Elige un producto primero"
                            : duracionesDelProducto.length === 0
                              ? "Sin duración capturada para este producto"
                              : "Selecciona…"}
                        </option>
                        {duracionesDelProducto.map((d) => (
                          <option key={d} value={d}>
                            {d}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                )}

                {/* Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): 2
                    secciones separadas — Venta (lo que se le cobra al cliente) y Costo
                    (lo que se le paga a la emisora/afiliado), cada una con su propia
                    tarifa y sus propios spots bonificables. */}
                <div className="form-card-title" style={{ marginTop: 14, fontSize: 13 }}>
                  Venta (cliente)
                </div>
                <div className="r2">
                  <div>
                    <div className="fl fl-required">Tarifa venta (MXN)</div>
                    <MoneyInput
                      style={{ maxWidth: 200 }}
                      value={precioUnitarioCliente}
                      onChange={setPrecioUnitarioCliente}
                    />
                  </div>
                  <div>
                    <div className="fl">Spots bonificables al cliente</div>
                    <input
                      className="fi"
                      style={{ maxWidth: 200, fontFamily: "var(--mono)" }}
                      inputMode="numeric"
                      value={spotsBonificablesCliente}
                      onChange={(e) => setSpotsBonificablesCliente(e.target.value.replace(/\D/g, ""))}
                    />
                    {bonificablesClienteExcede && (
                      <div className="fe">No puede exceder los spots asignados de esta OI.</div>
                    )}
                  </div>
                </div>

                <div className="form-card-title" style={{ marginTop: 14, fontSize: 13 }}>
                  Costo (emisora)
                </div>
                <div className="r2" style={{ marginTop: 10 }}>
                  <div>
                    {/* ADR-169 (petición del usuario): basta con elegir el Producto —
                        Duración puede quedar sin capturar (sin duración real en el
                        catálogo) y aun así se puede teclear la tarifa y seguir
                        llenando el resto del formulario. */}
                    {isEdit || productoTarifa ? (
                      <>
                        <div className="fl fl-required">Tarifa por spot (MXN)</div>
                        <MoneyInput
                          style={{ maxWidth: 200 }}
                          value={precioSpot}
                          onChange={(v) => {
                            setPrecioSpot(v);
                            setTarifaEsUltimoCampoTocado(true);
                          }}
                        />
                        {tarifaSugerida && (
                          <div className="fv muted" style={{ fontSize: 11, marginTop: 2 }}>
                            Tarifa del catálogo: {fmtMonto(tarifaSugerida.tarifa_neta)}
                          </div>
                        )}
                        {/* ADR-183b (petición del usuario): a diferencia de Tarifa
                            (ADR-179) y Orden de Servicio (ADR-180/181), aquí el campo
                            NO se queda siempre visible — solo aparece (y, al aparecer,
                            siempre habilitado) si lo ÚLTIMO que el usuario tocó fue la
                            tarifa misma y de verdad diverge. Tocar después Estación,
                            Producto, Duración o Spots bonificables lo oculta otra vez. */}
                        {requiereMotivoTarifa && (
                          <>
                            <div className="fl fl-required" style={{ marginTop: 6 }}>
                              Motivo del cambio de tarifa
                            </div>
                            <SearchableSelect
                              value={motivoCambioTarifa}
                              onChange={setMotivoCambioTarifa}
                              options={motivosCambioTarifa.map((m) => ({
                                value: m.descripcion,
                                label: m.descripcion,
                              }))}
                              placeholder={
                                motivosTarifaQuery.isLoading
                                  ? "Cargando…"
                                  : "Por qué el precio no coincide con la tarifa del catálogo…"
                              }
                              onCreate={(texto) =>
                                crearMotivoTarifa.mutate(
                                  { clave_base: "CambioTarifa", descripcion: texto },
                                  { onSuccess: (nuevo) => setMotivoCambioTarifa(nuevo.descripcion) },
                                )
                              }
                              creando={crearMotivoTarifa.isPending}
                            />
                          </>
                        )}
                      </>
                    ) : (
                      <div className="fv muted" style={{ fontSize: 12 }}>
                        Selecciona el producto para capturar la tarifa.
                      </div>
                    )}
                  </div>
                  <div>
                    <div className="fl">Spots bonificables del afiliado</div>
                    <input
                      className="fi"
                      style={{ maxWidth: 200, fontFamily: "var(--mono)" }}
                      inputMode="numeric"
                      value={spotsBonificables}
                      onChange={(e) => {
                        setSpotsBonificables(e.target.value.replace(/\D/g, ""));
                        setTarifaEsUltimoCampoTocado(false);
                      }}
                    />
                    {bonificablesExcede && <div className="fe">No puede exceder los spots asignados de esta OI.</div>}
                  </div>
                </div>

                <div className="fl" style={{ marginTop: 10 }}>
                  Observaciones de la estación
                </div>
                <textarea className="ftxt" rows={2} value={observaciones} onChange={(e) => setObservaciones(e.target.value)} />
              </div>

              {isEdit && oe ? (
                <MaterialATransmitir ordenEstacionId={oe.id} audios={audios} onAudiosChange={setAudios} />
              ) : (
                <div className="form-card">
                  <div className="form-card-title fl-required">Material a Transmitir</div>
                  <div className="form-card-sub">
                    Elige uno o más audios (mp3/wav/ogg, máx. 15 MB) — se suben de inmediato. Todo spot nace
                    con el #1 (el primero que subas) por default; cámbialo por spot/día desde "Material a
                    Transmitir" en la tabla de abajo si necesitas otro. Es obligatorio: se necesita al menos un
                    material subido para habilitar el calendario.
                  </div>
                  {cargandoAudiosClon && (
                    <div className="fv muted" style={{ fontSize: 12, marginBottom: 8 }}>
                      Cargando material de la Orden de Transmisión clonada…
                    </div>
                  )}
                  {!cargandoAudiosClon && audiosStaging.length === 0 && (
                    <div className="fv muted" style={{ fontSize: 12, marginBottom: 8 }}>
                      Sin audios elegidos todavía.
                    </div>
                  )}
                  {audiosStaging.map((a, idx) => (
                    <div key={a.ref} style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
                      <span className="badge b-gray" style={{ fontSize: 10 }}>
                        #{idx + 1}
                      </span>
                      <span style={{ flex: 1, fontSize: 13 }}>{a.nombre_archivo}</span>
                      <button type="button" className="btn btn-xs btn-danger" onClick={() => quitarAudioStaging(idx)}>
                        Quitar
                      </button>
                    </div>
                  ))}
                  <input
                    ref={audiosInputRef}
                    className="file-input"
                    type="file"
                    multiple
                    // ADR-210: mientras se clona el material (`cargandoAudiosClon`), no se
                    // deja agregar uno nuevo — la respuesta de esa consulta REEMPLAZA
                    // `audiosStaging` entero, y perdería lo que el usuario acabara de subir
                    // si llegara después.
                    disabled={subiendoAudioStaging || cargandoAudiosClon}
                    onChange={(e) => void onElegirAudioStaging(e.target.files)}
                  />
                  {subiendoAudioStaging && (
                    <span className="fv muted" style={{ marginLeft: 8, fontSize: 11 }}>
                      Subiendo…
                    </span>
                  )}
                  {errorAudioStaging && <div className="fe">{errorAudioStaging}</div>}
                </div>
              )}

              <div className="sec">Periodo de transmisión</div>
              {!hayMaterial && (
                <div className="fv muted" style={{ fontSize: 12, marginBottom: 8 }}>
                  Sube al menos un material a transmitir (arriba) para habilitar el calendario y capturar
                  fechas.
                </div>
              )}
              <CalendarioPeriodoTransmision
                rows={periodo}
                onGenerar={(nuevas) => setPeriodo((prev) => [...prev, ...nuevas])}
                rangoCampania={{ inicio: oc.fecha_inicio_campania, fin: oc.fecha_fin_campania }}
                audios={audiosVistaPrevia}
                disabled={!hayMaterial}
              />
              <PeriodoTransmisionGrid
                rows={periodo}
                onChange={setPeriodo}
                rangoCampania={{ inicio: oc.fecha_inicio_campania, fin: oc.fecha_fin_campania }}
                audios={audiosVistaPrevia}
                onAsignarAudio={isEdit && oe ? onAsignarAudio : undefined}
                onCancelarDia={isEdit && oe ? onCancelarDia : undefined}
                disabled={!hayMaterial}
                // ADR-133 (petición del usuario): antes solo se permitía en el ALTA — al
                // editar, una fila agregada con "+ Agregar día" (sin `orden_estacion_dia_id`
                // real todavía) no ofrecía "Sustitución de Material". La selección local
                // ahora sí sobrevive al guardar (ver `ordenEstacionUpdateToApi`).
                permiteAsignacionLocal
              />
              {errorCancelarDia && <div className="fe">{errorCancelarDia}</div>}
            </>
          )}
        </div>

        <div>
          {oc && (
            <>
              <div className="info-panel">
                <div className="info-panel-title">Cálculos Venta</div>
                <div className="fl">Spots</div>
                <div className="fv mono">{totalEstaOI}</div>
                <div className="fl">Spots bonificables al cliente</div>
                <div className="fv mono" style={{ color: "var(--red-text)" }}>{bonificablesClienteRaw}</div>
                <div className="fl">Spots facturables</div>
                <div className="fv mono">{spotsFacturablesCliente}</div>
                <div className="fl">Importe</div>
                <div className="fv mono" style={{ fontSize: 16, fontWeight: 600 }}>
                  {fmtMonto(subtotalVenta)}
                </div>
              </div>
              <div className="info-panel">
                <div className="info-panel-title">Cálculos Costo</div>
                <div className="fl">Spots</div>
                <div className="fv mono">{totalEstaOI}</div>
                <div className="fl">Spots bonificables del afiliado</div>
                <div className="fv mono" style={{ color: "var(--red-text)" }}>{bonificablesRaw}</div>
                <div className="fl">Spots facturables</div>
                <div className="fv mono">{spotsFacturables}</div>
                <div className="fl">Importe</div>
                <div className="fv mono" style={{ fontSize: 16, fontWeight: 600 }}>
                  {fmtMonto(importe)}
                </div>
              </div>
              <div className="info-panel">
                <div className="info-panel-title">Utilidad</div>
                <div className="fl">% de utilidad</div>
                <div className="fv mono">{fmtPct(pctUtilidad)}</div>
                <div className="fv muted" style={{ marginTop: -6, fontSize: 11 }}>
                  (venta − costo) / venta
                </div>
                <div className="fl" style={{ marginTop: 6 }}>
                  Monto de utilidad
                </div>
                <div
                  className="fv mono"
                  style={{ fontSize: 16, fontWeight: 600, color: montoUtilidad < 0 ? "var(--red-text)" : "var(--purple-text)" }}
                >
                  {fmtMonto(montoUtilidad)}
                </div>
              </div>
              {errores.length > 0 && (
                <div className="info-panel" style={{ borderColor: "#F5C2C2", background: "var(--red-bg)" }}>
                  <div className="info-panel-title" style={{ color: "var(--red-text)" }}>
                    Antes de guardar
                  </div>
                  {errores.map((e) => (
                    <div key={e} className="fv" style={{ fontSize: 12, color: "var(--red-text)", marginBottom: 4 }}>
                      • {e}
                    </div>
                  ))}
                </div>
              )}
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
          <button type="button" className="btn btn-sm" onClick={() => onCancelar(oc?.id)} disabled={submitting || subiendoAudioStaging}>
            Cancelar
          </button>
          <button
            type="button"
            className="btn btn-sm btn-teal"
            onClick={guardar}
            disabled={submitting || subiendoAudioStaging || !listo}
            title={listo ? undefined : errores[0]}
          >
            {subiendoAudioStaging
              ? "Subiendo material…"
              : submitting
                ? "Guardando…"
                : isEdit
                  ? "Guardar cambios"
                  : "Guardar Orden de Transmisión"}
          </button>
        </div>
      </div>
    </div>
  );
}
