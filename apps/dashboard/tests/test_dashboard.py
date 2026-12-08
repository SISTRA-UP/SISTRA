import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import models
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.dashboard.views.dashboard import MSG_14_02, _validar_estado_sesion
from apps.informes.models import Informe
from apps.parametrizacion.models import (
    Carrera,
    EstadoPeriodo,
    Facultad,
    Parametro,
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
from apps.propuestas.forms.aprobacion import RESULTADO_EXITO
from apps.propuestas.models import EstadoTramite, Propuesta
from apps.seguimiento.models import Auditoria, Notificacion
from apps.usuarios.models import Estado, Permiso, Rol, RolPermiso

Usuario = get_user_model()


class DashboardVistasTests(TestCase):
    def setUp(self):
        self.permiso = Permiso.objects.get(nombre='dashboard.ver')
        self.rol_admin = Rol.objects.get(nombre='Administrador')
        self.rol_estudiante = Rol.objects.get(nombre='Estudiante')
        self.rol_director = Rol.objects.get(nombre='Director')

        self.facultad = Facultad.objects.create(nombre='Facultad de Ingenierías')
        self.carrera = Carrera.objects.create(
            facultad=self.facultad,
            nombre='Ingeniería de Sistemas',
            codigo='IS-TEST',
        )

        self.admin = Usuario.objects.create_user(
            correo_institucional='admin.test@unipamplona.edu.co',
            password='ClaveSegura123!',
            rol=self.rol_admin,
            nombre='Admin Test',
            cedula='900000001',
            nombre_usuario='admin_test',
            requiere_cambio_contrasena=False,
        )
        self.director_user = Usuario.objects.create_user(
            correo_institucional='dir.test@unipamplona.edu.co',
            password='ClaveSegura123!',
            rol=self.rol_director,
            nombre='Director Test',
            cedula='900000003',
            nombre_usuario='dir_test',
            requiere_cambio_contrasena=False,
        )
        self.director = Director.objects.create(usuario=self.director_user)
        DirectorCarrera.objects.create(
            director=self.director,
            carrera=self.carrera,
            fecha_inicio=timezone.localdate(),
            activo=True,
        )

        self.estudiante_user = Usuario.objects.create_user(
            correo_institucional='est.test@unipamplona.edu.co',
            password='ClaveSegura123!',
            rol=self.rol_estudiante,
            nombre='Estudiante Test',
            cedula='900000002',
            nombre_usuario='est_test',
            requiere_cambio_contrasena=False,
        )
        self.estudiante = Estudiante.objects.create(usuario=self.estudiante_user)
        EstudianteCarrera.objects.create(
            estudiante=self.estudiante,
            carrera=self.carrera,
            estado=EstadoInscripcion.ACTIVO,
        )

    def test_anonimo_redirige_a_login(self):
        respuesta = self.client.get(reverse('dashboard:inicio'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse('usuarios:login'), respuesta.url)

    def test_cierre_forzado_por_rol_inactivo_no_se_audita_como_expiracion(self):
        respuesta_login = self.client.post(
            reverse('usuarios:login'),
            {
                'correo': self.admin.correo_institucional,
                'contrasena': 'ClaveSegura123!',
            },
        )
        self.assertEqual(respuesta_login.status_code, 302)
        self.assertIn('sistra_hubo_sesion', self.client.cookies)

        self.rol_admin.estado = Estado.INACTIVO
        self.rol_admin.save(update_fields=['estado'])
        request = RequestFactory().get(reverse('dashboard:inicio'))
        request.user = self.admin
        request.session = self.client.session
        respuesta = _validar_estado_sesion(request)

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.url, reverse('usuarios:login'))
        self.assertFalse(Auditoria.objects.filter(accion='Sesión vencida').exists())
        self.assertEqual(respuesta.cookies['sistra_hubo_sesion'].value, '')

    def test_usuario_sin_permiso_del_inicio_va_a_su_primera_pantalla(self):
        # H-01: un rol sin «dashboard.ver» entra a lo que sus permisos le dejan ver.
        RolPermiso.objects.filter(rol=self.rol_estudiante, permiso=self.permiso).delete()
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('dashboard:inicio'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertNotEqual(respuesta.url, reverse('dashboard:estudiante'))

    def test_usuario_sin_ningun_permiso_recibe_403(self):
        RolPermiso.objects.filter(rol=self.rol_estudiante).delete()
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('dashboard:inicio'))
        self.assertEqual(respuesta.status_code, 403)

    def test_panel_administrador_muestra_tarjetas_filtros_y_tablas(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('dashboard:inicio'), follow=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Estudiantes activos')
        self.assertContains(respuesta, 'Propuestas en revisión')
        self.assertContains(respuesta, 'Roles y permisos')
        self.assertContains(respuesta, 'Parametrización')
        self.assertContains(respuesta, '>Buscar</button>')
        self.assertContains(respuesta, 'data-busqueda-en-vivo')
        self.assertContains(respuesta, 'dashboard/css/inicio.css')
        self.assertContains(respuesta, 'Panorama por carrera')
        self.assertContains(respuesta, 'Usuarios del sistema')
        self.assertTrue(
            Auditoria.objects.filter(
                usuario=self.admin, accion='CONSULTA_DASHBOARD'
            ).exists()
        )

    def test_panel_administrador_muestra_carrera_por_usuario(self):
        # R7: se agrega una carrera inactiva al Director para demostrar
        # que el filtro `asignacion.activo` en services.py la excluye.
        carrera_anterior = Carrera.objects.create(
            facultad=self.facultad,
            nombre='Derecho',
            codigo='DER-TEST',
        )
        DirectorCarrera.objects.create(
            director=self.director,
            carrera=carrera_anterior,
            fecha_inicio=timezone.localdate(),
            activo=False,
        )

        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('dashboard:inicio'), follow=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, '<th>Carrera</th>', html=True)
        usuarios = {
            usuario.pk: usuario for usuario in respuesta.context['usuarios_listado']
        }
        # La carrera inactiva 'Derecho' NO debe aparecer; solo la activa.
        self.assertEqual(
            usuarios[self.director_user.pk].carreras,
            ['Ingeniería de Sistemas'],
        )
        self.assertEqual(
            usuarios[self.estudiante_user.pk].carreras,
            ['Ingeniería de Sistemas'],
        )
        self.assertEqual(usuarios[self.admin.pk].carreras, [])
        self.assertContains(respuesta, '<td>—</td>', html=True)

    def test_panel_director_muestra_tarjetas_tabla_estudiantes_y_accesos(self):
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:inicio'), follow=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Mis estudiantes')
        self.assertContains(respuesta, 'Propuestas en revisión')
        self.assertContains(respuesta, 'Subido en UP por verificar')
        self.assertContains(respuesta, 'Aprobación de propuestas')
        self.assertContains(respuesta, 'Registrar estudiantes')
        self.assertContains(respuesta, 'Buscar estudiante o código')
        self.assertNotContains(respuesta, 'Etapa actual')
        self.assertContains(respuesta, 'Último envío')
        self.assertContains(respuesta, 'C.C. 900000002')
        self.assertContains(respuesta, 'Notificaciones')
        self.assertContains(respuesta, 'Estudiante Test')

    def test_d6_cada_rol_ve_el_periodo_de_su_carrera(self):
        from datetime import date

        from apps.parametrizacion.models import EstadoPeriodo, PeriodoAcademico

        otra = Carrera.objects.create(facultad=self.carrera.facultad, nombre='Medicina', codigo='MED-D6')
        de_otra = PeriodoAcademico.objects.create(
            nombre='2026-2 Medicina', fecha_inicio=date(2026, 8, 1), fecha_fin=date(2026, 12, 15),
            fecha_cierre_propuesta=date(2026, 9, 1), fecha_cierre_informe=date(2026, 11, 30),
            estado=EstadoPeriodo.VIGENTE, aplica_todas=False,
        )
        de_otra.carreras.set([otra])
        suyo = PeriodoAcademico.objects.create(
            nombre='2026-2 Sistemas', fecha_inicio=date(2026, 8, 1), fecha_fin=date(2026, 12, 15),
            fecha_cierre_propuesta=date(2026, 9, 15), fecha_cierre_informe=date(2026, 11, 20),
            estado=EstadoPeriodo.VIGENTE, aplica_todas=False,
        )
        suyo.carreras.set([self.carrera])
        for usuario, ruta in ((self.estudiante_user, 'dashboard:estudiante'), (self.director_user, 'dashboard:director')):
            self.client.force_login(usuario)
            respuesta = self.client.get(reverse(ruta))
            self.assertEqual(respuesta.context['periodo_vigente'], suyo)
            self.assertContains(respuesta, 'Cierre propuestas: 15/09/2026')
            self.assertContains(respuesta, 'Cierre informes: 20/11/2026')
            self.assertNotContains(respuesta, '2026-2 Medicina')
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('dashboard:administrador'))
        self.assertContains(respuesta, '2026-2 Medicina')
        self.assertContains(respuesta, '2026-2 Sistemas')

    def test_d9_campos_vacios_muestran_lo_mismo_que_sin_filtros(self):
        # Los filtros se envían al panel de cada rol, no a dashboard:inicio, que redirige.
        url = reverse('dashboard:director')
        self.client.force_login(self.director_user)
        sin = self.client.get(url)
        vacios = self.client.get(url, {'q': '', 'estado': '', 'semaforo': ''})
        filas = lambda r: [str(f) for f in r.context['filas_estudiantes']]
        self.assertTrue(filas(sin))
        self.assertEqual(filas(vacios), filas(sin))
        nada = self.client.get(url, {'q': 'nadie-se-llama-asi'})
        self.assertContains(nada, 'No hay resultados que coincidan con la búsqueda. Borra los campos o pulsa Limpiar para ver todos.')
        url = reverse('dashboard:administrador')
        self.client.force_login(self.admin)
        sin = self.client.get(url)
        vacios = self.client.get(url, {'q': '', 'facultad': '', 'carrera': '', 'periodo': '', 'rol': ''})
        for clave in ('resumen_carreras', 'usuarios_listado'):
            self.assertTrue(list(sin.context[clave]), clave)
            self.assertEqual([str(x) for x in vacios.context[clave]], [str(x) for x in sin.context[clave]], clave)

    def test_panel_estudiante_muestra_tu_camino_y_sus_tarjetas(self):
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('dashboard:inicio'), follow=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Mi Trabajo Social')
        self.assertContains(respuesta, 'Tu camino')
        self.assertContains(respuesta, 'Propuesta de Trabajo Social')
        self.assertContains(respuesta, 'Informe final')
        self.assertContains(respuesta, 'Facultad de Ingenierías')
        self.assertContains(respuesta, 'dashboard/css/inicio.css')
        self.assertNotContains(respuesta, 'Avance general del proceso')
        self.assertContains(respuesta, 'Ingeniería de Sistemas')

    def test_tu_camino_muestra_etapas_del_proceso(self):
        hoy = timezone.localdate()
        periodo = PeriodoAcademico.objects.create(
            nombre='2026-TC',
            fecha_inicio=hoy - timedelta(days=10),
            fecha_fin=hoy + timedelta(days=60),
            fecha_cierre_propuesta=hoy + timedelta(days=20),
            fecha_cierre_informe=hoy + timedelta(days=40),
            estado=EstadoPeriodo.VIGENTE,
        )
        inscripcion = EstudianteCarrera.objects.get(
            estudiante=self.estudiante, carrera=self.carrera
        )
        proceso = ProcesoTrabajoSocial.objects.create(
            estudiante_carrera=inscripcion,
            fecha_inicio=timezone.now(),
            estado=EstadoAvance.EN_CURSO,
        )
        Propuesta.objects.create(
            proceso=proceso,
            periodo_academico=periodo,
            codigo='PROP-TC-01',
            titulo='Propuesta Tu Camino',
            estado=EstadoTramite.EN_REVISION,
        )
        # Desde el 7/12/2026 «Tu camino» son siempre los hitos del trámite.
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('dashboard:inicio'), follow=True)

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Propuesta enviada')
        self.assertContains(respuesta, 'Proceso: En curso')

    def test_estudiante_no_puede_abrir_panel_administrador(self):
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('dashboard:administrador'))
        self.assertEqual(respuesta.status_code, 403)


