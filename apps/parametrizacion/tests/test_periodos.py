from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.parametrizacion.models import Carrera, EstadoPeriodo, Facultad, PeriodoAcademico
from apps.parametrizacion.servicios import periodo_vigente_de
from apps.personas.models import Estudiante, EstudianteCarrera
from apps.procesos.models import EstadoAvance, ProcesoTrabajoSocial
from apps.propuestas.models import EstadoTramite, Propuesta
from apps.seguimiento.models import Auditoria
from apps.usuarios.models import Rol, Usuario


class PeriodosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_superuser(
            'admin@unipamplona.edu.co', 'Clave-Segura-123',
            nombre='Admin', cedula='900000001', nombre_usuario='admin',
        )
        rol_dir, _ = Rol.objects.get_or_create(nombre='Director')
        cls.director = Usuario.objects.create_user(
            correo_institucional='diana@unipamplona.edu.co',
            password='Director-Test-1',
            nombre='Diana Rojas',
            cedula='900000002',
            nombre_usuario='diana.rojas',
            rol=rol_dir,
            requiere_cambio_contrasena=False,
        )
        facultad = Facultad.objects.create(nombre='Facultad de Salud')
        cls.medicina = Carrera.objects.create(facultad=facultad, nombre='Medicina', codigo='MED-01')
        cls.sistemas = Carrera.objects.create(facultad=facultad, nombre='Ingeniería de Sistemas', codigo='SIS-01')
        cls.lista = reverse('parametrizacion:periodos')
        cls.nuevo = reverse('parametrizacion:periodo_nuevo')

    def setUp(self):
        self.client.force_login(self.admin)

    def datos(self, **cambios):
        datos = {
            'nombre': '2026-2', 'fecha_inicio': '2026-08-01', 'fecha_fin': '2026-12-15',
            'fecha_cierre_propuesta': '2026-08-31', 'fecha_cierre_informe': '2026-11-30',
            'estado': 'Cerrado', 'alcance': 'todas',
        }
        datos.update(cambios)
        return datos

    def crear(self, carreras=(), **cambios):
        campos = {
            'nombre': '2026-1', 'fecha_inicio': '2026-02-01', 'fecha_fin': '2026-06-15',
            'fecha_cierre_propuesta': '2026-02-28', 'fecha_cierre_informe': '2026-05-30',
            'estado': EstadoPeriodo.CERRADO,
        }
        campos.update(cambios)
        periodo = PeriodoAcademico.objects.create(**campos)
        periodo.carreras.set(carreras)
        return periodo

    def test_el_director_no_entra(self):
        self.client.force_login(self.director)
        self.assertEqual(self.client.get(self.lista).status_code, 403)
        self.assertEqual(self.client.get(self.nuevo).status_code, 403)

    def test_lista_vacia(self):
        self.assertContains(self.client.get(self.lista), 'Todavía no hay periodos')

    def test_lista_muestra_los_periodos(self):
        self.crear()
        respuesta = self.client.get(self.lista)
        self.assertContains(respuesta, '2026-1')
        self.assertContains(respuesta, '01/02/2026')

    def test_crea_periodo_y_audita(self):
        respuesta = self.client.post(self.nuevo, self.datos())
        self.assertRedirects(respuesta, self.lista)
        self.assertTrue(PeriodoAcademico.objects.filter(nombre='2026-2').exists())
        self.assertTrue(Auditoria.objects.filter(
            accion='Crear periodo académico', usuario=self.admin).exists())

    def test_nombre_con_formato_invalido(self):
        respuesta = self.client.post(self.nuevo, self.datos(nombre='2026'))
        self.assertContains(respuesta, 'aaaa-n')
        self.assertFalse(PeriodoAcademico.objects.exists())

    def test_nombre_repetido(self):
        self.crear()
        respuesta = self.client.post(self.nuevo, self.datos(nombre='2026-1'))
        self.assertContains(respuesta, 'Ya existe un periodo con ese nombre.')

    def test_fin_anterior_al_inicio(self):
        respuesta = self.client.post(self.nuevo, self.datos(fecha_fin='2026-07-01'))
        self.assertContains(respuesta, 'El fin del periodo no puede ser anterior al inicio.')

    def test_cierre_de_propuesta_fuera_del_periodo(self):
        respuesta = self.client.post(self.nuevo, self.datos(fecha_cierre_propuesta='2027-01-10'))
        self.assertContains(respuesta, 'Los cierres deben quedar entre el inicio y el fin del periodo.')

    def test_cierre_de_informe_despues_del_fin(self):
        respuesta = self.client.post(self.nuevo, self.datos(fecha_cierre_informe='2026-12-20'))
        self.assertContains(respuesta, 'Los cierres deben quedar entre el inicio y el fin del periodo.')
        self.assertFalse(PeriodoAcademico.objects.exists())

    def test_cierre_de_informe_no_posterior(self):
        respuesta = self.client.post(self.nuevo, self.datos(fecha_cierre_informe='2026-08-31'))
        self.assertContains(respuesta, 'El cierre del informe debe ser posterior')

    def test_d6_dos_vigentes_de_carreras_distintas_se_guardan(self):
        self.crear(nombre='2026-2 Sistemas', estado=EstadoPeriodo.VIGENTE, aplica_todas=False,
                   carreras=[self.sistemas])
        respuesta = self.client.post(self.nuevo, self.datos(
            nombre='2026-2 Medicina', estado='Vigente', alcance='algunas', carreras=[self.medicina.pk]))
        self.assertRedirects(respuesta, self.lista)
        nuevo = PeriodoAcademico.objects.get(nombre='2026-2 Medicina')
        self.assertEqual(list(nuevo.carreras.all()), [self.medicina])
        self.assertFalse(nuevo.aplica_todas)
        self.assertEqual(periodo_vigente_de(self.medicina), nuevo)
        self.assertEqual(periodo_vigente_de(self.sistemas).nombre, '2026-2 Sistemas')

    def test_d6_dos_vigentes_con_una_carrera_en_comun_no_se_guardan(self):
        self.crear(nombre='2026-2 Medicina', estado=EstadoPeriodo.VIGENTE, aplica_todas=False,
                   carreras=[self.medicina])
        respuesta = self.client.post(self.nuevo, self.datos(
            nombre='2027-1 Salud', estado='Vigente', alcance='algunas',
            carreras=[self.medicina.pk, self.sistemas.pk]))
        self.assertContains(
            respuesta,
            'Estas carreras ya tienen un periodo vigente: Medicina (2026-2 Medicina). '
            'Cierra ese periodo o quítalas de este.',
        )
        self.assertFalse(PeriodoAcademico.objects.filter(nombre='2027-1 Salud').exists())
        self.assertEqual(PeriodoAcademico.objects.get(nombre='2026-2 Medicina').estado, 'Vigente')

    def test_d6_uno_para_todas_choca_con_cualquier_otro_vigente(self):
        self.crear(nombre='2026-2 Medicina', estado=EstadoPeriodo.VIGENTE, aplica_todas=False,
                   carreras=[self.medicina])
        respuesta = self.client.post(self.nuevo, self.datos(estado='Vigente', alcance='todas'))
        self.assertContains(respuesta, 'Medicina (2026-2 Medicina)')
        self.assertFalse(PeriodoAcademico.objects.filter(nombre='2026-2').exists())

    def test_d6_cerrado_no_choca(self):
        self.crear(nombre='2026-2 Medicina', estado=EstadoPeriodo.VIGENTE, aplica_todas=False,
                   carreras=[self.medicina])
        respuesta = self.client.post(self.nuevo, self.datos(alcance='algunas', carreras=[self.medicina.pk]))
        self.assertRedirects(respuesta, self.lista)

    def test_d6_solo_las_que_marque_exige_una(self):
        respuesta = self.client.post(self.nuevo, self.datos(alcance='algunas'))
        self.assertContains(respuesta, 'Marca por lo menos una carrera.')
        self.assertFalse(PeriodoAcademico.objects.exists())

    def test_d6_la_lista_dice_las_carreras_y_las_que_no_tienen_periodo(self):
        self.crear(nombre='2026-2 Medicina', estado=EstadoPeriodo.VIGENTE, aplica_todas=False,
                   carreras=[self.medicina])
        self.crear(nombre='2026-1')
        respuesta = self.client.get(self.lista)
        self.assertContains(respuesta, '<td>Medicina</td>', html=True)
        self.assertContains(respuesta, '<td>Todas</td>', html=True)
        self.assertContains(respuesta, 'Una carrera sin periodo vigente no puede recibir propuestas. Hoy:')
        self.assertContains(respuesta, 'Ingeniería de Sistemas.')

    def test_d6_los_periodos_que_ya_existian_aplican_a_todas(self):
        periodo = self.crear(estado=EstadoPeriodo.VIGENTE)
        self.assertTrue(periodo.aplica_todas)
        self.assertEqual(periodo_vigente_de(self.medicina), periodo)
        self.assertEqual(periodo_vigente_de(self.sistemas), periodo)

    def test_editar_cambia_las_fechas(self):
        periodo = self.crear()
        url = reverse('parametrizacion:periodo_editar', args=[periodo.pk])
        respuesta = self.client.post(url, self.datos(
            nombre='2026-1', fecha_inicio='2026-02-01', fecha_fin='2026-06-30',
            fecha_cierre_propuesta='2026-03-05', fecha_cierre_informe='2026-06-10',
        ))
        self.assertRedirects(respuesta, self.lista)
        periodo.refresh_from_db()
        self.assertEqual(str(periodo.fecha_cierre_informe), '2026-06-10')

    def test_editar_el_vigente_no_choca_consigo_mismo(self):
        periodo = self.crear(estado=EstadoPeriodo.VIGENTE)
        url = reverse('parametrizacion:periodo_editar', args=[periodo.pk])
        respuesta = self.client.post(url, self.datos(
            nombre='2026-1', estado='Vigente', fecha_inicio='2026-02-01', fecha_fin='2026-06-15',
            fecha_cierre_propuesta='2026-02-28', fecha_cierre_informe='2026-05-30',
        ))
        self.assertRedirects(respuesta, self.lista)

    # --- Quitar un periodo: solo si no se ha usado (regla «No eliminar periodos utilizados») ---

    def _usar_periodo(self, periodo):
        """Le cuelga una propuesta al periodo, como si ya se hubiera usado."""
        rol_est, _ = Rol.objects.get_or_create(nombre='Estudiante')
        usuario = Usuario.objects.create_user(
            correo_institucional='ana@unipamplona.edu.co', password='Estudiante-Test-1',
            nombre='Ana Pérez', cedula='900000003', nombre_usuario='ana.perez',
            rol=rol_est, requiere_cambio_contrasena=False,
        )
        inscripcion = EstudianteCarrera.objects.create(
            estudiante=Estudiante.objects.create(usuario=usuario),
            carrera=self.medicina, estado='Activo',
        )
        proceso = ProcesoTrabajoSocial.objects.create(
            estudiante_carrera=inscripcion, fecha_inicio=timezone.now(),
            estado=EstadoAvance.PENDIENTE,
        )
        Propuesta.objects.create(
            proceso=proceso, periodo_academico=periodo, codigo='PROP-PER-1',
            titulo='Propuesta del periodo', estado=EstadoTramite.EN_REVISION,
        )

    def test_quita_un_periodo_sin_uso_y_audita(self):
        periodo = self.crear()
        url = reverse('parametrizacion:periodo_eliminar', args=[periodo.pk])
        respuesta = self.client.post(url, follow=True)
        self.assertRedirects(respuesta, self.lista)
        self.assertFalse(PeriodoAcademico.objects.filter(pk=periodo.pk).exists())
        self.assertContains(respuesta, 'Periodo 2026-1 eliminado.')
        self.assertTrue(Auditoria.objects.filter(
            accion='Eliminar periodo académico', resultado='Éxito', id_registro_afectado=periodo.pk,
        ).exists())

    def test_quitar_un_periodo_vigente_sin_uso_lo_deja_sin_carreras(self):
        periodo = self.crear(estado=EstadoPeriodo.VIGENTE, aplica_todas=False, carreras=[self.medicina])
        self.client.post(reverse('parametrizacion:periodo_eliminar', args=[periodo.pk]))
        self.assertFalse(PeriodoAcademico.objects.filter(pk=periodo.pk).exists())
        self.assertIsNone(periodo_vigente_de(self.medicina))

    def test_no_se_quita_un_periodo_con_propuestas(self):
        periodo = self.crear()
        self._usar_periodo(periodo)
        url = reverse('parametrizacion:periodo_eliminar', args=[periodo.pk])
        respuesta = self.client.post(url, follow=True)
        self.assertTrue(PeriodoAcademico.objects.filter(pk=periodo.pk).exists())
        self.assertContains(respuesta, 'ya tiene propuestas o informes')
        self.assertTrue(Auditoria.objects.filter(
            accion='Eliminar periodo académico', resultado='Fallo').exists())

    def test_la_lista_ofrece_quitar_solo_los_periodos_sin_uso(self):
        sin_uso = self.crear(nombre='2026-1')
        usado = self.crear(nombre='2025-2', fecha_inicio='2025-08-01', fecha_fin='2025-12-15',
                           fecha_cierre_propuesta='2025-08-31', fecha_cierre_informe='2025-11-30')
        self._usar_periodo(usado)
        respuesta = self.client.get(self.lista)
        self.assertContains(
            respuesta, f'action="{reverse("parametrizacion:periodo_eliminar", args=[sin_uso.pk])}"')
        self.assertNotContains(
            respuesta, f'action="{reverse("parametrizacion:periodo_eliminar", args=[usado.pk])}"')
        self.assertContains(respuesta, 'En uso')

    def test_quitar_solo_acepta_post(self):
        periodo = self.crear()
        respuesta = self.client.get(reverse('parametrizacion:periodo_eliminar', args=[periodo.pk]))
        self.assertEqual(respuesta.status_code, 405)
        self.assertTrue(PeriodoAcademico.objects.filter(pk=periodo.pk).exists())