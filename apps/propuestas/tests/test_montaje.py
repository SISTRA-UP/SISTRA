"""SISTRA-01 · Montaje de propuesta – Trabajo Social: pruebas unitarias.

Solo el responsable de este requisito edita este archivo.
Se ejecutan con: uv run python manage.py test apps.propuestas.tests.test_montaje
"""
import io
import zipfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.parametrizacion.models import (
    Carrera,
    EstadoPeriodo,
    Facultad,
    PeriodoAcademico,
)
from apps.personas.models import (
    Director,
    DirectorCarrera,
    EstadoInscripcion,
    Estudiante,
    EstudianteCarrera,
)
from apps.procesos.models import EstadoAvance, ProcesoTrabajoSocial
from apps.propuestas.forms.montaje import (
    CAMPOS_OBLIGATORIOS_ENVIO,
    MSG_01_03,
    MSG_01_04,
    MSG_01_05,
    MSG_SIN_HTML,
    CargaPlantillaWordForm,
    PropuestaMontajeForm,
)
from apps.propuestas.models import ActividadCronograma, EstadoTramite, Propuesta, SectorEntidad
from apps.propuestas.services.montaje import (
    CAMPOS_PLANTILLA_REQUERIDOS,
    PlantillaInvalidaError,
    extraer_datos_plantilla,
)
from apps.seguimiento.models import Auditoria, HistorialEstado, Notificacion
from apps.usuarios.models import Estado, Rol

Usuario = get_user_model()

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _docx_con_etiquetas(etiquetas: dict[str, str]) -> bytes:
    """Genera un .docx mínimo en memoria con los pares etiqueta: valor."""
    parrafos = ''.join(
        f'<w:p><w:r><w:t>{etiqueta}: {valor}</w:t></w:r></w:p>'
        for etiqueta, valor in etiquetas.items()
    )
    xml_content = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>'
        + parrafos +
        '</w:body>'
        '</w:document>'
    ).encode('utf-8')

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('word/document.xml', xml_content)
    return buf.getvalue()


# Todas las etiquetas obligatorias de la plantilla oficial
ETIQUETAS_COMPLETAS = {
    'Título de la propuesta': 'Proyecto de prueba',
    'Entidad': 'Fundación Test',
    'Sector de la entidad': 'Público',
    'Población beneficiada': '100 personas',
    'Identificación de la población': 'Jóvenes rurales',
    'Reseña histórica': 'Historia institucional',
    'Identificación de la necesidad': 'Necesidad identificada',
    'Justificación': 'Justificación del proyecto',
    'Objetivos': 'Objetivo general',
    'Referente teórico': 'Marco teórico',
    'Propuesta social': 'Metodología de trabajo',
    'Impacto social': 'Impacto esperado',
    'Zona': 'Rural',
    'Área': 'Educación',
    'Sector': 'Social',
    'Unidad': 'Vereda El Porvenir',
}

DATOS_COMPLETOS_ENVIO = {
    'accion': 'enviar',
    'titulo': 'Capacitación Digital en Comunidades Rurales',
    'entidad': 'Fundación Crecer',
    'sector_entidad': SectorEntidad.PRIVADO,
    'sector': 'Tecnología y Educación',
    'zona': 'Rural',
    'area': 'Desarrollo Comunitario',
    'unidad': 'Vereda El Porvenir',
    'poblacion_beneficiada': '80 familias campesinas',
    'identificacion_poblacion': 'Adultos y jóvenes con brecha digital',
    'resena_historica': 'La fundación opera desde 2018 impulsando la inclusión.',
    'identificacion_necesidad': 'Falta de acceso a competencias ofimáticas básicas.',
    'justificacion': 'Mejora las oportunidades de comercialización agrícola.',
    'objetivos': 'Capacitar a 80 personas en el uso de plataformas web.',
    'referente_teorico': 'Teoría de adopción tecnológica comunitaria.',
    'propuesta_social': 'Talleres prácticos semanales de 4 horas.',
    'impacto_social': 'Inserción productiva y cierre de brecha digital local.',
}


# ---------------------------------------------------------------------------
# Clase base
# ---------------------------------------------------------------------------

class BaseMontajeTestCase(TestCase):
    """Configuración base para las pruebas de montaje de propuestas."""

    def setUp(self):
        super().setUp()
        hoy = timezone.localdate()

        # Roles
        self.rol_estudiante, _ = Rol.objects.get_or_create(nombre='Estudiante')
        self.rol_director, _ = Rol.objects.get_or_create(nombre='Director')

        # Estructura institucional
        self.facultad = Facultad.objects.create(
            nombre='Facultad de Ingenierías y Arquitectura', estado=Estado.ACTIVO
        )
        self.carrera = Carrera.objects.create(
            facultad=self.facultad,
            nombre='Ingeniería de Sistemas',
            codigo='SIS-136',
            estado=Estado.ACTIVO,
        )

        # Periodo académico vigente
        self.periodo = PeriodoAcademico.objects.create(
            nombre='2026-2',
            fecha_inicio=hoy - timedelta(days=30),
            fecha_fin=hoy + timedelta(days=120),
            fecha_cierre_propuesta=hoy + timedelta(days=40),
            fecha_cierre_informe=hoy + timedelta(days=100),
            estado=EstadoPeriodo.VIGENTE,
        )

        # Director
        self.user_director = Usuario.objects.create_user(
            correo_institucional='director.montaje@unipamplona.edu.co',
            password='Password123!',
            nombre='Dra. Directora de Sistemas',
            cedula='1098555001',
            nombre_usuario='director.montaje',
            rol=self.rol_director,
            requiere_cambio_contrasena=False,
        )
        self.director = Director.objects.create(usuario=self.user_director)
        self.asignacion_director = DirectorCarrera.objects.create(
            director=self.director,
            carrera=self.carrera,
            fecha_inicio=hoy - timedelta(days=60),
            activo=True,
        )

        # Estudiante
        self.user_estudiante = Usuario.objects.create_user(
            correo_institucional='estudiante.montaje@unipamplona.edu.co',
            password='Password123!',
            nombre='Estudiante Deyson',
            cedula='1098555002',
            nombre_usuario='estudiante.montaje',
            rol=self.rol_estudiante,
            requiere_cambio_contrasena=False,
        )
        self.estudiante = Estudiante.objects.create(usuario=self.user_estudiante)
        self.inscripcion = EstudianteCarrera.objects.create(
            estudiante=self.estudiante,
            carrera=self.carrera,
            fecha_registro=hoy - timedelta(days=20),
            estado=EstadoInscripcion.ACTIVO,
        )
        self.proceso = ProcesoTrabajoSocial.objects.create(
            estudiante_carrera=self.inscripcion,
            fecha_inicio=timezone.now() - timedelta(days=15),
            estado=EstadoAvance.EN_CURSO,
        )


