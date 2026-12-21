# 01 — Modelo de Dominio Conceptual (ElectroStore)

> **Metodología:** Spec-Driven Development (SDD) — Modelo de Dominio Conceptual según el enfoque de **Craig Larman** (*Applying UML and Patterns*).  
> **Alcance:** Representación pura de conceptos del negocio, atributos conceptuales y asociaciones con multiplicidades exactas, libre de claves foráneas, tipos SQL, métodos o detalles de infraestructura.

---

## 1. Diagrama de Clases Conceptuales

```mermaid
classDiagram
    direction LR

    class Categoria {
        nombre
        ordenVisualizacion
    }

    class Producto {
        nombre
        descripcion
        marca
        precio
        alicuotaIva
        precioSinImpuestos
        stock
        envioGratis
        cuotasSinInteres
        especificacionesTecnicas
        activo
    }

    class ImagenProducto {
        url
        ordenVisualizacion
    }

    class BannerPromocional {
        titulo
        imagenUrl
        enlaceDestino
        ordenVisualizacion
        activo
        fechaCreacion
    }

    class Cliente {
        nombre
        email
        telefono
        fechaRegistro
    }

    class CarritoDeCompras {
        cantidadTotalItems
        subtotalEstimado
    }

    class ItemCarrito {
        cantidad
    }

    class Orden {
        fechaCreacion
        estadoComercial
        montoTotal
    }

    class ItemOrden {
        cantidad
        precioUnitarioHistorico
    }

    class DireccionEntrega {
        nombreDestinatario
        dniDestinatario
        telefonoDestinatario
        calle
        numero
        pisoDepartamento
        localidad
        provincia
        codigoPostal
        indicaciones
    }

    class Pago {
        montoAbonado
        moneda
        estadoPago
        fechaExpiracion
    }

    class Envio {
        modalidad
        costoEnvio
        estadoLogistico
        plazoEstimadoDias
        proveedorLogistico
    }

    class ComprobanteInterno {
        numeroComprobante
        leyendaNoFiscal
        subtotalSinImpuestos
        ivaContenidoEstimado
        selloAnulacion
    }

    Categoria "0..1" -- "0..*" Producto : agrupa
    Producto "1" *-- "0..6" ImagenProducto : posee
    Cliente "0..1" -- "0..1" CarritoDeCompras : mantiene
    CarritoDeCompras "1" *-- "0..*" ItemCarrito : contiene
    ItemCarrito "0..*" -- "1" Producto : referencia
    Cliente "0..1" -- "0..*" Orden : realiza
    Orden "1" *-- "1..*" ItemOrden : contiene
    ItemOrden "0..*" -- "1" Producto : referencia
    Orden "1" -- "1" Pago : se liquida mediante
    Orden "1" *-- "1" Envio : se despacha mediante
    Envio "1" *-- "0..1" DireccionEntrega : entrega en
    Orden "1" -- "0..1" ComprobanteInterno : emite
```

---

## 2. Glosario de Entidades del Dominio

