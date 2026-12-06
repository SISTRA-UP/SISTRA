"""Observaciones del Director por campo (pedido del cliente, 2/12/2026): pruebas."""

from django.urls import reverse

from apps.cargue_up.tests.test_verificacion_informe import BaseVerificacionTests
from apps.parametrizacion import servicios
from apps.propuestas.models import EstadoTramite
from apps.propuestas.tests.test_aprobacion import BaseAprobacionTestCase
from apps.seguimiento import observaciones
from apps.seguimiento.models import HistorialEstado, Notificacion

OBS_POBLACION = 'Escribe la cantidad exacta de niños y sus edades.'
OBS_OBJETIVOS = 'Separa el objetivo general de los específicos.'


class PropuestaTests(BaseAprobacionTestCase):
    def setUp(self):
        super().setUp()
        self.propuesta = self.crear_propuesta(self.estudiante_1, 'PROP-OBS')
        self.client.force_login(self.user_director)

    def pedir(self, campos=None, general='', **extra):
        datos = {
            'nuevo_estado': EstadoTramite.REQUIERE_MODIFICACION,
            'fecha_actualizacion': self.propuesta.fecha_actualizacion.isoformat(),
            'observacion': general,
            'campos_marcados': list((campos or {}).keys()),
        }
        datos.update({observaciones.PREFIJO + clave: texto for clave, texto in (campos or {}).items()})
        datos.update(extra)
        respuesta = self.client.post(reverse('propuestas:cambiar_estado', args=[self.propuesta.pk]), datos, follow=True)
        self.propuesta.refresh_from_db()
        return respuesta

    def mensajes(self, respuesta):
        return [str(m) for m in respuesta.context['messages']]

    def test_la_ventana_trae_los_campos_para_marcar(self):
        html = self.client.get(reverse('propuestas:aprobacion')).content.decode()
        self.assertIn('name="campos_marcados" value="objetivos"', html)
        self.assertIn('name="obs_campo_poblacion_beneficiada"', html)

    def test_pide_modificacion_solo_con_campos_marcados(self):
        self.pedir({'poblacion_beneficiada': OBS_POBLACION, 'objetivos': OBS_OBJETIVOS})
        self.assertEqual(self.propuesta.estado, EstadoTramite.REQUIERE_MODIFICACION)
        historial = HistorialEstado.objects.get(propuesta=self.propuesta, estado_nuevo=EstadoTramite.REQUIERE_MODIFICACION)
        # Quedan en el orden del formulario, con la etiqueta del campo.
        self.assertEqual(historial.observaciones_campos, [
            {'clave': 'poblacion_beneficiada', 'etiqueta': 'Población beneficiada', 'texto': OBS_POBLACION},
            {'clave': 'objetivos', 'etiqueta': 'Objetivos', 'texto': OBS_OBJETIVOS},
        ])
        aviso = Notificacion.objects.filter(propuesta=self.propuesta).latest('fecha_creacion').mensaje
        self.assertIn('Corrige: Población beneficiada, Objetivos.', aviso)

    def test_sin_campos_ni_observacion_general_no_cambia(self):
        respuesta = self.pedir()
        self.assertEqual(self.propuesta.estado, EstadoTramite.EN_REVISION)
        self.assertTrue(self.mensajes(respuesta))

    def test_un_campo_marcado_sin_observacion_no_cambia(self):
        respuesta = self.pedir({'objetivos': 'corto'}, general='Revisa todo con calma, por favor.')
        self.assertEqual(self.propuesta.estado, EstadoTramite.EN_REVISION)
        self.assertIn('La observación del campo Objetivos debe tener al menos 10 caracteres.', self.mensajes(respuesta))

    def test_un_campo_que_no_existe_se_ignora(self):
        self.pedir({'inventado': 'Texto que no debe guardarse.'}, general='Ajusta la propuesta, por favor.')
        historial = HistorialEstado.objects.get(propuesta=self.propuesta, estado_nuevo=EstadoTramite.REQUIERE_MODIFICACION)
        self.assertEqual(historial.observaciones_campos, [])
        self.assertEqual(historial.observacion, 'Ajusta la propuesta, por favor.')

    def test_el_limite_se_ajusta_en_parametrizacion(self):
        servicios.guardar(observaciones.CLAVE_LIMITE, '50', self.user_director)
        respuesta = self.pedir({'objetivos': 'x' * 51})
        self.assertEqual(self.propuesta.estado, EstadoTramite.EN_REVISION)
        self.assertIn('La observación del campo Objetivos supera el máximo de 50 caracteres.', self.mensajes(respuesta))
        self.pedir(general='y' * 51)
        self.assertEqual(self.propuesta.estado, EstadoTramite.EN_REVISION)
        self.assertIn('maxlength="50"', self.client.get(reverse('propuestas:aprobacion')).content.decode())

    def test_el_estudiante_ve_cada_observacion_debajo_de_su_campo(self):
        self.pedir({'objetivos': OBS_OBJETIVOS}, general='Buen tema, ajusta ese punto.')
        self.client.force_login(self.estudiante_1.usuario)
        respuesta = self.client.get(reverse('propuestas:montaje'))
        self.assertContains(respuesta, 'Tu Director pidió corregir 1 campo.')
        self.assertContains(respuesta, 'Observación general de ')
        self.assertContains(respuesta, ': Buen tema, ajusta ese punto.</span>')
        self.assertContains(respuesta, 'obs-nota', count=1)
        self.assertContains(respuesta, OBS_OBJETIVOS)

    def test_al_reenviar_las_marcas_desaparecen(self):
        self.pedir({'objetivos': OBS_OBJETIVOS})
        self.propuesta.estado = EstadoTramite.EN_REVISION
        self.propuesta.save()
        self.assertIsNone(observaciones.vigentes(self.propuesta))
        self.client.force_login(self.estudiante_1.usuario)
        self.assertNotContains(self.client.get(reverse('propuestas:montaje')), 'obs-nota')

    def test_el_historial_del_director_trae_las_observaciones_por_campo(self):
        self.pedir({'objetivos': OBS_OBJETIVOS})
        datos = self.client.get(reverse('propuestas:detalle_propuesta', args=[self.propuesta.pk])).json()
        self.assertEqual(datos['historial'][0]['observaciones_campos'][0]['texto'], OBS_OBJETIVOS)