# ---------------------------------------------------------------------------
# Pruebas de vistas y flujos
# ---------------------------------------------------------------------------

class TestMontajeVistasYFlujos(BaseMontajeTestCase):
    """Pruebas de endpoints GET y POST para el montaje de la propuesta."""

    def test_acceso_requiere_login(self):
        """Usuarios no autenticados son redirigidos al login."""
        url = reverse('propuestas:montaje')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login', resp['Location'])

    def test_director_recibe_403(self):
        """Un Director que abre /propuestas/mi-propuesta/ recibe 403, no 500."""
        self.client.force_login(self.user_director)
        url = reverse('propuestas:montaje')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 403)

    def test_usuario_sin_permiso_montar_recibe_403(self):
        """Un usuario con perfil Estudiante pero sin permiso propuesta.montar recibe 403."""
        rol_sin_permiso = Rol.objects.create(nombre='Estudiante Restringido')
        self.user_estudiante.rol = rol_sin_permiso
        self.user_estudiante.save(update_fields=['rol'])

        self.client.force_login(self.user_estudiante)
        resp = self.client.get(reverse('propuestas:montaje'))
        self.assertEqual(resp.status_code, 403)

    def test_permiso_propuesta_montar_asignado_a_estudiante(self):
        """La migración siembra propuesta.montar activo y asignado al rol Estudiante."""
        self.assertTrue(self.user_estudiante.has_perm('propuesta.montar'))

    def test_get_muestra_formulario_inicial_vacio(self):
        """Un estudiante sin propuesta ve el formulario de nueva propuesta."""
        self.client.force_login(self.user_estudiante)
        url = reverse('propuestas:montaje')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Propuesta de Trabajo Social')
        self.assertContains(resp, 'Nueva Propuesta')

    def test_guardar_borrador_parcial_y_auditoria(self):
        """Un estudiante puede guardar un borrador con campos incompletos y queda registro en Auditoría."""
        self.client.force_login(self.user_estudiante)
        url = reverse('propuestas:montaje')
        data = {
            'accion': 'guardar',
            'titulo': 'Implementación de plataforma comunitaria',
            'entidad': 'Fundación Bienestar Social',
            'sector_entidad': SectorEntidad.PRIVADO,
        }
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)

        propuesta = Propuesta.objects.filter(proceso=self.proceso).first()
        self.assertIsNotNone(propuesta)
        self.assertEqual(propuesta.titulo, 'Implementación de plataforma comunitaria')
        self.assertEqual(propuesta.estado, EstadoTramite.BORRADOR)

        # Auditoría de creación
        auditoria = Auditoria.objects.filter(
            usuario=self.user_estudiante,
            tabla_afectada='propuesta',
            accion='Crear propuesta',
            resultado='Éxito',
        ).first()
        self.assertIsNotNone(auditoria)

    def test_guardar_borrador_existente_genera_auditoria_guardar(self):
        """Al guardar un borrador ya existente se registra 'Guardar borrador'."""
        hoy = timezone.localdate()
        propuesta = Propuesta.objects.create(
            proceso=self.proceso,
            periodo_academico=self.periodo,
            codigo='PROP-TEST-GUARD',
            titulo='Borrador inicial',
            estado=EstadoTramite.BORRADOR,
            fecha_inicio=hoy,
            fecha_fin=hoy + timedelta(days=30),
        )
        self.client.force_login(self.user_estudiante)
        self.client.post(reverse('propuestas:montaje'), {
            'accion': 'guardar',
            'titulo': 'Borrador actualizado',
        })
        auditoria = Auditoria.objects.filter(
            usuario=self.user_estudiante,
            accion='Guardar borrador',
            resultado='Éxito',
        ).first()
        self.assertIsNotNone(auditoria)

    def test_enviar_incompleto_falla_validacion(self):
        """No se permite enviar la propuesta si no está al 100% de obligatorios."""
        self.client.force_login(self.user_estudiante)
        url = reverse('propuestas:montaje')
        data = {
            'accion': 'enviar',
            'titulo': 'Proyecto Incompleto',
        }
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Para enviar la propuesta a revisión se deben completar todos los campos')

        prop = Propuesta.objects.filter(proceso=self.proceso).first()
        if prop:
            self.assertNotEqual(prop.estado, EstadoTramite.EN_REVISION)

    def test_enviar_completo_exitoso_y_notifica_y_auditoria(self):
        """Al completar todos los campos, el envío pasa a EN_REVISION, notifica y audita."""
        self.client.force_login(self.user_estudiante)
        url = reverse('propuestas:montaje')
        hoy = timezone.localdate()

        data = {
            **DATOS_COMPLETOS_ENVIO,
            'fecha_inicio': str(hoy),
            'fecha_fin': str(hoy + timedelta(days=90)),
            'cronograma-TOTAL_FORMS': '1',
            'cronograma-INITIAL_FORMS': '0',
            'cronograma-MIN_NUM_FORMS': '0',
            'cronograma-MAX_NUM_FORMS': '1000',
            'cronograma-0-orden': '1',
            'cronograma-0-nombre': 'Diagnóstico inicial',
            'cronograma-0-descripcion': 'Visita comunitaria',
            'cronograma-0-fecha_inicio': str(hoy),
            'cronograma-0-fecha_fin': str(hoy + timedelta(days=15)),
            'cronograma-0-responsable': 'Estudiante',
        }

        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)

        propuesta = Propuesta.objects.get(proceso=self.proceso)
        self.assertEqual(propuesta.estado, EstadoTramite.EN_REVISION)
        self.assertIsNotNone(propuesta.fecha_envio)

        # Historial
        historial = HistorialEstado.objects.filter(propuesta=propuesta).latest('fecha_hora')
        self.assertEqual(historial.estado_nuevo, EstadoTramite.EN_REVISION)

        # Notificación al director
        notif = Notificacion.objects.filter(usuario=self.user_director, propuesta=propuesta).first()
        self.assertIsNotNone(notif)
        self.assertIn('Capacitación Digital', notif.mensaje)

        # Auditoría de envío
        audit = Auditoria.objects.filter(
            usuario=self.user_estudiante,
            accion='Enviar propuesta',
            resultado='Éxito',
        ).first()
        self.assertIsNotNone(audit)

    def test_propuesta_en_revision_queda_bloqueada_y_auditoria_bloqueado(self):
        """La edición de una propuesta En revisión queda en Bloqueado en auditoría."""
        hoy = timezone.localdate()
        propuesta = Propuesta.objects.create(
            proceso=self.proceso,
            periodo_academico=self.periodo,
            codigo='PROP-TEST-BLOQ',
            titulo='Propuesta Bloqueada',
            estado=EstadoTramite.EN_REVISION,
            fecha_inicio=hoy,
            fecha_fin=hoy + timedelta(days=30),
        )

        self.client.force_login(self.user_estudiante)
        url = reverse('propuestas:montaje')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'se encuentra bloqueada para edición')

        # POST que debe ser rechazado
        self.client.post(url, {'accion': 'guardar', 'titulo': 'Cambio no permitido'})
        propuesta.refresh_from_db()
        self.assertEqual(propuesta.titulo, 'Propuesta Bloqueada')

        audit = Auditoria.objects.filter(
            usuario=self.user_estudiante,
            accion='Editar propuesta',
            resultado='Bloqueado',
        ).first()
        self.assertIsNotNone(audit)

    def test_sin_periodo_vigente_no_crea_propuesta(self):
        """Si no hay periodo vigente, la propuesta no se crea y se muestra aviso."""
        self.periodo.estado = EstadoPeriodo.CERRADO
        self.periodo.save()

        self.client.force_login(self.user_estudiante)
        resp = self.client.post(reverse('propuestas:montaje'), {
            'accion': 'guardar',
            'titulo': 'Propuesta sin periodo',
        })
        # Debe renderizar el formulario con el mensaje (no redirigir)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'No hay un periodo académico vigente')
        self.assertEqual(Propuesta.objects.filter(proceso=self.proceso).count(), 0)

    def test_crear_propuesta_asigna_version_plantilla(self):
        """Al crear una propuesta nueva se asigna la versión de plantilla vigente si existe."""
        from apps.parametrizacion.models import Plantilla, VersionPlantilla
        hoy = timezone.localdate()
        plantilla = Plantilla.objects.create(
            nombre='Plantilla Propuesta',
            tipo='propuesta',
            estado='Activo',
        )
        version = VersionPlantilla.objects.create(
            plantilla=plantilla,
            usuario=self.user_director,
            numero_version=1,
            nombre_archivo='propuesta_v1.docx',
            ruta_archivo='propuestas/propuesta_v1.docx',
            es_vigente=True,
        )

        self.client.force_login(self.user_estudiante)
        self.client.post(reverse('propuestas:montaje'), {
            'accion': 'guardar',
            'titulo': 'Propuesta con versión',
        })
        propuesta = Propuesta.objects.filter(proceso=self.proceso).first()
        self.assertIsNotNone(propuesta)
        self.assertEqual(propuesta.version_plantilla, version)

    def test_pantalla_montaje_incluye_enlace_descarga_plantilla(self):
        """Verifica que la pantalla de montaje contiene el botón de descarga con la ruta oficial."""
        self.client.force_login(self.user_estudiante)
        url = reverse('propuestas:montaje')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        url_descarga = reverse('parametrizacion:plantilla_propuesta_estudiante')
        self.assertContains(resp, url_descarga)
        self.assertContains(resp, 'Descargar plantilla')

    def test_estudiante_descarga_plantilla_y_autocompleta_16_campos(self):
        """Como estudiante, descarga la plantilla, la diligencia, la sube con Autocompletar desde Word y ve los 16 campos llenos."""
        import os
        import tempfile
        from django.test import override_settings
        from apps.parametrizacion.models import Plantilla, VersionPlantilla
        from apps.propuestas.services.plantilla_word import generar_docx_plantilla_oficial

        with tempfile.TemporaryDirectory() as tmp_dir:
            doc_dir = os.path.join(tmp_dir, 'documentos')
            os.makedirs(doc_dir, exist_ok=True)
            ruta_rel = os.path.join('documentos', 'plantilla_propuesta_trabajo_social.docx')
            with open(os.path.join(tmp_dir, ruta_rel), 'wb') as f:
                f.write(generar_docx_plantilla_oficial())

            plantilla = Plantilla.objects.create(
                nombre='Plantilla Propuesta',
                tipo='propuesta',
                estado='Activo',
            )
            VersionPlantilla.objects.create(
                plantilla=plantilla,
                usuario=self.user_director,
                numero_version=1,
                nombre_archivo='plantilla_propuesta_trabajo_social.docx',
                ruta_archivo=ruta_rel,
                es_vigente=True,
            )

            with override_settings(MEDIA_ROOT=tmp_dir):
                self.client.force_login(self.user_estudiante)
                url_descarga = reverse('parametrizacion:plantilla_propuesta_estudiante')
                resp_descarga = self.client.get(url_descarga)
                self.assertEqual(resp_descarga.status_code, 200)
                contenido_descargado = b''.join(resp_descarga.streaming_content)
                self.assertTrue(len(contenido_descargado) > 0)

        archivo = SimpleUploadedFile(
            'plantilla_propuesta_trabajo_social.docx',
            contenido_descargado,
            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        )
        url_montaje = reverse('propuestas:montaje')
        resp_post = self.client.post(
            url_montaje,
            {'accion': 'importar_word', 'archivo': archivo},
            follow=True,
        )
        self.assertEqual(resp_post.status_code, 200)
        self.assertContains(resp_post, 'Se autocompletaron')
        form = resp_post.context['form']
        for campo in CAMPOS_PLANTILLA_REQUERIDOS:
            self.assertTrue(form.initial.get(campo), f'El campo {campo} debe estar lleno')
        self.assertTrue(form.initial.get('fecha_inicio'))
        self.assertTrue(form.initial.get('fecha_fin'))

    def test_fechas_guardadas_vuelven_a_salir_al_abrir_propuesta(self):
        """Las fechas guardadas en la propuesta vuelven a renderizarse en formato ISO al reabrirla."""
        from datetime import date

        Propuesta.objects.create(
            proceso=self.proceso,
            periodo_academico=self.periodo,
            codigo='PROP-FECHAS-1',
            estado=EstadoTramite.BORRADOR,
            titulo='Propuesta con fechas',
            fecha_inicio=date(2026, 12, 1),
            fecha_fin=date(2026, 12, 31),
        )
        self.client.force_login(self.user_estudiante)
        resp = self.client.get(reverse('propuestas:montaje'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'value="2026-12-01"')
        self.assertContains(resp, 'value="2026-12-31"')

    def test_fecha_mala_en_word_vacia_fecha_guardada_previamente(self):
        """Si la propuesta ya tenía fechas guardadas, un Word con fechas inválidas las deja vacías."""
        from datetime import date

        Propuesta.objects.create(
            proceso=self.proceso,
            periodo_academico=self.periodo,
            codigo='PROP-FECHAS-2',
            estado=EstadoTramite.BORRADOR,
            titulo='Propuesta con fechas',
            fecha_inicio=date(2026, 2, 1),
            fecha_fin=date(2026, 6, 30),
        )
        etiquetas = {
            **ETIQUETAS_COMPLETAS,
            'Fecha estimada de inicio': '31/02/2026',
            'Fecha estimada de finalización': 'el lunes',
        }
        archivo = SimpleUploadedFile(
            'fechas_malas.docx',
            _docx_con_etiquetas(etiquetas),
            content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        )
        self.client.force_login(self.user_estudiante)
        resp = self.client.post(
            reverse('propuestas:montaje'),
            {'accion': 'importar_word', 'archivo': archivo},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Se autocompletaron 16 campo(s)')
        self.assertNotContains(resp, 'value="2026-02-01"')
        self.assertNotContains(resp, 'value="2026-06-30"')
        form = resp.context['form']
        self.assertEqual(form.initial.get('fecha_inicio'), '')
        self.assertEqual(form.initial.get('fecha_fin'), '')

    def test_carga_word_corrupto_rechaza_sin_error_500_y_audita_fallo(self):
        """Un Word con contenido corrupto se rechaza con MSG-01-03 sin error 500 y se audita Fallo."""
        self.client.force_login(self.user_estudiante)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('word/document.xml', b'<w:document><w:body><unclosed_tag')
        buf.seek(0)
        archivo = SimpleUploadedFile('corrupto.docx', buf.getvalue())

        resp = self.client.post(
            reverse('propuestas:montaje'),
            {'accion': 'importar_word', 'archivo': archivo},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, MSG_01_03)

        auditoria = Auditoria.objects.filter(
            usuario=self.user_estudiante,
            accion='Cargar plantilla',
            resultado='Fallo',
        ).first()
        self.assertIsNotNone(auditoria)

    def test_carga_word_muestra_etiquetas_faltantes(self):
        """Al subir una plantilla a la que le faltan etiquetas, la pantalla muestra MSG-01-03 y nombra las faltantes."""
        self.client.force_login(self.user_estudiante)
        etiquetas_parciales = {
            'Título de la propuesta': 'Proyecto Parcial',
            'Entidad': 'Entidad Parcial',
        }
        contenido = _docx_con_etiquetas(etiquetas_parciales)
        archivo = SimpleUploadedFile('incompleto.docx', contenido)

        resp = self.client.post(
            reverse('propuestas:montaje'),
            {'accion': 'importar_word', 'archivo': archivo},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, MSG_01_03)
        self.assertContains(resp, 'Etiquetas no encontradas')

        auditoria = Auditoria.objects.filter(
            usuario=self.user_estudiante,
            accion='Cargar plantilla',
            resultado='Fallo',
        ).latest('fecha_hora')
        self.assertIsNotNone(auditoria)
        self.assertIn('Faltan etiquetas', auditoria.detalle)

    def test_subir_archivo_no_docx_registra_auditoria_fallo(self):
        """Al subir un archivo que no es .docx queda en auditoría Cargar plantilla / Fallo."""
        self.client.force_login(self.user_estudiante)
        archivo = SimpleUploadedFile('documento.pdf', b'contenido pdf no docx')

        resp = self.client.post(
            reverse('propuestas:montaje'),
            {'accion': 'importar_word', 'archivo': archivo},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, MSG_01_04.rstrip('.'))

        auditoria = Auditoria.objects.filter(
            usuario=self.user_estudiante,
            accion='Cargar plantilla',
            resultado='Fallo',
        ).latest('fecha_hora')
        self.assertIsNotNone(auditoria)
        self.assertIn(MSG_01_04.rstrip('.'), auditoria.detalle)

    def test_enviar_incompleto_muestra_msg_05_en_campos_obligatorios(self):
        """Al intentar enviar con campos obligatorios vacíos se muestra MSG-01-05 en cada campo."""
        self.client.force_login(self.user_estudiante)
        resp = self.client.post(reverse('propuestas:montaje'), {
            'accion': 'enviar',
            'titulo': '',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, MSG_01_05)

    def test_guardar_borrador_sin_actividades_permitido(self):
        """R1 (D5): El borrador se puede guardar sin actividades en el cronograma."""
        self.client.force_login(self.user_estudiante)
        resp = self.client.post(reverse('propuestas:montaje'), {
            'accion': 'guardar',
            'titulo': 'Borrador sin cronograma',
            'cronograma-TOTAL_FORMS': '1',
            'cronograma-INITIAL_FORMS': '0',
            'cronograma-MIN_NUM_FORMS': '0',
            'cronograma-MAX_NUM_FORMS': '1000',
            'cronograma-0-orden': '',
            'cronograma-0-nombre': '',
            'cronograma-0-fecha_inicio': '',
            'cronograma-0-fecha_fin': '',
        })
        self.assertEqual(resp.status_code, 302)
        propuesta = Propuesta.objects.get(proceso=self.proceso)
        self.assertEqual(propuesta.estado, EstadoTramite.BORRADOR)
        self.assertEqual(propuesta.cronograma.count(), 0)

    def test_enviar_sin_actividades_bloqueado_por_d5(self):
        """R1 (D5): No se permite enviar la propuesta sin al menos una actividad en el cronograma."""
        from apps.propuestas.forms.montaje import MSG_R1_SIN_ACTIVIDADES
        self.client.force_login(self.user_estudiante)
        hoy = timezone.localdate()
        data = {
            **DATOS_COMPLETOS_ENVIO,
            'fecha_inicio': str(hoy),
            'fecha_fin': str(hoy + timedelta(days=90)),
            'cronograma-TOTAL_FORMS': '1',
            'cronograma-INITIAL_FORMS': '0',
            'cronograma-MIN_NUM_FORMS': '0',
            'cronograma-MAX_NUM_FORMS': '1000',
            'cronograma-0-orden': '',
            'cronograma-0-nombre': '',
            'cronograma-0-fecha_inicio': '',
            'cronograma-0-fecha_fin': '',
        }
        resp = self.client.post(reverse('propuestas:montaje'), data)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, MSG_R1_SIN_ACTIVIDADES)
        self.assertEqual(Propuesta.objects.filter(proceso=self.proceso).count(), 0)

        auditoria = Auditoria.objects.filter(
            usuario=self.user_estudiante,
            accion='Enviar propuesta',
            resultado='Fallo',
        ).latest('fecha_hora')
        self.assertIsNotNone(auditoria)
        self.assertIn('Sin actividades en el cronograma', auditoria.detalle)

    def test_cronograma_fecha_fin_anterior_a_inicio_muestra_msg_01_06(self):
        """R1: Una actividad con fecha_fin < fecha_inicio muestra MSG-01-06."""
        from apps.propuestas.forms.montaje import MSG_01_06
        self.client.force_login(self.user_estudiante)
        hoy = timezone.localdate()
        resp = self.client.post(reverse('propuestas:montaje'), {
            'accion': 'guardar',
            'titulo': 'Propuesta con error cronograma',
            'cronograma-TOTAL_FORMS': '1',
            'cronograma-INITIAL_FORMS': '0',
            'cronograma-MIN_NUM_FORMS': '0',
            'cronograma-MAX_NUM_FORMS': '1000',
            'cronograma-0-orden': '1',
            'cronograma-0-nombre': 'Actividad inválida',
            'cronograma-0-fecha_inicio': str(hoy + timedelta(days=10)),
            'cronograma-0-fecha_fin': str(hoy),
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, MSG_01_06)

    def test_cronograma_agregar_y_quitar_actividades_y_orden_unico(self):
        """R1: Se pueden agregar múltiples actividades, quitar una y validar orden único."""
        from apps.propuestas.models import ActividadCronograma
        self.client.force_login(self.user_estudiante)
        hoy = timezone.localdate()
        # Agregar 2 actividades con el mismo orden -> error
        resp_dup = self.client.post(reverse('propuestas:montaje'), {
            'accion': 'guardar',
            'titulo': 'Propuesta orden duplicado',
            'cronograma-TOTAL_FORMS': '2',
            'cronograma-INITIAL_FORMS': '0',
            'cronograma-MIN_NUM_FORMS': '0',
            'cronograma-MAX_NUM_FORMS': '1000',
            'cronograma-0-orden': '1',
            'cronograma-0-nombre': 'Act 1',
            'cronograma-0-fecha_inicio': str(hoy),
            'cronograma-0-fecha_fin': str(hoy + timedelta(days=5)),
            'cronograma-1-orden': '1',
            'cronograma-1-nombre': 'Act 2',
            'cronograma-1-fecha_inicio': str(hoy + timedelta(days=6)),
            'cronograma-1-fecha_fin': str(hoy + timedelta(days=10)),
        })
        self.assertEqual(resp_dup.status_code, 200)
        self.assertContains(resp_dup, 'El orden debe ser único')

        # Agregar 2 actividades válidas
        resp_ok = self.client.post(reverse('propuestas:montaje'), {
            'accion': 'guardar',
            'titulo': 'Propuesta con 2 actividades',
            'cronograma-TOTAL_FORMS': '2',
            'cronograma-INITIAL_FORMS': '0',
            'cronograma-MIN_NUM_FORMS': '0',
            'cronograma-MAX_NUM_FORMS': '1000',
            'cronograma-0-orden': '1',
            'cronograma-0-nombre': 'Act 1',
            'cronograma-0-fecha_inicio': str(hoy),
            'cronograma-0-fecha_fin': str(hoy + timedelta(days=5)),
            'cronograma-1-orden': '2',
            'cronograma-1-nombre': 'Act 2',
            'cronograma-1-fecha_inicio': str(hoy + timedelta(days=6)),
            'cronograma-1-fecha_fin': str(hoy + timedelta(days=10)),
        })
        self.assertEqual(resp_ok.status_code, 302)
        propuesta = Propuesta.objects.get(proceso=self.proceso)
        self.assertEqual(propuesta.cronograma.count(), 2)
        acts = list(propuesta.cronograma.order_by('orden'))

        # Quitar la primera actividad mediante DELETE
        resp_del = self.client.post(reverse('propuestas:montaje'), {
            'accion': 'guardar',
            'titulo': 'Propuesta con 1 actividad',
            'cronograma-TOTAL_FORMS': '2',
            'cronograma-INITIAL_FORMS': '2',
            'cronograma-MIN_NUM_FORMS': '0',
            'cronograma-MAX_NUM_FORMS': '1000',
            'cronograma-0-id_actividad_cronograma': str(acts[0].pk),
            'cronograma-0-propuesta': str(propuesta.pk),
            'cronograma-0-orden': '1',
            'cronograma-0-nombre': 'Act 1',
            'cronograma-0-fecha_inicio': str(hoy),
            'cronograma-0-fecha_fin': str(hoy + timedelta(days=5)),
            'cronograma-0-DELETE': 'on',
            'cronograma-1-id_actividad_cronograma': str(acts[1].pk),
            'cronograma-1-propuesta': str(propuesta.pk),
            'cronograma-1-orden': '2',
            'cronograma-1-nombre': 'Act 2',
            'cronograma-1-fecha_inicio': str(hoy + timedelta(days=6)),
            'cronograma-1-fecha_fin': str(hoy + timedelta(days=10)),
        })
        self.assertEqual(resp_del.status_code, 302)
        self.assertEqual(ActividadCronograma.objects.filter(propuesta=propuesta).count(), 1)
        self.assertEqual(propuesta.cronograma.first().nombre, 'Act 2')

    def test_enviar_con_cronograma_visible_en_sistra_02(self):
        """R1: Al enviar la propuesta con cronograma, SISTRA-02 detalle_propuesta lo muestra."""
        self.client.force_login(self.user_estudiante)
        hoy = timezone.localdate()
        data = {
            **DATOS_COMPLETOS_ENVIO,
            'fecha_inicio': str(hoy),
            'fecha_fin': str(hoy + timedelta(days=90)),
            'cronograma-TOTAL_FORMS': '1',
            'cronograma-INITIAL_FORMS': '0',
            'cronograma-MIN_NUM_FORMS': '0',
            'cronograma-MAX_NUM_FORMS': '1000',
            'cronograma-0-orden': '1',
            'cronograma-0-nombre': 'Taller comunitario',
            'cronograma-0-descripcion': 'Sesión de apertura',
            'cronograma-0-fecha_inicio': str(hoy),
            'cronograma-0-fecha_fin': str(hoy + timedelta(days=10)),
            'cronograma-0-responsable': 'Estudiante Deyson',
        }
        resp = self.client.post(reverse('propuestas:montaje'), data)
        self.assertEqual(resp.status_code, 302)
        propuesta = Propuesta.objects.get(proceso=self.proceso)

        self.client.force_login(self.user_director)
        resp_det = self.client.get(reverse('propuestas:detalle_propuesta', args=[propuesta.pk]))
        self.assertEqual(resp_det.status_code, 200)
        payload = resp_det.json()
        self.assertEqual(len(payload['cronograma']), 1)
        self.assertEqual(payload['cronograma'][0]['nombre'], 'Taller comunitario')
        self.assertEqual(payload['cronograma'][0]['responsable'], 'Estudiante Deyson')

    def test_cronograma_rechaza_html_en_sus_campos_de_texto(self):
        """R1 + R3: nombre, descripción y responsable del cronograma no aceptan HTML."""
        self.client.force_login(self.user_estudiante)
        hoy = timezone.localdate()
        for campo in ('nombre', 'descripcion', 'responsable'):
            with self.subTest(campo=campo):
                datos = {
                    'accion': 'guardar',
                    'titulo': 'Borrador con cronograma',
                    'cronograma-TOTAL_FORMS': '1',
                    'cronograma-INITIAL_FORMS': '0',
                    'cronograma-MIN_NUM_FORMS': '0',
                    'cronograma-MAX_NUM_FORMS': '1000',
                    'cronograma-0-orden': '1',
                    'cronograma-0-nombre': 'Diagnóstico',
                    'cronograma-0-descripcion': 'Visitas a la comunidad',
                    'cronograma-0-responsable': 'Estudiante',
                    'cronograma-0-fecha_inicio': str(hoy),
                    'cronograma-0-fecha_fin': str(hoy + timedelta(days=15)),
                }
                datos[f'cronograma-0-{campo}'] = '<script>alert(1)</script>'
                resp = self.client.post(reverse('propuestas:montaje'), datos)
                self.assertEqual(resp.status_code, 200)
                formset = resp.context['cronograma_formset']
                self.assertIn(MSG_SIN_HTML, formset.forms[0].errors.get(campo, []))
                self.assertFalse(ActividadCronograma.objects.exists())

    def test_limite_tamano_docx_parametrizado_en_2_mb(self):
        """E10: Con propuesta.max_mb_docx=2, un .docx de 3 MB se rechaza y el mensaje indica 2 MB."""
        from apps.parametrizacion.models import Parametro

        Parametro.objects.update_or_create(
            clave='propuesta.max_mb_docx',
            defaults={'valor': '2', 'usuario_actualizacion': self.user_director},
        )
        archivo_3mb = SimpleUploadedFile('grande.docx', b'x' * (3 * 1024 * 1024))
        form = CargaPlantillaWordForm(data={}, files={'archivo': archivo_3mb})
        self.assertFalse(form.is_valid())
        error_msg = form.errors['archivo'][0]
        self.assertEqual(error_msg, 'El archivo debe ser .docx y no superar el tamaño permitido (2 MB).')

    def test_limite_tamano_docx_acepta_exactamente_limite(self):
        """E10 (valor límite): Con propuesta.max_mb_docx=2, un .docx de exactamente 2 MB es aceptado."""
        from apps.parametrizacion.models import Parametro

        Parametro.objects.update_or_create(
            clave='propuesta.max_mb_docx',
            defaults={'valor': '2', 'usuario_actualizacion': self.user_director},
        )
        archivo_exacto = SimpleUploadedFile('exacto.docx', b'x' * (2 * 1024 * 1024))
        form = CargaPlantillaWordForm(data={}, files={'archivo': archivo_exacto})
        self.assertTrue(form.is_valid(), form.errors)

    def test_limite_tamano_docx_rechaza_limite_mas_un_byte(self):
        """E10 (valor límite): Con propuesta.max_mb_docx=2, un .docx de 2 MB + 1 byte se rechaza con MSG-01-04."""
        from apps.parametrizacion.models import Parametro

        Parametro.objects.update_or_create(
            clave='propuesta.max_mb_docx',
            defaults={'valor': '2', 'usuario_actualizacion': self.user_director},
        )
        archivo_excedido = SimpleUploadedFile('excedido.docx', b'x' * (2 * 1024 * 1024 + 1))
        form = CargaPlantillaWordForm(data={}, files={'archivo': archivo_excedido})
        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.errors['archivo'][0],
            'El archivo debe ser .docx y no superar el tamaño permitido (2 MB).',
        )

    def test_rechaza_html_o_scripts_en_campos_de_texto_y_acepta_texto_normal(self):
        """R3: Un campo con <script> o HTML se rechaza con MSG_SIN_HTML; texto normal se guarda."""
        self.client.force_login(self.user_estudiante)
        url = reverse('propuestas:montaje')

        resp_xss = self.client.post(url, {
            'accion': 'guardar',
            'titulo': 'Propuesta <script>alert(1)</script>',
            'justificacion': 'Texto normal sin etiquetas',
        })
        self.assertEqual(resp_xss.status_code, 200)
        self.assertContains(resp_xss, MSG_SIN_HTML)
        self.assertEqual(Propuesta.objects.filter(proceso=self.proceso).count(), 0)

        resp_ok = self.client.post(url, {
            'accion': 'guardar',
            'titulo': 'Propuesta limpia',
            'justificacion': 'Texto normal sin etiquetas',
        })
        self.assertEqual(resp_ok.status_code, 302)
        self.assertEqual(Propuesta.objects.filter(proceso=self.proceso).count(), 1)

    def test_enviar_con_html_en_campo_obligatorio_solo_muestra_msg_sin_html(self):
        """R3: Al enviar con HTML en un campo obligatorio, solo aparece MSG_SIN_HTML
        y el campo no se cuenta como faltante ni muestra MSG_01_05."""
        self.client.force_login(self.user_estudiante)
        hoy = timezone.localdate()
        data = {
            **DATOS_COMPLETOS_ENVIO,
            'titulo': '<b>Título</b>',
            'fecha_inicio': str(hoy),
            'fecha_fin': str(hoy + timedelta(days=90)),
        }
        resp = self.client.post(reverse('propuestas:montaje'), data)
        self.assertEqual(resp.status_code, 200)

        form = resp.context['form']

        # El campo 'titulo' solo debe tener MSG_SIN_HTML, no MSG_01_05
        errores_titulo = form.errors.get('titulo', [])
        self.assertIn(MSG_SIN_HTML, errores_titulo)
        self.assertNotIn(MSG_01_05, errores_titulo)

        # El campo no debe aparecer en la lista "Faltan: ..."
        errores_no_field = form.non_field_errors()
        for error in errores_no_field:
            self.assertNotIn('Título de la propuesta', str(error))

        # La propuesta no debe cambiar de estado a EN_REVISION
        prop = Propuesta.objects.filter(proceso=self.proceso).first()
        if prop:
            self.assertNotEqual(prop.estado, EstadoTramite.EN_REVISION)

    def test_campos_desplegables_y_valores_por_defecto(self):
        """Los campos zona, sector, unidad_regional, area y unidad se renderizan como <select> con sus valores iniciales."""
        self.client.force_login(self.user_estudiante)
        url = reverse('propuestas:montaje')

        resp_get = self.client.get(url)
        self.assertEqual(resp_get.status_code, 200)
        form = resp_get.context['form']
        for campo in ('zona', 'sector', 'unidad_regional', 'area', 'unidad'):
            self.assertContains(resp_get, f'<select name="{campo}"')
        self.assertEqual(form.initial.get('zona'), 'Nacional')
        self.assertEqual(form.initial.get('area'), 'Apoyo institucional')

        resp_post = self.client.post(url, {
            'accion': 'guardar',
            'titulo': 'Propuesta con desplegables',
            'zona': 'Nacional',
            'unidad_regional': 'Pamplona',
            'area': 'Educación',
            'sector': 'Básica primaria',
            'unidad': 'Desarrollo curricular',
        })
        self.assertEqual(resp_post.status_code, 302)
        prop = Propuesta.objects.get(proceso=self.proceso)
        self.assertEqual(prop.zona, 'Nacional')
        self.assertEqual(prop.unidad_regional, 'Pamplona')
        self.assertEqual(prop.area, 'Educación')
        self.assertEqual(prop.sector, 'Básica primaria')
        self.assertEqual(prop.unidad, 'Desarrollo curricular')

    def test_fechas_fuera_de_periodo_vigente_son_rechazadas(self):
        """Las fechas de inicio/fin fuera del periodo académico vigente se rechazan."""
        self.client.force_login(self.user_estudiante)
        url = reverse('propuestas:montaje')

        resp_bad = self.client.post(url, {
            'accion': 'guardar',
            'titulo': 'Fechas fuera de periodo',
            'fecha_inicio': str(self.periodo.fecha_inicio - timedelta(days=1)),
            'fecha_fin': str(self.periodo.fecha_fin + timedelta(days=1)),
        })
        self.assertEqual(resp_bad.status_code, 200)
        form_bad = resp_bad.context['form']
        self.assertIn('fecha_inicio', form_bad.errors)
        self.assertIn('fecha_fin', form_bad.errors)
        self.assertEqual(Propuesta.objects.filter(proceso=self.proceso).count(), 0)

        resp_ok = self.client.post(url, {
            'accion': 'guardar',
            'titulo': 'Fechas dentro de periodo',
            'fecha_inicio': str(self.periodo.fecha_inicio),
            'fecha_fin': str(self.periodo.fecha_fin),
        })
        self.assertEqual(resp_ok.status_code, 302)
        self.assertEqual(Propuesta.objects.filter(proceso=self.proceso).count(), 1)


# ---------------------------------------------------------------------------
# Pruebas del servicio de plantilla Word
# ---------------------------------------------------------------------------

class TestServicioPlantillaWord(TestCase):
    """Pruebas del parser de plantilla Word (.docx)."""

    def test_validador_rechaza_archivos_no_docx(self):
        """El formulario rechaza archivos que no sean .docx (MSG-01-04)."""
        archivo = SimpleUploadedFile('documento.pdf', b'contenido')
        form = CargaPlantillaWordForm(data={}, files={'archivo': archivo})
        self.assertFalse(form.is_valid())
        from apps.propuestas.forms.montaje import MSG_01_04
        self.assertIn(MSG_01_04.rstrip('.'), form.errors['archivo'][0])

    def test_word_sin_plantilla_sistra_se_rechaza_con_msg_03(self):
        """Un Word que no es la plantilla de SISTRA se rechaza con MSG-01-03."""
        # Documento con párrafos que no coinciden con ninguna etiqueta oficial
        xml_content = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body>'
            '<w:p><w:r><w:t>Problema: descripción del problema</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Actividades: lista de actividades</w:t></w:r></w:p>'
            '</w:body>'
            '</w:document>'
        ).encode('utf-8')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('word/document.xml', xml_content)
        buf.seek(0)

        with self.assertRaises(PlantillaInvalidaError):
            extraer_datos_plantilla(buf)

    def test_word_con_todas_las_etiquetas_llena_campos(self):
        """Un Word con todas las etiquetas de SISTRA completa los campos correctamente."""
        contenido = _docx_con_etiquetas(ETIQUETAS_COMPLETAS)
        buf = io.BytesIO(contenido)
        datos, avisos = extraer_datos_plantilla(buf)

        self.assertEqual(datos.get('titulo'), 'Proyecto de prueba')
        self.assertEqual(datos.get('entidad'), 'Fundación Test')
        self.assertEqual(datos.get('sector_entidad'), SectorEntidad.PUBLICO)
        self.assertEqual(datos.get('zona'), 'Rural')
        self.assertEqual(datos.get('area'), 'Educación')
        self.assertEqual(datos.get('sector'), 'Social')
        self.assertEqual(datos.get('unidad'), 'Vereda El Porvenir')
        self.assertEqual(avisos, [])

    def test_sector_invalido_deja_vacio_y_avisa(self):
        """Si el sector de la entidad no es Público ni Privado, se deja vacío y se avisa."""
        etiquetas = {**ETIQUETAS_COMPLETAS, 'Sector de la entidad': 'Mixto'}
        contenido = _docx_con_etiquetas(etiquetas)
        datos, avisos = extraer_datos_plantilla(io.BytesIO(contenido))
        self.assertNotIn('sector_entidad', datos)
        self.assertTrue(any('Sector de la entidad' in av for av in avisos))

    def test_extraccion_desde_docx_xml_valido(self):
        """Genera un .docx mínimo con zipfile y valida extracción de campos presentes."""
        # Solo un subconjunto de etiquetas → debe fallar la validación de plantilla
        xml_content = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body>'
            '<w:p><w:r><w:t>Título de la propuesta: Alfabetización Digital Rural</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Entidad: Asociación Progresar</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Justificación: Necesidad sentida de la comunidad</w:t></w:r></w:p>'
            '</w:body>'
            '</w:document>'
        ).encode('utf-8')

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('word/document.xml', xml_content)
        buf.seek(0)

        # Falta la mayoría de etiquetas → PlantillaInvalidaError
        with self.assertRaises(PlantillaInvalidaError) as ctx:
            extraer_datos_plantilla(buf)
        self.assertIn('Etiquetas no encontradas', str(ctx.exception))

    def test_sector_publico_sin_tilde_o_mayusculas_normaliza_a_valor_oficial(self):
        """«publico» o «PÚBLICO» en la plantilla queda como el valor oficial «Público»."""
        # 1. minúsculas sin tilde
        etiquetas_min = {**ETIQUETAS_COMPLETAS, 'Sector de la entidad': 'publico'}
        datos_min, avisos_min = extraer_datos_plantilla(io.BytesIO(_docx_con_etiquetas(etiquetas_min)))
        self.assertEqual(datos_min.get('sector_entidad'), SectorEntidad.PUBLICO)
        self.assertEqual(datos_min.get('sector_entidad'), 'Público')
        self.assertEqual(avisos_min, [])

        # 2. mayúsculas con tilde
        etiquetas_may = {**ETIQUETAS_COMPLETAS, 'Sector de la entidad': 'PÚBLICO'}
        datos_may, avisos_may = extraer_datos_plantilla(io.BytesIO(_docx_con_etiquetas(etiquetas_may)))
        self.assertEqual(datos_may.get('sector_entidad'), SectorEntidad.PUBLICO)
        self.assertEqual(datos_may.get('sector_entidad'), 'Público')
        self.assertEqual(avisos_may, [])

        # 3. mayúsculas privado
        etiquetas_priv = {**ETIQUETAS_COMPLETAS, 'Sector de la entidad': 'PRIVADO'}
        datos_priv, avisos_priv = extraer_datos_plantilla(io.BytesIO(_docx_con_etiquetas(etiquetas_priv)))
        self.assertEqual(datos_priv.get('sector_entidad'), SectorEntidad.PRIVADO)
        self.assertEqual(datos_priv.get('sector_entidad'), 'Privado')
        self.assertEqual(avisos_priv, [])

    def test_word_contenido_corrupto_lanza_plantilla_invalida_error(self):
        """Un Word con document.xml corrupto lanza PlantillaInvalidaError (no ParseError)."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('word/document.xml', b'<w:document><w:body><unclosed')
        buf.seek(0)

        with self.assertRaises(PlantillaInvalidaError):
            extraer_datos_plantilla(buf)

    def test_fecha_mal_escrita_deja_campos_vacios_y_avisa(self):
        """Un Word con fechas mal escritas deja ambos campos vacíos y genera avisos."""
        etiquetas = {
            **ETIQUETAS_COMPLETAS,
            'Fecha estimada de inicio': '31/02/20x6',
            'Fecha estimada de finalización': 'el lunes',
        }
        contenido = _docx_con_etiquetas(etiquetas)
        datos, avisos = extraer_datos_plantilla(io.BytesIO(contenido))
        self.assertEqual(datos['fecha_inicio'], '')
        self.assertEqual(datos['fecha_fin'], '')
        self.assertTrue(any('Fecha estimada de inicio' in av for av in avisos))
        self.assertTrue(any('Fecha estimada de finalización' in av for av in avisos))

        # También rechaza fechas imposibles en calendario como 31/02/2026
        etiquetas_calendario = {
            **ETIQUETAS_COMPLETAS,
            'Fecha estimada de inicio': '31/02/2026',
            'Fecha estimada de finalización': '2026-02-31',
        }
        datos_cal, avisos_cal = extraer_datos_plantilla(io.BytesIO(_docx_con_etiquetas(etiquetas_calendario)))
        self.assertEqual(datos_cal['fecha_inicio'], '')
        self.assertEqual(datos_cal['fecha_fin'], '')
        self.assertEqual(len(avisos_cal), 2)

    def test_plantilla_oficial_usa_ejemplo_dd_mm_aaaa_y_se_normaliza(self):
        """La plantilla oficial muestra fechas ejemplo en dd/mm/aaaa y se normalizan a ISO."""
        from apps.propuestas.services.plantilla_word import generar_docx_plantilla_oficial

        docx_bytes = generar_docx_plantilla_oficial()
        with zipfile.ZipFile(io.BytesIO(docx_bytes)) as z:
            xml_text = z.read('word/document.xml').decode('utf-8')
        self.assertIn('01/02/2026', xml_text)
        self.assertIn('30/06/2026', xml_text)
        self.assertNotIn('2026-02-01', xml_text)

        datos, avisos = extraer_datos_plantilla(io.BytesIO(docx_bytes))
        self.assertEqual(datos.get('fecha_inicio'), '2026-02-01')
        self.assertEqual(datos.get('fecha_fin'), '2026-06-30')
        self.assertEqual(avisos, [])
