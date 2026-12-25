# Checkout Pro - Integración ElectroStore

Esta integración usa **Checkout Pro** con preferencia enriquecida para Quality Score / tasa de aprobación, validación temprana de firma en webhooks, deduplicación por evento y re-consulta obligatoria a la API oficial de Mercado Pago. El backend es la única fuente de verdad para precios, stock y estado del pago.

## Documentación oficial

- Checkout Pro: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro/overview
- Crear preferencia: https://www.mercadopago.com.ar/developers/en/reference/preferences/_checkout_preferences/post
- Medición de calidad (Integration Quality): https://www.mercadopago.com.ar/developers/en/docs/checkout-pro/additional-content/integration-quality
- Mejorar tasa de aprobación: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro/how-tos/improve-payment-approval
- Back URLs: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro/checkout-customization/user-interface/redirection
- Webhooks y firma: https://www.mercadopago.com.ar/developers/en/docs/your-integrations/notifications/webhooks
- Estado de pago: https://www.mercadopago.com.ar/developers/en/reference/payments/_payments_id/get
- Reembolsos y cancelaciones: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro/payment-management/cancellations-and-refunds

## Variables de entorno

Copiar `backend/.env.example` a `backend/.env.development` (o configurar en el entorno de producción) y completar:

- `MERCADOPAGO_ACCESS_TOKEN`: credencial de la aplicación (resuelta dinámicamente vía `get_settings()`; en `ENVIRONMENT=production` se rechazan valores vacíos, placeholders o prefijo `TEST-` al iniciar).
- `MERCADOPAGO_WEBHOOK_SECRET`: secreto de Webhooks en *Tus integraciones*.
- `MERCADOPAGO_WEBHOOK_TOLERANCE_SECONDS`: ventana de tolerancia de timestamp (default `300` s; soporta `ts` en segundos y milisegundos).
- `MERCADOPAGO_USE_SANDBOX`: `false` por defecto (usa `init_point`, recomendado también con usuarios de prueba de Checkout Pro); establecer `true` solo en desarrollo si se requiere el legacy `sandbox_init_point`.
- `MERCADOPAGO_BINARY_MODE`: `true` por defecto (aprobación/rechazo inmediato sin revisiones manuales prolongadas, alineado con el TTL de reserva de 30 min).
- `MERCADOPAGO_SEND_NOTIFICATION_URL`: `true` por defecto (envía `notification_url` con `?source_news=webhooks` en cada preferencia; puede ponerse en `false` si la URL ya está fija exclusivamente en el panel de Webhooks de Mercado Pago y se desea evitar el `DeprecationWarning` del SDK).
- `PUBLIC_API_URL`: URL pública HTTPS del backend (validada con `es_public_api_url_valida`: exige `https://`, bloquea `localhost`, `127.0.0.1`, `0.0.0.0`, `::1`, `*.local`, userinfo y caracteres de control).
- `FRONTEND_URL`: URL del frontend usada para redirecciones.
- `ORDEN_PENDIENTE_TTL_MINUTOS` (default `30`) y `ORDEN_PENDIENTE_GRACE_MINUTOS` (default `5`): vigencia de preferencia y margen de gracia antes de que el cron libere stock reservado.
- `WEBHOOK_EVENTOS_RETENCION_DIAS` (default `90`): días de retención de auditoría en la tabla `webhook_eventos` antes de la purga diaria programada (`03:30`).

## Flujo implementado

1. El frontend (`frontend/src/app/checkout/page.tsx`) envía el carrito (solo `producto_id` y `cantidad`), datos de contacto y `cliente_dni` (tanto para `envio_domicilio` como `retiro_local`) a `POST /api/ordenes`, reutilizando la misma `Idempotency-Key` ante reintentos transitorios del mismo checkout (`25s` timeout) y mostrando errores inline accesibles (`role="alert"`).
2. El backend bloquea stock en orden determinístico (`ORDER BY productos.id FOR UPDATE`), precarga imágenes y categoría con `selectinload`, calcula precios desde PostgreSQL, cotiza envío y crea la orden con upsert de `Usuario` protegido por `SAVEPOINT`.
3. El backend crea la preferencia vía `_obtener_mp_sdk()` en `asyncio.to_thread` (`10s` timeout, `1` retry, `x-idempotency-key` determinista) incluyendo:
   - `items` completos: `id`, `title`, `description` (fallback a `nombre`, máx. 256), `category_id` oficial de MP (`computing`, `phones`, `games`, `home`, fallback `electronics`), `picture_url` HTTPS pública válida (omitida si no aplica), `quantity`, `unit_price` y `currency_id: "ARS"`.
   - `shipments`: `{"cost": ..., "mode": "not_specified"}` cuando `costo_envio > 0` (fuera de `items`, manteniendo `orden.total == sum(items) + costo_envio`).
   - `payer` enriquecido: `name`, `surname`, `email`, `phone` con separación segura de `area_code` y `number` argentino (sin inventar `area_code` en formatos ambiguos), `identification` (`DNI`/`CUIT` desde `cliente_dni` o domicilio) y `address` omitiendo `street_number` cuando no es un entero positivo válido.
   - `statement_descriptor: "ELECTROSTORE"`, `binary_mode`, `payment_methods.excluded_payment_types` (`ticket`, `atm`), `back_urls` con token efímero de retorno (`rt`, TTL 30 min, solo válido en `/estado-pago`), `notification_url` condicional, `auto_return: "approved"`, `external_reference` y `expiration_date_to` UTC.
   - Validación server-side del dominio oficial HTTPS de `init_point` y compensación inmediata de stock si MP rechaza con error permanente `4xx`.
