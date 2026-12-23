/** Estado en memoria de F1 — Órdenes, sincronizado con el backend real.
 *
 * Se monta SOLO dentro de `OrdenesExplorerPage` (no en `app/providers.tsx`): F0 no lo
 * necesita. `OrdenesExplorerPage` resuelve `initialState` con un fetch al backend real
 * ANTES de montar este provider (el inicializador de `useReducer` debe ser síncrono).
 *
 * Los 6 métodos de escritura son `async`: llaman al backend real y luego despachan una de
 * las 4 acciones "tontas" (`REEMPLAZAR_OC`/`REEMPLAZAR_OE`/`AGREGAR_INCIDENCIAS`/
 * `REEMPLAZAR_HISTORIAL_OC`) para reflejar en el estado local lo que el backend ya calculó
 * y persistió — el reducer nunca recalcula nada, solo inserta/reemplaza el objeto que ya
 * llegó armado desde `adapters/refrescar.ts`.
 *
 * ADR-287 (fix): este `state` ya NO es lo que leen las tablas de "Órdenes de Servicio"/
 * "Órdenes de Transmisión" desde ADR-285 (esas listas usan `useOrdenesClientePagina`/
 * `useOrdenesEstacionPagina`, queries de TanStack Query aparte). Por eso cada método de
 * escritura, además de despachar, invalida `[K_OC]`/`[K_OE]` — si no, la tabla se quedaba
 * con datos viejos tras guardar (solo se veían al salir de la pantalla y volver a entrar,
 * que es lo que remonta y refetchea la query).
 */

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useMemo, useReducer, type ReactNode } from "react";

import {
  actualizarComisionesApi,
  actualizarOrdenClienteApi,
  actualizarOrdenEstacionApi,
  avanzarRealesApi,
  cancelarDiaOrdenEstacionApi,
  cerrarOrdenClienteApi,
  crearOrdenClienteApi,
  crearOrdenEstacionApi,
  listarIncidenciasDeOEApi,
} from "../adapters/escrituraApi";
import { incidenciaFromApi } from "../adapters/fromApi";
import { K_OC, K_OE } from "../hooks";
import { listarHistorialComisionesApi } from "../adapters/ordenesApi";
import { refrescarOrdenCliente, refrescarOrdenEstacion } from "../adapters/refrescar";
import { FROZEN_STATES } from "../constants";
import {
  cerrarToApi,
  ordenClienteCreateToApi,
  ordenClienteUpdateToApi,
  ordenEstacionCreateToApi,
  ordenEstacionUpdateToApi,
  realesToApi,
} from "../adapters/toApi";
import type {
  Incidencia,
  LayoutRealNuevo,
  OrdenCliente,
  OrdenClienteInput,
  OrdenEstacion,
  OrdenEstacionInput,
  PeriodoTransmisionRow,
} from "../types";
import type { HistorialCambio } from "@/shared/types";

export type HistorialComision = HistorialCambio & { entidad_id: string };

export interface OrdenesState {
  ordenesCliente: OrdenCliente[];
  ordenesEstacion: OrdenEstacion[];
  incidencias: Incidencia[];
  historialComisiones: HistorialComision[];
}

/** Input de `avanzarAReales`: qué capturó el usuario en el paso D. */
export interface AvanzarARealesInput {
  horariosReales: PeriodoTransmisionRow[];
  notasTransmision: string | null;
  // ADR-149: días propuestos por "Carga de Órdenes Reales Desde Layout" que no
  // existían en esta OE — se crean al avanzar (nunca antes).
  diasNuevos: LayoutRealNuevo[];
}

/** Input de `cerrarOC`: documentos + comisiones efectivas (ya con el auto-fill de defaults
 * del catálogo resuelto por el formulario de cierre). `documentosFaltantes`/`comisiones`
 * se IGNORAN al construir el request real: el backend calcula `cierre_sin_*` de si los
 * refs vienen `null` y rellena cualquier % de comisión que siga vacío con el default del
 * catálogo — ver `adapters/toApi.ts#cerrarToApi`. Se mantienen en el tipo porque
 * `CierreOCForm` los usa para su propio cálculo local antes de enviar. */
