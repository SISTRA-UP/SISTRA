from django.urls import path

from .views import alertas, documentos, estados, facultades_carreras, formularios, listas, parametrizacion, periodos

app_name = 'parametrizacion'

urlpatterns = [
    # Inicio validado por permiso; desde allí se abre el periodo académico.
    path('', parametrizacion.InicioView.as_view(), name='parametrizacion'),
    # Periodos
    path('periodos/', periodos.PeriodosView.as_view(), name='periodos'),
    path('periodos/nuevo/', periodos.PeriodoFormView.as_view(), name='periodo_nuevo'),
    path('periodos/<int:pk>/editar/', periodos.PeriodoFormView.as_view(), name='periodo_editar'),
    path('periodos/<int:pk>/eliminar/', periodos.EliminarPeriodoView.as_view(), name='periodo_eliminar'),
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
    path('estados/rechazos/<int:pk>/mover/', estados.MoverTipoRechazoView.as_view(), name='rechazo_mover'),
    # Formularios (D4)
    path('formularios/', formularios.FormulariosView.as_view(), name='formularios'),
    path('formularios/campos/nuevo/', formularios.CampoGuardarView.as_view(), name='campo_nuevo'),
    path('formularios/campos/<int:pk>/editar/', formularios.CampoGuardarView.as_view(), name='campo_editar'),
    path('formularios/campos/<int:pk>/mover/', formularios.CampoMoverView.as_view(), name='campo_mover'),
    path('formularios/campos/<int:pk>/estado/', formularios.CampoEstadoView.as_view(), name='campo_estado'),
    path('formularios/campos/<int:pk>/obligatorio/', formularios.CampoObligatorioView.as_view(), name='campo_obligatorio'),
    path('formularios/campos/<int:pk>/quitar/', formularios.CampoQuitarView.as_view(), name='campo_quitar'),
    # Listas desplegables (D3)
    path('listas/', listas.ListasView.as_view(), name='listas'),
    path('listas/nueva/', listas.NuevaListaView.as_view(), name='lista_nueva'),
    path('listas/<int:pk>/opciones/nueva/', listas.NuevaOpcionView.as_view(), name='opcion_nueva'),
    path('listas/opciones/<int:pk>/renombrar/', listas.RenombrarOpcionView.as_view(), name='opcion_renombrar'),
    path('listas/opciones/<int:pk>/mover/', listas.MoverOpcionView.as_view(), name='opcion_mover'),
    path('listas/opciones/<int:pk>/estado/', listas.EstadoOpcionView.as_view(), name='opcion_estado'),
    path('listas/opciones/<int:pk>/quitar/', listas.QuitarOpcionView.as_view(), name='opcion_quitar'),
    path('listas/opciones/<int:pk>/padres/', listas.PadresOpcionView.as_view(), name='opcion_padres'),
    # Documentos y formatos
    path('documentos/', documentos.DocumentosView.as_view(), name='documentos'),
    path('documentos/nueva/', documentos.CrearPlantillaView.as_view(), name='documentos_nueva'),
    path('documentos/csv-estudiantes/', documentos.DescargaPlantillaCsvEstudiantesView.as_view(), name='plantilla_csv_estudiantes'),
    path('documentos/propuesta-estudiante/', documentos.DescargaPlantillaPropuestaEstudianteView.as_view(), name='plantilla_propuesta_estudiante'),
    path('documentos/<int:pk>/editar/', documentos.EditarPlantillaView.as_view(), name='documentos_editar'),
    path('documentos/<int:pk>/version/', documentos.SubirVersionView.as_view(), name='documentos_version'),
    path('documentos/<int:pk>/descargar/', documentos.DescargaPlantillaView.as_view(), name='documentos_descargar'),
]
