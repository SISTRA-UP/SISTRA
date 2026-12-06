"""Documentos obligatorios del informe final (pedido del cliente, 2/12/2026): pruebas."""

import shutil
import tempfile

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.cargue_up.forms import documentos_extra as servicio
from apps.cargue_up.models import DocumentoExtra
from apps.cargue_up.tests.test_verificacion_informe import BaseVerificacionTests
from apps.cargue_up.views.verificacion_informe import _finalizar_si_aprobado
from apps.parametrizacion.models import OpcionLista
from apps.procesos.models import EstadoAvance
from apps.propuestas.models import EstadoTramite

MEDIA_PRUEBAS = tempfile.mkdtemp(prefix='sistra_documentos_informe_')
CRONOGRAMA = 'Cronograma de actividades'
CERTIFICADO = 'Certificado de las 60 horas'
EVIDENCIAS = 'Evidencias fotográficas'


def pdf(nombre='documento.pdf', contenido=b'%PDF-1.4\n%prueba\n'):
    return SimpleUploadedFile(nombre, contenido, content_type='application/pdf')


@override_settings(MEDIA_ROOT=MEDIA_PRUEBAS)
class BaseDocumentosTests(BaseVerificacionTests):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_PRUEBAS, ignore_errors=True)

    def setUp(self):
        self.informe = self.crear_informe('docs', estado=EstadoTramite.BORRADOR, con_cargue=False)
        self.proceso = self.informe.propuesta.proceso
        self.estudiante = self.proceso.estudiante_carrera.estudiante.usuario
        self.client.force_login(self.estudiante)

    def subir(self, tipo=CRONOGRAMA, archivo=None):
        return self.client.post(reverse('cargue_up:documentos_extra_subir'),
                                {'tipo': tipo, 'archivo': archivo or pdf()}, follow=True)

    def mensajes(self, respuesta):
        return [str(m) for m in respuesta.context['messages']]


class ListaTests(BaseDocumentosTests):
    def test_vienen_los_tres_documentos_del_cliente(self):
        self.assertEqual(servicio.documentos_obligatorios(), [CRONOGRAMA, CERTIFICADO, EVIDENCIAS])

    def test_mi_informe_muestra_los_tres_con_lo_que_falta(self):
        respuesta = self.client.get(reverse('informes:montaje'))
        self.assertContains(respuesta, 'Documentos del informe final')
        for tipo in (CRONOGRAMA, CERTIFICADO, EVIDENCIAS):
            self.assertContains(respuesta, tipo)
        self.assertContains(respuesta, 'Falta cargarlo', count=3)

    def test_inactivar_uno_en_parametrizacion_deja_de_pedirlo(self):
        OpcionLista.objects.filter(lista__clave=servicio.CLAVE_LISTA, valor=EVIDENCIAS).update(estado='Inactivo')
        self.assertEqual(servicio.faltantes(self.informe), [CRONOGRAMA, CERTIFICADO])


class SubirTests(BaseDocumentosTests):
    def test_carga_el_pdf_de_un_documento(self):
        respuesta = self.subir(CERTIFICADO, pdf('certificado.pdf'))
        self.assertRedirects(respuesta, reverse('informes:montaje'))
        self.assertIn('Se cargó el documento Certificado de las 60 horas.', self.mensajes(respuesta))
        documento = DocumentoExtra.objects.get()
        self.assertEqual((documento.tipo, documento.nombre_archivo), (CERTIFICADO, 'certificado.pdf'))
        self.assertTrue(default_storage.exists(documento.ruta_archivo))
        self.assertEqual(servicio.faltantes(self.informe), [CRONOGRAMA, EVIDENCIAS])

    def test_cargar_otra_vez_el_mismo_documento_lo_reemplaza(self):
        self.subir(CRONOGRAMA, pdf('v1.pdf'))
        viejo = DocumentoExtra.objects.get().ruta_archivo
        with self.captureOnCommitCallbacks(execute=True):
            self.subir(CRONOGRAMA, pdf('v2.pdf'))
        self.assertEqual(list(DocumentoExtra.objects.values_list('nombre_archivo', flat=True)), ['v2.pdf'])
        self.assertFalse(default_storage.exists(viejo))

    def test_solo_pdf(self):
        respuesta = self.subir(CRONOGRAMA, SimpleUploadedFile('foto.jpg', b'\xff\xd8\xff', content_type='image/jpeg'))
        self.assertIn(servicio.MSG_16_04, self.mensajes(respuesta))
        self.assertFalse(DocumentoExtra.objects.exists())

    def test_un_documento_que_no_esta_en_la_lista_no_se_carga(self):
        respuesta = self.subir('Otro papel')
        self.assertIn(servicio.MSG_16_06, self.mensajes(respuesta))
        self.assertFalse(DocumentoExtra.objects.exists())

    def test_con_el_informe_enviado_ya_no_se_cambian(self):
        self.subir()
        self.informe.estado = EstadoTramite.EN_REVISION
        self.informe.save()
        respuesta = self.subir(CERTIFICADO)
        self.assertIn(servicio.MSG_16_08, self.mensajes(respuesta))
        documento = DocumentoExtra.objects.get()
        respuesta = self.client.post(reverse('cargue_up:documentos_extra_quitar', args=[documento.pk]), follow=True)
        self.assertIn(servicio.MSG_16_08, self.mensajes(respuesta))
        self.assertTrue(DocumentoExtra.objects.filter(pk=documento.pk).exists())

    def test_quitar(self):
        self.subir()
        documento = DocumentoExtra.objects.get()
        respuesta = self.client.post(reverse('cargue_up:documentos_extra_quitar', args=[documento.pk]), follow=True)
        self.assertIn('Se quitó el documento Cronograma de actividades.', self.mensajes(respuesta))
        self.assertFalse(DocumentoExtra.objects.exists())


