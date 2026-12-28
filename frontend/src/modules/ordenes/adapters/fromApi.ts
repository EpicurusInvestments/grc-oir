/** Adaptadores DTO (backend real, Tanda 3) → tipos v5 (`types.ts`, los que ya consumen
 * todos los componentes/selectores de la demo). Es el ÚNICO lugar donde se reconcilian
 * las diferencias de forma entre el modelo real y el modelo v5 — nada más en el módulo
 * debería necesitar conocer la forma de los DTOs (`ordenesApiDTO.ts`).
 */

import type {
  Incidencia,
  LayoutRealAplicado,
  LayoutRealError,
  LayoutRealNuevo,
  LogEnvioCorreo,
  OrdenCliente,
  OrdenClienteDocumento,
  OrdenEstacion,
  OrdenEstacionAudio,
  OrdenEstacionEvidencia,
  OrdenEstacionFormatoReal,
  OrdenEstacionFormatoRealCliente,
  OrdenEstacionLayoutReal,
  PeriodoTransmisionRow,
} from "../types";
import { estatusOCDesdeApi, estatusOEDesdeApi, tipoIncidenciaDesdeApi } from "./vocabulario";
import type {
  IncidenciaApiDTO,
  LayoutRealAplicadoApiDTO,
  LayoutRealErrorApiDTO,
  LayoutRealNuevoApiDTO,
  LogEnvioCorreoApiDTO,
  OrdenClienteApiDTO,
  OrdenClienteDocumentoApiDTO,
  OrdenEstacionApiDTO,
  OrdenEstacionAudioApiDTO,
  OrdenEstacionDiaApiDTO,
  OrdenEstacionEvidenciaApiDTO,
  OrdenEstacionFormatoRealApiDTO,
  OrdenEstacionFormatoRealClienteApiDTO,
  OrdenEstacionLayoutRealApiDTO,
  VerificacionApiDTO,
} from "./ordenesApiDTO";


export function ordenClienteFromApi(dto: OrdenClienteApiDTO): OrdenCliente {
  const documentosFaltantes: ("odc_cerrada" | "carta_conciliacion")[] = [];
  if (dto.cierre_sin_odc_cerrada) documentosFaltantes.push("odc_cerrada");
  if (dto.cierre_sin_carta_conciliacion) documentosFaltantes.push("carta_conciliacion");

  return {
    id: dto.orden_id,
    folio_orden: dto.folio_orden,
    numero_orden_cliente: dto.numero_orden_cliente,
    fecha_venta: dto.fecha_venta,
    empresa_facturadora_id: dto.empresa_facturadora_id,
    vendedor_principal_id: dto.vendedor_principal_id,
    vendedor_secundario_id: dto.vendedor_secundario_id,
    anunciante_id: dto.anunciante_id,
    agencia_id: dto.agencia_id,
    contrato_id: dto.contrato_id,
    marca_id: dto.marca_id,
    producto: dto.producto ?? "",
    categoria_id: dto.categoria_id,
    direccion_facturacion: dto.direccion_facturacion ?? "",
    facturacion_directa_cliente: dto.facturacion_directa_cliente,
    afiliado_factura_directo_al_cliente: dto.afiliado_factura_directo_al_cliente,
    fecha_inicio_campania: dto.fecha_inicio_campania,
    fecha_fin_campania: dto.fecha_fin_campania,
    producto_tarifa: dto.producto_tarifa,
    duracion_spot: dto.duracion_spot,
    total_spots: dto.total_spots,
    cantidad_spots_bonificables: dto.cantidad_spots_bonificables,
    subtotal_spots_bonificables: Number(dto.subtotal_spots_bonificables),
    precio_unitario: Number(dto.precio_unitario),
    subtotal: Number(dto.subtotal),
    iva: Number(dto.iva),
    total: Number(dto.total),
    porcentaje_comision_vendedor_principal_snap:
      dto.porcentaje_comision_vendedor_principal_snap != null
        ? Number(dto.porcentaje_comision_vendedor_principal_snap)
        : null,
    porcentaje_comision_vendedor_secundario_snap:
      dto.porcentaje_comision_vendedor_secundario_snap != null
        ? Number(dto.porcentaje_comision_vendedor_secundario_snap)
        : null,
    porcentaje_comision_agencia_snap:
      dto.porcentaje_comision_agencia_snap != null
        ? Number(dto.porcentaje_comision_agencia_snap)
        : null,
    notas_facturacion: dto.notas_facturacion ?? "",
    estatus_orden: estatusOCDesdeApi(dto.estatus_orden),
    estatus_pago_afiliado: dto.estatus_pago_afiliado as OrdenCliente["estatus_pago_afiliado"],
    estatus_pago_agencia: dto.estatus_pago_agencia as OrdenCliente["estatus_pago_agencia"],
    odc_pdf_ref: dto.archivo_orden_original_path,
    // Sin equivalente real todavía (no está en la spec BD v2 ni en el schema Tanda 3):
    audio_spot_ref: null,
    odc_cerrada_ref: dto.odc_cerrada_ref,
    carta_conciliacion_ref: dto.carta_conciliacion_ref,
    documentos_cierre_faltantes: documentosFaltantes,
    facturacion_por_conducto_agencia: dto.facturacion_por_conducto_agencia,
    // El backend liga `created_by` a un Usuario real (UUID), no al username legible del
    // vendedor que usa la demo — se muestra el UUID hasta que F5 resuelva usuarios.
    created_by: dto.created_by,
    created_at: dto.created_at.slice(0, 10),
    fecha_cierre: dto.fecha_cierre,
    updated_at: dto.updated_at ? dto.updated_at.slice(0, 10) : null,
    oe_count: dto.oe_count,
  };
}

