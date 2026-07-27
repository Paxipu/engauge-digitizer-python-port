@echo off
REM ============================================================
REM  build.bat  -  Engauge Digitizer Python Port
REM  Erstellt zwei standalone Windows-EXE-Dateien samt Lizenz und Quellarchiv
REM ============================================================
REM  Voraussetzung: Entwicklungsabhaengigkeiten installieren (einmalig):
REM      pip install -r requirements-dev.txt
REM ============================================================

REM Ins Skript-Verzeichnis wechseln (falls aus anderem Verzeichnis gestartet)
cd /d "%~dp0"
setlocal
set "CI_MODE="
if /I "%~1"=="--ci" set "CI_MODE=1"
set "STAGE_DIR=%~dp0build\release_staging"
set "SMOKE_EXPORT=%TEMP%\engauge_digitizer_smoke_%RANDOM%_%RANDOM%.csv"
set "LICENSE_SOURCE=%~dp0..\LICENSE"
set "SOURCE_PACKAGE_BASENAME=EngaugeDigitizer-Python-Port-13.0-Source"
set "SOURCE_ARCHIVE_NAME=EngaugeDigitizer-Python-Port-13.0-Source.zip"
set "SOURCE_PACKAGE_PARENT=%STAGE_DIR%\source_payload"
set "SOURCE_PACKAGE_DIR=%SOURCE_PACKAGE_PARENT%\%SOURCE_PACKAGE_BASENAME%"
set "SOURCE_ARCHIVE_STAGE=%STAGE_DIR%\%SOURCE_ARCHIVE_NAME%"
set "SOURCE_ARCHIVE_TARGET=%~dp0dist\%SOURCE_ARCHIVE_NAME%"
set "GUI_NEW=%~dp0dist\EngaugeDigitizer.exe.new_%RANDOM%_%RANDOM%"
set "CLI_NEW=%~dp0dist\EngaugeDigitizerCLI.exe.new_%RANDOM%_%RANDOM%"
set "LICENSE_NEW=%~dp0dist\LICENSE.new_%RANDOM%_%RANDOM%"
set "SOURCE_NEW=%~dp0dist\%SOURCE_ARCHIVE_NAME%.new_%RANDOM%_%RANDOM%"
set "GUI_BACKUP=%~dp0dist\EngaugeDigitizer.exe.bak_%RANDOM%_%RANDOM%"
set "CLI_BACKUP=%~dp0dist\EngaugeDigitizerCLI.exe.bak_%RANDOM%_%RANDOM%"
set "LICENSE_BACKUP=%~dp0dist\LICENSE.bak_%RANDOM%_%RANDOM%"
set "SOURCE_BACKUP=%~dp0dist\%SOURCE_ARCHIVE_NAME%.bak_%RANDOM%_%RANDOM%"
set "HAD_GUI="
set "HAD_CLI="
set "HAD_LICENSE="
set "HAD_SOURCE="
set "GUI_REPLACED="
set "CLI_REPLACED="
set "LICENSE_REPLACED="
set "SOURCE_REPLACED="

echo.
echo ============================================================
echo  Engauge Digitizer  -  EXE-Build
echo ============================================================
echo.

REM Alte Teil-Artefakte liegen bewusst ausserhalb des Release-Verzeichnisses
REM und werden auch dann entfernt, wenn bereits ein Quelltest fehlschlaegt.
if exist "%STAGE_DIR%" rmdir /s /q "%STAGE_DIR%"

if not exist "%LICENSE_SOURCE%" (
    echo [FEHLER] Lizenzdatei nicht gefunden: %LICENSE_SOURCE%
    if not defined CI_MODE pause
    exit /b 1
)

REM Pruefen ob PyInstaller vorhanden ist
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo [FEHLER] PyInstaller nicht gefunden!
    echo.
    echo Bitte zuerst installieren:
    echo     pip install -r requirements-dev.txt
    echo.
    if not defined CI_MODE pause
    exit /b 1
)

