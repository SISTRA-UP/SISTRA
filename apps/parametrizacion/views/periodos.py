"""SISTRA-11 · Periodo académico: vistas (solo Administrador)."""
from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from apps.seguimiento.models import Auditoria
from apps.parametrizacion.permisos import ParametrizarRequeridoMixin, contexto_menu
from apps.usuarios.models import Estado

from ..forms.periodos import PeriodoForm, mensaje_de_choque
from ..models import Carrera, EstadoPeriodo, PeriodoAcademico
from ..servicios import carreras_en_conflicto, carreras_sin_periodo_vigente


class PeriodosView(ParametrizarRequeridoMixin, View):
    def get(self, request):
        periodos = (
            PeriodoAcademico.objects.prefetch_related('carreras')
            .annotate(
                total_propuestas=Count('propuestas', distinct=True),
                total_informes=Count('informes', distinct=True),
            )
            .order_by('-fecha_inicio')
        )
        return render(request, 'parametrizacion/parametrizacion/periodos.html', {
            'periodos': periodos,
            'carreras_sin_periodo': carreras_sin_periodo_vigente(),
            **contexto_menu(request.user), 'seccion': 'periodos',
        })


class PeriodoFormView(ParametrizarRequeridoMixin, View):
    template_name = 'parametrizacion/parametrizacion/periodo_form.html'

    def get(self, request, pk=None):
        periodo = get_object_or_404(PeriodoAcademico, pk=pk) if pk else None
        return self._mostrar(request, PeriodoForm(periodo=periodo), periodo)

    def post(self, request, pk=None):
        periodo = get_object_or_404(PeriodoAcademico, pk=pk) if pk else None
        form = PeriodoForm(request.POST, periodo=periodo)
        if form.is_valid():
            datos = form.cleaned_data
            try:
                guardado = self._guardar(request, periodo, datos)
            except forms.ValidationError as choque:
                # Otro ADMO dejó vigente un periodo con las mismas carreras mientras tanto.
                form.add_error(None, choque)
            except IntegrityError:
                form.add_error(
                    None, 'No se pudo guardar el periodo. Revise el nombre y las fechas.'
                )
            else:
                messages.success(request, f'Periodo {guardado.nombre} guardado correctamente.')
                return redirect('parametrizacion:periodos')
            Auditoria.objects.create(
                usuario=request.user, accion='Guardar periodo académico',
                tabla_afectada='periodo_academico', detalle=datos['nombre'],
                resultado='Fallo',
            )
        return self._mostrar(request, form, periodo)

    def _guardar(self, request, periodo, datos):
        with transaction.atomic():
            if datos['estado'] == EstadoPeriodo.VIGENTE:
                # Se bloquean las carreras activas para que dos ADMO no dejen a la
                # vez dos periodos vigentes con la misma carrera, y se vuelve a mirar.
                list(Carrera.objects.select_for_update().filter(estado=Estado.ACTIVO))
                choques = carreras_en_conflicto(periodo, datos['aplica_todas'], datos['carreras'])
                if choques:
                    raise forms.ValidationError(mensaje_de_choque(choques))
            es_nuevo = periodo is None
            if es_nuevo:
                periodo = PeriodoAcademico()
            for campo in PeriodoForm.CAMPOS:
                setattr(periodo, campo, datos[campo])
            periodo.aplica_todas = datos['aplica_todas']
            periodo.save()
            periodo.carreras.set(datos['carreras'])
            alcance = 'todas las carreras' if periodo.aplica_todas else ', '.join(
                carrera.nombre for carrera in datos['carreras']
            )
            Auditoria.objects.create(
                usuario=request.user,
                accion='Crear periodo académico' if es_nuevo else 'Editar periodo académico',
                tabla_afectada='periodo_academico', id_registro_afectado=periodo.pk,
                detalle=f'{periodo.nombre} · {periodo.estado} · aplica a: {alcance}',
                resultado='Éxito',
            )
        return periodo

    def _mostrar(self, request, form, periodo):
        return render(request, self.template_name, {
            'form': form, 'periodo': periodo,
            **contexto_menu(request.user), 'seccion': 'periodos',
        })


class EliminarPeriodoView(ParametrizarRequeridoMixin, View):
    """Quita un periodo que nunca se usó (regla: no eliminar periodos utilizados).

    Si ya tiene propuestas o informes, la base lo protege (PROTECT) y se
    explica que se cierre en vez de quitarlo.
    """

    def post(self, request, pk):
        periodo = get_object_or_404(PeriodoAcademico, pk=pk)
        nombre = periodo.nombre
        try:
            with transaction.atomic():
                periodo.delete()
                Auditoria.objects.create(
                    usuario=request.user, accion='Eliminar periodo académico',
                    tabla_afectada='periodo_academico', id_registro_afectado=pk,
                    detalle=f'Periodo eliminado: {nombre}', resultado='Éxito',
                )
        except ProtectedError:
            Auditoria.objects.create(
                usuario=request.user, accion='Eliminar periodo académico',
                tabla_afectada='periodo_academico', id_registro_afectado=pk,
                detalle=f'{nombre}: tiene propuestas o informes registrados.', resultado='Fallo',
            )
            messages.error(
                request,
                f'No se puede quitar el periodo {nombre} porque ya tiene propuestas o informes. '
                'Puedes cerrarlo con el botón Editar.',
            )
        else:
            messages.success(request, f'Periodo {nombre} eliminado.')
        return redirect('parametrizacion:periodos')
