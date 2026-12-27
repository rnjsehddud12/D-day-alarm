# PyInstaller 설정. 직접 부르지 말고 scripts\build.py를 쓴다.
# 압축을 풀어 실행하는 단일 .exe 대신 단일 폴더로 만든다(SPEC §10: 시작이 빠르고 백신 오탐이 적다).
from pathlib import Path

ROOT = Path(SPECPATH).parent
PACKAGE = ROOT / "src" / "dday_alarm"

# 이 앱이 쓰지 않는 것. 그림 파일을 읽지 않고(아이콘은 코드로 그린다), 네트워크와 OpenGL, Qt 번역을 쓰지 않는다.
DROPPED_PREFIXES = (
    "pyside6/plugins/",
    "pyside6/translations/",
    "pyside6/opengl32sw.dll",
    "pyside6/qt6svg.dll",
)
KEPT_PLUGINS = ("pyside6/plugins/platforms/qwindows.dll",)


def keep(entry) -> bool:
    name = entry[0].replace("\\", "/").lower()
    if name in KEPT_PLUGINS:
        return True
    return not name.startswith(DROPPED_PREFIXES)


a = Analysis(
    [str(PACKAGE / "__main__.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(PACKAGE / "templates.json"), "dday_alarm")],
    # ssl과 _hashlib가 OpenSSL DLL(약 7MB)을 끌고 온다. hashlib는 없어도 내장 구현을 쓴다.
    excludes=["tkinter", "unittest", "pydoc", "test", "ssl", "_ssl", "_hashlib"],
)
a.binaries = [entry for entry in a.binaries if keep(entry)]
a.datas = [entry for entry in a.datas if keep(entry)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="DdayAlarm",
    icon=str(ROOT / "scripts" / "DdayAlarm.ico"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="DdayAlarm", upx=False)
