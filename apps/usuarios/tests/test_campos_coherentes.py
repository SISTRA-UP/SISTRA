"""Campos coherentes (pedido del cliente, 2/12/2026) y H-11: pruebas."""

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from apps.parametrizacion.forms.estados import TipoRechazoForm
from apps.parametrizacion.forms.facultades_carreras import CarreraForm, FacultadForm
from apps.personas.forms.registro_estudiantes import FilaInvalida, RegistroEstudianteForm, _validar
from apps.usuarios.forms.roles import RolForm, UsuarioForm
from apps.usuarios.validadores import MSG_NOMBRE_PERSONA, validar_nombre_persona


class NombrePersonaTests(SimpleTestCase):
    def test_acepta_tildes_enie_apostrofo_y_guion(self):
        self.assertEqual(validar_nombre_persona("  María José  O'Neill-Peña "), "María José O'Neill-Peña")

    def test_rechaza_numeros_simbolos_y_html(self):
        for nombre in ('Jorge123', 'Ana@', '<b>Ana</b>', '...', 'A'):
            with self.subTest(nombre=nombre), self.assertRaises(ValidationError):
                validar_nombre_persona(nombre)

    def test_el_csv_tambien_lo_valida(self):
        with self.assertRaisesMessage(FilaInvalida, MSG_NOMBRE_PERSONA):
            _validar('Laura 2', '1020304050', 'laura@unipamplona.edu.co')


class WidgetsTests(SimpleTestCase):
    def test_la_cedula_solo_deja_escribir_numeros(self):
        attrs = RegistroEstudianteForm().fields['cedula'].widget.attrs
        self.assertEqual(attrs['data-solo'], 'digitos')
        self.assertEqual(attrs['pattern'], '[0-9]{5,15}')
        self.assertEqual(str(attrs['maxlength']), '15')
        self.assertEqual(RegistroEstudianteForm().fields['nombre'].widget.attrs['data-solo'], 'nombre')
        self.assertEqual(UsuarioForm.Meta.widgets['cedula'].attrs['data-solo'], 'digitos')
        self.assertEqual(UsuarioForm.Meta.widgets['nombre'].attrs['data-solo'], 'nombre')


class ParametrizacionTests(TestCase):
    def test_h11_un_rol_no_se_repite_en_minusculas(self):
        form = RolForm(data={'nombre': 'director', 'descripcion': 'Repetido'})
        self.assertFalse(form.is_valid())
        self.assertIn('Ya existe un rol llamado «Director».', form.errors['nombre'])

    def test_h11_un_rol_no_lleva_html(self):
        form = RolForm(data={'nombre': '<script>x</script>', 'descripcion': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('No uses HTML ni scripts en el texto.', form.errors['nombre'])

    def test_nombres_sin_html(self):
        self.assertIn('nombre', FacultadForm(data={'nombre': '<i>Artes</i>', 'estado': 'Activo'}).errors)
        self.assertIn('nombre', TipoRechazoForm(data={'nombre': 'Tema <b>', 'estado': 'Activo'}).errors)

    def test_el_codigo_de_carrera_es_letras_numeros_y_guiones(self):
        form = CarreraForm(data={'nombre': 'Artes', 'codigo': 'AR 01!', 'estado': 'Activo'})
        self.assertIn('El código solo puede tener letras, números y guiones.', form.errors['codigo'])


class DireccionEnLosCorreosTests(SimpleTestCase):
    """H-07: los correos de acceso traen la dirección de SISTRA."""

    def test_usa_sistra_url_o_el_origen_https(self):
        from django.test import override_settings

        from apps.usuarios.enlaces import direccion_de_ingreso
        with override_settings(SISTRA_URL='https://sistra.ejemplo.edu.co/', CSRF_TRUSTED_ORIGINS=[]):
            self.assertTrue(direccion_de_ingreso().startswith('https://sistra.ejemplo.edu.co/'))
        with override_settings(SISTRA_URL='', CSRF_TRUSTED_ORIGINS=['http://x', 'https://sistra.otro.co']):
            self.assertTrue(direccion_de_ingreso().startswith('https://sistra.otro.co/'))
        with override_settings(SISTRA_URL='', CSRF_TRUSTED_ORIGINS=[]):
            self.assertEqual(direccion_de_ingreso(), '')
