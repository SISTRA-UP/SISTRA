"""Parametrización · Formularios administrables (D4): ventana «Agregar / Editar campo»."""
from django import forms
from django.utils.text import slugify

from apps.usuarios.validadores import MSG_SIN_HTML, _ETIQUETA_HTML

from ..formularios import SECCIONES, tipos_permitidos
from ..models import CampoFormulario, ListaOpciones, TipoCampo

NUEVA_LISTA = '__nueva'

TIPOS_EXPLICADOS = {
    TipoCampo.TEXTO: 'Escribe una línea (texto corto)',
    TipoCampo.TEXTO_LARGO: 'Escribe un párrafo (texto largo)',
    TipoCampo.LISTA: 'Escoge una opción de una lista',
    TipoCampo.FECHA: 'Escoge una fecha',
    TipoCampo.NUMERO: 'Escribe un número',
}

# Nombres que el formulario del estudiante ya usa: una clave nueva no puede ser ninguno.
_RESERVADAS = {'accion', 'archivo', 'csrfmiddlewaretoken', 'datos_extra'}


def _claves_reservadas():
    from apps.informes.models import Informe
    from apps.propuestas.models import Propuesta

    nombres = {f.name for f in Propuesta._meta.get_fields()} | {f.name for f in Informe._meta.get_fields()}
    return nombres | _RESERVADAS


def nueva_clave(formulario, etiqueta):
    """Slug del nombre, único en el formulario y distinto de las columnas; no cambia nunca."""
    base = slugify(etiqueta).replace('-', '_')[:50] or 'campo'
    ocupadas = set(CampoFormulario.objects.filter(formulario=formulario).values_list('clave', flat=True))
    ocupadas |= _claves_reservadas()
    clave, numero = base, 2
    while clave in ocupadas:
        clave = f'{base}_{numero}'
        numero += 1
    return clave


class CampoForm(forms.Form):
    etiqueta = forms.CharField(
        label='Nombre del campo', max_length=150,
        help_text='Así lo ve el estudiante en el formulario y en la plantilla de Word.',
        error_messages={'required': 'Escribe el nombre del campo.'},
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    seccion = forms.ChoiceField(
        label='¿En qué parte del formulario va?', widget=forms.Select(attrs={'class': 'form-select'}),
    )
    tipo = forms.ChoiceField(
        label='¿Qué hace el estudiante en este campo?',
        widget=forms.Select(attrs={'class': 'form-select', 'data-tipo-campo': ''}),
    )
    lista = forms.ChoiceField(
        label='¿De qué lista salen las opciones?', required=False,
        widget=forms.Select(attrs={'class': 'form-select', 'data-lista-campo': ''}),
    )
    ayuda = forms.CharField(
        label='Texto de ayuda (opcional)', max_length=300, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    obligatorio = forms.BooleanField(
        label='Obligatorio para enviar', required=False, initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def __init__(self, *args, formulario, campo=None, **kwargs):
        self.formulario = formulario
        self.campo = campo
        if campo is not None and not args and 'initial' not in kwargs:
            kwargs['initial'] = {
                'etiqueta': campo.etiqueta, 'seccion': campo.seccion, 'tipo': campo.tipo,
                'lista': campo.lista_id or '', 'ayuda': campo.ayuda, 'obligatorio': campo.obligatorio,
            }
        prefijo = f'campo{campo.pk}' if campo is not None else 'nuevo'
        super().__init__(*args, prefix=prefijo, **kwargs)
        self.fields['seccion'].choices = [(s, s) for s in SECCIONES[formulario]]
        self.una_seccion = len(SECCIONES[formulario]) == 1
        if self.una_seccion:
            self.fields['seccion'].initial = SECCIONES[formulario][0]
            self.fields['seccion'].widget = forms.HiddenInput()
        permitidos = tipos_permitidos(campo) if campo is not None else list(TipoCampo)
        # El campo acepta cualquier tipo para dar el mensaje propio en clean();
        # la ventana solo ofrece los permitidos.
        self.fields['tipo'].choices = [(t.value, TIPOS_EXPLICADOS[t]) for t in TipoCampo]
        self.fields['tipo'].widget.choices = [(TipoCampo(t).value, TIPOS_EXPLICADOS[t]) for t in permitidos]
        if len(permitidos) == 1:
            # Un campo deshabilitado no se envía: el servidor usa el tipo guardado.
            self.fields['tipo'].disabled = True
            self.fields['tipo'].initial = permitidos[0]
            if permitidos[0] == TipoCampo.FECHA:
                self.fields['tipo'].help_text = 'Este campo se guarda como fecha.'
            elif campo is not None and campo.fijo:
                self.fields['tipo'].help_text = 'Campo del sistema: siempre es texto corto.'
        self.fields['lista'].choices = [
            (str(lista.pk), lista.nombre) for lista in ListaOpciones.objects.order_by('nombre')
        ] + [(NUEVA_LISTA, 'Una lista nueva, con el nombre del campo')]
        if campo is not None and campo.fijo:
            self.fields['obligatorio'].disabled = True
            self.fields['obligatorio'].initial = True

    def clean_etiqueta(self):
        etiqueta = ' '.join(self.cleaned_data['etiqueta'].split())
        if not etiqueta:
            raise forms.ValidationError('Escribe el nombre del campo.')
        if _ETIQUETA_HTML.search(etiqueta):
            raise forms.ValidationError(MSG_SIN_HTML)
        repetidos = CampoFormulario.objects.filter(
            formulario=self.formulario, etiqueta__iexact=etiqueta, eliminado=False,
        )
        if self.campo is not None:
            repetidos = repetidos.exclude(pk=self.campo.pk)
        if repetidos.exists():
            raise forms.ValidationError('Ya hay un campo con ese nombre en este formulario.')
        return etiqueta

    def clean(self):
        datos = super().clean()
        tipo = datos.get('tipo')
        permitidos = tipos_permitidos(self.campo) if self.campo is not None else list(TipoCampo)
        if tipo and tipo not in permitidos:
            self.add_error('tipo', 'Ese tipo no se puede usar en este campo.')
        if self.campo is not None and self.campo.fijo:
            datos['obligatorio'] = True
        datos['nueva_lista'] = False
        datos['objeto_lista'] = None
        if tipo == TipoCampo.LISTA:
            valor = datos.get('lista')
            if valor == NUEVA_LISTA:
                nombre = datos.get('etiqueta')
                if nombre and ListaOpciones.objects.filter(nombre__iexact=nombre).exists():
                    self.add_error('lista', f'Ya existe una lista llamada “{nombre}”. Escógela en la lista de arriba.')
                datos['nueva_lista'] = True
            else:
                datos['objeto_lista'] = ListaOpciones.objects.filter(pk=valor).first() if valor else None
                if datos['objeto_lista'] is None:
                    self.add_error('lista', 'Escoge de qué lista salen las opciones.')
        return datos
