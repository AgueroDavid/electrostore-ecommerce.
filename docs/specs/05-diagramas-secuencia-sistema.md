# 05 — Diagramas de Secuencia del Sistema (DSS — Caja Negra)

> **Metodología:** Spec-Driven Development (SDD) — Diagramas de Secuencia del Sistema (DSS) según **Craig Larman** (*Applying UML and Patterns*).  
> **Principio de caja negra:** En todos los diagramas de este documento, `:Sistema ElectroStore` se trata estrictamente como una **caja negra**. No se exponen clases internas, routers, repositorios ni tablas SQL; únicamente se modelan los actores externos, las operaciones del sistema definidas en [03-contratos-operacion.md](./03-contratos-operacion.md) (`CO-01` a `CO-16`) y los retornos observables.

---

## 1. DSS-01 — Procesar Compra y Checkout (`CU-01` / `CO-01`)

Modela el flujo completo de checkout desde la selección de entrega hasta el retorno del cliente tras abonar en Mercado Pago, incluyendo la cotización con Andreani, el reintento idempotente, el rechazo por stock insuficiente y la consulta pública mínima del estado de pago (`RN-04`, `RN-09`, `RN-11`, `RN-14`).

```mermaid
sequenceDiagram
    actor C as Cliente
    participant S as :Sistema ElectroStore
    participant GEO as API Georef
    participant AND as Andreani
    participant MP as Mercado Pago

    opt Modalidad envio_domicilio
        C->>GEO: consultarLocalidades(provincia, textoBusqueda)
        GEO-->>C: sugerenciasLocalidades
        C->>S: cotizarEnvio(codigoPostal, peso, valor)
        S->>AND: solicitarTarifa(codigoPostal, peso, valor)
        AND-->>S: tarifaEstimada(costoEnvio, plazoEstimadoDias)
        S-->>C: cotizacionEnvio
    end

    C->>S: crearOrden(items, tipoEnvio, direccionEntrega, datosCliente, claveIdempotencia)

    alt Limite de tasa superado (mas de 5/min)
        S-->>C: rechazoLimiteTasa
    else Clave de idempotencia ya existente con enlace vigente
        S-->>C: ordenExistente(ordenId, enlacePago, comprobanteToken)
    else Clave de idempotencia existente en orden no pendiente
        S-->>C: rechazoConflictoEstado
    else Clave nueva o reanudacion valida
        opt Modalidad envio_domicilio
            S->>AND: cotizarEnvioOficial(codigoPostal)
            AND-->>S: costoEnvioOficial
        end

        alt Productos vigentes y stock suficiente
            Note over S: Reserva atomica de stock y registro de Orden pendiente (TTL 30 min)
            S->>MP: crearSolicitudCobro(items, costoEnvio, datosPagador, referenciaOrden, expiracion30Min)
            alt Preferencia aceptada por Mercado Pago
                MP-->>S: enlacePago
                S-->>C: ordenCreada(ordenId, enlacePago, comprobanteToken)
            else Falla temporal o rechazo de Mercado Pago
                MP-->>S: errorPasarela
                S-->>C: errorTemporalReintentable(claveIdempotencia)
            end
        else Producto inactivo o stock insuficiente
            Note over S: Rollback integro sin alterar inventario
            S-->>C: rechazoDisponibilidad
        end
    end

    opt Si se obtuvo enlacePago
        C->>MP: completarPago(enlacePago)
        MP-->>C: redireccionRetorno(ordenId, comprobanteToken)
        C->>S: consultarEstadoPago(ordenId)
        S-->>C: estadoResumido(ordenId, estadoComercial, estadoLogistico)
        opt Si estadoComercial es pagado, enviado, entregado o reembolsado
            C->>S: generarComprobantePDF(ordenId, comprobanteToken)
            S-->>C: documentoComprobanteA4PDF (formato ARS + desglose Ley 27.743)
        end
    end
```

---

## 2. DSS-02 — Procesar Webhook de Pago (`CU-02` / `CO-02` y `CU-07`)

Modela la recepción asíncrona del webhook iniciado por Mercado Pago, la validación criptográfica HMAC (`RN-07`), la verificación oficial contra la pasarela, la confirmación idempotente o compensación de stock (`RN-04`, `RN-08`) y el disparo reactivo de alertas por correo (`RN-01`).

