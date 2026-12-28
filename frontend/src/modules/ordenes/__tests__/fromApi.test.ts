/** Corrige un bug real (petición del usuario, con captura): editar el horario de un día
 * ya existente en "Capturar Reales" sí guardaba los segundos (ADR-308), pero al volver a
 * abrir ese día para editarlo otra vez, los segundos aparecían en ":00" — `fromApi.ts`
 * recortaba `hora_inicio`/`hora_fin` a "HH:MM" con `soloHoraMinuto()` ANTES de que
 * llegaran a la pantalla, destruyendo los segundos reales que el backend sí manda
 * completos ("HH:MM:SS"). Cubre el punto exacto donde se perdían: `ordenEstacionFromApi`.
 */

import { describe, expect, it } from "vitest";

import { ordenEstacionFromApi } from "../adapters/fromApi";
import type { VerificacionApiDTO } from "../adapters/ordenesApiDTO";
import { makeDiaDTO, makeOEDTO } from "./fixtures";

describe("ordenEstacionFromApi: preserva los segundos de hora_inicio/hora_fin", () => {
  it("periodo_transmision NO recorta a 'HH:MM' — conserva 'HH:MM:SS' tal cual lo manda el backend", () => {
    const dia = makeDiaDTO({ hora_inicio: "13:23:04", hora_fin: "13:23:04" });
    const oe = ordenEstacionFromApi(makeOEDTO(), [dia], []);

    expect(oe.periodo_transmision).toHaveLength(1);
    expect(oe.periodo_transmision[0].hora_inicio).toBe("13:23:04");
    expect(oe.periodo_transmision[0].hora_termino).toBe("13:23:04");
  });

  it("horarios_reales (override por Verificacion) tampoco recorta los segundos", () => {
    const dia = makeDiaDTO({
      orden_estacion_dia_id: "dia-1",
      hora_inicio: "13:23:04",
      hora_fin: "13:23:04",
      spots_asignados: 10,
    });
    const verificacion: VerificacionApiDTO = {
      verificacion_id: "v1",
      orden_estacion_dia_id: "dia-1",
      spots_verificados: 7, // distinto de spots_asignados -> cuenta como override
      fecha_verificacion: "2026-12-27",
      archivo_nombre: null,
      archivo_path: null,
      notas_verificacion: null,
      reconciliada: true,
      orden_estacion_audio_id_real: null,
      created_by: "tester",
      created_at: "2026-12-27",
    };
    const oe = ordenEstacionFromApi(makeOEDTO(), [dia], [verificacion]);

    expect(oe.horarios_reales).toHaveLength(1);
    expect(oe.horarios_reales?.[0].hora_inicio).toBe("13:23:04");
    expect(oe.horarios_reales?.[0].hora_termino).toBe("13:23:04");
  });
});