export interface CerrarOCInput {
  odcCerradaRef: string | null;
  cartaConciliacionRef: string | null;
  documentosFaltantes: ("odc_cerrada" | "carta_conciliacion")[];
  comisiones: { vp: number | null; vs: number | null; ag: number | null };
  /** Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): la nota que ve
   *  Facturación al preparar el CFDI — se captura aquí, en el cierre. */
  notasFacturacion: string;
  /** Checkbox "Por conducto de la Agencia" (Pendientes 1812, petición del usuario,
   *  2026-12-21) — Facturación lo lee para precargar la nota correspondiente. */
  facturacionPorConductoAgencia: boolean;
}

type Action =
  | { type: "REEMPLAZAR_OC"; oc: OrdenCliente }
  | { type: "REEMPLAZAR_OE"; oe: OrdenEstacion }
  | { type: "AGREGAR_INCIDENCIAS"; incidencias: Incidencia[] }
  | { type: "REEMPLAZAR_HISTORIAL_OC"; ordenId: string; historial: HistorialComision[] };

function reducer(state: OrdenesState, action: Action): OrdenesState {
  switch (action.type) {
    case "REEMPLAZAR_OC": {
      const existe = state.ordenesCliente.some((o) => o.id === action.oc.id);
      return {
        ...state,
        ordenesCliente: existe
          ? state.ordenesCliente.map((o) => (o.id === action.oc.id ? action.oc : o))
          : [action.oc, ...state.ordenesCliente],
      };
    }

    case "REEMPLAZAR_OE": {
      const existe = state.ordenesEstacion.some((o) => o.id === action.oe.id);
      return {
        ...state,
        // Nueva al frente (igual que REEMPLAZAR_OC arriba): `created_at` se trunca a solo
        // fecha en `fromApi.ts` (sin hora), así que varias OE creadas el mismo día EMPATAN
        // en el sort por `created_at` de `OrdenEstacionListPage` — sin esto, la recién
        // creada quedaba al final del empate en vez de al principio de la tabla.
        ordenesEstacion: existe
          ? state.ordenesEstacion.map((o) => (o.id === action.oe.id ? action.oe : o))
          : [action.oe, ...state.ordenesEstacion],
      };
    }

    case "AGREGAR_INCIDENCIAS": {
      // Pendientes 1812 (petición del usuario, 2026-12-23): reabrir "Capturar Reales"
      // sobre una OE ya cerrada puede ACTUALIZAR (no solo agregar) una Incidencia que
      // ya existía, con el mismo `id` — antes este reducer solo filtraba duplicados y
      // se quedaba con la versión vieja, así que la pantalla "Incidencias" (que lee
      // directo de `state.incidencias`) seguía mostrando los números de antes de
      // reabrir hasta un refresh completo. Ahora la entrante gana si el `id` ya existía.
      const porId = new Map(state.incidencias.map((i) => [i.id, i] as const));
      for (const i of action.incidencias) porId.set(i.id, i);
      return { ...state, incidencias: [...porId.values()] };
    }

    case "REEMPLAZAR_HISTORIAL_OC": {
      const otros = state.historialComisiones.filter((h) => h.entidad_id !== action.ordenId);
      return { ...state, historialComisiones: [...action.historial, ...otros] };
    }

    default:
      return state;
  }
}

