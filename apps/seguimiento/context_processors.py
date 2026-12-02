"""Campana de notificaciones de la barra superior en todas las pantallas (H-02).

Antes solo el Inicio armaba la lista: en las demás pantallas la campana decía 0
aunque hubiera avisos sin leer. Los valores se calculan solo si la plantilla
los usa (las páginas de error no tocan la base).
"""

from functools import cache

from apps.seguimiento.models import Notificacion


def notificaciones(request):
    usuario = getattr(request, 'user', None)
    if not usuario or not usuario.is_authenticated:
        return {}

    @cache
    def sin_leer():
        return Notificacion.objects.filter(usuario=usuario, fecha_lectura__isnull=True)

    @cache
    def total():
        return sin_leer().count()

    @cache
    def lista():
        return list(sin_leer().order_by('-fecha_creacion')[:10])

    return {'campana_total': total, 'campana_lista': lista}
