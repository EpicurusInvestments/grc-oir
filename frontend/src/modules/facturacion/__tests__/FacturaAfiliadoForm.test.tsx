/** "Asignación a órdenes estación" de FacturaAfiliado (alta Y edición): el combo "Folio
 * de la Orden de Transmisión (OT)" solo lista las OI `cerrada` del afiliado elegido,
 * permite agregar VARIAS (una por una, ya no se auto-llenan Subtotal/IVA al elegir),
 * muestra en vivo el tablero de totales (Subtotal/IVA/Total asignados — el IVA se
 * prorratea contra el capturado — y Diferencia vs. el total de la factura), y se limpia
 * si se cambia de afiliado. Al editar, además, se puede reasignar el afiliado y la lista
 * llega precargada con lo ya asignado. También cubre la subida de PDF/XML de la factura.
 */

import { StrictMode } from "react";

import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { FacturaAfiliadoForm } from "../facturaAfiliado/components/FacturaAfiliadoForm";
import type { OrdenEstacionFacturableAfiliado } from "../types";

const subirMock = vi.fn();
const ordenesFacturablesMock = vi.fn();
const leerCfdiMock = vi.fn();

vi.mock("../hooks", () => ({
  useAfiliados: () => ({
    data: [
      { id: "af-1", etiqueta: "Radiorama Jalisco SA de CV" },
      { id: "af-2", etiqueta: "Grupo ACIR SA de CV" },
    ],
  }),
  useOrdenesFacturablesAfiliado: (afiliadoId: string | null, excluirDeFacturaId?: string) => ({
    data: afiliadoId ? ordenesFacturablesMock(afiliadoId, excluirDeFacturaId) : [],
  }),
}));

vi.mock("../api", () => ({
  adjuntosFacturacionApi: {
    subir: (...args: unknown[]) => subirMock(...args),
    ver: vi.fn(),
  },
  cfdiApi: {
    leer: (...args: unknown[]) => leerCfdiMock(...args),
  },
  nombreDeAdjuntoFacturacionRef: (ref: string) => ref,
}));

const OE_A: OrdenEstacionFacturableAfiliado = {
  orden_estacion_id: "oe-a",
  folio_orden_estacion: "OE-2026-0041A",
  nombre_estacion: "XHMT-FM",
  importe_emisora: "285600.00",
  iva_emisora: "45696.00",
  total_emisora: "331296.00",
};

const OE_B: OrdenEstacionFacturableAfiliado = {
  orden_estacion_id: "oe-b",
  folio_orden_estacion: "OE-2026-0041B",
  nombre_estacion: "XHRC-FM",
  importe_emisora: "168000.00",
  iva_emisora: "26880.00",
  total_emisora: "194880.00",
};

/** Campo que sigue a una etiqueta `.fl` (mismo patrón que `domHelpers.ts` de `ordenes/`,
 *  duplicado aquí porque `facturacion/__tests__` no tiene ese helper compartido todavía). */
function campoTrasEtiqueta<T extends Element = HTMLInputElement>(container: HTMLElement, texto: string): T {
  const etiquetas = Array.from(container.querySelectorAll(".fl"));
  const etiqueta = etiquetas.find((el) => el.textContent?.trim().startsWith(texto));
  if (!etiqueta) throw new Error(`No se encontró la etiqueta "${texto}"`);
  const campo = etiqueta.nextElementSibling;
  if (campo?.matches("input, select, textarea")) return campo as T;
  const interno = campo?.querySelector("input, select, textarea");
  if (!interno) throw new Error(`"${texto}" no tiene un campo después`);
  return interno as T;
}

/** Valor mostrado en una tarjeta de `TableroTotalesAsignacion` (Subtotal/IVA/Total/
 *  Diferencia) — distinto de `campoTrasEtiqueta` (esas tarjetas son `<div>`, no
 *  inputs). Toma la ÚLTIMA coincidencia exacta del label: el form también tiene
 *  campos de captura llamados literalmente "Subtotal"/"IVA" (`<div className="fl">`),
 *  que aparecen ANTES en el DOM que el tablero de la sección "Asignación...". */
