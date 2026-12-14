/** Pruebas de la pantalla de Facturas al cliente (F2).
 *
 * Lo que se cubre es lo que la UI DECIDE, no lo que el backend ya valida: qué acciones se
 * ofrecen en cada estado de la máquina. Ofrecer un botón que el servidor va a rechazar con
 * 409 es un error de la pantalla, y esto lo detecta.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FacturasClientePage } from "../facturaCliente/pages/FacturasClientePage";
import type { FacturaCliente, OrdenDeFactura } from "../types";

const listMock = vi.fn();
const porFacturarMock = vi.fn();

vi.mock("../api", () => ({
  facturaClienteApi: {
    list: (params: unknown) => listMock(params),
    create: vi.fn(),
    actualizar: vi.fn(),
    enviarATimbrado: vi.fn(),
    timbrarViaEgrid: vi.fn(),
    timbrar: vi.fn(),
    entregar: vi.fn(),
    cancelar: vi.fn(),
    descargarArchivoPlano: vi.fn(),
  },
  adjuntosFacturacionApi: { subir: vi.fn(), ver: vi.fn(), verEnVisor: vi.fn() },
  nombreDeAdjuntoFacturacionRef: (ref: string) => ref,
  ordenesPorFacturar: (params: unknown) => porFacturarMock(params),
  ordenesFacturables: vi.fn().mockResolvedValue([]),
  cuentasContables: vi.fn().mockResolvedValue([]),
  metodosDePago: vi.fn().mockResolvedValue([]),
  formasDePago: vi.fn().mockResolvedValue([]),
  afiliadosActivos: vi.fn().mockResolvedValue([]),
  agenciasActivas: vi.fn().mockResolvedValue([]),
  facturaAfiliadoApi: {},
  facturaAgenciaApi: {},
  costoApi: {},
}));

const base: FacturaCliente = {
  factura_id: "f-1",
  numero_factura: "A-1041",
  numero_pedido: null,
  referencia_adicional: null,
  orden_id: "oc-1",
  ordenes: [],
  empresa_facturadora_id: "e-1",
  anunciante_id: "an-1",
  agencia_id: null,
  razon_social_facturacion: "Agencia Uno SA de CV",
  rfc_facturacion: "AGU900101AB1",
  direccion_facturacion: null,
  uso_cfdi: null,
  descripcion_factura: "Servicios de transmisión",
  observaciones_factura: null,
  fecha_inicio_transmision: "2026-02-01",
  fecha_fin_transmision: "2026-02-28",
  fecha_factura: "2026-03-01",
  fecha_entrega_factura: null,
  subtotal_factura: "10000.00",
  iva_factura: "1600.00",
  total_factura: "11600.00",
  cuenta_contable_id: "cc-1",
  metodo_pago_clave: "PUE",
  forma_pago_clave: "03",
  clave_prod_serv: null,
  clave_unidad: null,
  moneda_sat: null,
  tipo_comprobante: null,
  motivo_nota_credito: null,
  tipo_relacion_sat: null,
  info_cuenta_pago: null,
  layout_factura: null,
  timbrado_via_egrid: true,
  estado_facturacion: "preparada",
  folio_fiscal_sat: null,
  fecha_timbrado: null,
  serie_timbrado: null,
  xml_path: null,
  pdf_path: null,
  facturado_en_sistema_externo: false,
  created_by: "u-1",
  created_at: "2026-03-01T10:00:00",
  updated_at: null,
  empresa_facturadora: "OIR Comercial",
  folio_orden: "OC-2026-0041",
  facturas_relacionadas_ids: [],
  ultimo_error_timbrado: null,
  ultimo_error_cancelacion: null,
};

function renderCon(factura: FacturaCliente, onIrAListasParaFacturar: () => void = vi.fn()) {
  listMock.mockResolvedValue({ items: [factura], total: 1, page: 1, size: 20, pages: 1 });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={qc}>
        <FacturasClientePage onIrAListasParaFacturar={onIrAListasParaFacturar} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

/** Abre el panel de detalle: render + clic en el renglón. Las pruebas de la sección
 *  «Órdenes relacionadas» lo hacen todas, así que se factoriza. */
async function abrirDetalle(factura: FacturaCliente) {
  renderCon(factura);
  (await screen.findByText(factura.numero_factura)).click();
  // ADR-278: "Órdenes relacionadas" ahora también es el encabezado de una columna de
  // la tabla (además del título de esta sección del detalle) — ya no es un texto único
  // en la página, así que no se puede usar `findByText` a secas.
  await screen.findAllByText("Órdenes relacionadas");
}

