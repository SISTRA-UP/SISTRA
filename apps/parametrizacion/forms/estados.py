"""SISTRA-11 · Parametrización: formularios de estados del proceso (actividades y tipos de rechazo)."""

from django import forms

from apps.usuarios.models import Estado

from apps.usuarios.validadores import MSG_SIN_HTML, _ETIQUETA_HTML

from ..models import TipoRechazo


class TipoRechazoForm(forms.ModelForm):
    """Creación y edición de causales de rechazo de propuestas e informes."""

    class Meta:
        model = TipoRechazo
        fields = ['nombre', 'descripcion', 'estado']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control sis-input'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control sis-input', 'rows': 2}),
            'estado': forms.Select(attrs={'class': 'form-select sis-input'}, choices=Estado.choices),
        }
        labels = {
            'nombre': 'Motivo o causal de rechazo',
            'descripcion': 'Descripción o justificación',
            'estado': 'Estado',
        }

    def __init__(self, *args, tramite=None, **kwargs):
        super().__init__(*args, **kwargs)
        # El trámite lo fija la lista que se está viendo (PO, 7/12/2026).
        if tramite and not self.instance.pk:
            self.instance.tramite = tramite
        # Sin opción vacía: por defecto Activo.
        self.fields['estado'].choices = Estado.choices
        self.fields['estado'].initial = self.fields['estado'].initial or Estado.ACTIVO

    def clean_nombre(self):
        nombre = (self.cleaned_data.get('nombre') or '').strip()
        if not nombre:
            raise forms.ValidationError('El nombre no puede estar vacío.')
        if _ETIQUETA_HTML.search(nombre):
            raise forms.ValidationError(MSG_SIN_HTML)
        queryset = TipoRechazo.objects.filter(
            nombre__iexact=nombre, tramite=self.instance.tramite
        )
        if self.instance and self.instance.pk:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise forms.ValidationError(
                f'Ya existe un tipo de rechazo de {self.instance.tramite.lower()} llamado {nombre}.'
            )
        return nombre
