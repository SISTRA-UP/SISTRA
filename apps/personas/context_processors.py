"""Carreras del estudiante para el botón «Cambiar carrera» de la barra (pedido del PO, 5/12/2026).

Solo se calcula si la plantilla lo usa, y solo hay botón cuando el estudiante
tiene más de una carrera activa.
"""

from functools import cache

from apps.personas.services import CLAVE_INSCRIPCION_SESION, inscripciones_activas


def carreras_del_estudiante(request):
    usuario = getattr(request, 'user', None)
    if not usuario or not usuario.is_authenticated:
        return {}

    @cache
    def carreras():
        if not hasattr(usuario, 'estudiante'):
            return []
        activas = list(inscripciones_activas(usuario))
        if len(activas) < 2:
            return []
        actual = str(request.session.get(CLAVE_INSCRIPCION_SESION, ''))
        return [{'inscripcion': i, 'actual': str(i.pk) == actual} for i in activas]

    return {'carreras_estudiante': carreras}
