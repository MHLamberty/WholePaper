# PyInstaller recipe for WholePaper.app. Run it through packaging/build_macos.py.
import os
from pathlib import Path

here = Path(SPECPATH)
repo = here.parent.parent
version = os.environ["WHOLEPAPER_VERSION"]
data = [(str(repo / "src/wholepaper/app/static"), "wholepaper/app/static"), (str(repo / "LICENSE"), "."), (str(repo / "NOTICE"), "."),
        (os.environ["WHOLEPAPER_LICENCES"], "licences")]
if os.environ.get("WHOLEPAPER_BUNDLE_MODEL"):
    data.append((os.environ["WHOLEPAPER_BUNDLE_MODEL"], "model"))
unused = ["tkinter", "sympy", "coloredlogs", "matplotlib", "reportlab", "pytest", "IPython"]


def program(script, name, console):
    a = Analysis([str(here / script)], pathex=[str(repo / "src")], datas=data, excludes=unused)
    return a, EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=name, console=console, upx=False)


app, app_exe = program("app.py", "WholePaper", False)
cli, cli_exe = program("cli.py", "wholepaper-cli", True)
folder = COLLECT(app_exe, app.binaries, app.datas, cli_exe, cli.binaries, cli.datas, name="WholePaper", upx=False)
BUNDLE(folder, name="WholePaper.app", icon=os.environ["WHOLEPAPER_ICON"], bundle_identifier="org.wholepaper.app", version=version,
       info_plist={"LSUIElement": True, "LSBackgroundOnly": False,      # the window belongs to the browser, so no second Dock icon
                   "LSMinimumSystemVersion": os.environ["WHOLEPAPER_MACOS"], "NSHumanReadableCopyright": "Apache License 2.0"})