| Entidad Conceptual | Definición de Negocio | Relación con el código actual |
| :--- | :--- | :--- |
| **`Categoria`** | Clasificación lógica que organiza el catálogo de productos y define su orden de aparición en tienda. Su `nombre` es único dentro del negocio. | Modelo `Categoria` en [backend/app/main.py](../../backend/app/main.py). |
| **`Producto`** | Artículo comercializable de ElectroStore. Posee precio de lista, alícuota de IVA (`21%`, `10,5%` o `0%`) que deriva el `precioSinImpuestos` (Ley 27.743), marca (normalizada a `"Genérico"` si está vacía), beneficio de envío gratis, cuotas sin interés (`0`, `3`, `6`, `9`, `12` o `18`), especificaciones técnicas agrupadas, inventario disponible (`stock`) y vigencia comercial (`activo`). Si no pertenece a una categoría explícita, el negocio lo presenta bajo la clasificación virtual `"General"`. | Modelo `Producto` en [backend/app/main.py](../../backend/app/main.py). |
| **`ImagenProducto`** | Recurso visual (archivo local o URL externa `http://`/`https://`) perteneciente a la colección ordenada de un `Producto` (`0..6` imágenes sin duplicados por producto, donde la posición `0` corresponde a la imagen principal exhibida en catálogo, favoritos y vistas previas Open Graph). No tiene existencia independiente del producto al que ilustra. | Modelo `ProductoImagen` en [backend/app/main.py](../../backend/app/main.py). |
| **`BannerPromocional`** | Placa panorámica (`4:1`) exhibida en el carrusel superior de la tienda cuando está activa, con orden correlativo único y enlace de destino opcional hacia filtros o categorías del catálogo. | Modelo `Banner` en [backend/app/main.py](../../backend/app/main.py). |
| **`Cliente`** | Persona física que realiza compras en la tienda, identificada de forma única por su correo electrónico (`email`). Un pedido puede registrarse sin cliente identificado si no se suministra correo, aunque el flujo de compra habitual exige sus datos de contacto. | Modelo `Usuario` en [backend/app/main.py](../../backend/app/main.py). |
| **`CarritoDeCompras`** | Contenedor temporal donde el `Cliente` reúne artículos deseados antes de confirmar un pedido. Su contenido es efímero y no reserva inventario hasta que se genera una `Orden`. | Contexto de sesión del cliente en [frontend/src/context/CartContext.tsx](../../frontend/src/context/CartContext.tsx). |
| **`ItemCarrito`** | Línea de detalle efímera dentro de un `CarritoDeCompras` que vincula un `Producto` seleccionado con la `cantidad` deseada por el `Cliente` antes del checkout. No tiene existencia independiente del carrito que lo contiene. | Elementos del arreglo `cart` en [frontend/src/context/CartContext.tsx](../../frontend/src/context/CartContext.tsx). |
| **`Orden`** | Compromiso comercial de compra generado a partir de los productos seleccionados. Consolida los ítems comprados, el monto total (productos más envío), la fecha de emisión y su estado comercial (`pendiente`, `pagado`, `enviado`, `entregado`, `cancelado`, `reembolsado`). | Modelo `Orden` en [backend/app/main.py](../../backend/app/main.py). |
| **`ItemOrden`** | Línea de detalle perteneciente a una única `Orden`. Captura la `cantidad` adquirida de un `Producto` y congela su `precioUnitarioHistorico` al instante de la transacción para preservar la integridad contable ante futuros cambios de precio. | Modelo `ItemOrden` en [backend/app/main.py](../../backend/app/main.py). |
| **`Envio`** | Aspecto logístico inseparable de la `Orden` (composición `1` a `1`). Define la modalidad (`retiro_local` o `envio_domicilio`), el costo calculado según destino y proveedor logístico (Andreani o tarifa por zona), el plazo estimado y el progreso logístico (`Preparando`, `Listo para Retiro`, `Enviado`, `Entregado`). | Atributos logísticos de `Orden` en [backend/app/main.py](../../backend/app/main.py) y cotización en [backend/app/andreani.py](../../backend/app/andreani.py). |
| **`DireccionEntrega`** | Domicilio postal y datos del receptor pertenecientes al `Envio` (`0..1`), obligatorios exclusivamente cuando la modalidad es envío a domicilio (`envio_domicilio`) y ausentes en retiro en local (`retiro_local`). | Objeto estructurado serializado en `Orden.direccion_envio` ([backend/app/main.py](../../backend/app/main.py), [frontend/src/app/checkout/page.tsx](../../frontend/src/app/checkout/page.tsx)). |
| **`Pago`** | Representa la liquidación / solicitud de cobro única asociada a la `Orden` a través de la pasarela externa (Mercado Pago). Esta semántica de solicitud única justifica la multiplicidad exacta `1` a `1` entre `Orden` y `Pago`, ya que toda orden nace con una liquidación asociada que evoluciona a través de su estado (`pendiente`, `aprobado`, `rechazado`, `cancelado`, `expirado`, `reembolsado` o `contracargo`), incluso cuando el cobro expira tras el TTL sin concretarse. | Atributos y flujo de pago en [backend/app/main.py](../../backend/app/main.py). |
| **`ComprobanteInterno`** | Documento interno no fiscal emitido bajo demanda (o adjuntado por correo) para órdenes en estado `pagado`, `enviado`, `entregado` o `reembolsado` (`0..1`, ausente mientras la orden está `pendiente` o `cancelado`). Consolida los ítems a precio histórico en formato ARS, el desglose informativo de Transparencia Fiscal (Ley 27.743: `subtotalSinImpuestos` e `ivaContenidoEstimado`), la leyenda obligatoria no fiscal y, si corresponde, el sello `ANULADO - REEMBOLSADO`. | Generación en memoria en [backend/app/comprobante_pdf.py](../../backend/app/comprobante_pdf.py). |

