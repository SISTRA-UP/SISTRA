"""Dirección de SISTRA para los correos (H-07)."""

from django.conf import settings
from django.urls import reverse


def direccion_de_ingreso(request=None):
    """URL completa de la página de ingreso, o '' si no se conoce."""
    base = getattr(settings, 'SISTRA_URL', '') or next(
        (origen for origen in settings.CSRF_TRUSTED_ORIGINS if origen.startswith('https://')), '')
    if base:
        return base.rstrip('/') + reverse('usuarios:login')
    if request is not None:
        return request.build_absolute_uri(reverse('usuarios:login'))
    return ''


def linea_de_ingreso(request=None):
    """«Ingresa en: …» para el cuerpo del correo, o '' si no hay dirección."""
    direccion = direccion_de_ingreso(request)
    return f'Ingresa en: {direccion}\n' if direccion else ''