```mermaid
sequenceDiagram
    participant MPW as Mercado Pago (Webhook)
    participant S as :Sistema ElectroStore
    participant MPA as Mercado Pago (API)
    participant SMTP as Servicio de Correo SMTP

    MPW->>S: procesarWebhookPago(pagoExternoId, firma, solicitudId)

    alt Firma ausente, invalida o identificador inconsistente
        S-->>MPW: rechazoAutorizacion
    else Firma valida
        S->>MPA: consultarPagoOficial(pagoExternoId)

        alt Error consultando a Mercado Pago
            MPA-->>S: errorComunicacion
            S-->>MPW: errorTemporalParaReintento
        else Pago obtenido correctamente
            MPA-->>S: detallePago(ordenId, estadoPago, montoAbonado)

            alt estadoPago == approved
                alt Orden pendiente y montoAbonado >= montoTotal
                    Note over S: Transicion atomica a pagado sin volver a descontar stock
                    S-->>MPW: confirmacionRecepcion

                    loop Para cada producto de la orden
                        alt stock == 0
                            S->>SMTP: enviarAlertaStockAgotado(producto)
                        else 0 < stock < 5
                            S->>SMTP: enviarAlertaStockBajo(producto, stock)
                        end
                    end
                    S->>SMTP: enviarAlertaNuevaVenta(orden)
                    S->>SMTP: enviarComprobanteClientePDF(orden, comprobanteA4PDF)
                else Orden ya pagada con la misma referencia de pago
                    Note over S: Procesamiento idempotente sin reenviar correos
                    S-->>MPW: confirmacionRecepcion
                else Orden inexistente, cancelada, otro pago o monto insuficiente
                    S->>MPA: solicitarReembolsoAutomatico(pagoExternoId)
                    alt Reembolso automatico exitoso
                        MPA-->>S: reembolsoConfirmado
                        S-->>MPW: confirmacionRecepcion
                    else Falla al reembolsar automaticamente
                        MPA-->>S: errorReembolso
                        S-->>MPW: errorTemporalParaReintento
                    end
                end
            else estadoPago en rejected, cancelled o expired
                Note over S: Si sigue pendiente: cancela orden y restituye stock
                S-->>MPW: confirmacionRecepcion
            else estadoPago en refunded o charged_back
                Note over S: Si pendiente o pagado: marca reembolsado, limpia envio y restituye stock
                S-->>MPW: confirmacionRecepcion
                opt Transicion real concretada hacia reembolsado
                    S->>SMTP: enviarComprobanteAnuladoPDF(orden, pdfAnulado)
                end
            else estadoPago en pending, in_process o authorized
                Note over S: Conserva estado pendiente y reserva de stock
                S-->>MPW: confirmacionRecepcion
            end
        end
    end
```

---

## 3. DSS-03 — Liberación por TTL (`CU-03` / `CO-03`) y Reembolso Administrativo (`CU-06` / `CO-05`)

### 3.1 Liberación de Órdenes Pendientes Expiradas (cada 5 min — `CU-03` / `CO-03`)

```mermaid
sequenceDiagram
    actor SYS as Temporizador / Sistema
    participant S as :Sistema ElectroStore

    Note over SYS,S: Ejecucion periodica cada 5 minutos (TTL 30 min)
    SYS->>S: liberarOrdenesExpiradas(instanteActual)
    loop Para cada orden pendiente con antiguedad mayor a 30 min
        Note over S: Revalida pendiente, restituye stock, marca cancelado y limpia estado logistico
    end
    S-->>SYS: resumenOrdenesLiberadas(cantidad)
```

### 3.2 Barrido Diario de Stock Bajo (08:00 — `CU-07` / `CO-06`)

```mermaid
sequenceDiagram
    actor SYS as Temporizador / Sistema
    participant S as :Sistema ElectroStore
    participant SMTP as Servicio de Correo SMTP

    Note over SYS,S: Barrido global diario a las 08:00 (umbral stock < 5)
    SYS->>S: verificarStockBajo(umbralMinimo = 5)
    opt Existen productos activos con stock < 5 (incluye stock == 0)
        S->>SMTP: enviarReporteConsolidadoStock(productosCriticos)
        SMTP-->>S: confirmacionEnvio
    end
    S-->>SYS: resultadoMonitoreo
```

### 3.3 Reembolso Administrativo (`CU-06` / `CO-05`)

```mermaid
sequenceDiagram
    actor ADM as Administrador
    participant S as :Sistema ElectroStore
    participant MP as Mercado Pago
    participant SMTP as Servicio de Correo SMTP

    ADM->>S: procesarReembolso(ordenId)

    alt Orden ya reembolsada anteriormente
        S-->>ADM: confirmacionIdempotente
    else Orden inexistente, sin pago o en estado distinto de pagado
        S-->>ADM: rechazoConflictoEstado
    else Orden en estado pagado con cobro registrado
        S->>MP: crearReembolsoTotal(referenciaPago)
        alt Reembolso aceptado por Mercado Pago
            MP-->>S: reembolsoConfirmado
            Note over S: Restituye stock, cambia a reembolsado y limpia estado logistico (COMMIT)
            opt Cliente posee email registrado (post-COMMIT no bloqueante)
                S->>SMTP: enviarComprobanteAnuladoPDF(orden, pdfAnulado)
                SMTP-->>S: resultadoEnvio
            end
            S-->>ADM: reembolsoProcesado(comprobanteEnviado)
        else Rechazo o falla de comunicacion con Mercado Pago
            MP-->>S: errorReembolso
            Note over S: Rollback integro sin alterar orden ni inventario
            S-->>ADM: errorPasarelaReembolso
        end
    end
```

