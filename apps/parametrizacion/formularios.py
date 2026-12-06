"""Formularios administrables de la propuesta y el informe (decisión D4 del PO).

Los campos salen de la tabla `campo_formulario`. Los del BRD se guardan en su
columna de siempre (así los reportes y los datos viejos no cambian) y los que
agregue el ADMO, en `datos_extra[clave]`.

`FormularioAdministrableMixin` se mezcla con el ModelForm de la propuesta y
el del informe: arma los campos, los valida y pasa los valores a la instancia.
"""

import re
from datetime import date
from decimal import Decimal

from django import forms
from django.core.validators import MaxLengthValidator
from django.utils import timezone

from apps.usuarios.models import Estado

from .models import CampoFormulario, FormularioAdministrable, OpcionLista, TipoCampo

SECCIONES = {
    FormularioAdministrable.PROPUESTA: (
        'Información general',
        'Ubicación y población',
        'Formulación y diagnóstico',
        'Metodología e impacto',
    ),
    FormularioAdministrable.INFORME: ('Formulario de informe',),
}

MAXIMO_TEXTO = 200
MAXIMO_TEXTO_LARGO = 20000

MSG_COMPLETA = 'Completa este campo.'
MSG_MAXIMO_TEXTO = 'Máximo 200 caracteres.'
MSG_MAXIMO_TEXTO_LARGO = 'Máximo 20.000 caracteres.'
MSG_OPCION_DE_LA_LISTA = 'Selecciona una opción de la lista.'
MSG_FECHA_PASADA = 'La fecha no puede ser anterior a hoy.'
MSG_SIN_HTML = 'No uses HTML ni scripts en el texto.'
AYUDA_FECHA = 'No se pueden escoger fechas que ya pasaron.'

_ETIQUETA_HTML = re.compile(r'<[^>]*>|[<>]')

# Qué tipos admite cada columna del BRD: la columna de la base de datos manda.
_SOLO_TEXTO = {'titulo'}
_SOLO_FECHA = {'fecha_inicio', 'fecha_fin'}
_TEXTO_O_LISTA = {'entidad', 'sector_entidad', 'unidad_regional'}

# Guías dentro de los campos de texto del BRD (no son la ayuda del ADMO).
PLACEHOLDERS = {
    'titulo': 'Título claro y descriptivo del proyecto',
    'entidad': 'Nombre de la entidad, institución u organización',
    'poblacion_beneficiada': 'Cantidad y perfil de los beneficiarios',
    'identificacion_poblacion': 'Características sociodemográficas de la población',
    'resena_historica': 'Antecedentes, origen y trayectoria institucional',
    'identificacion_necesidad': 'Planteamiento y descripción del problema o necesidad identificada',
    'justificacion': 'Por qué y para qué se realiza la intervención social',
    'objetivos': 'Objetivo general y objetivos específicos del Trabajo Social',
    'referente_teorico': 'Fundamentos teóricos, legales o conceptuales que sustentan la propuesta',
    'propuesta_social': 'Metodología, fases, estrategias y actividades planificadas',
    'impacto_social': 'Transformaciones, beneficios o cambios esperados en la comunidad',
    'resultados': 'Describa los resultados obtenidos...',
    'conclusiones': 'Escriba las conclusiones...',
    'recomendaciones': 'Incluya recomendaciones...',
}


def tipos_permitidos(campo):
    """Los tipos que puede tener el campo según la columna donde se guarda."""
    if campo.fijo or campo.columna in _SOLO_TEXTO:
        return [TipoCampo.TEXTO]
    if campo.columna in _SOLO_FECHA:
        return [TipoCampo.FECHA]
    if campo.columna in _TEXTO_O_LISTA:
        return [TipoCampo.TEXTO, TipoCampo.LISTA]
    if campo.columna:
        return [TipoCampo.TEXTO, TipoCampo.TEXTO_LARGO, TipoCampo.LISTA]
    return list(TipoCampo)


