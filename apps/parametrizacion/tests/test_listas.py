"""Parametrización · Listas desplegables (decisión D3 del PO)."""
from django.urls import reverse

from apps.parametrizacion.listas import mapa_para_pantalla, opciones_activas
from apps.parametrizacion.models import ListaOpciones, OpcionLista
from apps.propuestas.models import EstadoTramite, Propuesta
from apps.propuestas.tests.test_montaje import BaseMontajeTestCase
from apps.seguimiento.models import Auditoria
from apps.usuarios.models import Usuario


class ListasDesplegablesTests(BaseMontajeTestCase):
    def setUp(self):
        super().setUp()
        self.admin = Usuario.objects.create_superuser(
            'admin.listas@unipamplona.edu.co', 'Clave-Segura-123',
            nombre='Admin', cedula='900000101', nombre_usuario='admin.listas',
        )
        self.client.force_login(self.admin)
        self.url = reverse('parametrizacion:listas')

    def opcion(self, clave, valor):
        return OpcionLista.objects.get(lista__clave=clave, valor=valor)

    def propuesta(self, **campos):
        return Propuesta.objects.create(
            proceso=self.proceso, periodo_academico=self.periodo, codigo='PROP-L-01',
            titulo='Con listas', estado=EstadoTramite.BORRADOR, **campos,
        )

    def test_los_valores_iniciales_quedan_sembrados(self):
        self.assertEqual(opciones_activas('zona'), ['Nacional', 'Regional', 'Departamental', 'Municipal', 'Urbana', 'Rural'])
        self.assertEqual(opciones_activas('sector', 'Salud'), ['Entidad privada', 'Entidad pública', 'Unipamplona'])
        self.assertIn('Básica primaria', opciones_activas('sector', 'Educación'))
        self.assertEqual(opciones_activas('sector_entidad'), ['Público', 'Privado'])
        self.assertEqual(mapa_para_pantalla('unidad')['depende_de'], 'area')

    def test_solo_el_admo_entra(self):
        self.client.force_login(self.user_director)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(reverse('parametrizacion:lista_nueva'), {'nombre': 'X'}).status_code, 403)

    def test_crear_lista_tipo_de_entidad_con_tres_opciones(self):
        respuesta = self.client.post(reverse('parametrizacion:lista_nueva'), {'nombre': 'Tipo de entidad'})
        lista = ListaOpciones.objects.get(nombre='Tipo de entidad')
        self.assertRedirects(respuesta, f'{self.url}?lista={lista.clave}')
        for valor in ('Fundación', 'Colegio', 'Alcaldía'):
            self.client.post(reverse('parametrizacion:opcion_nueva', args=[lista.pk]), {'valor': valor})
        self.assertEqual(opciones_activas(lista.clave), ['Fundación', 'Colegio', 'Alcaldía'])
        pantalla = self.client.get(self.url, {'lista': lista.clave})
        self.assertContains(pantalla, 'value="Alcaldía"')
        self.assertTrue(Auditoria.objects.filter(accion='Crear lista desplegable').exists())
        self.assertEqual(Auditoria.objects.filter(accion='Agregar opción de lista').count(), 3)

    def test_opcion_repetida(self):
        zona = ListaOpciones.objects.get(clave='zona')
        respuesta = self.client.post(reverse('parametrizacion:opcion_nueva', args=[zona.pk]), {'valor': ' urbana '}, follow=True)
        self.assertContains(respuesta, '“urbana” ya está en la lista.')
        self.assertEqual(zona.opciones.filter(valor__iexact='urbana').count(), 1)

    def test_renombrar_urbana_cambia_las_propuestas(self):
        propuesta = self.propuesta(zona='Urbana')
        urbana = self.opcion('zona', 'Urbana')
        respuesta = self.client.post(reverse('parametrizacion:opcion_renombrar', args=[urbana.pk]), {'valor': 'Urbana central'}, follow=True)
        self.assertContains(respuesta, 'La opción “Urbana” quedó como “Urbana central”. Se actualizó en los trámites que ya la tenían.')
        propuesta.refresh_from_db()
        self.assertEqual(propuesta.zona, 'Urbana central')

    def test_quitar_una_opcion_en_uso_se_rechaza(self):
        self.propuesta(zona='Rural')
        rural = self.opcion('zona', 'Rural')
        respuesta = self.client.post(reverse('parametrizacion:opcion_quitar', args=[rural.pk]), follow=True)
        self.assertContains(respuesta, '“Rural” ya la usan 1 trámite(s). No se puede quitar: inactívala para que no salga en los formularios nuevos.')
        self.assertTrue(OpcionLista.objects.filter(pk=rural.pk).exists())
        nacional = self.opcion('zona', 'Nacional')
        self.client.post(reverse('parametrizacion:opcion_quitar', args=[nacional.pk]))
        self.assertFalse(OpcionLista.objects.filter(pk=nacional.pk).exists())

    def test_no_se_inactiva_la_ultima_activa(self):
        publico, privado = self.opcion('sector_entidad', 'Público'), self.opcion('sector_entidad', 'Privado')
        self.client.post(reverse('parametrizacion:opcion_estado', args=[publico.pk]))
        respuesta = self.client.post(reverse('parametrizacion:opcion_estado', args=[privado.pk]), follow=True)
        self.assertContains(respuesta, 'Sector de la entidad debe tener por lo menos una opción activa.')
        privado.refresh_from_db()
        self.assertEqual(privado.estado, 'Activo')
        self.client.post(reverse('parametrizacion:opcion_estado', args=[publico.pk]))
        publico.refresh_from_db()
        self.assertEqual(publico.estado, 'Activo')

    def test_subir_y_bajar(self):
        rural = self.opcion('zona', 'Rural')
        self.client.post(reverse('parametrizacion:opcion_mover', args=[rural.pk]), {'direccion': 'subir'})
        self.assertEqual(opciones_activas('zona')[-2:], ['Rural', 'Urbana'])
        nacional = self.opcion('zona', 'Nacional')
        self.client.post(reverse('parametrizacion:opcion_mover', args=[nacional.pk]), {'direccion': 'subir'})
        self.assertEqual(opciones_activas('zona')[0], 'Nacional')

    def test_cambiar_con_que_area_se_muestra(self):
        otro = self.opcion('unidad', 'Otro')
        salud = self.opcion('area', 'Salud')
        self.client.post(reverse('parametrizacion:opcion_padres', args=[otro.pk]), {'padres': [salud.pk]})
        self.assertIn('Otro', opciones_activas('unidad', 'Salud'))
        self.assertNotIn('Otro', opciones_activas('unidad', 'Educación'))
        pantalla = self.client.get(self.url, {'lista': 'unidad'})
        self.assertContains(pantalla, 'Se muestra con Área')
