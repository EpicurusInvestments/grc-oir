/** ADR-119: "Capturar Reales" ya no captura `testigos_url`/`testigos_ubicacion_alterna`
 * — se reemplazan por "Evidencias de lo Transmitido" (mismo patrón de audios que
 * "Material a Transmitir", ver `EvidenciasTransmitido.tsx`).
 */

import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  eliminarLayoutRealOrdenEstacionApi,
  listarAudiosOrdenEstacionApi,
  listarLayoutRealesOrdenEstacionApi,
  subirLayoutRealOrdenEstacionApi,
} from "../adapters/escrituraApi";
import { RealesForm } from "../ordenEstacion/components/RealesForm";
import { makeOC, makeOE, makeRow } from "./fixtures";

vi.mock("../adapters/escrituraApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../adapters/escrituraApi")>();
  return {
    ...actual,
    listarAudiosOrdenEstacionApi: vi.fn().mockResolvedValue([]),
    listarEvidenciasOrdenEstacionApi: vi.fn().mockResolvedValue([]),
    subirEvidenciaOrdenEstacionApi: vi
      .fn()
      .mockImplementation((_oeId: string, archivo: File) =>
        Promise.resolve({
          orden_estacion_evidencia_id: "ev-1",
          orden_estacion_id: _oeId,
          nombre_archivo: archivo.name,
          created_at: "2026-09-24T00:00:00",
        }),
      ),
    listarFormatosRealesOrdenEstacionApi: vi.fn().mockResolvedValue([]),
    subirFormatoRealOrdenEstacionApi: vi
      .fn()
      .mockImplementation((_oeId: string, archivo: File) =>
        Promise.resolve({
          orden_estacion_formato_real_id: "fr-1",
          orden_estacion_id: _oeId,
          nombre_archivo: archivo.name,
          created_at: "2026-09-25T00:00:00",
        }),
      ),
    listarLayoutRealesOrdenEstacionApi: vi.fn().mockResolvedValue([]),
    eliminarLayoutRealOrdenEstacionApi: vi.fn().mockResolvedValue(undefined),
    subirLayoutRealOrdenEstacionApi: vi
      .fn()
      .mockImplementation((_oeId: string, archivo: File) =>
        Promise.resolve({
          archivo: {
            orden_estacion_layout_real_id: "lr-1",
            orden_estacion_id: _oeId,
            nombre_archivo: archivo.name,
            created_at: "2026-09-30T00:00:00",
          },
          aplicados: [],
          nuevos: [],
          errores: [],
        }),
      ),
    listarFormatosRealesClienteOrdenEstacionApi: vi.fn().mockResolvedValue([]),
    subirFormatoRealClienteOrdenEstacionApi: vi
      .fn()
      .mockImplementation((_oeId: string, archivo: File) =>
        Promise.resolve({
          orden_estacion_formato_real_cliente_id: "frc-1",
          orden_estacion_id: _oeId,
          nombre_archivo: archivo.name,
          created_at: "2026-09-30T00:00:00",
        }),
      ),
  };
});

describe("ADR-119: RealesForm ya no tiene testigos, sí Evidencias de lo Transmitido", () => {
  it("no muestra los campos de testigos que se quitaron", async () => {
    const oe = makeOE();
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() => expect(screen.getByText("Evidencias de lo Transmitido")).toBeInTheDocument());
    expect(screen.queryByText("URL de testigos")).toBeNull();
    expect(screen.queryByText("Ubicación alterna")).toBeNull();
  });

  it("subir una evidencia la refleja en la lista, y 'Avanzar' ya no manda campos de testigos", async () => {
    const oe = makeOE();
    const onAvanzar = vi.fn();
    const { container } = render(<RealesForm oe={oe} onAvanzar={onAvanzar} onCancelar={vi.fn()} />);

    await waitFor(() => expect(screen.getByText("Sin evidencias subidas todavía.")).toBeInTheDocument());

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const archivo = new File(["contenido"], "real.mp3", { type: "audio/mpeg" });
    fireEvent.change(input, { target: { files: [archivo] } });
    await waitFor(() => expect(screen.getByText("real.mp3")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));

    expect(onAvanzar).toHaveBeenCalledTimes(1);
    const [, extra] = onAvanzar.mock.calls[0];
    expect(extra).not.toHaveProperty("testigosUrl");
    expect(extra).not.toHaveProperty("testigosUbicacionAlterna");
  });
});

