# Checkout Pro - Integración ElectroStore

Esta integración usa **Checkout Pro** con preferencia estándar, validación temprana de firma en webhooks, deduplicación por evento y re-consulta obligatoria a la API oficial de Mercado Pago. El backend es la única fuente de verdad para precios, stock y estado del pago.

## Documentación oficial

- Checkout Pro: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro/overview
- Crear preferencia: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro-preferences/create-payment-preference
- Back URLs: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro-preferences/configure-back-urls
- Webhooks y firma: https://www.mercadopago.com.ar/developers/en/docs/your-integrations/notifications/webhooks
- Estado de pago: https://www.mercadopago.com.ar/developers/en/docs/checkout-api-payments/response-handling/query-results

## Variables de entorno

Copiar `backend/.env.example` a `backend/.env.development` (o configurar en el entorno de producción) y completar:

- `MERCADOPAGO_ACCESS_TOKEN`: credencial de la aplicación (en `ENVIRONMENT=production` se rechazan valores vacíos, placeholders o prefijo `TEST-` al iniciar).
- `MERCADOPAGO_WEBHOOK_SECRET`: secreto de Webhooks en *Tus integraciones*.
- `MERCADOPAGO_WEBHOOK_TOLERANCE_SECONDS`: ventana de tolerancia de timestamp (default `300` s; soporta `ts` en segundos y milisegundos).
- `MERCADOPAGO_USE_SANDBOX`: `false` por defecto (usa `init_point`, recomendado también con usuarios de prueba de Checkout Pro); establecer `true` solo en desarrollo si se requiere el legacy `sandbox_init_point`.
- `PUBLIC_API_URL`: URL pública HTTPS del backend (obligatoria `https://` y no local en producción y al crear preferencias).
- `FRONTEND_URL`: URL del frontend usada para redirecciones.
- `ORDEN_PENDIENTE_TTL_MINUTOS` (default `30`) y `ORDEN_PENDIENTE_GRACE_MINUTOS` (default `5`): vigencia de preferencia y margen de gracia antes de que el cron libere stock reservado.

## Flujo implementado

1. El frontend envía el carrito a `POST /api/ordenes` sin precios ni totales, reutilizando la misma `Idempotency-Key` ante reintentos transitorios del mismo checkout.
2. El backend bloquea stock en orden determinístico (`ORDER BY productos.id FOR UPDATE`), calcula precios desde PostgreSQL, cotiza envío y crea la orden.
3. El backend crea la preferencia (timeout acotado `10s`, fuera del event loop vía `asyncio.to_thread`) excluyendo medios offline (`ticket`, `atm`), con `back_urls` firmadas mediante token efímero de retorno (`rt`, TTL 30 min, solo válido para `estado-pago`), `notification_url` con `?source_news=webhooks`, `auto_return: approved`, `external_reference` y `expiration_date_to` en UTC. Valida en servidor que `init_point` pertenezca al dominio oficial HTTPS de Mercado Pago y compensa stock de inmediato si MP rechaza con error permanente `4xx`.
4. El usuario es redirigido a Mercado Pago mediante el `init_point` validado.
5. Mercado Pago envía notificaciones a `POST /webhook/mercadopago?source_news=webhooks`.
6. El backend valida `x-signature` + `x-request-id` antes de parsear el JSON, deduplica eventos repetidos en la tabla `webhook_eventos`, re-consulta el pago oficial en MP (`6s` timeout, cumpliendo el SLA de `22s`), verifica `currency_id == "ARS"`, `live_mode == True` (en producción), `transaction_amount` y `external_reference`, y actualiza la orden de forma idempotente.
7. El retorno del navegador pasa por `GET /api/mp/retorno/{success|failure|pending}`, que actúa como redirección pura validando `external_reference` numérico (no modifica estados ni confía en el query string; el webhook es la única fuente de confirmación).
8. La página `/pago-exitoso` realiza polling acotado (hasta 8 intentos cada `2.5s`, más verificación manual) contra `GET /api/ordenes/{id}/estado-pago` usando `sessionStorage` o el token efímero `rt`, limpiando el carrito solo cuando el backend confirma un estado pagado.

## Endpoints relevantes

- `POST /api/ordenes`: crea orden, reserva stock y devuelve `init_point` y `comprobante_token` (en cuerpo JSON con `Cache-Control: no-store`).
- `POST /webhook/mercadopago` (y alias `/api/webhooks/mercadopago`): recibe, valida firma, deduplica y procesa notificaciones.
- `GET /api/mp/retorno/{estado}`: puente de redirección pura hacia `/pago-exitoso`, `/checkout` o `/mis-compras`.
- `GET /api/ordenes/{id}/estado-pago`: estado resumido para la pantalla de éxito (acepta `comprobante_token`, token efímero `rt` o sesión admin).
- `POST /api/ordenes/{id}/reembolso`: reembolso total desde panel admin (permitido en `pagado`, `enviado` y `entregado`; restaura stock únicamente desde `pagado`, ejecutando el llamado a MP fuera de la transacción de BD).

## Estados procesados en Webhook

- `approved`: confirma la orden una sola vez; idempotente incluso si la orden ya avanzó a `enviado`, `entregado` o `reembolsado` para el mismo `id_pago` (reembolsa excedente solo si llega un `payment_id` distinto).
- `rejected`: mantiene la reserva de stock dentro del TTL para permitir reintentos de tarjeta dentro de Checkout Pro.
- `cancelled`, `expired`: cancela la orden pendiente y repone stock.
- `refunded`, `charged_back`: marca la orden como reembolsada desde `pagado`, `enviado` o `entregado` (restaurando stock únicamente si aún estaba en `pagado`), emite comprobante anulado y alerta al admin en contracargos, post-despacho o reembolsos parciales.
- `in_mediation`: registra la disputa y envía alerta crítica por correo al administrador.
- `pending`, `in_process`, `authorized`: mantiene la reserva y responde `pending`.

## Pruebas

Desde `backend`:

```bash
./venv/bin/pytest -v
```

La suite cubre validación de firma (segundos y milisegundos, `data.id` alfanumérico, encabezados faltantes, firma alterada, tolerancia), idempotencia en estados posteriores, SQL compilado para PostgreSQL (`FOR UPDATE OF ordenes`), `currency_id`/`live_mode`, timeouts y `RequestOptions`, deduplicación `webhook_eventos`, token de retorno efímero `rt`, constraints `CHECK (stock >= 0)` y `uq_ordenes_id_pago`.

## Validación humana obligatoria

1. Completar `MERCADOPAGO_ACCESS_TOKEN`, `MERCADOPAGO_WEBHOOK_SECRET`, `PUBLIC_API_URL` y `FRONTEND_URL`.
2. Configurar en Mercado Pago la URL de webhook pública y el evento **Payments**.
3. Probar con usuarios de prueba: pago aprobado, rechazado seguido de reintento aprobado, y cancelado/expirado.
4. Verificar que el webhook responda `200` en menos de `22s` y que los reenvíos con mismo `x-request-id` queden deduplicados en `webhook_eventos`.
5. Probar reembolso manual desde admin (en `pagado` y en `enviado`) y contracargo desde MP.
6. Validar HTTPS, CORS, logs y alertas SMTP en producción.