export function ordenClienteDocumentoFromApi(
  dto: OrdenClienteDocumentoApiDTO,
): OrdenClienteDocumento {
  return {
    id: dto.orden_cliente_documento_id,
    nombre_archivo: dto.nombre_archivo,
  };
}

export function ordenEstacionFromApi(
  dto: OrdenEstacionApiDTO,
  dias: OrdenEstacionDiaApiDTO[],
  verificaciones: VerificacionApiDTO[],
): OrdenEstacion {
  const diasOrdenados = [...dias].sort((a, b) =>
    a.fecha_transmision.localeCompare(b.fecha_transmision),
  );

  const periodo_transmision: PeriodoTransmisionRow[] = diasOrdenados.map((d) => ({
    fecha: d.fecha_transmision,
    // Pendientes 1812 (corrige un bug real, petición del usuario): antes se recortaba a
    // "HH:MM" aquí — desde que "Capturar Reales" persiste de verdad `hora_inicio` con
    // segundos reales (ADR-308), ese recorte los destruía en cada recarga (se editaban
    // con segundos, pero al volver a abrir el día ya aparecían en :00). El backend ya
    // manda "HH:MM:SS" tal cual; `conSegundos()` en el frontend completa los pocos
    // valores legados que todavía no los traen.
    hora_inicio: d.hora_inicio,
    hora_termino: d.hora_fin,
    spots_diarios: d.spots_asignados,
    orden_estacion_dia_id: d.orden_estacion_dia_id,
    orden_estacion_audio_id: d.orden_estacion_audio_id,
    cancelada: d.cancelada,
  }));

  // Solo los días con un valor CONFIRMADO que difiere del asignado (v5 solo guarda
  // overrides, no la serie completa — ver `programadoEfectivo` en selectors.ts).
  // ADR-127: cada override lleva su propio `orden_estacion_dia_id` — antes se matcheaba
  // por `fecha` solamente, lo que confundía las filas cuando una OE tiene 2+ spots el
  // mismo día (el modelo ya lo permite: `uq_orden_estacion_dia_oe_fecha_hora` incluye
  // `hora_inicio`, no solo la fecha).
  const horarios_programados: PeriodoTransmisionRow[] = diasOrdenados
    .filter((d) => d.spots_programados != null && d.spots_programados !== d.spots_asignados)
    .map((d) => ({
      fecha: d.fecha_transmision,
      hora_inicio: d.hora_inicio,
      hora_termino: d.hora_fin,
      spots_diarios: d.spots_programados as number,
      orden_estacion_dia_id: d.orden_estacion_dia_id,
    }));

  const verificacionPorDia = new Map(verificaciones.map((v) => [v.orden_estacion_dia_id, v]));
  const horarios_reales: PeriodoTransmisionRow[] = [];
  for (const d of diasOrdenados) {
    const verificacion = verificacionPorDia.get(d.orden_estacion_dia_id);
    if (!verificacion) continue;
    const programadoEfectivo = d.spots_programados ?? d.spots_asignados;
    // Pendientes 1812: además de spots distintos, una "Versión del material" real
    // capturada (aunque coincida con la programada) también cuenta como override —
    // si no, `RealesForm` no tendría de dónde leerla para precargar el selector.
    if (
      verificacion.spots_verificados !== programadoEfectivo ||
      verificacion.orden_estacion_audio_id_real != null
    ) {
      horarios_reales.push({
        fecha: d.fecha_transmision,
        hora_inicio: d.hora_inicio,
        hora_termino: d.hora_fin,
        spots_diarios: verificacion.spots_verificados,
        orden_estacion_dia_id: d.orden_estacion_dia_id,
        orden_estacion_audio_id: d.orden_estacion_audio_id,
        orden_estacion_audio_id_real: verificacion.orden_estacion_audio_id_real,
      });
    }
  }

  return {
    id: dto.orden_estacion_id,
    folio_orden_interna: dto.folio_orden_estacion,
    orden_id: dto.orden_id,
    anunciante_id: dto.anunciante_id,
    estacion_id: dto.estacion_id,
    plaza_id: dto.plaza_id,
    producto_tarifa: dto.producto_tarifa as OrdenEstacion["producto_tarifa"],
    duracion_spot: dto.duracion_spot as OrdenEstacion["duracion_spot"],
    precio_spot: Number(dto.precio_spot),
    cantidad_spots_bonificables: dto.cantidad_spots_bonificables,
    porcentaje_participacion_oir: Number(dto.porcentaje_participacion_oir),
    precio_unitario_cliente: Number(dto.precio_unitario_cliente),
    cantidad_spots_bonificables_cliente: dto.cantidad_spots_bonificables_cliente,
    subtotal_venta: Number(dto.subtotal_venta),
    iva_venta: Number(dto.iva_venta),
    total_venta: Number(dto.total_venta),
    periodo_transmision,
    horarios_programados: horarios_programados.length > 0 ? horarios_programados : undefined,
    horarios_reales: horarios_reales.length > 0 ? horarios_reales : undefined,
    notas_transmision: dto.notas_transmision,
    reporte_programados_ref: dto.reporte_programados_ref,
    reporte_reales_ref: dto.reporte_reales_ref,
    observaciones_estacion: dto.observaciones_estacion ?? undefined,
    estatus: estatusOEDesdeApi(dto.estatus),
    created_at: dto.created_at.slice(0, 10),
    updated_at: dto.updated_at ? dto.updated_at.slice(0, 10) : null,
  };
}

