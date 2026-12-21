# 08 — Modelo de Análisis (BCE — Boundary, Control, Entity) — ElectroStore

> **Metodología:** Proceso Unificado (Ivar Jacobson / RUP) en armonía con **Craig Larman** (*Applying UML and Patterns*) y Spec-Driven Development (SDD).  
> **Nota metodológica:** Aunque Craig Larman trata el **Modelo de Análisis (BCE)** como un artefacto opcional —permitiendo pasar directamente del Modelo de Dominio ([01-modelo-dominio.md](./01-modelo-dominio.md)), los Casos de Uso ([02-casos-de-uso.md](./02-casos-de-uso.md)) y los Contratos ([03-contratos-operacion.md](./03-contratos-operacion.md)) hacia el Diseño de Objetos con patrones GRASP ([07-diseno-interacciones-y-grasp.md](./07-diseno-interacciones-y-grasp.md))—, se incorpora este documento para completar el puente formal **Análisis → Diseño** del Proceso Unificado.
>
> **Reglas de integridad BCE aplicadas en las Secciones 1 y 2:**
> - **Ningún actor** se comunica directamente con una clase `«control»` ni con una clase `«entity»`: toda interacción externa entra y sale a través de una clase `«boundary»`.
> - **Ninguna clase `«boundary»`** accede directamente a una clase `«entity»`: toda lectura, mutación o regla de negocio pasa obligatoriamente por una clase `«control»`.
> - **Nivel estrictamente conceptual:** las Secciones 1 y 2 omiten tipos SQL, códigos HTTP, nombres de librerías, cabeceras técnicas o detalles de transporte; la correspondencia con la arquitectura de software vive en la Sección 3.

---

## 1. Diagrama de Clases de Análisis (BCE)

El siguiente diagrama organiza las responsabilidades del sistema ElectroStore en los tres estereotipos de análisis del Proceso Unificado:

- **Fronteras (`«boundary»`):** encapsulan la comunicación con actores humanos y sistemas externos (`IU_TiendaYCheckout`, `IU_PanelAdmin`, `InterfazMercadoPago`, `InterfazAndreani`, `InterfazGeoref`, `InterfazSMTP`, `TemporizadorSistema`).
- **Controles (`«control»`):** coordinan la secuencia y las reglas de cada caso de uso (`ControlCheckout`, `ControlWebhookPago`, `ControlExpiracionOrdenes`, `ControlCatalogo`, `ControlGestionOrdenes`, `ControlMetricas`, `ControlReembolso`, `ControlMonitoreoStock`).
- **Entidades (`«entity»`):** representan los conceptos persistentes del negocio heredados de [01-modelo-dominio.md](./01-modelo-dominio.md) (`Categoria`, `Producto`, `ImagenProducto`, `BannerPromocional`, `Cliente`, `Orden`, `ItemOrden`, `Envio`, `DireccionEntrega`, `Pago`).

