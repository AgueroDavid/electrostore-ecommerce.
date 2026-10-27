# Checkout Pro - Integración ElectroStore

Esta integración usa **Checkout Pro** con preferencia estándar y webhook con validación de firma. El backend es la única fuente de verdad para precios, stock y estado del pago.

## Documentación oficial

- Checkout Pro: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro/overview
- Crear preferencia: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro-preferences/create-payment-preference
- Back URLs: https://www.mercadopago.com.ar/developers/en/docs/checkout-pro-preferences/configure-back-urls
- Webhooks y firma: https://www.mercadopago.com.ar/developers/en/docs/your-integrations/notifications/webhooks
- Estado de pago: https://www.mercadopago.com.ar/developers/en/docs/checkout-api-payments/response-handling/query-results

## Variables de entorno

Copiar `backend/.env.example` a `backend/.env` y completar:

- `MERCADOPAGO_ACCESS_TOKEN`: credencial de la aplicación.
- `MERCADOPAGO_WEBHOOK_SECRET`: secreto de Webhooks en Tus integraciones.
- `PUBLIC_API_URL`: URL pública HTTPS del backend, por ejemplo el dominio de producción o un túnel de desarrollo.
- `FRONTEND_URL`: URL del frontend usada para redirecciones.
- `ENVIRONMENT=production` para usar `init_point`; en desarrollo se usa `sandbox_init_point`.
- Opcional: `MERCADOPAGO_WEBHOOK_TOLERANCE_SECONDS` para validar la antigüedad del timestamp.

`PUBLIC_API_URL` y `FRONTEND_URL` no deben apuntar a `localhost` en la preferencia enviada a Mercado Pago. El backend puede redirigir a `localhost` después de recibir el retorno público.

## Flujo implementado

1. El frontend envía el carrito a `POST /api/ordenes` sin precios ni totales.
2. El backend bloquea stock, calcula precios, envío y total, y crea la orden.
3. El backend crea la preferencia con `items`, `payer`, `back_urls`, `notification_url`, `auto_return: approved` y `external_reference`.
4. El usuario es redirigido a Mercado Pago mediante `init_point` o `sandbox_init_point`.
5. Mercado Pago envía webhooks a `POST /webhook/mercadopago?source_news=webhooks`.
6. El backend valida `x-signature` con el validador oficial del SDK, consulta el pago real y actualiza la orden de forma idempotente.
7. El retorno del navegador pasa por `GET /api/mp/retorno/{success|failure|pending}`.
8. El backend verifica el pago antes de redirigir al frontend.
9. La página de éxito consulta `GET /api/ordenes/{id}/estado-pago`; no confía en el query string.

## Endpoints relevantes

- `POST /api/ordenes`: crea orden, reserva stock y devuelve `init_point`.
- `POST /webhook/mercadopago`: recibe y valida notificaciones.
- `GET /api/mp/retorno/{estado}`: puente de retorno; verifica el pago y redirige.
- `GET /api/ordenes/{id}/estado-pago`: estado resumido para la pantalla de éxito.

## Estados procesados

- `approved`: confirma la orden una sola vez.
- `rejected`, `cancelled`, `expired`: cancela la orden y repone stock si corresponde.
- `refunded`, `charged_back`: marca la orden como reembolsada y repone stock.
- `pending`, `in_process`, `authorized`: mantiene la reserva y responde `pending`.

## Pruebas

Desde `backend`:

```bash
./venv/bin/python -m unittest discover -s tests -v
```

Las pruebas cubren firma válida, `data.id` alfanumérico, encabezados faltantes, firma alterada, secreto faltante y tolerancia de timestamp.

## Validación humana obligatoria

1. Completar `MERCADOPAGO_ACCESS_TOKEN`, `MERCADOPAGO_WEBHOOK_SECRET`, `PUBLIC_API_URL` y `FRONTEND_URL` en `backend/.env`.
2. Configurar en Mercado Pago la URL de webhook pública y el evento **Payments**.
3. Probar con credenciales de prueba: pago aprobado, rechazado y pendiente.
4. Verificar que el webhook llegue en menos de 22 segundos y responder 200/201.
5. Confirmar que una notificación duplicada no vuelva a descontar stock ni envíe correos duplicados.
6. Probar reembolso y contracargo.
7. Validar HTTPS, CORS, logs y alertas en el entorno de producción.
8. Revisar que `PUBLIC_API_URL` sea accesible desde Internet; Mercado Pago no acepta dominios locales.
