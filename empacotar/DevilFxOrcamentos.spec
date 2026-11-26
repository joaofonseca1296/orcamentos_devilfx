# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller — DevilFx Orçamentos 1.3 (macOS .app; também serve para teste em Linux).

Os módulos originais 1.2.1 vão como ficheiros (legacy/app/**/*.pyc) e são
postos no sys.path no arranque; por isso as bibliotecas que eles usam têm de
ser declaradas aqui como hiddenimports.
"""
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

RAIZ = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(RAIZ))
from devilfx import VERSAO  # noqa: E402

NOME = "DevilFx Orçamentos"

ocultos = (
    collect_submodules("sqlalchemy")
    + collect_submodules("reportlab")
    + [
        "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets",
        # biblioteca-padrão usada só pelos módulos originais
        "contextlib", "dataclasses", "datetime", "decimal", "enum", "hashlib", "json", "logging", "logging.handlers",
        "pathlib", "re", "shutil", "subprocess", "traceback", "typing", "unicodedata", "sqlite3",
        "typing_extensions",
    ]
)

a = Analysis(
    [str(RAIZ / "main.py")],
    pathex=[str(RAIZ)],
    datas=[(str(RAIZ / "legacy"), "legacy")],
    hiddenimports=ocultos,
    excludes=["tkinter", "pytest", "pypdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name=NOME,
    console=False,
    icon=str(RAIZ / "legacy" / "resources" / "icon.icns"),
    target_arch=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name=NOME)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{NOME}.app",
        icon=str(RAIZ / "legacy" / "resources" / "icon.icns"),
        bundle_identifier="pt.devilfx.orcamentos",
        version=VERSAO,
        info_plist={
            "CFBundleDisplayName": NOME,
            "CFBundleShortVersionString": VERSAO,
            "CFBundleVersion": VERSAO,
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.business",
            "NSHumanReadableCopyright": "DevilFx",
        },
    )
