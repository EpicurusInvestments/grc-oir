/** "Asignación a órdenes" de FacturaAgencia (alta Y edición) — ADR nuevo (petición del
 * usuario, con captura, 2026-11-06) que SUSTITUYE el criterio de ADR-079: el combo
 * "Orden relacionada" de selección simple se vuelve "Buscar y agregar" multi-selección,
 * mismo patrón que `FacturaAfiliadoForm`. Cada orden aporta su propia comisión (su % ya
 * pactado, o si no el default del catálogo de la agencia) — Subtotal/IVA/Total son
 * ahora CALCULADOS (suma de esas comisiones + IVA), ya no se capturan a mano.
 */

import { StrictMode } from "react";

import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { FacturaAgenciaForm } from "../facturaAgencia/components/FacturaAgenciaForm";
import type { OrdenClienteFacturableAgencia } from "../types";

const ordenesFacturablesMock = vi.fn();
const subirMock = vi.fn();
const leerCfdiMock = vi.fn();

vi.mock("../hooks", () => ({
  useAgencias: () => ({
    data: [
      { id: "ag-1", etiqueta: "OMD México" },
      { id: "ag-2", etiqueta: "Mindshare" },
    ],
  }),
  useOrdenesFacturablesAgencia: (agenciaId: string | null, excluirDeFacturaId?: string) => ({
    data: agenciaId ? ordenesFacturablesMock(agenciaId, excluirDeFacturaId) : [],
    isLoading: false,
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

// % propio de la orden NULO: usa el default de la agencia (15%). Comisión = 1,183,200.00 * 15% = 177,480.00
const OC_A: OrdenClienteFacturableAgencia = {
  orden_id: "oc-a",
  folio_orden: "OC-2025-0041",
  numero_orden_cliente: "PO-BIMBO-0419",
  anunciante: "Grupo Bimbo",
  producto: "Pan Bimbo Integral 680g",
  total: "1183200.00",
  porcentaje_comision_agencia_snap: null,
  porcentaje_comision_agencia_default: "15.00",
};

// % propio de la orden (10%), DISTINTO del default de la agencia (15%): debe usarse el
// de la orden. Comisión = 500,000.00 * 10% = 50,000.00
const OC_B: OrdenClienteFacturableAgencia = {
  orden_id: "oc-b",
  folio_orden: "OC-2025-0055",
  numero_orden_cliente: "PO-BIMBO-0555",
  anunciante: "Grupo Bimbo",
  producto: "Bimbo Cero Cero",
  total: "500000.00",
  porcentaje_comision_agencia_snap: "10.00",
  porcentaje_comision_agencia_default: "15.00",
};

/** Campo que sigue a una etiqueta `.fl` (mismo patrón que `FacturaAfiliadoForm.test.tsx`). */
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

// ADR-221b (combos largos → SearchableSelect): se elige por LABEL, no por id.
const ETIQUETA_AGENCIA: Record<string, string> = { "ag-1": "OMD México", "ag-2": "Mindshare" };
function elegirAgencia(container: HTMLElement, id = "ag-1") {
  const input = campoTrasEtiqueta<HTMLInputElement>(container, "Agencia");
  const texto = ETIQUETA_AGENCIA[id];
  fireEvent.change(input, { target: { value: texto } });
  fireEvent.mouseDown(screen.getByText(texto));
}

function agregarOrden(folio: string) {
  const buscador = screen.getByPlaceholderText("Buscar por folio y agregar…");
  fireEvent.change(buscador, { target: { value: folio } });
  fireEvent.mouseDown(screen.getByText((c) => c.startsWith(folio)));
}

describe("FacturaAgenciaForm — Asignación a órdenes", () => {
  it("el combo aparece deshabilitado hasta elegir una agencia", () => {
    render(<FacturaAgenciaForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByPlaceholderText("Buscar por folio y agregar…")).toBeDisabled();
  });

  it("al elegir una agencia, el combo se habilita y solo lista sus OC cerradas", () => {
    ordenesFacturablesMock.mockReturnValue([OC_A]);
    const { container } = render(<FacturaAgenciaForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAgencia(container);

    const buscador = screen.getByPlaceholderText("Buscar por folio y agregar…");
    expect(buscador).toBeEnabled();
    fireEvent.change(buscador, { target: { value: "0041" } });
    expect(screen.getByText("OC-2025-0041 — Grupo Bimbo")).toBeInTheDocument();
  });

  it("al agregar una orden sin % propio, usa el default de la agencia y calcula su comisión", () => {
    ordenesFacturablesMock.mockReturnValue([OC_A]);
    const { container } = render(<FacturaAgenciaForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAgencia(container);
    agregarOrden("OC-2025-0041");

    expect(screen.getByText(/15.00 %/)).toBeInTheDocument();
    // Fix (petición del usuario, confirmado con el negocio): la comisión YA incluye IVA
    // (se calcula sobre el Total de la orden, no su Subtotal) — se desglosa al revés:
    // Subtotal = 177480.00 ÷ 1.16 = 153000.00, IVA = 24480.00, Total = 177480.00 tal cual.
    // "$177,480.00" aparece en el renglón (comisión cruda), el "Total CALCULADO" de
    // arriba (Subtotal+IVA reconstruye la comisión exacta) y la tarjeta "Total".
    expect(screen.getAllByText("$177,480.00").length).toBe(3);
    expect(screen.getByDisplayValue("153000.00")).toBeInTheDocument();
    // ...y ya no se ofrece de nuevo en el buscador.
    fireEvent.change(screen.getByPlaceholderText("Buscar por folio y agregar…"), { target: { value: "0041" } });
    expect(screen.queryByText("OC-2025-0041 — Grupo Bimbo")).toBeNull();
  });

  it("al agregar una orden CON % propio, usa el de la orden, no el default de la agencia", () => {
    ordenesFacturablesMock.mockReturnValue([OC_B]);
    const { container } = render(<FacturaAgenciaForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAgencia(container);
    agregarOrden("OC-2025-0055");

    expect(screen.getByText(/10.00 %/)).toBeInTheDocument();
    expect(screen.getAllByText("$50,000.00").length).toBe(3); // renglón + tarjeta Total
    // Subtotal = 50000.00 ÷ 1.16 = 43103.45 (la comisión ya incluye IVA).
    expect(screen.getByDisplayValue("43103.45")).toBeInTheDocument();
  });

  it("Subtotal/IVA/Total acumulan la comisión de cada orden elegida, con su propio %", () => {
    ordenesFacturablesMock.mockReturnValue([OC_A, OC_B]);
    const { container } = render(<FacturaAgenciaForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAgencia(container);
    agregarOrden("OC-2025-0041");
    agregarOrden("OC-2025-0055");

    // Comisión total = 177,480.00 + 50,000.00 = 227,480.00 — YA incluye IVA (se calculó
    // sobre el Total de cada orden, no su Subtotal), así que se desglosa al revés:
    // Subtotal = 227480.00 ÷ 1.16 = 196103.45 — precargado en el input editable (fix).
    expect(screen.getByDisplayValue("196103.45")).toBeInTheDocument();
    // IVA = 227480.00 - 196103.45 = 31376.55
    expect(screen.getByDisplayValue("31376.55")).toBeInTheDocument();
    // Total = la comisión tal cual (227,480.00, ya con IVA) — aparece en el bloque
    // "Total" de arriba Y en la tarjeta "Total" del tablero (sin diferencia, porque
    // nada se tocó a mano todavía).
    expect(screen.getAllByText("$227,480.00").length).toBe(2);
  });

  it("quitar una orden de la lista la regresa al buscador y baja el Subtotal", () => {
    ordenesFacturablesMock.mockReturnValue([OC_A, OC_B]);
    const { container } = render(<FacturaAgenciaForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAgencia(container);
    agregarOrden("OC-2025-0041");
    agregarOrden("OC-2025-0055");
    expect(screen.getByDisplayValue("196103.45")).toBeInTheDocument();

    fireEvent.click(screen.getAllByTitle("Quitar de esta factura")[0]);

    expect(screen.queryByDisplayValue("196103.45")).toBeNull();
    expect(screen.getAllByText("$50,000.00").length).toBe(3); // renglón + tarjeta Total
    expect(screen.getByDisplayValue("43103.45")).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("Buscar por folio y agregar…"), { target: { value: "0041" } });
    expect(screen.getByText("OC-2025-0041 — Grupo Bimbo")).toBeInTheDocument();
  });

  it("cambiar de agencia limpia las órdenes ya elegidas", () => {
    ordenesFacturablesMock.mockImplementation((id: string) => (id === "ag-1" ? [OC_A] : [OC_B]));
    const { container } = render(<FacturaAgenciaForm onSubmit={vi.fn()} onCancel={vi.fn()} />);
    elegirAgencia(container, "ag-1");
    agregarOrden("OC-2025-0041");
    expect(screen.getAllByText("$177,480.00").length).toBe(3); // renglón + tarjeta Total
    expect(screen.getByDisplayValue("153000.00")).toBeInTheDocument();

    elegirAgencia(container, "ag-2");
    expect(screen.queryByText("$177,480.00")).toBeNull();
    expect(screen.queryByDisplayValue("153000.00")).toBeNull();
    expect(screen.getByText("Sin órdenes agregadas todavía.")).toBeInTheDocument();
  });

  it("al guardar con órdenes elegidas, onSubmit recibe ordenes_ids con ambas", async () => {
    ordenesFacturablesMock.mockReturnValue([OC_A, OC_B]);
    const onSubmit = vi.fn();
    const { container } = render(<FacturaAgenciaForm onSubmit={onSubmit} onCancel={vi.fn()} />);
    elegirAgencia(container);
    agregarOrden("OC-2025-0041");
    agregarOrden("OC-2025-0055");

    fireEvent.change(campoTrasEtiqueta(container, "Fecha de la factura"), { target: { value: "2026-04-10" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    const payload = onSubmit.mock.calls[0][0];
    expect(payload.agencia_id).toBe("ag-1");
    expect(payload.ordenes_ids).toEqual(["oc-a", "oc-b"]);
  });

  it("fix: en edición, la agencia se puede reasignar y la sección de asignación precarga lo ya asignado", async () => {
    ordenesFacturablesMock.mockReturnValue([]);
    render(
      <FacturaAgenciaForm
        isEdit
        defaultValues={{
          agencia_id: "ag-1",
          folio_factura_agencia: "OMD-2025-0287",
          fecha_factura_agencia: "2025-06-08",
          // Fix: en edición, Subtotal/IVA ya NO se recalculan solos — arrancan en lo
          // ya guardado (aquí, coincide con la comisión de la única OI asignada).
          monto_factura_agencia: "177480.00",
          iva_factura_agencia: "28396.80",
        }}
        ordenesIniciales={[
          {
            id: "fao-1",
            factura_agencia_id: "fa-1",
            orden_id: "oc-a",
            porcentaje_comision_snap: "15.00",
            comision_calculada: "177480.00",
            folio_orden: "OC-2025-0041",
            numero_orden_cliente: "PO-BIMBO-0419",
            anunciante: "Grupo Bimbo",
            producto: null,
            orden_total: "1183200.00",
          },
        ]}
        onSubmit={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    expect(await screen.findByDisplayValue("OMD México")).toBeEnabled();
    expect(screen.getByText("OC-2025-0041")).toBeInTheDocument();
    expect(screen.getAllByText("$177,480.00").length).toBe(2); // renglón + tarjeta Subtotal
    expect(screen.getByDisplayValue("177480.00")).toBeInTheDocument();
  });

  it("ADR-264: en edición, manda el id de la propia factura para que el combo no excluya sus propias órdenes", async () => {
    ordenesFacturablesMock.mockReturnValue([]);
    render(
      <FacturaAgenciaForm
        isEdit
        defaultValues={{
          agencia_id: "ag-1",
          folio_factura_agencia: "OMD-2025-0287",
          fecha_factura_agencia: "2025-06-08",
        }}
        facturaAgenciaIdActual="fa-1"
        onSubmit={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    await screen.findByDisplayValue("OMD México");
    expect(ordenesFacturablesMock).toHaveBeenCalledWith("ag-1", "fa-1");
  });

  it("en edición, cambiar de agencia limpia las órdenes ya asignadas (eran de la agencia anterior)", async () => {
    ordenesFacturablesMock.mockImplementation((id: string) => (id === "ag-1" ? [OC_A] : [OC_B]));
    const { container } = render(
      <FacturaAgenciaForm
        isEdit
        defaultValues={{
          agencia_id: "ag-1",
          folio_factura_agencia: "OMD-2025-0287",
          fecha_factura_agencia: "2025-06-08",
        }}
        ordenesIniciales={[
          {
            id: "fao-1",
            factura_agencia_id: "fa-1",
            orden_id: "oc-a",
            porcentaje_comision_snap: "15.00",
            comision_calculada: "177480.00",
            folio_orden: "OC-2025-0041",
            numero_orden_cliente: "PO-BIMBO-0419",
            anunciante: "Grupo Bimbo",
            producto: null,
            orden_total: "1183200.00",
          },
        ]}
        onSubmit={vi.fn()}
        onCancel={vi.fn()}
      />,
    );
    await screen.findByDisplayValue("OMD México");
    expect(screen.getByText("OC-2025-0041")).toBeInTheDocument();

    elegirAgencia(container, "ag-2");
    expect(screen.queryByText("OC-2025-0041")).toBeNull();
    expect(screen.getByText("Sin órdenes agregadas todavía.")).toBeInTheDocument();
  });

  it("fix: en edición, precarga las órdenes ya asignadas y sobreviven al doble-render de StrictMode", async () => {
    ordenesFacturablesMock.mockReturnValue([]);
    const onSubmit = vi.fn();
    render(
      <StrictMode>
        <FacturaAgenciaForm
          isEdit
          defaultValues={{
            agencia_id: "ag-1",
            folio_factura_agencia: "OMD-2025-0287",
            fecha_factura_agencia: "2025-06-08",
            monto_factura_agencia: "177480.00",
            iva_factura_agencia: "28396.80",
          }}
          ordenesIniciales={[
            {
              id: "fao-1",
              factura_agencia_id: "fa-1",
              orden_id: "oc-a",
              porcentaje_comision_snap: "15.00",
              comision_calculada: "177480.00",
              folio_orden: "OC-2025-0041",
              numero_orden_cliente: "PO-BIMBO-0419",
              anunciante: "Grupo Bimbo",
              producto: null,
              orden_total: "1183200.00",
            },
          ]}
          onSubmit={onSubmit}
          onCancel={vi.fn()}
        />
      </StrictMode>,
    );
    await screen.findByDisplayValue("OMD México");
    expect(screen.getAllByText("$177,480.00").length).toBe(2); // renglón + tarjeta Total
    expect(screen.getByDisplayValue("177480.00")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Guardar cambios" }));
    // Subtotal/IVA ya guardados (177480.00/28396.80) se capturaron con el criterio
    // VIEJO (comisión = Subtotal, +16% encima) — con el criterio nuevo (la comisión YA
    // incluye IVA) ya no cuadran contra el Total asignado (177480.00 tal cual) — aparece
    // el diálogo de confirmación antes de guardar.
    fireEvent.click(await screen.findByRole("button", { name: "Guardar de todos modos" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].agencia_id).toBe("ag-1");
    expect(onSubmit.mock.calls[0][0].ordenes_ids).toEqual(["oc-a"]);
  });

  it("fix: cargar el XML precarga Subtotal/IVA y siguen siendo editables después", async () => {
    leerCfdiMock.mockResolvedValue({
      ok: true,
      motivo: null,
      subtotal: "957.00",
      iva: "150.00",
      total: "1107.00",
      rfc_emisor: "PBA260101XX1",
      folio: "0071",
    });
    const onSubmit = vi.fn();
    const { container } = render(<FacturaAgenciaForm onSubmit={onSubmit} onCancel={vi.fn()} />);
    elegirAgencia(container);

    const xml = new File(["<cfdi/>"], "factura.xml", { type: "application/xml" });
    const inputs = container.querySelectorAll('input[type="file"]');
    const inputXml = Array.from(inputs).find((i) => i.getAttribute("accept") === ".xml")!;
    fireEvent.change(inputXml, { target: { files: [xml] } });

    expect(await screen.findByDisplayValue("957.00")).toBeInTheDocument();
    expect(screen.getByDisplayValue("150.00")).toBeInTheDocument();

    // Sigue editable: el usuario corrige el IVA precargado.
    fireEvent.change(screen.getByDisplayValue("150.00"), { target: { value: "153.12" } });
    expect(screen.getByDisplayValue("153.12")).toBeInTheDocument();

    fireEvent.change(campoTrasEtiqueta(container, "Fecha de la factura"), { target: { value: "2026-04-10" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    // Sin ninguna orden asignada, el Subtotal/IVA capturados del XML no cuadran contra
    // el Asignado (0) — aparece el diálogo de confirmación antes de guardar.
    fireEvent.click(await screen.findByRole("button", { name: "Guardar de todos modos" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].monto_factura_agencia).toBe("957.00");
    expect(onSubmit.mock.calls[0][0].iva_factura_agencia).toBe("153.12");
  });

  it("subir el PDF llama a adjuntosFacturacionApi.subir con el tipo correcto y lo incluye al guardar", async () => {
    subirMock.mockResolvedValue({
      ref: "facturacion/proveedor/agencia/pdf/abc_factura.pdf",
      nombre_archivo: "factura.pdf",
    });
    ordenesFacturablesMock.mockReturnValue([OC_A]);
    const onSubmit = vi.fn();
    const { container } = render(<FacturaAgenciaForm onSubmit={onSubmit} onCancel={vi.fn()} />);
    elegirAgencia(container);
    agregarOrden("OC-2025-0041");

    const archivo = new File(["contenido"], "factura.pdf", { type: "application/pdf" });
    const inputArchivo = container.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(inputArchivo, { target: { files: [archivo] } });

    await waitFor(() => expect(subirMock).toHaveBeenCalledWith("factura_agencia_pdf", archivo));
    const texto = await screen.findByText("factu...pdf");
    expect(texto).toHaveAttribute("title", "facturacion/proveedor/agencia/pdf/abc_factura.pdf");

    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].archivo_pdf_path).toBe(
      "facturacion/proveedor/agencia/pdf/abc_factura.pdf",
    );
  });
});
