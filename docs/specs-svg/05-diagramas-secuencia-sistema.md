# 05 — Diagramas de Secuencia del Sistema (DSS — Caja Negra)

> **Metodología:** Spec-Driven Development (SDD) — Diagramas de Secuencia del Sistema (DSS) según **Craig Larman** (*Applying UML and Patterns*).  
> **Principio de caja negra:** En todos los diagramas de este documento, `:Sistema ElectroStore` se trata estrictamente como una **caja negra**. No se exponen clases internas, routers, repositorios ni tablas SQL; únicamente se modelan los actores externos, las operaciones del sistema definidas en [03-contratos-operacion.md](./03-contratos-operacion.md) (`CO-01` a `CO-16`) y los retornos observables.

---

## 1. DSS-01 — Procesar Compra y Checkout (`CU-01` / `CO-01`)

Modela el flujo completo de checkout desde la selección de entrega hasta el retorno del cliente tras abonar en Mercado Pago, incluyendo la cotización con Andreani, el reintento idempotente, el rechazo por stock insuficiente y la consulta pública mínima del estado de pago (`RN-04`, `RN-09`, `RN-11`, `RN-14`).

![DSS-01 — Procesar Compra y Checkout](./diagramas/05a-dss-checkout.svg)

---

## 2. DSS-02 — Procesar Webhook de Pago (`CU-02` / `CO-02` y `CU-07`)

Modela la recepción asíncrona del webhook iniciado por Mercado Pago, la validación criptográfica HMAC (`RN-07`), la verificación oficial contra la pasarela, la confirmación idempotente o compensación de stock (`RN-04`, `RN-08`) y el disparo reactivo de alertas por correo (`RN-01`).

![DSS-02 — Procesar Webhook de Pago](./diagramas/05b-dss-webhook-pago.svg)

---

## 3. DSS-03 — Liberación por TTL (`CU-03` / `CO-03`) y Reembolso Administrativo (`CU-06` / `CO-05`)

### 3.1 Liberación de Órdenes Pendientes Expiradas (cada 5 min — `CU-03` / `CO-03`)

![DSS-03.1 — Liberación de Órdenes Pendientes Expiradas (TTL 30 min)](./diagramas/05c-dss-ttl-expiracion.svg)

### 3.2 Barrido Diario de Stock Bajo (08:00 — `CU-07` / `CO-06`)

![DSS-03.2 — Barrido Diario de Stock Bajo (08:00)](./diagramas/05d-dss-monitoreo-stock.svg)

### 3.3 Reembolso Administrativo (`CU-06` / `CO-05`)

![DSS-03.3 — Reembolso Administrativo](./diagramas/05e-dss-reembolso.svg)

---

## 4. DSS-04 — Gestión Administrativa de Órdenes (`CU-05` / `CO-04` y `CO-07`)

Modela las operaciones administrativas sobre el ciclo comercial, el seguimiento logístico, la emisión de documentos PDF y la eliminación física segura de órdenes no concretadas (`RN-04`, `RN-06`, `RN-12`).

![DSS-04 — Gestión Administrativa de Órdenes](./diagramas/05f-dss-gestion-ordenes.svg)

---

## 5. DSS-05 — Importación Masiva Excel Multi-Imagen y Especificaciones (`CU-04` Subflujo F / `CO-15`)

Modela la carga masiva `.xlsx` desde el panel administrativo con validación por fila aislada (*savepoint*), creación o actualización (*upsert*) de productos con alícuota IVA, cuotas, especificaciones técnicas y hasta 6 URLs externas de imagen sin duplicados (`RN-19`, `RN-20`, `RN-21`, `RN-22`).

![DSS-05 — Importación Masiva Excel Multi-Imagen y Especificaciones](./diagramas/05g-dss-importar-excel.svg)

---

## 6. DSS-06 — Carga de Ficha de Producto (PDP), Open Graph y Compartir (`CU-08` / Specs `09`, `14`, `15`)

Modela la consulta de un producto específico por un cliente (o un cliente de mensajería para previsualización social), la obtención de su galería ordenada de hasta 6 imágenes, especificaciones técnicas y precio neto sin impuestos nacionales, la cotización opcional de envío y el descubrimiento de productos relacionados.

![DSS-06 — Carga de Ficha de Producto (PDP), Open Graph y Compartir](./diagramas/05h-dss-ficha-producto.svg)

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
