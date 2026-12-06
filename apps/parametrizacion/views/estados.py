"""SISTRA-11 · Parametrización: vistas de estados del proceso (actividades y tipos de rechazo)."""

from django.contrib import messages
from django.db import models, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from apps.seguimiento.models import Auditoria, HistorialEstado
from apps.parametrizacion.permisos import ParametrizarRequeridoMixin, contexto_menu

from ..forms.estados import ActividadForm, TipoRechazoForm
from ..models import Actividad, TipoRechazo


class EstadosView(ParametrizarRequeridoMixin, View):
    """Lista las etapas generales (actividades/estados) y los tipos de rechazo."""

    template_name = 'parametrizacion/parametrizacion/estados.html'

    def get(self, request):
        actividades = Actividad.objects.order_by('orden')
        tipos_rechazo = TipoRechazo.objects.order_by('orden', 'nombre')
        return render(request, self.template_name, {
            **contexto_menu(request.user),
            'seccion': 'estados',
            'actividades': actividades,
            'tipos_rechazo': tipos_rechazo,
            'form_actividad': ActividadForm(),
            'form_rechazo': TipoRechazoForm(),
        })


class CrearActividadView(ParametrizarRequeridoMixin, View):
    """Crea una nueva etapa (actividad) del proceso."""

    def post(self, request):
        form = ActividadForm(request.POST)
        if form.is_valid():
            actividad = form.save()
            Auditoria.objects.create(
                usuario=request.user,
                accion='Crear etapa del proceso',
                tabla_afectada='actividad',
                id_registro_afectado=actividad.pk,
                detalle=f'Nombre: {actividad.nombre}, Orden: {actividad.orden}, Obligatoria: {actividad.obligatoria}',
                resultado='Éxito',
            )
            messages.success(request, f'La etapa {actividad.nombre} se creó correctamente.')
        else:
            errores = ' '.join(e for errs in form.errors.values() for e in errs)
            messages.error(request, f'No se pudo crear la etapa: {errores}')
        return redirect('parametrizacion:estados')


class EditarActividadView(ParametrizarRequeridoMixin, View):
    """Edita una etapa (actividad) existente."""

    template_name = 'parametrizacion/parametrizacion/actividad_editar.html'

    def get(self, request, pk):
        actividad = get_object_or_404(Actividad, pk=pk)
        form = ActividadForm(instance=actividad)
        return render(request, self.template_name, {
            **contexto_menu(request.user),
            'seccion': 'estados',
            'actividad': actividad,
            'form': form,
        })

    def post(self, request, pk):
        actividad = get_object_or_404(Actividad, pk=pk)
        form = ActividadForm(request.POST, instance=actividad)
        if form.is_valid():
            actividad = form.save()
            Auditoria.objects.create(
                usuario=request.user,
                accion='Editar etapa del proceso',
                tabla_afectada='actividad',
                id_registro_afectado=actividad.pk,
                detalle=f'Nombre: {actividad.nombre}, Orden: {actividad.orden}, Estado: {actividad.estado}',
                resultado='Éxito',
            )
            messages.success(request, f'La etapa {actividad.nombre} se actualizó correctamente.')
            return redirect('parametrizacion:estados')
        return render(request, self.template_name, {
            **contexto_menu(request.user),
            'seccion': 'estados',
            'actividad': actividad,
            'form': form,
        })


class EliminarActividadView(ParametrizarRequeridoMixin, View):
    """Elimina una etapa del proceso."""

    def post(self, request, pk):
        actividad = get_object_or_404(Actividad, pk=pk)
        nombre = actividad.nombre
        try:
            actividad.delete()
            Auditoria.objects.create(
                usuario=request.user,
                accion='Eliminar etapa del proceso',
                tabla_afectada='actividad',
                id_registro_afectado=pk,
                detalle=f'Etapa eliminada: {nombre}',
                resultado='Éxito',
            )
            messages.success(request, f'La etapa {nombre} se eliminó correctamente.')
        except models.ProtectedError:
            messages.error(
                request,
                f'No se puede eliminar la etapa {nombre} porque tiene registros asociados. '
                'Puede cambiar su estado a Inactivo desde Editar.'
            )
        return redirect('parametrizacion:estados')


