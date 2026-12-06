"""Parametrización · Formularios administrables (decisión D4 del PO)."""
from django.contrib import messages
from django.db import transaction
from django.db.models import Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views import View

from apps.parametrizacion.permisos import ParametrizarRequeridoMixin, contexto_menu
from apps.seguimiento.models import Auditoria
from apps.usuarios.models import Estado

from ..formularios import SECCIONES, campos_visibles_en_configuracion
from ..forms.formularios import CampoForm, nueva_clave
from ..listas import modelo_del_formulario
from ..models import CampoFormulario, FormularioAdministrable, ListaOpciones, TipoCampo

PANTALLA = {
    FormularioAdministrable.PROPUESTA: 'Mi propuesta',
    FormularioAdministrable.INFORME: 'Mi informe',
}
MSG_CAMPO_DEL_SISTEMA = 'Campo del sistema: no se puede quitar ni inactivar.'


def _formulario(valor):
    return valor if valor in FormularioAdministrable.values else FormularioAdministrable.PROPUESTA


def _volver(formulario):
    return redirect(f"{reverse('parametrizacion:formularios')}?formulario={formulario}")


def _auditar(request, accion, campo, detalle):
    Auditoria.objects.create(
        usuario=request.user, accion=accion, tabla_afectada='campo_formulario',
        id_registro_afectado=campo.pk, detalle=detalle, resultado='Éxito',
    )


def tramites_con_dato(campo):
    """Cuántas propuestas o informes ya tienen un valor en este campo."""
    modelo = modelo_del_formulario(campo.formulario)
    if not campo.columna:
        return modelo.objects.filter(datos_extra__has_key=campo.clave).count()
    vacio = Q(**{f'{campo.columna}__isnull': True})
    if modelo._meta.get_field(campo.columna).get_internal_type() in ('CharField', 'TextField'):
        vacio |= Q(**{campo.columna: ''})
    return modelo.objects.exclude(vacio).count()


class FormulariosView(ParametrizarRequeridoMixin, View):
    template_name = 'parametrizacion/parametrizacion/formularios.html'

    def get(self, request):
        formulario = _formulario(request.GET.get('formulario'))
        campos = campos_visibles_en_configuracion(formulario)
        filas = []
        for c in campos:
            hijas = list(
                ListaOpciones.objects.filter(depende_de=c.lista).values_list('nombre', flat=True)
            ) if c.tipo == TipoCampo.LISTA and c.lista_id else []
            filas.append({
                'campo': c, 'form': CampoForm(formulario=formulario, campo=c),
                'con_dato': tramites_con_dato(c), 'listas_hijas': hijas,
            })
        secciones = [
            (titulo, [f for f in filas if f['campo'].seccion == titulo])
            for titulo in SECCIONES[formulario]
        ]
        return render(request, self.template_name, {
            **contexto_menu(request.user), 'seccion': 'formularios',
            'formulario': formulario,
            'nombre_formulario': FormularioAdministrable(formulario).label,
            'pantalla': PANTALLA[formulario],
            'formularios': FormularioAdministrable.choices,
            'secciones': secciones,
            'form_nuevo': CampoForm(formulario=formulario),
            'listas_json': self._listas(),
        })

    def _listas(self):
        """Lo que la ventana muestra debajo de «¿De qué lista salen las opciones?»."""
        datos = {}
        for lista in ListaOpciones.objects.select_related('depende_de').prefetch_related('opciones', 'campos'):
            activas = [o.valor for o in lista.opciones.all() if o.estado == Estado.ACTIVO]
            datos[str(lista.pk)] = {
                'opciones': activas,
                'depende_de': lista.depende_de.nombre if lista.depende_de else '',
                'usan': [
                    f'{c.etiqueta} ({FormularioAdministrable(c.formulario).label})'
                    for c in lista.campos.all() if not c.eliminado
                ],
            }
        return datos