class DashboardIntegracionTests(TestCase):
    def setUp(self):
        self.rol_admin = Rol.objects.get(nombre='Administrador')
        self.rol_estudiante = Rol.objects.get(nombre='Estudiante')
        self.rol_director = Rol.objects.get(nombre='Director')

        self.facultad = Facultad.objects.create(nombre='Facultad de Salud')
        self.carrera = Carrera.objects.create(
            facultad=self.facultad,
            nombre='Enfermería',
            codigo='ENF-TEST',
        )
        hoy = timezone.localdate()
        self.periodo = PeriodoAcademico.objects.create(
            nombre='2026-2',
            fecha_inicio=hoy - timedelta(days=30),
            fecha_fin=hoy + timedelta(days=90),
            fecha_cierre_propuesta=hoy + timedelta(days=30),
            fecha_cierre_informe=hoy + timedelta(days=60),
            estado=EstadoPeriodo.VIGENTE,
        )

        self.admin = Usuario.objects.create_user(
            correo_institucional='admin.int@unipamplona.edu.co',
            password='ClaveSegura123!',
            rol=self.rol_admin,
            nombre='Admin Integracion',
            cedula='910000001',
            nombre_usuario='admin_int',
            requiere_cambio_contrasena=False,
        )
        self.director_user = Usuario.objects.create_user(
            correo_institucional='dir.int@unipamplona.edu.co',
            password='ClaveSegura123!',
            rol=self.rol_director,
            nombre='Director Integracion',
            cedula='910000002',
            nombre_usuario='dir_int',
            requiere_cambio_contrasena=False,
        )
        self.director = Director.objects.create(usuario=self.director_user)
        DirectorCarrera.objects.create(
            director=self.director,
            carrera=self.carrera,
            fecha_inicio=hoy,
            activo=True,
        )

        self.estudiante_user = Usuario.objects.create_user(
            correo_institucional='est.int@unipamplona.edu.co',
            password='ClaveSegura123!',
            rol=self.rol_estudiante,
            nombre='Estudiante Integracion',
            cedula='910000003',
            nombre_usuario='est_int',
            requiere_cambio_contrasena=False,
        )
        self.estudiante = Estudiante.objects.create(usuario=self.estudiante_user)
        self.inscripcion = EstudianteCarrera.objects.create(
            estudiante=self.estudiante,
            carrera=self.carrera,
            estado=EstadoInscripcion.ACTIVO,
        )

    def _crear_propuesta_en_revision(self, dias_atras, codigo='PROP-INT-001'):
        campo_estado = ProcesoTrabajoSocial._meta.get_field('estado')
        estado_inicial = (
            campo_estado.default
            if campo_estado.default is not models.NOT_PROVIDED
            else campo_estado.choices[0][0]
        )
        proceso = ProcesoTrabajoSocial.objects.create(
         estudiante_carrera=self.inscripcion,
         fecha_inicio=timezone.now() - timedelta(days=dias_atras),
         estado=estado_inicial,
        )
        return Propuesta.objects.create(
            proceso=proceso,
            periodo_academico=self.periodo,
            codigo=codigo,
            titulo='Propuesta de integración',
            estado=EstadoTramite.EN_REVISION,
            fecha_envio=timezone.now() - timedelta(days=dias_atras, hours=1),
        )

    def test_el_inicio_de_cada_rol_lleva_al_dashboard(self):
        casos = [
            (self.estudiante_user, 'usuarios:inicio_estudiante', 'Mi Trabajo Social'),
            (self.director_user, 'usuarios:inicio_director', 'Mis estudiantes'),
            (self.admin, 'usuarios:inicio_administrador', 'Administración'),
        ]
        for usuario, ruta_inicio, titulo_esperado in casos:
            with self.subTest(rol=usuario.rol.nombre):
                self.client.force_login(usuario)
                respuesta = self.client.get(reverse(ruta_inicio), follow=True)
                self.assertEqual(respuesta.status_code, 200)
                self.assertContains(respuesta, titulo_esperado)

    def test_ningun_acceso_queda_vacio_ni_roto(self):
        for usuario in (self.estudiante_user, self.director_user, self.admin):
            with self.subTest(rol=usuario.rol.nombre):
                self.client.force_login(usuario)
                respuesta = self.client.get(reverse('dashboard:inicio'), follow=True)
                self.assertEqual(respuesta.status_code, 200)
                html = respuesta.content.decode('utf-8')
                self.assertNotIn('href="#"', html)
                self.assertNotIn("href='#'", html)

                enlaces = re.findall(r'<a\b[^>]*\bhref=["\']([^"\']+)["\']', html)
                for enlace in enlaces:
                    if enlace.startswith('/'):
                        resp_enlace = self.client.get(enlace)
                        self.assertNotIn(
                            resp_enlace.status_code,
                            (403, 404, 500),
                            f'Enlace inválido para {usuario.rol.nombre}: {enlace} ({resp_enlace.status_code})',
                        )

    def test_el_director_tiene_acceso_a_verificar_informes(self):
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Verificar cargues de informes')
        self.assertContains(respuesta, reverse('cargue_up:verificacion_informe_lista'))

    def test_semaforo_igual_al_de_la_bandeja_con_valores_iniciales(self):
        Parametro.objects.filter(
            clave__in=['semaforo.verde_hasta_dias', 'semaforo.amarillo_hasta_dias']
        ).delete()
        self._crear_propuesta_en_revision(dias_atras=10, codigo='PROP-SEM-10')

        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, '10 d · Por vencer')

    def test_semaforo_usa_los_umbrales_de_parametrizacion(self):
        Parametro.objects.update_or_create(
            clave='semaforo.verde_hasta_dias',
            defaults={'valor': '2', 'usuario_actualizacion': self.admin},
        )
        Parametro.objects.update_or_create(
            clave='semaforo.amarillo_hasta_dias',
            defaults={'valor': '4', 'usuario_actualizacion': self.admin},
        )
        self._crear_propuesta_en_revision(dias_atras=3, codigo='PROP-SEM-03')

        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:director'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, '3 d · Por vencer')
        self.assertContains(respuesta, 'verde hasta 2 días')
        self.assertContains(respuesta, 'amarillo de 3 a 4')
        self.assertContains(respuesta, 'rojo desde 5')

    def test_la_auditoria_usa_el_vocabulario_estandar(self):
        self.client.force_login(self.admin)
        self.client.get(reverse('dashboard:administrador'))
        registro = Auditoria.objects.filter(
            usuario=self.admin, accion='CONSULTA_DASHBOARD'
        ).latest('id_auditoria')
        self.assertEqual(registro.resultado, RESULTADO_EXITO)

    def test_falla_al_cargar_muestra_msg_14_02_con_reintentar(self):
        self.client.force_login(self.estudiante_user)
        with patch(
            'apps.dashboard.views.dashboard.construir_contexto_estudiante',
            side_effect=RuntimeError('Detalle tecnico interno'),
        ):
            respuesta = self.client.get(reverse('dashboard:estudiante'))
        self.assertEqual(respuesta.status_code, 500)
        self.assertContains(respuesta, MSG_14_02, status_code=500)
        self.assertContains(respuesta, 'Reintentar', status_code=500)
        self.assertNotContains(respuesta, 'Detalle tecnico interno', status_code=500)

    def test_tiene_cerrar_sesion_y_mensaje_sin_pendientes(self):
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('dashboard:estudiante'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, f'action="{reverse("usuarios:logout")}"')
        self.assertContains(respuesta, 'Cerrar sesión')
        self.assertContains(respuesta, 'No tienes acciones pendientes.')

    def test_el_estudiante_puede_cambiar_de_carrera(self):
        segunda_carrera = Carrera.objects.create(
            facultad=self.facultad,
            nombre='Bacteriología',
            codigo='BAC-TEST',
        )
        segunda = EstudianteCarrera.objects.create(
            estudiante=self.estudiante,
            carrera=segunda_carrera,
            estado=EstadoInscripcion.ACTIVO,
        )

        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('dashboard:estudiante'))
        self.assertRedirects(
            respuesta,
            reverse('usuarios:seleccionar_carrera'),
            fetch_redirect_response=False,
        )
        respuesta = self.client.post(
            reverse('usuarios:seleccionar_carrera'),
            {'inscripcion': segunda.pk},
        )
        self.assertRedirects(respuesta, reverse('dashboard:inicio'), fetch_redirect_response=False)
        respuesta = self.client.get(reverse('dashboard:estudiante'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.context['inscripcion_actual'].carrera,
            segunda_carrera,
        )
        # Pedido del PO (5/12/2026): el botón está arriba, en la barra.
        self.assertContains(respuesta, 'Cambiar carrera')
        self.assertContains(respuesta, 'id="sistraCambiarCarrera"')

    def test_estudiante_con_una_carrera_entra_directo_y_no_ve_cambio(self):
        self.client.force_login(self.estudiante_user)
        respuesta = self.client.get(reverse('dashboard:estudiante'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['inscripcion_actual'].pk, self.inscripcion.pk)
        self.assertNotContains(respuesta, 'Cambiar carrera')

    def test_carrera_elegida_inactivada_obliga_a_elegir_de_nuevo(self):
        segunda_carrera = Carrera.objects.create(
            facultad=self.facultad,
            nombre='Bacteriología',
            codigo='BAC-INACTIVA',
        )
        segunda = EstudianteCarrera.objects.create(
            estudiante=self.estudiante,
            carrera=segunda_carrera,
            estado=EstadoInscripcion.ACTIVO,
        )
        self.client.force_login(self.estudiante_user)
        self.client.post(
            reverse('usuarios:seleccionar_carrera'),
            {'inscripcion': segunda.pk},
        )
        segunda.estado = EstadoInscripcion.INACTIVO
        segunda.save(update_fields=['estado'])
        respuesta = self.client.get(reverse('dashboard:estudiante'))
        self.assertRedirects(
            respuesta,
            reverse('usuarios:seleccionar_carrera'),
            fetch_redirect_response=False,
        )

    def test_las_pantallas_del_estudiante_usan_la_carrera_elegida(self):
        """La selección de sesión aísla propuesta, Cargue UP y notificaciones."""
        segunda_carrera = Carrera.objects.create(
            facultad=self.facultad,
            nombre='Bacteriología',
            codigo='BAC-B7',
        )
        segunda = EstudianteCarrera.objects.create(
            estudiante=self.estudiante,
            carrera=segunda_carrera,
            estado=EstadoInscripcion.ACTIVO,
        )
        proceso_segunda = ProcesoTrabajoSocial.objects.create(
            estudiante_carrera=segunda,
            fecha_inicio=timezone.now(),
            estado=ProcesoTrabajoSocial._meta.get_field('estado').choices[0][0],
        )
        Propuesta.objects.create(
            proceso=proceso_segunda,
            periodo_academico=self.periodo,
            codigo='PROP-SEGUNDA',
            titulo='Propuesta de la segunda carrera',
            estado=EstadoTramite.APROBADO,
        )
        primera = self._crear_propuesta_en_revision(2, codigo='PROP-PRIMERA')

        self.client.force_login(self.estudiante_user)
        self.client.post(
            reverse('usuarios:seleccionar_carrera'),
            {'inscripcion': segunda.pk},
        )

        for ruta in ('propuestas:montaje', 'cargue_up:cargue_propuesta'):
            with self.subTest(pantalla=ruta):
                respuesta = self.client.get(reverse(ruta))
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(
                    respuesta.context['propuesta'].codigo,
                    'PROP-SEGUNDA',
                )

        notificacion = Notificacion.objects.create(
            usuario=self.estudiante_user,
            propuesta=primera,
            mensaje='Tu propuesta tiene observaciones.',
        )
        self.client.post(
            reverse('dashboard:abrir_notificacion', args=[notificacion.pk])
        )
        respuesta = self.client.get(reverse('dashboard:estudiante'))
        self.assertEqual(
            respuesta.context['inscripcion_actual'].pk,
            self.inscripcion.pk,
        )

    def test_tabla_director_muestra_fecha_del_ultimo_envio_del_informe(self):
        propuesta = self._crear_propuesta_en_revision(dias_atras=10)
        fecha_envio_informe = timezone.now() - timedelta(days=2)
        Informe.objects.create(
            propuesta=propuesta,
            periodo_academico=self.periodo,
            codigo='INF-ULTIMO-ENVIO',
            estado=EstadoTramite.EN_REVISION,
            fecha_envio=fecha_envio_informe,
        )
        self.client.force_login(self.director_user)

        respuesta = self.client.get(reverse('dashboard:director'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            timezone.localtime(fecha_envio_informe).strftime('%d/%m/%Y %H:%M'),
        )
        fila = next(
            fila
            for fila in respuesta.context['filas_estudiantes']
            if fila['estudiante'].pk == self.estudiante_user.pk
        )
        self.assertEqual(fila['ultimo_envio'], fecha_envio_informe)

    def test_tabla_director_muestra_guion_si_no_hay_envios(self):
        self.client.force_login(self.director_user)

        respuesta = self.client.get(reverse('dashboard:director'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, '—')
        fila = next(
            fila
            for fila in respuesta.context['filas_estudiantes']
            if fila['estudiante'].pk == self.estudiante_user.pk
        )
        self.assertIn('ultimo_envio', fila)
        self.assertIsNone(fila['ultimo_envio'])


class AvisosDashboardTests(DashboardVistasTests):
    def _crear_propuesta(self):
        hoy = timezone.localdate()
        periodo = PeriodoAcademico.objects.create(
            nombre='2026-2',
            fecha_inicio=hoy - timedelta(days=30),
            fecha_fin=hoy + timedelta(days=90),
            fecha_cierre_propuesta=hoy + timedelta(days=30),
            fecha_cierre_informe=hoy + timedelta(days=60),
            estado=EstadoPeriodo.VIGENTE,
        )
        proceso = ProcesoTrabajoSocial.objects.create(
            estudiante_carrera=EstudianteCarrera.objects.get(
                estudiante=self.estudiante,
                carrera=self.carrera,
            ),
            fecha_inicio=timezone.now(),
            estado=EstadoAvance.PENDIENTE,
        )
        return Propuesta.objects.create(
            proceso=proceso,
            periodo_academico=periodo,
            codigo='PROP-AVISO-001',
            titulo='Propuesta de prueba',
            estado=EstadoTramite.EN_REVISION,
        )

    def test_el_modal_muestra_el_boton_abrir(self):
        aviso = Notificacion.objects.create(
            usuario=self.director_user,
            tipo='Nueva propuesta',
            mensaje='Tienes una propuesta por revisar.',
        )
        self.client.force_login(self.director_user)

        respuesta = self.client.get(reverse('dashboard:inicio'), follow=True)

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            f'action="{reverse("dashboard:abrir_notificacion", args=[aviso.pk])}"',
        )
        self.assertContains(respuesta, '>Abrir</button>')

    # --- Pedido del PO (5/12/2026): la campana borra avisos ---

    def test_borrar_una_notificacion_solo_borra_la_propia(self):
        mia = Notificacion.objects.create(usuario=self.director_user, tipo='Nueva propuesta', mensaje='Mía.')
        ajena = Notificacion.objects.create(usuario=self.estudiante_user, tipo='Aviso', mensaje='Ajena.')
        self.client.force_login(self.director_user)
        self.client.post(reverse('dashboard:borrar_notificacion', args=[mia.pk]))
        self.client.post(reverse('dashboard:borrar_notificacion', args=[ajena.pk]))
        self.assertFalse(Notificacion.objects.filter(pk=mia.pk).exists())
        self.assertTrue(Notificacion.objects.filter(pk=ajena.pk).exists())

    def test_borrar_todas_deja_las_de_otros(self):
        Notificacion.objects.create(usuario=self.director_user, tipo='Aviso', mensaje='Uno.')
        Notificacion.objects.create(usuario=self.director_user, tipo='Aviso', mensaje='Dos.')
        Notificacion.objects.create(usuario=self.estudiante_user, tipo='Aviso', mensaje='Otro.')
        self.client.force_login(self.director_user)
        self.client.post(reverse('dashboard:borrar_notificaciones'))
        self.assertFalse(Notificacion.objects.filter(usuario=self.director_user).exists())
        self.assertEqual(Notificacion.objects.filter(usuario=self.estudiante_user).count(), 1)

    def test_borrar_no_acepta_get(self):
        aviso = Notificacion.objects.create(usuario=self.director_user, tipo='Aviso', mensaje='Uno.')
        self.client.force_login(self.director_user)
        respuesta = self.client.get(reverse('dashboard:borrar_notificacion', args=[aviso.pk]))
        self.assertEqual(respuesta.status_code, 405)
        self.assertTrue(Notificacion.objects.filter(pk=aviso.pk).exists())

    def test_borrar_no_vuelve_a_otro_sitio(self):
        aviso = Notificacion.objects.create(usuario=self.director_user, tipo='Aviso', mensaje='Uno.')
        self.client.force_login(self.director_user)
        respuesta = self.client.post(
            reverse('dashboard:borrar_notificacion', args=[aviso.pk]),
            HTTP_REFERER='https://otro-sitio.example/robar',
        )
        self.assertNotIn('otro-sitio', respuesta['Location'])

    # --- Pedido del PO (8/12/2026): la campana se actualiza sola sin recargar ---

    def test_la_campana_trae_el_numero_y_la_lista_del_usuario(self):
        Notificacion.objects.create(usuario=self.estudiante_user, tipo='Propuesta aprobada', mensaje='Tu propuesta fue aprobada.')
        Notificacion.objects.create(usuario=self.director_user, tipo='Aviso', mensaje='Aviso de otro usuario.')
        self.client.force_login(self.estudiante_user)

        respuesta = self.client.get(reverse('dashboard:campana'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/json')
        datos = respuesta.json()
        self.assertEqual(datos['total'], 1)
        self.assertIn('Tu propuesta fue aprobada.', datos['html'])
        self.assertIn('>Abrir</button>', datos['html'])
        self.assertIn('csrfmiddlewaretoken', datos['html'])
        self.assertNotIn('Aviso de otro usuario.', datos['html'])
        self.assertIn('no-cache', respuesta['Cache-Control'])

    def test_la_campana_sin_avisos(self):
        self.client.force_login(self.estudiante_user)
        datos = self.client.get(reverse('dashboard:campana')).json()
        self.assertEqual(datos['total'], 0)
        self.assertIn('No tienes acciones pendientes.', datos['html'])

    def test_la_campana_sin_sesion_responde_401(self):
        respuesta = self.client.get(reverse('dashboard:campana'))
        self.assertEqual(respuesta.status_code, 401)

    def test_la_campana_no_acepta_post(self):
        self.client.force_login(self.estudiante_user)
        self.assertEqual(self.client.post(reverse('dashboard:campana')).status_code, 405)

    def test_preguntar_por_la_campana_no_renueva_la_sesion(self):
        from datetime import timedelta

        from django.contrib.sessions.models import Session

        self.client.force_login(self.estudiante_user)
        clave = self.client.session.session_key
        vence = timezone.now() + timedelta(minutes=3)
        Session.objects.filter(session_key=clave).update(expire_date=vence)

        respuesta = self.client.get(reverse('dashboard:campana'))
        self.assertNotIn('sessionid', respuesta.cookies)
        self.assertEqual(Session.objects.get(session_key=clave).expire_date, vence)

        # Una página normal sí cuenta como actividad.
        self.client.get(reverse('dashboard:inicio'), follow=True)
        self.assertGreater(Session.objects.get(session_key=clave).expire_date, vence)

    def test_la_pagina_trae_lo_que_necesita_la_campana_para_actualizarse(self):
        self.client.force_login(self.estudiante_user)
        pagina = self.client.get(reverse('dashboard:inicio'), follow=True)
        self.assertContains(pagina, f'data-campana-url="{reverse("dashboard:campana")}"')
        self.assertContains(pagina, 'data-campana-numero hidden>0</span>')
        self.assertContains(pagina, 'data-campana-cuerpo')

    def test_las_notificaciones_se_abren_desde_la_barra_en_otras_pantallas(self):
        aviso = Notificacion.objects.create(
            usuario=self.director_user,
            tipo='Nueva propuesta',
            mensaje='Tienes una propuesta por revisar.',
        )
        self.client.force_login(self.director_user)

        inicio = self.client.get(reverse('dashboard:inicio'), follow=True)
        # Un solo botón de notificaciones: la campana de la barra superior.
        self.assertContains(inicio, 'id="sistraNotificacionesBtn"', count=1)
        self.assertNotContains(inicio, 'sistra14-notificaciones')

        otra = self.client.get(reverse('propuestas:aprobacion'))
        self.assertEqual(otra.status_code, 200)
        self.assertContains(otra, 'id="sistraNotificacionesPanel"')
        self.assertContains(otra, aviso.mensaje)
        self.assertContains(
            otra,
            f'action="{reverse("dashboard:abrir_notificacion", args=[aviso.pk])}"',
        )

    def test_abrir_un_aviso_de_propuesta_lo_marca_leido_y_lleva_a_la_bandeja(self):
        propuesta = self._crear_propuesta()
        aviso = Notificacion.objects.create(
            usuario=self.director_user,
            propuesta=propuesta,
            tipo='Nueva propuesta',
            mensaje='Tienes una propuesta por revisar.',
        )
        self.client.force_login(self.director_user)

        respuesta = self.client.post(
            reverse('dashboard:abrir_notificacion', args=[aviso.pk])
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(
            respuesta['Location'],
            f'{reverse("propuestas:aprobacion")}?buscar={propuesta.codigo}',
        )
        aviso.refresh_from_db()
        self.assertIsNotNone(aviso.fecha_lectura)

        dashboard = self.client.get(reverse('dashboard:inicio'), follow=True)
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotContains(dashboard, aviso.mensaje)

    def test_el_aviso_de_propuesta_aprobada_lleva_al_estudiante_al_cargue_up(self):
        propuesta = self._crear_propuesta()
        propuesta.estado = EstadoTramite.APROBADO
        propuesta.save(update_fields=['estado'])
        aviso = Notificacion.objects.create(
            usuario=self.estudiante_user,
            propuesta=propuesta,
            tipo='Cambio de estado',
            mensaje='Tu propuesta fue aprobada.',
        )
        self.client.force_login(self.estudiante_user)

        respuesta = self.client.post(
            reverse('dashboard:abrir_notificacion', args=[aviso.pk])
        )

        self.assertRedirects(
            respuesta, reverse('cargue_up:cargue_propuesta'), fetch_redirect_response=False
        )
        aviso.refresh_from_db()
        self.assertIsNotNone(aviso.fecha_lectura)

    def _crear_informe(self, estado):
        propuesta = self._crear_propuesta()
        propuesta.estado = EstadoTramite.APROBADO_EN_UP
        propuesta.save(update_fields=['estado'])
        return Informe.objects.create(
            propuesta=propuesta,
            periodo_academico=propuesta.periodo_academico,
            codigo='INF-AVISO-1',
            estado=estado,
        )

    def test_el_aviso_de_informe_aprobado_lleva_al_estudiante_al_cargue_del_informe(self):
        informe = self._crear_informe(EstadoTramite.APROBADO)
        aviso = Notificacion.objects.create(
            usuario=self.estudiante_user,
            informe=informe,
            tipo='Cambio de estado',
            mensaje='Tu informe fue aprobado.',
        )
        self.client.force_login(self.estudiante_user)

        respuesta = self.client.post(
            reverse('dashboard:abrir_notificacion', args=[aviso.pk])
        )

        self.assertRedirects(
            respuesta, reverse('cargue_up:aviso_informe'), fetch_redirect_response=False
        )
        aviso.refresh_from_db()
        self.assertIsNotNone(aviso.fecha_lectura)

    def test_el_aviso_de_informe_en_revision_sigue_llevando_al_inicio(self):
        informe = self._crear_informe(EstadoTramite.EN_REVISION)
        aviso = Notificacion.objects.create(
            usuario=self.estudiante_user,
            informe=informe,
            tipo='Cambio de estado',
            mensaje='Tu informe está en revisión.',
        )
        self.client.force_login(self.estudiante_user)

        respuesta = self.client.post(
            reverse('dashboard:abrir_notificacion', args=[aviso.pk])
        )

        self.assertRedirects(
            respuesta, reverse('dashboard:inicio'), fetch_redirect_response=False
        )

    def test_el_aviso_de_propuesta_en_revision_sigue_llevando_al_inicio(self):
        propuesta = self._crear_propuesta()
        aviso = Notificacion.objects.create(
            usuario=self.estudiante_user,
            propuesta=propuesta,
            tipo='Cambio de estado',
            mensaje='Tu propuesta está en revisión.',
        )
        self.client.force_login(self.estudiante_user)

        respuesta = self.client.post(
            reverse('dashboard:abrir_notificacion', args=[aviso.pk])
        )

        self.assertRedirects(respuesta, reverse('dashboard:inicio'), fetch_redirect_response=False)

    def test_un_aviso_sin_registro_lleva_al_dashboard(self):
        aviso = Notificacion.objects.create(
            usuario=self.estudiante_user,
            tipo='Aviso general',
            mensaje='Tienes una acción pendiente.',
        )
        self.client.force_login(self.estudiante_user)

        respuesta = self.client.post(
            reverse('dashboard:abrir_notificacion', args=[aviso.pk])
        )

        self.assertRedirects(respuesta, reverse('dashboard:inicio'), fetch_redirect_response=False)

    def test_no_se_puede_abrir_el_aviso_de_otro(self):
        aviso = Notificacion.objects.create(
            usuario=self.director_user,
            tipo='Nueva propuesta',
            mensaje='Aviso privado del Director.',
        )
        self.client.force_login(self.estudiante_user)

        respuesta = self.client.post(
            reverse('dashboard:abrir_notificacion', args=[aviso.pk])
        )

        self.assertEqual(respuesta.status_code, 404)
        aviso.refresh_from_db()
        self.assertIsNone(aviso.fecha_lectura)

    def test_abrir_solo_acepta_post(self):
        self.client.force_login(self.director_user)

        respuesta = self.client.get(
            reverse('dashboard:abrir_notificacion', args=[1])
        )

        self.assertEqual(respuesta.status_code, 405)