class EnvioYCierreTests(BaseDocumentosTests):
    def test_sin_los_tres_documentos_no_se_envia_el_informe(self):
        self.subir(CRONOGRAMA)
        texto = 'Texto suficiente para cumplir el mínimo de caracteres del informe final. ' * 2
        datos = {'accion': 'enviar', 'resultados': texto, 'conclusiones': texto, 'recomendaciones': texto}
        respuesta = self.client.post(reverse('informes:montaje'), datos, follow=True)
        self.assertIn('Antes de enviar el informe carga: Certificado de las 60 horas, Evidencias fotográficas.',
                      self.mensajes(respuesta))
        self.informe.refresh_from_db()
        self.assertEqual(self.informe.estado, EstadoTramite.BORRADOR)
        self.subir(CERTIFICADO)
        self.subir(EVIDENCIAS)
        self.client.post(reverse('informes:montaje'), datos)
        self.informe.refresh_from_db()
        self.assertEqual(self.informe.estado, EstadoTramite.EN_REVISION)

    def test_el_proceso_termina_cuando_el_informe_queda_aprobado_en_up(self):
        _finalizar_si_aprobado(self.informe, EstadoTramite.APROBADO, timezone.now())
        self.proceso.refresh_from_db()
        self.assertNotEqual(self.proceso.estado, EstadoAvance.FINALIZADA)
        _finalizar_si_aprobado(self.informe, EstadoTramite.APROBADO_EN_UP, timezone.now())
        self.proceso.refresh_from_db()
        self.assertEqual(self.proceso.estado, EstadoAvance.FINALIZADA)
        self.assertIsNotNone(self.proceso.fecha_finalizacion)

    def test_ya_no_existe_el_paso_finalizar(self):
        self.assertNotIn('documentos-extra/finalizar', self.client.get(reverse('informes:montaje')).content.decode())


class DescargaTests(BaseDocumentosTests):
    def setUp(self):
        super().setUp()
        self.subir(CERTIFICADO, pdf('aval.pdf', b'%PDF-1.4 contenido del aval'))
        self.documento = DocumentoExtra.objects.get()
        self.url = reverse('cargue_up:documentos_extra_descargar', args=[self.documento.pk])

    def test_el_estudiante_y_su_director_descargan(self):
        respuesta = self.client.get(self.url)
        self.assertEqual(b''.join(respuesta.streaming_content), b'%PDF-1.4 contenido del aval')
        self.client.force_login(self.director)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_otros_reciben_404(self):
        self.client.force_login(self.director_ajeno)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_el_detalle_del_director_muestra_los_documentos(self):
        self.informe.estado = EstadoTramite.EN_REVISION
        self.informe.save()
        self.client.force_login(self.director)
        respuesta = self.client.get(reverse('informes:aprobacion'))
        self.assertContains(respuesta, 'Documentos del informe final')
        self.assertContains(respuesta, 'Certificado de las 60 horas:')
        self.assertContains(respuesta, self.url)
