"""SISTRA-11 · Parametrización: tipos de rechazo (Estados del proceso).

Las «Etapas generales» se quitaron el 7/12/2026 (pedido del PO): nadie
registraba en qué etapa iba cada estudiante.
"""

from django.contrib import messages
from django.db import models, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from apps.seguimiento.models import Auditoria, HistorialEstado
from apps.parametrizacion.permisos import ParametrizarRequeridoMixin, contexto_menu

from ..forms.estados import TipoRechazoForm
from ..models import TipoRechazo, TramiteRechazo


def _tramite(valor):
    """El trámite pedido, o Propuesta si no es válido."""
    return valor if valor in TramiteRechazo.values else TramiteRechazo.PROPUESTA


def _volver(tramite):
    return redirect(f"{reverse('parametrizacion:estados')}?tramite={tramite}")


class EstadosView(ParametrizarRequeridoMixin, View):
    """Lista los tipos de rechazo."""

    template_name = 'parametrizacion/parametrizacion/estados.html'

    def get(self, request):
        # Pedido del PO (7/12/2026): un desplegable elige la lista que se ve y se
        # edita, la de propuesta o la de informe.
        tramite = _tramite(request.GET.get('tramite'))
        tipos_rechazo = TipoRechazo.objects.filter(tramite=tramite).order_by('orden', 'nombre')
        return render(request, self.template_name, {
            **contexto_menu(request.user),
            'seccion': 'estados',
            'tramite': tramite,
            'tramites': TramiteRechazo.choices,
            'tipos_rechazo': tipos_rechazo,
            'form_rechazo': TipoRechazoForm(),
        })


class CrearTipoRechazoView(ParametrizarRequeridoMixin, View):
    """Crea una nueva causal o tipo de rechazo."""

    def post(self, request):
        tramite = _tramite(request.POST.get('tramite'))
        form = TipoRechazoForm(request.POST, tramite=tramite)
        if form.is_valid():
            tipo = form.save(commit=False)
            ultimo = TipoRechazo.objects.filter(tramite=tramite).aggregate(m=models.Max('orden'))['m']
            tipo.orden = (ultimo or 0) + 1
            tipo.save()
            Auditoria.objects.create(
                usuario=request.user,
                accion='Crear tipo de rechazo',
                tabla_afectada='tipo_rechazo',
                id_registro_afectado=tipo.pk,
                detalle=f'Nombre: {tipo.nombre}, Trámite: {tipo.tramite}',
                resultado='Éxito',
            )
            messages.success(request, f'El tipo de rechazo {tipo.nombre} se creó correctamente.')
        else:
            errores = ' '.join(e for errs in form.errors.values() for e in errs)
            messages.error(request, f'No se pudo crear el tipo de rechazo: {errores}')
        return _volver(tramite)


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
            return _volver(tipo.tramite)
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
        nombre, tramite = tipo.nombre, tipo.tramite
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
        return _volver(tramite)


class MoverTipoRechazoView(ParametrizarRequeridoMixin, View):
    """Sube o baja una causal en el orden que ve el Director (D7)."""

    def post(self, request, pk):
        tipo = get_object_or_404(TipoRechazo, pk=pk)
        with transaction.atomic():
            todos = list(
                TipoRechazo.objects.select_for_update()
                .filter(tramite=tipo.tramite)
                .order_by('orden', 'nombre')
            )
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
                    detalle=f'«{tipo.nombre}» ({tipo.tramite}) queda en la posición {j + 1}', resultado='Éxito',
                )
        return _volver(tipo.tramite)