```mermaid
flowchart LR
    %% Actores (izquierda y derecha)
    subgraph ACT_PRIM["Actores Primarios"]
        CLI([Cliente])
        ADM([Administrador])
        TMP([Temporizador / Sistema])
    end

    %% Fronteras (Boundary)
    subgraph BOUNDARY["«boundary» Fronteras"]
        B_TIENDA["«boundary»\nIU_TiendaYCheckout"]
        B_ADMIN["«boundary»\nIU_PanelAdmin"]
        B_TEMP["«boundary»\nTemporizadorSistema"]
        B_MP["«boundary»\nInterfazMercadoPago"]
        B_AND["«boundary»\nInterfazAndreani"]
        B_GEO["«boundary»\nInterfazGeoref"]
        B_SMTP["«boundary»\nInterfazSMTP"]
    end

    %% Controles (Control)
    subgraph CONTROL["«control» Controles de Casos de Uso"]
        C_CHK["«control»\nControlCheckout"]
        C_WH["«control»\nControlWebhookPago"]
        C_EXP["«control»\nControlExpiracionOrdenes"]
        C_CAT["«control»\nControlCatalogo"]
        C_MET["«control»\nControlMetricas"]
        C_ORD["«control»\nControlGestionOrdenes"]
        C_REM["«control»\nControlReembolso"]
        C_STK["«control»\nControlMonitoreoStock"]
    end

    %% Entidades (Entity)
    subgraph ENTITY["«entity» Entidades del Dominio"]
        E_CAT["«entity»\nCategoria"]
        E_PROD["«entity»\nProducto"]
        E_IMG["«entity»\nImagenProducto"]
        E_BAN["«entity»\nBannerPromocional"]
        E_CLI["«entity»\nCliente"]
        E_ORD["«entity»\nOrden"]
        E_ITEM["«entity»\nItemOrden"]
        E_ENV["«entity»\nEnvio"]
        E_DIR["«entity»\nDireccionEntrega"]
        E_PAG["«entity»\nPago"]
    end

    %% Actores externos / secundarios
    subgraph ACT_SEC["Actores Externos / Secundarios"]
        MP([Mercado Pago])
        AND([Andreani])
        GEO([API Georef])
        SMTP([Servicio SMTP])
    end

    %% Regla BCE: Actores <-> Boundary exclusivamente
    CLI <--> B_TIENDA
    ADM <--> B_ADMIN
    TMP --> B_TEMP
    B_MP <--> MP
    B_AND <--> AND
    B_GEO <--> GEO
    B_SMTP <--> SMTP

    %% Regla BCE: Boundary <-> Control
    B_TIENDA <--> C_CHK
    B_TIENDA <--> C_CAT
    B_ADMIN <--> C_CAT
    B_ADMIN <--> C_MET
    B_ADMIN <--> C_ORD
    B_ADMIN <--> C_REM
    B_TEMP --> C_EXP
    B_TEMP --> C_STK

    C_CHK <--> B_GEO
    C_CHK <--> B_AND
    C_CHK <--> B_MP
    C_WH <--> B_MP
    C_WH --> B_SMTP
    C_ORD --> B_SMTP
    C_REM <--> B_MP
    C_REM --> B_SMTP
    C_STK --> B_SMTP

    %% Colaboración entre Controles
    C_WH --> C_STK

    %% Regla BCE: Control <-> Entity exclusivamente
    C_CHK --> E_PROD
    C_CHK --> E_CLI
    C_CHK --> E_ORD
    C_CHK --> E_ITEM
    C_CHK --> E_ENV
    C_CHK --> E_DIR
    C_CHK --> E_PAG

    C_WH --> E_ORD
    C_WH --> E_ITEM
    C_WH --> E_PAG
    C_WH --> E_ENV
    C_WH --> E_PROD

    C_EXP --> E_ORD
    C_EXP --> E_ITEM
    C_EXP --> E_ENV
    C_EXP --> E_PROD

    C_CAT --> E_CAT
    C_CAT --> E_PROD
    C_CAT --> E_IMG
    C_CAT --> E_BAN

    C_MET --> E_ORD
    C_MET --> E_ITEM
    C_MET --> E_PROD

    C_ORD --> E_ORD
    C_ORD --> E_ITEM
    C_ORD --> E_ENV
    C_ORD --> E_DIR
    C_ORD --> E_PROD
    C_ORD --> E_CLI

    C_REM --> E_ORD
    C_REM --> E_ITEM
    C_REM --> E_PAG
    C_REM --> E_ENV
    C_REM --> E_PROD

    C_STK --> E_PROD

    %% Relaciones estructurales entre Entidades (consistentes con 01-modelo-dominio.md)
    E_CAT --- E_PROD
    E_PROD --- E_IMG
    E_CLI --- E_ORD
    E_ORD --- E_ITEM
    E_ITEM --- E_PROD
    E_ORD --- E_ENV
    E_ENV --- E_DIR
    E_ORD --- E_PAG
```

### Catálogo de responsabilidades BCE

