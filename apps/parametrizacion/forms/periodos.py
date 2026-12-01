"""SISTRA-11 · Periodo académico: formulario."""
import re

from django import forms
from django.db.models import Q

from apps.usuarios.models import Estado

from ..models import Carrera, EstadoPeriodo, PeriodoAcademico
from ..servicios import carreras_en_conflicto

# aaaa-n, y si el periodo es de algunas carreras puede llevar un nombre
# después, por ejemplo «2026-2 Medicina»: el nombre es único y dos carreras
# pueden tener cada una su propio 2026-2 (D6).
FORMATO_NOMBRE = re.compile(r'\d{4}-[0-9A-Za-z]+( [^\s].*)?')

TODAS = 'todas'
ALGUNAS = 'algunas'

MSG_MARCA_UNA = 'Marca por lo menos una carrera.'
MSG_CIERRES = 'Los cierres deben quedar entre el inicio y el fin del periodo.'


def _fecha():
    return forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d')


def mensaje_de_choque(choques):
    """El texto exacto del PO para las carreras que ya tienen otro periodo vigente."""
    lista = ', '.join(f'{carrera.nombre} ({otro.nombre})' for carrera, otro in choques)
    return (
        f'Estas carreras ya tienen un periodo vigente: {lista}. '
        'Cierra ese periodo o quítalas de este.'
    )


class PeriodoForm(forms.Form):
    CAMPOS = (
        'nombre', 'fecha_inicio', 'fecha_fin',
        'fecha_cierre_propuesta', 'fecha_cierre_informe', 'estado',
    )

    nombre = forms.CharField(
        label='Periodo', max_length=20,
        help_text='Formato aaaa-n, por ejemplo 2026-2 o 2026-2 Medicina.',
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'off'}),
    )
    fecha_inicio = forms.DateField(label='Inicio del periodo', widget=_fecha())
    fecha_fin = forms.DateField(label='Fin del periodo', widget=_fecha())
    fecha_cierre_propuesta = forms.DateField(label='Cierre de propuesta', widget=_fecha())
    fecha_cierre_informe = forms.DateField(label='Cierre de informe', widget=_fecha())
    estado = forms.ChoiceField(
        label='Estado', choices=EstadoPeriodo.choices,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    alcance = forms.ChoiceField(
        label='¿A qué carreras aplica?',
        choices=((TODAS, 'Todas las carreras'), (ALGUNAS, 'Solo las que marque')),
        initial=TODAS,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    carreras = forms.ModelMultipleChoiceField(
        label='Carreras',
        queryset=Carrera.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'form-check-input'}),
    )

    def __init__(self, *args, periodo=None, **kwargs):
        self.periodo = periodo
        if periodo is not None and not args and 'initial' not in kwargs:
            kwargs['initial'] = {campo: getattr(periodo, campo) for campo in self.CAMPOS}
            kwargs['initial']['alcance'] = TODAS if periodo.aplica_todas else ALGUNAS
            kwargs['initial']['carreras'] = list(periodo.carreras.values_list('pk', flat=True))
        super().__init__(*args, **kwargs)
        # Las activas, y las inactivas que el periodo ya tenía, para no perderlas al editar.
        ya_tenia = list(periodo.carreras.values_list('pk', flat=True)) if periodo else []
        self.fields['carreras'].queryset = Carrera.objects.filter(
            Q(estado=Estado.ACTIVO) | Q(pk__in=ya_tenia)
        ).order_by('nombre')

    def clean_nombre(self):
        nombre = self.cleaned_data['nombre'].strip()
        if not FORMATO_NOMBRE.fullmatch(nombre):
            raise forms.ValidationError('Use el formato aaaa-n, por ejemplo 2026-2 o 2026-2 Medicina.')
        repetidos = PeriodoAcademico.objects.filter(nombre__iexact=nombre)
        if self.periodo is not None:
            repetidos = repetidos.exclude(pk=self.periodo.pk)
        if repetidos.exists():
            raise forms.ValidationError('Ya existe un periodo con ese nombre.')
        return nombre

    def clean(self):
        datos = super().clean()
        inicio, fin = datos.get('fecha_inicio'), datos.get('fecha_fin')
        propuesta, informe = datos.get('fecha_cierre_propuesta'), datos.get('fecha_cierre_informe')
        if inicio and fin and fin < inicio:
            self.add_error('fecha_fin', 'El fin del periodo no puede ser anterior al inicio.')
        if inicio and fin and fin >= inicio:
            for campo, cierre in (('fecha_cierre_propuesta', propuesta), ('fecha_cierre_informe', informe)):
                if cierre and not (inicio <= cierre <= fin):
                    self.add_error(campo, MSG_CIERRES)
        if propuesta and informe and informe <= propuesta and 'fecha_cierre_informe' not in self.errors:
            self.add_error(
                'fecha_cierre_informe',
                'El cierre del informe debe ser posterior al cierre de la propuesta.',
            )

        aplica_todas = datos.get('alcance') == TODAS
        carreras = list(datos.get('carreras') or [])
        if datos.get('alcance') == ALGUNAS and not carreras:
            self.add_error('carreras', MSG_MARCA_UNA)
        datos['aplica_todas'] = aplica_todas
        datos['carreras'] = [] if aplica_todas else carreras

        if datos.get('estado') == EstadoPeriodo.VIGENTE and not self.errors:
            choques = carreras_en_conflicto(self.periodo, aplica_todas, datos['carreras'])
            if choques:
                raise forms.ValidationError(mensaje_de_choque(choques))
        return datos

    def full_clean(self):
        super().full_clean()
        for nombre_campo in self.errors:
            if nombre_campo in self.fields:
                widget = self.fields[nombre_campo].widget
                widget.attrs['class'] = widget.attrs.get('class', '') + ' is-invalid'
                widget.attrs['aria-invalid'] = 'true'
