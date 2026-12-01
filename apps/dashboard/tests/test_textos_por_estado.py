"""PR-12: textos y botones por estado (sección «Textos y botones por estado» del plan)."""

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.dashboard.tests import test_dashboard as base
from apps.informes.models import Informe
from apps.parametrizacion.models import Carrera, TipoRechazo
from apps.propuestas.models import EstadoTramite, Propuesta
from apps.seguimiento.models import HistorialEstado
from apps.usuarios.models import Estado


class TextosPorEstadoTests(TestCase):
    # Se reusa la preparación de las pruebas del dashboard sin repetir sus pruebas.
    setUp = base.DashboardVistasTests.setUp
    _crear_propuesta = base.AvisosDashboardTests._crear_propuesta

    def _inicio_estudiante(self):
        self.client.force_login(self.estudiante_user)
        return self.client.get(reverse('dashboard:estudiante'))

    def _propuesta(self, estado):
        propuesta = self._crear_propuesta()
        propuesta.estado = estado
        propuesta.save(update_fields=['estado'])
        return propuesta

    def _informe(self, propuesta, estado, codigo='INF-TXT-001'):
        return Informe.objects.create(
            propuesta=propuesta, periodo_academico=propuesta.periodo_academico,
            codigo=codigo, estado=estado,
        )

    def _rechazo(self, nombre='Tema repetido'):
        return TipoRechazo.objects.create(nombre=nombre, estado=Estado.ACTIVO)

    # Tarjeta «Propuesta de Trabajo Social»
    def test_botones_de_la_propuesta_por_estado(self):
        casos = {
            EstadoTramite.BORRADOR: ('Continuar propuesta', reverse('propuestas:montaje')),
            EstadoTramite.REQUIERE_MODIFICACION: ('Corregir propuesta', reverse('propuestas:montaje')),
            EstadoTramite.EN_REVISION: ('Ver propuesta', reverse('propuestas:montaje')),
            EstadoTramite.APROBADO: ('Subir a la Plataforma UP', reverse('cargue_up:cargue_propuesta')),
            EstadoTramite.SUBIDO_EN_UP: ('Ver el cargue', reverse('cargue_up:cargue_propuesta')),
            EstadoTramite.APROBADO_EN_UP: ('Ver propuesta', reverse('propuestas:montaje')),
            EstadoTramite.RECHAZADO: ('Crear nueva propuesta', reverse('propuestas:montaje')),
        }
        propuesta = self._crear_propuesta()
        for estado, (boton, destino) in casos.items():
            with self.subTest(estado=estado):
                Propuesta.objects.filter(pk=propuesta.pk).update(estado=estado)
                respuesta = self._inicio_estudiante()
                self.assertContains(respuesta, f'href="{destino}">{boton}</a>', html=False)

    def test_sin_propuesta_dice_crear_propuesta(self):
        respuesta = self._inicio_estudiante()
        self.assertContains(respuesta, 'Crear propuesta')
        self.assertContains(respuesta, 'Se abre cuando tu propuesta quede aprobada en la Plataforma UP.')

    # Tarjeta «Informe final»
    def test_informe_sin_crear_con_propuesta_aprobada_en_up(self):
        self._propuesta(EstadoTramite.APROBADO_EN_UP)
        respuesta = self._inicio_estudiante()
        self.assertContains(respuesta, 'Tu propuesta ya está aprobada en la UP: ya puedes crear tu informe final.')
        self.assertContains(respuesta, 'Crear informe')

    def test_botones_del_informe_por_estado(self):
        casos = {
            EstadoTramite.BORRADOR: 'Continuar informe',
            EstadoTramite.REQUIERE_MODIFICACION: 'Corregir informe',
            EstadoTramite.EN_REVISION: 'Ver informe',
            EstadoTramite.APROBADO: 'Subir informe a la Plataforma UP',
            EstadoTramite.SUBIDO_EN_UP: 'Ver el cargue',
            EstadoTramite.APROBADO_EN_UP: 'Terminaste el proceso de Trabajo Social.',
            EstadoTramite.RECHAZADO: 'Ver informe',
        }
        informe = self._informe(self._propuesta(EstadoTramite.APROBADO_EN_UP), EstadoTramite.BORRADOR)
        for estado, texto in casos.items():
            with self.subTest(estado=estado):
                Informe.objects.filter(pk=informe.pk).update(estado=estado)
                self.assertContains(self._inicio_estudiante(), texto)

    # Avisos fijos de «Mi propuesta» y «Mi informe»
    def test_mi_propuesta_rechazada_muestra_el_aviso_con_tipo_y_observacion(self):
        propuesta = self._propuesta(EstadoTramite.RECHAZADO)
        HistorialEstado.objects.create(
            propuesta=propuesta, usuario=self.director_user,
            estado_anterior=EstadoTramite.EN_REVISION, estado_nuevo=EstadoTramite.RECHAZADO,
            tipo_rechazo=self._rechazo(), observacion='El tema ya lo trabajó otro estudiante.',
            fecha_hora=timezone.now(),
        )
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('propuestas:montaje'))
        self.assertContains(respuesta, 'La propuesta fue rechazada. Puedes crear una nueva.')
        self.assertContains(respuesta, 'Tipo de rechazo: Tema repetido')
        self.assertContains(respuesta, 'El tema ya lo trabajó otro estudiante.')
        self.assertContains(respuesta, 'Crear nueva propuesta')

    def test_mi_propuesta_sin_rechazo_no_muestra_el_aviso(self):
        self._propuesta(EstadoTramite.BORRADOR)
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('propuestas:montaje'))
        self.assertNotContains(respuesta, 'La propuesta fue rechazada')

    def test_avisos_de_mi_informe_por_estado(self):
        casos = {
            EstadoTramite.APROBADO: 'El informe está aprobado. Ahora súbelo a la Plataforma UP y avísale a tu Director.',
            EstadoTramite.SUBIDO_EN_UP: 'El informe está aprobado y tu Director está verificando el cargue en la UP.',
            EstadoTramite.APROBADO_EN_UP: 'Tu informe quedó aprobado en la Plataforma UP. Terminaste el proceso de Trabajo Social.',
        }
        informe = self._informe(self._propuesta(EstadoTramite.APROBADO_EN_UP), EstadoTramite.BORRADOR)
        self.client.force_login(self.estudiante_user)
        for estado, aviso in casos.items():
            with self.subTest(estado=estado):
                Informe.objects.filter(pk=informe.pk).update(estado=estado)
                respuesta = self.client.get(reverse('informes:montaje'))
                self.assertContains(respuesta, aviso)
                for otro in casos.values():
                    if otro != aviso:
                        self.assertNotContains(respuesta, otro)

    def test_mi_informe_rechazado_dice_el_motivo(self):
        propuesta = self._propuesta(EstadoTramite.APROBADO_EN_UP)
        informe = self._informe(propuesta, EstadoTramite.RECHAZADO)
        HistorialEstado.objects.create(
            informe=informe, usuario=self.director_user,
            estado_anterior=EstadoTramite.EN_REVISION, estado_nuevo=EstadoTramite.RECHAZADO,
            tipo_rechazo=self._rechazo('Plagio'), fecha_hora=timezone.now(),
        )
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('informes:montaje'))
        self.assertContains(respuesta, 'El informe fue rechazado. Motivo: Plagio. Tu Director puede reactivarlo.')

    # Director y Administrador
    def test_director_filtra_los_que_no_tienen_propuesta(self):
        self.client.force_login(self.director_user)
        url = reverse('dashboard:director')
        respuesta = self.client.get(url, {'estado': 'Sin propuesta'})
        self.assertContains(respuesta, 'Estudiante Test')
        self._propuesta(EstadoTramite.BORRADOR)
        respuesta = self.client.get(url, {'estado': 'Sin propuesta'})
        self.assertNotContains(respuesta, 'Estudiante Test')

    def test_director_con_una_carrera_no_ve_la_columna_carrera(self):
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'))
        self.assertNotContains(respuesta, '<th>Carrera</th>', html=True)

    def test_administrador_ve_periodo_vigente_sin_director_y_total_de_usuarios(self):
        self._crear_propuesta()  # crea el periodo vigente 2026-2
        Carrera.objects.create(facultad=self.facultad, nombre='Derecho', codigo='DER-TXT')
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('dashboard:administrador'))
        self.assertContains(respuesta, '<th>Periodo vigente</th>', html=True)
        self.assertContains(respuesta, '2026-2')
        self.assertContains(respuesta, 'Sin director activo')
        total = respuesta.context['total_usuarios_filtrados']
        self.assertContains(respuesta, f'Ver los {total} usuarios')
