"""Avisos de semáforo al Director sin tarea programada (PO, 7/12/2026).

El servidor solo corre gunicorn: nada ejecuta `alerta_semaforo` cada día. Por
eso la revisión se hace cuando cualquier persona entra a SISTRA (estudiantes,
Directores o Administrador), como mucho una vez cada `CADA_MINUTOS` por proceso
del servidor. Así el correo en rojo le llega al Director aunque él no entre:
basta con que alguien más use el sistema.
"""

import logging
import time

from django.db import connection, transaction

logger = logging.getLogger(__name__)

CADA_MINUTOS = 30
# Llave del candado de PostgreSQL: dos procesos a la vez no revisan juntos,
# así no se duplican los avisos ni los correos.
LLAVE_CANDADO = 731402


class RevisarSemaforoMiddleware:
    ultima_revision = 0.0

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ahora = time.time()
        if request.method == 'GET' and ahora - RevisarSemaforoMiddleware.ultima_revision >= CADA_MINUTOS * 60:
            RevisarSemaforoMiddleware.ultima_revision = ahora
            self._revisar()
        return self.get_response(request)

    @staticmethod
    def _revisar():
        from apps.dashboard.management.commands.alerta_semaforo import revisar_semaforo

        try:
            with transaction.atomic():
                if connection.vendor == 'postgresql':
                    with connection.cursor() as cursor:
                        cursor.execute('SELECT pg_try_advisory_xact_lock(%s)', [LLAVE_CANDADO])
                        if not cursor.fetchone()[0]:
                            return
                revisar_semaforo()
        except Exception:
            # Un fallo del aviso no puede impedir que se use SISTRA.
            logger.exception('No se pudo revisar el semáforo')