function valorDeTarjeta(container: HTMLElement, label: string): string {
  const etiquetas = Array.from(container.querySelectorAll("div")).filter(
    (el) => el.children.length === 0 && el.textContent?.trim() === label,
  );
  const etiqueta = etiquetas[etiquetas.length - 1];
  if (!etiqueta) throw new Error(`No se encontró la tarjeta "${label}"`);
  const valor = etiqueta.nextElementSibling;
  if (!valor) throw new Error(`"${label}" no tiene un valor después`);
  return valor.textContent ?? "";
}

// ADR-221b (combos largos → SearchableSelect): se elige por LABEL, no por id.
const ETIQUETA_AFILIADO: Record<string, string> = {
  "af-1": "Radiorama Jalisco SA de CV",
  "af-2": "Grupo ACIR SA de CV",
};
function elegirAfiliado(container: HTMLElement, id = "af-1") {
  const input = campoTrasEtiqueta<HTMLInputElement>(container, "Afiliado");
  const texto = ETIQUETA_AFILIADO[id];
  fireEvent.change(input, { target: { value: texto } });
  fireEvent.mouseDown(screen.getByText(texto));
}

function agregarOrdenEstacion(folio: string) {
  const buscador = screen.getByPlaceholderText("Buscar por folio y agregar…");
  fireEvent.change(buscador, { target: { value: folio } });
  fireEvent.mouseDown(screen.getByText((c) => c.startsWith(folio)));
}

