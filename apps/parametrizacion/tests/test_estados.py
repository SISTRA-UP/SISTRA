"""SISTRA-11 · Parametrización: pruebas de estados del proceso (actividades y tipos de rechazo).

Se ejecutan con:
    uv run python manage.py test apps.parametrizacion.tests.test_estados
"""

from django.test import TestCase
from django.urls import reverse

from apps.parametrizacion.models import Actividad, TipoRechazo
from apps.propuestas.tests import test_montaje
from apps.seguimiento.models import Auditoria
from apps.usuarios.models import Estado, Permiso, Rol, RolPermiso, Usuario


def _crear_admin():
    rol, _ = Rol.objects.get_or_create(nombre='Administrador', defaults={'estado': Estado.ACTIVO})
    usuario = Usuario.objects.create_user(
        correo_institucional='admin.estados@unipamplona.edu.co',
        password='Admin1234',
        nombre='Admin Estados',
        cedula='999000008',
        nombre_usuario='admin.estados',
        rol=rol,
        requiere_cambio_contrasena=False,
        estado=Estado.ACTIVO,
    )
    permiso, _ = Permiso.objects.get_or_create(
        nombre='sistema.parametrizar',
        defaults={'descripcion': 'Acceso a parametrización', 'estado': 'Activo'},
    )
    RolPermiso.objects.get_or_create(rol=rol, permiso=permiso)
    return usuario


def _crear_director():
    rol, _ = Rol.objects.get_or_create(nombre='Director', defaults={'estado': Estado.ACTIVO})
    return Usuario.objects.create_user(
        correo_institucional='director.estados@unipamplona.edu.co',
        password='Dir1234',
        nombre='Director Estados',
        cedula='999000009',
        nombre_usuario='director.estados',
        rol=rol,
        requiere_cambio_contrasena=False,
        estado=Estado.ACTIVO,
    )