| Estereotipo | Clase de Análisis | Responsabilidad conceptual |
| :--- | :--- | :--- |
| `«boundary»` | `IU_TiendaYCheckout` | Presenta el catálogo público (banners promocionales, filtros facetados, favoritos, Precio sin Impuestos Nacionales), la Ficha de Producto modular (galería multi-imagen, compartir en redes con Open Graph, especificaciones destacadas/acordeones), captura los datos de compra y entrega, solicita cotización de envío, redirige al cobro, muestra el estado mínimo de la orden y permite descargar el comprobante PDF firmado. |
| `«boundary»` | `IU_PanelAdmin` | Permite al administrador operar el catálogo (imágenes locales/URL hasta 6, alícuota IVA, cuotas, editor de especificaciones técnicas), los banners promocionales, las categorías con deshacer (`Ctrl+Z`), la importación masiva `.xlsx`, las órdenes, el ciclo logístico, la emisión/reenvío de comprobantes PDF, los reembolsos y las métricas de ventas. |
| `«boundary»` | `InterfazMercadoPago` | Envía solicitudes de cobro y reembolso a Mercado Pago, recibe notificaciones asíncronas verificando su autenticidad y consulta el estado oficial del cobro. |
| `«boundary»` | `InterfazAndreani` | Solicita y traduce la cotización oficial de costo y plazo estimado de envío a domicilio. |
| `«boundary»` | `InterfazGeoref` | Consulta provincias y localidades normalizadas para asistir la captura del domicilio de entrega. |
| `«boundary»` | `InterfazSMTP` | Despacha alertas por correo electrónico (nueva venta, stock bajo, stock agotado, reporte diario consolidado) y comprobantes PDF adjuntos (pago confirmado, reembolso anulado y reenvío manual). |
| `«boundary»` | `TemporizadorSistema` | Recibe los disparos periódicos del reloj del sistema (cada 5 minutos y diariamente a las 08:00) y activa los controles programados. |
| `«control»` | `ControlCheckout` | Orquesta el proceso de compra (`CU-01`): controla idempotencia, cotiza envío, reserva stock atómicamente, crea la orden pendiente, emite `comprobanteToken` y solicita el cobro. |
| `«control»` | `ControlWebhookPago` | Concilia notificaciones de pago (`CU-02`): valida consistencia, confirma pagos aprobados (despachando comprobante PDF al cliente), restituye stock ante rechazos/contracargos (enviando comprobante anulado si aplica) o dispara reembolsos automáticos por conflicto. |
| `«control»` | `ControlExpiracionOrdenes` | Detecta órdenes pendientes que excedieron la vigencia de 30 minutos (`CU-03`), las cancela y restituye su stock reservado. |
| `«control»` | `ControlCatalogo` | Administra productos, categorías, galería ordenada de imágenes (`0..6`), especificaciones técnicas, alícuota IVA, cuotas, banners promocionales, importación masiva `.xlsx` y filtrado facetado público (`CU-04`, `CU-08`). |
| `«control»` | `ControlGestionOrdenes` | Gestiona transiciones comerciales, ciclo logístico, emisión y reenvío de comprobantes PDF A4 con desglose Ley 27.743 (`CO-13`), etiquetas térmicas y eliminación física con compensación condicional (`CU-05`). |
| `«control»` | `ControlMetricas` | Calcula ingresos diarios y productos más vendidos sobre órdenes confirmadas (`CU-09`). |
| `«control»` | `ControlReembolso` | Valida elegibilidad de reembolso administrativo (`CU-06`), solicita devolución en la pasarela, limpia estado logístico, restituye el stock y despacha el comprobante PDF `ANULADO - REEMBOLSADO` post-confirmación. |
| `«control»` | `ControlMonitoreoStock` | Evalúa los umbrales oficiales (`stock < 5` bajo y `stock == 0` agotado) tanto de forma reactiva tras cada venta confirmada como en el barrido diario (`CU-07`). |
| `«entity»` | `Categoria`, `Producto`, `ImagenProducto`, `BannerPromocional`, `Cliente`, `Orden`, `ItemOrden`, `Envio`, `DireccionEntrega`, `Pago` | Mantienen el estado de negocio e invariantes definidos en [01-modelo-dominio.md](./01-modelo-dominio.md) y [04-estados-y-reglas.md](./04-estados-y-reglas.md). |

---

## 2. Realizaciones de Casos de Uso en Análisis (Nivel Conceptual / BCE)

Cada realización detalla cómo colaboran las instancias `«boundary»`, `«control»` y `«entity»` para cumplir los casos de uso críticos sin introducir detalles de infraestructura.

---

### 2.1 RCA-01 — Checkout y Reserva de Stock (`CU-01`)

Modela la colaboración entre el `Cliente`, las fronteras (`IU_TiendaYCheckout`, `InterfazGeoref`, `InterfazAndreani`, `InterfazMercadoPago`), `ControlCheckout` y las entidades de inventario, cliente y orden.

