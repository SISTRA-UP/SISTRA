"""SISTRA-01 · Montaje de propuesta – Trabajo Social: formularios.

Solo el responsable de este requisito edita este archivo.
"""
import re

from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from apps.parametrizacion.servicios import obtener_entero
from apps.propuestas.models import ActividadCronograma, EstadoTramite, Propuesta, SectorEntidad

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
MSG_SIN_HTML = 'No uses HTML ni scripts en el texto.'

_ETIQUETA_HTML = re.compile(r'<[^>]*>|[<>]')

# ---------------------------------------------------------------------------
# Campos y estados
# ---------------------------------------------------------------------------
CAMPOS_OBLIGATORIOS_ENVIO = (
    'titulo',
    'entidad',
    'sector_entidad',
    'sector',
    'zona',
    'area',
    'unidad',
    'poblacion_beneficiada',
    'identificacion_poblacion',
    'resena_historica',
    'identificacion_necesidad',
    'justificacion',
    'objetivos',
    'referente_teorico',
    'propuesta_social',
    'impacto_social',
    'fecha_inicio',
    'fecha_fin',
)

ESTADOS_EDITABLES = (
    EstadoTramite.BORRADOR,
    EstadoTramite.REQUIERE_MODIFICACION,
)

MAX_UPLOAD_MB = 10

OPCIONES_ZONA = [
    ('', '---------'),
    ('Nacional', 'Nacional'),
    ('Regional', 'Regional'),
    ('Departamental', 'Departamental'),
    ('Municipal', 'Municipal'),
    ('Urbana', 'Urbana'),
    ('Rural', 'Rural'),
]

OPCIONES_SECTOR = [
    ('', '---------'),
    ('Entidad privada', 'Entidad privada'),
    ('Entidad pública', 'Entidad pública'),
    ('Unipamplona', 'Unipamplona'),
    ('Básica primaria', 'Básica primaria'),
]

OPCIONES_UNIDAD_REGIONAL = [
    ('', '---------'),
    ('Pamplona', 'Pamplona'),
    ('Villa del Rosario', 'Villa del Rosario'),
    ('Cúcuta', 'Cúcuta'),
    ('Bogotá', 'Bogotá'),
]

OPCIONES_AREA = [
    ('', '---------'),
    ('Administrativa', 'Administrativa'),
    ('Apoyo institucional', 'Apoyo institucional'),
    ('Desarrollo comunitario', 'Desarrollo comunitario'),
    ('Educación', 'Educación'),
    ('Otros', 'Otros'),
    ('Salud', 'Salud'),
]

OPCIONES_UNIDAD = [
    ('', '---------'),
    ('Desarrollo curricular', 'Desarrollo curricular'),
    ('Otro', 'Otro'),
    ('Procesos', 'Procesos'),
    ('Servicios', 'Servicios'),
    ('Gestión administrativa', 'Gestión administrativa'),
    ('Bienestar universitario', 'Bienestar universitario'),
    ('Atención comunitaria', 'Atención comunitaria'),
    ('Promoción y prevención', 'Promoción y prevención'),
]