echo Pruefe Python-Quellcode und Regressionstests ...
python -m compileall -q main.py core fileio gui contrib tests
if errorlevel 1 (
    echo [FEHLER] Python-Syntaxpruefung fehlgeschlagen!
    if not defined CI_MODE pause
    exit /b 1
)
python -m ruff check main.py core fileio gui contrib tests
if errorlevel 1 (
    echo [FEHLER] Statische Quellcodepruefung fehlgeschlagen!
    echo Entwicklungsabhaengigkeiten: pip install -r requirements-dev.txt
    if not defined CI_MODE pause
    exit /b 1
)
python -m pytest -q tests
if errorlevel 1 (
    echo [FEHLER] Regressionstests fehlgeschlagen!
    echo Entwicklungsabhaengigkeiten: pip install -r requirements-dev.txt
    if not defined CI_MODE pause
    exit /b 1
)

REM Altes build-Verzeichnis aufraumen. Die bisherigen Releases bleiben
REM erhalten, bis alle neuen Release-Dateien gebaut und geprueft wurden.
if exist "build" (
    echo Bereinige altes build-Verzeichnis ...
    rmdir /s /q "build"
)
echo Starte PyInstaller ...
echo.

python -m PyInstaller --noconfirm --clean --distpath "%STAGE_DIR%" engauge_digitizer.spec

echo.
if errorlevel 1 (
    echo [FEHLER] Build fehlgeschlagen!
    echo Bitte Fehlermeldungen oben pruefen.
    goto :build_failed
)

if not exist "%STAGE_DIR%\EngaugeDigitizer.exe" (
    echo [FEHLER] GUI-EXE wurde nicht erzeugt.
    goto :build_failed
)
if not exist "%STAGE_DIR%\EngaugeDigitizerCLI.exe" (
    echo [FEHLER] CLI-EXE wurde nicht erzeugt.
    goto :build_failed
)
copy /y "%LICENSE_SOURCE%" "%STAGE_DIR%\LICENSE" >nul
if errorlevel 1 (
    echo [FEHLER] Lizenzdatei konnte nicht ins Build-Staging kopiert werden.
    goto :build_failed
)
fc /b "%LICENSE_SOURCE%" "%STAGE_DIR%\LICENSE" >nul
if errorlevel 1 (
    echo [FEHLER] Lizenzdatei im Build-Staging ist nicht byteidentisch.
    goto :build_failed
)

