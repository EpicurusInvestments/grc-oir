/** Corrige un bug real (petición del usuario, con captura): al elegir VARIOS archivos de
 * un jalón (Ctrl/Shift-clic en el diálogo del sistema operativo), el `FileList` que
 * entrega el navegador no respeta el orden en que se clicaron — el usuario subió
 * "Material1.mp3" y "Material2.mp3" juntos y el sistema asignó #1 a Material2.mp3 (el
 * orden de subida define la posición de cada spot, ADR-187). Se corrige ordenando por
 * nombre ANTES de subir, para que el resultado sea predecible sin importar el orden del
 * `FileList`.
 */

import { useState } from "react";

import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { subirAudioOrdenEstacionApi } from "../adapters/escrituraApi";
import { MaterialATransmitir } from "../ordenEstacion/components/MaterialATransmitir";
import type { OrdenEstacionAudio } from "../types";

// `MaterialATransmitir` es un componente CONTROLADO (recibe `audios` como prop, avisa
// cambios por `onAudiosChange`) — este wrapper simula al padre real (`OrdenEstacionForm`)
// manteniendo el estado y re-renderizando, para poder ver en pantalla el resultado de
// subir archivos (no solo inspeccionar los argumentos del mock).
function Wrapper() {
  const [audios, setAudios] = useState<OrdenEstacionAudio[]>([]);
  return <MaterialATransmitir ordenEstacionId="oe-1" audios={audios} onAudiosChange={setAudios} />;
}

vi.mock("../adapters/escrituraApi", () => ({
  subirAudioOrdenEstacionApi: vi.fn(),
  descargarAudioOrdenEstacionApi: vi.fn(),
  eliminarAudioOrdenEstacionApi: vi.fn(),
  listarAudiosOrdenEstacionApi: vi.fn().mockResolvedValue([]),
}));

/** Simula el `FileList` de una selección múltiple del sistema operativo EN EL ORDEN
 *  CONTRARIO al nombre — el orden de clics no es confiable, así que la prueba fuerza el
 *  peor caso. */
function archivosDesordenados(nombres: string[]): File[] {
  return nombres.map((n) => new File(["contenido"], n, { type: "audio/mpeg" }));
}

describe("Pendientes 1812 (petición del usuario, 2026-12-27): orden de subida predecible, no el del FileList", () => {
  it("Material2.mp3 y Material1.mp3 elegidos juntos (en ese orden) se suben alfabético: Material1 primero", async () => {
    let siguienteOrden = 0;
    vi.mocked(subirAudioOrdenEstacionApi).mockImplementation(async (_oeId, archivo) => ({
      orden_estacion_audio_id: `audio-${archivo.name}`,
      orden_estacion_id: "oe-1",
      nombre_archivo: archivo.name,
      orden: siguienteOrden++,
      created_at: "2026-12-27T00:00:00",
      ref: `ref-${archivo.name}`,
    }));
    const { container } = render(<Wrapper />);

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: archivosDesordenados(["Material2.mp3", "Material1.mp3"]) } });

    await waitFor(() => expect(vi.mocked(subirAudioOrdenEstacionApi)).toHaveBeenCalledTimes(2));

    // La API se llamó en orden alfabético (Material1 primero), sin importar que el
    // FileList simulado los traía al revés.
    expect(vi.mocked(subirAudioOrdenEstacionApi).mock.calls[0][1].name).toBe("Material1.mp3");
    expect(vi.mocked(subirAudioOrdenEstacionApi).mock.calls[1][1].name).toBe("Material2.mp3");

    // Y en pantalla, "#1" corresponde a Material1.mp3.
    await waitFor(() => expect(screen.getByText("Material1.mp3")).toBeInTheDocument());
    const filas = container.querySelectorAll(".badge.b-gray");
    expect(filas[0].textContent).toBe("#1");
    expect(filas[0].parentElement?.textContent).toContain("Material1.mp3");
    expect(filas[1].textContent).toBe("#2");
    expect(filas[1].parentElement?.textContent).toContain("Material2.mp3");
  });
});
