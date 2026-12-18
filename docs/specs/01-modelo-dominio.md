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
        precio
        stock
        activo
    }

    class ImagenProducto {
        url
        ordenVisualizacion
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

    Categoria "0..1" -- "0..*" Producto : agrupa
    Producto "1" *-- "0..*" ImagenProducto : posee
    Cliente "0..1" -- "0..1" CarritoDeCompras : mantiene
    CarritoDeCompras "0..*" -- "0..*" Producto : selecciona
    Cliente "0..1" -- "0..*" Orden : realiza
    Orden "1" *-- "1..*" ItemOrden : contiene
    ItemOrden "0..*" -- "1" Producto : referencia
    Orden "1" *-- "0..1" DireccionEntrega : especifica
    Orden "1" -- "1" Pago : se liquida mediante
    Orden "1" -- "1" Envio : se despacha mediante
```

---

## 2. Glosario de Entidades del Dominio

| Entidad Conceptual | Definición de Negocio | Relación con el código actual |
| :--- | :--- | :--- |
| **`Categoria`** | Clasificación lógica que organiza el catálogo de productos y define su orden de aparición en tienda. Su `nombre` es único dentro del negocio. | Modelo `Categoria` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L333-L338). |
| **`Producto`** | Artículo comercializable de ElectroStore. Posee precio de lista, inventario disponible (`stock`) y estado de vigencia comercial (`activo`). Si no pertenece a una categoría explícita, el negocio lo presenta bajo la clasificación por defecto `"General"`. | Modelo `Producto` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L341-L361). |
| **`ImagenProducto`** | Recurso visual asociado exclusivamente a un `Producto` en un orden determinado de galería. No tiene existencia independiente del producto al que ilustra. | Modelo `ProductoImagen` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L363-L371). |
| **`Cliente`** | Persona física que realiza compras en la tienda, identificada de forma única por su correo electrónico (`email`). Un pedido puede registrarse sin cliente identificado si no se suministra correo, aunque el flujo de compra habitual exige sus datos de contacto. | Modelo `Usuario` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L374-L381). |
| **`CarritoDeCompras`** | Contenedor temporal donde el `Cliente` reúne productos y cantidades deseadas antes de confirmar un pedido. Su contenido es efímero y no reserva inventario hasta que se genera una `Orden`. | Contexto de sesión del cliente en [CartContext.tsx](file:///home/david/Documentos/ecommerce-project/frontend/src/context/CartContext.tsx#L1-L67). |
| **`Orden`** | Compromiso comercial de compra generado a partir de los productos seleccionados. Consolida los ítems comprados, el monto total (productos más envío), la fecha de emisión y su estado comercial (`pendiente`, `pagado`, `enviado`, `entregado`, `cancelado`, `reembolsado`). | Modelo `Orden` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L384-L402). |
| **`ItemOrden`** | Línea de detalle perteneciente a una única `Orden`. Captura la `cantidad` adquirida de un `Producto` y congela su `precioUnitarioHistorico` al instante de la transacción para preservar la integridad contable ante futuros cambios de precio. | Modelo `ItemOrden` en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L405-L413). |
| **`DireccionEntrega`** | Domicilio postal y datos del receptor necesarios exclusivamente cuando la modalidad del envío es a domicilio (`envio_domicilio`). En modalidad de retiro en local (`retiro_local`), la orden no requiere dirección de entrega (`0..1`). | Objeto estructurado serializado en `Orden.direccion_envio` ([main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1218-L1233), [checkout/page.tsx](file:///home/david/Documentos/ecommerce-project/frontend/src/app/checkout/page.tsx#L227-L246)). |
| **`Pago`** | Transacción financiera vinculada a una `Orden` mediante la pasarela externa (Mercado Pago). Registra el importe abonado en moneda local (`ARS`), el estado del cobro (pendiente, aprobado, rechazado, cancelado, expirado, reembolsado o contracargo) y la ventana temporal de vencimiento de la orden pendiente. | Atributos y flujo de pago en [main.py](file:///home/david/Documentos/ecommerce-project/backend/app/main.py#L1511-L2110). |
| **`Envio`** | Aspecto logístico de la `Orden`. Define la modalidad (`retiro_local` o `envio_domicilio`), el costo calculado según destino y proveedor logístico (Andreani o tarifa por zona), el plazo estimado y el progreso logístico (`Preparando`, `Listo para Retiro`, `Enviado`, `Entregado`). | Atributos logísticos de `Orden` y cotización en [andreani.py](file:///home/david/Documentos/ecommerce-project/backend/app/andreani.py#L26-L69). |

---

## 3. Reglas de Negocio Fundamentales del Dominio

1. **Vigencia comercial y borrado lógico (`activo`):** Un `Producto` retirado del catálogo no se destruye físicamente si puede haber participado en órdenes históricas; se marca con `activo = falso` para preservar la trazabilidad de `ItemOrden` y comprobantes.
2. **Reserva atómica de inventario al crear la orden:** El `stock` de cada `Producto` se descuenta inmediatamente al formalizar la `Orden` en estado `pendiente`, evitando sobreventas concurrentes. La confirmación del `Pago` consolida la venta sin volver a descontar stock.
3. **Compensación de inventario:** Toda cancelación manual, expiración por tiempo de vida (`TTL` de 30 minutos), rechazo del `Pago` o `reembolso` restituye exactamente las cantidades reservadas al `stock` de los productos involucrados.
4. **Umbrales oficiales de alerta de inventario:**
   - **Stock bajo:** `stock < 5` (para productos activos con al menos 1 unidad o según reporte periódico).
   - **Stock agotado:** `stock == 0`.
5. **Inmutabilidad de precios históricos:** Modificar el `precio` de un `Producto` en catálogo nunca altera el `precioUnitarioHistorico` ni el `montoTotal` de órdenes ya generadas.
6. **Autoridad de cálculo en el servidor:** El `montoTotal` de una `Orden` siempre se deriva exclusivamente de la suma de `cantidad * precioUnitarioHistorico` de sus `ItemOrden` más el `costoEnvio` calculado para la modalidad elegida.
7. **Restricción de eliminación de categorías:** Una `Categoria` solo puede eliminarse del sistema cuando no agrupa ningún `Producto`.
8. **Dependencia del domicilio según modalidad de envío:** `DireccionEntrega` (con código postal obligatorio) es imprescindible cuando `Envio.modalidad` es `envio_domicilio`, y es nula/inaplicable cuando es `retiro_local` (cuyo `costoEnvio` es siempre `0`).
