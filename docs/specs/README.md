# Especificaciones Técnicas SDD — ElectroStore

Documentación de análisis y diseño del sistema **ElectroStore** elaborada bajo **Spec-Driven Development (SDD)** y el enfoque de **Craig Larman** (*Applying UML and Patterns*), sincronizada con el estado actual del repositorio y su suite de pruebas automatizadas (`24 passed` en `pytest`).

## Índice de Especificaciones

| # | Documento | Contenido principal |
| :---: | :--- | :--- |
| **01** | [01-modelo-dominio.md](./01-modelo-dominio.md) | Diagrama de clases conceptuales en Mermaid (`classDiagram`), glosario de entidades del negocio y reglas fundamentales del dominio. |
| **02** | [02-casos-de-uso.md](./02-casos-de-uso.md) | Diagrama de actores primarios/secundarios y especificación en estilo esencial de `CU-01` a `CU-07` (formato completo) y `CU-08`–`CU-09` (formato breve). |
| **03** | [03-contratos-operacion.md](./03-contratos-operacion.md) | Contratos formales (`CO-01` a `CO-07`) con precondiciones, postcondiciones declarativas en tiempo pasado y garantías ACID / control de concurrencia. |
| **04** | [04-estados-y-reglas.md](./04-estados-y-reglas.md) | Diagramas `stateDiagram-v2` (ciclo comercial y logístico), catálogo de reglas invariantes (`RN-01` a `RN-15`), especificación complementaria y deuda técnica pendiente. |

## Documentación relacionada

- [Guía de integración Checkout Pro (Mercado Pago)](../mercadopago-checkout-pro.md)
