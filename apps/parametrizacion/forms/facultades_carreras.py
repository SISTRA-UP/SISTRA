"""Formularios de facultades y carreras (SISTRA-11)."""

import re

from django import forms
from django.db.models import Q

from apps.usuarios.models import Estado
from apps.usuarios.validadores import MSG_SIN_HTML, _ETIQUETA_HTML

from ..models import Carrera, Facultad

CODIGO_CARRERA = re.compile(r'[A-Za-z0-9-]+')


class FacultadForm(forms.ModelForm):
    class Meta:
        model = Facultad
        fields = ['nombre', 'descripcion', 'estado']
        labels = {
            'nombre': 'Nombre de la facultad',
            'descripcion': 'Descripción',
            'estado': 'Estado',
        }
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
        }

    def clean_nombre(self):
        nombre = self.cleaned_data['nombre'].strip()
        if _ETIQUETA_HTML.search(nombre):
            raise forms.ValidationError(MSG_SIN_HTML)
        existentes = Facultad.objects.filter(nombre__iexact=nombre)
        if self.instance.pk:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise forms.ValidationError('Ya existe una facultad con ese nombre.')
        return nombre


def tramites_en_curso(carrera):
    """Propuestas e informes de la carrera que todavía no terminan (H-10)."""
    from apps.informes.models import Informe
    from apps.propuestas.models import EstadoTramite, Propuesta

    terminados = (EstadoTramite.RECHAZADO, EstadoTramite.APROBADO_EN_UP)
    propuestas = Propuesta.objects.filter(
        proceso__estudiante_carrera__carrera=carrera, archivada=False,
    ).exclude(estado__in=terminados).count()
    informes = Informe.objects.filter(
        propuesta__proceso__estudiante_carrera__carrera=carrera, archivado=False,
    ).exclude(estado__in=terminados).count()
    return propuestas + informes


class CarreraForm(forms.ModelForm):
    class Meta:
        model = Carrera
        fields = ['nombre', 'codigo', 'facultad', 'estado']
        labels = {
            'nombre': 'Nombre de la carrera',
            'codigo': 'Código',
            'facultad': 'Facultad',
            'estado': 'Estado',
        }
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'codigo': forms.TextInput(attrs={'class': 'form-control'}),
            'facultad': forms.Select(attrs={'class': 'form-select'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        facultades = Facultad.objects.filter(estado=Estado.ACTIVO)
        if self.instance.pk and self.instance.facultad_id:
            facultades = Facultad.objects.filter(
                Q(estado=Estado.ACTIVO) | Q(pk=self.instance.facultad_id)
            )
        self.fields['facultad'].queryset = facultades.order_by('nombre')

    def clean_codigo(self):
        codigo = self.cleaned_data['codigo'].strip()
        # Campos coherentes (2/12/2026): el código es letras, números y guiones.
        if not CODIGO_CARRERA.fullmatch(codigo):
            raise forms.ValidationError('El código solo puede tener letras, números y guiones.')
        existentes = Carrera.objects.filter(codigo__iexact=codigo)
        if self.instance.pk:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise forms.ValidationError('Ya existe una carrera con ese código.')
        return codigo

    def clean(self):
        datos = super().clean()
        nombre, facultad = datos.get('nombre'), datos.get('facultad')
        # H-10: no se inactiva una carrera con propuestas o informes en curso.
        if (self.instance.pk and self.instance.estado == Estado.ACTIVO
                and datos.get('estado') == Estado.INACTIVO):
            en_curso = tramites_en_curso(self.instance)
            if en_curso:
                self.add_error('estado', (
                    f'No se puede inactivar: la carrera tiene {en_curso} trámite'
                    f'{"s" if en_curso != 1 else ""} en curso (propuestas o informes que '
                    f'no han terminado). Inactívela cuando terminen.'
                ))
        if nombre and _ETIQUETA_HTML.search(nombre):
            self.add_error('nombre', MSG_SIN_HTML)
            return datos
        if nombre and facultad:
            existentes = Carrera.objects.filter(nombre__iexact=nombre, facultad=facultad)
            if self.instance.pk:
                existentes = existentes.exclude(pk=self.instance.pk)
            if existentes.exists():
                self.add_error('nombre', 'Ya existe una carrera con ese nombre en la facultad seleccionada.')
        return datos
