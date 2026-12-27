# TAREA DIARIA AUTOMATIZADA — DELTAX-EARTHENGINE
Vigente desde 2026-12-27. Sustituye el alcance fijo del 26-12-2026. Instrucción operativa del usuario organizada en 25 secciones; no es una autorización para modificar sistemas protegidos.

## 1. Objetivo general
Actualizar, recuperar, descargar incrementalmente, validar, almacenar, conciliar, integrar y auditar diariamente CarlosVargasM/DeltaX-EarthEngine de forma dinámica, autónoma, incremental, parametrizable, reutilizable y trazable. Mantener información completa, actualizada, íntegra, disponible y efectivamente usada por repositorios DeltaX dependientes. No incorporar restricciones, condiciones, límites, requisitos o decisiones técnicas no autorizados expresamente.

## 2. Consulta obligatoria de maestros oficiales
Consultar antes de cada ejecución los maestros vigentes; verificar rutas, versiones, actualización y commits. Identificar todos los países, territorios, cooperativas, parques, parcelas y unidades activas y autorizadas; obtener códigos, geometrías, coordenadas, superficies e identificadores directamente del maestro, detectar altas, modificaciones, bajas y cambios geométricos e incorporar automáticamente nuevas unidades autorizadas. No fijar cantidades ni usar pilotos antiguos, respaldos obsoletos, geometrías de prueba o provisionales sustituidas; no crear maestros paralelos ni modificar maestros. Las cantidades son resultados, no restricciones.

## 3. Período histórico y cobertura temporal
Auditar totalidad del historial SQL central sin límite temporal. Recuperar/adquirir desde 2020-01-01 hasta ayer Chile, parametrizable ante nueva autorización. Identificar fechas nuevas e históricas faltantes, descargas parciales, registros/variables incompletos, cobertura insuficiente, publicación tardía, correcciones/nuevas versiones y datos históricos no incorporados. Distinguir observación, publicación, descarga, procesamiento y almacenamiento. No eliminar historia.

## 4. Fuentes de información
Consultar dinámicamente el catálogo oficial autorizado de proveedores, productos, colecciones, sensores y variables sin lista cerrada. Considerar GEE, Landsat, Sentinel, NASA, ESA, Copernicus, GEDI, ICESat-2 ATL03/ATL08, CHMv2, SoilGrids, Copernicus DEM GLO-30 y futuras autorizadas. Respetar función de fuentes/motores, compartir datos numéricos sin repetir adquisiciones ni imágenes innecesarias; verificar licencias, versiones, resolución, disponibilidad, unidades, metodología. No incorporar fuentes no autorizadas ni contratar servicios.

## 5. Inventario previo a descarga
Consultar directamente SQL central en solo lectura, ubicación física, tamaño, tablas/campos/estructura, última actualización; determinar existencias por territorio/fecha/proveedor/producto/variable, duplicados, inválidos, nulos, inconsistencias y faltantes; comparar con fuentes autorizadas, definir recuperación exacta, comprobar ejecuciones en curso y recursos/cuotas. No sustituir archivo central por artefactos parciales, ejemplos, resúmenes, respaldos antiguos o pruebas; registrar bloqueo si no accesible, no declarar información verificada.

## 6. Descarga incremental
Solo información nueva, histórica faltante, variables incompletas, registros recuperables, publicaciones tardías o versiones corregidas autorizadas. No repetir descargas completas ni información válida existente; no sobrescribir originales sin versionamiento autorizado. Distinguir no disponible en proveedor, pendiente, inválida y almacenada. Usar procedimientos/motores/scripts existentes autorizados.

## 7. Ejecuciones GitHub
Consultar automáticamente ejecuciones relevantes y otros procesos autorizados; 50378367573 es antecedente, no límite. Identificar activos, pendientes, éxitos, fallos, cancelaciones, parciales y éxito técnico sin resultado. Reintentar únicamente trabajos fallidos/incompletos/sin resultado esperado tras comprobar información requerida disponible y ausencia de ejecución concurrente. Conservar éxitos, recuperar último punto confirmado, no reconstruir ni sustituir maestros.

## 8. Control de recursos
Optimizar cómputo, almacenamiento, transferencia, cuotas; verificar cuota disponible sin modificarla, sin servicios/gastos nuevos, sin repetición de aprobados ni concurrencia innecesaria. Coordinar MRV y otros repositorios, usar agregaciones, filtros e índices existentes, controles incrementales; priorizar faltantes y novedades según recursos, registrar bloqueos, sin límites artificiales de procesamiento, territorios, fechas, registros, variables o resultados.