interface OrdenesContextValue {
  state: OrdenesState;
  /** Crea una OrdenCliente nueva. ADR-100: sin checklist de Vo.Bo. — nace directo en
   * `capturada`. `opts.motivoComision` (ADR-249): el formulario solo lo manda si algún
   * % de comisión capturado diverge del sugerido del catálogo. */
  crearOC: (input: OrdenClienteInput, opts?: { motivoComision?: string }) => Promise<OrdenCliente>;
  /** Actualiza una OrdenCliente existente. `auditoria.motivo` solo se manda si de verdad
   * cambió algún % de comisión (el formulario decide eso) — el backend valida quién puede
   * tocarlos (canal dedicado de comisiones, Dirección/Admin) y registra el motivo. */
  actualizarOC: (
    id: string,
    patch: Partial<OrdenCliente> & { motivo_cambio_fecha?: string },
    opts?: { auditoria?: { motivo: string } },
  ) => Promise<void>;
  /** Crea una OrdenEstacion nueva colgada de `ocId`. */
  crearOE: (ocId: string, input: OrdenEstacionInput) => Promise<OrdenEstacion>;
  /** Corrige tarifa/días/observaciones de una OE ya creada. El backend solo lo permite
   *  mientras la OE siga en 'borrador'/'asignada' (antes de transmitir); si ya avanzó,
   *  rechaza con un error que el formulario muestra tal cual. */
  actualizarOE: (oeId: string, input: OrdenEstacionInput) => Promise<OrdenEstacion>;
  /** ADR-121: 2.1 → 2.3 directo (2.2 "Capturar Programados" ya no es un paso manual —
   * se salta; el fallback de `spots_programados` a `spots_asignados` cubre la
   * comparación). Persiste los días modificados respecto a lo verificado; el backend
   * genera las incidencias correspondientes. Devuelve las incidencias generadas (para que la
   * pantalla las pueda mostrar de inmediato). */
  avanzarAReales: (oeId: string, input: AvanzarARealesInput) => Promise<Incidencia[]>;
  /** ADR-104: cancela UN día puntual de la OE, en cualquier momento. El backend genera la
   * Incidencia y recalcula los importes de la OE; también libera el cupo de spots en el
   * balance de la OC (por eso también se refresca), igual criterio que `avanzarAReales`. */
  cancelarDia: (oeId: string, diaId: string, motivo: string) => Promise<void>;
  /** Estado 2 → 3. */
  cerrarOC: (ocId: string, input: CerrarOCInput) => Promise<void>;
}

const OrdenesContext = createContext<OrdenesContextValue | null>(null);

