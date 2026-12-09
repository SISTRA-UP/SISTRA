"""SISTRA-12 · Reportes: formularios."""

from django import forms
from django.utils import timezone


# Mensajes oficiales del BRD SISTRA-12
MSG_REP_01 = 'El reporte se generó y descargó correctamente.'
MSG_REP_02 = (
    'No hay procesos aprobados ni rechazados en el rango de fechas seleccionado.'
)
MSG_REP_03 = (
    'La fecha desde no puede ser posterior a hoy ni la fecha hasta '
    'anterior a la fecha desde.'
)
MSG_REP_04 = 'No fue posible generar el reporte. Inténtalo más tarde.'
MSG_REP_05 = 'Generando reporte… Por favor espera.'

MSG_FECHAS_OBLIGATORIAS = (
    'Debe diligenciar las fechas obligatorias para generar el reporte.'
)


PREFIJO_FILTRO = 'campo_'


class FormularioReporte(forms.Form):
    """Valida el rango de fechas y arma un filtro por cada lista de la propuesta (D13)."""

    filterDateStart = forms.DateField(
        label='Fecha desde',
        required=True,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(
            attrs={'type': 'date', 'class': 'form-control'},
            format='%Y-%m-%d',
        ),
        error_messages={'required': MSG_FECHAS_OBLIGATORIAS},
    )

    filterDateEnd = forms.DateField(
        label='Fecha hasta',
        required=True,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(
            attrs={'type': 'date', 'class': 'form-control'},
            format='%Y-%m-%d',
        ),
        error_messages={'required': MSG_FECHAS_OBLIGATORIAS},
    )

    def __init__(self, *args, **kwargs):
        from apps.parametrizacion.formularios import opciones_de_lista
        from apps.reportes.services.report_service import campos_de_filtro

        super().__init__(*args, **kwargs)
        self.campos_filtro = []
        for campo in campos_de_filtro():
            nombre = f'{PREFIJO_FILTRO}{campo.clave}'
            self.fields[nombre] = forms.ChoiceField(
                label=campo.etiqueta,
                required=False,
                choices=[('', 'Todas')] + [(v, v) for v, _ in opciones_de_lista(campo.lista)],
                widget=forms.Select(attrs={'class': 'form-select'}),
            )
            self.campos_filtro.append(self[nombre])

    def filtros(self):
        """{clave del campo: opción escogida} sin los que quedaron en «Todas»."""
        return {
            nombre[len(PREFIJO_FILTRO):]: valor
            for nombre, valor in self.cleaned_data.items()
            if nombre.startswith(PREFIJO_FILTRO) and valor
        }

    def clean(self):
        cleaned_data = super().clean()

        fecha_desde = cleaned_data.get('filterDateStart')
        fecha_hasta = cleaned_data.get('filterDateEnd')
        hoy = timezone.localdate()

        if fecha_desde and fecha_desde > hoy:
            self.add_error('filterDateStart', MSG_REP_03)

        if fecha_desde and fecha_hasta and fecha_hasta < fecha_desde:
            self.add_error('filterDateEnd', MSG_REP_03)

        return cleaned_data
