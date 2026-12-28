/** ADR-209 (petición del usuario): "Confirmo que la información de cierre es correcta."
 * se quita de la pantalla "Cerrar orden" — cargar los documentos (o aceptar cerrarla sin
 * ellos) y darle a "Cerrar orden → Estado 3" ya es suficiente, sin un paso de
 * confirmación aparte.
 */

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CierreOCForm } from "../cierre/components/CierreOCForm";
import { fieldByLabelText } from "./domHelpers";
import { makeOC } from "./fixtures";

describe("CierreOCForm", () => {
  it("ya no muestra el checkbox de confirmación", () => {
    render(
      <CierreOCForm oc={makeOC()} oesDeLaOC={[]} incidencias={[]} onConfirmar={vi.fn()} onCancelar={vi.fn()} />,
    );
    expect(screen.queryByText("Confirmo que la información de cierre es correcta.")).not.toBeInTheDocument();
  });

  it("'Cerrar orden → Estado 3' está habilitado desde el inicio, sin documentos cargados", () => {
    const onConfirmar = vi.fn();
    render(
      <CierreOCForm oc={makeOC()} oesDeLaOC={[]} incidencias={[]} onConfirmar={onConfirmar} onCancelar={vi.fn()} />,
    );
    const boton = screen.getByRole("button", { name: "Cerrar orden → Estado 3" });
    expect(boton).toBeEnabled();

    boton.click();
    expect(onConfirmar).toHaveBeenCalledWith(
      expect.objectContaining({
        odcCerradaRef: null,
        cartaConciliacionRef: null,
        documentosFaltantes: ["odc_cerrada", "carta_conciliacion"],
      }),
    );
  });

  // Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): "Notas a
  // Facturación" — antes era "Observaciones libres" de la orden, ahora se captura aquí.
  it("captura 'Notas a Facturación' y la manda al confirmar el cierre", () => {
    const onConfirmar = vi.fn();
    const { container } = render(
      <CierreOCForm oc={makeOC()} oesDeLaOC={[]} incidencias={[]} onConfirmar={onConfirmar} onCancelar={vi.fn()} />,
    );
    fireEvent.change(fieldByLabelText<HTMLTextAreaElement>(container, "Notas a Facturación"), {
      target: { value: "Facturar con referencia especial" },
    });
    screen.getByRole("button", { name: "Cerrar orden → Estado 3" }).click();
    expect(onConfirmar).toHaveBeenCalledWith(
      expect.objectContaining({ notasFacturacion: "Facturar con referencia especial" }),
    );
  });
});