class PropuestaMontajeForm(forms.ModelForm):
    """Formulario para registro y edición de la propuesta por el estudiante (SISTRA-01).

    - Ningún campo es obligatorio en HTML mientras es Borrador (permite guardado parcial).
    - La obligatoriedad total (100 %) se exige al pulsar 'enviar'.
    - Si la propuesta no está en estado editable, todos los campos se bloquean (disabled).
    """

    class Meta:
        model = Propuesta
        fields = [
            'titulo',
            'entidad',
            'sector_entidad',
            'sector',
            'zona',
            'unidad_regional',
            'area',
            'unidad',
            'poblacion_beneficiada',
            'identificacion_poblacion',
            'resena_historica',
            'identificacion_necesidad',
            'justificacion',
            'objetivos',
            'referente_teorico',
            'propuesta_social',
            'impacto_social',
            'fecha_inicio',
            'fecha_fin',
        ]
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Título claro y descriptivo del proyecto'}),
            'entidad': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre de la entidad, institución u organización'}),
            'sector_entidad': forms.Select(attrs={'class': 'form-select'}),
            'sector': forms.Select(attrs={'class': 'form-select'}, choices=OPCIONES_SECTOR),
            'zona': forms.Select(attrs={'class': 'form-select'}, choices=OPCIONES_ZONA),
            'unidad_regional': forms.Select(attrs={'class': 'form-select'}, choices=OPCIONES_UNIDAD_REGIONAL),
            'area': forms.Select(attrs={'class': 'form-select'}, choices=OPCIONES_AREA),
            'unidad': forms.Select(attrs={'class': 'form-select'}, choices=OPCIONES_UNIDAD),
            'poblacion_beneficiada': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Cantidad y perfil de los beneficiarios'}),
            'identificacion_poblacion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Características sociodemográficas de la población'}),
            'resena_historica': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Antecedentes, origen y trayectoria institucional'}),
            'identificacion_necesidad': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Planteamiento y descripción del problema o necesidad identificada'}),
            'justificacion': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Por qué y para qué se realiza la intervención social'}),
            'objetivos': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Objetivo general y objetivos específicos del Trabajo Social'}),
            'referente_teorico': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Fundamentos teóricos, legales o conceptuales que sustentan la propuesta'}),
            'propuesta_social': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Metodología, fases, estrategias y actividades planificadas'}),
            'impacto_social': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Transformaciones, beneficios o cambios esperados en la comunidad'}),
            'fecha_inicio': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'fecha_fin': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
        }
        # Labels exactos de la tabla de campos del BRD SISTRA-01
        labels = {
            'titulo': 'Título de la propuesta',
            'entidad': 'Entidad',
            'sector_entidad': 'Sector de la entidad',
            'sector': 'Sector',
            'zona': 'Zona',
            'unidad_regional': 'Unidad Regional',
            'area': 'Área',
            'unidad': 'Unidad',
            'poblacion_beneficiada': 'Población beneficiada',
            'identificacion_poblacion': 'Identificación de la población',
            'resena_historica': 'Reseña histórica',
            'identificacion_necesidad': 'Identificación de la necesidad',
            'justificacion': 'Justificación',
            'objetivos': 'Objetivos',
            'referente_teorico': 'Referente teórico',
            'propuesta_social': 'Propuesta social',
            'impacto_social': 'Impacto social',
            'fecha_inicio': 'Fecha estimada de inicio',
            'fecha_fin': 'Fecha estimada de finalización',
        }

    def __init__(self, *args, accion: str | None = None, periodo_academico=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.accion = accion
        self.periodo_academico = periodo_academico
        self.bloqueado = bool(self.instance and self.instance.pk) and (
            self.instance.estado not in ESTADOS_EDITABLES
        )

        if not self.is_bound:
            if not self.initial.get('zona') and not (self.instance and self.instance.pk and self.instance.zona):
                self.initial['zona'] = 'Nacional'
            if not self.initial.get('area') and not (self.instance and self.instance.pk and self.instance.area):
                self.initial['area'] = 'Apoyo institucional'

        if self.periodo_academico:
            min_f = self.periodo_academico.fecha_inicio.isoformat()
            max_f = self.periodo_academico.fecha_fin.isoformat()
            for campo_fecha in ('fecha_inicio', 'fecha_fin'):
                self.fields[campo_fecha].widget.attrs['min'] = min_f
                self.fields[campo_fecha].widget.attrs['max'] = max_f

        for nombre, campo in self.fields.items():
            campo.required = False  # En borrador ningún campo es obligatorio
            campo.es_obligatorio_envio = nombre in CAMPOS_OBLIGATORIOS_ENVIO
            if campo.es_obligatorio_envio:
                campo.widget.attrs['data-required'] = 'true'
            if self.bloqueado:
                campo.disabled = True

    def clean(self):
        cleaned = super().clean()
        if self.bloqueado:
            raise ValidationError('La propuesta está bloqueada y no admite modificaciones en su estado actual.')

        inicio = cleaned.get('fecha_inicio')
        fin = cleaned.get('fecha_fin')
        if inicio and fin and fin < inicio:
            self.add_error('fecha_fin', MSG_01_06)

        if self.periodo_academico:
            p_ini = self.periodo_academico.fecha_inicio
            p_fin = self.periodo_academico.fecha_fin
            if inicio and (inicio < p_ini or inicio > p_fin):
                self.add_error(
                    'fecha_inicio',
                    f'La fecha de inicio debe estar dentro del periodo académico vigente '
                    f'({p_ini:%d/%m/%Y} - {p_fin:%d/%m/%Y}).',
                )
            if fin and (fin < p_ini or fin > p_fin):
                self.add_error(
                    'fecha_fin',
                    f'La fecha de finalización debe estar dentro del periodo académico vigente '
                    f'({p_ini:%d/%m/%Y} - {p_fin:%d/%m/%Y}).',
                )

        for nombre, val in list(cleaned.items()):
            if isinstance(val, str) and _ETIQUETA_HTML.search(val):
                self.add_error(nombre, MSG_SIN_HTML)

        if self.accion == 'enviar':
            faltantes = []
            for campo in CAMPOS_OBLIGATORIOS_ENVIO:
                if campo in self.errors:
                    continue
                val = cleaned.get(campo)
                if val is None or (isinstance(val, str) and not val.strip()):
                    self.add_error(campo, MSG_01_05)
                    label = self.fields[campo].label or campo
                    faltantes.append(label)
            if faltantes:
                raise ValidationError(
                    'Para enviar la propuesta a revisión se deben completar todos los campos obligatorios (100 % de avance). '
                    f'Faltan: {", ".join(faltantes)}.'
                )
        return cleaned

    def calcular_avance(self) -> int:
        """Calcula el porcentaje de campos obligatorios diligenciados (0-100 %)."""
        datos = self.cleaned_data if hasattr(self, 'cleaned_data') and self.cleaned_data else (
            self.initial or {}
        )
        if not datos and self.instance:
            datos = {
                c: getattr(self.instance, c, None)
                for c in CAMPOS_OBLIGATORIOS_ENVIO
            }

        llenos = 0
        for campo in CAMPOS_OBLIGATORIOS_ENVIO:
            val = datos.get(campo)
            if val is not None and str(val).strip():
                llenos += 1
        return round(100 * llenos / len(CAMPOS_OBLIGATORIOS_ENVIO)) if CAMPOS_OBLIGATORIOS_ENVIO else 0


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


# ---------------------------------------------------------------------------
# R1 · Cronograma de actividades (decisión D5 del 21/11)
# ---------------------------------------------------------------------------
MSG_R1_SIN_ACTIVIDADES = (
    'Debes agregar al menos una actividad al cronograma para enviar la propuesta a revisión.'
)


class ActividadCronogramaForm(forms.ModelForm):
    """Formulario para cada fila del cronograma de actividades (R1).

    Valida que fecha_fin >= fecha_inicio con MSG-01-06.
    """

    class Meta:
        model = ActividadCronograma
        fields = ['orden', 'nombre', 'descripcion', 'fecha_inicio', 'fecha_fin', 'responsable']
        widgets = {
            'orden': forms.NumberInput(attrs={
                'class': 'form-control form-control-sm',
                'min': '1',
                'style': 'width: 70px;',
            }),
            'nombre': forms.TextInput(attrs={
                'class': 'form-control form-control-sm',
                'placeholder': 'Nombre de la actividad',
            }),
            'descripcion': forms.Textarea(attrs={
                'class': 'form-control form-control-sm',
                'rows': '2',
                'placeholder': 'Descripción (opcional)',
            }),
            'fecha_inicio': forms.DateInput(format='%Y-%m-%d', attrs={
                'class': 'form-control form-control-sm',
                'type': 'date',
            }),
            'fecha_fin': forms.DateInput(format='%Y-%m-%d', attrs={
                'class': 'form-control form-control-sm',
                'type': 'date',
            }),
            'responsable': forms.TextInput(attrs={
                'class': 'form-control form-control-sm',
                'placeholder': 'Responsable (opcional)',
            }),
        }
        labels = {
            'orden': '#',
            'nombre': 'Actividad',
            'descripcion': 'Descripción',
            'fecha_inicio': 'Inicio',
            'fecha_fin': 'Fin',
            'responsable': 'Responsable',
        }

    def clean(self):
        cleaned = super().clean()
        # R3: los textos del cronograma tampoco aceptan HTML ni scripts.
        for nombre in ('nombre', 'descripcion', 'responsable'):
            valor = cleaned.get(nombre)
            if isinstance(valor, str) and _ETIQUETA_HTML.search(valor):
                self.add_error(nombre, MSG_SIN_HTML)
        inicio = cleaned.get('fecha_inicio')
        fin = cleaned.get('fecha_fin')
        if inicio and fin and fin < inicio:
            self.add_error('fecha_fin', MSG_01_06)
        return cleaned


class BaseCronogramaFormSet(BaseInlineFormSet):
    """Valida que el orden de las actividades no se repita en el cronograma."""

    def clean(self):
        ordenes = set()
        for form in self.forms:
            if not hasattr(form, 'cleaned_data') or not form.cleaned_data or form.cleaned_data.get('DELETE', False):
                continue
            orden = form.cleaned_data.get('orden')
            if orden is not None:
                if orden in ordenes:
                    form.add_error('orden', 'El orden debe ser único para cada actividad.')
                ordenes.add(orden)
        super().clean()


CronogramaFormSet = inlineformset_factory(
    Propuesta,
    ActividadCronograma,
    form=ActividadCronogramaForm,
    formset=BaseCronogramaFormSet,
    extra=1,
    can_delete=True,
    min_num=0,
    validate_min=False,
)
