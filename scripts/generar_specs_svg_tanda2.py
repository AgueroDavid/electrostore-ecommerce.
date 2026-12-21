#!/usr/bin/env python3
"""
Tanda 2 — Generador de Diagramas de Secuencia del Sistema (DSS — Caja Negra)
en SVG puro bajo notación UML 2.0 estricta de Craig Larman:

  1. docs/specs-svg/diagramas/05a-dss-checkout.svg
  2. docs/specs-svg/diagramas/05b-dss-webhook-pago.svg
  3. docs/specs-svg/diagramas/05c-dss-ttl-expiracion.svg
  4. docs/specs-svg/diagramas/05d-dss-monitoreo-stock.svg
  5. docs/specs-svg/diagramas/05e-dss-reembolso.svg
  6. docs/specs-svg/diagramas/05f-dss-gestion-ordenes.svg

Reglas visuales aplicadas:
- Secuencialidad vertical estricta: >= 38 px entre mensajes consecutivos.
- Margen amplio bajo guardas y divisores de alt/opt/loop (>= 54 px a la
  primera flecha; >= 24 px antes de cada divisor o cierre de marco).
- Notas UML ubicadas fuera de barras de activación (seq_note_right, gap >= 18 px).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from uml_larman_svg import COLOR_SURFACE, LarmanDiagram  # noqa: E402

SPECS_DIR = REPO_ROOT / "docs" / "specs"
OUT_DIR = REPO_ROOT / "docs" / "specs-svg" / "diagramas"


def _verificar_operaciones_dss() -> None:
    md_text = (SPECS_DIR / "05-diagramas-secuencia-sistema.md").read_text(encoding="utf-8")
    for op in (
        "crearOrden",
        "procesarWebhookPago",
        "liberarOrdenesExpiradas",
        "verificarStockBajo",
        "procesarReembolso",
        "actualizarEstadoOrden",
        "eliminarOrden",
        "importarCatalogoExcel",
        "consultarFichaProducto",
    ):
        assert op in md_text, f"Falta la operación {op} en 05-diagramas-secuencia-sistema.md"


def generar_05a_dss_checkout() -> Path:
    d = LarmanDiagram(
        title="DSS-01 — Procesar Compra y Checkout (CU-01 / CO-01)",
        subtitle="Diagrama de Secuencia del Sistema (Caja Negra) — Cotización, reserva atómica, idempotencia y consulta pública de estado",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_c, x_s, x_geo, x_and, x_mp = 90.0, 440.0, 740.0, 1020.0, 1320.0
    top_y = 92.0

    # ---- Bloque opt: Modalidad envio_domicilio (cotización previa) ----
    opt1_y = 212.0
    m1 = opt1_y + 56.0  # 268
    m2 = m1 + 40.0      # 308
    m3 = m2 + 44.0      # 352
    m4 = m3 + 40.0      # 392
    m5 = m4 + 40.0      # 432
    m6 = m5 + 40.0      # 472
    opt1_end = m6 + 24.0  # 496

    # ---- Operación principal: crearOrden ----
    m_crear = opt1_end + 56.0  # 552

    alt1_y = m_crear + 22.0       # 574
    m_rl = alt1_y + 56.0          # 630
    div_id1 = m_rl + 24.0         # 654
    m_id1 = div_id1 + 56.0        # 710
    div_id2 = m_id1 + 24.0        # 734
    m_id2 = div_id2 + 56.0        # 790
    div_new = m_id2 + 24.0        # 814

    # opt interno: cotización oficial
    opt2_y = div_new + 34.0       # 848
    m_and_req = opt2_y + 56.0     # 904
    m_and_res = m_and_req + 40.0  # 944
    opt2_end = m_and_res + 24.0   # 968

    # alt interno: disponibilidad de stock
    alt2_y = opt2_end + 18.0      # 986
    note_res_y = alt2_y + 34.0    # 1020 (h ~ 36 -> ends 1056)
    m_mp_req = note_res_y + 72.0  # 1092

    # alt interno: respuesta de Mercado Pago (separación estricta >= 40 px entre retornos)
    alt3_y = m_mp_req + 22.0      # 1114
    m_mp_ok = alt3_y + 56.0       # 1170
    m_cli_ok = m_mp_ok + 42.0     # 1212
    div_mp_err = m_cli_ok + 24.0  # 1236
    m_mp_err = div_mp_err + 56.0  # 1292
    m_cli_err = m_mp_err + 42.0   # 1334
    alt3_end = m_cli_err + 24.0   # 1358

    div_nostock = alt3_end + 18.0     # 1376
    note_rb_y = div_nostock + 34.0    # 1410 (h ~ 36 -> ends 1446)
    m_nostock = note_rb_y + 70.0      # 1480
    alt2_end = m_nostock + 24.0       # 1504
    alt1_end = alt2_end + 18.0        # 1522

    # ---- opt final: Si se obtuvo enlacePago ----
    opt3_y = alt1_end + 22.0          # 1544
    m_pay = opt3_y + 56.0             # 1600
    m_ret = m_pay + 40.0              # 1640
    m_est_req = m_ret + 42.0          # 1682
    m_est_res = m_est_req + 40.0      # 1722
    opt4_y = m_est_res + 20.0         # 1742
    m_pdf_req = opt4_y + 56.0         # 1798
    m_pdf_res = m_pdf_req + 40.0      # 1838
    opt4_end = m_pdf_res + 24.0       # 1862
    opt3_end = opt4_end + 18.0        # 1880
    bot_y = opt3_end + 26.0           # 1906

    # Líneas de vida
    d.seq_lifeline(x_c, top_y, bot_y, "Cliente", is_actor=True)
    d.seq_lifeline(x_s, top_y + 18, bot_y, ":Sistema ElectroStore", underlined=True, min_width=190)
    d.seq_lifeline(x_geo, top_y + 12, bot_y, "API Georef", stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)
    d.seq_lifeline(x_and, top_y + 12, bot_y, "Andreani", stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)
    d.seq_lifeline(x_mp, top_y + 12, bot_y, "Mercado Pago", stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)

    # Dibujo opt 1
    d.seq_frame(20, opt1_y, 1110, opt1_end - opt1_y, "opt", guard="Modalidad envio_domicilio")
    d.seq_message(x_c, x_geo, m1, "consultarLocalidades(provincia, textoBusqueda)", kind="sync", label_x=(x_c + x_geo) / 2.0)
    d.seq_message(x_geo, x_c, m2, "sugerenciasLocalidades", kind="return", label_x=(x_c + x_geo) / 2.0)

    d.seq_activation(x_s, m3 - 4, m6 + 4)
    d.seq_message(x_c, x_s - 6, m3, "cotizarEnvio(codigoPostal, peso, valor)", kind="sync")
    d.seq_message(x_s + 6, x_and, m4, "solicitarTarifa(codigoPostal, peso, valor)", kind="sync", label_x=(x_s + x_and) / 2.0)
    d.seq_message(x_and, x_s + 6, m5, "tarifaEstimada(costoEnvio, plazoEstimadoDias)", kind="return", label_x=(x_s + x_and) / 2.0)
    d.seq_message(x_s - 6, x_c, m6, "cotizacionEnvio", kind="return")

    # Dibujo crearOrden
    d.seq_activation(x_s, m_crear - 6, alt1_end - 8)
    d.seq_message(
        x_c,
        x_s - 6,
        m_crear,
        ["crearOrden(items, tipoEnvio, direccionEntrega,", "datosCliente, claveIdempotencia)"],
        kind="sync",
    )

    d.seq_frame(
        20,
        alt1_y,
        1390,
        alt1_end - alt1_y,
        "alt",
        guard="Límite de tasa superado (> 5/min)",
        dividers=[
            (div_id1, "Clave de idempotencia ya existente con enlace vigente"),
            (div_id2, "Clave de idempotencia existente en orden no pendiente"),
            (div_new, "Clave nueva o reanudación válida"),
        ],
    )
    d.seq_message(x_s - 6, x_c, m_rl, "rechazoLimiteTasa", kind="return")
    d.seq_message(x_s - 6, x_c, m_id1, "ordenExistente(ordenId, enlacePago, comprobanteToken)", kind="return")
    d.seq_message(x_s - 6, x_c, m_id2, "rechazoConflictoEstado", kind="return")

    d.seq_frame(368, opt2_y, 737, opt2_end - opt2_y, "opt", guard="Modalidad envio_domicilio", guard_x=460.0)
    d.seq_message(x_s + 6, x_and, m_and_req, "cotizarEnvioOficial(codigoPostal)", kind="sync", label_x=(x_s + x_and) / 2.0)
    d.seq_message(x_and, x_s + 6, m_and_res, "costoEnvioOficial", kind="return", label_x=(x_s + x_and) / 2.0)

    d.seq_frame(
        40,
        alt2_y,
        1350,
        alt2_end - alt2_y,
        "alt",
        guard="Productos vigentes y stock suficiente",
        dividers=[(div_nostock, "Producto inactivo o stock insuficiente")],
    )
    # Ambas notas alineadas exactamente a la derecha de la barra de activación de :Sistema (gap=18 px)
    d.seq_note_right(x_s, note_res_y, "Reserva atómica de stock y registro de Orden pendiente (TTL 30 min)", gap=18.0, min_width=360)
    d.seq_message(
        x_s + 6,
        x_mp,
        m_mp_req,
        "crearSolicitudCobro(items, costoEnvio, datosPagador, referenciaOrden, expiracion30Min)",
        kind="sync",
        label_x=(x_s + x_mp) / 2.0,
    )

    d.seq_frame(
        58,
        alt3_y,
        1314,
        alt3_end - alt3_y,
        "alt",
        guard="Preferencia aceptada",
        dividers=[(div_mp_err, "Falla temporal o rechazo de Mercado Pago")],
    )
    d.seq_message(x_mp, x_s + 6, m_mp_ok, "enlacePago", kind="return", label_x=(x_s + x_mp) / 2.0)
    d.seq_message(x_s - 6, x_c, m_cli_ok, "ordenCreada(ordenId, enlacePago, comprobanteToken)", kind="return")

    d.seq_message(x_mp, x_s + 6, m_mp_err, "errorPasarela", kind="return", label_x=(x_s + x_mp) / 2.0)
    d.seq_message(x_s - 6, x_c, m_cli_err, "errorTemporalReintentable(claveIdempotencia)", kind="return")

    d.seq_note_right(x_s, note_rb_y, "Rollback íntegro sin alterar inventario", gap=18.0, min_width=250)
    d.seq_message(x_s - 6, x_c, m_nostock, "rechazoDisponibilidad", kind="return")

    # Dibujo opt 3
    d.seq_frame(20, opt3_y, 1390, opt3_end - opt3_y, "opt", guard="Si se obtuvo enlacePago")
    d.seq_message(x_c, x_mp, m_pay, "completarPago(enlacePago)", kind="sync", label_x=(x_c + x_mp) / 2.0)
    d.seq_message(x_mp, x_c, m_ret, "redireccionRetorno(ordenId, comprobanteToken)", kind="return", label_x=(x_c + x_mp) / 2.0)
    d.seq_activation(x_s, m_est_req - 4, m_est_res + 4)
    d.seq_message(x_c, x_s - 6, m_est_req, "consultarEstadoPago(ordenId)", kind="sync")
    d.seq_message(x_s - 6, x_c, m_est_res, "estadoResumido(ordenId, estadoComercial, estadoLogistico)", kind="return")

    d.seq_frame(40, opt4_y, 505, opt4_end - opt4_y, "opt", guard="estadoComercial en pagado, enviado, entregado o reembolsado")
    d.seq_activation(x_s, m_pdf_req - 4, m_pdf_res + 4)
    d.seq_message(x_c, x_s - 6, m_pdf_req, "generarComprobantePDF(ordenId, comprobanteToken)", kind="sync")
    d.seq_message(x_s - 6, x_c, m_pdf_res, "documentoComprobanteA4PDF (ARS + Ley 27.743)", kind="return")

    out_path = OUT_DIR / "05a-dss-checkout.svg"
    d.save(str(out_path))
    return out_path


def generar_05b_dss_webhook_pago() -> Path:
    d = LarmanDiagram(
        title="DSS-02 — Procesar Webhook de Pago (CU-02 / CO-02 y CU-07)",
        subtitle="Diagrama de Secuencia del Sistema (Caja Negra) — Validación HMAC, verificación oficial, compensación y alertas reactivas",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_mpw, x_s, x_mpa, x_smtp = 120.0, 500.0, 900.0, 1260.0
    top_y = 92.0

    m_wh = 216.0
    alt1_y = m_wh + 22.0             # 238
    m_403 = alt1_y + 56.0            # 294
    div_sig = m_403 + 24.0           # 318
    m_get = div_sig + 56.0           # 374

    alt2_y = m_get + 22.0            # 396
    m_err1 = alt2_y + 56.0           # 452
    m_err2 = m_err1 + 42.0           # 494
    div_ok_get = m_err2 + 24.0       # 518
    m_det = div_ok_get + 56.0        # 574

    alt3_y = m_det + 22.0            # 596
    alt4_y = alt3_y + 34.0           # 630
    note_ap_y = alt4_y + 34.0        # 664 (h~36 -> 700)
    m_ok_wh = note_ap_y + 66.0       # 730

    loop_y = m_ok_wh + 22.0          # 752
    alt_st_y = loop_y + 34.0         # 786
    m_st0 = alt_st_y + 56.0          # 842
    div_st4 = m_st0 + 24.0           # 866
    m_st4 = div_st4 + 56.0           # 922
    alt_st_end = m_st4 + 24.0        # 946
    loop_end = alt_st_end + 16.0     # 962

    m_venta = loop_end + 40.0        # 1002
    m_pdf_ok = m_venta + 40.0        # 1042
    div_idemp = m_pdf_ok + 24.0      # 1066
    note_id_y = div_idemp + 34.0     # 1100
    m_idemp = note_id_y + 66.0       # 1166

    div_noap = m_idemp + 24.0        # 1190
    m_ref_req = div_noap + 56.0      # 1246
    alt_ref_y = m_ref_req + 22.0     # 1268
    m_ref_ok1 = alt_ref_y + 56.0     # 1324
    m_ref_ok2 = m_ref_ok1 + 42.0     # 1366
    div_ref_er = m_ref_ok2 + 24.0    # 1390
    m_ref_er1 = div_ref_er + 56.0    # 1446
    m_ref_er2 = m_ref_er1 + 42.0     # 1488
    alt_ref_end = m_ref_er2 + 24.0   # 1512
    alt4_end = alt_ref_end + 18.0    # 1530

    div_rej = alt4_end + 18.0        # 1548
    note_rej_y = div_rej + 34.0      # 1582
    m_rej = note_rej_y + 66.0        # 1648

    div_chg = m_rej + 24.0           # 1672
    note_chg_y = div_chg + 34.0      # 1706
    m_chg = note_chg_y + 66.0        # 1772
    opt_chg_y = m_chg + 22.0         # 1794
    m_chg_pdf = opt_chg_y + 56.0     # 1850
    opt_chg_end = m_chg_pdf + 24.0   # 1874

    div_pnd = opt_chg_end + 18.0     # 1892
    note_pnd_y = div_pnd + 34.0      # 1926
    m_pnd = note_pnd_y + 66.0        # 1992

    alt3_end = m_pnd + 24.0          # 2016
    alt2_end = alt3_end + 18.0       # 2034
    alt1_end = alt2_end + 18.0       # 2052
    bot_y = alt1_end + 26.0          # 2078

    d.seq_lifeline(x_mpw, top_y, bot_y, ["Mercado Pago", "(Webhook)"], stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)
    d.seq_lifeline(x_s, top_y + 8, bot_y, ":Sistema ElectroStore", underlined=True, min_width=190)
    d.seq_lifeline(x_mpa, top_y, bot_y, ["Mercado Pago", "(API)"], stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)
    d.seq_lifeline(x_smtp, top_y, bot_y, ["Servicio de Correo", "SMTP"], stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)

    d.seq_activation(x_s, m_wh - 4, alt1_end - 8)
    d.seq_message(x_mpw, x_s - 6, m_wh, "procesarWebhookPago(pagoExternoId, firma, solicitudId)", kind="sync")

    d.seq_frame(
        20,
        alt1_y,
        1340,
        alt1_end - alt1_y,
        "alt",
        guard="Firma ausente, inválida o identificador inconsistente",
        dividers=[(div_sig, "Firma válida")],
    )
    d.seq_message(x_s - 6, x_mpw, m_403, "rechazoAutorizacion", kind="return")
    d.seq_message(x_s + 6, x_mpa, m_get, "consultarPagoOficial(pagoExternoId)", kind="sync")

    d.seq_frame(
        38,
        alt2_y,
        1304,
        alt2_end - alt2_y,
        "alt",
        guard="Error consultando a Mercado Pago",
        dividers=[(div_ok_get, "Pago obtenido correctamente")],
    )
    d.seq_message(x_mpa, x_s + 6, m_err1, "errorComunicacion", kind="return")
    d.seq_message(x_s - 6, x_mpw, m_err2, "errorTemporalParaReintento", kind="return")
    d.seq_message(x_mpa, x_s + 6, m_det, "detallePago(ordenId, estadoPago, montoAbonado)", kind="return")

    d.seq_frame(
        56,
        alt3_y,
        1268,
        alt3_end - alt3_y,
        "alt",
        guard="estadoPago == approved",
        dividers=[
            (div_rej, "estadoPago en rejected, cancelled o expired"),
            (div_chg, "estadoPago en refunded o charged_back"),
            (div_pnd, "estadoPago en pending, in_process o authorized"),
        ],
    )

    d.seq_frame(
        74,
        alt4_y,
        1232,
        alt4_end - alt4_y,
        "alt",
        guard="Orden pendiente y montoAbonado >= montoTotal",
        dividers=[
            (div_idemp, "Orden ya pagada con la misma referencia de pago"),
            (div_noap, "Orden inexistente, cancelada, otro pago o monto insuficiente"),
        ],
    )
    d.seq_note_right(x_s, note_ap_y, "Transición atómica a pagado sin volver a descontar stock", gap=18.0, min_width=320)
    d.seq_message(x_s - 6, x_mpw, m_ok_wh, "confirmacionRecepcion", kind="return")

    d.seq_frame(
        408,
        loop_y,
        882,
        loop_end - loop_y,
        "loop",
        guard="Para cada producto de la orden",
        guard_x=520.0,
    )
    d.seq_frame(
        422,
        alt_st_y,
        854,
        alt_st_end - alt_st_y,
        "alt",
        guard="stock == 0",
        dividers=[(div_st4, "0 < stock < 5")],
        guard_x=520.0,
    )
    d.seq_message(x_s + 6, x_smtp, m_st0, "enviarAlertaStockAgotado(producto)", kind="async", label_x=(x_s + x_smtp) / 2.0)
    d.seq_message(x_s + 6, x_smtp, m_st4, "enviarAlertaStockBajo(producto, stock)", kind="async", label_x=(x_s + x_smtp) / 2.0)

    d.seq_message(x_s + 6, x_smtp, m_venta, "enviarAlertaNuevaVenta(orden)", kind="async", label_x=(x_s + x_smtp) / 2.0)
    d.seq_message(x_s + 6, x_smtp, m_pdf_ok, "enviarComprobanteClientePDF(orden, comprobanteA4PDF)", kind="async", label_x=(x_s + x_smtp) / 2.0)

    d.seq_note_right(x_s, note_id_y, "Procesamiento idempotente sin reenviar correos", gap=18.0, min_width=290)
    d.seq_message(x_s - 6, x_mpw, m_idemp, "confirmacionRecepcion", kind="return")

    d.seq_message(x_s + 6, x_mpa, m_ref_req, "solicitarReembolsoAutomatico(pagoExternoId)", kind="sync")
    d.seq_frame(
        92,
        alt_ref_y,
        860,
        alt_ref_end - alt_ref_y,
        "alt",
        guard="Reembolso automático exitoso",
        dividers=[(div_ref_er, "Falla al reembolsar automáticamente")],
    )
    d.seq_message(x_mpa, x_s + 6, m_ref_ok1, "reembolsoConfirmado", kind="return")
    d.seq_message(x_s - 6, x_mpw, m_ref_ok2, "confirmacionRecepcion", kind="return")
    d.seq_message(x_mpa, x_s + 6, m_ref_er1, "errorReembolso", kind="return")
    d.seq_message(x_s - 6, x_mpw, m_ref_er2, "errorTemporalParaReintento", kind="return")

    d.seq_note_right(x_s, note_rej_y, "Si sigue pendiente: cancela orden y restituye stock", gap=18.0, min_width=310)
    d.seq_message(x_s - 6, x_mpw, m_rej, "confirmacionRecepcion", kind="return")

    d.seq_note_right(x_s, note_chg_y, "Si pendiente o pagado: marca reembolsado, limpia envío y restituye stock", gap=18.0, min_width=400)
    d.seq_message(x_s - 6, x_mpw, m_chg, "confirmacionRecepcion", kind="return")
    d.seq_frame(
        408,
        opt_chg_y,
        882,
        opt_chg_end - opt_chg_y,
        "opt",
        guard="Transición real concretada hacia reembolsado (post-COMMIT)",
        guard_x=520.0,
    )
    d.seq_message(
        x_s + 6,
        x_smtp,
        m_chg_pdf,
        "enviarComprobanteAnuladoPDF(orden, comprobanteAnuladoPDF)",
        kind="async",
        label_x=(x_s + x_smtp) / 2.0,
    )

    d.seq_note_right(x_s, note_pnd_y, "Conserva estado pendiente y reserva de stock", gap=18.0, min_width=290)
    d.seq_message(x_s - 6, x_mpw, m_pnd, "confirmacionRecepcion", kind="return")

    out_path = OUT_DIR / "05b-dss-webhook-pago.svg"
    d.save(str(out_path))
    return out_path


def generar_05c_dss_ttl_expiracion() -> Path:
    d = LarmanDiagram(
        title="DSS-03.1 — Liberación de Órdenes Pendientes Expiradas (CU-03 / CO-03)",
        subtitle="Ejecución periódica automática cada 5 minutos — TTL de 30 minutos y restitución atómica de inventario",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_sys, x_s = 150.0, 560.0
    top_y = 92.0

    note_top_y = 196.0
    m_req = 270.0
    loop_y = m_req + 22.0        # 292
    note_in_y = loop_y + 38.0    # 330
    loop_end = note_in_y + 68.0  # 398
    m_ret = loop_end + 42.0      # 440
    bot_y = m_ret + 34.0         # 474

    d.seq_lifeline(x_sys, top_y, bot_y, ["Temporizador /", "Sistema"], stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)
    d.seq_lifeline(x_s, top_y + 8, bot_y, ":Sistema ElectroStore", underlined=True, min_width=195)

    d.seq_note((x_sys + x_s) / 2.0, note_top_y, "Ejecución periódica cada 5 minutos (TTL 30 min)", min_width=310)

    d.seq_activation(x_s, m_req - 4, m_ret + 4)
    d.seq_message(x_sys, x_s - 6, m_req, "liberarOrdenesExpiradas(instanteActual)", kind="sync")

    d.seq_frame(60, loop_y, 880, loop_end - loop_y, "loop", guard="Para cada orden pendiente con antigüedad > 30 min")
    d.seq_note_right(
        x_s,
        note_in_y,
        ["Revalida pendiente, restituye stock,", "marca cancelado y limpia estado logístico"],
        gap=18.0,
        min_width=290,
    )

    d.seq_message(x_s - 6, x_sys, m_ret, "resumenOrdenesLiberadas(cantidad)", kind="return")

    out_path = OUT_DIR / "05c-dss-ttl-expiracion.svg"
    d.save(str(out_path))
    return out_path


def generar_05d_dss_monitoreo_stock() -> Path:
    d = LarmanDiagram(
        title="DSS-03.2 — Barrido Diario de Stock Bajo (CU-07 / CO-06)",
        subtitle="Ejecución diaria programada a las 08:00 — Umbral oficial estricto stock < 5 (incluye stock == 0)",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_sys, x_s, x_smtp = 140.0, 520.0, 920.0
    top_y = 92.0

    note_top_y = 196.0
    m_req = 270.0
    opt_y = m_req + 22.0         # 292
    m_send = opt_y + 56.0        # 348
    m_conf = m_send + 42.0       # 390
    opt_end = m_conf + 24.0      # 414
    m_ret = opt_end + 42.0       # 456
    bot_y = m_ret + 34.0         # 490

    d.seq_lifeline(x_sys, top_y, bot_y, ["Temporizador /", "Sistema"], stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)
    d.seq_lifeline(x_s, top_y + 8, bot_y, ":Sistema ElectroStore", underlined=True, min_width=195)
    d.seq_lifeline(x_smtp, top_y, bot_y, ["Servicio de Correo", "SMTP"], stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)

    d.seq_note((x_sys + x_s) / 2.0, note_top_y, "Barrido global diario a las 08:00 (umbral stock < 5)", min_width=320)

    d.seq_activation(x_s, m_req - 4, m_ret + 4)
    d.seq_message(x_sys, x_s - 6, m_req, "verificarStockBajo(umbralMinimo = 5)", kind="sync")

    d.seq_frame(395, opt_y, 610, opt_end - opt_y, "opt", guard="Existen productos activos con stock < 5 (incluye stock == 0)")
    d.seq_message(x_s + 6, x_smtp, m_send, "enviarReporteConsolidadoStock(productosCriticos)", kind="sync")
    d.seq_message(x_smtp, x_s + 6, m_conf, "confirmacionEnvio", kind="return")

    d.seq_message(x_s - 6, x_sys, m_ret, "resultadoMonitoreo", kind="return")

    out_path = OUT_DIR / "05d-dss-monitoreo-stock.svg"
    d.save(str(out_path))
    return out_path


def generar_05e_dss_reembolso() -> Path:
    d = LarmanDiagram(
        title="DSS-03.3 — Reembolso Administrativo (CU-06 / CO-05)",
        subtitle="Diagrama de Secuencia del Sistema (Caja Negra) — Idempotencia, devolución en Mercado Pago, restitución y PDF anulado",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_adm, x_s, x_mp, x_smtp = 120.0, 490.0, 880.0, 1260.0
    top_y = 92.0

    m_req = 228.0
    alt1_y = m_req + 22.0         # 250
    m_idemp = alt1_y + 56.0       # 306
    div_conf = m_idemp + 24.0     # 330
    m_conf = div_conf + 56.0      # 386
    div_pag = m_conf + 24.0       # 410
    m_mp_req = div_pag + 56.0     # 466

    alt2_y = m_mp_req + 22.0      # 488
    m_mp_ok = alt2_y + 56.0       # 544
    note_ok_y = m_mp_ok + 18.0    # 562 (h~36 -> 598)
    opt_sm_y = note_ok_y + 54.0   # 616
    m_sm_pdf = opt_sm_y + 56.0    # 672
    opt_sm_end = m_sm_pdf + 24.0  # 696
    m_adm_ok = opt_sm_end + 40.0  # 736

    div_mp_er = m_adm_ok + 24.0   # 760
    m_mp_er = div_mp_er + 56.0    # 816
    note_er_y = m_mp_er + 18.0    # 834 (h~36 -> 870)
    m_adm_er = note_er_y + 68.0   # 902

    alt2_end = m_adm_er + 24.0    # 926
    alt1_end = alt2_end + 18.0    # 944
    bot_y = alt1_end + 28.0       # 972

    d.seq_lifeline(x_adm, top_y, bot_y, "Administrador", is_actor=True)
    d.seq_lifeline(x_s, top_y + 18, bot_y, ":Sistema ElectroStore", underlined=True, min_width=195)
    d.seq_lifeline(x_mp, top_y + 12, bot_y, "Mercado Pago", stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)
    d.seq_lifeline(x_smtp, top_y, bot_y, ["Servicio de Correo", "SMTP"], stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)

    d.seq_activation(x_s, m_req - 4, alt1_end - 8)
    d.seq_message(x_adm, x_s - 6, m_req, "procesarReembolso(ordenId)", kind="sync")

    d.seq_frame(
        25,
        alt1_y,
        1330,
        alt1_end - alt1_y,
        "alt",
        guard="Orden ya reembolsada anteriormente",
        dividers=[
            (div_conf, "Orden inexistente, sin pago o estado distinto de pagado"),
            (div_pag, "Orden en estado pagado con cobro registrado"),
        ],
    )
    d.seq_message(x_s - 6, x_adm, m_idemp, "confirmacionIdempotente", kind="return")
    d.seq_message(x_s - 6, x_adm, m_conf, "rechazoConflictoEstado", kind="return")
    d.seq_message(x_s + 6, x_mp, m_mp_req, "crearReembolsoTotal(referenciaPago)", kind="sync")

    d.seq_frame(
        45,
        alt2_y,
        1290,
        alt2_end - alt2_y,
        "alt",
        guard="Reembolso aceptado por Mercado Pago",
        dividers=[(div_mp_er, "Rechazo o falla de comunicación con Mercado Pago")],
    )
    d.seq_message(x_mp, x_s + 6, m_mp_ok, "reembolsoConfirmado", kind="return")
    d.seq_note_right(x_s, note_ok_y, "Restituye stock, marca reembolsado, limpia estado logístico y hace COMMIT", gap=18.0, min_width=400)
    d.seq_frame(
        412,
        opt_sm_y,
        896,
        opt_sm_end - opt_sm_y,
        "opt",
        guard="Post-COMMIT y cliente.email presente (no bloqueante)",
        guard_x=512.0,
    )
    d.seq_message(
        x_s + 6,
        x_smtp,
        m_sm_pdf,
        "enviarComprobanteAnuladoPDF(orden, comprobanteAnuladoPDF)",
        kind="async",
        label_x=(x_s + x_smtp) / 2.0,
    )
    d.seq_message(x_s - 6, x_adm, m_adm_ok, "reembolsoProcesado(comprobanteEnviado)", kind="return")

    d.seq_message(x_mp, x_s + 6, m_mp_er, "errorReembolso", kind="return")
    d.seq_note_right(x_s, note_er_y, "Rollback íntegro sin alterar orden ni inventario", gap=18.0, min_width=290)
    d.seq_message(x_s - 6, x_adm, m_adm_er, "errorPasarelaReembolso", kind="return")

    out_path = OUT_DIR / "05e-dss-reembolso.svg"
    d.save(str(out_path))
    return out_path


def generar_05f_dss_gestion_ordenes() -> Path:
    d = LarmanDiagram(
        title="DSS-04 — Gestión Administrativa de Órdenes (CU-05 / CO-04, CO-07 y CO-13)",
        subtitle="Diagrama de Secuencia del Sistema (Caja Negra) — Subflujos A–F: estados, comprobantes PDF, reenvío SMTP y eliminación segura",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_adm, x_s, x_smtp = 130.0, 560.0, 990.0
    top_y = 92.0

    # ---- Subflujo A ----
    optA_y = 212.0
    mA_req = optA_y + 56.0        # 268
    altA_y = mA_req + 22.0        # 290
    mA_1 = altA_y + 56.0          # 346
    divA_2 = mA_1 + 24.0          # 370
    nA_2 = divA_2 + 34.0          # 404
    mA_2 = nA_2 + 66.0            # 470
    divA_3 = mA_2 + 24.0          # 494
    mA_3 = divA_3 + 56.0          # 550
    altA_end = mA_3 + 24.0        # 574
    optA_end = altA_end + 18.0    # 592

    # ---- Subflujo B ----
    optB_y = optA_end + 22.0      # 614
    mB_req = optB_y + 56.0        # 670
    altB_y = mB_req + 22.0        # 692
    mB_1 = altB_y + 56.0          # 748
    divB_2 = mB_1 + 24.0          # 772
    mB_2 = divB_2 + 56.0          # 828
    altB_end = mB_2 + 24.0        # 852
    optB_end = altB_end + 18.0    # 870

    # ---- Subflujo C ----
    optC_y = optB_end + 22.0      # 892
    mC_req = optC_y + 56.0        # 948
    mC_ret = mC_req + 42.0        # 990
    optC_end = mC_ret + 24.0      # 1014

    # ---- Subflujo D ----
    optD_y = optC_end + 22.0      # 1036
    mD_req = optD_y + 56.0        # 1092
    mD_ret = mD_req + 42.0        # 1134
    optD_end = mD_ret + 24.0      # 1158

    # ---- Subflujo E ----
    optE_y = optD_end + 22.0      # 1180
    mE_req = optE_y + 56.0        # 1236
    altE_y = mE_req + 22.0        # 1258
    nE_1 = altE_y + 34.0          # 1292
    mE_1 = nE_1 + 66.0            # 1358
    divE_2 = mE_1 + 24.0          # 1382
    nE_2 = divE_2 + 34.0          # 1416
    mE_2 = nE_2 + 66.0            # 1482
    divE_3 = mE_2 + 24.0          # 1506
    mE_3 = divE_3 + 56.0          # 1562
    altE_end = mE_3 + 24.0        # 1586
    optE_end = altE_end + 18.0    # 1604

    # ---- Subflujo F ----
    optF_y = optE_end + 22.0      # 1626
    mF_req = optF_y + 56.0        # 1682
    mF_sm = mF_req + 42.0         # 1724
    mF_ok = mF_sm + 40.0          # 1764
    mF_ret = mF_ok + 42.0         # 1806
    optF_end = mF_ret + 24.0      # 1830
    bot_y = optF_end + 28.0       # 1858

    d.seq_lifeline(x_adm, top_y, bot_y, "Administrador", is_actor=True)
    d.seq_lifeline(x_s, top_y + 18, bot_y, ":Sistema ElectroStore", underlined=True, min_width=195)
    d.seq_lifeline(x_smtp, top_y, bot_y, ["Servicio de Correo", "SMTP"], stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)

    # Subflujo A
    d.seq_frame(25, optA_y, 1060, optA_end - optA_y, "opt", guard="Subflujo A — Actualizar estado comercial")
    d.seq_activation(x_s, mA_req - 4, altA_end - 8)
    d.seq_message(x_adm, x_s - 6, mA_req, "actualizarEstadoOrden(ordenId, nuevoEstado)", kind="sync")
    d.seq_frame(
        45,
        altA_y,
        1020,
        altA_end - altA_y,
        "alt",
        guard="Transición válida (pendiente->pagado, pagado->enviado, enviado->entregado)",
        dividers=[
            (divA_2, "Transición pendiente -> cancelado"),
            (divA_3, "Transición prohibida u orden inexistente"),
        ],
    )
    d.seq_message(x_s - 6, x_adm, mA_1, "ordenActualizada", kind="return")
    d.seq_note_right(x_s, nA_2, "Restituye stock reservado y limpia estado logístico", gap=18.0, min_width=300)
    d.seq_message(x_s - 6, x_adm, mA_2, "ordenCancelada", kind="return")
    d.seq_message(x_s - 6, x_adm, mA_3, "rechazoTransicion", kind="return")

    # Subflujo B
    d.seq_frame(25, optB_y, 1060, optB_end - optB_y, "opt", guard="Subflujo B — Actualizar estado logístico")
    d.seq_activation(x_s, mB_req - 4, altB_end - 8)
    d.seq_message(x_adm, x_s - 6, mB_req, "actualizarEstadoEnvio(ordenId, nuevoEstadoEnvio)", kind="sync")
    d.seq_frame(
        45,
        altB_y,
        1020,
        altB_end - altB_y,
        "alt",
        guard="Orden en estado pagado o enviado y valor válido",
        dividers=[(divB_2, "Orden no elegible o valor inválido")],
    )
    d.seq_message(x_s - 6, x_adm, mB_1, "estadoLogisticoActualizado", kind="return")
    d.seq_message(x_s - 6, x_adm, mB_2, "rechazoGestionLogistica", kind="return")

    # Subflujo C
    d.seq_frame(25, optC_y, 1060, optC_end - optC_y, "opt", guard="Subflujo C — Descargar comprobante de compra PDF (CO-13 / RN-18)")
    d.seq_activation(x_s, mC_req - 4, mC_ret + 4)
    d.seq_message(x_adm, x_s - 6, mC_req, "generarComprobantePDF(ordenId, canal=admin)", kind="sync")
    d.seq_message(x_s - 6, x_adm, mC_ret, "documentoComprobanteA4PDF (ARS + Ley 27.743)", kind="return")

    # Subflujo D
    d.seq_frame(25, optD_y, 1060, optD_end - optD_y, "opt", guard="Subflujo D — Emitir etiqueta térmica de envío (100x150 mm)")
    d.seq_activation(x_s, mD_req - 4, mD_ret + 4)
    d.seq_message(x_adm, x_s - 6, mD_req, "emitirEtiquetaEnvioPDF(ordenId)", kind="sync")
    d.seq_message(x_s - 6, x_adm, mD_ret, "documentoEtiquetaTermica100x150PDF", kind="return")

    # Subflujo E
    d.seq_frame(25, optE_y, 1060, optE_end - optE_y, "opt", guard="Subflujo E — Eliminar orden físicamente (CO-07)")
    d.seq_activation(x_s, mE_req - 4, altE_end - 8)
    d.seq_message(x_adm, x_s - 6, mE_req, "eliminarOrden(ordenId)", kind="sync")
    d.seq_frame(
        45,
        altE_y,
        1020,
        altE_end - altE_y,
        "alt",
        guard="Orden en estado pendiente",
        dividers=[
            (divE_2, "Orden en estado cancelado"),
            (divE_3, "Orden en estado pagado, enviado, entregado o reembolsado"),
        ],
    )
    d.seq_note_right(x_s, nE_1, "Restituye stock atómicamente y destruye orden e ítems", gap=18.0, min_width=315)
    d.seq_message(x_s - 6, x_adm, mE_1, "eliminacionConfirmada", kind="return")

    d.seq_note_right(x_s, nE_2, "Destruye orden e ítems sin volver a sumar stock", gap=18.0, min_width=300)
    d.seq_message(x_s - 6, x_adm, mE_2, "eliminacionConfirmada", kind="return")

    d.seq_message(x_s - 6, x_adm, mE_3, "rechazoEstadoNoEliminable", kind="return")

    # Subflujo F
    d.seq_frame(25, optF_y, 1060, optF_end - optF_y, "opt", guard="Subflujo F — Reenviar comprobante PDF por correo (CO-13 / RN-18)")
    d.seq_activation(x_s, mF_req - 4, mF_ret + 4)
    d.seq_message(x_adm, x_s - 6, mF_req, "reenviarComprobantePDF(ordenId)", kind="sync")
    d.seq_message(x_s + 6, x_smtp, mF_sm, "enviarComprobantePDF(orden, comprobanteA4PDF)", kind="sync")
    d.seq_message(x_smtp, x_s + 6, mF_ok, "confirmacionEnvio", kind="return")
    d.seq_message(x_s - 6, x_adm, mF_ret, "comprobanteReenviado", kind="return")

    out_path = OUT_DIR / "05f-dss-gestion-ordenes.svg"
    d.save(str(out_path))
    return out_path


def generar_05g_dss_importar_excel() -> Path:
    d = LarmanDiagram(
        title="DSS-05 — Importación Masiva Excel Multi-Imagen y Especificaciones (CU-04 Subflujo F / CO-15)",
        subtitle="Diagrama de Secuencia del Sistema (Caja Negra) — Savepoint por fila, upsert, IVA/cuotas/specs y hasta 6 URLs sin duplicados",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_adm, x_s = 140.0, 580.0
    top_y = 92.0

    m_req = 220.0
    alt1_y = m_req + 22.0             # 242
    m_rej = alt1_y + 56.0             # 298
    div_ok = m_rej + 24.0             # 322

    loop_y = div_ok + 34.0            # 356
    alt2_y = loop_y + 34.0            # 390
    n_ok1 = alt2_y + 36.0             # 426 (2 lines ~ 52)
    n_ok2 = n_ok1 + 66.0              # 492 (1 line ~ 36)
    div_row_err = n_ok2 + 54.0        # 546
    n_err = div_row_err + 36.0        # 582
    alt2_end = n_err + 58.0           # 640
    loop_end = alt2_end + 18.0        # 658

    n_com = loop_end + 18.0           # 676
    m_res = n_com + 66.0              # 742
    alt1_end = m_res + 24.0           # 766
    bot_y = alt1_end + 28.0           # 794

    d.seq_lifeline(x_adm, top_y, bot_y, "Administrador", is_actor=True)
    d.seq_lifeline(x_s, top_y + 18, bot_y, ":Sistema ElectroStore", underlined=True, min_width=195)

    d.seq_activation(x_s, m_req - 4, alt1_end - 8)
    d.seq_message(x_adm, x_s - 6, m_req, "importarCatalogoExcel(archivoXlsx)", kind="sync")

    d.seq_frame(
        25,
        alt1_y,
        1040,
        alt1_end - alt1_y,
        "alt",
        guard="Credencial inválida, archivo no .xlsx, vacío o sin columnas nombre / precio",
        dividers=[(div_ok, "Archivo válido")],
    )
    d.seq_message(x_s - 6, x_adm, m_rej, "rechazoValidacionArchivo", kind="return")

    d.seq_frame(
        45,
        loop_y,
        1000,
        loop_end - loop_y,
        "loop",
        guard="Para cada fila de la planilla (savepoint independiente)",
    )
    d.seq_frame(
        65,
        alt2_y,
        960,
        alt2_end - alt2_y,
        "alt",
        guard="Datos válidos (precio/stock >= 0, IVA, cuotas, specs, URLs http/https)",
        dividers=[(div_row_err, "Error de validación en la fila")],
    )
    d.seq_note_right(
        x_s,
        n_ok1,
        [
            "Resuelve/crea categoría; extrae hasta 6 URLs",
            "(separadas por | o salto de línea + imagen_url_2..6) sin duplicados",
        ],
        gap=18.0,
        min_width=405,
    )
    d.seq_note_right(
        x_s,
        n_ok2,
        "Crea producto nuevo o actualiza producto activo homónimo (upsert)",
        gap=18.0,
        min_width=405,
    )
    d.seq_note_right(
        x_s,
        n_err,
        "Revierte únicamente esa fila y registra {fila, nombre, error}",
        gap=18.0,
        min_width=385,
    )

    d.seq_note_right(x_s, n_com, "Confirma filas válidas (COMMIT global)", gap=18.0, min_width=270)
    d.seq_message(
        x_s - 6,
        x_adm,
        m_res,
        ["resumenImportacion(totalFilas, creados,", "actualizados, errores, detalleErrores)"],
        kind="return",
    )

    out_path = OUT_DIR / "05g-dss-importar-excel.svg"
    d.save(str(out_path))
    return out_path


def generar_05h_dss_ficha_producto() -> Path:
    d = LarmanDiagram(
        title="DSS-06 — Carga de Ficha de Producto (PDP), Open Graph y Compartir (CU-08)",
        subtitle="Diagrama de Secuencia del Sistema (Caja Negra) — Galería ordenada 0..6, Ley 27.743, Open Graph SSR, envío y relacionados",
        margin=42.0,
    )
    d.add_header(0, 0)

    x_cli, x_s, x_and = 120.0, 520.0, 940.0
    top_y = 92.0

    m_req = 220.0
    alt_y = m_req + 22.0              # 242
    m_404 = alt_y + 56.0              # 298
    div_ok = m_404 + 24.0             # 322

    n_og = div_ok + 36.0              # 358 (2 lines ~ 52)
    m_det = n_og + 76.0               # 434

    opt1_y = m_det + 22.0             # 456
    m_e1 = opt1_y + 56.0              # 512
    m_e2 = m_e1 + 40.0                # 552
    m_e3 = m_e2 + 40.0                # 592
    m_e4 = m_e3 + 40.0                # 632
    opt1_end = m_e4 + 24.0            # 656

    opt2_y = opt1_end + 20.0          # 676
    m_r1 = opt2_y + 56.0              # 732
    m_r2 = m_r1 + 42.0                # 774
    opt2_end = m_r2 + 24.0            # 798

    alt_end = opt2_end + 18.0         # 816
    bot_y = alt_end + 28.0            # 844

    d.seq_lifeline(x_cli, top_y, bot_y, "Cliente", is_actor=True)
    d.seq_lifeline(x_s, top_y + 18, bot_y, ":Sistema ElectroStore", underlined=True, min_width=195)
    d.seq_lifeline(x_and, top_y + 12, bot_y, "Andreani", stereotype="«actor»", underlined=False, header_fill=COLOR_SURFACE)

    d.seq_activation(x_s, m_req - 4, m_det + 6)
    d.seq_message(x_cli, x_s - 6, m_req, "consultarFichaProducto(productoId)", kind="sync")

    d.seq_frame(
        25,
        alt_y,
        1015,
        alt_end - alt_y,
        "alt",
        guard="Producto inexistente o dado de baja lógica (activo = false)",
        dividers=[(div_ok, "Producto activo")],
    )
    d.seq_message(x_s - 6, x_cli, m_404, "productoNoEncontrado", kind="return")

    d.seq_note_right(
        x_s,
        n_og,
        [
            "Emite metadatos Open Graph SSR (foto índice 0, nombre,",
            "precio ARS) y deriva precioSinImpuestos (Ley 27.743)",
        ],
        gap=18.0,
        min_width=365,
    )
    d.seq_message(
        x_s - 6,
        x_cli,
        m_det,
        ["detalleProducto(datos, galeriaOrdenada0a6,", "especificacionesTecnicas, cuotas, iva)"],
        kind="return",
    )

    d.seq_frame(45, opt1_y, 975, opt1_end - opt1_y, "opt", guard="Estimar costo de envío desde la ficha")
    d.seq_activation(x_s, m_e1 - 4, m_e4 + 4)
    d.seq_message(x_cli, x_s - 6, m_e1, "cotizarEnvio(codigoPostal, peso, valor)", kind="sync")
    d.seq_message(x_s + 6, x_and, m_e2, "solicitarTarifa(codigoPostal, peso, valor)", kind="sync")
    d.seq_message(x_and, x_s + 6, m_e3, "tarifaEstimada(costoEnvio, plazoEstimadoDias)", kind="return")
    d.seq_message(x_s - 6, x_cli, m_e4, "cotizacionEnvio", kind="return")

    d.seq_frame(45, opt2_y, 575, opt2_end - opt2_y, "opt", guard="Cargar productos relacionados")
    d.seq_activation(x_s, m_r1 - 4, m_r2 + 4)
    d.seq_message(x_cli, x_s - 6, m_r1, "consultarCatalogo(categoriaId, excluyendoActual)", kind="sync")
    d.seq_message(x_s - 6, x_cli, m_r2, "productosRelacionados (hasta 4 activos con stock > 0)", kind="return")

    out_path = OUT_DIR / "05h-dss-ficha-producto.svg"
    d.save(str(out_path))
    return out_path


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    _verificar_operaciones_dss()

    generadores = [
        generar_05a_dss_checkout,
        generar_05b_dss_webhook_pago,
        generar_05c_dss_ttl_expiracion,
        generar_05d_dss_monitoreo_stock,
        generar_05e_dss_reembolso,
        generar_05f_dss_gestion_ordenes,
        generar_05g_dss_importar_excel,
        generar_05h_dss_ficha_producto,
    ]
    for fn in generadores:
        out_path = fn()
        size_kb = out_path.stat().st_size / 1024.0
        print(f"Generado: {out_path.relative_to(REPO_ROOT)} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