def campos_activos(formulario):
    """Los campos que ve el estudiante, por sección y orden."""
    secciones = SECCIONES[formulario]
    campos = CampoFormulario.objects.filter(
        formulario=formulario, estado=Estado.ACTIVO, eliminado=False,
    ).select_related('lista', 'lista__depende_de')
    return sorted(
        campos,
        key=lambda c: (secciones.index(c.seccion) if c.seccion in secciones else len(secciones), c.orden, c.pk),
    )


def campos_visibles_en_configuracion(formulario):
    """Activos e inactivos (no eliminados), para la pantalla del ADMO."""
    secciones = SECCIONES[formulario]
    campos = CampoFormulario.objects.filter(formulario=formulario, eliminado=False).select_related('lista')
    return sorted(
        campos,
        key=lambda c: (secciones.index(c.seccion) if c.seccion in secciones else len(secciones), c.orden, c.pk),
    )


def leer_valor(instancia, campo):
    """El valor guardado de un campo en la propuesta o el informe."""
    if instancia is None:
        return None
    if campo.columna:
        return getattr(instancia, campo.columna, None)
    return (instancia.datos_extra or {}).get(campo.clave)


def _a_json(valor):
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return format(valor.normalize(), 'f')
    return valor


def _de_json(campo, valor):
    if campo.tipo == TipoCampo.FECHA and isinstance(valor, str) and valor:
        try:
            return date.fromisoformat(valor)
        except ValueError:
            return None
    return valor


def esta_lleno(campo, valor):
    if valor is None:
        return False
    texto = str(valor).strip()
    if not texto:
        return False
    if campo.minimo_caracteres and campo.tipo in (TipoCampo.TEXTO, TipoCampo.TEXTO_LARGO):
        return len(texto) >= campo.minimo_caracteres
    return True


def avance(instancia, formulario, datos=None):
    """Porcentaje de obligatorios activos completos (0-100)."""
    obligatorios = [c for c in campos_activos(formulario) if c.obligatorio]
    if not obligatorios:
        return 100
    llenos = sum(
        1 for c in obligatorios
        if esta_lleno(c, datos.get(c.clave) if datos is not None else _de_json(c, leer_valor(instancia, c)))
    )
    return round(100 * llenos / len(obligatorios))


def opciones_de_lista(lista, valor_padre=None, filtrar=False):
    """Valores activos de la lista; con `filtrar`, solo los que salen con `valor_padre`."""
    opciones = OpcionLista.objects.filter(lista=lista, estado=Estado.ACTIVO).prefetch_related('padres')
    valores = []
    for opcion in opciones.order_by('orden', 'id_opcion_lista'):
        padres = [p.valor for p in opcion.padres.all()]
        if not filtrar or not padres or valor_padre in padres:
            valores.append((opcion.valor, padres))
    return valores


