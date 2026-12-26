'use client';
import { Suspense, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useCart } from '@/context/CartContext';
import Link from 'next/link';
import CartPanel from '@/components/CartPanel';
import { API_URL } from '@/lib/config';
import { calcularPrecioSinImpuestos, formatoARS } from '@/lib/format';
import {
  resolverCuotasEfectivasProducto,
  resolverCuotasSinInteresEfectivas,
  useConfigPagos,
} from '@/lib/useConfigPagos';

const MP_ALLOWED_TLDS = ['com', 'com.ar', 'com.br', 'com.mx', 'com.co', 'com.pe', 'com.uy', 'cl'];
const CHECKOUT_IDEM_STORAGE_KEY = 'electrostore_checkout_idempotency';
const CHECKOUT_FETCH_TIMEOUT_MS = 25000;

function esInitPointMercadoPagoValido(rawUrl: unknown): rawUrl is string {
  if (typeof rawUrl !== 'string' || !rawUrl.trim()) return false;
  if (/[\x00-\x1f\x7f]/.test(rawUrl)) return false;
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== 'https:') return false;
    if (parsed.username || parsed.password || parsed.port) return false;
    const host = parsed.hostname.toLowerCase();
    return MP_ALLOWED_TLDS.some(
      (tld) => host === `mercadopago.${tld}` || host.endsWith(`.mercadopago.${tld}`)
    );
  } catch {
    return false;
  }
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    // Formato UUID v4 (RFC 4122) usando CSPRNG
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  }
  throw new Error('Web Crypto API no disponible para generar Idempotency-Key segura');
}

type Sugerencia = {
  id: string;
  nombre: string;
  departamento?: string;
  display?: string;
};

type GeorefEntidad = {
  id: string;
  nombre: string;
  departamento?: { nombre?: string };
};

