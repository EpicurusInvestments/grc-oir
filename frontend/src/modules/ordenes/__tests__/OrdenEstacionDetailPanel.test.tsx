/** Tanda 3: resto de 1.4 — desglose económico OIR/emisora y desvío contra tarifa de
 * referencia, que viven inline en `OrdenEstacionDetailPanel.tsx` (no como selectores puros
 * en `state/selectors.ts`, a diferencia del resto de 1.4 ya cubierto en la Tanda 1).
 * Componente puramente presentacional: no necesita ningún Provider.
 */

import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { listarAudiosOrdenEstacionApi } from "../adapters/escrituraApi";
import { previsualizarPdfOrdenEstacion } from "../adapters/pdfsApi";
import { OrdenEstacionDetailPanel } from "../ordenEstacion/components/OrdenEstacionDetailPanel";
import { afiliados, anunciantes, estaciones, tarifas } from "../state/catalogosCache";
import { makeOC, makeOE, makeRow } from "./fixtures";

vi.mock("../adapters/pdfsApi", () => ({
  previsualizarPdfOrdenEstacion: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("../adapters/escrituraApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../adapters/escrituraApi")>()),
  listarEnviosCorreoOrdenEstacionApi: vi.fn().mockResolvedValue([
    {
      log_envio_correo_id: "log-1",
      orden_estacion_id: "oe-envio",
      tipo_pdf: "servicio",
      destinatario_email: "contacto@afiliado.com",
      usuario: "dev.admin",
      exitoso: true,
      mensaje_error: null,
      fecha_envio: "2026-09-27T14:48:00",
    },
  ]),
  listarAudiosOrdenEstacionApi: vi.fn().mockResolvedValue([]),
}));

// ADR-140: Servicio/Reales dependen de `ContactoAnunciante`, Programados de
// `ContactoAfiliado` — mockeados por separado para poder probarlos de forma
// independiente (un tipo habilitado no debe habilitar el otro).
const listPorAfiliadoMock = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, size: 100, pages: 0 });
vi.mock("@/modules/catalogos/afiliado/api", () => ({
  contactoAfiliadoApi: { listPorAfiliado: (...args: unknown[]) => listPorAfiliadoMock(...args) },
}));
const listPorAnuncianteMock = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, size: 100, pages: 0 });
vi.mock("@/modules/catalogos/anunciante/api", () => ({
  contactoAnuncianteApi: { listPorAnunciante: (...args: unknown[]) => listPorAnuncianteMock(...args) },
}));

// `state/catalogosCache.ts` nace vacío; el componente resuelve `estacion`/`tarifaReferencia`
// contra él, así que sembramos aquí lo mínimo que las pruebas de desvío contra tarifa (abajo)
// necesitan: es6 = XHRC-FM (fm), ta1 = es6/fm/30s → tarifa_bruta 9500, descuento 10%.
estaciones.push({ id: "es6", afiliado_id: "af3", plaza_id: "pl1", nombre_estacion: "XHRC-FM", frecuencia: "100.9 FM", tipo_senal: "fm" });
tarifas.push({ id: "ta1", anunciante_id: "an1", estacion_id: "es6", duracion_spot: "30s", producto: "spot", tarifa_bruta: 9500, descuento_pct: 10, tarifa_neta: 8550 });
afiliados.push({ id: "af3", nombre_afiliado: "Afiliado Tres", porcentaje_participacion_oir_default: 20 });
anunciantes.push({
  id: "an1",
  agencia_id: null,
  nombre_comercial: "Anunciante Uno",
  nombre_fiscal: "Anunciante Uno SA de CV",
  rfc_anunciante: "ANU900101AB1",
  dias_credito_default: 30,
  categoria_id: "cat1",
});

// Nota: SIN valor por defecto para `oc` a propósito — un parámetro con default no puede
// distinguir "no lo pasé" de "pasé undefined a propósito" (ambos casos activan el default),
// y la prueba de "sin OrdenCliente asociada" necesita que oc llegue como undefined de verdad.
function renderPanel(
  oe: ReturnType<typeof makeOE>,
  oc: ReturnType<typeof makeOC> | undefined,
  onEditar: () => void = vi.fn(),
) {
  return render(
    <OrdenEstacionDetailPanel
      oe={oe}
      oc={oc}
      incidencias={[]}
      onVerOC={vi.fn()}
      onEditar={onEditar}
      onCapturarReales={vi.fn()}
      onVerVerificacion={vi.fn()}
    />,
  );
}

