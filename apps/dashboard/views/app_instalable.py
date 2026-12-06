"""SISTRA-UP como aplicación instalable en el celular (pedido del PO, 6/12/2026).

Dos archivos públicos que pide el navegador para ofrecer «Instalar» o «Agregar
a inicio»: el manifiesto (nombre, ícono, color) y el service worker. El service
worker no guarda pantallas ni datos en el teléfono: solo muestra una página de
«Sin conexión» cuando no hay internet, para no dejar información de un usuario
en un celular prestado.
"""

from django.http import HttpResponse, JsonResponse
from django.templatetags.static import static
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

NOMBRE = 'SISTRA-UP'
COLOR = '#AD3333'


@require_GET
def manifiesto(request):
    respuesta = JsonResponse({
        'name': NOMBRE,
        'short_name': NOMBRE,
        'description': 'Sistema de Trámites de Trabajo Social · Universidad de Pamplona',
        'lang': 'es-CO',
        'start_url': '/',
        'scope': '/',
        'display': 'standalone',
        'orientation': 'portrait',
        'background_color': '#FFFFFF',
        'theme_color': COLOR,
        'icons': [
            {'src': static('img/app-192.png'), 'sizes': '192x192', 'type': 'image/png'},
            {'src': static('img/app-512.png'), 'sizes': '512x512', 'type': 'image/png'},
            {'src': static('img/app-512-recortable.png'), 'sizes': '512x512',
             'type': 'image/png', 'purpose': 'maskable'},
        ],
    }, json_dumps_params={'ensure_ascii': False})
    respuesta['Content-Type'] = 'application/manifest+json'
    return respuesta


PAGINA_SIN_CONEXION = (
    '<!DOCTYPE html><html lang="es"><head><meta charset="UTF-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    f'<meta name="theme-color" content="{COLOR}"><title>{NOMBRE}</title></head>'
    '<body style="margin:0;font-family:system-ui,sans-serif;background:#F4F5F8;color:#1F2430">'
    f'<div style="background:{COLOR};color:#fff;padding:18px 20px;font-weight:700">{NOMBRE}</div>'
    '<div style="padding:32px 20px;max-width:420px">'
    '<h1 style="font-size:20px;margin:0 0 8px">Sin conexión</h1>'
    '<p style="margin:0 0 20px;color:#4B5263">Revisa tu internet e inténtalo de nuevo.</p>'
    f'<button onclick="location.reload()" style="background:{COLOR};color:#fff;border:0;'
    'border-radius:6px;padding:10px 18px;font-size:15px">Reintentar</button>'
    '</div></body></html>'
)

SERVICE_WORKER = """// SISTRA-UP · solo muestra «Sin conexión» si no hay internet; no guarda nada.
const PAGINA_SIN_CONEXION = %s;
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (evento) => evento.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (evento) => {
  const pedido = evento.request;
  if (pedido.method !== 'GET' || pedido.mode !== 'navigate') return;
  evento.respondWith(
    fetch(pedido).catch(() => new Response(PAGINA_SIN_CONEXION, {
      headers: { 'Content-Type': 'text/html; charset=utf-8' },
    }))
  );
});
"""


@never_cache
@require_GET
def service_worker(request):
    import json

    respuesta = HttpResponse(
        SERVICE_WORKER % json.dumps(PAGINA_SIN_CONEXION, ensure_ascii=False),
        content_type='application/javascript; charset=utf-8',
    )
    respuesta['Service-Worker-Allowed'] = '/'
    return respuesta