function CheckoutContent() {
  const searchParams = useSearchParams();
  const { cart } = useCart();
  const idempotencyRef = useRef<{ signature: string; key: string } | null>(null);
  const [envioConfirmado, setEnvioConfirmado] = useState(false);
  const [procesando, setProcesando] = useState(false);
  const [tipoEnvio, setTipoEnvio] = useState<'retiro_local' | 'envio_domicilio'>('retiro_local');
  const [bannerRechazadoOculto, setBannerRechazadoOculto] = useState(false);
  const [errorCheckout, setErrorCheckout] = useState<string | null>(null);
  const mostrarBannerRechazado =
    searchParams.get('pago') === 'rechazado' && !bannerRechazadoOculto;

  const [nombre, setNombre] = useState('');
  const [apellido, setApellido] = useState('');
  const [dni, setDni] = useState('');
  const [telefono, setTelefono] = useState('');
  const [email, setEmail] = useState('');
  const [provincia, setProvincia] = useState('');
  const [localidad, setLocalidad] = useState('');
  const [localidadInput, setLocalidadInput] = useState('');
  const [sugerenciasLocalidades, setSugerenciasLocalidades] = useState<Sugerencia[]>([]);
  const [mostrarSugerencias, setMostrarSugerencias] = useState(false);
  const [codigoPostal, setCodigoPostal] = useState('');
  const [calle, setCalle] = useState('');
  const [numero, setNumero] = useState('');
  const [piso, setPiso] = useState('');
  const [referencia, setReferencia] = useState('');

  const [costoEnvio, setCostoEnvio] = useState<number>(0);
  const [envioCotizado, setEnvioCotizado] = useState(false);
  const [calculandoEnvio, setCalculandoEnvio] = useState(false);

  const esEnvioGratis = cart.length > 0 && cart.every((item) => Boolean(item.envio_gratis));
  const tieneAlgunEnvioGratis = cart.some((item) => Boolean(item.envio_gratis));
  const esCarritoMixtoEnvio = tieneAlgunEnvioGratis && !esEnvioGratis;

  const configPagos = useConfigPagos();
  const cuotasPorItem = cart.map((item) =>
    resolverCuotasEfectivasProducto(item, configPagos.cuotas_disponibles)
  );
  const maxCuotasOrden =
    cuotasPorItem.length > 0
      ? Math.min(...cuotasPorItem)
      : (configPagos.cuotas_disponibles[configPagos.cuotas_disponibles.length - 1] ?? 1);
  const esCarritoMixtoCuotas = new Set(cuotasPorItem).size > 1;
  const cuotasSinInteresOrden = resolverCuotasSinInteresEfectivas(
    maxCuotasOrden,
    configPagos.max_cuotas_sin_interes_cuenta
  );

  // Cálculo dinámico del envío por CP con debounce (300ms): solo con envío a
  // domicilio y CP de exactamente 4 dígitos. Si todos los productos del carrito
  // tienen envío gratis, el envío es $0 sin cotizar con Andreani.
  // Los setStates van dentro del callback (nunca síncronos en el cuerpo del effect).
  useEffect(() => {
    const cp = codigoPostal.trim();
    const habilitado = tipoEnvio === 'envio_domicilio' && cp.length === 4;
    let cancelado = false;

    const timeout = setTimeout(() => {
      if (!habilitado) {
        setCostoEnvio(0);
        setEnvioCotizado(false);
        setCalculandoEnvio(false);
        return;
      }
      if (esEnvioGratis) {
        setCostoEnvio(0);
        setEnvioCotizado(true);
        setCalculandoEnvio(false);
        return;
      }
      setCalculandoEnvio(true);
      setEnvioCotizado(false);
      fetch(`${API_URL}/api/envios/cotizar?cp_destino=${encodeURIComponent(cp)}&peso=2000&valor=0`)
        .then((res) => (res.ok ? res.json() : Promise.reject(new Error('Error cotizando el envío con Andreani'))))
        .then((data: { proveedor: string; cotizacion: { tarifaConIva: number; diasEntrega: number; estado: string } }) => {
          if (cancelado) return;
          const tarifa = Number(data?.cotizacion?.tarifaConIva) || 0;
          setCostoEnvio(tarifa);
          setEnvioCotizado(tarifa > 0);
          setCalculandoEnvio(false);
        })
        .catch((error) => {
          console.error('Error al cotizar el envío:', error);
          if (!cancelado) {
            setCostoEnvio(0);
            setEnvioCotizado(false);
            setCalculandoEnvio(false);
          }
        });
    }, 300);

    return () => {
      cancelado = true;
      clearTimeout(timeout);
    };
  }, [codigoPostal, tipoEnvio, esEnvioGratis]);

  const subtotal = cart.reduce((acc, item) => acc + (item.precio * (item.cantidad || 1)), 0);
  const subtotalSinImpuestos = Math.round(
    cart.reduce(
      (acc, item) =>
        acc +
        calcularPrecioSinImpuestos(
          item.precio * (item.cantidad || 1),
          item.alicuota_iva ?? 21
        ),
      0
    ) * 100
  ) / 100;
  const costoEnvioAplicado =
    tipoEnvio === 'envio_domicilio' && !esEnvioGratis ? costoEnvio : 0;
  const totalFinal = subtotal + costoEnvioAplicado;

  const confirmarEnvio = (e: React.FormEvent) => {
    e.preventDefault();
    setErrorCheckout(null);
    setEnvioConfirmado(true);
  };

  const buscarLocalidades = async (valor: string) => {
    if (valor.length < 3 || !provincia.trim()) {
      setSugerenciasLocalidades([]);
      setMostrarSugerencias(false);
      return;
    }

    try {
      const [localidadesRes, municipiosRes] = await Promise.all([
        fetch(`https://apis.datos.gob.ar/georef/api/localidades?provincia=${encodeURIComponent(provincia)}&nombre=${encodeURIComponent(valor)}&max=5`),
        fetch(`https://apis.datos.gob.ar/georef/api/municipios?provincia=${encodeURIComponent(provincia)}&nombre=${encodeURIComponent(valor)}&max=5`)
      ]);

      const [localidadesData, municipiosData]: [
        { localidades?: GeorefEntidad[] },
        { municipios?: GeorefEntidad[] }
      ] = await Promise.all([
        localidadesRes.json(),
        municipiosRes.json()
      ]);

      const resultados: Array<{id: string, nombre: string, departamento: string, display: string}> = [];

      // Procesar localidades
      if (localidadesData.localidades) {
        localidadesData.localidades.forEach((loc) => {
          const depto = loc.departamento?.nombre || '';
          resultados.push({
            id: `loc-${loc.id}`,
            nombre: loc.nombre,
            departamento: depto,
            display: depto ? `${loc.nombre} (${depto})` : loc.nombre
          });
        });
      }

      // Procesar municipios
      if (municipiosData.municipios) {
        municipiosData.municipios.forEach((mun) => {
          const depto = mun.departamento?.nombre || '';
          const display = depto ? `${mun.nombre} (${depto})` : mun.nombre;
          // Evitar duplicados por nombre
          if (!resultados.some(r => r.nombre.toLowerCase() === mun.nombre.toLowerCase())) {
            resultados.push({
              id: `mun-${mun.id}`,
              nombre: mun.nombre,
              departamento: depto,
              display
            });
          }
        });
      }

      // Limitar a 5 resultados
      const sugerencias = resultados.slice(0, 5);

      if (sugerencias.length > 0) {
        setSugerenciasLocalidades(sugerencias);
        setMostrarSugerencias(true);
      } else {
        // Fallback: permitir usar el texto escrito manualmente
        setSugerenciasLocalidades([{
          id: 'manual',
          nombre: valor,
          departamento: '',
          display: `Usar "${valor}" (Escrito manualmente)`
        }]);
        setMostrarSugerencias(true);
      }
    } catch (error) {
      console.error('Error al buscar localidades:', error);
      // Fallback en caso de error de red
      setSugerenciasLocalidades([{
        id: 'manual',
        nombre: valor,
        departamento: '',
        display: `Usar "${valor}" (Escrito manualmente)`
      }]);
      setMostrarSugerencias(true);
    }
  };

  const seleccionarLocalidad = (loc: Sugerencia) => {
    const valorAGuardar = loc.display || loc.nombre;
    setLocalidad(valorAGuardar);
    setLocalidadInput(valorAGuardar);
    setSugerenciasLocalidades([]);
    setMostrarSugerencias(false);
    setEnvioConfirmado(false);
  };

  const obtenerOGenerarIdempotencyKey = (signature: string): string => {
    if (idempotencyRef.current && idempotencyRef.current.signature === signature) {
      return idempotencyRef.current.key;
    }
    try {
      const guardado = sessionStorage.getItem(CHECKOUT_IDEM_STORAGE_KEY);
      if (guardado) {
        const parsed = JSON.parse(guardado) as { signature?: unknown; key?: unknown };
        if (
          parsed.signature === signature &&
          typeof parsed.key === 'string' &&
          parsed.key.length >= 16
        ) {
          idempotencyRef.current = { signature, key: parsed.key };
          return parsed.key;
        }
      }
    } catch {
      // Ignorar errores de sessionStorage en navegadores restrictivos
    }
    const nuevaKey = generateIdempotencyKey();
    idempotencyRef.current = { signature, key: nuevaKey };
    try {
      sessionStorage.setItem(
        CHECKOUT_IDEM_STORAGE_KEY,
        JSON.stringify({ signature, key: nuevaKey })
      );
    } catch {
      // Ignorar errores de sessionStorage
    }
    return nuevaKey;
  };

  const limpiarIdempotencyKey = () => {
    idempotencyRef.current = null;
    try {
      sessionStorage.removeItem(CHECKOUT_IDEM_STORAGE_KEY);
    } catch {
      // Ignorar errores de sessionStorage
    }
  };

  const handleCheckout = async () => {
    if (cart.length === 0 || procesando) return;
    setErrorCheckout(null);

    const telefonoLimpio = telefono.replace(/\D/g, '');

    // Validación para envío a domicilio
    if (tipoEnvio === 'envio_domicilio') {
      if (
        !provincia.trim() ||
        !(localidad.trim() || localidadInput.trim()) ||
        !calle.trim() ||
        !numero.trim() ||
        !codigoPostal.trim()
      ) {
        setErrorCheckout('Por favor completá todos los campos obligatorios del domicilio de entrega.');
        return;
      }
      if (
        codigoPostal.trim().length !== 4 ||
        calculandoEnvio ||
        (!esEnvioGratis && (!envioCotizado || costoEnvio <= 0))
      ) {
        setErrorCheckout('Ingresá un código postal de 4 dígitos para calcular el costo de envío.');
        return;
      }
    }

    const localidadFinal = (localidad.trim() || localidadInput.trim());
    const linea1 = `${calle.trim()} ${numero.trim()}${piso.trim() ? `, ${piso.trim()}` : ''}`;

    const direccionEnvio =
      tipoEnvio === 'envio_domicilio'
        ? {
            linea1,
            ciudad: localidadFinal,
            region: provincia.trim(),
            codigo_postal: codigoPostal.trim(),
            pais: 'AR',
            provincia,
            localidad: localidadFinal,
            calle: calle.trim(),
            numero: numero.trim(),
            piso: piso.trim() || null,
            indicaciones: referencia.trim() || null,
            nombre_destinatario: `${nombre.trim()} ${apellido.trim()}`.trim(),
            dni_destinatario: dni.trim(),
            telefono_destinatario: telefonoLimpio,
            email_destinatario: email.trim(),
          }
        : null;

    const itemsPayload = cart.map((item) => ({
      producto_id: item.id,
      cantidad: item.cantidad || 1,
    }));
    const firmaCheckout = JSON.stringify({
      items: [...itemsPayload].sort((a, b) => a.producto_id - b.producto_id),
      tipo_envio: tipoEnvio,
      email: email.trim().toLowerCase(),
      cp: tipoEnvio === 'envio_domicilio' ? codigoPostal.trim() : '',
    });
    const idempotencyKey = obtenerOGenerarIdempotencyKey(firmaCheckout);

    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), CHECKOUT_FETCH_TIMEOUT_MS);
    setProcesando(true);

    try {
      const respuesta = await fetch(`${API_URL}/api/ordenes`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'Idempotency-Key': idempotencyKey,
        },
        signal: controller.signal,
        body: JSON.stringify({
          items: itemsPayload,
          tipo_envio: tipoEnvio,
          direccion_envio: direccionEnvio ? JSON.stringify(direccionEnvio) : null,
          cliente_nombre: nombre.trim(),
          cliente_apellido: apellido.trim(),
          cliente_email: email.trim(),
          cliente_telefono: telefonoLimpio,
          cliente_dni: dni.trim() || null,
        }),
      });
      if (!respuesta.ok) {
        if (respuesta.status === 400 || respuesta.status === 409 || respuesta.status === 422) {
          limpiarIdempotencyKey();
        }
        let mensaje = `Error ${respuesta.status} al crear la orden`;
        try {
          const errorBackend = await respuesta.json();
          if (typeof errorBackend?.detail === 'string') {
            mensaje = errorBackend.detail;
          } else if (Array.isArray(errorBackend?.detail)) {
            const detalles = errorBackend.detail
              .map((item: { msg?: string }) => item?.msg)
              .filter(Boolean)
              .join(' ');
            if (detalles) mensaje = detalles;
          }
        } catch {
          // La respuesta no era JSON; conservamos el mensaje por defecto.
        }
        throw new Error(mensaje);
      }

      const data = await respuesta.json();
      if (!esInitPointMercadoPagoValido(data?.init_point)) {
        throw new Error('Mercado Pago no devolvió un enlace de pago válido');
      }

      limpiarIdempotencyKey();

      if (data?.id && typeof data?.comprobante_token === 'string' && data.comprobante_token) {
        try {
          sessionStorage.setItem(`comprobante_token_${data.id}`, data.comprobante_token);
        } catch {
          // Ignorar errores de almacenamiento en navegadores con restricciones
        }
      }

      window.location.href = data.init_point;
    } catch (error) {
      console.error('Error al crear la orden:', error);
      if (error instanceof DOMException && error.name === 'AbortError') {
        setErrorCheckout('El servidor tardó demasiado en responder. Intentá nuevamente.');
      } else {
        setErrorCheckout(error instanceof Error ? error.message : 'Error al procesar el pago.');
      }
    } finally {
      window.clearTimeout(timeoutId);
      setProcesando(false);
    }
  };

  if (cart.length === 0) {
    return (
      <div className="max-w-md mx-auto mt-16 text-center bg-white p-8 rounded-xl shadow-sm border border-gray-100">
        <h2 className="text-xl font-bold text-slate-800 mb-5">Tu carrito está vacío</h2>
        <Link href="/" className="bg-blue-600 text-white px-6 py-2.5 rounded-lg font-bold text-sm hover:bg-blue-700 transition-colors">Volver al catálogo</Link>
      </div>
    );
  }

  // Foco de inputs cambiado a ring-blue-600
  const inputClass = "border border-gray-300 p-2.5 rounded-md w-full text-sm focus:outline-none focus:ring-2 focus:ring-blue-600 bg-gray-50 focus:bg-white transition-colors";

  return (
    <div className="max-w-4xl mx-auto mt-8 p-4 mb-12">
      <h2 className="text-2xl font-extrabold text-slate-900 mb-6">Completar Compra</h2>

      {mostrarBannerRechazado && (
        <div
          role="alert"
          className="mb-6 flex items-start justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900"
        >
          <div>
            <p className="font-bold">El pago no se completó en Mercado Pago</p>
            <p className="mt-0.5 text-amber-800">
              Tu compra fue cancelada o rechazada. Podés revisar tus datos o elegir otro medio de pago e intentarlo nuevamente.
            </p>
          </div>
          <button
            type="button"
            aria-label="Cerrar aviso de pago rechazado"
            onClick={() => setBannerRechazadoOculto(true)}
            className="shrink-0 rounded-md px-2 py-1 text-xs font-semibold text-amber-800 hover:bg-amber-100"
          >
            ✕
          </button>
        </div>
      )}

      {errorCheckout && (
        <div
          role="alert"
          aria-live="assertive"
          className="mb-6 flex items-start justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"
        >
          <p className="font-medium">{errorCheckout}</p>
          <button
            type="button"
            aria-label="Cerrar mensaje de error"
            onClick={() => setErrorCheckout(null)}
            className="shrink-0 rounded-md px-2 py-1 text-xs font-semibold text-red-700 hover:bg-red-100"
          >
            ✕
          </button>
        </div>
      )}

      <div className="flex flex-col lg:flex-row gap-6">
        
        <div className="flex-1">
          <form onSubmit={confirmarEnvio} className="space-y-6 bg-white p-6 rounded-xl shadow-sm border border-gray-100">
            
            <div>
              <h3 className="text-lg font-bold text-slate-800 mb-3 border-b border-gray-100 pb-2">Datos del destinatario</h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                <input type="text" placeholder="Nombre" value={nombre} onChange={(e) => {setNombre(e.target.value); setEnvioConfirmado(false);}} required className={inputClass} />
                <input type="text" placeholder="Apellido" value={apellido} onChange={(e) => {setApellido(e.target.value); setEnvioConfirmado(false);}} required className={inputClass} />
                <input type="text" placeholder="DNI / CUIL" value={dni} onChange={(e) => {setDni(e.target.value); setEnvioConfirmado(false);}} required className={inputClass} />
                <input type="tel" placeholder="Teléfono" value={telefono} onChange={(e) => {setTelefono(e.target.value); setEnvioConfirmado(false);}} required className={inputClass} />
                <div className="md:col-span-2">
                  <input 
                    type="email" 
                    placeholder="Correo Electrónico" 
                    value={email} 
                    onChange={(e) => {setEmail(e.target.value); setEnvioConfirmado(false);}} 
                    required 
                    className={inputClass} 
                  />
                </div>
              </div>
            </div>

            <div>
              <h3 className="text-lg font-bold text-slate-800 mb-3 border-b border-gray-100 pb-2">2. Tipo de envío</h3>
              <div className="space-y-2">
                <label className="flex items-center gap-3 cursor-pointer p-3 border rounded-lg hover:bg-gray-50 transition-colors">
                  <input
                    type="radio"
                    name="tipoEnvio"
                    value="retiro_local"
                    checked={tipoEnvio === 'retiro_local'}
                    onChange={() => setTipoEnvio('retiro_local')}
                    className="w-4 h-4 text-blue-600 border-gray-300 focus:ring-blue-500 focus:ring-2"
                  />
                  <div>
                    <span className="font-medium text-slate-800">Retiro en el local</span>
                    <p className="text-xs text-gray-500 mt-0.5">Sin costo adicional - Coordina tu retiro</p>
                  </div>
                </label>
                <label className="flex items-center gap-3 cursor-pointer p-3 border rounded-lg hover:bg-gray-50 transition-colors">
                  <input
                    type="radio"
                    name="tipoEnvio"
                    value="envio_domicilio"
                    checked={tipoEnvio === 'envio_domicilio'}
                    onChange={() => setTipoEnvio('envio_domicilio')}
                    className="w-4 h-4 text-blue-600 border-gray-300 focus:ring-blue-500 focus:ring-2"
                  />
                  <div>
                    <span className="font-medium text-slate-800">Envío a domicilio</span>
                    <p className="text-xs text-gray-500 mt-0.5">Costo calculado según tu código postal</p>
                  </div>
                </label>
              </div>
            </div>

            <div>
              <h3 className="text-lg font-bold text-slate-800 mb-3 border-b border-gray-100 pb-2">3. Domicilio de entrega</h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 mb-3.5">
                <select
                  value={provincia}
                  onChange={(e) => {setProvincia(e.target.value); setEnvioConfirmado(false);}}
                  disabled={tipoEnvio === 'retiro_local'}
                  required={tipoEnvio === 'envio_domicilio'}
                  className={`${inputClass} disabled:opacity-50 disabled:bg-slate-100 disabled:text-slate-400 disabled:cursor-not-allowed`}
                >
                  <option value="" disabled>Selecciona tu provincia...</option>
                  {[
                    'Ciudad Autónoma de Buenos Aires', 'Buenos Aires', 'Catamarca', 'Chaco', 'Chubut', 'Córdoba', 'Corrientes', 'Entre Ríos', 'Formosa', 'Jujuy', 'La Pampa', 'La Rioja', 'Mendoza', 'Misiones', 'Neuquén', 'Río Negro', 'Salta', 'San Juan', 'San Luis', 'Santa Cruz', 'Santa Fe', 'Santiago del Estero', 'Tierra del Fuego', 'Tucumán'
                  ].map((p) => (
                    <option key={p} value={p}>{p}</option>
                  ))}
                </select>
                <div className="relative">
                  <input
                    type="text"
                    placeholder="Localidad / Ciudad"
                    value={localidadInput}
                     onChange={(e) => {
                       const valor = e.target.value;
                       setLocalidadInput(valor);
                       setLocalidad(valor); // Limpiar localidad guardada si edita manualmente
                       setEnvioConfirmado(false);
                       buscarLocalidades(valor);
                     }}
                    onFocus={() => {
                      if (sugerenciasLocalidades.length > 0) setMostrarSugerencias(true);
                    }}
                    onBlur={() => setTimeout(() => setMostrarSugerencias(false), 200)}
                    disabled={tipoEnvio === 'retiro_local'}
                    required={tipoEnvio === 'envio_domicilio'}
                    className={`${inputClass} disabled:opacity-50 disabled:bg-slate-100 disabled:text-slate-400 disabled:cursor-not-allowed`}
                  />
                  {mostrarSugerencias && sugerenciasLocalidades.length > 0 && (
                    <ul className="absolute z-50 w-full mt-1 bg-white border border-gray-200 rounded-md shadow-md max-h-60 overflow-y-auto">
                      {sugerenciasLocalidades.map((loc) => (
                        <li
                          key={loc.id}
                          onClick={() => seleccionarLocalidad(loc)}
                          className={`px-3 py-2 hover:bg-blue-50 cursor-pointer text-sm border-b last:border-0 ${
                            loc.id === 'manual' 
                              ? 'text-amber-700 bg-amber-50 font-medium' 
                              : 'text-slate-700'
                          }`}
                        >
                          {loc.display}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <input type="text" placeholder="Calle" value={calle} onChange={(e) => {setCalle(e.target.value); setEnvioConfirmado(false);}} disabled={tipoEnvio === 'retiro_local'} required={tipoEnvio === 'envio_domicilio'} className={`${inputClass} disabled:opacity-50 disabled:bg-slate-100 disabled:text-slate-400 disabled:cursor-not-allowed`} />
                <div className="grid grid-cols-2 gap-3.5">
                  <input type="text" placeholder="Número" value={numero} onChange={(e) => {setNumero(e.target.value); setEnvioConfirmado(false);}} disabled={tipoEnvio === 'retiro_local'} required={tipoEnvio === 'envio_domicilio'} className={`${inputClass} disabled:opacity-50 disabled:bg-slate-100 disabled:text-slate-400 disabled:cursor-not-allowed`} />
                  <input type="text" placeholder="Piso/Dpto (Opcional)" value={piso} onChange={(e) => {setPiso(e.target.value); setEnvioConfirmado(false);}} disabled={tipoEnvio === 'retiro_local'} className={`${inputClass} disabled:opacity-50 disabled:bg-slate-100 disabled:text-slate-400 disabled:cursor-not-allowed`} />
                </div>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                <input type="text" placeholder="Código Postal" value={codigoPostal} onChange={(e) => {setCodigoPostal(e.target.value); setEnvioConfirmado(false);}} disabled={tipoEnvio === 'retiro_local'} required={tipoEnvio === 'envio_domicilio'} maxLength={4} inputMode="numeric" className={`${inputClass} disabled:opacity-50 disabled:bg-slate-100 disabled:text-slate-400 disabled:cursor-not-allowed`} />
                <input type="text" placeholder="Indicaciones (Opcional)" value={referencia} onChange={(e) => {setReferencia(e.target.value); setEnvioConfirmado(false);}} disabled={tipoEnvio === 'retiro_local'} className={`${inputClass} disabled:opacity-50 disabled:bg-slate-100 disabled:text-slate-400 disabled:cursor-not-allowed`} />
              </div>
            </div>

            {!envioConfirmado ? (
              <button type="submit" className="w-full bg-slate-900 text-white py-3 rounded-lg font-bold text-sm hover:bg-black transition-colors shadow-sm">
                Continuar a Facturación
              </button>
            ) : (
              <div className="bg-blue-50 border border-blue-200 text-blue-800 p-3 rounded-lg flex items-center justify-center font-medium text-sm">
                ✓ Datos de envío confirmados. Procede con el pago.
              </div>
            )}
          </form>
        </div>

        <div className="w-full lg:w-[340px]">
          <div className="bg-white p-5 rounded-xl shadow-sm border border-gray-100 sticky top-24">
            <h3 className="text-base font-bold text-slate-800 mb-3 border-b border-gray-100 pb-2">Resumen de compra</h3>
            
            <div className="space-y-2.5 mb-5 max-h-56 overflow-y-auto pr-2 text-sm">
              {cart.map(item => (
                <div key={item.id} className="flex justify-between">
                  <span className="text-gray-600">{item.cantidad}x {item.nombre}</span>
                  <span className="font-bold text-slate-800">{formatoARS(item.precio * (item.cantidad || 1))}</span>
                </div>
              ))}
            </div>

            <div className="border-t border-gray-100 pt-4 space-y-2 text-sm">
              <div className="flex justify-between text-gray-600">
                <span>Productos</span>
                <span>{formatoARS(subtotal)}</span>
              </div>
              <div className="flex justify-between text-[11px] text-slate-400">
                <span>Precio sin Impuestos Nacionales</span>
                <span className="tabular-nums">{formatoARS(subtotalSinImpuestos)}</span>
              </div>
              <div className="flex justify-between text-gray-600">
                <span>Envío ({tipoEnvio === 'retiro_local' ? 'Retiro en local' : 'Envío a domicilio'})</span>
                {tipoEnvio === 'retiro_local' ? (
                  <span className="text-gray-400 text-xs">Sin costo</span>
                ) : esEnvioGratis ? (
                  <span className="text-emerald-700 font-bold">Gratis</span>
                ) : calculandoEnvio ? (
                  <span className="text-gray-400 text-xs">Calculando...</span>
                ) : envioCotizado && costoEnvio > 0 ? (
                  <span className="text-blue-600 font-bold">+ {formatoARS(costoEnvio)}</span>
                ) : (
                  <span className="text-gray-400 text-xs">Ingresa tu CP</span>
                )}
              </div>
              {tipoEnvio === 'envio_domicilio' && esCarritoMixtoEnvio && (
                <p className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded-md px-2.5 py-1.5 leading-snug">
                  El envío gratis aplica únicamente cuando todos los productos del carrito lo incluyen.
                </p>
              )}
              {esCarritoMixtoCuotas && (
                <p className="text-[11px] text-blue-800 bg-blue-50 border border-blue-200 rounded-md px-2.5 py-1.5 leading-snug">
                  Tu carrito combina productos con distintos límites de cuotas. Para esta orden Mercado Pago aplicará{' '}
                  <strong>
                    {maxCuotasOrden === 1
                      ? 'solo 1 pago'
                      : cuotasSinInteresOrden > 1
                        ? `hasta ${maxCuotasOrden} cuotas (${cuotasSinInteresOrden} sin interés)`
                        : `hasta ${maxCuotasOrden} cuotas con tarjeta`}
                  </strong>{' '}
                  (el menor límite del carrito).
                </p>
              )}
              {!esCarritoMixtoCuotas && maxCuotasOrden === 1 && (
                <p className="text-[11px] text-slate-600 bg-slate-50 border border-slate-200 rounded-md px-2.5 py-1.5 leading-snug">
                  Financiación de esta orden: <strong>Solo 1 pago</strong> en Mercado Pago.
                </p>
              )}
              <div className="flex justify-between font-extrabold text-xl pt-3 mt-3 border-t border-gray-200 text-slate-900">
                <span>Total estimado</span>
                <span>{formatoARS(totalFinal)}</span>
              </div>
              <p className="text-[11px] text-gray-500">
                El precio final y el envío se confirman en el servidor al generar la orden.
              </p>
            </div>

            <div className="mt-5">
              <button 
                type="button" 
                onClick={handleCheckout} 
                disabled={!envioConfirmado || procesando} 
                className={`w-full text-white py-3 rounded-lg font-bold transition-all shadow-sm text-sm flex justify-center items-center gap-2 ${!envioConfirmado ? 'bg-gray-200 text-gray-400 cursor-not-allowed shadow-none' : procesando ? 'bg-blue-400 cursor-wait' : 'bg-[#009EE3] hover:bg-[#0088C4]'}`}
              >
                {procesando ? 'Procesando...' : (
                  <>Pagar con Mercado Pago</>
                )}
              </button>
              <Link href="/" className="block text-center text-xs text-gray-500 hover:text-gray-800 underline mt-3">Modificar carrito</Link>
            </div>
          </div>
        </div>

      </div>

      <CartPanel />
    </div>
  );
}

export default function CheckoutPage() {
  return (
    <Suspense
      fallback={
        <div className="max-w-4xl mx-auto mt-16 p-4 text-center text-sm text-slate-500">
          Cargando checkout...
        </div>
      }
    >
      <CheckoutContent />
    </Suspense>
  );
}