```mermaid
sequenceDiagram
    actor CLI as Cliente
    participant IU as «boundary» IU_TiendaYCheckout
    participant CC as «control» ControlCheckout
    participant GEO as «boundary» InterfazGeoref
    participant AND as «boundary» InterfazAndreani
    participant PROD as «entity» Producto
    participant CLIE as «entity» Cliente
    participant ORD as «entity» Orden
    participant MP as «boundary» InterfazMercadoPago

    opt Consulta de domicilio y cotización previa
        CLI->>IU: seleccionarUbicacionYEnvio(provincia, localidad, codigoPostal)
        IU->>CC: consultarUbicacionYCotizacion(provincia, codigoPostal)
        CC->>GEO: obtenerLocalidades(provincia)
        GEO-->>CC: localidadesNormalizadas
        CC->>AND: cotizarEnvio(codigoPostal, peso, valor)
        AND-->>CC: cotizacionEnvio(costo, plazoDias)
        CC-->>IU: detalleUbicacionYCosto
        IU-->>CLI: mostrarCostoYPlazo
    end

    CLI->>IU: confirmarCompra(items, modalidadEnvio, direccion, datosCliente, claveIdempotencia)
    IU->>CC: procesarCompra(items, modalidadEnvio, direccion, datosCliente, claveIdempotencia)
    CC->>ORD: buscarPorClaveIdempotencia(claveIdempotencia)
    ORD-->>CC: ordenExistente o ninguna

    alt Orden existente con cobro vigente
        CC-->>IU: retornarEnlaceCobro(ordenExistente, comprobanteToken)
        IU-->>CLI: redirigirAPasarela(enlacePago)
    else Orden existente en estado no pendiente
        CC-->>IU: rechazoPorConflictoDeEstado
        IU-->>CLI: informarConflictoDeSolicitud
    else Orden nueva o reanudación válida en pendiente
        opt Orden nueva con envío a domicilio
            CC->>AND: cotizarEnvioOficial(codigoPostal)
            AND-->>CC: costoEnvioOficial
        end

        opt Orden nueva (reserva atómica de inventario)
            CC->>PROD: validarVigenciaYDescontarStock(items)
            alt Productos vigentes y stock suficiente
                PROD-->>CC: stockReservadoYPreciosVigentes
                opt Cliente identificado por correo
                    CC->>CLIE: registrarOActualizarCliente(datosCliente)
                    CLIE-->>CC: clienteAsociado
                end
                CC->>ORD: crearOrdenPendienteConDetalle(cliente, items, envio, pago)
                ORD-->>CC: ordenPendiente (vigencia 30 min)
            else Producto inactivo o stock insuficiente
                PROD-->>CC: errorDisponibilidad
                Note over CC,ORD: Se revierte toda la operación sin alterar el stock
                CC-->>IU: rechazoDisponibilidad
                IU-->>CLI: informarFaltaDeStock
            end
        end

        opt Orden pendiente confirmada o reanudada
            CC->>MP: solicitarCobroExterno(ordenPendiente, vigencia30Min)
            alt Cobro externo generado
                MP-->>CC: enlaceCobro
                CC->>ORD: registrarEnlaceCobro(enlaceCobro)
                ORD-->>CC: confirmado
                CC-->>IU: compraIniciada(ordenId, enlaceCobro, comprobanteToken)
                IU-->>CLI: redirigirAPasarela(enlaceCobro)
            else Pasarela temporalmente no disponible
                MP-->>CC: errorTemporalPasarela
                Note over CC,ORD: Conserva la reserva para reintento idempotente o vencimiento a 30 min
                CC-->>IU: errorTemporalReintentable
                IU-->>CLI: informarReintentoDisponible
            end
        end
    end
```

---

### 2.2 RCA-02 — Procesamiento de Webhook y Alertas de Stock `< 5` / `== 0` (`CU-02` y `CU-07`)

Modela la conciliación asíncrona de un pago notificado por `Mercado Pago` y la colaboración entre `ControlWebhookPago` y `ControlMonitoreoStock` para emitir alertas cuando el stock resultante queda estrictamente por debajo de 5 unidades o alcanza 0.