describe("FacturasClientePage", () => {
  beforeEach(() => {
    listMock.mockReset();
    porFacturarMock.mockReset();
    porFacturarMock.mockResolvedValue({ items: [], total: 1, page: 1, size: 1, pages: 1 });
  });

  it("lista las facturas con su total en pesos y su estado legible", async () => {
    renderCon(base);
    expect(await screen.findByText("A-1041")).toBeInTheDocument();
    expect(screen.getAllByText("Preparada").length).toBeGreaterThan(0);
    // El monto llega como string decimal y se muestra como moneda MXN.
    expect(screen.getByText(/\$11,600\.00/)).toBeInTheDocument();
  });

  // ADR-278 (petición del usuario, con captura): columna "Órdenes relacionadas" en la
  // TABLA (lista los folios separados por comas), distinta de la sección del mismo
  // nombre en el panel de detalle.
  it("la tabla lista los folios de las órdenes relacionadas, separados por comas y sin ceros a la izquierda", async () => {
    const ordenUna: OrdenDeFactura = {
      orden_id: "oc-1",
      folio_orden: "OC-2025-0051",
      numero_orden_cliente: "LALA-YOG-11",
      fecha_inicio_campania: "2025-06-01",
      fecha_fin_campania: "2025-06-30",
      subtotal: "10000.00",
    };
    const ordenDos: OrdenDeFactura = {
      orden_id: "oc-2",
      folio_orden: "OC-2025-0052",
      numero_orden_cliente: "LALA-YOG-12",
      fecha_inicio_campania: "2025-07-01",
      fecha_fin_campania: "2025-07-31",
      subtotal: "5000.00",
    };
    renderCon({ ...base, ordenes: [ordenUna, ordenDos] });
    expect(await screen.findByText("OC-2025-51, OC-2025-52")).toBeInTheDocument();
  });

  it("sin órdenes relacionadas, la columna muestra un guion", async () => {
    renderCon({ ...base, ordenes: [] });
    expect(await screen.findByText("A-1041")).toBeInTheDocument();
    const fila = (await screen.findByText("A-1041")).closest("tr") as HTMLElement;
    expect(fila.textContent).toContain("—");
  });

  it("fix: muestra el folio de la orden del cliente en el header del detalle", async () => {
    renderCon(base);
    (await screen.findByText("A-1041")).click();
    expect(await screen.findByText("OC-2026-0041")).toBeInTheDocument();
  });

  it("sin folio de orden (dato huérfano), no revienta y simplemente no muestra el badge", async () => {
    renderCon({ ...base, folio_orden: null });
    (await screen.findByText("A-1041")).click();
    await waitFor(() => expect(screen.getByText("Agencia Uno SA de CV")).toBeInTheDocument());
    expect(screen.queryByText("OC-2026-0041")).not.toBeInTheDocument();
  });

  it('el detalle muestra las "Facturas relacionadas" elegidas al crear la factura (ADR-062)', async () => {
    const relacionada: FacturaCliente = {
      ...base,
      factura_id: "f-2",
      numero_factura: "A-1020",
      estado_facturacion: "timbrada",
    };
    const conRelacionada = { ...base, facturas_relacionadas_ids: ["f-2"] };
    listMock.mockImplementation((params: { anunciante_id?: string } = {}) =>
      Promise.resolve(
        params.anunciante_id
          ? { items: [relacionada], total: 1, page: 1, size: 100, pages: 1 }
          : { items: [conRelacionada], total: 1, page: 1, size: 20, pages: 1 },
      ),
    );
    render(
      <MemoryRouter>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <FacturasClientePage onIrAListasParaFacturar={vi.fn()} />
        </QueryClientProvider>
      </MemoryRouter>,
    );

    (await screen.findByText("A-1041")).click();
    expect(await screen.findByText("Facturas relacionadas")).toBeInTheDocument();
    expect(await screen.findByText("A-1020 · Timbrada")).toBeInTheDocument();

    // Es clicable: lleva al detalle de la factura relacionada.
    screen.getByText("A-1020 · Timbrada").click();
    await waitFor(() => expect(screen.getAllByText("A-1020").length).toBeGreaterThan(0));
  });

  it('sin facturas relacionadas no muestra la sección "Facturas relacionadas"', async () => {
    renderCon(base);
    (await screen.findByText("A-1041")).click();
    await waitFor(() => expect(screen.getByText("Agencia Uno SA de CV")).toBeInTheDocument());
    expect(screen.queryByText("Facturas relacionadas")).not.toBeInTheDocument();
  });

  it("en 'preparada' ofrece Timbrar (vía EGRID), pero NO registrar timbrado", async () => {
    renderCon(base);
    (await screen.findByText("A-1041")).click();
    await waitFor(() => expect(screen.getByText("Timbrar")).toBeInTheDocument());
    expect(screen.queryByText("Registrar respuesta del timbrado →")).not.toBeInTheDocument();
    expect(screen.queryByText("Marcar entregada")).not.toBeInTheDocument();
  });

  // Check "Timbrar vía EGRID" (petición del usuario, 2026-12-13): reintroduce el
  // flujo manual al lado del automático.
  it("en 'preparada' con el check de EGRID apagado ofrece el flujo manual, no 'Timbrar'", async () => {
    renderCon({ ...base, timbrado_via_egrid: false });
    (await screen.findByText("A-1041")).click();
    expect(await screen.findByText("Marcar enviada a timbrado →")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /Archivo plano/ })).toBeInTheDocument();
    expect(screen.queryByText("Timbrar")).not.toBeInTheDocument();
  });

  it("el check 'Timbrar vía EGRID' manda el nuevo valor a actualizar()", async () => {
    const { facturaClienteApi } = await import("../api");
    vi.mocked(facturaClienteApi.actualizar).mockResolvedValue({
      ...base,
      timbrado_via_egrid: false,
    });
    renderCon(base);
    (await screen.findByText("A-1041")).click();
    const check = await screen.findByLabelText(/Timbrar vía EGRID/);
    fireEvent.click(check);

    await waitFor(() =>
      expect(facturaClienteApi.actualizar).toHaveBeenCalledWith("f-1", {
        timbrado_via_egrid: false,
      }),
    );
    // Al confirmar, cambia a los botones del flujo manual.
    expect(await screen.findByText("Marcar enviada a timbrado →")).toBeInTheDocument();
  });

  it("en 'enviada_a_timbrado' ofrece registrar el timbrado", async () => {
    renderCon({ ...base, estado_facturacion: "enviada_a_timbrado" });
    (await screen.findByText("A-1041")).click();
    await waitFor(() => expect(screen.getByText("Registrar respuesta del timbrado →")).toBeInTheDocument());
    expect(screen.queryByText("Marcar enviada a timbrado →")).not.toBeInTheDocument();
  });

  it("fix: registra el timbrado con folio y fecha desde el formulario de pantalla completa (antes un modal roto)", async () => {
    const { facturaClienteApi } = await import("../api");
    vi.mocked(facturaClienteApi.timbrar).mockResolvedValue({
      ...base,
      estado_facturacion: "timbrada",
      folio_fiscal_sat: "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
      fecha_timbrado: "2026-03-05",
    });
    const { container } = renderCon({ ...base, estado_facturacion: "enviada_a_timbrado" });
    (await screen.findByText("A-1041")).click();
    (await screen.findByText("Registrar respuesta del timbrado →")).click();

    expect(await screen.findByText("Registrar timbrado")).toBeInTheDocument();
    const folioInput = container.querySelector(
      'input[placeholder="A1B2C3D4-E5F6-7890-ABCD-EF1234567890"]',
    ) as HTMLInputElement;
    fireEvent.change(folioInput, { target: { value: "A1B2C3D4-E5F6-7890-ABCD-EF1234567890" } });
    screen.getByText("Registrar timbrado").click();

    await waitFor(() =>
      expect(facturaClienteApi.timbrar).toHaveBeenCalledWith(
        "f-1",
        expect.objectContaining({ folio_fiscal_sat: "A1B2C3D4-E5F6-7890-ABCD-EF1234567890" }),
      ),
    );
    // Al confirmar, vuelve a la vista normal de la factura (ya no muestra el formulario).
    expect(await screen.findByText("Marcar entregada →")).toBeInTheDocument();
  });

  // ADR-248 (petición del usuario, "NEW FEATURE"): checkbox "Facturado en sistema
  // externo" — solo identifica la factura, no cambia nada más del flujo.
  it("ADR-248: marcar 'Facturado en sistema externo' lo manda en el payload al registrar el timbrado", async () => {
    const { facturaClienteApi } = await import("../api");
    vi.mocked(facturaClienteApi.timbrar).mockResolvedValue({
      ...base,
      estado_facturacion: "timbrada",
      folio_fiscal_sat: "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
      facturado_en_sistema_externo: true,
    });
    const { container } = renderCon({ ...base, estado_facturacion: "enviada_a_timbrado" });
    (await screen.findByText("A-1041")).click();
    (await screen.findByText("Registrar respuesta del timbrado →")).click();

    expect(await screen.findByText("Registrar timbrado")).toBeInTheDocument();
    const folioInput = container.querySelector(
      'input[placeholder="A1B2C3D4-E5F6-7890-ABCD-EF1234567890"]',
    ) as HTMLInputElement;
    fireEvent.change(folioInput, { target: { value: "A1B2C3D4-E5F6-7890-ABCD-EF1234567890" } });
    fireEvent.click(screen.getByLabelText(/Facturado en sistema externo/));
    screen.getByText("Registrar timbrado").click();

    await waitFor(() =>
      expect(facturaClienteApi.timbrar).toHaveBeenCalledWith(
        "f-1",
        expect.objectContaining({ facturado_en_sistema_externo: true }),
      ),
    );
  });

  it("ADR-248: sin marcar el checkbox, se manda 'facturado_en_sistema_externo: false'", async () => {
    const { facturaClienteApi } = await import("../api");
    vi.mocked(facturaClienteApi.timbrar).mockResolvedValue({ ...base, estado_facturacion: "timbrada" });
    renderCon({ ...base, estado_facturacion: "enviada_a_timbrado" });
    (await screen.findByText("A-1041")).click();
    (await screen.findByText("Registrar respuesta del timbrado →")).click();

    const folioInput = (await screen.findByPlaceholderText(
      "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
    )) as HTMLInputElement;
    fireEvent.change(folioInput, { target: { value: "A1B2C3D4-E5F6-7890-ABCD-EF1234567890" } });
    screen.getByText("Registrar timbrado").click();

    await waitFor(() =>
      expect(facturaClienteApi.timbrar).toHaveBeenCalledWith(
        "f-1",
        expect.objectContaining({ facturado_en_sistema_externo: false }),
      ),
    );
  });

  it("ADR-248: una factura con facturado_en_sistema_externo muestra el badge en el detalle", async () => {
    renderCon({ ...base, facturado_en_sistema_externo: true });
    (await screen.findByText("A-1041")).click();
    expect(await screen.findByText("Facturado en sistema externo")).toBeInTheDocument();
  });

  it("ADR-248: sin el flag, el detalle no muestra el badge", async () => {
    renderCon({ ...base, facturado_en_sistema_externo: false });
    (await screen.findByText("A-1041")).click();
    await screen.findByText("Órdenes relacionadas");
    expect(screen.queryByText("Facturado en sistema externo")).toBeNull();
  });

  it("fix: sin capturar el folio, no permite registrar el timbrado", async () => {
    renderCon({ ...base, estado_facturacion: "enviada_a_timbrado" });
    (await screen.findByText("A-1041")).click();
    (await screen.findByText("Registrar respuesta del timbrado →")).click();

    (await screen.findByText("Registrar timbrado")).click();
    expect(await screen.findByText(/El folio fiscal.*es obligatorio/)).toBeInTheDocument();
  });

  // Petición del usuario: ayudar a teclear el folio insertando los guiones solo, y
  // dejar pegar uno completo (con o sin guiones, copiado de la factura externa) sin que
  // los guiones den problema — en ambos casos debe llegar en el formato canónico.
  it("folio: al teclear sin guiones, los inserta solo; al pegar con guiones, los respeta", async () => {
    const { facturaClienteApi } = await import("../api");
    vi.mocked(facturaClienteApi.timbrar).mockResolvedValue({
      ...base,
      estado_facturacion: "timbrada",
      folio_fiscal_sat: "7C3A1D9E-52F4-4B87-9A6C-1E0D8F3B4C72",
    });
    renderCon({ ...base, estado_facturacion: "enviada_a_timbrado" });
    (await screen.findByText("A-1041")).click();
    (await screen.findByText("Registrar respuesta del timbrado →")).click();

    const folioInput = (await screen.findByPlaceholderText(
      "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
    )) as HTMLInputElement;

    // Tecleado sin guiones (como lo escribiría un usuario carácter por carácter).
    fireEvent.change(folioInput, { target: { value: "7C3A1D9E52F44B879A6C1E0D8F3B4C72" } });
    expect(folioInput.value).toBe("7C3A1D9E-52F4-4B87-9A6C-1E0D8F3B4C72");

    // Pegado ya con guiones (copiado de la factura externa) — se respeta tal cual.
    fireEvent.change(folioInput, { target: { value: "7C3A1D9E-52F4-4B87-9A6C-1E0D8F3B4C72" } });
    expect(folioInput.value).toBe("7C3A1D9E-52F4-4B87-9A6C-1E0D8F3B4C72");

    screen.getByText("Registrar timbrado").click();
    await waitFor(() =>
      expect(facturaClienteApi.timbrar).toHaveBeenCalledWith(
        "f-1",
        expect.objectContaining({ folio_fiscal_sat: "7C3A1D9E-52F4-4B87-9A6C-1E0D8F3B4C72" }),
      ),
    );
  });

  // ADR-269 (petición del usuario): "validar el folio fiscal, que requiera el formato y
  // no permita calcular cualquier cosa" — antes solo exigía "no vacío".
  it("fix: un folio fiscal que no tiene forma de UUID no permite registrar el timbrado", async () => {
    const { facturaClienteApi } = await import("../api");
    const llamadasPrevias = vi.mocked(facturaClienteApi.timbrar).mock.calls.length;
    renderCon({ ...base, estado_facturacion: "enviada_a_timbrado" });
    (await screen.findByText("A-1041")).click();
    (await screen.findByText("Registrar respuesta del timbrado →")).click();

    const folioInput = (await screen.findByPlaceholderText(
      "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
    )) as HTMLInputElement;
    fireEvent.change(folioInput, { target: { value: "NO-ES-UN-UUID" } });
    screen.getByText("Registrar timbrado").click();

    expect(await screen.findByText(/El folio fiscal debe ser un UUID válido/)).toBeInTheDocument();
    expect(vi.mocked(facturaClienteApi.timbrar).mock.calls.length).toBe(llamadasPrevias);
  });

  // Bug corregido (petición del usuario, con captura): antes el aviso de formato solo
  // salía al dar clic en "Registrar timbrado" — si alguien tecleaba el folio mal y
  // todavía no intentaba guardar, no había ninguna señal.
  it("fix: avisa el formato inválido en cuanto se sale del campo, sin esperar a dar clic en 'Registrar timbrado'", async () => {
    renderCon({ ...base, estado_facturacion: "enviada_a_timbrado" });
    (await screen.findByText("A-1041")).click();
    (await screen.findByText("Registrar respuesta del timbrado →")).click();

    const folioInput = (await screen.findByPlaceholderText(
      "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
    )) as HTMLInputElement;
    fireEvent.change(folioInput, { target: { value: "ERERERERE-ERFDDDFDFDF-DFDFFVCXV5454" } });
    fireEvent.blur(folioInput);

    expect(await screen.findByText(/El folio fiscal debe ser un UUID válido/)).toBeInTheDocument();
  });

  // ── ADR-206 (petición del usuario): PDF se puede VER y descargar; XML solo descargar ──
  it("timbrada CON pdf_path Y xml_path ofrece 'Ver factura', 'Descargar PDF' y 'Descargar XML'", async () => {
    renderCon({
      ...base,
      estado_facturacion: "timbrada",
      folio_fiscal_sat: "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
      pdf_path: "facturacion/clientes/pdf/abc_factura.pdf",
      xml_path: "facturacion/clientes/xml/abc_factura.xml",
    });
    (await screen.findByText("A-1041")).click();

    const { adjuntosFacturacionApi } = await import("../api");
    (await screen.findByText("Ver factura")).click();
    await waitFor(() =>
      expect(adjuntosFacturacionApi.verEnVisor).toHaveBeenCalledWith(
        "facturacion/clientes/pdf/abc_factura.pdf",
      ),
    );

    screen.getByText("Descargar PDF").click();
    await waitFor(() =>
      expect(adjuntosFacturacionApi.ver).toHaveBeenCalledWith(
        "facturacion/clientes/pdf/abc_factura.pdf",
      ),
    );

    screen.getByText("Descargar XML").click();
    await waitFor(() =>
      expect(adjuntosFacturacionApi.ver).toHaveBeenCalledWith(
        "facturacion/clientes/xml/abc_factura.xml",
      ),
    );

    // El XML no tiene un visor con sentido (ADR-203): solo se puede descargar.
    expect(screen.queryByText("Ver XML")).not.toBeInTheDocument();
  });

  it("timbrada SIN pdf_path ni xml_path no ofrece ningún botón de ver/descargar", async () => {
    renderCon({
      ...base,
      estado_facturacion: "timbrada",
      folio_fiscal_sat: "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
      pdf_path: null,
      xml_path: null,
    });
    (await screen.findByText("A-1041")).click();
    await waitFor(() => expect(screen.getByText("Datos del timbrado")).toBeInTheDocument());
    expect(screen.queryByText("Ver factura")).not.toBeInTheDocument();
    expect(screen.queryByText("Descargar PDF")).not.toBeInTheDocument();
    expect(screen.queryByText("Descargar XML")).not.toBeInTheDocument();
  });

  it("timbrada CON xml_path pero SIN pdf_path solo ofrece 'Descargar XML'", async () => {
    renderCon({
      ...base,
      estado_facturacion: "timbrada",
      folio_fiscal_sat: "A1B2C3D4-E5F6-7890-ABCD-EF1234567890",
      pdf_path: null,
      xml_path: "facturacion/clientes/xml/abc_factura.xml",
    });
    (await screen.findByText("A-1041")).click();
    expect(await screen.findByText("Descargar XML")).toBeInTheDocument();
    expect(screen.queryByText("Ver factura")).not.toBeInTheDocument();
    expect(screen.queryByText("Descargar PDF")).not.toBeInTheDocument();
  });

  it("una factura cancelada no ofrece ninguna transición ni la descarga del archivo plano", async () => {
    renderCon({ ...base, estado_facturacion: "cancelada" });
    (await screen.findByText("A-1041")).click();
    await waitFor(() => expect(screen.getByText("Factura cancelada")).toBeInTheDocument());
    // El PAC ya no debe recibir nada de una factura cancelada — mostrar el botón solo
    // llevaba a un 409 confuso ("Request failed with status code 409").
    for (const accion of [
      "Archivo plano",
      "Marcar enviada a timbrado →",
      "Registrar respuesta del timbrado →",
      "Marcar entregada →",
      "Cancelar",
    ]) {
      expect(screen.queryByText(new RegExp(accion))).not.toBeInTheDocument();
    }
  });

  it("al exportar avisa si el archivo salió incompleto para el PAC", async () => {
    const { facturaClienteApi } = await import("../api");
    vi.mocked(facturaClienteApi.descargarArchivoPlano).mockResolvedValue([
      "Detalle.ClaveProdServ",
      "AGREGADOS.UsoCFDI",
    ]);
    // "Archivo plano" ya no se ofrece en "preparada" (el botón "Timbrar" la reemplaza,
    // ADR nuevo 2026-12-05) — se conserva en estados posteriores como respaldo/consulta.
    renderCon({ ...base, estado_facturacion: "timbrada" });
    (await screen.findByText("A-1041")).click();
    (await screen.findByText(/Archivo plano/)).click();

    // El aviso es explícito: un archivo incompleto que se envíe al PAC será rechazado.
    expect(await screen.findByText(/INCOMPLETO/)).toBeInTheDocument();
    expect(screen.getByText(/Detalle.ClaveProdServ/)).toBeInTheDocument();
  });

  it("fix: el botón del header navega a «Listas para facturar» en vez de abrir un formulario aquí", async () => {
    const onIr = vi.fn();
    renderCon(base, onIr);
    const boton = await screen.findByText("+ Generar factura desde orden cerrada");
    await waitFor(() => expect(boton).not.toBeDisabled());
    boton.click();
    expect(onIr).toHaveBeenCalledTimes(1);
    // Ya no existe un formulario de alta embebido en esta pantalla.
    expect(screen.queryByLabelText(/Orden/)).not.toBeInTheDocument();
  });

  it("fix: el botón del header se inhabilita cuando ya no hay órdenes por facturar", async () => {
    porFacturarMock.mockResolvedValue({ items: [], total: 0, page: 1, size: 1, pages: 1 });
    renderCon(base);
    await waitFor(() =>
      expect(screen.getByText("+ Generar factura desde orden cerrada")).toBeDisabled(),
    );
  });

  it("si el archivo está completo lo dice, sin alarmar", async () => {
    const { facturaClienteApi } = await import("../api");
    vi.mocked(facturaClienteApi.descargarArchivoPlano).mockResolvedValue([]);
    renderCon({ ...base, estado_facturacion: "timbrada" });
    (await screen.findByText("A-1041")).click();
    (await screen.findByText(/Archivo plano/)).click();

    expect(await screen.findByText(/Archivo generado y completo/)).toBeInTheDocument();
  });

  it(
    "fix: el aviso de 'archivo completo' se autocierra solo, como un toast",
    async () => {
      const { facturaClienteApi } = await import("../api");
      vi.mocked(facturaClienteApi.descargarArchivoPlano).mockResolvedValue([]);
      renderCon({ ...base, estado_facturacion: "timbrada" });
      (await screen.findByText("A-1041")).click();
      (await screen.findByText(/Archivo plano/)).click();
      expect(await screen.findByText(/Archivo generado y completo/)).toBeInTheDocument();

      // Tiempo real (no fake timers): RTL sondea con sus propios timers y no conviene
      // mezclarlos. El aviso se autocierra a los 4s; se da margen hasta 6s de sondeo.
      await waitFor(
        () => expect(screen.queryByText(/Archivo generado y completo/)).not.toBeInTheDocument(),
        { timeout: 6000 },
      );
    },
    8000,
  );

  // ── Sección "Órdenes relacionadas" (ADR-064) ────────────────────────────────
  const ordenUna: OrdenDeFactura = {
    orden_id: "oc-1",
    folio_orden: "OC-2025-0051",
    numero_orden_cliente: "LALA-YOG-11",
    fecha_inicio_campania: "2025-06-01",
    fecha_fin_campania: "2025-06-30",
    subtotal: "10000.00",
  };
  const ordenDos: OrdenDeFactura = {
    orden_id: "oc-2",
    folio_orden: "OC-2025-0052",
    numero_orden_cliente: "LALA-YOG-12",
    fecha_inicio_campania: "2025-07-01",
    fecha_fin_campania: "2025-07-31",
    subtotal: "5000.00",
  };

  it("muestra «Órdenes relacionadas» también con UNA sola orden", async () => {
    await abrirDetalle({ ...base, ordenes: [ordenUna] });

    expect(screen.getAllByText("Órdenes relacionadas").length).toBeGreaterThan(0);
    expect(screen.getAllByText("OC-2025-0051").length).toBeGreaterThan(0);
    expect(screen.getByText("LALA-YOG-11")).toBeInTheDocument();
    expect(screen.getByText(/01-jun-25 → 30-jun-25/)).toBeInTheDocument();
    // Con una sola orden NO se pinta el resumen de la suma: no hay nada que sumar.
    expect(screen.queryByText(/suma de subtotales/)).not.toBeInTheDocument();
  });

  it("con varias órdenes las lista todas y resume la suma", async () => {
    await abrirDetalle({
      ...base,
      ordenes: [ordenUna, ordenDos],
      subtotal_factura: "15000.00",
      iva_factura: "2400.00",
      total_factura: "17400.00",
    });

    expect(screen.getAllByText("OC-2025-0051").length).toBeGreaterThan(0);
    expect(screen.getByText("OC-2025-0052")).toBeInTheDocument();
    expect(screen.getByText(/2 órdenes · suma de subtotales/)).toBeInTheDocument();
    // Cada orden muestra SU subtotal, no el de la factura.
    expect(screen.getByText("$10,000.00")).toBeInTheDocument();
    expect(screen.getByText("$5,000.00")).toBeInTheDocument();
  });

  it("el badge del encabezado resume con «+N» cuando cubre varias órdenes", async () => {
    await abrirDetalle({ ...base, folio_orden: "OC-2025-0051", ordenes: [ordenUna, ordenDos] });
    expect(screen.getByText("OC-2025-0051 +1")).toBeInTheDocument();
  });

  it("sin órdenes asociadas lo dice, en vez de dejar la sección vacía", async () => {
    await abrirDetalle({ ...base, ordenes: [] });
    expect(screen.getAllByText("Órdenes relacionadas").length).toBeGreaterThan(0);
    expect(screen.getByText("Sin órdenes asociadas.")).toBeInTheDocument();
  });
});

