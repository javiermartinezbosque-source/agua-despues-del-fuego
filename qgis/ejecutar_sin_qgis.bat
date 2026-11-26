@echo off
rem Ejecuta un script de este proyecto con el Python de QGIS, sin abrir QGIS.
rem Prepara el entorno de GRASS igual que qgis_process (python-qgis-ltr.bat no lo hace).
rem Uso:  ejecutar_sin_qgis.bat 02_factores_relieve.py

set QGIS_DIR=C:\Program Files\QGIS 3.44.15
call "%QGIS_DIR%\bin\o4w_env.bat"
set savedpath=%PATH%
call "%OSGEO4W_ROOT%\apps\grass\grass85\etc\env.bat"
path %OSGEO4W_ROOT%\apps\grass\grass85\lib;%OSGEO4W_ROOT%\apps\grass\grass85\bin;%savedpath%
path %OSGEO4W_ROOT%\apps\qgis-ltr\bin;%PATH%
set QGIS_PREFIX_PATH=%OSGEO4W_ROOT:\=/%/apps/qgis-ltr
set GDAL_FILENAME_IS_UTF8=YES
set QT_PLUGIN_PATH=%OSGEO4W_ROOT%\apps\qgis-ltr\qtplugins;%OSGEO4W_ROOT%\apps\qt5\plugins
set PYTHONPATH=%OSGEO4W_ROOT%\apps\qgis-ltr\python;%PYTHONPATH%
set PYTHONIOENCODING=utf-8
python %*
