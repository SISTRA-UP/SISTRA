import logging
from collections import Counter

from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.dashboard.services import evaluar_semaforo
from apps.informes.models import Informe
from apps.personas.models import DirectorCarrera
from apps.propuestas.forms.aprobacion import (
    RESULTADO_EXITO,
    RESULTADO_FALLO,
    obtener_limites_semaforo,
)
from apps.propuestas.models import EstadoTramite, Propuesta
from apps.parametrizacion import servicios as servicios_parametrizacion
from apps.seguimiento.models import Auditoria, HistorialEstado, Notificacion
from apps.usuarios.enlaces import linea_de_ingreso
from apps.usuarios.models import Estado

logger = logging.getLogger(__name__)

MSG_14_03 = 'Tienes {cantidad} registros en {nivel} esperando tu revisión.'

TIPOS_ALERTA_SEMAFORO = {
    'amarillo': 'SEMAFORO_AMARILLO',
    'rojo': 'SEMAFORO_ROJO',
}


def _fecha_inicio_revision(registro, es_propuesta):
    """Obtiene la fecha desde la cual el trámite entró al ciclo actual de revisión."""
    if registro.fecha_envio:
        return registro.fecha_envio

    filtro_tramite = {'propuesta': registro} if es_propuesta else {'informe': registro}
    ultimo_ingreso = (
        HistorialEstado.objects.filter(
            estado_nuevo=EstadoTramite.EN_REVISION,
            **filtro_tramite,
        )
        .order_by('-fecha_hora')
        .first()
    )
    if ultimo_ingreso:
        return ultimo_ingreso.fecha_hora

    return registro.fecha_actualizacion or registro.fecha_creacion


def _ya_notificado_en_ciclo(director_usuario, tipo_alerta, registro, es_propuesta):
    """Comprueba si ya existe un aviso de ese color en el ciclo actual de revisión."""
    filtro_enlace = {'propuesta': registro} if es_propuesta else {'informe': registro}
    ultima_notif = (
        Notificacion.objects.filter(
            usuario=director_usuario,
            tipo=tipo_alerta,
            **filtro_enlace,
        )
        .order_by('-fecha_creacion')
        .first()
    )
    if not ultima_notif:
        return False

    fecha_inicio = _fecha_inicio_revision(registro, es_propuesta)
    if fecha_inicio and ultima_notif.fecha_creacion < fecha_inicio:
        return False

    salio_despues = HistorialEstado.objects.filter(
        estado_anterior=EstadoTramite.EN_REVISION,
        fecha_hora__gte=ultima_notif.fecha_creacion,
        **filtro_enlace,
    ).exists()
    return not salio_despues


def _directores_activos_por_carrera(solo_director=None):
    """Mapa `{id_carrera: [usuarios]}`: una carrera puede tener varios Directores (H-09).
    Con `solo_director` queda solo ese usuario y sus carreras."""
    asignaciones = DirectorCarrera.objects.filter(
        activo=True,
        director__usuario__estado=Estado.ACTIVO,
        director__usuario__rol__estado=Estado.ACTIVO,
    ).select_related('director__usuario').order_by('pk')
    if solo_director is not None:
        asignaciones = asignaciones.filter(director__usuario=solo_director)

    mapa = {}
    for asig in asignaciones:
        mapa.setdefault(asig.carrera_id, []).append(asig.director.usuario)
    return mapa


def _enviar_correo_rojo(*, es_propuesta, registro, director, dias):
    """Correo al Director cuando un trámite pasa a rojo (PO, 7/12/2026: campana
    siempre, correo solo en rojo). Sale una vez por ciclo de revisión, junto con
    el aviso rojo de la campana. Si el correo falla, el aviso queda igual."""
    proceso = registro.proceso if es_propuesta else registro.propuesta.proceso
    estudiante = proceso.estudiante_carrera.estudiante.usuario.nombre
    tramite = 'propuesta' if es_propuesta else 'informe'
    articulo, pronombre = ('La', 'revísala') if es_propuesta else ('El', 'revísalo')
    try:
        send_mail(
            subject=f'SISTRA · {tramite.capitalize()} en rojo: {registro.codigo}',
            message=(
                f'Hola {director.nombre}.\n\n'
                f'{articulo} {tramite} {registro.codigo} de {estudiante} lleva '
                f'{dias} días en revisión y su semáforo está en rojo.\n\n'
                f'Por favor {pronombre} en SISTRA.\n'
                f'{linea_de_ingreso()}'
            ),
            from_email=None,
            recipient_list=[director.correo_institucional],
            fail_silently=False,
        )
    except Exception:
        logger.exception(
            'No se pudo enviar el correo de semáforo rojo a %s', director.correo_institucional
        )


