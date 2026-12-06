"""Tablero con gráficas del Director y del ADMO (pedido de la profesora, 2/12/2026)."""

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.dashboard.tests import test_dashboard as base
from apps.propuestas.models import EstadoTramite, Propuesta
from apps.seguimiento.models import HistorialEstado


class TableroTests(TestCase):
    setUp = base.DashboardVistasTests.setUp
    _crear_propuesta = base.AvisosDashboardTests._crear_propuesta

    def _propuesta_con_historial(self):
        propuesta = self._crear_propuesta()
        ahora = timezone.now()
        for anterior, nuevo, quien in ((EstadoTramite.BORRADOR, EstadoTramite.EN_REVISION, self.estudiante_user),
                                       (EstadoTramite.EN_REVISION, EstadoTramite.APROBADO, self.director_user)):
            HistorialEstado.objects.create(propuesta=propuesta, usuario=quien, estado_anterior=anterior,
                                           estado_nuevo=nuevo, tipo_accion='Decisión', fecha_hora=ahora)
        Propuesta.objects.filter(pk=propuesta.pk).update(estado=EstadoTramite.APROBADO)
        return propuesta

    def test_el_director_ve_tarjetas_y_graficas(self):
        self._propuesta_con_historial()
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'))
        tablero = respuesta.context['tablero']
        self.assertContains(respuesta, 'Propuestas por mes')
        self.assertContains(respuesta, 'Propuestas por estado')
        self.assertEqual(len(tablero['barras']), 6)
        actual = tablero['barras'][-1]
        self.assertEqual((actual['enviadas'], actual['aprobadas']), (1, 1))
        self.assertEqual([(e['nombre'], e['n']) for e in tablero['estados']], [(EstadoTramite.APROBADO, 1)])
        # Pedido del PO (5/12/2026): cada estado de la dona abre su lista.
        self.assertContains(respuesta, '?ver=estado:Aprobado')

    def test_pulsar_un_mes_abre_su_detalle(self):
        propuesta = self._propuesta_con_historial()
        self.client.force_login(self.director_user)
        mes = timezone.localdate().strftime('%Y-%m')
        respuesta = self.client.get(reverse('dashboard:director'), {'mes': mes})
        self.assertContains(respuesta, 'Detalle del mes')
        self.assertContains(respuesta, propuesta.codigo)
        self.assertContains(respuesta, 'Enviada a revisión')
        self.assertContains(respuesta, reverse('reportes:reportes'))

    def test_el_recorrido_muestra_los_pasos_del_estudiante(self):
        propuesta = self._propuesta_con_historial()
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'), {'recorrido': propuesta.proceso_id})
        self.assertContains(respuesta, 'Recorrido del estudiante')
        self.assertContains(respuesta, 'Propuesta: En revisión')
        self.assertContains(respuesta, 'Propuesta: Aprobado')
        self.assertContains(respuesta, f'?recorrido={propuesta.proceso_id}')

    def test_un_recorrido_de_otra_carrera_no_se_abre(self):
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'), {'recorrido': 999999, 'mes': 'basura'})
        self.assertIsNone(respuesta.context['tablero']['recorrido'])
        self.assertIsNone(respuesta.context['tablero']['panel_mes'])

    def test_el_administrador_tambien_tiene_el_tablero(self):
        self._propuesta_con_historial()
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('dashboard:administrador'))
        self.assertContains(respuesta, 'Propuestas por mes')
        self.assertEqual(respuesta.context['tablero']['total_estados'], 1)

    # --- Pedido del PO (5/12/2026): todas las cifras abren su lista ---

    def test_cada_tarjeta_abre_su_lista(self):
        self._propuesta_con_historial()
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'))
        for ver in ('activos', 'aprobadas', 'revision', 'terminados'):
            with self.subTest(ver=ver):
                self.assertContains(respuesta, f'?ver={ver}')

    def test_la_lista_de_un_estado_trae_la_propuesta(self):
        propuesta = self._propuesta_con_historial()
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'), {'ver': f'estado:{EstadoTramite.APROBADO}'})
        lista = respuesta.context['tablero']['lista']
        self.assertEqual(lista['titulo'], f'Propuestas: {EstadoTramite.APROBADO}')
        self.assertContains(respuesta, propuesta.codigo)

    def test_una_lista_desconocida_no_rompe_la_pagina(self):
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'), {'ver': 'no-existe'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIsNone(respuesta.context['tablero'].get('lista'))