// Notas de Crédito (petición del usuario, con captura): `FacturaCliente` con
// `tipo_comprobante === "E"` — sin órdenes propias, montos negativos, botón nuevo en el
// detalle condicionado a "Facturado en sistema externo".
describe("Notas de Crédito", () => {
  const notaCredito: FacturaCliente = {
    ...base,
    factura_id: "nc-1",
    numero_factura: "NC-2026-11-0071",
    tipo_comprobante: "E",
    motivo_nota_credito: "descuento",
    subtotal_factura: "-500.00",
    iva_factura: "-80.00",
    total_factura: "-580.00",
    ordenes: [],
    facturas_relacionadas_ids: ["f-1"],
  };

  it('el filtro "Notas de crédito" muestra solo las facturas con tipo_comprobante "E"', async () => {
    listMock.mockResolvedValue({
      items: [base, notaCredito],
      total: 2,
      page: 1,
      size: 20,
      pages: 1,
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <MemoryRouter>
        <QueryClientProvider client={qc}>
          <FacturasClientePage onIrAListasParaFacturar={vi.fn()} />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    expect(await screen.findByText("A-1041")).toBeInTheDocument();
    expect(screen.getByText("NC-2026-11-0071")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Notas de crédito"));

    expect(screen.queryByText("A-1041")).not.toBeInTheDocument();
    expect(screen.getByText("NC-2026-11-0071")).toBeInTheDocument();
  });

  it("el total negativo se muestra con el signo después del símbolo de moneda", async () => {
    renderCon(notaCredito);
    expect(await screen.findByText("$-580.00")).toBeInTheDocument();
  });

  it('el detalle de una Nota de Crédito muestra "Factura de origen" y el Motivo, no "Órdenes relacionadas"', async () => {
    renderCon(notaCredito);
    (await screen.findByText("NC-2026-11-0071")).click();

    expect(await screen.findByText("Factura de origen")).toBeInTheDocument();
    expect(screen.getByText("Descuento")).toBeInTheDocument();
    // "Órdenes relacionadas" sigue siendo el encabezado de la columna de la TABLA
    // (ADR-278, siempre presente) — lo que no debe aparecer es la SECCIÓN del detalle,
    // así que debe quedar un solo match, no dos.
    expect(screen.getAllByText("Órdenes relacionadas").length).toBe(1);
  });

  it('"+ Nota de crédito" aparece en una factura timbrada normal', async () => {
    renderCon({ ...base, estado_facturacion: "timbrada" });
    (await screen.findByText("A-1041")).click();
    expect(await screen.findByText("+ Nota de crédito")).toBeInTheDocument();
  });

  it('"+ Nota de crédito" NO aparece si la factura está "Facturado en sistema externo"', async () => {
    renderCon({ ...base, estado_facturacion: "timbrada", facturado_en_sistema_externo: true });
    (await screen.findByText("A-1041")).click();
    await waitFor(() => expect(screen.getByText("Agencia Uno SA de CV")).toBeInTheDocument());
    expect(screen.queryByText("+ Nota de crédito")).not.toBeInTheDocument();
  });

  it('"+ Nota de crédito" NO aparece sobre otra Nota de Crédito (no se acredita una NC)', async () => {
    renderCon(notaCredito);
    (await screen.findByText("NC-2026-11-0071")).click();
    await waitFor(() => expect(screen.getByText("Factura de origen")).toBeInTheDocument());
    expect(screen.queryByText("+ Nota de crédito")).not.toBeInTheDocument();
  });

  it('"+ Nota de crédito" NO aparece antes de timbrar (estado "preparada")', async () => {
    renderCon({ ...base, estado_facturacion: "preparada" });
    (await screen.findByText("A-1041")).click();
    await waitFor(() => expect(screen.getByText("Timbrar")).toBeInTheDocument());
    expect(screen.queryByText("+ Nota de crédito")).not.toBeInTheDocument();
  });

  it('clic en "+ Nota de crédito" abre el alta con la factura de origen fija, y "Cancelar" regresa al detalle', async () => {
    renderCon({ ...base, estado_facturacion: "timbrada" });
    (await screen.findByText("A-1041")).click();
    fireEvent.click(await screen.findByText("+ Nota de crédito"));

    expect(await screen.findByText("Factura de origen")).toBeInTheDocument();
    expect(screen.getAllByText("A-1041").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));

    expect(screen.queryByText("Factura de origen")).not.toBeInTheDocument();
    expect(screen.getByText("Marcar entregada →")).toBeInTheDocument();
  });
});