```mermaid
sequenceDiagram
    actor MP_ACT as Mercado Pago
    participant B_MP as «boundary» InterfazMercadoPago
    participant C_WH as «control» ControlWebhookPago
    participant ORD as «entity» Orden
    participant PROD as «entity» Producto
    participant C_STK as «control» ControlMonitoreoStock
    participant B_SMTP as «boundary» InterfazSMTP

    MP_ACT->>B_MP: notificarEventoPago(referenciaPago, firmaAutenticacion)
    B_MP->>C_WH: recibirNotificacionPago(referenciaPago, firmaAutenticacion)

    alt Firma de autenticidad inválida
        C_WH-->>B_MP: rechazoAutenticidad
        B_MP-->>MP_ACT: notificacionRechazada
    else Firma válida
        C_WH->>B_MP: consultarEstadoOficialPago(referenciaPago)
        B_MP->>MP_ACT: obtenerPagoOficial(referenciaPago)
        alt Falla de comunicación con pasarela
            MP_ACT-->>B_MP: errorComunicacion
            B_MP-->>C_WH: errorComunicacion
            C_WH-->>B_MP: errorTemporalParaReintento
            B_MP-->>MP_ACT: solicitarReintentoPosterior
        else Detalle oficial obtenido
            MP_ACT-->>B_MP: datosOficialesPago(ordenId, resultadoPago, montoAbonado)
            B_MP-->>C_WH: detallePago(ordenId, resultadoPago, montoAbonado)
            C_WH->>ORD: obtenerOrdenYDetalle(ordenId)
            ORD-->>C_WH: orden

            alt resultadoPago == aprobado
                alt Orden pendiente y montoAbonado >= montoTotal
                    C_WH->>ORD: confirmarPago(referenciaPago, montoAbonado)
                    ORD-->>C_WH: ordenPagada
                    C_WH-->>B_MP: confirmacionRecepcion
                    B_MP-->>MP_ACT: acuseRecibo

                    C_WH->>C_STK: evaluarUmbralesPostVenta(orden)
                    loop Para cada producto vendido en la orden
                        C_STK->>PROD: consultarStockActual()
                        PROD-->>C_STK: stockActual
                        alt stockActual == 0
                            C_STK->>B_SMTP: enviarAlertaStockAgotado(producto)
                        else 0 < stockActual < 5
                            C_STK->>B_SMTP: enviarAlertaStockBajo(producto, stockActual)
                        end
                    end
                    C_WH->>B_SMTP: enviarAlertaNuevaVenta(orden)
                    C_WH->>B_SMTP: enviarComprobanteClientePDF(orden)
                else Orden ya pagada con la misma referencia
                    C_WH-->>B_MP: confirmacionIdempotente
                    B_MP-->>MP_ACT: acuseRecibo
                else Orden inexistente, cancelada, otro cobro o monto insuficiente
                    C_WH->>B_MP: solicitarReembolsoAutomatico(referenciaPago)
                    B_MP->>MP_ACT: crearReembolso(referenciaPago)
                    alt Reembolso automático aceptado
                        MP_ACT-->>B_MP: reembolsoAprobado
                        B_MP-->>C_WH: reembolsoConfirmado
                        C_WH-->>B_MP: confirmacionRecepcion
                        B_MP-->>MP_ACT: acuseRecibo
                    else Falla al reembolsar automáticamente
                        MP_ACT-->>B_MP: errorReembolso
                        B_MP-->>C_WH: errorReembolso
                        C_WH-->>B_MP: errorTemporalParaReintento
                        B_MP-->>MP_ACT: solicitarReintentoPosterior
                    end
                end
            else resultadoPago en rechazado, cancelado o expirado
                opt Orden continúa pendiente
                    C_WH->>ORD: cancelarPorFalloPago()
                    ORD-->>C_WH: ok
                    C_WH->>PROD: restituirStockReservado(items)
                    PROD-->>C_WH: stockRestituido
                end
                C_WH-->>B_MP: confirmacionRecepcion
                B_MP-->>MP_ACT: acuseRecibo
            else resultadoPago en reembolsado o contracargo
                opt Orden en estado pendiente o pagado
                    C_WH->>ORD: marcarReembolsadaYLimpiarEnvio()
                    ORD-->>C_WH: ok
                    C_WH->>PROD: restituirStockReservado(items)
                    PROD-->>C_WH: stockRestituido
                    C_WH->>B_SMTP: enviarComprobanteAnuladoPDF(orden)
                end
                C_WH-->>B_MP: confirmacionRecepcion
                B_MP-->>MP_ACT: acuseRecibo
            else resultadoPago en proceso o pendiente
                Note over C_WH,ORD: Conserva estado pendiente y reserva de stock
                C_WH-->>B_MP: confirmacionRecepcion
                B_MP-->>MP_ACT: acuseRecibo
            end
        end
    end
```

---

### 2.3 RCA-03a — Expiración Automática por TTL 30 min (`CU-03` / `CO-03`)

Modela el barrido periódico ejecutado cada 5 minutos para cancelar órdenes pendientes vencidas y restituir atómicamente el inventario reservado.

```mermaid
sequenceDiagram
    actor TMP as Temporizador / Sistema
    participant B_TMP as «boundary» TemporizadorSistema
    participant C_EXP as «control» ControlExpiracionOrdenes
    participant ORD as «entity» Orden
    participant PROD as «entity» Producto

    TMP->>B_TMP: disparoPeriodicoCada5Min(instanteActual)
    B_TMP->>C_EXP: liberarOrdenesExpiradas(instanteActual)
    C_EXP->>ORD: buscarPendientesVencidas(antiguedad > 30 min)
    ORD-->>C_EXP: ordenesExpiradas

    loop Para cada orden expirada aún pendiente
        C_EXP->>PROD: restituirStockReservado(items)
        PROD-->>C_EXP: stockRestituido
        C_EXP->>ORD: marcarCanceladaYLimpiarEnvio()
        ORD-->>C_EXP: ordenCancelada
    end

    C_EXP-->>B_TMP: resumenLiberacion(cantidad)
    B_TMP-->>TMP: cicloCompletado
```

