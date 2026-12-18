# PyInstaller spec for EFFE (Windows: produces dist/EFFE.exe, single file, no console)
# Build:  pyinstaller EFFE.spec --noconfirm --clean
from PyInstaller.utils.hooks import collect_submodules

datas = [
    ("assets/icons", "assets/icons"),
    ("assets/data", "assets/data"),
    ("vision/templates/default", "vision/templates/default"),
]

hidden = collect_submodules("pyqtgraph.graphicsItems") + ["PySide6.QtSvg"]

excludes = [
    "tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml", "PySide6.QtQuick",
    "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtPdf", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql", "PySide6.QtTest",
    "pyqtgraph.opengl", "OpenGL",
]

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="EFFE",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon="assets/icons/effe.ico",
    version="version_info.txt",
)
