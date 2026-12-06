"""SISTRA-01 · Montaje de propuesta – Trabajo Social: formularios.

Solo el responsable de este requisito edita este archivo.
"""
from django import forms
from django.core.exceptions import ValidationError

from apps.parametrizacion.formularios import MSG_SIN_HTML, FormularioAdministrableMixin  # noqa: F401
from apps.parametrizacion.models import FormularioAdministrable
from apps.parametrizacion.servicios import obtener_entero
from apps.propuestas.models import EstadoTramite, Propuesta

# ---------------------------------------------------------------------------
# Mensajes oficiales del BRD SISTRA-01
# ---------------------------------------------------------------------------
MSG_01_01 = 'Tu propuesta se guardó como borrador.'
MSG_01_02 = 'Tu propuesta se envió y quedó en revisión. Te avisaremos cuando tu Director la revise.'
MSG_01_03 = 'El archivo no corresponde a la plantilla de SISTRA o fue modificada su estructura. Descarga la plantilla de nuevo.'
MSG_01_04 = 'El archivo debe ser .docx y no superar el tamaño permitido.'
MSG_01_05 = 'Completa este campo.'
MSG_01_06 = 'La fecha de fin no puede ser anterior a la de inicio.'
MSG_01_07 = 'No pudimos guardar tu propuesta. Inténtalo de nuevo.'
MSG_01_08 = 'Ya tienes una propuesta activa. Solo puedes crear otra si la actual fue rechazada.'
MSG_SIN_PERIODO_DE_LA_CARRERA = 'Tu carrera no tiene un periodo académico vigente. Habla con tu Director.'

ESTADOS_EDITABLES = (
    EstadoTramite.BORRADOR,
    EstadoTramite.REQUIERE_MODIFICACION,
)

MAX_UPLOAD_MB = 10


class PropuestaMontajeForm(FormularioAdministrableMixin, forms.ModelForm):
    """Formulario de la propuesta del estudiante (SISTRA-01).

    Los campos salen de Parametrización › Formularios (decisión D4 del PO):
    - Guardar borrador acepta campos vacíos; enviar exige los obligatorios activos.
    - Si la propuesta no está en estado editable, todos los campos se bloquean.
    """

    nombre_formulario = FormularioAdministrable.PROPUESTA

    class Meta:
        model = Propuesta
        fields = []

    def __init__(self, *args, accion: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.accion = accion
        self.bloqueado = bool(self.instance and self.instance.pk) and (
            self.instance.estado not in ESTADOS_EDITABLES
        )
        self.armar_campos(bloqueado=self.bloqueado)

    def clean(self):
        cleaned = super().clean()
        if self.bloqueado:
            raise ValidationError('La propuesta está bloqueada y no admite modificaciones en su estado actual.')

        inicio = cleaned.get('fecha_inicio')
        fin = cleaned.get('fecha_fin')
        if inicio and fin and fin < inicio:
            self.add_error('fecha_fin', MSG_01_06)

        faltantes = self.validar_campos(cleaned, enviar=self.accion == 'enviar', mensaje_vacio=MSG_01_05)
        if faltantes:
            raise ValidationError(
                'Para enviar la propuesta a revisión se deben completar todos los campos obligatorios (100 % de avance). '
                f'Faltan: {", ".join(faltantes)}.'
            )
        return cleaned


class CargaPlantillaWordForm(forms.Form):
    """Carga de plantilla Word (.docx) para autocompletar el formulario (BRD SISTRA-01)."""

    archivo = forms.FileField(
        label='Plantilla Word (.docx)',
        widget=forms.ClearableFileInput(attrs={'accept': '.docx', 'class': 'form-control'}),
    )

    def clean_archivo(self):
        archivo = self.cleaned_data['archivo']
        max_mb = obtener_entero('propuesta.max_mb_docx', MAX_UPLOAD_MB)
        if not archivo.name.lower().endswith('.docx') or archivo.size > max_mb * 1024 * 1024:
            raise ValidationError(f"{MSG_01_04.rstrip('.')} ({max_mb} MB).")
        return archivo