export function ordenEstacionAudioFromApi(dto: OrdenEstacionAudioApiDTO): OrdenEstacionAudio {
  return {
    id: dto.orden_estacion_audio_id,
    nombre_archivo: dto.nombre_archivo,
    orden: dto.orden,
    ref: dto.ref,
  };
}

export function ordenEstacionEvidenciaFromApi(
  dto: OrdenEstacionEvidenciaApiDTO,
): OrdenEstacionEvidencia {
  return {
    id: dto.orden_estacion_evidencia_id,
    nombre_archivo: dto.nombre_archivo,
  };
}

export function ordenEstacionFormatoRealFromApi(
  dto: OrdenEstacionFormatoRealApiDTO,
): OrdenEstacionFormatoReal {
  return {
    id: dto.orden_estacion_formato_real_id,
    nombre_archivo: dto.nombre_archivo,
  };
}

export function ordenEstacionLayoutRealFromApi(
  dto: OrdenEstacionLayoutRealApiDTO,
): OrdenEstacionLayoutReal {
  return {
    id: dto.orden_estacion_layout_real_id,
    nombre_archivo: dto.nombre_archivo,
  };
}

export function layoutRealAplicadoFromApi(dto: LayoutRealAplicadoApiDTO): LayoutRealAplicado {
  return {
    ordenEstacionDiaId: dto.orden_estacion_dia_id,
    spots: dto.spots,
    horaReal: dto.hora_real,
  };
}

export function layoutRealErrorFromApi(dto: LayoutRealErrorApiDTO): LayoutRealError {
  return {
    fila: dto.fila,
    motivo: dto.motivo,
  };
}

export function layoutRealNuevoFromApi(dto: LayoutRealNuevoApiDTO): LayoutRealNuevo {
  return {
    fecha: dto.fecha_transmision,
    // Pendientes 1812: mismo criterio que `periodo_transmision` — ya no se recorta a
    // "HH:MM" (un CSV de layout también puede traer segundos reales).
    hora: dto.hora_inicio,
    spots: dto.spots,
  };
}

export function ordenEstacionFormatoRealClienteFromApi(
  dto: OrdenEstacionFormatoRealClienteApiDTO,
): OrdenEstacionFormatoRealCliente {
  return {
    id: dto.orden_estacion_formato_real_cliente_id,
    nombre_archivo: dto.nombre_archivo,
  };
}

export function logEnvioCorreoFromApi(dto: LogEnvioCorreoApiDTO): LogEnvioCorreo {
  return {
    id: dto.log_envio_correo_id,
    tipoPdf: dto.tipo_pdf,
    destinatarioEmail: dto.destinatario_email,
    usuario: dto.usuario,
    exitoso: dto.exitoso,
    mensajeError: dto.mensaje_error,
    fechaEnvio: dto.fecha_envio,
  };
}

export function incidenciaFromApi(dto: IncidenciaApiDTO): Incidencia {
  return {
    id: dto.incidencia_id,
    orden_interna_id: dto.orden_estacion_id,
    tipo: tipoIncidenciaDesdeApi(dto.tipo_incidencia),
    fecha_transmision: dto.fecha_incidencia,
    spots_asignados: dto.spots_ordenados,
    spots_reales: dto.spots_ejecutados,
    diferencia: dto.diferencia_spots,
    monto_ajuste: dto.monto_ajuste != null ? Number(dto.monto_ajuste) : 0,
    nota_excepcion: dto.descripcion_incidencia ?? "",
    created_at: dto.fecha_incidencia,
  };
}
