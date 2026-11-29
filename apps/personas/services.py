"""Servicios comunes de selección de carrera para estudiantes (Tarea B7)."""
from django.shortcuts import redirect

from .models import EstadoInscripcion, EstudianteCarrera

CLAVE_INSCRIPCION_SESION = 'sistra_inscripcion_activa'
CLAVE_ELECCION_FORZADA = 'sistra_eleccion_carrera_forzada'
CLAVE_VARIAS_CARRERAS_SESION = 'sistra_tiene_varias_carreras'


def inscripciones_activas(usuario):
    """Devuelve las inscripciones activas del perfil estudiante, ordenadas."""
    estudiante = getattr(usuario, 'estudiante', None)
    if not estudiante:
        return EstudianteCarrera.objects.none()
    return EstudianteCarrera.objects.filter(
        estudiante=estudiante,
        estado=EstadoInscripcion.ACTIVO,
    ).select_related('carrera__facultad').order_by('carrera__nombre')


def inscripcion_activa(request):
    """Obtiene la inscripción elegida y la valida contra el estudiante y su estado.

    Cuando existe una sola inscripción se guarda automáticamente. Cuando existen
    varias y no hay una selección válida, devuelve la redirección a la pantalla
    obligatoria de elección. Los perfiles no estudiantes reciben ``None`` para
    que el comportamiento del Director y del Administrador no cambie.
    """
    usuario = request.user
    if not getattr(usuario, 'is_authenticated', False):
        return None
    estudiante = getattr(usuario, 'estudiante', None)
    if not estudiante:
        return None

    activas = list(inscripciones_activas(usuario))
    request.session[CLAVE_VARIAS_CARRERAS_SESION] = len(activas) > 1
    seleccionada_id = request.session.get(CLAVE_INSCRIPCION_SESION)
    elegida = next(
        (inscripcion for inscripcion in activas
         if str(inscripcion.pk) == str(seleccionada_id)),
        None,
    )
    if elegida:
        return elegida

    # La selección anterior pudo quedar inactiva o no pertenecer al estudiante.
    if seleccionada_id is not None:
        request.session.pop(CLAVE_INSCRIPCION_SESION, None)
        request.session[CLAVE_ELECCION_FORZADA] = True

    if len(activas) == 1 and not request.session.get(CLAVE_ELECCION_FORZADA):
        request.session[CLAVE_INSCRIPCION_SESION] = activas[0].pk
        return activas[0]
    if len(activas) > 1 or (activas and request.session.get(CLAVE_ELECCION_FORZADA)):
        return redirect('usuarios:seleccionar_carrera')
    return None


def guardar_inscripcion(request, inscripcion):
    """Guarda una inscripción previamente validada en la sesión."""
    request.session[CLAVE_INSCRIPCION_SESION] = inscripcion.pk
    request.session.modified = True