---

### 2.4 RCA-03b — Reembolso Administrativo (`CU-06` / `CO-05`)

Modela la devolución total iniciada por el `Administrador`, respetando el orden estricto UML (consulta y retorno de elegibilidad antes del `alt`) y el puente bidireccional entre `InterfazMercadoPago` y el actor externo `Mercado Pago`.

```mermaid
sequenceDiagram
    actor ADM as Administrador
    participant B_ADM as «boundary» IU_PanelAdmin
    participant C_REM as «control» ControlReembolso
    participant ORD as «entity» Orden
    participant PROD as «entity» Producto
    participant B_MP as «boundary» InterfazMercadoPago
    actor MP as Mercado Pago
    participant B_SMTP as «boundary» InterfazSMTP

    ADM->>B_ADM: solicitarReembolso(ordenId)
    B_ADM->>C_REM: procesarReembolso(ordenId)
    C_REM->>ORD: consultarElegibilidadReembolso(ordenId)
    ORD-->>C_REM: datosElegibilidad(estado, referenciaPago, items)

    alt estado == pagado y referenciaPago != null
        C_REM->>B_MP: solicitarDevolucionTotal(referenciaPago)
        B_MP->>MP: crearReembolso(referenciaPago)

        alt Devolución confirmada por pasarela
            MP-->>B_MP: devolucionAprobada
            B_MP-->>C_REM: devolucionConfirmada
            C_REM->>PROD: restituirStockReservado(items)
            PROD-->>C_REM: stockRestituido
            C_REM->>ORD: marcarReembolsadaYLimpiarEnvio()
            ORD-->>C_REM: ordenReembolsada
            opt Cliente con correo (post-commit no bloqueante)
                C_REM->>B_SMTP: enviarComprobanteAnuladoPDF(orden)
                B_SMTP-->>C_REM: resultadoEnvio
            end
            C_REM-->>B_ADM: reembolsoConfirmado(comprobanteEnviado)
            B_ADM-->>ADM: mostrarConfirmacionReembolso
        else Error o rechazo en pasarela
            MP-->>B_MP: errorPasarela
            B_MP-->>C_REM: errorPasarela
            Note over C_REM,ORD: Orden y stock permanecen inalterados
            C_REM-->>B_ADM: errorReembolsoExterno
            B_ADM-->>ADM: informarErrorPasarela
        end
    else Ya reembolsada o no elegible
        C_REM-->>B_ADM: resultadoIdempotenteORechazo
        B_ADM-->>ADM: informarResultado
    end
```

---

### 2.5 RCA-03c — Eliminación Física Administrativa (`CU-05` / `CO-07`)

Modela la depuración física de órdenes descartadas, retornando primero el estado actual de `Orden` antes del `alt` para garantizar restitución de stock únicamente si la orden seguía `pendiente` y evitando doble restitución cuando ya estaba `cancelado`.

```mermaid
sequenceDiagram
    actor ADM as Administrador
    participant B_ADM as «boundary» IU_PanelAdmin
    participant C_ORD as «control» ControlGestionOrdenes
    participant ORD as «entity» Orden
    participant PROD as «entity» Producto

    ADM->>B_ADM: solicitarEliminacionOrden(ordenId)
    B_ADM->>C_ORD: eliminarOrden(ordenId)
    C_ORD->>ORD: consultarEstadoActual(ordenId)
    ORD-->>C_ORD: estadoActual(estado, items)

    alt estado == pendiente
        C_ORD->>PROD: restituirStockReservado(items)
        PROD-->>C_ORD: stockRestituido
        C_ORD->>ORD: eliminarOrdenYComponentes()
        ORD-->>C_ORD: ordenEliminada
        C_ORD-->>B_ADM: eliminacionConfirmada
        B_ADM-->>ADM: informarOrdenEliminada
    else estado == cancelado
        Note over C_ORD,PROD: No vuelve a sumar stock (ya fue restituido al cancelar)
        C_ORD->>ORD: eliminarOrdenYComponentes()
        ORD-->>C_ORD: ordenEliminada
        C_ORD-->>B_ADM: eliminacionConfirmada
        B_ADM-->>ADM: informarOrdenEliminada
    else estado pagado, enviado, entregado o reembolsado
        C_ORD-->>B_ADM: rechazoEstadoNoEliminable
        B_ADM-->>ADM: informarRechazo
    end
```

