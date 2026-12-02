"""H-09 (decisión del PO, 2/12/2026): una carrera puede tener varios Directores.

Cada Director tiene una sola carrera y ve solo a los estudiantes de esa carrera.
"""

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.personas.models import Director, DirectorCarrera
from apps.propuestas.tests.test_aprobacion import BaseAprobacionTestCase
from apps.usuarios.models import Usuario


class VariosDirectoresTests(BaseAprobacionTestCase):
    def setUp(self):
        super().setUp()
        self.user_director_2 = Usuario.objects.create_user(
            correo_institucional='segundo.director@unipamplona.edu.co', password='Password123!',
            nombre='Segunda Directora', cedula='1098000002', nombre_usuario='segundo.director',
            rol=self.rol_director, requiere_cambio_contrasena=False,
        )
        self.director_2 = Director.objects.create(usuario=self.user_director_2)
        DirectorCarrera.objects.create(director=self.director_2, carrera=self.carrera,
                                       fecha_inicio=timezone.localdate(), activo=True)
        self.propia = self.crear_propuesta(self.estudiante_1, 'PROP-H09')
        self.ajena = self.crear_propuesta(self.estudiante_ajeno, 'PROP-H09-AJENA')

    def test_los_dos_directores_ven_a_los_estudiantes_de_su_carrera(self):
        for usuario in (self.user_director, self.user_director_2):
            self.client.force_login(usuario)
            html = self.client.get(reverse('propuestas:aprobacion')).content.decode()
            self.assertIn('PROP-H09', html)
            self.assertNotIn('PROP-H09-AJENA', html)

    def test_ninguno_ve_el_detalle_de_otra_carrera(self):
        self.client.force_login(self.user_director_2)
        url = reverse('propuestas:detalle_propuesta', args=[self.ajena.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_a_los_dos_se_les_avisa(self):
        self.assertEqual(
            [u.pk for u in DirectorCarrera.usuarios_activos_de(self.carrera)],
            [self.user_director.pk, self.user_director_2.pk],
        )

    def test_un_director_no_puede_tener_dos_carreras_activas(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            DirectorCarrera.objects.create(director=self.director_2, carrera=self.otra_carrera,
                                           fecha_inicio=timezone.localdate(), activo=True)


class InactivarCarreraTests(BaseAprobacionTestCase):
    """H-10: no se inactiva una carrera con trámites en curso."""

    def datos(self):
        return {'nombre': self.carrera.nombre, 'codigo': self.carrera.codigo,
                'facultad': self.facultad.pk, 'estado': 'Inactivo'}

    def test_con_una_propuesta_en_revision_no_se_inactiva(self):
        from apps.parametrizacion.forms.facultades_carreras import CarreraForm
        self.crear_propuesta(self.estudiante_1, 'PROP-H10')
        form = CarreraForm(data=self.datos(), instance=self.carrera)
        self.assertFalse(form.is_valid())
        self.assertIn('No se puede inactivar', form.errors['estado'][0])

    def test_sin_tramites_en_curso_si_se_inactiva(self):
        from apps.parametrizacion.forms.facultades_carreras import CarreraForm
        from apps.propuestas.models import EstadoTramite
        self.crear_propuesta(self.estudiante_1, 'PROP-H10-FIN', estado=EstadoTramite.RECHAZADO)
        self.assertTrue(CarreraForm(data=self.datos(), instance=self.carrera).is_valid())