4. El usuario es redirigido a Mercado Pago mediante el `init_point` validado (PCI DSS **SAQ-A**).
5. Mercado Pago envía notificaciones a `POST /webhook/mercadopago?source_news=webhooks`.
6. El backend valida `x-signature` + `x-request-id` + `data.id` antes de parsear el JSON, deduplica eventos repetidos en `webhook_eventos`, re-consulta el pago oficial en MP (`6s` timeout, `1` retry ≤ `12s` cumpliendo el SLA de `22s`), verifica `currency_id == "ARS"`, `live_mode == True` (en producción), `transaction_amount` y `external_reference`, actualiza la orden de forma idempotente y difiere la generación del PDF (`generar_y_enviar_comprobante_background`) y eventuales auto-reembolsos (`_ejecutar_reembolso_no_aplicable_background`) a `BackgroundTasks`.
7. El retorno del navegador pasa por `GET /api/mp/retorno/{success|failure|pending}`, que actúa como redirección pura validando `external_reference` numérico:
   - `success` y `pending` → `/pago-exitoso?orden=...&rt=...` (fallback `/mis-compras` si falta orden válida en `pending`).
   - `failure` → `/checkout?pago=rechazado` (muestra banner descartable para reintentar).
8. La página `/pago-exitoso` realiza polling acotado (hasta 8 intentos cada `2.5s`, más verificación manual) contra `GET /api/ordenes/{id}/estado-pago` usando `sessionStorage` o el token efímero `rt`, limpiando el carrito solo cuando el backend confirma un estado pagado.

## Endpoints relevantes

- `POST /api/ordenes`: crea orden, reserva stock y devuelve `init_point` y `comprobante_token` (en cuerpo JSON con `Cache-Control: no-store`).
- `POST /webhook/mercadopago` (y alias `/api/webhooks/mercadopago`): recibe, valida firma, deduplica y procesa notificaciones (`600/minute`).
- `GET /api/mp/retorno/{estado}`: puente de redirección pura hacia `/pago-exitoso`, `/checkout?pago=rechazado` o `/mis-compras`.
- `GET /api/ordenes/{id}/estado-pago`: estado resumido para la pantalla de éxito (acepta `comprobante_token`, token efímero `rt` o sesión admin).
- `POST /api/ordenes/{id}/reembolso`: reembolso total desde panel admin en 3 pasos sin retener locks durante HTTP:
  1. Marca `reembolso_en_proceso` bajo `FOR UPDATE OF ordenes` (rechaza con `409` llamadas concurrentes).
  2. Ejecuta `refund.create` en `asyncio.to_thread` con `x-idempotency-key` determinista (revierte estado y `estado_envio` ante `502`/`503`).
  3. Consolida `"reembolsado"` restaurando stock únicamente si el estado original era `"pagado"` (permitido en `pagado`, `enviado` y `entregado`).

## Estados procesados en Webhook

- `approved`: confirma la orden una sola vez; idempotente incluso si la orden ya avanzó a `enviado`, `entregado`, `reembolso_en_proceso` o `reembolsado` para el mismo `id_pago` (programa auto-reembolso en background solo si llega un `payment_id` distinto o la orden no es confirmable).
- `rejected`: mantiene la reserva de stock dentro del TTL para permitir reintentos de tarjeta dentro de Checkout Pro.
- `cancelled`, `expired`: cancela la orden pendiente y repone stock.
- `refunded`, `charged_back`: marca la orden como reembolsada desde `pagado`, `enviado`, `entregado` o `reembolso_en_proceso` (self-healing ante caída abrupta del proceso durante un reembolso admin), restaurando stock únicamente si el estado previo era `pagado`; emite comprobante anulado en background y alerta al admin en contracargos, post-despacho, recuperación de `reembolso_en_proceso` o reembolsos parciales.
- `in_mediation`: registra la disputa y envía alerta crítica por correo al administrador.
- `pending`, `in_process`, `authorized`: mantiene la reserva y responde `pending`.

## Pruebas y CI

Desde `backend`:

```bash
./venv/bin/pytest -v
```

En GitHub Actions (`.github/workflows/security.yml`), el job `backend` levanta un contenedor real `postgres:15-alpine` y ejecuta también `backend/tests/test_postgres_integration.py` verificando en PostgreSQL real:
- `POST /api/ordenes/{id}/reembolso` con `FOR UPDATE OF ordenes` (sin `LEFT OUTER JOIN`),
- `CHECK (stock >= 0)` (`ck_productos_stock_non_negative`),
- índice único parcial `uq_ordenes_id_pago` (`WHERE id_pago IS NOT NULL`),
- tabla `webhook_eventos` con `request_id UNIQUE`.

## Validación humana obligatoria

1. Completar `MERCADOPAGO_ACCESS_TOKEN`, `MERCADOPAGO_WEBHOOK_SECRET`, `PUBLIC_API_URL` y `FRONTEND_URL`.
2. Configurar en Mercado Pago la URL de webhook pública y el evento **Payments**.
3. Probar con usuarios de prueba: pago aprobado, rechazado seguido de reintento aprobado, y cancelado/expirado.
4. Verificar que el webhook responda `200` en menos de `22s` y que los reenvíos con mismo `x-request-id` queden deduplicados en `webhook_eventos`.
5. Probar reembolso manual desde admin (en `pagado` y en `enviado`) y contracargo desde MP.
6. Validar HTTPS, CORS, CSP, logs y alertas SMTP en producción.