describe("FacturaAfiliadoForm — Asignación a órdenes estación", () => {
  it("el combo aparece deshabilitado hasta elegir un afiliado", () => {
    render(<FacturaAfiliadoForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByPlaceholderText("Buscar por folio y agregar…")).toBeDisabled();
  });

  it("al elegir un afiliado, el combo se habilita y solo lista sus OI cerradas", () => {
    ordenesFacturablesMock.mockReturnValue([OE_A]);
    const { container } = render(<FacturaAfiliadoForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAfiliado(container);

    const buscador = screen.getByPlaceholderText("Buscar por folio y agregar…");
    expect(buscador).toBeEnabled();
    fireEvent.change(buscador, { target: { value: "0041" } });
    expect(screen.getByText("OE-2026-0041A — XHMT-FM")).toBeInTheDocument();
  });

  it("al elegir un folio se agrega a la lista, autollena Subtotal/IVA, y desaparece del buscador", () => {
    ordenesFacturablesMock.mockReturnValue([OE_A, OE_B]);
    const { container } = render(<FacturaAfiliadoForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAfiliado(container);
    agregarOrdenEstacion("OE-2026-0041A");

    // La OE elegida aparece en la lista de asignadas y en la tarjeta Subtotal del
    // tablero (el IVA/Total de la tarjeta son el 16% real de la OE, 45,696.00/
    // 331,296.00 — no coinciden con este monto). `fmtMoneda` da formato de moneda MXN
    // ("$285,600.00"), no el string crudo.
    expect(screen.getAllByText("$285,600.00").length).toBe(2);
    // ...y ya no se ofrece de nuevo en el buscador.
    fireEvent.change(screen.getByPlaceholderText("Buscar por folio y agregar…"), { target: { value: "0041" } });
    expect(screen.queryByText("OE-2026-0041A — XHMT-FM")).toBeNull();
    expect(screen.getByText("OE-2026-0041B — XHRC-FM")).toBeInTheDocument();

    // Fix (petición del usuario, corregido 2026-12-02): Subtotal/IVA AHORA SÍ se
    // autollenan con la suma de las OE elegidas (mismo criterio que Agencia/Vendedor) —
    // mientras no se toquen a mano ni se cargue el XML.
    const subtotal = campoTrasEtiqueta(container, "Subtotal");
    const iva = campoTrasEtiqueta(container, "IVA");
    expect(subtotal.value).toBe("285600.00");
    expect(iva.value).toBe("45696.00");
  });

  it("el tablero de totales asigna Subtotal/IVA/Total de las OE elegidas y la Diferencia contra lo capturado", () => {
    ordenesFacturablesMock.mockReturnValue([OE_A, OE_B]);
    const { container } = render(<FacturaAfiliadoForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAfiliado(container);
    agregarOrdenEstacion("OE-2026-0041A");
    agregarOrdenEstacion("OE-2026-0041B");

    // Fix (petición del usuario, corregido 2026-12-02): el IVA asignado ya NO se
    // prorratea contra lo capturado arriba — es el 16% real de cada OE (coincide con
    // sumar sus `iva_emisora`: 45,696.00 + 26,880.00 = 72,576.00; Total coincide con
    // sumar `total_emisora`: 331,296.00 + 194,880.00 = 526,176.00).
    expect(valorDeTarjeta(container, "Subtotal")).toBe("$453,600.00");
    expect(valorDeTarjeta(container, "IVA")).toBe("$72,576.00");
    expect(valorDeTarjeta(container, "Total")).toBe("$526,176.00");

    // Para que la Diferencia dé 0 hay que capturar AMBOS Subtotal e IVA correctos —
    // ya no basta con el Subtotal, porque el IVA ya no se prorratea solo.
    fireEvent.change(campoTrasEtiqueta(container, "Subtotal"), { target: { value: "453600.00" } });
    fireEvent.change(campoTrasEtiqueta(container, "IVA"), { target: { value: "72576.00" } });
    expect(valorDeTarjeta(container, "Diferencia")).toBe("$0.00");
  });

  it("fix (bug real reportado con captura): la Diferencia no pierde un centavo por residuo de punto flotante", () => {
    // Caso real reportado: Subtotal/IVA capturados 957.00/153.12 (total 1110.12), una
    // sola OE asignada de 576.00. El IVA prorrateado (153.12 * 576/957) y la Diferencia
    // resultante dejan un residuo de punto flotante en JS (92.160000000000004,
    // 441.9599999999999) que antes se mostraba truncado como "$441.95" en vez de
    // "$441.96" — `fmtMoneda` trunca a propósito (asume un Decimal ya limpio del
    // backend), así que el redondeo tiene que pasar ANTES, en el cálculo del propio form.
    const OE_C: OrdenEstacionFacturableAfiliado = {
      orden_estacion_id: "oe-c",
      folio_orden_estacion: "OT-2026-11-000070A",
      nombre_estacion: "La que Buena MTY",
      importe_emisora: "576.00",
      iva_emisora: "92.16",
      total_emisora: "668.16",
    };
    ordenesFacturablesMock.mockReturnValue([OE_C]);
    const { container } = render(<FacturaAfiliadoForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAfiliado(container);
    fireEvent.change(campoTrasEtiqueta(container, "Subtotal"), { target: { value: "957.00" } });
    fireEvent.change(campoTrasEtiqueta(container, "IVA"), { target: { value: "153.12" } });
    agregarOrdenEstacion("OT-2026-11-000070A");

    expect(valorDeTarjeta(container, "Subtotal")).toBe("$576.00");
    expect(valorDeTarjeta(container, "IVA")).toBe("$92.16");
    expect(valorDeTarjeta(container, "Total")).toBe("$668.16");
    expect(valorDeTarjeta(container, "Diferencia")).toBe("$441.96");
  });

  it("quitar una OE de la lista la regresa al buscador y baja el Subtotal asignado", () => {
    ordenesFacturablesMock.mockReturnValue([OE_A, OE_B]);
    const { container } = render(<FacturaAfiliadoForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAfiliado(container);
    agregarOrdenEstacion("OE-2026-0041A");
    agregarOrdenEstacion("OE-2026-0041B");
    expect(valorDeTarjeta(container, "Subtotal")).toBe("$453,600.00");

    fireEvent.click(screen.getAllByTitle("Quitar de esta factura")[0]);

    // Solo queda OE-B asignada: el Subtotal baja a su propio importe_emisora (aparece
    // en el renglón de la OE y en la tarjeta Subtotal del tablero — el IVA/Total de la
    // tarjeta son el 16% real de OE-B, 26,880.00/194,880.00, no coinciden con esto).
    expect(screen.queryByText("$453,600.00")).toBeNull();
    expect(screen.getAllByText("$168,000.00").length).toBe(2);
    // OE-A vuelve a estar disponible en el buscador.
    fireEvent.change(screen.getByPlaceholderText("Buscar por folio y agregar…"), { target: { value: "0041" } });
    expect(screen.getByText("OE-2026-0041A — XHMT-FM")).toBeInTheDocument();
  });

  it("cambiar de afiliado limpia las OI ya elegidas", () => {
    ordenesFacturablesMock.mockImplementation((id: string) => (id === "af-1" ? [OE_A] : [OE_B]));
    const { container } = render(<FacturaAfiliadoForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAfiliado(container, "af-1");
    agregarOrdenEstacion("OE-2026-0041A");
    expect(screen.getAllByText("$285,600.00").length).toBe(2); // renglón + tarjeta Subtotal

    elegirAfiliado(container, "af-2");
    expect(screen.queryByText("$285,600.00")).toBeNull();
    expect(screen.getByText("Sin órdenes internas agregadas todavía.")).toBeInTheDocument();
  });

  it("al guardar con folios elegidos, onSubmit recibe ordenes_estacion_ids con ambos", async () => {
    ordenesFacturablesMock.mockReturnValue([OE_A, OE_B]);
    const onSubmit = vi.fn();
    const { container } = render(<FacturaAfiliadoForm onSubmit={onSubmit} onCancel={vi.fn()} />);
    elegirAfiliado(container);
    agregarOrdenEstacion("OE-2026-0041A");
    agregarOrdenEstacion("OE-2026-0041B");

    fireEvent.change(campoTrasEtiqueta(container, "Folio de la factura"), { target: { value: "EMI-9000" } });
    fireEvent.change(campoTrasEtiqueta(container, "Fecha de la factura"), { target: { value: "2026-04-10" } });
    fireEvent.change(campoTrasEtiqueta(container, "Subtotal"), { target: { value: "453600.00" } });
    fireEvent.change(campoTrasEtiqueta(container, "IVA"), { target: { value: "72576.00" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));

    // `handleSubmit` de react-hook-form + zodResolver valida de forma asíncrona.
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].ordenes_estacion_ids).toEqual(["oe-a", "oe-b"]);
  });

  it("sin elegir ningún folio, onSubmit recibe ordenes_estacion_ids vacío (la asignación sigue siendo opcional)", async () => {
    ordenesFacturablesMock.mockReturnValue([]);
    const onSubmit = vi.fn();
    const { container } = render(<FacturaAfiliadoForm onSubmit={onSubmit} onCancel={vi.fn()} />);
    elegirAfiliado(container);
    fireEvent.change(campoTrasEtiqueta(container, "Folio de la factura"), { target: { value: "EMI-9001" } });
    fireEvent.change(campoTrasEtiqueta(container, "Fecha de la factura"), { target: { value: "2026-04-10" } });
    fireEvent.change(campoTrasEtiqueta(container, "Subtotal"), { target: { value: "1000" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));

    // Sin órdenes asignadas, el Subtotal capturado (1000) no cuadra con el Subtotal
    // asignado (0) — aparece el diálogo de confirmación (fix: avisar si los totales no
    // cuadran antes de guardar).
    fireEvent.click(await screen.findByRole("button", { name: "Guardar de todos modos" }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].ordenes_estacion_ids).toEqual([]);
  });

  it("fix: en edición, el afiliado se puede reasignar y la sección de asignación también aparece", async () => {
    ordenesFacturablesMock.mockReturnValue([]);
    render(
      <FacturaAfiliadoForm
        isEdit
        defaultValues={{
          afiliado_id: "af-1",
          factura_emisora: "EMI-2025-118",
          fecha_factura_afiliado: "2025-04-10",
          monto_factura_afiliado: "334904.00",
          iva_factura_afiliado: "53584.64",
        }}
        onSubmit={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(await screen.findByDisplayValue("Radiorama Jalisco SA de CV")).toBeEnabled();
    expect(screen.getByText("Asignación a órdenes estación")).toBeInTheDocument();
    expect(screen.getByText("Folio de la Orden de Transmisión (OT)")).toBeInTheDocument();
  });

  it("fix (petición del usuario): en edición, manda el id de la propia factura para que el combo no excluya sus propias OE", async () => {
    ordenesFacturablesMock.mockReturnValue([]);
    render(
      <FacturaAfiliadoForm
        isEdit
        defaultValues={{
          afiliado_id: "af-1",
          factura_emisora: "EMI-2025-118",
          fecha_factura_afiliado: "2025-04-10",
          monto_factura_afiliado: "334904.00",
          iva_factura_afiliado: "53584.64",
        }}
        facturaAfiliadoIdActual="fa-1"
        onSubmit={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    await screen.findByDisplayValue("Radiorama Jalisco SA de CV");
    expect(ordenesFacturablesMock).toHaveBeenCalledWith("af-1", "fa-1");
  });

  it("fix: en edición, precarga las OI ya asignadas y sobreviven al doble-render de StrictMode", async () => {
    // Regresión real: un `useRef` de "¿ya corrió el efecto?" (en vez de comparar
    // contra el afiliado con el que se montó) se ve engañado por el doble
    // montaje/efecto que React StrictMode hace a propósito en desarrollo — el
    // formulario SÍ usa `<StrictMode>` en `main.tsx`, así que hay que probarlo así
    // para que esta regresión no vuelva a colarse sin que la prueba la note.
    ordenesFacturablesMock.mockReturnValue([OE_A, OE_B]);
    const onSubmit = vi.fn();
    render(
      <StrictMode>
        <FacturaAfiliadoForm
          isEdit
          defaultValues={{
            afiliado_id: "af-1",
            factura_emisora: "EMI-2025-118",
            fecha_factura_afiliado: "2025-04-10",
            monto_factura_afiliado: "453600.00",
            iva_factura_afiliado: "72576.00",
          }}
          asignacionesIniciales={[
            {
              id: "asig-1",
              factura_afiliado_id: "fa-1",
              orden_estacion_id: "oe-a",
              monto_asignado: "285600.00",
              notas_asignacion: null,
              folio_orden_estacion: "OE-2026-0041A",
              nombre_estacion: "XHMT-FM",
              folio_orden: "OC-2026-0041",
            },
          ]}
          onSubmit={onSubmit}
          onCancel={vi.fn()}
        />
      </StrictMode>,
    );
    await screen.findByDisplayValue("Radiorama Jalisco SA de CV");
    expect(screen.getByText("OE-2026-0041A")).toBeInTheDocument();
    // Aparece dos veces: en el renglón de la OE y en la tarjeta "Asignado" (coincide
    // porque es la única seleccionada).
    expect(screen.getAllByText("$285,600.00").length).toBe(2);

    fireEvent.click(screen.getByRole("button", { name: "Guardar cambios" }));
    // El Subtotal/IVA capturados (453600.00/72576.00) cubren TAMBIÉN a OE-B, que no
    // está asignada — hay diferencia, así que aparece el diálogo de confirmación antes
    // de guardar (fix: avisar si los totales no cuadran).
    fireEvent.click(await screen.findByRole("button", { name: "Guardar de todos modos" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].afiliado_id).toBe("af-1");
    expect(onSubmit.mock.calls[0][0].ordenes_estacion_ids).toEqual(["oe-a"]);
  });

  it("en edición, cambiar de afiliado limpia las OI ya asignadas (eran del afiliado anterior)", async () => {
    ordenesFacturablesMock.mockImplementation((id: string) => (id === "af-1" ? [OE_A] : [OE_B]));
    const { container } = render(
      <FacturaAfiliadoForm
        isEdit
        defaultValues={{
          afiliado_id: "af-1",
          factura_emisora: "EMI-2025-118",
          fecha_factura_afiliado: "2025-04-10",
          monto_factura_afiliado: "334904.00",
          iva_factura_afiliado: "53584.64",
        }}
        asignacionesIniciales={[
          {
            id: "asig-1",
            factura_afiliado_id: "fa-1",
            orden_estacion_id: "oe-a",
            monto_asignado: "285600.00",
            notas_asignacion: null,
            folio_orden_estacion: "OE-2026-0041A",
            nombre_estacion: "XHMT-FM",
            folio_orden: "OC-2026-0041",
          },
        ]}
        onSubmit={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    await screen.findByDisplayValue("Radiorama Jalisco SA de CV");
    expect(screen.getByText("OE-2026-0041A")).toBeInTheDocument();

    elegirAfiliado(container, "af-2");
    expect(screen.queryByText("OE-2026-0041A")).toBeNull();
    expect(screen.getByText("Sin órdenes internas agregadas todavía.")).toBeInTheDocument();
  });

  it("subir el PDF llama a adjuntosFacturacionApi.subir con el tipo correcto y refleja el archivo", async () => {
    subirMock.mockResolvedValue({ ref: "facturacion/proveedor/afiliado/pdf/abc_factura.pdf", nombre_archivo: "factura.pdf" });
    const { container } = render(<FacturaAfiliadoForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    const archivo = new File(["contenido"], "factura.pdf", { type: "application/pdf" });
    const inputArchivo = container.querySelector('input[type="file"]') as HTMLInputElement;

    fireEvent.change(inputArchivo, { target: { files: [archivo] } });

    await waitFor(() => expect(subirMock).toHaveBeenCalledWith("factura_afiliado_pdf", archivo));
    // ADR-207: el nombre se trunca a 5 letras + extensión (ya no se muestra el ref
    // completo) — el ref completo sigue en el `title` del tooltip.
    const texto = await screen.findByText("factu...pdf");
    expect(texto).toHaveAttribute("title", "facturacion/proveedor/afiliado/pdf/abc_factura.pdf");
  });

  it("fix: cargar el XML precarga Subtotal/IVA (ya eran editables, siguen siéndolo)", async () => {
    leerCfdiMock.mockResolvedValue({
      ok: true,
      motivo: null,
      subtotal: "957.00",
      iva: "150.00",
      total: "1107.00",
      rfc_emisor: "PBA260101XX1",
      folio: "0071",
    });
    const { container } = render(<FacturaAfiliadoForm onSubmit={vi.fn()} onCancel={vi.fn()} />);

    const xml = new File(["<cfdi/>"], "factura.xml", { type: "application/xml" });
    const inputs = container.querySelectorAll('input[type="file"]');
    const inputXml = Array.from(inputs).find((i) => i.getAttribute("accept") === ".xml")!;
    fireEvent.change(inputXml, { target: { files: [xml] } });

    expect(await screen.findByDisplayValue("957.00")).toBeInTheDocument();
    expect(screen.getByDisplayValue("150.00")).toBeInTheDocument();

    fireEvent.change(screen.getByDisplayValue("150.00"), { target: { value: "153.12" } });
    expect(screen.getByDisplayValue("153.12")).toBeInTheDocument();
  });
});