describe("Pendientes 1812 (petición del usuario, 2026-12-27): 'Versión del material' cae al default (orden=0) cuando el día no tiene asignación propia", () => {
  it("1 material subido (orden=0), día sin override ni asignación propia: muestra su nombre, no 'Sin material'", async () => {
    vi.mocked(listarAudiosOrdenEstacionApi).mockResolvedValueOnce([
      {
        orden_estacion_audio_id: "audio-1",
        orden_estacion_id: "oe-1",
        nombre_archivo: "FSOIR-8.xml",
        orden: 0,
        created_at: "2026-01-01T00:00:00",
        ref: "ref-1",
      },
    ]);
    const oe = makeOE({ periodo_transmision: [makeRow()] });
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() => expect(screen.getByText("FSOIR-8.xml")).toBeInTheDocument());
    expect(screen.queryByText("— Sin material —")).toBeNull();
  });
});

describe("Pendientes 1812 (2026-12-23): los segundos se ven en la columna Horario desde que se despliega la pantalla, no solo al editar", () => {
  it("completa con ':00' el horario de solo lectura de un día sin override", async () => {
    const oe = makeOE({ periodo_transmision: [makeRow({ hora_inicio: "07:00" })] });
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() => expect(screen.getByText("07:00:00")).toBeInTheDocument());
  });
});

describe("Pendientes 1812 (2026-12-23): 'cambio de fecha' en Resultado cuando se mueve la fecha de un día", () => {
  it("mover la fecha de un día (sin tocar spots/horario/material) se marca 'cambio de fecha', ya no 'sin cambio'", () => {
    const oe = makeOE({ periodo_transmision: [makeRow({ fecha: "2025-06-01" })] });
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    fireEvent.click(screen.getByText("Editar"));
    fireEvent.change(screen.getByPlaceholderText("dd/mm/aa"), { target: { value: "2025-06-02" } });
    fireEvent.click(screen.getByText("✓ OK"));

    expect(screen.getByText("cambio de fecha")).toBeInTheDocument();
    expect(screen.queryByText("sin cambio")).toBeNull();
  });
});

describe("ADR-123: RealesForm también ofrece Formato de Horarios Reales, junto a Evidencias", () => {
  it("acepta cualquier formato (p.ej. un PDF) y lo refleja en su propia lista", async () => {
    const oe = makeOE();
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Horarios Reales Recibidos de la Estación")).toBeInTheDocument(),
    );
    // ADR-146: ahora hay 3 tarjetas de "cualquier formato"/"lista blanca" propias, cada
    // una con el mismo texto vacío — ya no es único en la pantalla.
    expect(screen.getAllByText("Sin archivos subidos todavía.").length).toBeGreaterThan(0);

    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputFormato = inputs.filter((el) => el.type === "file")[1];
    const archivo = new File(["contenido"], "horarios.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    fireEvent.change(inputFormato, { target: { files: [archivo] } });

    await waitFor(() => expect(screen.getByText("horarios.xlsx")).toBeInTheDocument());
  });
});

