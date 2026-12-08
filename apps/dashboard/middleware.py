"""Avisos de semáforo al Director sin tarea programada (PO, 7/12/2026).

El servidor solo corre gunicorn: nada ejecuta `alerta_semaforo` cada día. Por
eso la revisión se hace cuando el Director entra a SISTRA, como mucho una vez
cada `CADA_MINUTOS` por sesión, y solo para sus carreras. Así la campana ya
trae los avisos amarillo y rojo al cargar la página, y en rojo sale el correo.
"""

import logging
import time

from django.contrib.auth import get_user_model
from django.db import transaction

logger = logging.getLogger(__name__)

ROL_DIRECTOR = 'Director'
CADA_MINUTOS = 30
CLAVE_SESION = 'semaforo_revisado_en'


class RevisarSemaforoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = getattr(request, 'user', None)
        if (
            request.method == 'GET'
            and usuario is not None
            and usuario.is_authenticated
            and not usuario.requiere_cambio_contrasena
            and getattr(usuario.rol, 'nombre', None) == ROL_DIRECTOR
            and time.time() - request.session.get(CLAVE_SESION, 0) >= CADA_MINUTOS * 60
        ):
            request.session[CLAVE_SESION] = time.time()
            self._revisar(usuario)
        return self.get_response(request)

    @staticmethod
    def _revisar(usuario):
        from apps.dashboard.management.commands.alerta_semaforo import revisar_semaforo

        try:
            with transaction.atomic():
                # Dos pestañas a la vez no pueden duplicar el aviso ni el correo.
                get_user_model().objects.select_for_update().get(pk=usuario.pk)
                revisar_semaforo(solo_director=usuario)
        except Exception:
            # Un fallo del aviso no puede impedir que el Director use SISTRA.
            logger.exception('No se pudo revisar el semáforo de %s', usuario.correo_institucional)
