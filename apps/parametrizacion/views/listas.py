"""Parametrización · Listas desplegables (decisión D3 del PO)."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from apps.parametrizacion.permisos import ParametrizarRequeridoMixin, contexto_menu
from apps.seguimiento.models import Auditoria
from apps.usuarios.models import Estado

from ..forms.listas import NuevaListaForm, ValorOpcionForm
from ..listas import renombrar, usos
from ..models import ListaOpciones, OpcionLista


def _auditar(request, accion, tabla, registro, detalle, resultado='Éxito'):
    Auditoria.objects.create(
        usuario=request.user, accion=accion, tabla_afectada=tabla,
        id_registro_afectado=registro, detalle=detalle, resultado=resultado,
    )


def _volver(lista):
    return redirect(f"{reverse('parametrizacion:listas')}?lista={lista.clave}")


def _primer_error(form):
    return next(error for errores in form.errors.values() for error in errores)


class ListasView(ParametrizarRequeridoMixin, View):
    template_name = 'parametrizacion/parametrizacion/listas.html'

    def get(self, request):
        listas = list(ListaOpciones.objects.select_related('depende_de').order_by('nombre'))
        lista = next((x for x in listas if x.clave == request.GET.get('lista')), None)
        if lista is None and listas:
            lista = listas[0]
        opciones = []
        if lista is not None:
            opciones = list(lista.opciones.prefetch_related('padres').order_by('orden', 'id_opcion_lista'))
        return render(request, self.template_name, {
            **contexto_menu(request.user), 'seccion': 'listas',
            'listas': listas, 'lista': lista, 'opciones': opciones,
            'opciones_padre': (
                list(lista.depende_de.opciones.order_by('orden', 'id_opcion_lista'))
                if lista is not None and lista.depende_de else []
            ),
            'form_lista': NuevaListaForm(),
        })


class NuevaListaView(ParametrizarRequeridoMixin, View):
    def post(self, request):
        form = NuevaListaForm(request.POST)
        if not form.is_valid():
            messages.error(request, _primer_error(form))
            return redirect('parametrizacion:listas')
        lista = ListaOpciones.objects.create(
            clave=form.clave, nombre=form.cleaned_data['nombre'],
            depende_de=form.cleaned_data['depende_de'],
        )
        _auditar(request, 'Crear lista desplegable', 'lista_opciones', lista.pk,
                 f'{lista.nombre}' + (f' · depende de {lista.depende_de}' if lista.depende_de else ''))
        messages.success(request, f'Se creó la lista {lista.nombre}. Agrégale sus opciones.')
        return _volver(lista)


class NuevaOpcionView(ParametrizarRequeridoMixin, View):
    def post(self, request, pk):
        lista = get_object_or_404(ListaOpciones, pk=pk)
        form = ValorOpcionForm(request.POST, lista=lista)
        if not form.is_valid():
            messages.error(request, _primer_error(form))
            return _volver(lista)
        with transaction.atomic():
            ultima = lista.opciones.order_by('-orden').values_list('orden', flat=True).first() or 0
            opcion = OpcionLista.objects.create(lista=lista, valor=form.cleaned_data['valor'], orden=ultima + 1)
        _auditar(request, 'Agregar opción de lista', 'opcion_lista', opcion.pk, f'{lista.nombre}: {opcion.valor}')
        messages.success(request, f'Se agregó la opción {opcion.valor} a la lista {lista.nombre}.')
        return _volver(lista)


class OpcionBaseView(ParametrizarRequeridoMixin, View):
    def opcion(self, pk):
        return get_object_or_404(OpcionLista.objects.select_related('lista'), pk=pk)


class RenombrarOpcionView(OpcionBaseView):
    def post(self, request, pk):
        opcion = self.opcion(pk)
        form = ValorOpcionForm(request.POST, lista=opcion.lista, opcion=opcion)
        if not form.is_valid():
            messages.error(request, _primer_error(form))
            return _volver(opcion.lista)
        nuevo, anterior = form.cleaned_data['valor'], opcion.valor
        if nuevo == anterior:
            return _volver(opcion.lista)
        actualizadas = renombrar(opcion, nuevo)
        _auditar(request, 'Renombrar opción de lista', 'opcion_lista', opcion.pk,
                 f'{opcion.lista.nombre}: «{anterior}» → «{nuevo}» · {actualizadas} registro(s) actualizado(s)')
        messages.success(
            request,
            f'La opción “{anterior}” quedó como “{nuevo}”. Se actualizó en los trámites que ya la tenían.',
        )
        return _volver(opcion.lista)


class MoverOpcionView(OpcionBaseView):
    def post(self, request, pk):
        opcion = self.opcion(pk)
        with transaction.atomic():
            todas = list(opcion.lista.opciones.select_for_update().order_by('orden', 'id_opcion_lista'))
            i = next(n for n, o in enumerate(todas) if o.pk == opcion.pk)
            j = i - 1 if request.POST.get('direccion') == 'subir' else i + 1
            if 0 <= j < len(todas):
                todas[i], todas[j] = todas[j], todas[i]
                for orden, o in enumerate(todas, start=1):
                    if o.orden != orden:
                        o.orden = orden
                        o.save(update_fields=['orden'])
                _auditar(request, 'Ordenar opción de lista', 'opcion_lista', opcion.pk,
                         f'{opcion.lista.nombre}: «{opcion.valor}» queda en la posición {j + 1}')
        return _volver(opcion.lista)


class EstadoOpcionView(OpcionBaseView):
    def post(self, request, pk):
        opcion = self.opcion(pk)
        lista = opcion.lista
        with transaction.atomic():
            activas = list(lista.opciones.select_for_update().filter(estado=Estado.ACTIVO))
            if opcion.estado == Estado.ACTIVO:
                if len(activas) <= 1:
                    messages.error(request, f'{lista.nombre} debe tener por lo menos una opción activa.')
                    return _volver(lista)
                opcion.estado = Estado.INACTIVO
            else:
                opcion.estado = Estado.ACTIVO
            opcion.save(update_fields=['estado'])
        _auditar(request, 'Cambiar estado de opción de lista', 'opcion_lista', opcion.pk,
                 f'{lista.nombre}: «{opcion.valor}» queda {opcion.estado}')
        messages.success(request, f'La opción {opcion.valor} quedó {"activa" if opcion.estado == Estado.ACTIVO else "inactiva"}.')
        return _volver(lista)


class QuitarOpcionView(OpcionBaseView):
    def post(self, request, pk):
        opcion = self.opcion(pk)
        lista = opcion.lista
        en_uso = usos(opcion)
        if en_uso:
            messages.error(
                request,
                f'“{opcion.valor}” ya la usan {en_uso} trámite(s). No se puede quitar: '
                'inactívala para que no salga en los formularios nuevos.',
            )
            return _volver(lista)
        with transaction.atomic():
            if opcion.estado == Estado.ACTIVO and lista.opciones.filter(estado=Estado.ACTIVO).count() <= 1:
                messages.error(request, f'{lista.nombre} debe tener por lo menos una opción activa.')
                return _volver(lista)
            valor, registro = opcion.valor, opcion.pk
            opcion.delete()
        _auditar(request, 'Quitar opción de lista', 'opcion_lista', registro, f'{lista.nombre}: {valor}')
        messages.success(request, f'Se quitó la opción {valor} de la lista {lista.nombre}.')
        return _volver(lista)


class PadresOpcionView(OpcionBaseView):
    def post(self, request, pk):
        opcion = self.opcion(pk)
        lista = opcion.lista
        if lista.depende_de is None:
            return _volver(lista)
        padres = list(lista.depende_de.opciones.filter(pk__in=request.POST.getlist('padres')))
        opcion.padres.set(padres)
        texto = ', '.join(p.valor for p in padres) or 'todas'
        _auditar(request, 'Cambiar dependencia de opción', 'opcion_lista', opcion.pk,
                 f'{lista.nombre}: «{opcion.valor}» se muestra con {texto}')
        messages.success(request, f'La opción {opcion.valor} se muestra con: {texto}.')
        return _volver(lista)