describe("ADR-146: Carga de Órdenes Reales Desde Layout y Formato Enviado al Cliente", () => {
  it("muestra ambos componentes nuevos y ya no muestra 'Reporte del afiliado'", async () => {
    const oe = makeOE();
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    expect(screen.getByText("Cargar Formato de Horarios Reales Enviado al Cliente")).toBeInTheDocument();
    expect(screen.queryByText("Reporte del afiliado")).toBeNull();
  });

  it("'Carga de Órdenes Reales Desde Layout' acepta un csv y lo refleja en su lista", async () => {
    const oe = makeOE();
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );

    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    const archivo = new File(["a,b,c"], "layout.csv", { type: "text/csv" });
    fireEvent.change(inputLayout, { target: { files: [archivo] } });

    await waitFor(() => expect(screen.getByText("layout.csv")).toBeInTheDocument());
  });

  it("ADR-147/ADR-157: aplicar un layout reemplaza la tabla, pero CONCILIA contra lo programado (un día no mencionado se marca como faltante, no desaparece)", async () => {
    const diaA = makeRow({ orden_estacion_dia_id: "dia-a", fecha: "2025-06-01", spots_diarios: 10 });
    const diaB = makeRow({ orden_estacion_dia_id: "dia-b", fecha: "2025-06-02", spots_diarios: 5 });
    const oe = makeOE({ periodo_transmision: [diaA, diaB] });

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-2",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [
        {
          orden_estacion_dia_id: "dia-a",
          fecha_transmision: "2025-06-01",
          hora_inicio: "07:00",
          spots: 15,
          hora_real: "07:00",
        },
        // ADR-157: dia-b no viene en el archivo — el backend lo manda igual, en 0
        // (conciliación completa contra lo programado, no un "no se menciona = sin
        // cambio").
        {
          orden_estacion_dia_id: "dia-b",
          fecha_transmision: "2025-06-02",
          hora_inicio: "07:00",
          spots: 0,
          hora_real: null,
        },
      ],
      nuevos: [],
      errores: [{ fila: 3, motivo: "La estación 'Radio MTY' no coincide con la de esta orden." }],
    });

    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    // dia-a (aplicado) pasa a 15 spots, con bonificación de +5 sobre lo programado (10).
    // ADR-247: la columna "Spots" ya no se muestra con un layout cargado — la señal es
    // el badge de bonificación.
    await waitFor(() => expect(screen.getByText("+5 bonif.")).toBeInTheDocument());
    // ADR-157 (petición del usuario, corrige ADR-151): dia-b no vino en el archivo —
    // sigue mostrándose (ya NO desaparece), marcado como descuento completo (-5).
    expect(screen.getByText("02-jun-25")).toBeInTheDocument();
    expect(screen.getByText("-5 desc.")).toBeInTheDocument();
    expect(screen.queryByText("sin cambio")).toBeNull();

    expect(screen.getByText("Se aplicaron 2 día(s) a la tabla de reales.")).toBeInTheDocument();
    expect(screen.getByText("1 fila(s) no se aplicaron:")).toBeInTheDocument();
    expect(screen.getByText(/Radio MTY/)).toBeInTheDocument();
  });

  it("ADR-247 (petición del usuario, reemplaza ADR-174b): un día con hora REAL fuera de la ventana programada se marca 'fuera de horario', sin generar ninguna incidencia", async () => {
    const diaA = makeRow({
      orden_estacion_dia_id: "dia-a",
      fecha: "2025-06-01",
      hora_inicio: "07:00",
      hora_termino: "07:00",
      spots_diarios: 10,
    });
    const oe = makeOE({ periodo_transmision: [diaA] });

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-ch1",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [
        {
          orden_estacion_dia_id: "dia-a",
          fecha_transmision: "2025-06-01",
          hora_inicio: "07:00",
          spots: 10,
          hora_real: "09:00",
        },
      ],
      nuevos: [],
      errores: [],
    });

    const onAvanzar = vi.fn();
    render(<RealesForm oe={oe} onAvanzar={onAvanzar} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    // La fila muestra la hora REAL (09:00, lo que de verdad pasó), no la programada.
    // Pendientes 1812: la columna siempre completa los segundos a ":00" al desplegarse.
    await waitFor(() => expect(screen.getByText("09:00:00")).toBeInTheDocument());
    expect(screen.getByText("fuera de horario")).toBeInTheDocument();
    // Los spots no cambiaron (10 == 10) — sin bonificación ni descuento.
    expect(screen.queryByText(/bonif\.|desc\./)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    const [horariosReales] = onAvanzar.mock.calls[0];
    // ADR-247: ya no se manda un campo `hora_real` aparte — la hora real YA ES
    // `hora_inicio` de la fila (el backend ya no hace nada con una hora "distinta").
    expect(horariosReales[0].hora_inicio).toBe("09:00");
  });

  it("ADR-247: un día con hora fuera de la ventana Y spots distintos muestra las DOS marcas (fuera de horario + bonificación)", async () => {
    const diaA = makeRow({
      orden_estacion_dia_id: "dia-a",
      fecha: "2025-06-01",
      hora_inicio: "07:00",
      hora_termino: "07:00",
      spots_diarios: 8,
    });
    const oe = makeOE({ periodo_transmision: [diaA] });

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-ch2",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [
        {
          orden_estacion_dia_id: "dia-a",
          fecha_transmision: "2025-06-01",
          hora_inicio: "07:00",
          spots: 11,
          hora_real: "09:00",
        },
      ],
      nuevos: [],
      errores: [],
    });

    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    await waitFor(() => expect(screen.getByText("+3 bonif.")).toBeInTheDocument());
    // ADR-247: "fuera de horario" ya no genera ninguna incidencia — aparece UNA sola
    // vez (el badge de la fila), no también como línea aparte en el panel "Al avanzar a
    // 2.3 se generarán" (solo bonif./desc./registros nuevos).
    expect(screen.getAllByText("fuera de horario")).toHaveLength(1);
  });

  it("ADR-247: una hora real DENTRO de la ventana programada no se marca 'fuera de horario'", async () => {
    const diaA = makeRow({
      orden_estacion_dia_id: "dia-a",
      fecha: "2025-06-01",
      hora_inicio: "07:00",
      hora_termino: "22:00",
      spots_diarios: 8,
    });
    const oe = makeOE({ periodo_transmision: [diaA] });

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-ch3",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [
        {
          orden_estacion_dia_id: "dia-a",
          fecha_transmision: "2025-06-01",
          hora_inicio: "07:00",
          spots: 11, // distinto de lo programado, para que la fila se muestre "modificada"
          hora_real: "09:00", // dentro de la ventana 07:00–22:00
        },
      ],
      nuevos: [],
      errores: [],
    });

    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    await waitFor(() => expect(screen.getByText("+3 bonif.")).toBeInTheDocument());
    expect(screen.queryByText("fuera de horario")).toBeNull();
  });

  it("ADR-253 (corrige un bug real, petición del usuario con captura): 'fuera de horario' compara contra la ventana del DÍA COMPLETO, no contra el renglón puntual que le tocó por el emparejamiento cronológico", async () => {
    // Simula el reparto de un rango (`repartirHoras`/ADR-186): 2 spots del MISMO día,
    // cada uno con su propio `hora_inicio` pero AMBOS comparten `hora_termino` (19:00,
    // el fin del rango capturado) — el bug comparaba la hora real contra el renglón que
    // le tocó (p.ej. el de las 13:00), marcando "fuera de horario" una hora que en
    // realidad cae dentro del día completo (07:00–19:00).
    const diaA = makeRow({
      orden_estacion_dia_id: "dia-a",
      fecha: "2025-06-01",
      hora_inicio: "07:00",
      hora_termino: "19:00",
      spots_diarios: 1,
    });
    const diaB = makeRow({
      orden_estacion_dia_id: "dia-b",
      fecha: "2025-06-01",
      hora_inicio: "13:00",
      hora_termino: "19:00",
      spots_diarios: 1,
    });
    const oe = makeOE({ periodo_transmision: [diaA, diaB] });

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-ch4",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [
        { orden_estacion_dia_id: "dia-a", fecha_transmision: "2025-06-01", hora_inicio: "07:00", spots: 1, hora_real: "06:00" },
        // 09:00 es ANTES del hora_inicio del renglón que le tocó (13:00) pero cae
        // dentro de la ventana del día completo (07:00–19:00) — no debe marcarse.
        { orden_estacion_dia_id: "dia-b", fecha_transmision: "2025-06-01", hora_inicio: "13:00", spots: 1, hora_real: "09:00" },
      ],
      nuevos: [],
      errores: [],
    });

    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    // dia-a: 06:00 SÍ cae fuera de la ventana del día (antes de las 07:00).
    await waitFor(() => expect(screen.getByText("fuera de horario")).toBeInTheDocument());
    // dia-b: 09:00 está dentro de la ventana del día (07:00–19:00) — una sola marca.
    expect(screen.getAllByText("fuera de horario")).toHaveLength(1);
  });

  it("ADR-151: sin cargar ningún layout, la tabla sigue el flujo normal de siempre (periodo_transmision completo)", async () => {
    const diaA = makeRow({ orden_estacion_dia_id: "dia-a", fecha: "2025-06-01", spots_diarios: 10 });
    const diaB = makeRow({ orden_estacion_dia_id: "dia-b", fecha: "2025-06-02", spots_diarios: 5 });
    const oe = makeOE({ periodo_transmision: [diaA, diaB] });

    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    // Ambos días se ven, sin cambios (nadie cargó un layout ni editó nada a mano).
    expect(screen.getByText("01-jun-25")).toBeInTheDocument();
    expect(screen.getByText("02-jun-25")).toBeInTheDocument();
    expect(screen.getAllByText("sin cambio")).toHaveLength(2);
  });

  it("ADR-151: aplicados y días nuevos del layout conviven en la MISMA tabla (ya no hay una tabla aparte)", async () => {
    const diaA = makeRow({ orden_estacion_dia_id: "dia-a", fecha: "2025-06-01", spots_diarios: 10 });
    const oe = makeOE({ periodo_transmision: [diaA] });

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-5",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [
        {
          orden_estacion_dia_id: "dia-a",
          fecha_transmision: "2025-06-01",
          hora_inicio: "07:00",
          spots: 10,
          hora_real: null,
        },
      ],
      nuevos: [{ fecha_transmision: "2025-07-01", hora_inicio: "09:00:00", spots: 6 }],
      errores: [],
    });

    const { container } = render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    fireEvent.change(inputs.filter((el) => el.type === "file")[2], {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    await waitFor(() => expect(screen.getByText("Nuevo")).toBeInTheDocument());
    // Una sola tabla en toda la pantalla, con ambas filas dentro.
    expect(container.querySelectorAll("table.cat-table")).toHaveLength(1);
    expect(screen.getByText("01-jun-25")).toBeInTheDocument();
    expect(screen.getByText("01-jul-25")).toBeInTheDocument();
  });

  it("ADR-149: una fecha+hora del layout que no existe se propone como día nuevo, y se puede quitar antes de avanzar", async () => {
    const oe = makeOE();
    const onAvanzar = vi.fn();

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-3",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [],
      nuevos: [{ fecha_transmision: "2025-07-01", hora_inicio: "09:00:00", spots: 6 }],
      errores: [],
    });

    render(<RealesForm oe={oe} onAvanzar={onAvanzar} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    // ADR-151: el día nuevo aparece dentro de la tabla PRINCIPAL (no en una tabla
    // aparte), marcado con la etiqueta "Nuevo".
    await waitFor(() => expect(screen.getByText("01-jul-25")).toBeInTheDocument());
    // Pendientes 1812: la columna siempre completa los segundos a ":00" al desplegarse.
    expect(screen.getByText("09:00:00")).toBeInTheDocument();
    expect(screen.getByText("Nuevo")).toBeInTheDocument();
    expect(
      screen.getByText("1 día(s) nuevo(s) listo(s) para crear al avanzar a 2.3."),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    expect(onAvanzar).toHaveBeenCalledTimes(1);
    const [, extra] = onAvanzar.mock.calls[0];
    // Pendientes 1812 (corrige un bug real): ya no se trunca a "HH:MM" — el backend
    // manda "HH:MM:SS" completo y así debe viajar hasta `onAvanzar`.
    expect(extra.diasNuevos).toEqual([{ fecha: "2025-07-01", hora: "09:00:00", spots: 6 }]);
  });

  it("ADR-160 (petición del usuario): un día nuevo del layout cuenta como bonificación en el panel de 'Al avanzar a 2.3 se generarán'", async () => {
    const diaA = makeRow({ orden_estacion_dia_id: "dia-a", fecha: "2025-06-01", spots_diarios: 10 });
    const oe = makeOE({ periodo_transmision: [diaA], precio_spot: 800 });

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-8",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      // dia-a sin cambio (sigue en 10) — el backend NUNCA deja de mandar los días ya
      // existentes (ADR-157), aquí se simula el caso "sin cambio" explícitamente.
      aplicados: [
        {
          orden_estacion_dia_id: "dia-a",
          fecha_transmision: "2025-06-01",
          hora_inicio: "07:00",
          spots: 10,
          hora_real: null,
        },
      ],
      // 2 spots que antes NO existían en esta OE — un día nuevo.
      nuevos: [{ fecha_transmision: "2025-07-01", hora_inicio: "09:00:00", spots: 2 }],
      errores: [],
    });

    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    await waitFor(() => expect(screen.getByText("Nuevo")).toBeInTheDocument());

    // ANTES de ADR-160: el panel ignoraba por completo los días nuevos — "no los
    // registró como bonificaciones" (petición del usuario). ADR-160 los sumó al mismo
    // contador de bonificación; ADR-176 (petición del usuario) los separó en su propio
    // contador ("spot(s) en registros nuevos", medido en spots, no en filas) — 2 spots
    // nuevos a $800 c/u = +$1,600.00, y se refleja también en "Reales".
    expect(screen.getByText("• 2 spot(s) en registros nuevos")).toBeInTheDocument();
    expect(screen.queryByText(/bonificación\(es\)/)).toBeNull();
    expect(screen.queryByText(/descuento\(s\)/)).toBeNull();
    expect(screen.getByText("+$1,600.00")).toBeInTheDocument();
    expect(screen.getByText(/Programados 10 spots → Reales 12/)).toBeInTheDocument();
  });

  it("ADR-176 (petición del usuario): la bonificación del panel SUMA los spots de todos los días modificados, no cuenta días", async () => {
    const diaA = makeRow({ orden_estacion_dia_id: "dia-a", fecha: "2025-06-01", spots_diarios: 1 });
    const diaB = makeRow({ orden_estacion_dia_id: "dia-b", fecha: "2025-06-02", spots_diarios: 1 });
    const oe = makeOE({ periodo_transmision: [diaA, diaB], precio_spot: 100 });

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-9",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      // dia-a: +2 sobre lo programado (1 → 3). dia-b: +3 sobre lo programado (1 → 4).
      // Dos DÍAS con bonificación, pero 5 SPOTS en total — el panel debe mostrar 5, no 2.
      aplicados: [
        {
          orden_estacion_dia_id: "dia-a",
          fecha_transmision: "2025-06-01",
          hora_inicio: "07:00",
          spots: 3,
          hora_real: null,
        },
        {
          orden_estacion_dia_id: "dia-b",
          fecha_transmision: "2025-06-02",
          hora_inicio: "07:00",
          spots: 4,
          hora_real: null,
        },
      ],
      nuevos: [],
      errores: [],
    });

    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    await waitFor(() => expect(screen.getByText("+2 bonif.")).toBeInTheDocument());
    expect(screen.getByText("+3 bonif.")).toBeInTheDocument();
    // 2 días afectados, pero 5 SPOTS de bonificación (2 + 3) — no "2 bonificación(es)".
    expect(screen.getByText("• 5 spot(s) de bonificación")).toBeInTheDocument();
    expect(screen.queryByText(/descuento\(s\)/)).toBeNull();
    expect(screen.getByText("+$500.00")).toBeInTheDocument(); // 5 spots × $100
  });

  it("ADR-152: un día nuevo fuera de la campaña de la OC se marca en la tabla y bloquea 'Avanzar'", async () => {
    const oe = makeOE();
    const oc = makeOC({ fecha_inicio_campania: "2025-06-01", fecha_fin_campania: "2025-06-30" });
    const onAvanzar = vi.fn();

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-6",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [],
      // 2025-07-01 cae FUERA de la campaña de `oc` (2025-06-01 a 2025-06-30).
      nuevos: [{ fecha_transmision: "2025-07-01", hora_inicio: "09:00:00", spots: 6 }],
      errores: [],
    });

    render(<RealesForm oe={oe} oc={oc} onAvanzar={onAvanzar} onCancelar={vi.fn()} />);
    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    fireEvent.change(inputs.filter((el) => el.type === "file")[2], {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    await waitFor(() =>
      expect(screen.getByText(/Fuera del rango de campaña/)).toBeInTheDocument(),
    );
    const botonAvanzar = screen.getByRole("button", { name: "Guardar" });
    expect(botonAvanzar).toBeDisabled();

    fireEvent.click(botonAvanzar);
    expect(onAvanzar).not.toHaveBeenCalled();
  });

  it("ADR-153: editar la Fecha de un día nuevo (sin tocar el archivo) corrige el error y habilita 'Avanzar'", async () => {
    const oe = makeOE();
    const oc = makeOC({ fecha_inicio_campania: "2025-06-01", fecha_fin_campania: "2025-06-30" });
    const onAvanzar = vi.fn();

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-7",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [],
      nuevos: [{ fecha_transmision: "2025-07-01", hora_inicio: "09:00:00", spots: 6 }],
      errores: [],
    });

    render(<RealesForm oe={oe} oc={oc} onAvanzar={onAvanzar} onCancelar={vi.fn()} />);
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    fireEvent.change(inputs.filter((el) => el.type === "file")[2], {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });
    await waitFor(() => expect(screen.getByText(/Fuera del rango de campaña/)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Editar" }));
    const inputFecha = document.querySelector(".date-fi") as HTMLInputElement;
    expect(inputFecha).not.toBeNull();
    fireEvent.change(inputFecha, { target: { value: "2025-06-15" } });
    fireEvent.click(screen.getByRole("button", { name: "✓ OK" }));

    expect(screen.queryByText(/Fuera del rango de campaña/)).toBeNull();
    const botonAvanzar = screen.getByRole("button", { name: "Guardar" });
    expect(botonAvanzar).not.toBeDisabled();

    fireEvent.click(botonAvanzar);
    expect(onAvanzar).toHaveBeenCalledTimes(1);
    const [, extra] = onAvanzar.mock.calls[0];
    // Pendientes 1812 (corrige un bug real): ya no se trunca a "HH:MM".
    expect(extra.diasNuevos).toEqual([{ fecha: "2025-06-15", hora: "09:00:00", spots: 6 }]);
  });

  it("ADR-149: 'Quitar' en un día nuevo lo saca de la lista (no se manda al avanzar)", async () => {
    const oe = makeOE();
    const onAvanzar = vi.fn();

    vi.mocked(subirLayoutRealOrdenEstacionApi).mockResolvedValueOnce({
      archivo: {
        orden_estacion_layout_real_id: "lr-4",
        orden_estacion_id: oe.id,
        nombre_archivo: "layout.csv",
        created_at: "2026-09-30T00:00:00",
      },
      aplicados: [],
      nuevos: [{ fecha_transmision: "2025-07-01", hora_inicio: "09:00:00", spots: 6 }],
      errores: [],
    });

    render(<RealesForm oe={oe} onAvanzar={onAvanzar} onCancelar={vi.fn()} />);
    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    fireEvent.change(inputs.filter((el) => el.type === "file")[2], {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });
    await waitFor(() => expect(screen.getByText("01-jul-25")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "✕" }));
    expect(screen.queryByText("01-jul-25")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    const [, extra] = onAvanzar.mock.calls[0];
    expect(extra.diasNuevos).toEqual([]);
  });

  it("ADR-150: clic en 'Cancelar' + desmontar borra el layout subido EN ESTA SESIÓN", async () => {
    const oe = makeOE();
    const onCancelar = vi.fn();
    const { unmount } = render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={onCancelar} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });
    await waitFor(() => expect(screen.getByText("layout.csv")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /Cancelar/ }));
    expect(onCancelar).toHaveBeenCalledTimes(1);
    // En la app real, `onCancelar` hace que el padre quite este componente del árbol —
    // aquí se simula desmontándolo explícitamente.
    unmount();

    await waitFor(() =>
      expect(eliminarLayoutRealOrdenEstacionApi).toHaveBeenCalledWith(oe.id, "lr-1"),
    );
  });

  it("ADR-150: salir SIN tocar 'Cancelar' (navegar a otra sección) también borra el layout de esta sesión", async () => {
    // Reproduce el bug reportado: el usuario sube un layout y abandona la pantalla de
    // Capturar Reales por cualquier otra vía (no el botón Cancelar) — el archivo subido
    // en esta sesión debe borrarse igual, porque la limpieza ahora vive en el
    // desmontaje del componente, no en el click de un botón en particular.
    vi.mocked(eliminarLayoutRealOrdenEstacionApi).mockClear();
    const oe = makeOE();
    const { unmount } = render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    fireEvent.change(inputs.filter((el) => el.type === "file")[2], {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });
    await waitFor(() => expect(screen.getByText("layout.csv")).toBeInTheDocument());

    unmount(); // sin clic en "Cancelar" ni en "Avanzar a 2.3"

    await waitFor(() =>
      expect(eliminarLayoutRealOrdenEstacionApi).toHaveBeenCalledWith(oe.id, "lr-1"),
    );
  });

  it("ADR-150: NO borra un layout que ya existía antes de abrir la pantalla, aunque se desmonte", async () => {
    vi.mocked(eliminarLayoutRealOrdenEstacionApi).mockClear();
    vi.mocked(listarLayoutRealesOrdenEstacionApi).mockResolvedValueOnce([
      {
        orden_estacion_layout_real_id: "lr-viejo",
        orden_estacion_id: "oe-cualquiera",
        nombre_archivo: "layout-anterior.csv",
        created_at: "2026-09-29T00:00:00",
      },
    ]);
    const oe = makeOE();
    const onCancelar = vi.fn();
    const { unmount } = render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={onCancelar} />);

    await waitFor(() => expect(screen.getByText("layout-anterior.csv")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /Cancelar/ }));
    expect(onCancelar).toHaveBeenCalledTimes(1);
    unmount();

    expect(eliminarLayoutRealOrdenEstacionApi).not.toHaveBeenCalled();
  });

  it("ADR-150: si 'Avanzar a 2.3' tuvo éxito, desmontar NO borra el layout recién subido", async () => {
    const oe = makeOE();
    const { unmount, rerender } = render(
      <RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />,
    );

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    fireEvent.change(inputs.filter((el) => el.type === "file")[2], {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });
    await waitFor(() => expect(screen.getByText("layout.csv")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    // El padre real recibiría `onAvanzar`, haría el `await` y solo ENTONCES desmontaría
    // esta pantalla — aquí se simula con un `submitting` transitorio y luego el desmontaje.
    rerender(<RealesForm oe={oe} submitting onAvanzar={vi.fn()} onCancelar={vi.fn()} />);
    unmount();

    expect(eliminarLayoutRealOrdenEstacionApi).not.toHaveBeenCalled();
  });

  it("'Cargar Formato de Horarios Reales Enviado al Cliente' rechaza audio en el front", async () => {
    const oe = makeOE();
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Cargar Formato de Horarios Reales Enviado al Cliente")).toBeInTheDocument(),
    );

    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputCliente = inputs.filter((el) => el.type === "file")[3];
    const archivo = new File(["contenido"], "cancion.mp3", { type: "audio/mpeg" });
    fireEvent.change(inputCliente, { target: { files: [archivo] } });

    await waitFor(() =>
      expect(screen.getByText(/Formato no permitido \(ejecutable\/script\/audio\): \.mp3/)).toBeInTheDocument(),
    );
  });
});

