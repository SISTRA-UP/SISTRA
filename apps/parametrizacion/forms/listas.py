"""Parametrización · Listas desplegables (D3): formularios."""
from django import forms
from django.utils.text import slugify

from apps.usuarios.validadores import MSG_SIN_HTML, _ETIQUETA_HTML

from ..models import ListaOpciones, OpcionLista


def mensaje_repetida(valor):
    return f'“{valor}” ya está en la lista.'


class NuevaListaForm(forms.Form):
    nombre = forms.CharField(
        label='Nombre de la lista', max_length=100,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Por ejemplo Tipo de entidad'}),
    )
    depende_de = forms.ModelChoiceField(
        label='¿Sus opciones dependen de lo que se escoja en otra lista?',
        queryset=ListaOpciones.objects.none(), required=False, empty_label='No',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo un nivel de dependencia: una lista hija no puede ser padre.
        self.fields['depende_de'].queryset = ListaOpciones.objects.filter(
            depende_de__isnull=True
        ).order_by('nombre')
        self.fields['depende_de'].label_from_instance = lambda lista: f'Sí, de {lista.nombre}'

    def clean_nombre(self):
        nombre = ' '.join(self.cleaned_data['nombre'].split())
        if _ETIQUETA_HTML.search(nombre):
            raise forms.ValidationError(MSG_SIN_HTML)
        if ListaOpciones.objects.filter(nombre__iexact=nombre).exists():
            raise forms.ValidationError(f'Ya existe una lista llamada {nombre}.')
        clave = slugify(nombre).replace('-', '_')[:60]
        if not clave:
            raise forms.ValidationError('Escribe un nombre con letras o números.')
        base, numero = clave, 2
        while ListaOpciones.objects.filter(clave=clave).exists():
            clave = f'{base[:56]}_{numero}'
            numero += 1
        self.clave = clave
        return nombre


class ValorOpcionForm(forms.Form):
    """Nueva opción o nuevo nombre de una opción: el texto no se repite en la lista."""

    valor = forms.CharField(label='Opción', max_length=150)

    def __init__(self, *args, lista, opcion=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.lista = lista
        self.opcion = opcion

    def clean_valor(self):
        valor = ' '.join(self.cleaned_data['valor'].split())
        if _ETIQUETA_HTML.search(valor):
            raise forms.ValidationError(MSG_SIN_HTML)
        repetidas = OpcionLista.objects.filter(lista=self.lista, valor__iexact=valor)
        if self.opcion is not None:
            repetidas = repetidas.exclude(pk=self.opcion.pk)
        if repetidas.exists():
            raise forms.ValidationError(mensaje_repetida(valor))
        return valor