class CrearTipoRechazoView(ParametrizarRequeridoMixin, View):
    """Crea una nueva causal o tipo de rechazo."""

    def post(self, request):
        form = TipoRechazoForm(request.POST)
        if form.is_valid():
            tipo = form.save(commit=False)
            ultimo = TipoRechazo.objects.aggregate(m=models.Max('orden'))['m']
            tipo.orden = (ultimo or 0) + 1
            tipo.save()
            Auditoria.objects.create(
                usuario=request.user,
                accion='Crear tipo de rechazo',
                tabla_afectada='tipo_rechazo',
                id_registro_afectado=tipo.pk,
                detalle=f'Nombre: {tipo.nombre}',
                resultado='Éxito',
            )
            messages.success(request, f'El tipo de rechazo {tipo.nombre} se creó correctamente.')
        else:
            errores = ' '.join(e for errs in form.errors.values() for e in errs)
            messages.error(request, f'No se pudo crear el tipo de rechazo: {errores}')
        return redirect('parametrizacion:estados')


class EditarTipoRechazoView(ParametrizarRequeridoMixin, View):
    """Edita un tipo de rechazo existente."""

    template_name = 'parametrizacion/parametrizacion/tipo_rechazo_editar.html'

    def get(self, request, pk):
        tipo = get_object_or_404(TipoRechazo, pk=pk)
        form = TipoRechazoForm(instance=tipo)
        return render(request, self.template_name, {
            **contexto_menu(request.user),
            'seccion': 'estados',
            'tipo': tipo,
            'form': form,
        })

    def post(self, request, pk):
        tipo = get_object_or_404(TipoRechazo, pk=pk)
        form = TipoRechazoForm(request.POST, instance=tipo)
        if form.is_valid():
            tipo = form.save()
            Auditoria.objects.create(
                usuario=request.user,
                accion='Editar tipo de rechazo',
                tabla_afectada='tipo_rechazo',
                id_registro_afectado=tipo.pk,
                detalle=f'Nombre: {tipo.nombre}, Estado: {tipo.estado}',
                resultado='Éxito',
            )
            messages.success(request, f'El tipo de rechazo {tipo.nombre} se actualizó correctamente.')
            return redirect('parametrizacion:estados')
        return render(request, self.template_name, {
            **contexto_menu(request.user),
            'seccion': 'estados',
            'tipo': tipo,
            'form': form,
        })


class EliminarTipoRechazoView(ParametrizarRequeridoMixin, View):
    """Elimina una causal o tipo de rechazo."""

    def post(self, request, pk):
        tipo = get_object_or_404(TipoRechazo, pk=pk)
        nombre = tipo.nombre
        try:
            tipo.delete()
            Auditoria.objects.create(
                usuario=request.user,
                accion='Eliminar tipo de rechazo',
                tabla_afectada='tipo_rechazo',
                id_registro_afectado=pk,
                detalle=f'Tipo de rechazo eliminado: {nombre}',
                resultado='Éxito',
            )
            messages.success(request, f'El tipo de rechazo {nombre} se eliminó correctamente.')
        except models.ProtectedError:
            usos = HistorialEstado.objects.filter(tipo_rechazo=tipo).count()
            messages.error(
                request,
                f'“{nombre}” ya se usó en {usos} decisiones. No se puede quitar: '
                'inactívalo para que no salga al rechazar.',
            )
        return redirect('parametrizacion:estados')


class MoverTipoRechazoView(ParametrizarRequeridoMixin, View):
    """Sube o baja una causal en el orden que ve el Director (D7)."""

    def post(self, request, pk):
        tipo = get_object_or_404(TipoRechazo, pk=pk)
        with transaction.atomic():
            todos = list(TipoRechazo.objects.select_for_update().order_by('orden', 'nombre'))
            i = next(n for n, t in enumerate(todos) if t.pk == tipo.pk)
            j = i - 1 if request.POST.get('direccion') == 'subir' else i + 1
            if 0 <= j < len(todos):
                todos[i], todos[j] = todos[j], todos[i]
                for orden, t in enumerate(todos, start=1):
                    if t.orden != orden:
                        t.orden = orden
                        t.save(update_fields=['orden'])
                Auditoria.objects.create(
                    usuario=request.user, accion='Ordenar tipo de rechazo',
                    tabla_afectada='tipo_rechazo', id_registro_afectado=tipo.pk,
                    detalle=f'«{tipo.nombre}» queda en la posición {j + 1}', resultado='Éxito',
                )
        return redirect('parametrizacion:estados')
