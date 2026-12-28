/** "Material a Transmitir" (ADR-103): audios de una OrdenEstacion ya creada — subida
 * real a S3/local (≤ 15 MB), lista con descarga/baja. ADR-187: cada SPOT recibe su
 * propio material por posición (orden de esta lista) — ver el multi-select de
 * "Material a Transmitir" por fecha en `PeriodoTransmisionGrid.tsx`.
 *
 * ADR-266 (petición del usuario, con captura): ya NO restringe a mp3/wav/ogg — acepta
 * cualquier formato salvo ejecutables/scripts (mismo criterio que "Formato de Horarios
 * Reales"), tanto en el selector de archivos (sin `accept`) como en la validación.
 *
 * Requiere un `orden_estacion_id` real (subir un audio no tiene sentido antes de
 * guardar la OE) — por eso se muestra en `OrdenEstacionDetailPanel.tsx` (el detalle, a
 * la par de los PDFs — petición del usuario tras revisar el flujo en vivo) y también en
 * `OrdenEstacionForm.tsx` cuando `oe` ya existe (edición), con su propio estado
 * independiente en cada lugar.
 *
 * ADR-211 (petición del usuario): en el detalle ya NO se permite subir material nuevo
 * desde ahí (`permitirSubir={false}`) — solo ver/descargar/quitar lo que ya existe; para
 * agregar más hay que entrar a "Editar". En el formulario de edición sigue permitido.
 *
 * ADR-213 (petición del usuario): en el detalle tampoco se permite QUITAR material
 * (`permitirQuitar={false}`) — ahí solo se ve/descarga; para eliminar uno hay que entrar
 * a "Editar". En edición sigue permitido.
 */

import { useRef, useState } from "react";

import { ApiRequestError } from "@/shared/lib/apiClient";

import {
  descargarAudioOrdenEstacionApi,
  eliminarAudioOrdenEstacionApi,
  listarAudiosOrdenEstacionApi,
  subirAudioOrdenEstacionApi,
} from "../../adapters/escrituraApi";
import { ordenEstacionAudioFromApi } from "../../adapters/fromApi";
import { AUDIO_ORDEN_MAX_BYTES, EXTENSIONES_PELIGROSAS_FORMATO_REAL } from "../../constants";
import type { OrdenEstacionAudio } from "../../types";

interface MaterialATransmitirProps {
  ordenEstacionId: string;
  audios: OrdenEstacionAudio[];
  onAudiosChange: (audios: OrdenEstacionAudio[]) => void;
  /** ADR-211 (petición del usuario): `false` oculta el selector de archivos para subir
   *  material nuevo — usado en el detalle de la OE (`OrdenEstacionDetailPanel.tsx`),
   *  donde ya no se permite agregar material desde ahí (solo ver/descargar/quitar). En
   *  edición (`OrdenEstacionForm.tsx`) sigue permitido — default `true`. */
  permitirSubir?: boolean;
  /** ADR-213 (petición del usuario): `false` oculta el botón "Quitar" de cada audio —
   *  mismo criterio que `permitirSubir`, usado en el detalle de la OE. En edición sigue
   *  permitido — default `true`. */
  permitirQuitar?: boolean;
}