describe("Pendientes 1812 (petición del usuario, 2026-12-27): cargar un layout cuando YA hay reales capturados pide confirmación", () => {
  // El mock de `subirLayoutRealOrdenEstacionApi` se comparte con TODO el archivo (no
  // hay `clearMocks` global) — otras pruebas ya lo llamaron antes de llegar aquí, así
  // que cada prueba limpia su historial de llamadas al inicio, en vez de asumir 0.
  beforeEach(() => {
    vi.mocked(subirLayoutRealOrdenEstacionApi).mockClear();
  });

  it("OE todavía no cerrada (primera captura): sube directo, sin modal", async () => {
    const oe = makeOE({ estatus: "asignada_afiliado" });
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    expect(screen.queryByText("Ya hay registros reales capturados")).toBeNull();
    await waitFor(() => expect(vi.mocked(subirLayoutRealOrdenEstacionApi)).toHaveBeenCalledTimes(1));
  });

  it("OE ya cerrada (reabriendo — ADR-307): pide confirmación antes de subir", async () => {
    const oe = makeOE({ estatus: "reales_conciliados" });
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });

    await waitFor(() =>
      expect(screen.getByText("Ya hay registros reales capturados")).toBeInTheDocument(),
    );
    expect(
      screen.getByText(
        "Si se carga el layout se borrarán todos los registros capturados y se sustituirán por los registros que vengan en el layout. ¿Deseas hacerlo?",
      ),
    ).toBeInTheDocument();
    // Todavía no se subió nada — espera la confirmación.
    expect(vi.mocked(subirLayoutRealOrdenEstacionApi)).not.toHaveBeenCalled();
  });

  it("confirmando con 'Sí', sí sube el archivo", async () => {
    const oe = makeOE({ estatus: "reales_conciliados" });
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });
    await waitFor(() =>
      expect(screen.getByText("Ya hay registros reales capturados")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Sí" }));

    await waitFor(() => expect(vi.mocked(subirLayoutRealOrdenEstacionApi)).toHaveBeenCalledTimes(1));
    // El Dialog de PrimeReact cierra animado — no desaparece en el mismo tick del clic.
    await waitFor(() => expect(screen.queryByText("Ya hay registros reales capturados")).toBeNull());
  });

  it("cancelando con 'No', NO sube nada", async () => {
    const oe = makeOE({ estatus: "reales_conciliados" });
    render(<RealesForm oe={oe} onAvanzar={vi.fn()} onCancelar={vi.fn()} />);

    await waitFor(() =>
      expect(screen.getByText("Carga de Órdenes Reales Desde Layout")).toBeInTheDocument(),
    );
    const inputs = screen.getAllByDisplayValue("") as HTMLInputElement[];
    const inputLayout = inputs.filter((el) => el.type === "file")[2];
    fireEvent.change(inputLayout, {
      target: { files: [new File(["a,b,c"], "layout.csv", { type: "text/csv" })] },
    });
    await waitFor(() =>
      expect(screen.getByText("Ya hay registros reales capturados")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "No" }));

    await waitFor(() => expect(screen.queryByText("Ya hay registros reales capturados")).toBeNull());
    expect(vi.mocked(subirLayoutRealOrdenEstacionApi)).not.toHaveBeenCalled();
  });
});
