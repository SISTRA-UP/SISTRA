"""Observaciones del Director por campo (pedido del cliente, 2/12/2026).

Al pedir una modificación, el Director marca los campos que el estudiante
debe corregir y escribe una observación para cada uno. Se guardan en el
historial (`HistorialEstado.observaciones_campos`) y el estudiante las ve
debajo del título de cada campo mientras el trámite está en «Requiere
modificación». El largo máximo de cada observación se ajusta en
Parametrización › Alertas y plazos.
"""

from django.core.validators import MaxLengthValidator

from apps.parametrizacion import servicios
from apps.parametrizacion.formularios import MSG_SIN_HTML, _ETIQUETA_HTML, campos_activos
from apps.propuestas.models import EstadoTramite

CLAVE_LIMITE = 'observaciones.max_caracteres'
LIMITE_INICIAL = 1000
MINIMO_POR_CAMPO = 10
NOMBRE_MARCADOS = 'campos_marcados'
PREFIJO = 'obs_campo_'

MSG_SIN_OBSERVACIONES = 'Marca al menos un campo y escribe su observación, o escribe una observación general.'
MSG_CAMPO_CORTO = 'La observación del campo {campo} debe tener al menos {minimo} caracteres.'
MSG_CAMPO_LARGO = 'La observación del campo {campo} supera el máximo de {maximo} caracteres.'
MSG_CAMPO_HTML = 'La observación del campo {campo}: ' + MSG_SIN_HTML[0].lower() + MSG_SIN_HTML[1:]


def limite():
    """Máximo de caracteres de cada observación del Director."""
    return servicios.obtener_entero(CLAVE_LIMITE, LIMITE_INICIAL) or LIMITE_INICIAL


def aplicar_limite(form, *nombres):
    """Cambia el máximo de los campos de observación de un formulario por el parametrizado."""
    maximo = limite()
    for nombre in nombres:
        campo = form.fields[nombre]
        campo.max_length = maximo
        campo.validators = [v for v in campo.validators if not isinstance(v, MaxLengthValidator)]
        campo.validators.append(MaxLengthValidator(maximo))
        campo.widget.attrs['maxlength'] = maximo


class LimiteObservacionMixin:
    """Formularios del Director cuyas observaciones respetan el límite parametrizado."""

    campos_con_limite = ('observacion',)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        aplicar_limite(self, *self.campos_con_limite)


def campos_para_marcar(formulario):
    """[{clave, etiqueta}] de los campos activos que el Director puede marcar."""
    return [{'clave': c.clave, 'etiqueta': c.etiqueta} for c in campos_activos(formulario)]


def leer_de_la_peticion(datos, formulario):
    """Lee los campos marcados y sus observaciones.

    Devuelve ([{clave, etiqueta, texto}] en el orden del formulario, [errores]).
    Las claves que no son campos activos se ignoran.
    """
    marcados = set(datos.getlist(NOMBRE_MARCADOS)) if hasattr(datos, 'getlist') else set()
    maximo = limite()
    observaciones, errores = [], []
    for campo in campos_activos(formulario):
        if campo.clave not in marcados:
            continue
        texto = (datos.get(PREFIJO + campo.clave) or '').replace('\x00', '').strip()
        if len(texto) < MINIMO_POR_CAMPO:
            errores.append(MSG_CAMPO_CORTO.format(campo=campo.etiqueta, minimo=MINIMO_POR_CAMPO))
        elif len(texto) > maximo:
            errores.append(MSG_CAMPO_LARGO.format(campo=campo.etiqueta, maximo=maximo))
        elif _ETIQUETA_HTML.search(texto):
            errores.append(MSG_CAMPO_HTML.format(campo=campo.etiqueta))
        else:
            observaciones.append({'clave': campo.clave, 'etiqueta': campo.etiqueta, 'texto': texto})
    return observaciones, errores


def resumen_para_aviso(observaciones):
    """Texto corto para la notificación: «Corrige: Objetivos, Población beneficiada.»"""
    if not observaciones:
        return ''
    return 'Corrige: ' + ', '.join(o['etiqueta'] for o in observaciones) + '.'


def vigentes(tramite):
    """Observaciones que el estudiante debe atender ahora, o None.

    Solo hay mientras la propuesta o el informe está en «Requiere modificación»;
    al reenviar, las marcas desaparecen y quedan en el historial.
    """
    from apps.seguimiento.models import HistorialEstado

    if tramite is None or not getattr(tramite, 'pk', None):
        return None
    if tramite.estado != EstadoTramite.REQUIERE_MODIFICACION:
        return None
    filtro = {tramite._meta.model_name: tramite}
    ultimo = (HistorialEstado.objects.filter(estado_nuevo=EstadoTramite.REQUIERE_MODIFICACION, **filtro)
              .select_related('usuario').order_by('-fecha_hora', '-pk').first())
    if not ultimo:
        return None
    lista = ultimo.observaciones_campos or []
    nombre = (ultimo.usuario.nombre or '').split()
    return {
        'general': ultimo.observacion,
        'autor': nombre[0] if nombre else 'Director',
        'fecha': ultimo.fecha_hora,
        'lista': lista,
        'campos': {o['clave']: o['texto'] for o in lista},
    }