export function MaterialATransmitir({
  ordenEstacionId,
  audios,
  onAudiosChange,
  permitirSubir = true,
  permitirQuitar = true,
}: MaterialATransmitirProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [subiendo, setSubiendo] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // ADR-197 (petición del usuario): el selector de archivos del sistema operativo solo
  // dejaba elegir UNO a la vez (sin `multiple`, Windows no permite Ctrl/Shift-clic para
  // varios) — ahora se pueden elegir varios de un jalón; se suben uno por uno, EN
  // ORDEN (no en paralelo, `Promise.all`): el orden de subida es el que define la
  // posición de cada spot (ADR-187), así que subir en paralelo podría dejarlos en un
  // orden distinto al que el usuario los eligió. Un archivo inválido o que falla NO
  // tumba a los demás — se acumulan los errores y se siguen subiendo el resto.
  //
  // Pendientes 1812 (corrige un bug real, petición del usuario con captura): cuando se
  // eligen VARIOS archivos de un jalón (Ctrl/Shift-clic en el diálogo del sistema
  // operativo), el `FileList` que entrega el navegador NO necesariamente respeta el
  // orden en que se clicaron — es un orden interno del propio diálogo, distinto entre
  // sistemas operativos y hasta entre selecciones. Se ordenan por NOMBRE (orden
  // "natural": "Material2" antes que "Material10") antes de subir, para que el #1/#2...
  // sea predecible y el usuario lo controle nombrando sus archivos, en vez de depender
  // de un orden de clics que no se puede reproducir de forma confiable.
  const onElegir = async (archivos: FileList | null) => {
    setError(null);
    if (!archivos || archivos.length === 0) return;

    const ordenados = Array.from(archivos).sort((a, b) =>
      a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }),
    );
    const errores: string[] = [];
    setSubiendo(true);
    try {
      let audiosActuales = audios;
      for (const archivo of ordenados) {
        // ADR-266 (petición del usuario, con captura): ya NO es lista blanca de audio —
        // acepta cualquier formato salvo ejecutables/scripts (mismo criterio que
        // "Formato de Horarios Reales"). Validación en el front (UX inmediata) — el
        // backend SIEMPRE revalida (lista negra + magic bytes de ejecutable); esto no
        // la reemplaza, la anticipa.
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
          const dto = await subirAudioOrdenEstacionApi(ordenEstacionId, archivo);
          audiosActuales = [...audiosActuales, ordenEstacionAudioFromApi(dto)];
          onAudiosChange(audiosActuales);
        } catch (e) {
          errores.push(`${archivo.name}: ${e instanceof ApiRequestError ? e.message : "no se pudo subir"}.`);
        }
      }
    } finally {
      setSubiendo(false);
      if (inputRef.current) inputRef.current.value = "";
    }
    if (errores.length > 0) setError(errores.join(" "));
  };

  const onDescargar = async (audio: OrdenEstacionAudio) => {
    setError(null);
    try {
      await descargarAudioOrdenEstacionApi(ordenEstacionId, audio.id, audio.nombre_archivo);
    } catch (e) {
      setError(e instanceof ApiRequestError ? e.message : "No se pudo descargar el audio.");
    }
  };

  const onEliminar = async (audio: OrdenEstacionAudio) => {
    setError(null);
    try {
      await eliminarAudioOrdenEstacionApi(ordenEstacionId, audio.id);
      // El backend renumera los que quedan (el nuevo primero pasa a ser el default) —
      // se recarga la lista completa en vez de filtrar en el cliente, para reflejar
      // exactamente ese renumerado sin duplicar su lógica aquí.
      const restantes = await listarAudiosOrdenEstacionApi(ordenEstacionId);
      onAudiosChange(restantes.map(ordenEstacionAudioFromApi));
    } catch (e) {
      setError(e instanceof ApiRequestError ? e.message : "No se pudo quitar el audio.");
    }
  };

  return (
    <div className="form-card">
      <div className="form-card-title">Material a Transmitir</div>
      <div className="form-card-sub">
        Audios que se van a transmitir. Todo spot nace con el #1 (el primero que subas)
        por default — cámbialo por spot/día desde "Material a Transmitir" en la tabla de
        abajo si necesitas otro.
      </div>

      {audios.length === 0 && (
        <div className="fv muted" style={{ fontSize: 12, marginBottom: 8 }}>
          Sin audios subidos todavía.
        </div>
      )}
      {audios.map((audio, idx) => (
        <div key={audio.id} style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
          <span className="badge b-gray" style={{ fontSize: 10 }}>
            #{idx + 1}
          </span>
          <span style={{ flex: 1, fontSize: 13 }}>{audio.nombre_archivo}</span>
          <button type="button" className="btn btn-xs" onClick={() => void onDescargar(audio)}>
            Descargar
          </button>
          {permitirQuitar && (
            <button type="button" className="btn btn-xs btn-danger" onClick={() => void onEliminar(audio)}>
              Quitar
            </button>
          )}
        </div>
      ))}

      {permitirSubir && (
        <>
          <input
            ref={inputRef}
            className="file-input"
            type="file"
            multiple
            disabled={subiendo}
            onChange={(e) => void onElegir(e.target.files)}
          />
          {subiendo && (
            <span className="fv muted" style={{ marginLeft: 8, fontSize: 11 }}>
              Subiendo…
            </span>
          )}
        </>
      )}
      {error && <div className="fe">{error}</div>}
    </div>
  );
}
