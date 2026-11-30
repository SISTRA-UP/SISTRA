from django.urls import path
from django.views.generic.base import RedirectView

from .views import alertas, documentos, estados, facultades_carreras, periodos

app_name = 'parametrizacion'

urlpatterns = [
    # El acceso principal a Parametrización abre el periodo académico.
    path('', RedirectView.as_view(pattern_name='parametrizacion:periodos', permanent=False), name='parametrizacion'),
    # Periodos
    path('periodos/', periodos.PeriodosView.as_view(), name='periodos'),
    path('periodos/nuevo/', periodos.PeriodoFormView.as_view(), name='periodo_nuevo'),
    path('periodos/<int:pk>/editar/', periodos.PeriodoFormView.as_view(), name='periodo_editar'),
    # Facultades y carreras
    path('facultades-carreras/', facultades_carreras.FacultadesCarrerasView.as_view(), name='facultades_carreras'),
    path('facultades/nueva/', facultades_carreras.FacultadFormView.as_view(), name='facultad_nueva'),
    path('facultades/<int:pk>/editar/', facultades_carreras.FacultadFormView.as_view(), name='facultad_editar'),
    path('carreras/nueva/', facultades_carreras.CarreraFormView.as_view(), name='carrera_nueva'),
    path('carreras/<int:pk>/editar/', facultades_carreras.CarreraFormView.as_view(), name='carrera_editar'),
    # Alertas
    path('alertas/', alertas.AlertasView.as_view(), name='alertas'),
    # Estados del proceso
    path('estados/', estados.EstadosView.as_view(), name='estados'),
    path('estados/actividades/nueva/', estados.CrearActividadView.as_view(), name='actividad_nueva'),
    path('estados/actividades/<int:pk>/editar/', estados.EditarActividadView.as_view(), name='actividad_editar'),
    path('estados/actividades/<int:pk>/eliminar/', estados.EliminarActividadView.as_view(), name='actividad_eliminar'),
    path('estados/rechazos/nuevo/', estados.CrearTipoRechazoView.as_view(), name='rechazo_nuevo'),
    path('estados/rechazos/<int:pk>/editar/', estados.EditarTipoRechazoView.as_view(), name='rechazo_editar'),
    path('estados/rechazos/<int:pk>/eliminar/', estados.EliminarTipoRechazoView.as_view(), name='rechazo_eliminar'),
    # Documentos y formatos
    path('documentos/', documentos.DocumentosView.as_view(), name='documentos'),
    path('documentos/nueva/', documentos.CrearPlantillaView.as_view(), name='documentos_nueva'),
    path('documentos/csv-estudiantes/', documentos.DescargaPlantillaCsvEstudiantesView.as_view(), name='plantilla_csv_estudiantes'),
    path('documentos/propuesta-estudiante/', documentos.DescargaPlantillaPropuestaEstudianteView.as_view(), name='plantilla_propuesta_estudiante'),
    path('documentos/<int:pk>/editar/', documentos.EditarPlantillaView.as_view(), name='documentos_editar'),
    path('documentos/<int:pk>/version/', documentos.SubirVersionView.as_view(), name='documentos_version'),
    path('documentos/<int:pk>/descargar/', documentos.DescargaPlantillaView.as_view(), name='documentos_descargar'),
]
