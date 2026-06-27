# Índice de Desarrollo Institucional para el Crecimiento Económico

Herramienta desarrollada para el Trabajo Fin de Grado sobre la construcción de un índice de desarrollo institucional orientado al crecimiento económico sostenido.

El proyecto calcula seis pilares institucionales:

* Centralización del poder.
* Pluralismo político.
* Libertad de expresión.
* Incentivos económicos.
* Competencia de mercados.
* Control sobre el poder del líder y de las élites.

## Estructura

```text
src/        Código de descarga, preparación de datos y cálculo de pilares.
data/       Datos brutos y procesados generados localmente.
outputs/    Resultados generados por la herramienta.
```

Los datos brutos y procesados no se incluyen en el repositorio. Sí se incluye el libro final `outputs/tablas_memoria_pilares.xlsx`, empleado como apoyo para los resultados presentados en la memoria.

## Instalación

Desde la carpeta raíz del proyecto:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configuración

Para utilizar los datos de ACLED, crea un archivo `.env` en la raíz del proyecto con tus credenciales:

```text
ACLED_USERNAME=tu_usuario
ACLED_PASSWORD=tu_contraseña
```

El archivo `.env` no se publica en el repositorio.

## Ejecución

Una vez descargados y preparados los datos necesarios, la tabla final puede generarse con:

```powershell
python -m src.exportar_tablas_memoria
```

La configuración de países, periodo de análisis, rutas y fuentes se encuentra en `src/config.py`.
