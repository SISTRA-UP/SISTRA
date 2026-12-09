"""Middlewares de seguridad propios de SISTRA-13."""

from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.sessions.middleware import SessionMiddleware
from django.shortcuts import redirect
from django.urls import reverse


class SesionMiddleware(SessionMiddleware):
    """La de Django, salvo que no guarda la sesión cuando la vista marca
    `request.sin_renovar_sesion`. Con SESSION_SAVE_EVERY_REQUEST cada petición
    vuelve a contar los 10 minutos; la campana pregunta sola cada 30 segundos y
    eso no es actividad de la persona (PO, 8/12/2026)."""

    def process_response(self, request, response):
        if getattr(request, 'sin_renovar_sesion', False):
            return response
        return super().process_response(request, response)


class RenovarMarcadorSesionMiddleware:
    """Mantiene vigente el marcador mientras la sesión siga autenticada."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        usuario = getattr(request, 'user', None)
        if usuario is not None and usuario.is_authenticated:
            # Importación diferida para evitar acoplar la carga del middleware
            # con el módulo de vistas que también usa este middleware.
            from apps.usuarios.views.logueo import _marcar_sesion

            response = _marcar_sesion(response, usuario)
        return response


class CambioObligatorioContrasenaMiddleware:
    """Impide navegar por SISTRA con una contraseña temporal sin cambiarla."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = getattr(request, 'user', None)
        if (
            usuario is not None
            and usuario.is_authenticated
            and usuario.requiere_cambio_contrasena
        ):
            rutas_permitidas = {
                reverse('usuarios:cambiar_contrasena'),
                reverse('usuarios:logout'),
                reverse('usuarios:actividad_sesion'),
                # El navegador los pide solo; si se redirigen, la app instalable falla.
                reverse('dashboard:manifiesto'),
                reverse('dashboard:service_worker'),
            }
            ruta_static = urlsplit(settings.STATIC_URL).path.strip('/')
            prefijo_static = f'/{ruta_static}/' if ruta_static else ''
            es_archivo_estatico = bool(
                prefijo_static
                and (
                    request.path_info.startswith(prefijo_static)
                    or request.path_info == prefijo_static.rstrip('/')
                )
            )

            if request.path_info not in rutas_permitidas and not es_archivo_estatico:
                return redirect('usuarios:cambiar_contrasena')

        return self.get_response(request)
