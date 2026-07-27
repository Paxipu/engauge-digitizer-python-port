# -*- mode: python ; coding: utf-8 -*-
#
# PyInstaller Spec-Datei für Engauge Digitizer Python Port
# Kompatibel mit PyInstaller 6.x
#
# Verwendung:
#   cd engauge_python
#   python -m PyInstaller --noconfirm engauge_digitizer.spec
#
# Ergebnis:
#   dist/EngaugeDigitizer.exe     (GUI ohne Konsolenfenster)
#   dist/EngaugeDigitizerCLI.exe  (CLI mit sichtbarer Ein-/Ausgabe)
#   dist/LICENSE                  (durch build.bat extern ausgeliefert)
#   dist/EngaugeDigitizer-Python-Port-13.0-Source.zip
#                                 (durch build.bat geprüft ausgeliefert)

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from PyQt6.QtCore import QLibraryInfo
from gui.i18n import available_languages

# Die eingebauten PyInstaller-Hooks sammeln die benoetigten nativen
# NumPy-/SciPy-Bibliotheken ein. collect_all('scipy') wuerde unnoetig die
# komplette SciPy-Testsuite in die EXE aufnehmen. Der kanonische Lizenztext
# liegt eine Ebene ueber dieser Spec-Datei und wird in beide Onefile-Programme
# eingebettet. build.bat liefert dieselbe Datei zusaetzlich extern aus.
root_license = Path(SPECPATH).parent / 'LICENSE'
if not root_license.is_file():
    raise FileNotFoundError(f'Lizenzdatei fehlt: {root_license}')
qt_translations = Path(
    QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
)
qt_translation_files = []
for language in available_languages():
    if language.qt_locale is None:
        continue
    qt_catalog = qt_translations / f'qtbase_{language.qt_locale}.qm'
    if not qt_catalog.is_file():
        raise FileNotFoundError(
            f'Qt-Uebersetzung fuer {language.code} fehlt: {qt_catalog}'
        )
    qt_translation_files.append(
        (str(qt_catalog), 'PyQt6/Qt6/translations')
    )
datas = collect_data_files('tzdata') + [
    (str(root_license), '.'),
] + qt_translation_files
binaries = []
hiddenimports = (
    collect_submodules('tzdata')
    + collect_submodules('scipy._lib.array_api_compat')
    + collect_submodules('gui.translations')
    + collect_submodules('gui.diagnostic_translations')
    + [
    'scipy.fft',
    'scipy.ndimage',
    'scipy.interpolate',
    'scipy.optimize',
    'scipy.stats',
    ]
)

# ── Analyse ─────────────────────────────────────────────────────────────────
a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + [
        # PyQt6 Kern
        'PyQt6.sip',
        'PyQt6.QtCore',
        'PyQt6.QtGui',
        'PyQt6.QtWidgets',
        'PyQt6.QtPrintSupport',
        # PIL Bildformate
        'PIL.BmpImagePlugin',
        'PIL.GifImagePlugin',
        'PIL.JpegImagePlugin',
        'PIL.Jpeg2KImagePlugin',
        'PIL.PngImagePlugin',
        'PIL.TiffImagePlugin',
        'PIL.WebPImagePlugin',
        'PIL.IcoImagePlugin',
        # Eigene Module (zur Sicherheit explizit)
        'core.models',
        'core.transform',
        'core.export',
        'core.spline',
        'core.filter_image',
        'core.segment',
        'core.curve_tracer',
        'core.point_match',
        'core.curve_analyzer',
        'fileio.dig_parser',
        'gui.app_preferences',
        'gui.diagnostics',
        'gui.i18n',
        'gui.help_content',
        'gui.main_window',
        'gui.canvas',
        'gui.dialogs',
        'gui.global_hotkey',
        'gui.screen_capture',
        'contrib.curve_fitting',
        'contrib.dump_coordinates',
        'contrib.parse_dig',
        'contrib.insert_derived_column',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Große Pakete die nicht gebraucht werden
        'tkinter',
        'matplotlib',
        'IPython',
        'jupyter',
        'notebook',
        'pandas',
        'tensorflow',
        'tensorflow_core',
        'torch',
        'torchvision',
        # SciPy erkennt installierte Array-API-Backends optional. In einer
        # Entwicklungsumgebung mit CuPy wuerden dessen CUDA-Binaries sonst
        # trotz reinem CPU-Code in beide EXE-Dateien gelangen (> 1 GB).
        'cupy',
        'cupyx',
        'cupy_backends',
        'cuda',
        'optuna',
        'cv2',
        'sklearn',
        'keras',
        'h5py',
        'tables',
        'pyarrow',
        'pyspark',
        'dask',
        'xarray',
        'numba',
        'numexpr',
        'bottleneck',
        'sympy',
        'statsmodels',
        'seaborn',
        'plotly',
        'bokeh',
        'altair',
    ],
    noarchive=False,
    optimize=0,
)


def without_optional_accelerators(entries):
    """Sicherheitsnetz gegen von Binary-Scanning gefundene GPU-Runtimes."""
    blocked = (
        'torch/', 'torch\\', 'cupy/', 'cupy\\', 'cupyx/', 'cupyx\\',
        'cupy_backends/', 'cupy_backends\\', 'cuda/', 'cuda\\',
    )
    kept = []
    for entry in entries:
        destination = str(entry[0]).lower()
        source = str(entry[1]).lower() if len(entry) > 1 else ''
        if destination.startswith(blocked):
            continue
        normalized_source = source.replace('\\', '/')
        if any(f'/site-packages/{name}/' in normalized_source for name in (
            'torch', 'cupy', 'cupyx', 'cupy_backends', 'cuda'
        )):
            continue
        kept.append(entry)
    return kept


a.binaries = without_optional_accelerators(a.binaries)
a.datas = without_optional_accelerators(a.datas)

# PyInstaller 6.x: PYZ nur mit a.pure (kein a.zlib_data mehr)
pyz = PYZ(a.pure)

# ── EXE (onefile) ───────────────────────────────────────────────────────────
# PyInstaller 6.x: kein a.zipfiles mehr; a.binaries + a.datas direkt in EXE
gui_exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='EngaugeDigitizer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # UPX-Komprimierung: True = kleinere EXE, langsamer; False = sicherer
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,      # Kein Konsolenfenster (reines GUI-Programm)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon='engauge.ico',   # Optional: Icon-Datei angeben (muss .ico sein)
)

# Dieselben Module werden als zweite Onefile-EXE mit Windows-Konsole gebaut.
# Eine windowed EXE besitzt unter Windows kein verlässlich sichtbares stdout /
# stderr und ist deshalb für --cli, --dump und --fit ungeeignet.
cli_exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='EngaugeDigitizerCLI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# ── Für onedir-Modus (auskommentiert) ───────────────────────────────────────
# Für schnelleren Programmstart als Ordner statt einzelne EXE:
# Für einen onedir-Build ist eine eigene EXE/COLLECT-Konfiguration mit
# exclude_binaries=True erforderlich; die beiden obigen Onefile-Ziele bleiben
# bewusst die unterstützte Standardkonfiguration.