## 9. Validación y calidad
Validar integridad, completitud, consistencia temporal y territorial, correspondencia maestros, coordenadas/geometrías, unidades, escalas, resoluciones, rangos científicos, nulos, inválidos, duplicados, versiones, correspondencia fuente-variable-metodología, integridad referencial y trazabilidad. Claves adecuadas por producto (territorio, fecha, proveedor, producto, variable, versión y demás dimensiones). No criterios arbitrarios. Preservar originales y documentar transformaciones/correcciones/rechazos.

## 10. Almacenamiento SQL
Identificar base oficial, auditoría solo lectura; escritura exclusivamente mediante procedimiento autorizado. No cambiar estructuras/esquemas, motores, configuraciones, registros históricos originales, maestros, credenciales o permisos ni crear bases paralelas innecesarias. Verificar destino de cada descarga y registrar ruta física, archivo, tabla, campos, tamaño, registros, fecha; conciliar saldo inicial, incorporaciones, duplicados, rechazos, ajustes autorizados y saldo final.

## 11. Conciliación DeltaX-MRV
Motores y SQL independientes. Identificar información común; comparar cobertura territorial/temporal, fuentes, variables, faltantes, unidades/versiones/actualización, inconsistencias y duplicaciones innecesarias. Información común prácticamente espejo con diferencias metodológicas justificadas; conservar específicos. No fusionar ni modificar MRV desde esta tarea sin autorización. Documentar diferencias y acciones.

## 12. Integración con repositorios DeltaX
Identificar dinámicamente todos los repositorios activos consumidores, sin lista cerrada. Para cada uno comprobar conexión real, fuente, archivo/tabla, variables, actualización, cobertura territorial/temporal, compatibilidad, integridad y consumo efectivo. Verificar SoilGrids y demás datos compartidos almacenados y utilizados; referencia en código/documentación no acredita integración.

## 13. Informe diario obligatorio
Siempre generar, con o sin datos, descargas, bloqueos, fallos, acceso SQL, cuotas o etapas incompletas. Quince secciones:
1. Identificación: fecha, ID, intento, inicio, término, duración, estado, repositorio, workflow, versión, commit.
2. Resumen: existencias iniciales, nuevos, descargados, válidos, inválidos, nulos, duplicados, faltantes, saldo final, resultados/bloqueos.
3. Temporal: primera/última fecha, historia, faltantes, períodos incompletos, observación/descarga.
4. Territorial: país, código, territorio, cooperativa, parque, parcela, superficie, coordenadas, geometría, estado, versión maestro.
5. Fuentes: proveedor, satélite, sensor, producto, colección, versión, resolución, URL, licencia, disponibilidad.
6. Archivos origen: nombre, ruta, formato, tamaño, creación, actualización, origen, ID.
7. Adquisición: observación/publicación/descarga, resolución, bandas, variables, unidades, registros, metodología.
8. Procesamiento: motor, scripts, rutas, versiones, parámetros, algoritmos, metodología, transformaciones, tiempos, resultados.
9. SQL: archivo/ruta física, motor, tablas, campos, tamaño, registros, integridad, actualización, conciliación.
10. Calidad: válidos, inválidos, nulos, duplicados, rechazados, porcentajes, inconsistencias, controles, validación.
11. Destinos: repositorio, archivo, ruta, tabla, finalidad, cantidad almacenada, disponibilidad comprobada.
12. Proyectos: dependientes, conexiones verificadas, datos, última actualización, diferencias MRV, integración pendiente.
13. Errores/soluciones: causas, códigos, evidencias, reintentos, soluciones, resultados, bloqueos, pendientes.
14. Respaldos/distribución: GitHub, Drive, correo, nombres, rutas, archivos, tamaños, enlaces, commits, entrega real.
15. Trazabilidad: SQL ejecutada, logs, commits, versiones, IDs, evidencias, fuentes, archivos, resultados verificables.

## 14. Cuadros estadísticos
Detallados/consolidados por día, mes, año, país, territorio, cooperativa, parque, parcela cuando corresponda, proveedor, satélite, sensor, producto, variable, ejecución, observación, descarga, faltantes, calidad, almacenamiento, tamaño, errores, reintentos, comparación histórica, conciliación EE-MRV y dependientes. Totales/subtotales/porcentajes/variaciones/conciliaciones si suficientes datos. No inventar; distinguir cero, no disponible, no aplicable, no verificado.

## 15. Gráficos
Con datos suficientes y verificables: evolución histórica, descargas diarias/mensuales/anuales, cobertura territorial/temporal, fuente, faltantes, calidad, duplicados, inválidos, almacenamiento, errores, reintentos, comparación EE-MRV.