describe("ADR-211 (petición del usuario): el detalle ya no permite subir material nuevo", () => {
  it("'Material a Transmitir' se ve (título, texto de ayuda) pero sin el selector de archivos", async () => {
    const oe = makeOE();
    const { container } = renderPanel(oe, makeOC());

    await screen.findByText("Material a Transmitir");
    expect(container.querySelector('input[type="file"]')).toBeNull();
  });
});

describe("ADR-213 (petición del usuario): el detalle tampoco permite quitar material", () => {
  it("un audio existente muestra 'Descargar' pero no 'Quitar'", async () => {
    vi.mocked(listarAudiosOrdenEstacionApi).mockResolvedValueOnce([
      {
        orden_estacion_audio_id: "au-1",
        orden_estacion_id: "oe-1",
        nombre_archivo: "spot.mp3",
        orden: 0,
        created_at: "2026-10-01",
        ref: "orden_estacion/audios/spot.mp3",
      },
    ]);
    const oe = makeOE();
    renderPanel(oe, makeOC());

    await screen.findByText("spot.mp3");
    expect(screen.getByRole("button", { name: "Descargar" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Quitar" })).toBeNull();
  });
});

describe("Desglose económico OIR / emisora — 1.4", () => {
  it("calcula importe, % OIR, IVA y totales de cada lado correctamente (25 spots × $800, 20% OIR)", () => {
    const oe = makeOE({
      precio_spot: 800,
      porcentaje_participacion_oir: 20,
      periodo_transmision: [makeRow({ fecha: "2025-06-01", spots_diarios: 10 }), makeRow({ fecha: "2025-06-02", spots_diarios: 15 })],
    });
    renderPanel(oe, makeOC());

    // importe = 25 × 800 = 20,000; OIR = 20,000 × 20% = 4,000; emisora = 16,000
    expect(screen.getByText("$20,000.00")).toBeInTheDocument();
    expect(screen.getByText("$4,000.00")).toBeInTheDocument(); // importe OIR
    expect(screen.getByText("$640.00")).toBeInTheDocument(); // iva OIR = 4,000 × 16%
    expect(screen.getByText("$4,640.00")).toBeInTheDocument(); // total OIR
    expect(screen.getByText("$16,000.00")).toBeInTheDocument(); // importe emisora
    expect(screen.getByText("$2,560.00")).toBeInTheDocument(); // iva emisora = 16,000 × 16%
    expect(screen.getByText("$18,560.00")).toBeInTheDocument(); // total emisora
  });
});

describe("Desvío contra tarifa de referencia — 1.4", () => {
  it("muestra el % de desvío contra la tarifa de referencia vigente del catálogo", () => {
    // es6 = XHRC-FM, plaza pl1, tipo fm. ta1 = pl1/fm/30s: tarifa_bruta 9500, descuento 10%
    // → tarifaRefNeta = 8,550. precio_spot 9,405 = 8,550 × 1.10 → desvío exacto de +10.0%.
    // ADR-106: la duración es propia de la OE (ya no de la OC).
    const oe = makeOE({ estacion_id: "es6", plaza_id: "pl1", duracion_spot: "30s", precio_spot: 9405 });
    renderPanel(oe, makeOC());

    expect(screen.getByText(/Tarifa de referencia \(catálogo, FM\): \$8,550\.00/)).toBeInTheDocument();
    expect(screen.getByText(/\+10\.0% vs\. catálogo/)).toBeInTheDocument();
  });

  it("sin tarifa de referencia vigente para la combinación, no revienta — pero la línea se omite por completo (no muestra un '—' explícito)", () => {
    // ta1 solo cubre 30s — 60s no tiene ninguna tarifa vigente para es6/fm.
    const oe = makeOE({ estacion_id: "es6", plaza_id: "pl1", duracion_spot: "60s", precio_spot: 9000 });
    expect(() => renderPanel(oe, makeOC())).not.toThrow();
    expect(screen.queryByText(/Tarifa de referencia/)).toBeNull();
  });

  it("sin OrdenCliente asociada (oc undefined), tampoco revienta", () => {
    const oe = makeOE({ estacion_id: "es6", plaza_id: "pl1" });
    expect(() => renderPanel(oe, undefined)).not.toThrow();
    expect(screen.getByText("La Orden de Servicio ya no existe.")).toBeInTheDocument();
  });
});

describe('Botón "Editar" — corrección de errores de captura antes de transmitir', () => {
  it("en 'asignada_afiliado' (borrador/asignada real), el botón aparece y llama a onEditar", () => {
    const onEditar = vi.fn();
    const oe = makeOE({ estatus: "asignada_afiliado" });
    renderPanel(oe, makeOC(), onEditar);

    fireEvent.click(screen.getByText("Editar"));
    expect(onEditar).toHaveBeenCalledOnce();
  });

  it("en 'programados_conciliados' (ya transmitiendo), el botón NO aparece", () => {
    const oe = makeOE({ estatus: "programados_conciliados" });
    renderPanel(oe, makeOC());
    expect(screen.queryByText("Editar")).toBeNull();
  });

  it("en 'reales_conciliados' (ya cerrada), el botón NO aparece", () => {
    const oe = makeOE({ estatus: "reales_conciliados" });
    renderPanel(oe, makeOC());
    expect(screen.queryByText("Editar")).toBeNull();
  });
});

describe('Pendientes 1812 (petición del usuario, 2026-12-23): "Editar Reales" sigue disponible tras 2.3 mientras la ORDEN no esté cerrada', () => {
  it("en 'reales_conciliados' con la OC todavía abierta, aparece 'Editar Reales' junto a 'Ver verificación'", () => {
    const onCapturarReales = vi.fn();
    const oe = makeOE({ estatus: "reales_conciliados" });
    render(
      <OrdenEstacionDetailPanel
        oe={oe}
        oc={makeOC({ estatus_orden: "orden_cliente_con_vobo" })}
        incidencias={[]}
        onVerOC={vi.fn()}
        onEditar={vi.fn()}
        onCapturarReales={onCapturarReales}
        onVerVerificacion={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByText("✎ Editar Reales"));
    expect(onCapturarReales).toHaveBeenCalledOnce();
    expect(screen.getByText("Ver verificación →")).toBeInTheDocument();
  });

  it("en 'reales_conciliados' con la OC ya cerrada ('orden_cerrada'), 'Editar Reales' YA NO aparece — solo 'Ver verificación'", () => {
    const oe = makeOE({ estatus: "reales_conciliados" });
    renderPanel(oe, makeOC({ estatus_orden: "orden_cerrada" }));

    expect(screen.queryByText("✎ Editar Reales")).toBeNull();
    expect(screen.getByText("Ver verificación →")).toBeInTheDocument();
  });

  it("en 'reales_conciliados' con la OC ya cobrada ('cobrada'), 'Editar Reales' tampoco aparece", () => {
    const oe = makeOE({ estatus: "reales_conciliados" });
    renderPanel(oe, makeOC({ estatus_orden: "cobrada" }));

    expect(screen.queryByText("✎ Editar Reales")).toBeNull();
  });
});

describe("PDFs de la orden interna — botones de descarga por etapa", () => {
  it("en 'asignada_afiliado', ya aparecen servicio y programados (ADR-121), no reales", () => {
    const oe = makeOE({ estatus: "asignada_afiliado" });
    renderPanel(oe, makeOC());

    expect(screen.getByText(/PDF #1 · Orden de servicio/)).toBeInTheDocument();
    expect(screen.getByText(/PDF #2 · Programados/)).toBeInTheDocument();
    expect(screen.queryByText(/PDF #3 · Reales/)).toBeNull();
  });

  it("en 'programados_conciliados', aparecen servicio y programados, no reales", () => {
    const oe = makeOE({ estatus: "programados_conciliados" });
    renderPanel(oe, makeOC());

    expect(screen.getByText(/PDF #1 · Orden de servicio/)).toBeInTheDocument();
    expect(screen.getByText(/PDF #2 · Programados/)).toBeInTheDocument();
    expect(screen.queryByText(/PDF #3 · Reales/)).toBeNull();
  });

  it("en 'reales_conciliados', aparecen los 3 y cada uno ofrece Imprimir/Abrir correo con su propio tipo", async () => {
    const oe = makeOE({ estatus: "reales_conciliados" });
    renderPanel(oe, makeOC());

    expect(screen.getByText(/PDF #1 · Orden de servicio/)).toBeInTheDocument();
    expect(screen.getByText(/PDF #2 · Programados/)).toBeInTheDocument();
    expect(screen.getByText(/PDF #3 · Reales/)).toBeInTheDocument();

    // ADR-120: el clic ya no abre el PDF directo — primero propone Enviar/Imprimir.
    fireEvent.click(screen.getByText(/PDF #3 · Reales/));
    fireEvent.click(screen.getByText("🖨️ Imprimir"));
    expect(previsualizarPdfOrdenEstacion).toHaveBeenCalledWith(oe.id, "reales", oe.folio_orden_interna);
    await waitFor(() => expect(screen.queryByText("🖨️ Imprimir")).toBeNull());
  });
});

describe("'Enviado a...' es una confirmación transitoria (ADR-135)", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("se muestra al cargar el historial y se oculta sola a los 10s", async () => {
    const oe = makeOE({ estatus: "reales_conciliados" });
    vi.useFakeTimers();
    renderPanel(oe, makeOC());

    // Deja resolver el `listarEnviosCorreoOrdenEstacionApi` mockeado (microtask).
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText(/Enviado a contacto@afiliado\.com/)).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(10_000);
    });

    expect(screen.queryByText(/Enviado a contacto@afiliado\.com/)).toBeNull();
  });
});

describe("ADR-140/ADR-145: Servicio/Reales dependen del anunciante; Programados del afiliado", () => {
  it("un tipo habilitado no habilita al otro — cada uno consulta su propio catálogo de contactos", async () => {
    // Anunciante CON contacto activo; afiliado SIN ninguno.
    listPorAnuncianteMock.mockResolvedValueOnce({
      items: [
        {
          contacto_anunciante_id: "ca-1",
          anunciante_id: "an1",
          nombre_contacto: "Contacto",
          email_contacto: "anunciante@x.com",
          activo: true,
        },
      ],
      total: 1,
      page: 1,
      size: 100,
      pages: 1,
    });
    listPorAfiliadoMock.mockResolvedValueOnce({ items: [], total: 0, page: 1, size: 100, pages: 0 });

    const oe = makeOE({ estatus: "reales_conciliados", estacion_id: "es6" });
    renderPanel(oe, makeOC());

    await waitFor(() => expect(listPorAnuncianteMock).toHaveBeenCalledWith("an1", { activo: true, size: 100 }));
    await waitFor(() => expect(listPorAfiliadoMock).toHaveBeenCalledWith("af3", { activo: true, size: 100 }));

    // PDF #1 (Servicio) → depende del anunciante, que SÍ tiene contacto activo.
    fireEvent.click(screen.getByText(/PDF #1 · Orden de servicio/));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Abrir correo/ })).not.toBeDisabled(),
    );
    fireEvent.click(screen.getByText("Cancelar"));

    // PDF #2 (Programados) → depende del afiliado, que NO tiene ninguno.
    fireEvent.click(screen.getByText(/PDF #2 · Programados/));
    expect(screen.getByRole("button", { name: /Abrir correo/ })).toBeDisabled();
    expect(
      screen.getByRole("button", { name: /Abrir correo/ }).getAttribute("title"),
    ).toBe("El afiliado no tiene contactos activos con correo cargado.");
  });
});

describe("Periodo de transmisión — agrupado por fecha (ADR-196, corrige un bug real)", () => {
  it("varias filas reales de la MISMA fecha (1 por spot) se muestran como UN solo renglón, con Horario = el rango completo y Spots = la suma", () => {
    const oe = makeOE({
      periodo_transmision: [
        makeRow({ fecha: "2026-10-13", hora_inicio: "08:05", hora_termino: "08:05", spots_diarios: 1 }),
        makeRow({ fecha: "2026-10-13", hora_inicio: "10:00", hora_termino: "22:00", spots_diarios: 1 }),
        makeRow({ fecha: "2026-10-13", hora_inicio: "14:00", hora_termino: "22:00", spots_diarios: 1 }),
        makeRow({ fecha: "2026-10-13", hora_inicio: "18:00", hora_termino: "22:00", spots_diarios: 1 }),
        makeRow({ fecha: "2026-10-14", hora_inicio: "09:00", hora_termino: "21:00", spots_diarios: 4 }),
      ],
    });
    renderPanel(oe, makeOC());

    const filas = screen.getAllByRole("row");
    // encabezado + 2 fechas agrupadas (13 y 14) + pie de total — no 5 renglones sueltos.
    expect(filas).toHaveLength(4);
    expect(screen.getByText("13-oct-26")).toBeInTheDocument();
    expect(screen.getByText("08:05–22:00")).toBeInTheDocument(); // rango completo del grupo del 13
    expect(screen.getByText("14-oct-26")).toBeInTheDocument();
    expect(screen.getByText("09:00–21:00")).toBeInTheDocument();
  });

  it("un día cancelado se sigue mostrando atenuado, como un solo renglón agrupado", () => {
    const oe = makeOE({
      periodo_transmision: [
        makeRow({ fecha: "2026-10-15", hora_inicio: "07:00", hora_termino: "07:00", spots_diarios: 1, cancelada: true }),
        makeRow({ fecha: "2026-10-15", hora_inicio: "08:00", hora_termino: "08:00", spots_diarios: 1, cancelada: true }),
      ],
    });
    renderPanel(oe, makeOC());
    expect(screen.getByText("Cancelado")).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(3); // encabezado + 1 fecha + pie
  });
});
