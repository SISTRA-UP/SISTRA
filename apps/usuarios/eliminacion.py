"""Eliminar usuarios y estudiantes (pedido del PO, 6/12/2026, opción B).

Solo se elimina de verdad a quien no tiene nada registrado: una cuenta creada
por error o un estudiante cargado que nunca hizo nada. Lo que SISTRA creó al
registrarlo (perfil, inscripción, proceso vacío, avisos) se va con él.

No se elimina:
- a un Administrador, ni la propia cuenta;
- a quien tiene un trámite en curso (la misma regla de inactivar, D12);
- a quien tiene historial: propuestas (también las rechazadas, que siguen
  saliendo en los reportes), informes, decisiones, documentos o actividad en
  la auditoría. Todo eso apunta al usuario con ON DELETE RESTRICT (regla §17):
  el borrado falla, se deshace completo y se ofrece inactivar.
"""

from django.db import transaction
from django.db.models import ProtectedError

from apps.personas.models import Director, DirectorCarrera, Estudiante, EstudianteCarrera
from apps.procesos.models import ProcesoTrabajoSocial
from apps.seguimiento.models import Notificacion
from apps.usuarios.models import ROL_ADMINISTRADOR

ELIMINADO = 'eliminado'
QUITADO_DE_LA_CARRERA = 'quitado'
NO_SE_PUEDE = 'no_se_puede'

MSG_ADMINISTRADOR = 'Los Administradores no se pueden eliminar.'
MSG_PROPIA = 'No puedes eliminar tu propia cuenta.'
MSG_CON_HISTORIAL = (
    '{nombre} tiene información registrada en SISTRA (propuestas, informes o '
    'actividad) que se conserva en los reportes y la auditoría, así que no se '
    'puede eliminar. Puedes inactivarlo para que no vuelva a entrar.'
)


def motivo_para_no_eliminar(usuario, autor):
    """El mensaje que impide eliminar a `usuario`, o None si se puede intentar."""
    from apps.usuarios.views.roles import _motivo_para_no_inactivar

    if usuario.pk == autor.pk:
        return MSG_PROPIA
    if usuario.rol.nombre == ROL_ADMINISTRADOR:
        return MSG_ADMINISTRADOR
    return _motivo_para_no_inactivar(usuario, verbo='eliminar')


def eliminar(usuario, autor, carrera=None):
    """Elimina a `usuario` si no tiene historial. Devuelve (resultado, mensaje).

    Con `carrera` (lo usa el Director) solo se quita su inscripción en esa
    carrera; si el estudiante sigue inscrito en otra, la cuenta se queda.
    """
    motivo = motivo_para_no_eliminar(usuario, autor)
    if motivo:
        return NO_SE_PUEDE, motivo

    nombre = usuario.nombre
    try:
        with transaction.atomic():
            estudiante = Estudiante.objects.filter(usuario=usuario).first()
            if estudiante is not None:
                inscripciones = EstudianteCarrera.objects.filter(estudiante=estudiante)
                if carrera is not None:
                    inscripciones = inscripciones.filter(carrera=carrera)
                for inscripcion in inscripciones:
                    ProcesoTrabajoSocial.objects.filter(estudiante_carrera=inscripcion).delete()
                    inscripcion.delete()
                if EstudianteCarrera.objects.filter(estudiante=estudiante).exists():
                    return QUITADO_DE_LA_CARRERA, (
                        f'{nombre} ya no está inscrito en {carrera.nombre}. Su cuenta '
                        f'sigue activa porque está inscrito en otra carrera.'
                    )
                estudiante.delete()
            director = Director.objects.filter(usuario=usuario).first()
            if director is not None:
                DirectorCarrera.objects.filter(director=director).delete()
                director.delete()
            Notificacion.objects.filter(usuario=usuario).delete()
            usuario.delete()
    except ProtectedError:
        return NO_SE_PUEDE, MSG_CON_HISTORIAL.format(nombre=nombre)
    return ELIMINADO, f'Se eliminó a {nombre}.'