class InformeTests(BaseVerificacionTests):
    def setUp(self):
        self.informe = self.crear_informe('obs', estado=EstadoTramite.EN_REVISION, con_cargue=False)
        self.client.force_login(self.director)

    def decidir(self, estado, campos=None, general=''):
        datos = {
            'nuevo_estado': estado, 'observacion': general,
            'fecha_actualizacion': self.informe.fecha_actualizacion.isoformat(),
            'campos_marcados': list((campos or {}).keys()),
        }
        datos.update({observaciones.PREFIJO + clave: texto for clave, texto in (campos or {}).items()})
        respuesta = self.client.post(reverse('informes:decidir', args=[self.informe.pk]), datos)
        self.informe.refresh_from_db()
        return respuesta

    def test_pide_modificacion_con_un_campo_y_el_estudiante_lo_ve(self):
        respuesta = self.decidir(EstadoTramite.REQUIERE_MODIFICACION, {'resultados': 'Agrega las cifras de asistencia.'})
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(self.informe.estado, EstadoTramite.REQUIERE_MODIFICACION)
        self.client.force_login(self.informe.propuesta.proceso.estudiante_carrera.estudiante.usuario)
        pagina = self.client.get(reverse('informes:montaje'))
        self.assertContains(pagina, 'Tu Director pidió corregir 1 campo.')
        self.assertContains(pagina, 'Agrega las cifras de asistencia.')

    def test_sin_campos_ni_observacion_no_cambia(self):
        respuesta = self.decidir(EstadoTramite.REQUIERE_MODIFICACION)
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(self.informe.estado, EstadoTramite.EN_REVISION)

    def test_al_aprobar_sale_el_mensaje_de_confirmacion(self):
        self.decidir(EstadoTramite.APROBADO)
        mensajes = [str(m) for m in self.client.get(reverse('informes:aprobacion')).context['messages']]
        self.assertIn('El informe fue aprobado.', mensajes)
