"""Parametrización · Formularios administrables (decisión D4 del PO)."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.informes.models import Informe
from apps.informes.tests import test_montaje as montaje_informe
from apps.parametrizacion.models import CampoFormulario, ListaOpciones, OpcionLista
from apps.propuestas.models import EstadoTramite, Propuesta
from apps.propuestas.tests.test_montaje import DATOS_COMPLETOS_ENVIO, BaseMontajeTestCase
from apps.seguimiento.models import Auditoria
from apps.usuarios.models import Usuario


def admin():
    return Usuario.objects.create_superuser(
        'admin.formularios@unipamplona.edu.co', 'Clave-Segura-123',
        nombre='Admin', cedula='900000201', nombre_usuario='admin.formularios',
    )


def envio_completo():
    hoy = timezone.localdate()
    return {**DATOS_COMPLETOS_ENVIO, 'fecha_inicio': str(hoy), 'fecha_fin': str(hoy + timedelta(days=60))}


class FormularioPropuestaTests(BaseMontajeTestCase):
    def setUp(self):
        super().setUp()
        self.admin = admin()
        self.montaje = reverse('propuestas:montaje')

    def campo(self, clave):
        return CampoFormulario.objects.get(formulario='propuesta', clave=clave)

    def como_admin(self):
        self.client.force_login(self.admin)

    def como_estudiante(self):
        self.client.force_login(self.user_estudiante)

    def agregar_tipo_de_entidad(self, obligatorio=True):
        """El recorrido de la demo: campo nuevo de lista con una lista nueva y sus opciones."""
        self.como_admin()
        datos = {
            'formulario': 'propuesta', 'nuevo-etiqueta': 'Tipo de entidad',
            'nuevo-seccion': 'Información general', 'nuevo-tipo': 'lista', 'nuevo-lista': '__nueva',
            'nuevo-ayuda': '',
        }
        if obligatorio:
            datos['nuevo-obligatorio'] = 'on'
        respuesta = self.client.post(reverse('parametrizacion:campo_nuevo'), datos, follow=True)
        self.assertContains(respuesta, 'Se agregó el campo Tipo de entidad al formulario de Propuesta.')
        self.assertContains(respuesta, 'Se creó la lista Tipo de entidad: agrega sus opciones en Listas desplegables.')
        lista = ListaOpciones.objects.get(nombre='Tipo de entidad')
        for orden, valor in enumerate(('Fundación', 'Colegio', 'Alcaldía'), start=1):
            OpcionLista.objects.create(lista=lista, valor=valor, orden=orden)
        return CampoFormulario.objects.get(formulario='propuesta', etiqueta='Tipo de entidad')

    def test_campo_nuevo_de_lista_sale_se_guarda_en_datos_extra_y_bloquea_el_envio(self):
        campo = self.agregar_tipo_de_entidad()
        self.assertEqual(campo.columna, '')
        self.assertTrue(Auditoria.objects.filter(accion='Agregar campo de formulario').exists())
        self.como_estudiante()
        pantalla = self.client.get(self.montaje)
        self.assertContains(pantalla, 'Tipo de entidad')
        self.assertContains(pantalla, '>Alcaldía<')
        respuesta = self.client.post(self.montaje, envio_completo())
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Faltan: Tipo de entidad.')
        self.assertEqual(Propuesta.objects.filter(proceso=self.proceso).count(), 0)
        respuesta = self.client.post(self.montaje, {**envio_completo(), campo.clave: 'Colegio'})
        self.assertEqual(respuesta.status_code, 302)
        propuesta = Propuesta.objects.get(proceso=self.proceso)
        self.assertEqual(propuesta.estado, EstadoTramite.EN_REVISION)
        self.assertEqual(propuesta.datos_extra, {campo.clave: 'Colegio'})

    def test_inactivar_entidad_la_quita_permite_enviar_y_conserva_el_valor(self):
        self.como_estudiante()
        self.client.post(self.montaje, {'accion': 'guardar', 'titulo': 'Borrador', 'entidad': 'Fundación Crecer'})
        self.como_admin()
        self.client.post(reverse('parametrizacion:campo_estado', args=[self.campo('entidad').pk]))
        self.como_estudiante()
        self.assertNotContains(self.client.get(self.montaje), 'name="entidad"')
        datos = {k: v for k, v in envio_completo().items() if k != 'entidad'}
        respuesta = self.client.post(self.montaje, datos)
        self.assertEqual(respuesta.status_code, 302)
        propuesta = Propuesta.objects.get(proceso=self.proceso)
        self.assertEqual(propuesta.estado, EstadoTramite.EN_REVISION)
        self.assertEqual(propuesta.entidad, 'Fundación Crecer')

    def test_el_titulo_no_se_quita_ni_se_inactiva_ni_cambia_de_tipo(self):
        titulo = self.campo('titulo')
        self.como_admin()
        for ruta in ('campo_estado', 'campo_quitar', 'campo_obligatorio'):
            respuesta = self.client.post(reverse(f'parametrizacion:{ruta}', args=[titulo.pk]), follow=True)
            self.assertContains(respuesta, 'Campo del sistema: no se puede quitar ni inactivar.')
        self.client.post(reverse('parametrizacion:campo_editar', args=[titulo.pk]), {
            f'campo{titulo.pk}-etiqueta': 'Título de la propuesta',
            f'campo{titulo.pk}-seccion': 'Información general',
            f'campo{titulo.pk}-tipo': 'texto_largo',
        })
        titulo.refresh_from_db()
        self.assertEqual((titulo.estado, titulo.eliminado, titulo.obligatorio, titulo.tipo), ('Activo', False, True, 'texto'))
        pantalla = self.client.get(reverse('parametrizacion:formularios'))
        self.assertContains(pantalla, 'Campo del sistema: no se puede quitar')

    def test_una_fecha_no_admite_tipo_texto(self):
        fecha = self.campo('fecha_inicio')
        self.como_admin()
        self.client.post(reverse('parametrizacion:campo_editar', args=[fecha.pk]), {
            f'campo{fecha.pk}-etiqueta': 'Inicio', f'campo{fecha.pk}-seccion': 'Información general',
            f'campo{fecha.pk}-tipo': 'texto', f'campo{fecha.pk}-obligatorio': 'on',
        })
        fecha.refresh_from_db()
        self.assertEqual((fecha.etiqueta, fecha.tipo), ('Inicio', 'fecha'))
        pantalla = self.client.get(reverse('parametrizacion:formularios'))
        self.assertContains(pantalla, 'Este campo se guarda como fecha.')
        entidad = self.campo('entidad')
        respuesta = self.client.post(reverse('parametrizacion:campo_editar', args=[entidad.pk]), {
            f'campo{entidad.pk}-etiqueta': 'Entidad', f'campo{entidad.pk}-seccion': 'Información general',
            f'campo{entidad.pk}-tipo': 'texto_largo',
        }, follow=True)
        self.assertContains(respuesta, 'Ese tipo no se puede usar en este campo.')
        entidad.refresh_from_db()
        self.assertEqual(entidad.tipo, 'texto')

    def test_reordenar_cambia_el_orden_en_la_pantalla_del_estudiante(self):
        self.como_admin()
        self.client.post(reverse('parametrizacion:campo_mover', args=[self.campo('entidad').pk]), {'direccion': 'subir'})
        self.como_estudiante()
        html = self.client.get(self.montaje).content.decode()
        self.assertLess(html.index('name="entidad"'), html.index('name="titulo"'))

    def test_quitar_un_campo_nuevo_sin_datos_lo_borra_y_uno_con_datos_lo_marca(self):
        campo = self.agregar_tipo_de_entidad(obligatorio=False)
        self.client.post(reverse('parametrizacion:campo_quitar', args=[campo.pk]))
        self.assertFalse(CampoFormulario.objects.filter(pk=campo.pk).exists())
        zona = self.campo('zona')
        self.client.post(reverse('parametrizacion:campo_quitar', args=[zona.pk]))
        zona.refresh_from_db()
        self.assertTrue(zona.eliminado)
        self.como_estudiante()
        self.assertNotContains(self.client.get(self.montaje), 'name="zona"')

    def test_errores_de_la_ventana(self):
        self.como_admin()
        url = reverse('parametrizacion:campo_nuevo')
        base = {'formulario': 'propuesta', 'nuevo-seccion': 'Información general', 'nuevo-tipo': 'texto'}
        self.assertContains(self.client.post(url, {**base, 'nuevo-etiqueta': '  '}, follow=True), 'Escribe el nombre del campo.')
        self.assertContains(self.client.post(url, {**base, 'nuevo-etiqueta': 'entidad'}, follow=True), 'Ya hay un campo con ese nombre en este formulario.')
        respuesta = self.client.post(url, {**base, 'nuevo-etiqueta': 'Zona', 'nuevo-tipo': 'lista', 'nuevo-lista': '__nueva'}, follow=True)
        self.assertContains(respuesta, 'Ya hay un campo con ese nombre en este formulario.')
        respuesta = self.client.post(url, {**base, 'nuevo-etiqueta': 'Unidad regional 2', 'nuevo-tipo': 'lista', 'nuevo-lista': '__nueva'}, follow=True)
        self.assertContains(respuesta, 'Se creó la lista Unidad regional 2')
        ListaOpciones.objects.create(clave='zz', nombre='Otra lista')
        respuesta = self.client.post(url, {**base, 'nuevo-etiqueta': 'Otra lista', 'nuevo-tipo': 'lista', 'nuevo-lista': '__nueva'}, follow=True)
        self.assertContains(respuesta, 'Ya existe una lista llamada “Otra lista”. Escógela en la lista de arriba.')

    def test_una_clave_nueva_no_choca_con_las_columnas_ni_con_accion(self):
        self.como_admin()
        url = reverse('parametrizacion:campo_nuevo')
        for nombre in ('Acción', 'Estado'):
            self.client.post(url, {'formulario': 'propuesta', 'nuevo-etiqueta': nombre, 'nuevo-seccion': 'Información general', 'nuevo-tipo': 'texto'})
        claves = set(CampoFormulario.objects.filter(etiqueta__in=['Acción', 'Estado']).values_list('clave', flat=True))
        self.assertEqual(claves, {'accion_2', 'estado_2'})

    def test_solo_el_admo_entra(self):
        self.como_estudiante()
        self.assertEqual(self.client.get(reverse('parametrizacion:formularios')).status_code, 403)


class FormularioInformeTests(TestCase):
    # Se toma el escenario de las pruebas del informe sin heredar (y repetir) sus pruebas.
    setUp = montaje_informe.MontajeInformeTests.setUp
    _login = montaje_informe.MontajeInformeTests._login

    def test_un_campo_nuevo_obligatorio_no_deja_enviar_hasta_llenarlo(self):
        self.client.force_login(admin())
        self.client.post(reverse('parametrizacion:campo_nuevo'), {
            'formulario': 'informe', 'nuevo-etiqueta': 'Horas cumplidas',
            'nuevo-seccion': 'Formulario de informe', 'nuevo-tipo': 'numero', 'nuevo-obligatorio': 'on',
        })
        campo = CampoFormulario.objects.get(formulario='informe', etiqueta='Horas cumplidas')
        self._login()
        url = reverse('informes:montaje')
        self.client.post(url, {'accion': 'crear_informe'})
        datos = {'accion': 'enviar', 'resultados': montaje_informe.TEXTO_VALIDO, 'conclusiones': montaje_informe.TEXTO_VALIDO, 'recomendaciones': montaje_informe.TEXTO_VALIDO}
        self.assertContains(self.client.get(url), 'Horas cumplidas')
        self.client.post(url, datos)
        informe = Informe.objects.get(propuesta=self.propuesta)
        self.assertEqual(informe.estado, EstadoTramite.BORRADOR)
        self.client.post(url, {**datos, campo.clave: '120'})
        informe.refresh_from_db()
        self.assertEqual(informe.estado, EstadoTramite.EN_REVISION)
        self.assertEqual(informe.datos_extra, {campo.clave: '120'})


class TiposPermitidosTests(TestCase):
    def test_la_columna_manda(self):
        from apps.parametrizacion.formularios import tipos_permitidos

        def de(clave):
            return [str(t) for t in tipos_permitidos(CampoFormulario.objects.get(formulario='propuesta', clave=clave))]

        self.assertEqual(de('titulo'), ['texto'])
        self.assertEqual(de('fecha_fin'), ['fecha'])
        self.assertEqual(de('entidad'), ['texto', 'lista'])
        self.assertEqual(de('objetivos'), ['texto', 'texto_largo', 'lista'])
        self.assertEqual(len(tipos_permitidos(CampoFormulario(formulario='propuesta', clave='x'))), 5)
