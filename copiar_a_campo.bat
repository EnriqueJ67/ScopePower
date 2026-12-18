@echo off
REM ============================================================================
REM  copiar_a_campo.bat - Copia ScopePower al PC de campo (carpeta compartida).
REM
REM  Se puede ejecutar cada vez que se actualiza la version. Copia el codigo,
REM  las plantillas y los recursos, y NO toca lo que es propio del PC de campo:
REM    - config.ini y secretos.ini (solo se copian si alli no existen todavia)
REM    - calibraciones\ (darks y flats hechos con la camara de campo)
REM    - capturas\, logs\ y static\fotos\ (fotos y galeria del PC de campo)
REM
REM  Uso:  copiar_a_campo.bat            -> copia al destino de copiar_a_campo.destino.txt
REM        copiar_a_campo.bat D:\otra    -> copia a otra carpeta (pruebas)
REM
REM  El destino por defecto se lee del fichero copiar_a_campo.destino.txt (una linea,
REM  p. ej. \\PC_CAMPO\ScopePower; no esta en git). Si no existe, hay que pasarlo.
REM ============================================================================
setlocal
set "ORIGEN=%~dp0"
set "ORIGEN=%ORIGEN:~0,-1%"
set "DESTINO="
if exist "%ORIGEN%\copiar_a_campo.destino.txt" set /p DESTINO=<"%ORIGEN%\copiar_a_campo.destino.txt"
if not "%~1"=="" set "DESTINO=%~1"
if "%DESTINO%"=="" (
    echo  [ERROR] Falta el destino: pasalo como argumento o escribelo en
    echo          copiar_a_campo.destino.txt ^(una linea, p. ej. \\PC_CAMPO\ScopePower^)
    pause
    exit /b 1
)

echo.
echo  ScopePower - copia al PC de campo
echo  Origen : %ORIGEN%
echo  Destino: %DESTINO%
echo.

if not exist "%DESTINO%\" (
    echo  [ERROR] No se puede acceder a %DESTINO%
    echo          Comprueba que el PC de campo esta encendido, en la misma red
    echo          y con la carpeta compartida. Si pide usuario y contrasena,
    echo          abre primero la carpeta en el Explorador de Windows.
    echo.
    pause
    exit /b 1
)

REM Opciones comunes de robocopy: sin listar ficheros ni carpetas (solo el
REM resumen de cada paso), 2 reintentos de 3 s si un fichero esta en uso
set "OPC=/NFL /NDL /NJH /NP /R:2 /W:3"
set "ERRORES=0"

echo  [1/7] Codigo y ficheros de la raiz
robocopy "%ORIGEN%" "%DESTINO%" *.py *.bat *.md *.txt *.csv config.example.ini %OPC%
if errorlevel 8 set "ERRORES=1"

echo  [2/7] Plantillas (templates\)
robocopy "%ORIGEN%\templates" "%DESTINO%\templates" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"

echo  [3/7] Recursos fijos (static\ sin fotos ni temporales)
robocopy "%ORIGEN%\static" "%DESTINO%\static" *.png *.ico *.wav *.js manifest.json %OPC% /XF captura*.* resultado_apilado*.* ultima_captura.jpg scopepower_objetos.jpg
if errorlevel 8 set "ERRORES=1"
robocopy "%ORIGEN%\static\js" "%DESTINO%\static\js" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
robocopy "%ORIGEN%\static\css" "%DESTINO%\static\css" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
REM Motor del planetario offline (Celestia Atlas): codigo, catalogos y Via Lactea
robocopy "%ORIGEN%\static\atlas" "%DESTINO%\static\atlas" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
REM Textos de la interfaz en ingles para el navegador (static\i18n) y traducciones
REM compiladas de la app (traducciones\): sin ellas la app en ingles sale en espanol
robocopy "%ORIGEN%\static\i18n" "%DESTINO%\static\i18n" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
robocopy "%ORIGEN%\traducciones" "%DESTINO%\traducciones" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
REM Fondos de las tarjetas de la guia del inicio, "Que quieres hacer hoy?" (static\guia)
robocopy "%ORIGEN%\static\guia" "%DESTINO%\static\guia" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
REM Galeria publica (publicar.py): visor que se sube al hosting (static\publico) y el endpoint
REM PHP con su .htaccess (hosting\); publicar_config.php lleva claves y no se copia
robocopy "%ORIGEN%\static\publico" "%DESTINO%\static\publico" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
robocopy "%ORIGEN%\hosting" "%DESTINO%\hosting" /MIR %OPC% /XF publicar_config.php
if errorlevel 8 set "ERRORES=1"

echo  [4/7] Herramientas, constelaciones, informacion de objetos y nombres de la Luna
robocopy "%ORIGEN%\herramientas" "%DESTINO%\herramientas" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
robocopy "%ORIGEN%\constelaciones" "%DESTINO%\constelaciones" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
robocopy "%ORIGEN%\luna" "%DESTINO%\luna" /MIR %OPC%
if errorlevel 8 set "ERRORES=1"
robocopy "%ORIGEN%\info_objetos" "%DESTINO%\info_objetos" /E %OPC%
if errorlevel 8 set "ERRORES=1"
REM Elementos orbitales de cometas y asteroides: por si el PC de campo no tiene Internet.
REM /XO para no pisar unos mas nuevos que haya bajado el PC de campo (18-dic-2026)
if exist "%ORIGEN%\datos\mpc\" robocopy "%ORIGEN%\datos\mpc" "%DESTINO%\datos\mpc" /E /XO %OPC%
REM Tabla IERS: /XO para no pisar una mas nueva que haya bajado el PC de campo
if exist "%ORIGEN%\datos\iers\" robocopy "%ORIGEN%\datos\iers" "%DESTINO%\datos\iers" finals2000A.all /XO %OPC%

echo  [5/7] Configuracion y secretos (solo si alli no existen)
if not exist "%DESTINO%\config.ini" (
    copy /Y "%ORIGEN%\config.ini" "%DESTINO%\config.ini" >nul
    echo        config.ini copiado por primera vez: revisa drivers, focal y observatorio en el PC de campo
) else (
    echo        config.ini ya existe en el destino: no se toca
)
if not exist "%DESTINO%\secretos.ini" (
    if exist "%ORIGEN%\secretos.ini" copy /Y "%ORIGEN%\secretos.ini" "%DESTINO%\secretos.ini" >nul
    echo        secretos.ini copiado por primera vez
) else (
    echo        secretos.ini ya existe en el destino: no se toca
)

echo  [6/7] Carpetas de datos del PC de campo (se crean vacias si faltan)
for %%D in (capturas calibraciones logs static\fotos static\timelapse static\continuo) do (
    if not exist "%DESTINO%\%%D\" mkdir "%DESTINO%\%%D"
)

echo  [7/7] Limpieza de restos antiguos en el destino
if exist "%DESTINO%\__pycache__\" rmdir /S /Q "%DESTINO%\__pycache__"
if exist "%DESTINO%\favicon.ico" del /Q "%DESTINO%\favicon.ico"
if exist "%DESTINO%\scopepower.ico" del /Q "%DESTINO%\scopepower.ico"

echo.
if "%ERRORES%"=="1" (
    echo  [AVISO] Alguna copia ha fallado. Revisa los mensajes de arriba.
) else (
    echo  Copia terminada. Si hay dependencias nuevas, ejecuta instalar_scopepower.bat
    echo  en el PC de campo ^(pip install -r requirements.txt^) antes de lanzar la app.
)
echo.
pause
endlocal