---

## 3. Matriz de Trazabilidad (Análisis BCE ↔ Diseño Modular `07`)

La siguiente matriz establece el mapeo directo entre cada clase conceptual del Modelo de Análisis (BCE), su contraparte en la arquitectura modular objetivo definida en [07-diseno-interacciones-y-grasp.md](./07-diseno-interacciones-y-grasp.md) y su implementación actual en el repositorio.

### 3.1 Fronteras (`«boundary»`)

| Clase de Análisis (`«boundary»`) | Capa / Componente en Diseño Modular (`07`) | Implementación actual en el repositorio |
| :--- | :--- | :--- |
| `IU_TiendaYCheckout` | Frontend tienda + PDP modular (`ProductGallery`, `ProductShareMenu`, `ProductSpecsAccordion`, `ProductPurchasePanel`, `HeroBannerCarousel`) + `generateMetadata` SSR + `resolveImageUrl` + `routers/catalogo_router.py` + `routers/ordenes_router.py` (rutas públicas de checkout, estado de pago y descarga firmada de comprobante) | [frontend/src/app/](../../frontend/src/app/), [frontend/src/components/pdp/](../../frontend/src/components/pdp/), [frontend/src/components/HeroBannerCarousel.tsx](../../frontend/src/components/HeroBannerCarousel.tsx), [frontend/src/lib/config.ts](../../frontend/src/lib/config.ts) y endpoints públicos de [backend/app/main.py](../../backend/app/main.py) |
| `IU_PanelAdmin` | Frontend panel `/admin` (`AdminBannersTab`, `AdminTechSpecsEditor`, `AdminUndoContext`) + `security/admin_auth.py` + `routers/catalogo_router.py` + `routers/ordenes_router.py` + `routers/metricas_router.py` | [frontend/src/app/admin/](../../frontend/src/app/admin/), [frontend/src/components/AdminBannersTab.tsx](../../frontend/src/components/AdminBannersTab.tsx), [frontend/src/components/AdminTechSpecsEditor.tsx](../../frontend/src/components/AdminTechSpecsEditor.tsx) y rutas protegidas por `X-Admin-Token` en [backend/app/main.py](../../backend/app/main.py) |
| `InterfazMercadoPago` | `routers/webhooks_router.py` + `security/webhook_signature.py` + `gateways/ports.py` (`PasarelaPagoPort`) + `gateways/mercadopago_adapter.py` (`MercadoPagoAdapter`) | [backend/app/security/webhook_signature.py](../../backend/app/security/webhook_signature.py) e integración `mercadopago.SDK` en [backend/app/main.py](../../backend/app/main.py) |
| `InterfazAndreani` | `gateways/ports.py` (`LogisticaPort`) + `gateways/andreani_adapter.py` (`AndreaniRealAdapter` / `AndreaniMockAdapter`) | [backend/app/andreani.py](../../backend/app/andreani.py) |
| `InterfazGeoref` | Adaptador cliente en frontend para normalización geográfica (API Georef Argentina) | Consumo directo desde el flujo de checkout en [frontend/src/app/checkout/page.tsx](../../frontend/src/app/checkout/page.tsx) |
| `InterfazSMTP` | `gateways/ports.py` (`CorreoPort`) + `gateways/fastmail_adapter.py` (`FastMailAdapter`) | Configuración `FastMail` / `ConnectionConfig` en [backend/app/main.py](../../backend/app/main.py) y [backend/verificar_stock.py](../../backend/verificar_stock.py) |
| `TemporizadorSistema` | `scheduler/jobs.py` (`AsyncIOScheduler`: barrido TTL cada 5 min y stock diario 08:00) | Registro `AsyncIOScheduler` en [backend/app/main.py](../../backend/app/main.py) (y script paralelo [backend/verificar_stock.py](../../backend/verificar_stock.py)) |

### 3.2 Controles (`«control»`)