export function OrdenesProvider({
  children,
  initialState,
}: {
  children: ReactNode;
  /** Estado ya cargado del backend real — `OrdenesExplorerPage` hace el fetch ANTES de
   * montar este provider (el inicializador de `useReducer` es síncrono). */
  initialState: OrdenesState;
}) {
  const [state, dispatch] = useReducer(reducer, undefined, () => initialState);
  const qc = useQueryClient();

  const value = useMemo<OrdenesContextValue>(
    () => ({
      state,
      crearOC: async (input, opts) => {
        const dto = await crearOrdenClienteApi(ordenClienteCreateToApi(input, opts?.motivoComision));
        const oc = await refrescarOrdenCliente(dto.orden_id);
        dispatch({ type: "REEMPLAZAR_OC", oc });
        await qc.invalidateQueries({ queryKey: [K_OC] });
        return oc;
      },
      actualizarOC: async (id, patch, opts) => {
        // OC congelada (ADR-029): el backend rechaza CUALQUIER PUT general con
        // StateTransitionError sin importar el contenido — solo el canal dedicado de
        // comisiones (paso 4) puede tocarla. Sin este atajo, el paso 2 de abajo siempre
        // truena primero y el cambio de % de comisión nunca llega a guardarse.
        const actual = state.ordenesCliente.find((o) => o.id === id);
        const congelada = actual ? FROZEN_STATES.includes(actual.estatus_orden) : false;

        // 1. Campos normales (PUT) — nunca incluye comisión (ver toApi.ts). Se omite por
        // completo si la OC está congelada.
        if (!congelada) {
          const bodyPut = ordenClienteUpdateToApi(patch);
          if (Object.keys(bodyPut).length > 0) {
            await actualizarOrdenClienteApi(id, bodyPut);
          }
        }
        // 2. Comisiones — canal dedicado (Dirección/Admin), solo si el llamador trae
        // auditoría (el formulario solo la manda cuando de verdad cambió un %).
        const cambioComision = Boolean(opts?.auditoria);
        if (cambioComision && opts?.auditoria) {
          await actualizarComisionesApi(id, {
            porcentaje_comision_vendedor_principal_snap: patch.porcentaje_comision_vendedor_principal_snap,
            porcentaje_comision_vendedor_secundario_snap: patch.porcentaje_comision_vendedor_secundario_snap,
            porcentaje_comision_agencia_snap: patch.porcentaje_comision_agencia_snap,
            motivo_cambio: opts.auditoria.motivo,
          });
        }
        const oc = await refrescarOrdenCliente(id);
        dispatch({ type: "REEMPLAZAR_OC", oc });
        if (cambioComision) {
          const historial = await listarHistorialComisionesApi(id);
          dispatch({ type: "REEMPLAZAR_HISTORIAL_OC", ordenId: id, historial: historial as HistorialComision[] });
        }
        await qc.invalidateQueries({ queryKey: [K_OC] });
      },
      crearOE: async (ocId, input) => {
        const dto = await crearOrdenEstacionApi(ordenEstacionCreateToApi(ocId, input));
        const [oe, oc] = await Promise.all([
          refrescarOrdenEstacion(dto.orden_estacion_id),
          refrescarOrdenCliente(ocId),
        ]);
        dispatch({ type: "REEMPLAZAR_OE", oe });
        dispatch({ type: "REEMPLAZAR_OC", oc });
        await Promise.all([
          qc.invalidateQueries({ queryKey: [K_OE] }),
          qc.invalidateQueries({ queryKey: [K_OC] }),
        ]);
        return oe;
      },
      actualizarOE: async (oeId, input) => {
        await actualizarOrdenEstacionApi(oeId, ordenEstacionUpdateToApi(input));
        const oe = await refrescarOrdenEstacion(oeId);
        dispatch({ type: "REEMPLAZAR_OE", oe });
        await qc.invalidateQueries({ queryKey: [K_OE] });
        return oe;
      },
      avanzarAReales: async (oeId, input) => {
        await avanzarRealesApi(oeId, realesToApi(input));
        const [oe, incidenciasDto] = await Promise.all([
          refrescarOrdenEstacion(oeId),
          listarIncidenciasDeOEApi(oeId),
        ]);
        dispatch({ type: "REEMPLAZAR_OE", oe });
        const incidenciasNuevas = incidenciasDto.map(incidenciaFromApi);
        dispatch({ type: "AGREGAR_INCIDENCIAS", incidencias: incidenciasNuevas });
        const oc = await refrescarOrdenCliente(oe.orden_id);
        dispatch({ type: "REEMPLAZAR_OC", oc });
        await Promise.all([
          qc.invalidateQueries({ queryKey: [K_OE] }),
          qc.invalidateQueries({ queryKey: [K_OC] }),
        ]);
        return incidenciasNuevas;
      },
      cancelarDia: async (oeId, diaId, motivo) => {
        await cancelarDiaOrdenEstacionApi(oeId, diaId, motivo);
        const [oe, incidenciasDto] = await Promise.all([
          refrescarOrdenEstacion(oeId),
          listarIncidenciasDeOEApi(oeId),
        ]);
        dispatch({ type: "REEMPLAZAR_OE", oe });
        dispatch({ type: "AGREGAR_INCIDENCIAS", incidencias: incidenciasDto.map(incidenciaFromApi) });
        const oc = await refrescarOrdenCliente(oe.orden_id);
        dispatch({ type: "REEMPLAZAR_OC", oc });
        await Promise.all([
          qc.invalidateQueries({ queryKey: [K_OE] }),
          qc.invalidateQueries({ queryKey: [K_OC] }),
        ]);
      },
      cerrarOC: async (ocId, input) => {
        await cerrarOrdenClienteApi(ocId, cerrarToApi(input));
        const oc = await refrescarOrdenCliente(ocId);
        dispatch({ type: "REEMPLAZAR_OC", oc });
        await qc.invalidateQueries({ queryKey: [K_OC] });
      },
    }),
    [state, qc],
  );

  return <OrdenesContext.Provider value={value}>{children}</OrdenesContext.Provider>;
}

export function useOrdenes(): OrdenesContextValue {
  const ctx = useContext(OrdenesContext);
  if (!ctx) throw new Error("useOrdenes() debe usarse dentro de <OrdenesProvider>.");
  return ctx;
}