---

## 4. DSS-04 — Gestión Administrativa de Órdenes (`CU-05` / `CO-04` y `CO-07`)

Modela las operaciones administrativas sobre el ciclo comercial, el seguimiento logístico, la emisión de documentos PDF y la eliminación física segura de órdenes no concretadas (`RN-04`, `RN-06`, `RN-12`).

```mermaid
sequenceDiagram
    actor ADM as Administrador
    participant S as :Sistema ElectroStore
    participant SMTP as Servicio de Correo SMTP

    opt Subflujo A — Actualizar estado comercial
        ADM->>S: actualizarEstadoOrden(ordenId, nuevoEstado)
        alt Transicion valida (pendiente->pagado, pagado->enviado, enviado->entregado)
            S-->>ADM: ordenActualizada
        else Transicion pendiente -> cancelado
            Note over S: Restituye stock reservado y limpia estado logistico
            S-->>ADM: ordenCancelada
        else Transicion prohibida u orden inexistente
            S-->>ADM: rechazoTransicion
        end
    end

    opt Subflujo B — Actualizar estado logistico
        ADM->>S: actualizarEstadoEnvio(ordenId, nuevoEstadoEnvio)
        alt Orden en estado pagado o enviado y valor valido
            S-->>ADM: estadoLogisticoActualizado
        else Orden no elegible o valor invalido
            S-->>ADM: rechazoGestionLogistica
        end
    end

    opt Subflujo C — Emitir comprobante de compra PDF A4 (formato ARS + Ley 27.743 / RN-18)
        ADM->>S: generarComprobantePDF(ordenId)
        S-->>ADM: documentoComprobanteA4PDF (ARS + Subtotal sin Impuestos + IVA estimado)
    end

    opt Subflujo D — Emitir etiqueta termica de envio (100x150 mm)
        ADM->>S: emitirEtiquetaEnvioPDF(ordenId)
        S-->>ADM: documentoEtiquetaTermica100x150PDF
    end

    opt Subflujo E — Eliminar orden fisicamente
        ADM->>S: eliminarOrden(ordenId)
        alt Orden en estado pendiente
            Note over S: Restituye stock reservado atomicamente y destruye orden e items
            S-->>ADM: eliminacionConfirmada
        else Orden en estado cancelado
            Note over S: Destruye orden e items sin volver a sumar stock
            S-->>ADM: eliminacionConfirmada
        else Orden en estado pagado, enviado, entregado o reembolsado
            S-->>ADM: rechazoEstadoNoEliminable
        end
    end

    opt Subflujo F — Reenviar comprobante PDF por correo
        ADM->>S: reenviarComprobantePDF(ordenId)
        S->>SMTP: enviarComprobanteClientePDF(orden, comprobanteA4PDF)
        SMTP-->>S: confirmacionEnvio
        S-->>ADM: comprobanteReenviado
    end
```

---

## 5. DSS-05 — Importación Masiva Excel Multi-Imagen y Especificaciones (`CU-04` Subflujo F / `CO-15`)

Modela la carga masiva `.xlsx` desde el panel administrativo con validación por fila aislada (*savepoint*), creación o actualización (*upsert*) de productos con alícuota IVA, cuotas, especificaciones técnicas y hasta 6 URLs externas de imagen sin duplicados (`RN-19`, `RN-20`, `RN-21`, `RN-22`).

```mermaid
sequenceDiagram
    actor ADM as Administrador
    participant S as :Sistema ElectroStore

    ADM->>S: importarCatalogoExcel(archivoXlsx)

    alt Credencial invalida, archivo no .xlsx, vacio o sin columnas nombre/precio
        S-->>ADM: rechazoValidacionArchivo
    else Archivo valido
        loop Para cada fila de la planilla (savepoint independiente)
            alt Datos validos (precio/stock >= 0, IVA, cuotas, specs, URLs http/https)
                Note over S: Resuelve o crea categoria; extrae hasta 6 URLs (| o salto de linea + imagen_url_2..6) sin duplicados
                Note over S: Crea producto nuevo o actualiza producto activo homonimo (upsert)
            else Error de validacion en la fila
                Note over S: Revierte unicamente la fila y registra {fila, nombre, error}
            end
        end
        Note over S: Confirma filas validas (COMMIT global)
        S-->>ADM: resumenImportacion(totalFilas, creados, actualizados, errores, detalleErrores)
    end
```

---