| Clase de Análisis (`«control»`) | Servicios y Patrones en Diseño Modular (`07`) | Implementación actual en el repositorio |
| :--- | :--- | :--- |
| `ControlCheckout` | `services/orden_service.py` (`crearOrden`) + `services/inventario_service.py` (`reservarStock`) | `crear_orden` en [backend/app/main.py](../../backend/app/main.py) |
| `ControlWebhookPago` | `services/pago_service.py` (`procesarNotificacionPago`) + `services/orden_service.py` + `services/inventario_service.py` + `services/notificacion_service.py` | `recibir_webhook_mercadopago` y `cancelar_orden_y_restaurar_stock` en [backend/app/main.py](../../backend/app/main.py) |
| `ControlExpiracionOrdenes` | `scheduler/jobs.py` → `services/orden_service.py` (`liberarOrdenesExpiradas`) + `services/inventario_service.py` (`restituirStock`) | `liberar_ordenes_pendientes_expiradas` en [backend/app/main.py](../../backend/app/main.py) |
| `ControlCatalogo` | `services/catalogo_service.py` (CRUD, galería `0..6`, especificaciones técnicas, IVA/cuotas, banners, borrado lógico, importación `.xlsx` multi-imagen, catálogo público con filtros facetados) | Endpoints de productos, categorías, banners e importación en [backend/app/main.py](../../backend/app/main.py) |
| `ControlGestionOrdenes` | `services/orden_service.py` (`actualizarEstadoOrden`, `actualizarEstadoEnvio`, `eliminarOrden`) + `services/inventario_service.py` (`restituirStock`) + `services/documento_service.py` (`comprobante_pdf.py` + etiquetas `fpdf2`) | `actualizar_estado_orden`, `actualizar_estado_envio`, `eliminar_orden`, reenvío/comprobantes en [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py) y [backend/app/main.py](../../backend/app/main.py) |
| `ControlMetricas` | `routers/metricas_router.py` + servicio/consulta de métricas de ventas sobre `OrdenRepository` | `obtener_metricas` (`GET /api/metricas`) en [backend/app/main.py](../../backend/app/main.py) |
| `ControlReembolso` | `services/pago_service.py` (`procesarReembolso`) + `services/inventario_service.py` (`restituirStock`) | `reembolsar_orden` y `_restaurar_stock_items` en [backend/app/main.py](../../backend/app/main.py) |
| `ControlMonitoreoStock` | `services/inventario_service.py` (`evaluarAlertasPostVenta`, `verificarStockBajo`) + `services/notificacion_service.py` | Alertas reactivas en webhook, tarea diaria en [backend/app/main.py](../../backend/app/main.py) y [backend/verificar_stock.py](../../backend/verificar_stock.py) |

### 3.3 Entidades (`«entity»`)

| Clase de Análisis (`«entity»`) | Modelos y Repositorios en Diseño Modular (`07`) | Implementación actual en el repositorio |
| :--- | :--- | :--- |
| `Categoria` | `models/categoria.py` + `repositories/producto_repository.py` | Modelo `Categoria` en [backend/app/main.py](../../backend/app/main.py) |
| `Producto` | `models/producto.py` + `repositories/producto_repository.py` (bloqueo ordenado `FOR UPDATE`, filtro `activo` y `stock < 5`) | Modelo `Producto` en [backend/app/main.py](../../backend/app/main.py) |
| `ImagenProducto` | `models/imagen_producto.py` + `repositories/producto_repository.py` | Modelo `ProductoImagen` en [backend/app/main.py](../../backend/app/main.py) |
| `BannerPromocional` | `models/banner.py` + `routers/catalogo_router.py` | Modelo `Banner` en [backend/app/main.py](../../backend/app/main.py) |
| `Cliente` | `models/usuario.py` + `repositories/cliente_repository.py` | Modelo `Usuario` en [backend/app/main.py](../../backend/app/main.py) |
| `Orden` | `models/orden.py` + `repositories/orden_repository.py` | Modelo `Orden` en [backend/app/main.py](../../backend/app/main.py) |
| `ItemOrden` | `models/item_orden.py` + `repositories/orden_repository.py` | Modelo `ItemOrden` en [backend/app/main.py](../../backend/app/main.py) |
| `Envio` | Value Object / subestructura embebida en `models/orden.py` (`tipo_envio`, `costo_envio`, `estado_envio`, plazo y proveedor) | Columnas logísticas embebidas en `Orden` en [backend/app/main.py](../../backend/app/main.py) |
| `DireccionEntrega` | Value Object embebido en `models/orden.py` (domicilio normalizado para envíos a domicilio) | Columnas de dirección embebidas en `Orden` en [backend/app/main.py](../../backend/app/main.py) |
| `Pago` | Value Object / datos de liquidación embebidos en `models/orden.py` (`id_pago`, `preferencia_id`, `init_point`, monto y estado de cobro) | Columnas de pago embebidas en `Orden` en [backend/app/main.py](../../backend/app/main.py) |