---

## 3. Reglas de Negocio Fundamentales del Dominio

1. **Vigencia comercial y borrado lógico (`activo`):** Un `Producto` retirado del catálogo no se destruye físicamente si puede haber participado en órdenes históricas; se marca con `activo = falso` para preservar la trazabilidad de `ItemOrden` y comprobantes.
2. **Reserva atómica de inventario al crear la orden:** El `stock` de cada `Producto` se descuenta inmediatamente al formalizar la `Orden` en estado `pendiente`, evitando sobreventas concurrentes. La confirmación del `Pago` consolida la venta sin volver a descontar stock.
3. **Compensación de inventario:** Toda cancelación manual, expiración por tiempo de vida (`TTL` de 30 minutos), rechazo del `Pago` o `reembolso` restituye exactamente las cantidades reservadas al `stock` de los productos involucrados.
4. **Umbrales oficiales de alerta de inventario:**
   - **Alertas en tiempo real (al confirmar un pago vía webhook):**
     - **Stock bajo (`0 < stock < 5`):** dispara alerta individual de stock bajo por correo electrónico.
     - **Stock agotado (`stock == 0`):** dispara alerta individual de producto agotado; el producto queda oculto en el catálogo público hasta reponer inventario, **sin modificar `activo`** (sigue `activo = verdadero` en el panel de administración).
     - **Stock normal (`stock >= 5`):** no dispara alertas.
   - **Revisión diaria programada (`revision_diaria_stock` en `APScheduler` y script `verificar_stock.py`):**
     - Consulta todos los productos con `activo = verdadero` y `stock < 5` (`0 <= stock < 5`), por lo que el reporte consolidado incluye **tanto productos en stock bajo (`1..4`) como productos agotados (`stock == 0`)**, diferenciando visualmente estos últimos como críticos.
5. **Inmutabilidad de precios históricos:** Modificar el `precio` de un `Producto` en catálogo nunca altera el `precioUnitarioHistorico` ni el `montoTotal` de órdenes ya generadas.
6. **Autoridad de cálculo en el servidor:** El `montoTotal` de una `Orden` siempre se deriva exclusivamente de la suma de `cantidad * precioUnitarioHistorico` de sus `ItemOrden` más el `costoEnvio` calculado para la modalidad elegida.
7. **Eliminación segura de categorías (`RN-16`):** Al eliminar una `Categoria`, todos los `Producto` asociados (activos e inactivos) se desvinculan atómicamente pasando a la categoría virtual `"General"` sin perder historial ni bloquear el borrado por productos archivados.
8. **Dependencia del domicilio según modalidad de envío:** `DireccionEntrega` (con código postal obligatorio) es imprescindible cuando `Envio.modalidad` es `envio_domicilio`, y es nula/inaplicable cuando es `retiro_local` (cuyo `costoEnvio` es siempre `0`).
9. **Transparencia Fiscal (Ley 27.743) y desglose del comprobante:** Todo `Producto` declara una `alicuotaIva` válida (`21%`, `10,5%` o `0%`), a partir de la cual se deriva `precioSinImpuestos` sin alterar el precio final cobrado. El `ComprobanteInterno` de una orden elegible presenta siempre el desglose informativo (`subtotalSinImpuestos` e `ivaContenidoEstimado`) en pesos argentinos (`ARS`) junto con su leyenda no fiscal.
10. **Colección ordenada de galería y autonomía de banners:** Un `Producto` posee entre `0` y `6` instancias únicas de `ImagenProducto` ordenadas explícitamente (siendo la posición `0` la imagen principal); un `BannerPromocional` es un concepto independiente que se ordena correlativamente y solo se exhibe públicamente cuando está activo.