def revisar_semaforo(solo_director=None):
    """Crea los avisos de semáforo amarillo y rojo que falten y devuelve cuántos.

    La usan el comando y la visita del Director (`RevisarSemaforoMiddleware`),
    así no hace falta programar una tarea diaria. Con `solo_director` revisa
    solo las carreras de ese Director.
    """
    ahora = timezone.now()
    limites = obtener_limites_semaforo()
    correo_en_rojo = servicios_parametrizacion.obtener('semaforo.correo_en_rojo') == '1'
    directores_por_carrera = _directores_activos_por_carrera(solo_director)
    carreras = list(directores_por_carrera)

    propuestas = (
        Propuesta.objects.filter(
            estado=EstadoTramite.EN_REVISION,
            archivada=False,
            proceso__estudiante_carrera__carrera_id__in=carreras,
        )
        .select_related('proceso__estudiante_carrera__estudiante__usuario')
        .order_by('pk')
    )
    informes = (
        Informe.objects.filter(
            estado=EstadoTramite.EN_REVISION,
            archivado=False,
            propuesta__proceso__estudiante_carrera__carrera_id__in=carreras,
        )
        .select_related('propuesta__proceso__estudiante_carrera__estudiante__usuario')
        .order_by('pk')
    )

    candidatos = []
    conteo_por_director_y_nivel = Counter()

    def agregar(registro, carrera_id, semaforo, es_propuesta):
        nivel = semaforo['nivel']
        if nivel not in TIPOS_ALERTA_SEMAFORO:
            return
        for director_usuario in directores_por_carrera.get(carrera_id, []):
            conteo_por_director_y_nivel[(director_usuario.pk, nivel)] += 1
            candidatos.append({
                'es_propuesta': es_propuesta,
                'registro': registro,
                'director': director_usuario,
                'nivel': nivel,
                'dias': semaforo['dias'],
            })

    for propuesta in propuestas:
        agregar(
            propuesta,
            propuesta.proceso.estudiante_carrera.carrera_id,
            evaluar_semaforo(propuesta=propuesta, limites=limites),
            True,
        )
    for informe in informes:
        agregar(
            informe,
            informe.propuesta.proceso.estudiante_carrera.carrera_id,
            evaluar_semaforo(informe=informe, limites=limites),
            False,
        )

    creadas = 0
    for item in candidatos:
        es_propuesta = item['es_propuesta']
        registro = item['registro']
        director_usuario = item['director']
        nivel = item['nivel']
        tipo_alerta = TIPOS_ALERTA_SEMAFORO[nivel]

        if _ya_notificado_en_ciclo(director_usuario, tipo_alerta, registro, es_propuesta):
            continue

        filtro_enlace = {'propuesta': registro} if es_propuesta else {'informe': registro}
        mensaje = MSG_14_03.format(
            cantidad=conteo_por_director_y_nivel[(director_usuario.pk, nivel)],
            nivel=nivel,
        )

        with transaction.atomic():
            notif = Notificacion.objects.create(
                usuario=director_usuario,
                tipo=tipo_alerta,
                mensaje=mensaje,
                fecha_creacion=ahora,
                **filtro_enlace,
            )
            tipo_tramite = 'Propuesta' if es_propuesta else 'Informe'
            Auditoria.objects.create(
                usuario=None,
                accion=f'Alerta de semáforo {nivel}',
                tabla_afectada='notificacion',
                id_registro_afectado=notif.pk,
                detalle=(
                    f'Alerta {nivel} generada para director '
                    f'{director_usuario.correo_institucional} '
                    f'({tipo_tramite}: {registro.codigo}).'
                ),
                resultado=RESULTADO_EXITO,
                fecha_hora=ahora,
            )
            if nivel == 'rojo' and correo_en_rojo:
                datos = {k: item[k] for k in ('es_propuesta', 'registro', 'director', 'dias')}
                transaction.on_commit(lambda datos=datos: _enviar_correo_rojo(**datos))

        creadas += 1

    return creadas


class Command(BaseCommand):
    help = (
        'Genera notificaciones internas para los Directores cuando propuestas o '
        'informes en revisión pasan a semáforo amarillo o rojo.'
    )

    def handle(self, *args, **options):
        ahora = timezone.now()
        self.stdout.write('Iniciando revisión de alertas de semáforo...')

        try:
            creadas = revisar_semaforo()
            self.stdout.write(
                self.style.SUCCESS(
                    f'Finalizado: {creadas} alertas de semáforo generadas.'
                )
            )
        except Exception as exc:
            Auditoria.objects.create(
                usuario=None,
                accion='Alerta de semáforo',
                tabla_afectada='notificacion',
                id_registro_afectado=None,
                detalle=f'Error ejecutando alerta_semaforo: {exc}',
                resultado=RESULTADO_FALLO,
                fecha_hora=ahora,
            )
            raise