class FormularioAdministrableMixin:
    """Se mezcla con un ModelForm cuyo `Meta.fields` está vacío."""

    nombre_formulario = None

    def armar_campos(self, bloqueado=False):
        self.config = campos_activos(self.nombre_formulario)
        self.config_por_clave = {c.clave: c for c in self.config}
        # El campo padre de cada lista dependiente, solo si está activo en este formulario.
        por_lista = {c.lista_id: c for c in self.config if c.tipo == TipoCampo.LISTA}
        self.padre_de = {}
        for c in self.config:
            if c.tipo == TipoCampo.LISTA and c.lista.depende_de_id in por_lista:
                self.padre_de[c.clave] = por_lista[c.lista.depende_de_id]
        self.mapa_listas = {}
        hoy = timezone.localdate()
        for c in self.config:
            guardado = self.valor_guardado(c)
            self.fields[c.clave] = self._campo_django(c, guardado, hoy)
            if c.clave not in self.initial and guardado not in (None, ''):
                self.initial[c.clave] = guardado
            self.fields[c.clave].required = False
            self.fields[c.clave].es_obligatorio_envio = c.obligatorio
            self.fields[c.clave].config = c
            if c.obligatorio:
                self.fields[c.clave].widget.attrs['data-required'] = 'true'
            if c.minimo_caracteres:
                self.fields[c.clave].widget.attrs['data-minimo'] = c.minimo_caracteres
            if bloqueado:
                self.fields[c.clave].disabled = True

    def valor_guardado(self, campo):
        if not (self.instance and self.instance.pk):
            return None
        return _de_json(campo, leer_valor(self.instance, campo))

    @staticmethod
    def _ayuda_dentro(c):
        """La ayuda del ADMO va dentro del cuadro (como los campos de siempre) en texto y número.

        Fecha y lista no muestran texto dentro: ahí la ayuda sigue debajo.
        """
        return bool(c.ayuda) and c.clave not in PLACEHOLDERS and c.tipo in (
            TipoCampo.TEXTO, TipoCampo.TEXTO_LARGO, TipoCampo.NUMERO,
        )

    def _campo_django(self, c, guardado, hoy):
        attrs = {'class': 'form-control'}
        if c.clave in PLACEHOLDERS:
            attrs['placeholder'] = PLACEHOLDERS[c.clave]
        elif self._ayuda_dentro(c):
            attrs['placeholder'] = c.ayuda
        if c.tipo == TipoCampo.TEXTO:
            attrs['maxlength'] = MAXIMO_TEXTO
            return forms.CharField(
                label=c.etiqueta, max_length=MAXIMO_TEXTO, widget=forms.TextInput(attrs=attrs),
                error_messages={'max_length': MSG_MAXIMO_TEXTO},
            )
        if c.tipo == TipoCampo.TEXTO_LARGO:
            attrs.update({'rows': 4, 'maxlength': MAXIMO_TEXTO_LARGO})
            campo = forms.CharField(
                label=c.etiqueta, max_length=MAXIMO_TEXTO_LARGO, widget=forms.Textarea(attrs=attrs),
                error_messages={'max_length': MSG_MAXIMO_TEXTO_LARGO},
            )
            campo.validators.append(MaxLengthValidator(MAXIMO_TEXTO_LARGO, message=MSG_MAXIMO_TEXTO_LARGO))
            return campo
        if c.tipo == TipoCampo.FECHA:
            # D1: no se escogen días que ya pasaron, salvo la fecha ya guardada.
            minimo = min(hoy, guardado) if isinstance(guardado, date) else hoy
            attrs.update({'type': 'date', 'min': minimo.isoformat()})
            return forms.DateField(label=c.etiqueta, widget=forms.DateInput(format='%Y-%m-%d', attrs=attrs))
        if c.tipo == TipoCampo.NUMERO:
            attrs['step'] = 'any'
            return forms.DecimalField(
                label=c.etiqueta, max_digits=15, decimal_places=4, widget=forms.NumberInput(attrs=attrs),
            )
        # Lista: todas sus opciones activas; el JavaScript filtra las que dependen de otra.
        padre = self.padre_de.get(c.clave)
        opciones = opciones_de_lista(c.lista)
        self.mapa_listas[c.clave] = {
            'depende_de': padre.clave if padre else None,
            'opciones': [{'valor': v, 'padres': p} for v, p in opciones],
        }
        choices = [('', 'Selecciona una opción')] + [(v, v) for v, _ in opciones]
        if guardado and guardado not in dict(choices):
            choices.append((guardado, f'{guardado} (valor anterior)'))
        attrs = {'class': 'form-select', 'data-lista': c.clave}
        if padre:
            attrs['data-depende-de'] = padre.clave
        return forms.CharField(label=c.etiqueta, widget=forms.Select(attrs=attrs, choices=choices))

    def ayuda_de(self, c):
        """La ayuda del ADMO o, si no hay, la del sistema (la que ya va dentro del cuadro no se repite)."""
        if self._ayuda_dentro(c):
            return f'Mínimo {c.minimo_caracteres} caracteres.' if c.minimo_caracteres else ''
        if c.ayuda:
            return c.ayuda
        if c.tipo == TipoCampo.FECHA:
            return AYUDA_FECHA
        padre = self.padre_de.get(c.clave)
        if padre:
            return f'Las opciones dependen de {padre.etiqueta}.'
        if c.minimo_caracteres:
            return f'Mínimo {c.minimo_caracteres} caracteres.'
        return ''

    def validar_campos(self, cleaned, enviar, mensaje_vacio=MSG_COMPLETA):
        """Listas, fechas, HTML y, al enviar, obligatorios y mínimos. Devuelve los que faltan."""
        hoy = timezone.localdate()
        faltantes = []
        for c in self.config:
            if c.clave in self.errors:
                continue
            valor = cleaned.get(c.clave)
            guardado = self.valor_guardado(c)
            if isinstance(valor, str) and _ETIQUETA_HTML.search(valor):
                self.add_error(c.clave, MSG_SIN_HTML)
                continue
            if c.tipo == TipoCampo.LISTA and valor and valor != guardado:
                padre = self.padre_de.get(c.clave)
                valor_padre = (cleaned.get(padre.clave) or None) if padre else None
                validos = [v for v, _ in opciones_de_lista(c.lista, valor_padre, filtrar=bool(valor_padre))]
                if valor not in validos:
                    self.add_error(c.clave, MSG_OPCION_DE_LA_LISTA)
                    continue
            if c.tipo == TipoCampo.FECHA and valor and valor < hoy and valor != guardado:
                self.add_error(c.clave, MSG_FECHA_PASADA)
                continue
            if enviar and c.obligatorio and not esta_lleno(c, valor):
                if c.minimo_caracteres and str(valor or '').strip():
                    self.add_error(c.clave, f'Completa este campo (mínimo {c.minimo_caracteres} caracteres).')
                else:
                    self.add_error(c.clave, mensaje_vacio)
                faltantes.append(c.etiqueta)
        return faltantes

    def pasar_a_la_instancia(self):
        """Cada valor a su columna o a datos_extra[clave]. Los inactivos no se tocan."""
        datos_extra = dict(self.instance.datos_extra or {})
        for c in self.config:
            if c.clave not in self.cleaned_data:
                continue
            valor = self.cleaned_data[c.clave]
            if c.columna:
                if valor in (None, ''):
                    # Las columnas de texto no admiten NULL; las de fecha y el sector sí.
                    valor = None if self.instance._meta.get_field(c.columna).null else ''
                setattr(self.instance, c.columna, valor)
            elif valor in (None, ''):
                datos_extra.pop(c.clave, None)
            else:
                datos_extra[c.clave] = _a_json(valor)
        self.instance.datos_extra = datos_extra

    def _post_clean(self):
        super()._post_clean()
        if not self.errors:
            self.pasar_a_la_instancia()

    def secciones(self):
        """[(número, título, [campos visibles])] sin las secciones vacías; la numeración sigue."""
        resultado = []
        for titulo in SECCIONES[self.nombre_formulario]:
            campos = [self[c.clave] for c in self.config if c.seccion == titulo]
            if campos:
                resultado.append((len(resultado) + 1, titulo, campos))
        return resultado

    def calcular_avance(self):
        datos = self.cleaned_data if getattr(self, 'cleaned_data', None) else None
        if datos is None and self.initial and not (self.instance and self.instance.pk):
            datos = self.initial
        if datos is None and self.initial and self.instance and self.instance.pk:
            datos = {c.clave: self.initial.get(c.clave, self.valor_guardado(c)) for c in self.config}
        return avance(self.instance, self.nombre_formulario, datos)


def campos_para_mostrar(instancia, formulario):
    """[{etiqueta, valor, largo, tipo}] de los campos activos, en orden (D4).

    Para el detalle del Director, el PDF y lo que ve el estudiante: las fechas
    en dd/mm/aaaa y lo vacío como «—».
    """
    filas = []
    for campo in campos_activos(formulario):
        valor = _de_json(campo, leer_valor(instancia, campo))
        if isinstance(valor, date):
            texto = valor.strftime('%d/%m/%Y')
        else:
            texto = str(valor).strip() if valor not in (None, '') else ''
        filas.append({
            'clave': campo.clave,
            'etiqueta': campo.etiqueta,
            'valor': texto or '—',
            'largo': campo.tipo == TipoCampo.TEXTO_LARGO,
            'tipo': campo.tipo,
        })
    return filas