## 6. DSS-06 — Carga de Ficha de Producto (PDP), Open Graph y Compartir (`CU-08` / Specs `09`, `14`, `15`)

Modela la consulta de un producto específico por un cliente (o un cliente de mensajería para previsualización social), la obtención de su galería ordenada de hasta 6 imágenes, especificaciones técnicas y precio neto sin impuestos nacionales, la cotización opcional de envío y el descubrimiento de productos relacionados.

```mermaid
sequenceDiagram
    actor C as Cliente
    participant S as :Sistema ElectroStore
    participant AND as Andreani

    C->>S: consultarFichaProducto(productoId)

    alt Producto inexistente o dado de baja logica (activo = false)
        S-->>C: productoNoEncontrado
    else Producto activo
        Note over S: Emite metadatos Open Graph (foto indice 0, nombre y precio ARS) + precioSinImpuestos (Ley 27.743)
        S-->>C: detalleProducto(datos, galeriaOrdenada0a6, especificacionesTecnicas, cuotas, iva)

        opt Estimar costo de envio desde la ficha
            C->>S: cotizarEnvio(codigoPostal, peso, valor)
            S->>AND: solicitarTarifa(codigoPostal, peso, valor)
            AND-->>S: tarifaEstimada(costoEnvio, plazoEstimadoDias)
            S-->>C: cotizacionEnvio
        end

        opt Cargar productos relacionados
            C->>S: consultarCatalogo(categoriaId, excluyendoProductoActual)
            S-->>C: productosRelacionados (hasta 4 activos con stock > 0)
        end
    end
```

---

## 7. Matriz de Trazabilidad (DSS ↔ Casos de Uso ↔ Contratos de Operación)

| Diagrama | Evento / Operación del Sistema | Caso de Uso | Contrato de Operación | Reglas Clave |
| :--- | :--- | :--- | :--- | :--- |
| **DSS-01** | `cotizarEnvio(codigoPostal, peso, valor)` | `CU-01` | — *(consulta previa a `CO-01`)* | `RN-11` |
| **DSS-01** | `crearOrden(items, tipoEnvio, direccionEntrega, datosCliente, claveIdempotencia)` | `CU-01` | `CO-01` | `RN-02`, `RN-04`, `RN-05`, `RN-09`, `RN-10`, `RN-11` |
| **DSS-01** | `consultarEstadoPago(ordenId)` | `CU-01` | — *(consulta pública de solo lectura)* | `RN-14` |
| **DSS-01** | `generarComprobantePDF(ordenId, comprobanteToken)` | `CU-01` | `CO-13` | `RN-10`, `RN-18`, `RN-19` |
| **DSS-02** | `procesarWebhookPago(pagoExternoId, firma, solicitudId)` | `CU-02`, `CU-07` | `CO-02` | `RN-01`, `RN-04`, `RN-07`, `RN-08`, `RN-18`, `RN-19` |
| **DSS-03** | `liberarOrdenesExpiradas(instanteActual)` | `CU-03` | `CO-03` | `RN-04`, `RN-05` |
| **DSS-03** | `verificarStockBajo(umbralMinimo)` | `CU-07` | `CO-06` | `RN-01`, `RN-03` |
| **DSS-03** | `procesarReembolso(ordenId)` | `CU-06` | `CO-05` | `RN-04`, `RN-14`, `RN-18`, `RN-19` |
| **DSS-04** | `actualizarEstadoOrden(ordenId, nuevoEstado)` | `CU-05` (Subflujo A) | `CO-04` | `RN-04`, `RN-14` |
| **DSS-04** | `actualizarEstadoEnvio(ordenId, nuevoEstadoEnvio)` | `CU-05` (Subflujo B) | `CO-04`, `CO-12` | `RN-12`, `RN-14`, `RN-17` |
| **DSS-04** | `generarComprobantePDF(ordenId)` / `emitirEtiquetaEnvioPDF(ordenId)` / `reenviarComprobantePDF(ordenId)` | `CU-05` (Subflujos C, D y F) | `CO-13` | `RN-10`, `RN-14`, `RN-18`, `RN-19` |
| **DSS-04** | `eliminarOrden(ordenId)` | `CU-05` (Subflujo E) | `CO-07` | `RN-04`, `RN-06`, `RN-14` |
| **DSS-05** | `importarCatalogoExcel(archivoXlsx)` | `CU-04` (Subflujo F) | `CO-15` | `RN-02`, `RN-14`, `RN-16`, `RN-19`, `RN-20`, `RN-21`, `RN-22` |
| **DSS-06** | `consultarFichaProducto(productoId)` / `cotizarEnvio(...)` | `CU-08` | — *(lectura pública + SSR Open Graph)* | `RN-01`, `RN-03`, `RN-19`, `RN-20`, `RN-21`, `RN-22` |