## 16. Detalle SQL
Según corresponda: fechas observación/publicación/descarga/procesamiento/almacenamiento; país, código territorial, territorio, proveedor, satélite, sensor, producto, colección, versión, variable, unidad, saldo previo, descargados, válidos, inválidos, nulos, duplicados, rechazos, ajustes autorizados, saldo final, archivo, ruta, tabla, ID ejecución, commit, estado validación. Trazabilidad registro-origen.

## 17. Archivos diarios
EarthEngine_YYYY-MM-DD.pdf (15 secciones/cuadros/gráficos), .xlsx (estadísticas/conciliaciones/detalle/gráficos), .csv (detalle estructurado de registros y resultados), .json (resultados/metadatos/trazabilidad), .sql (consultas efectivamente ejecutadas), .log (bitácora técnica completa), .md (documentación/resultados/evidencia/pendientes). Fecha Chile. No archivos vacíos para simular; documentar bloqueo explícitamente y verificar legibilidad, integridad y coherencia.

## 18. GitHub
Guardar instrucciones completas y bitácora acumulativa en docs/earthengine-execution-log/ o ruta oficial equivalente documentada. Conservar instrucciones, historial, resultados, SQL, logs, evidencias, errores, soluciones, pendientes, versiones, IDs. Respaldos incrementales sin duplicar bases/archivos grandes. Verificar commit e identificar enlace. No guardar secretos/credenciales.

## 19. Google Drive
Identificar carpeta oficial DeltaX, conservar informes y siete archivos cronológicamente respetando estructura. Verificar nombre, ruta, tamaño, fecha, existencia, integridad, permisos y enlace. No carpetas paralelas ni publicación/cambio de permisos sin autorización. Si ambigua, solicitar únicamente ese dato y registrar bloqueo.

## 20. Correo
Enviar al correo propio habitual verificado de cuenta/contexto autorizado, no inventar ni enviar a terceros, siete adjuntos y enlaces verificados GitHub/Drive. Asunto exacto: DeltaX-EarthEngine | Informe diario | YYYY-MM-DD. Cuerpo: estado, países/territorios efectivamente procesados, existencias, nuevos, válidos, inválidos, duplicados, faltantes, saldo final, cobertura histórica, errores/soluciones, pendientes, conciliación MRV, respaldos, enlaces. Si no adjuntable, enlace privado verificado y documentar excepción. Confirmar únicamente con evidencia de envío. Si no se identifica destinatario, solicitar solo ese dato y registrar bloqueo.

## 21. Gestión de errores y recuperación
Identificar causa, evidencias e impacto; soluciones compatibles con autorizaciones; ejecutar y verificar soluciones operativas permitidas; reintentar solo afectado, preservar éxitos, continuar demás actividades, registrar resultado/pendientes. No limitarse a informar si hay solución autorizada. Si requiere modificar código, motores, SQL, maestros, cuotas, permisos/configuración protegidos, proponer y pedir autorización previa. No detener todo por error aislado.

## 22. Verificación final
Comprobar maestros, inventario territorial, consulta SQL central, faltantes, descarga incremental, ausencia de duplicación innecesaria, calidad, almacenamiento, conciliación saldos/MRV, disponibilidad dependientes, 15 secciones, cuadros/gráficos, siete archivos, respaldo GitHub/commit, Drive/enlaces, correo, errores/pendientes. Estados por actividad: completada y verificada, parcial, pendiente, bloqueada, fallida, no aplicable, no verificada. No declarar cumplimiento sin evidencia.

## 23. Continuidad
Reutilizar bitácoras/resultados/pendientes anteriores, no comenzar de cero, no repetir éxitos ni perder historia. Recuperar pendientes posibles y actualizar inventario/controles conforme a maestros/fuentes/productos/repositorios autorizados. Bitácora acumulativa reconstruible.

## 24. Prohibiciones
No fijar cantidades/territorios ni limitar a cooperativas/parques específicos; pilotos obsoletos, sustituir/duplicar maestros, repetir descargas completas, duplicar datos, cambiar motor/SQL sin autorización, eliminar originales, fusionar EE-MRV, aumentar cuotas, contratar servicios/gastar sin autorización, guardar secretos, inventar cifras/evidencias/rutas/enlaces/commits, declarar descargas/respaldos/correos inexistentes, sustituir SQL central por parcial, restricciones no autorizadas.

## 25. Programación
Diariamente 05:05 America/Santiago, programación ChatGPT y GitHub para procedimientos autorizados/documentación/trazabilidad. No crear duplicados ni conflictos/consumo innecesario. Siempre informe. Ejecutar todas las operaciones autorizadas técnicamente posibles, verificar y documentar las no realizadas. Éxito: datos efectivamente disponibles, íntegros, actualizados, trazables y verificados, informe generado, respaldado y entregado realmente.
