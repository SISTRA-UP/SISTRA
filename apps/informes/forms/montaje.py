"""Formulario de montaje de informe (SISTRA-06).

Validaciones (los campos y su mínimo salen de Parametrización, D4):
- Cada campo: su mínimo al enviar y máximo 20.000 siempre (D11 del PO).
- Guardar borrador: no exige mínimo, solo máximo.
"""

from django import forms
from apps.informes.models import Informe
from apps.parametrizacion.formularios import FormularioAdministrableMixin
from apps.parametrizacion.models import FormularioAdministrable


# ─── Mensajes del BRD (tabla de mensajes del SISTRA-06) ───
MSG_06_01 = 'Tu informe se guardó como borrador.'
MSG_06_02 = 'Tu informe se envió y quedó en revisión.'
MSG_06_03 = 'Completa este campo (mínimo 50 caracteres).'
MSG_06_03_VACIO = 'Completa este campo.'
MSG_06_04 = 'Este informe está en revisión y no se puede modificar.'
MSG_06_05 = (
    'Podrás montar tu informe cuando tu Director marque tu propuesta '
    'como Aprobado en UP.'
)

MINIMO_CARACTERES = 50
MAXIMO_CARACTERES = 20000
MSG_MAXIMO_CARACTERES = 'Máximo 20.000 caracteres.'


class InformeForm(FormularioAdministrableMixin, forms.ModelForm):
    """Formulario del informe de Trabajo Social.

    Los campos salen de Parametrización › Formularios › Informe (decisión D4
    del PO). Guardar borrador acepta campos vacíos; enviar exige los
    obligatorios activos y su mínimo de caracteres.
    """

    nombre_formulario = FormularioAdministrable.INFORME

    class Meta:
        model = Informe
        fields = []

    def __init__(self, *args, accion=None, **kwargs):
        """Recibe la acción ('guardar_borrador' o 'enviar') para validar mínimos."""
        super().__init__(*args, **kwargs)
        self.accion = accion
        self.armar_campos()

    def clean(self):
        cleaned_data = super().clean()
        self.validar_campos(cleaned_data, enviar=self.accion == 'enviar', mensaje_vacio=MSG_06_03_VACIO)
        return cleaned_data