class EstadosViewTests(TestCase):

    def setUp(self):
        self.admin = _crear_admin()
        self.director = _crear_director()
        self.client.force_login(self.admin)

    def test_sin_sesion_redirige(self):
        self.client.logout()
        resp = self.client.get(reverse('parametrizacion:estados'))
        self.assertEqual(resp.status_code, 302)

    def test_director_no_tiene_acceso(self):
        self.client.force_login(self.director)
        resp = self.client.get(reverse('parametrizacion:estados'))
        self.assertEqual(resp.status_code, 403)

    def test_admin_ve_lista_estados(self):
        Actividad.objects.create(
            nombre='Propuesta de Trabajo Social',
            descripcion='Presentación inicial',
            orden=97,
            obligatoria=True,
            estado='Activo',
        )
        TipoRechazo.objects.create(
            nombre='Falta de acta de compromiso',
            descripcion='No adjunta acta',
            estado='Activo',
        )
        resp = self.client.get(reverse('parametrizacion:estados'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Estados del proceso')
        self.assertContains(resp, 'Propuesta de Trabajo Social')
        self.assertContains(resp, 'Falta de acta de compromiso')
        self.assertNotContains(resp, 'Borrador')

    def test_crear_actividad_exitosa(self):
        resp = self.client.post(reverse('parametrizacion:actividad_nueva'), {
            'nombre': 'Informe Final',
            'descripcion': 'Entrega de informe al finalizar horas',
            'orden': 98,
            'obligatoria': True,
            'estado': 'Activo',
        })
        self.assertRedirects(resp, reverse('parametrizacion:estados'))
        self.assertTrue(Actividad.objects.filter(nombre='Informe Final', orden=98).exists())
        self.assertTrue(Auditoria.objects.filter(accion='Crear etapa del proceso').exists())

    def test_crear_actividad_orden_duplicado_falla(self):
        Actividad.objects.create(nombre='Etapa existente', descripcion='', orden=1, obligatoria=False, estado='Activo')
        resp = self.client.post(reverse('parametrizacion:actividad_nueva'), {
            'nombre': 'Otra etapa con orden 1',
            'descripcion': '',
            'orden': 1,
            'obligatoria': False,
            'estado': 'Activo',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Ya existe una etapa con el orden 1')

    def test_editar_actividad(self):
        actividad = Actividad.objects.create(
            nombre='Etapa Inicial', descripcion='', orden=99, obligatoria=True, estado='Activo'
        )
        resp = self.client.post(reverse('parametrizacion:actividad_editar', args=[actividad.pk]), {
            'nombre': 'Etapa Inicial Modificada',
            'descripcion': 'Nueva descripción',
            'orden': 99,
            'obligatoria': False,
            'estado': 'Inactivo',
        })
        self.assertRedirects(resp, reverse('parametrizacion:estados'))
        actividad.refresh_from_db()
        self.assertEqual(actividad.nombre, 'Etapa Inicial Modificada')
        self.assertEqual(actividad.estado, 'Inactivo')
        self.assertFalse(actividad.obligatoria)
        self.assertTrue(Auditoria.objects.filter(accion='Editar etapa del proceso').exists())

    def test_crear_tipo_rechazo_exitoso(self):
        resp = self.client.post(reverse('parametrizacion:rechazo_nuevo'), {
            'nombre': 'Tema no pertinente',
            'descripcion': 'El proyecto no cumple las líneas de acción',
            'estado': 'Activo',
        })
        self.assertRedirects(resp, reverse('parametrizacion:estados'))
        self.assertTrue(TipoRechazo.objects.filter(nombre='Tema no pertinente').exists())
        self.assertTrue(Auditoria.objects.filter(accion='Crear tipo de rechazo').exists())

    def test_crear_tipo_rechazo_nombre_duplicado_falla(self):
        TipoRechazo.objects.create(nombre='Plagio', descripcion='', estado='Activo')
        resp = self.client.post(reverse('parametrizacion:rechazo_nuevo'), {
            'nombre': 'Plagio',
            'descripcion': 'Copia sin citar',
            'estado': 'Activo',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Ya existe un tipo de rechazo con el nombre')

    def test_editar_tipo_rechazo(self):
        tipo = TipoRechazo.objects.create(
            nombre='Falta firma', descripcion='', estado='Activo'
        )
        resp = self.client.post(reverse('parametrizacion:rechazo_editar', args=[tipo.pk]), {
            'nombre': 'Falta firma del director de proyecto',
            'descripcion': 'Requiere visto bueno',
            'estado': 'Inactivo',
        })
        self.assertRedirects(resp, reverse('parametrizacion:estados'))
        tipo.refresh_from_db()
        self.assertEqual(tipo.nombre, 'Falta firma del director de proyecto')
        self.assertEqual(tipo.estado, 'Inactivo')
        self.assertTrue(Auditoria.objects.filter(accion='Editar tipo de rechazo').exists())

    def test_eliminar_actividad(self):
        actividad = Actividad.objects.create(
            nombre='Etapa para borrar', descripcion='', orden=9, obligatoria=False, estado='Activo'
        )
        resp = self.client.post(reverse('parametrizacion:actividad_eliminar', args=[actividad.pk]))
        self.assertRedirects(resp, reverse('parametrizacion:estados'))
        self.assertFalse(Actividad.objects.filter(pk=actividad.pk).exists())
        self.assertTrue(Auditoria.objects.filter(accion='Eliminar etapa del proceso').exists())

    def test_get_no_recrea_una_etapa_eliminada(self):
        actividad = Actividad.objects.create(
            nombre='Etapa eliminada', descripcion='', orden=9, obligatoria=False, estado='Activo'
        )
        actividad.delete()

        resp = self.client.get(reverse('parametrizacion:estados'))

        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Actividad.objects.filter(nombre='Etapa eliminada').exists())
        self.assertNotContains(resp, 'Etapa eliminada')

    def test_eliminar_tipo_rechazo(self):
        tipo = TipoRechazo.objects.create(
            nombre='Rechazo para borrar', descripcion='', estado='Activo'
        )
        resp = self.client.post(reverse('parametrizacion:rechazo_eliminar', args=[tipo.pk]))
        self.assertRedirects(resp, reverse('parametrizacion:estados'))
        self.assertFalse(TipoRechazo.objects.filter(pk=tipo.pk).exists())
        self.assertTrue(Auditoria.objects.filter(accion='Eliminar tipo de rechazo').exists())



class OrdenTiposRechazoTests(test_montaje.BaseMontajeTestCase):
    """D7: los tipos de rechazo tienen orden y el Director los ve en ese orden."""

    def setUp(self):
        super().setUp()
        self.admin = Usuario.objects.create_superuser(
            'admin.rechazos@unipamplona.edu.co', 'Clave-Segura-123',
            nombre='Admin', cedula='900000301', nombre_usuario='admin.rechazos',
        )
        self.client.force_login(self.admin)
        TipoRechazo.objects.all().delete()
        self.a = TipoRechazo.objects.create(nombre='A primero', estado='Activo', orden=1)
        self.b = TipoRechazo.objects.create(nombre='B segundo', estado='Activo', orden=2)
        self.c = TipoRechazo.objects.create(nombre='C inactivo', estado='Inactivo', orden=3)

    def opciones(self):
        from apps.informes.forms.aprobacion import DecisionInformeForm
        from apps.propuestas.forms.aprobacion import RechazoPropuestaForm
        from apps.propuestas.forms.aprobacion_masiva import AccionMasivaForm

        return [
            [t.nombre for t in formulario().fields['tipo_rechazo'].queryset]
            for formulario in (RechazoPropuestaForm, DecisionInformeForm, AccionMasivaForm)
        ]

    def test_el_orden_nuevo_se_ve_al_rechazar_y_el_inactivo_no_sale(self):
        self.assertEqual(self.opciones(), [['A primero', 'B segundo']] * 3)
        self.client.post(reverse('parametrizacion:rechazo_mover', args=[self.b.pk]), {'direccion': 'subir'})
        self.assertEqual(self.opciones(), [['B segundo', 'A primero']] * 3)
        self.assertTrue(Auditoria.objects.filter(accion='Ordenar tipo de rechazo').exists())
        pantalla = self.client.get(reverse('parametrizacion:estados'))
        self.assertContains(pantalla, 'Tipos de rechazo: las causales que el Director escoge al rechazar una propuesta o un informe. Salen en los reportes.')

    def test_uno_usado_no_se_borra(self):
        from apps.propuestas.models import EstadoTramite, Propuesta
        from apps.seguimiento.models import HistorialEstado

        propuesta = Propuesta.objects.create(
            proceso=self.proceso, periodo_academico=self.periodo, codigo='PROP-RECH-1',
            titulo='Rechazada', estado=EstadoTramite.RECHAZADO,
        )
        HistorialEstado.objects.create(
            propuesta=propuesta, usuario=self.user_director, estado_anterior=EstadoTramite.EN_REVISION,
            estado_nuevo=EstadoTramite.RECHAZADO, tipo_accion='Rechazo', tipo_rechazo=self.a,
            observacion='No cumple',
        )
        respuesta = self.client.post(reverse('parametrizacion:rechazo_eliminar', args=[self.a.pk]), follow=True)
        self.assertContains(respuesta, '“A primero” ya se usó en 1 decisiones. No se puede quitar: inactívalo para que no salga al rechazar.')
        self.assertTrue(TipoRechazo.objects.filter(pk=self.a.pk).exists())

    def test_uno_nuevo_queda_al_final(self):
        self.client.post(reverse('parametrizacion:rechazo_nuevo'), {'nombre': 'D nuevo', 'descripcion': '', 'estado': 'Activo'})
        self.assertEqual(TipoRechazo.objects.get(nombre='D nuevo').orden, 4)