echo Erzeuge korrespondierendes Quellarchiv ...
mkdir "%SOURCE_PACKAGE_DIR%\engauge_python" >nul 2>&1
if errorlevel 1 (
    echo [FEHLER] Quell-Staging konnte nicht angelegt werden.
    goto :build_failed
)
REM Der komplette Python-Port wird gespiegelt. Ausgeschlossen bleiben nur
REM erzeugte Build-/Testartefakte, Caches, virtuelle Umgebungen und Binaerdateien.
robocopy "%~dp0." "%SOURCE_PACKAGE_DIR%\engauge_python" /E /XJ /R:2 /W:1 /NFL /NDL /NJH /NJS /NP /XD "%~dp0build" "%~dp0dist" "build" "dist" "__pycache__" ".pytest_cache" ".ruff_cache" ".mypy_cache" ".hypothesis" ".cache" "htmlcov" ".tox" ".nox" ".pytype" ".git" ".venv" "venv" /XF "*.exe" "*.pyc" "*.pyo" "*.log" ".coverage" ".coverage.*" "*.zip" "*.new_*" "*.bak_*" >nul
if errorlevel 8 (
    echo [FEHLER] Python-Quellstand konnte nicht ins Quell-Staging kopiert werden.
    goto :build_failed
)
REM Die Python-Regressionstests verwenden die nativen Engauge-Testprojekte und
REM Referenzexporte aus dem benachbarten test-Verzeichnis. Sie gehoeren zum
REM korrespondierenden Quellstand, damit alle Tests aus dem Archiv laufen.
if not exist "%~dp0..\test" (
    echo [FEHLER] Native Testdaten wurden nicht gefunden: %~dp0..\test
    goto :build_failed
)
robocopy "%~dp0..\test" "%SOURCE_PACKAGE_DIR%\test" /E /XJ /R:2 /W:1 /NFL /NDL /NJH /NJS /NP /XD "__pycache__" ".pytest_cache" ".cache" ".git" /XF "*.pyc" "*.pyo" "*.log" ".coverage" ".coverage.*" >nul
if errorlevel 8 (
    echo [FEHLER] Native Testdaten konnten nicht ins Quell-Staging kopiert werden.
    goto :build_failed
)
copy /y "%LICENSE_SOURCE%" "%SOURCE_PACKAGE_DIR%\LICENSE" >nul
if errorlevel 1 (
    echo [FEHLER] Root-Lizenz konnte nicht ins Quell-Staging kopiert werden.
    goto :build_failed
)
fc /b "%LICENSE_SOURCE%" "%SOURCE_PACKAGE_DIR%\LICENSE" >nul
if errorlevel 1 (
    echo [FEHLER] Root-Lizenz im Quell-Staging ist nicht byteidentisch.
    goto :build_failed
)
powershell.exe -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName System.IO.Compression; Add-Type -AssemblyName System.IO.Compression.FileSystem; if (Test-Path -LiteralPath $env:SOURCE_ARCHIVE_STAGE) { Remove-Item -LiteralPath $env:SOURCE_ARCHIVE_STAGE -Force }; $parent = (Resolve-Path -LiteralPath $env:SOURCE_PACKAGE_PARENT).Path.TrimEnd('\') + '\'; $archive = [System.IO.Compression.ZipFile]::Open($env:SOURCE_ARCHIVE_STAGE, [System.IO.Compression.ZipArchiveMode]::Create); try { Get-ChildItem -LiteralPath $env:SOURCE_PACKAGE_PARENT -Recurse -File | Sort-Object -Property FullName | ForEach-Object { $relative = $_.FullName.Substring($parent.Length).Replace('\', '/'); $entry = $archive.CreateEntry($relative, [System.IO.Compression.CompressionLevel]::Optimal); $entry.LastWriteTime = $_.LastWriteTime; $inputStream = [System.IO.File]::OpenRead($_.FullName); $outputStream = $entry.Open(); try { $inputStream.CopyTo($outputStream) } finally { $outputStream.Dispose(); $inputStream.Dispose() } } } finally { $archive.Dispose() }"
if errorlevel 1 (
    echo [FEHLER] Quellarchiv konnte nicht erzeugt werden.
    goto :build_failed
)
REM Abgleich aller archivierten Dateien, Pflichtdateien, Ausschlussregeln und
REM der byteidentischen Root-Lizenz. Fehler lassen den Build geschlossen enden.
powershell.exe -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName System.IO.Compression.FileSystem; $parent = (Resolve-Path -LiteralPath $env:SOURCE_PACKAGE_PARENT).Path.TrimEnd('\') + '\'; $expected = @(Get-ChildItem -LiteralPath $env:SOURCE_PACKAGE_PARENT -Recurse -File | ForEach-Object { $_.FullName.Substring($parent.Length).Replace('\', '/') }); $zip = [System.IO.Compression.ZipFile]::OpenRead($env:SOURCE_ARCHIVE_STAGE); try { $actual = @($zip.Entries | Where-Object { -not [string]::IsNullOrEmpty($_.Name) } | ForEach-Object { $_.FullName }); $difference = @(Compare-Object -ReferenceObject $expected -DifferenceObject $actual); if ($difference.Count -ne 0) { throw 'Quellarchiv und Quell-Staging unterscheiden sich.' }; $prefix = $env:SOURCE_PACKAGE_BASENAME + '/'; $required = @('LICENSE', 'engauge_python/main.py', 'engauge_python/build.bat', 'engauge_python/engauge_digitizer.spec', 'engauge_python/README.md', 'engauge_python/ANLEITUNG.txt', 'engauge_python/requirements.txt', 'engauge_python/requirements-dev.txt', 'engauge_python/ruff.toml', 'test/cartesian_linear_linear.xml', 'test/version13_1.dig', 'test/version13_1.csv_expected_1'); foreach ($relative in $required) { if ($null -eq $zip.GetEntry($prefix + $relative)) { throw ('Pflichtdatei fehlt im Quellarchiv: ' + $relative) } }; $forbidden = @($actual | Where-Object { $_ -match '(^|/)(build|dist|__pycache__|\.pytest_cache|\.ruff_cache|\.mypy_cache|\.hypothesis|\.cache|htmlcov|\.tox|\.nox|\.pytype|\.git|\.venv|venv)(/|$)' -or $_ -match '(^|/)\.coverage(?:\..*)?$' -or $_ -match '\.(?:exe|pyc|pyo|log)$' -or $_ -match '(^|/)\.\.(/|$)|^[A-Za-z]:|^/' }); if ($forbidden.Count -ne 0) { throw ('Unzulaessiger Inhalt im Quellarchiv: ' + ($forbidden -join ', ')) }; $licenseEntry = $zip.GetEntry($prefix + 'LICENSE'); $stream = $licenseEntry.Open(); try { $memory = New-Object System.IO.MemoryStream; $stream.CopyTo($memory); $archivedLicense = $memory.ToArray() } finally { $stream.Dispose() }; $rootLicense = [System.IO.File]::ReadAllBytes($env:LICENSE_SOURCE); if ([Convert]::ToBase64String($archivedLicense) -cne [Convert]::ToBase64String($rootLicense)) { throw 'Root-Lizenz im Quellarchiv ist nicht byteidentisch.' } } finally { $zip.Dispose() }"
if errorlevel 1 (
    echo [FEHLER] Inhaltspruefung des Quellarchivs fehlgeschlagen.
    goto :build_failed
)
if exist "%SOURCE_PACKAGE_PARENT%" rmdir /s /q "%SOURCE_PACKAGE_PARENT%"
if exist "%SOURCE_PACKAGE_PARENT%" (
    echo [FEHLER] Temporaeres Quell-Staging konnte nicht entfernt werden.
    goto :build_failed
)

echo Pruefe gepackte CLI-EXE ...
"%STAGE_DIR%\EngaugeDigitizerCLI.exe" --help >nul 2>&1
if errorlevel 1 (
    echo [FEHLER] CLI-EXE startet nicht.
    goto :build_failed
)
"%STAGE_DIR%\EngaugeDigitizerCLI.exe" --dump "%~dp0..\test\version13_1.dig" >nul 2>&1
if errorlevel 1 (
    echo [FEHLER] Gepackter Koordinaten-Dump fehlgeschlagen.
    goto :build_failed
)
"%STAGE_DIR%\EngaugeDigitizerCLI.exe" --fit "%~dp0..\test\version13_1.dig" --order 2 >nul 2>&1
if errorlevel 1 (
    echo [FEHLER] Gepackter Polynom-Fit fehlgeschlagen.
    goto :build_failed
)
"%STAGE_DIR%\EngaugeDigitizerCLI.exe" --cli "%~dp0..\test\version13_1.dig" --export "%SMOKE_EXPORT%" >nul 2>&1
if errorlevel 1 (
    echo [FEHLER] Gepackter CSV-Export fehlgeschlagen.
    goto :build_failed
)
fc /b "%SMOKE_EXPORT%" "%~dp0..\test\version13_1.csv_expected_1" >nul
if errorlevel 1 (
    echo [FEHLER] Gepackter CSV-Export weicht von der Referenz ab.
    goto :build_failed
)
set "OLD_TZ=%TZ%"
set "TZ=America/Los_Angeles"
"%STAGE_DIR%\EngaugeDigitizerCLI.exe" --cli "%~dp0..\test\time_2000_years.dig" --export "%SMOKE_EXPORT%" >nul 2>&1
if errorlevel 1 (
    echo [FEHLER] Gepackter Datums-/Zeitexport fehlgeschlagen.
    goto :build_failed
)
fc /b "%SMOKE_EXPORT%" "%~dp0..\test\time_2000_years.csv_expected_1" >nul
if errorlevel 1 (
    echo [FEHLER] Gepackter Datums-/Zeitexport weicht von der Referenz ab.
    goto :build_failed
)
set "TZ=%OLD_TZ%"
del /q "%SMOKE_EXPORT%" >nul 2>&1

REM Erst nach allen Pruefungen in dist veroeffentlichen. Temporaere Namen und
REM Sicherungskopien erlauben ein Rollback des gesamten Release-Satzes.
if not exist "%~dp0dist" mkdir "%~dp0dist" >nul 2>&1
if errorlevel 1 goto :publish_failed
copy /y "%STAGE_DIR%\EngaugeDigitizer.exe" "%GUI_NEW%" >nul
if errorlevel 1 goto :publish_failed
copy /y "%STAGE_DIR%\EngaugeDigitizerCLI.exe" "%CLI_NEW%" >nul
if errorlevel 1 goto :publish_failed
copy /y "%STAGE_DIR%\LICENSE" "%LICENSE_NEW%" >nul
if errorlevel 1 goto :publish_failed
fc /b "%LICENSE_SOURCE%" "%LICENSE_NEW%" >nul
if errorlevel 1 goto :publish_failed
copy /y "%SOURCE_ARCHIVE_STAGE%" "%SOURCE_NEW%" >nul
if errorlevel 1 goto :publish_failed
fc /b "%SOURCE_ARCHIVE_STAGE%" "%SOURCE_NEW%" >nul
if errorlevel 1 goto :publish_failed

if exist "%~dp0dist\EngaugeDigitizer.exe" (
    set "HAD_GUI=1"
    copy /y "%~dp0dist\EngaugeDigitizer.exe" "%GUI_BACKUP%" >nul
    if errorlevel 1 goto :publish_failed
)
if exist "%~dp0dist\EngaugeDigitizerCLI.exe" (
    set "HAD_CLI=1"
    copy /y "%~dp0dist\EngaugeDigitizerCLI.exe" "%CLI_BACKUP%" >nul
    if errorlevel 1 goto :publish_failed
)
if exist "%~dp0dist\LICENSE" (
    set "HAD_LICENSE=1"
    copy /y "%~dp0dist\LICENSE" "%LICENSE_BACKUP%" >nul
    if errorlevel 1 goto :publish_failed
)
if exist "%SOURCE_ARCHIVE_TARGET%" (
    set "HAD_SOURCE=1"
    copy /y "%SOURCE_ARCHIVE_TARGET%" "%SOURCE_BACKUP%" >nul
    if errorlevel 1 goto :publish_failed
)

move /y "%GUI_NEW%" "%~dp0dist\EngaugeDigitizer.exe" >nul
if errorlevel 1 goto :publish_failed
set "GUI_REPLACED=1"
move /y "%CLI_NEW%" "%~dp0dist\EngaugeDigitizerCLI.exe" >nul
if errorlevel 1 goto :publish_failed
set "CLI_REPLACED=1"
move /y "%LICENSE_NEW%" "%~dp0dist\LICENSE" >nul
if errorlevel 1 goto :publish_failed
set "LICENSE_REPLACED=1"
move /y "%SOURCE_NEW%" "%SOURCE_ARCHIVE_TARGET%" >nul
if errorlevel 1 goto :publish_failed
set "SOURCE_REPLACED=1"
if not exist "%~dp0dist\EngaugeDigitizer.exe" goto :publish_failed
if not exist "%~dp0dist\EngaugeDigitizerCLI.exe" goto :publish_failed
if not exist "%~dp0dist\LICENSE" goto :publish_failed
if not exist "%SOURCE_ARCHIVE_TARGET%" goto :publish_failed
fc /b "%LICENSE_SOURCE%" "%~dp0dist\LICENSE" >nul
if errorlevel 1 goto :publish_failed
fc /b "%SOURCE_ARCHIVE_STAGE%" "%SOURCE_ARCHIVE_TARGET%" >nul
if errorlevel 1 goto :publish_failed

del /q "%GUI_BACKUP%" >nul 2>&1
del /q "%CLI_BACKUP%" >nul 2>&1
del /q "%LICENSE_BACKUP%" >nul 2>&1
del /q "%SOURCE_BACKUP%" >nul 2>&1
if exist "%STAGE_DIR%" rmdir /s /q "%STAGE_DIR%"
if exist "%STAGE_DIR%" echo [WARNUNG] Build-Staging konnte nicht entfernt werden: %STAGE_DIR%

goto :build_success

:publish_failed
echo [FEHLER] Gepruefte Release-Dateien konnten nicht in dist veroeffentlicht werden.
set "ROLLBACK_FAILED="
if defined GUI_REPLACED (
    if defined HAD_GUI (
        copy /y "%GUI_BACKUP%" "%~dp0dist\EngaugeDigitizer.exe" >nul
        if errorlevel 1 set "ROLLBACK_FAILED=1"
    ) else (
        del /q "%~dp0dist\EngaugeDigitizer.exe" >nul 2>&1
        if exist "%~dp0dist\EngaugeDigitizer.exe" set "ROLLBACK_FAILED=1"
    )
)
if defined CLI_REPLACED (
    if defined HAD_CLI (
        copy /y "%CLI_BACKUP%" "%~dp0dist\EngaugeDigitizerCLI.exe" >nul
        if errorlevel 1 set "ROLLBACK_FAILED=1"
    ) else (
        del /q "%~dp0dist\EngaugeDigitizerCLI.exe" >nul 2>&1
        if exist "%~dp0dist\EngaugeDigitizerCLI.exe" set "ROLLBACK_FAILED=1"
    )
)
if defined LICENSE_REPLACED (
    if defined HAD_LICENSE (
        copy /y "%LICENSE_BACKUP%" "%~dp0dist\LICENSE" >nul
        if errorlevel 1 set "ROLLBACK_FAILED=1"
    ) else (
        del /q "%~dp0dist\LICENSE" >nul 2>&1
        if exist "%~dp0dist\LICENSE" set "ROLLBACK_FAILED=1"
    )
)
if defined SOURCE_REPLACED (
    if defined HAD_SOURCE (
        copy /y "%SOURCE_BACKUP%" "%SOURCE_ARCHIVE_TARGET%" >nul
        if errorlevel 1 set "ROLLBACK_FAILED=1"
    ) else (
        del /q "%SOURCE_ARCHIVE_TARGET%" >nul 2>&1
        if exist "%SOURCE_ARCHIVE_TARGET%" set "ROLLBACK_FAILED=1"
    )
)
del /q "%GUI_NEW%" >nul 2>&1
del /q "%CLI_NEW%" >nul 2>&1
del /q "%LICENSE_NEW%" >nul 2>&1
del /q "%SOURCE_NEW%" >nul 2>&1
if defined ROLLBACK_FAILED (
    echo [FEHLER] Rollback fehlgeschlagen. Sicherungen nicht loeschen:
    echo   %GUI_BACKUP%
    echo   %CLI_BACKUP%
    echo   %LICENSE_BACKUP%
    echo   %SOURCE_BACKUP%
) else (
    del /q "%GUI_BACKUP%" >nul 2>&1
    del /q "%CLI_BACKUP%" >nul 2>&1
    del /q "%LICENSE_BACKUP%" >nul 2>&1
    del /q "%SOURCE_BACKUP%" >nul 2>&1
)
goto :build_failed

:build_failed
del /q "%SMOKE_EXPORT%" >nul 2>&1
del /q "%GUI_NEW%" >nul 2>&1
del /q "%CLI_NEW%" >nul 2>&1
del /q "%LICENSE_NEW%" >nul 2>&1
del /q "%SOURCE_NEW%" >nul 2>&1
if exist "%STAGE_DIR%" rmdir /s /q "%STAGE_DIR%"
if exist "%STAGE_DIR%" echo [WARNUNG] Build-Staging konnte nicht entfernt werden: %STAGE_DIR%
if not defined CI_MODE pause
endlocal
exit /b 1

:build_success
del /q "%SMOKE_EXPORT%" >nul 2>&1

echo ============================================================
echo  Build erfolgreich!
echo.
echo  GUI-EXE: %~dp0dist\EngaugeDigitizer.exe
echo  CLI-EXE: %~dp0dist\EngaugeDigitizerCLI.exe
echo  LIZENZ:  %~dp0dist\LICENSE
echo  QUELLEN: %SOURCE_ARCHIVE_TARGET%
echo ============================================================
echo.

if not defined CI_MODE pause
endlocal
exit /b 0