class CampoGuardarView(ParametrizarRequeridoMixin, View):
    def post(self, request, pk=None):
        campo = get_object_or_404(CampoFormulario, pk=pk, eliminado=False) if pk else None
        formulario = campo.formulario if campo else _formulario(request.POST.get('formulario'))
        form = CampoForm(request.POST, formulario=formulario, campo=campo)
        if not form.is_valid():
            messages.error(request, next(e for errores in form.errors.values() for e in errores))
            return _volver(formulario)
        datos = form.cleaned_data
        extra = ''
        with transaction.atomic():
            lista = datos['objeto_lista']
            if datos['nueva_lista']:
                clave = slugify(datos['etiqueta']).replace('-', '_')[:56] or 'lista'
                base, numero = clave, 2
                while ListaOpciones.objects.filter(clave=clave).exists():
                    clave = f'{base}_{numero}'
                    numero += 1
                lista = ListaOpciones.objects.create(clave=clave, nombre=datos['etiqueta'])
                extra = f' Se creó la lista {lista.nombre}: agrega sus opciones en Listas desplegables.'
            es_nuevo = campo is None
            if es_nuevo:
                campo = CampoFormulario(formulario=formulario, clave=nueva_clave(formulario, datos['etiqueta']))
            seccion_anterior = None if es_nuevo else campo.seccion
            campo.etiqueta = datos['etiqueta']
            campo.ayuda = datos['ayuda']
            campo.tipo = datos['tipo']
            campo.lista = lista if datos['tipo'] == TipoCampo.LISTA else None
            campo.seccion = datos['seccion']
            campo.obligatorio = datos['obligatorio']
            if es_nuevo or seccion_anterior != campo.seccion:
                ultimo = CampoFormulario.objects.filter(
                    formulario=formulario, seccion=campo.seccion,
                ).exclude(pk=campo.pk).aggregate(m=Max('orden'))['m'] or 0
                campo.orden = ultimo + 1
            campo.save()
        _auditar(request, 'Agregar campo de formulario' if es_nuevo else 'Editar campo de formulario', campo,
                 f'{formulario}: {campo.etiqueta} · {campo.get_tipo_display()}'
                 + (f' · lista {campo.lista}' if campo.lista else '')
                 + (' · obligatorio' if campo.obligatorio else ''))
        if es_nuevo:
            messages.success(request, f'Se agregó el campo {campo.etiqueta} al formulario de {FormularioAdministrable(formulario).label}.{extra}')
        else:
            messages.success(request, f'Se guardó el campo {campo.etiqueta}.{extra}')
        return _volver(formulario)


class CampoBaseView(ParametrizarRequeridoMixin, View):
    def campo(self, pk):
        return get_object_or_404(CampoFormulario, pk=pk, eliminado=False)


class CampoMoverView(CampoBaseView):
    def post(self, request, pk):
        campo = self.campo(pk)
        with transaction.atomic():
            hermanos = list(
                CampoFormulario.objects.select_for_update()
                .filter(formulario=campo.formulario, seccion=campo.seccion, eliminado=False)
                .order_by('orden', 'pk')
            )
            i = next(n for n, c in enumerate(hermanos) if c.pk == campo.pk)
            j = i - 1 if request.POST.get('direccion') == 'subir' else i + 1
            if 0 <= j < len(hermanos):
                hermanos[i], hermanos[j] = hermanos[j], hermanos[i]
                for orden, c in enumerate(hermanos, start=1):
                    if c.orden != orden:
                        c.orden = orden
                        c.save(update_fields=['orden'])
                _auditar(request, 'Ordenar campo de formulario', campo,
                         f'{campo.formulario}: «{campo.etiqueta}» queda en la posición {j + 1} de {campo.seccion}')
        return _volver(campo.formulario)


class CampoEstadoView(CampoBaseView):
    def post(self, request, pk):
        campo = self.campo(pk)
        if campo.fijo:
            messages.error(request, MSG_CAMPO_DEL_SISTEMA)
            return _volver(campo.formulario)
        campo.estado = Estado.INACTIVO if campo.estado == Estado.ACTIVO else Estado.ACTIVO
        campo.save(update_fields=['estado'])
        _auditar(request, 'Cambiar estado de campo de formulario', campo,
                 f'{campo.formulario}: «{campo.etiqueta}» queda {campo.estado}')
        messages.success(request, f'El campo {campo.etiqueta} quedó {"activo" if campo.estado == Estado.ACTIVO else "inactivo"}.')
        return _volver(campo.formulario)


class CampoObligatorioView(CampoBaseView):
    def post(self, request, pk):
        campo = self.campo(pk)
        if campo.fijo:
            messages.error(request, MSG_CAMPO_DEL_SISTEMA)
            return _volver(campo.formulario)
        campo.obligatorio = request.POST.get('obligatorio') == '1'
        campo.save(update_fields=['obligatorio'])
        _auditar(request, 'Cambiar obligatorio de campo de formulario', campo,
                 f'{campo.formulario}: «{campo.etiqueta}» {"obligatorio" if campo.obligatorio else "opcional"}')
        return _volver(campo.formulario)


class CampoQuitarView(CampoBaseView):
    def post(self, request, pk):
        campo = self.campo(pk)
        if campo.fijo:
            messages.error(request, MSG_CAMPO_DEL_SISTEMA)
            return _volver(campo.formulario)
        con_dato = tramites_con_dato(campo)
        if not con_dato and not campo.columna:
            detalle = f'{campo.formulario}: «{campo.etiqueta}» borrado (nadie tenía el dato)'
            _auditar(request, 'Quitar campo de formulario', campo, detalle)
            campo.delete()
        else:
            campo.eliminado = True
            campo.estado = Estado.INACTIVO
            campo.save(update_fields=['eliminado', 'estado'])
            _auditar(request, 'Quitar campo de formulario', campo,
                     f'{campo.formulario}: «{campo.etiqueta}» marcado eliminado; {con_dato} trámite(s) conservan el dato')
        messages.success(request, f'Se quitó el campo {campo.etiqueta} del formulario de {FormularioAdministrable(campo.formulario).label}.')
        return _volver(campo.formulario)
