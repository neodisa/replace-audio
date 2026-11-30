# PyInstaller spec: tools are analysed as binaries, not uninspected data files.
from pathlib import Path
import sys

root = Path(SPECPATH).parent
native = root / 'packaging' / 'native'
suffix = '.exe' if sys.platform == 'win32' else ''
binaries = [(str(native / 'bin' / (name + suffix)), 'bin') for name in ('ffmpeg', 'ffprobe', 'rubberband')]
datas = [(str(root / 'README.md'), '.'), (str(root / 'LICENSE'), '.'),
         (str(root / 'THIRD_PARTY.md'), '.'), (str(native / 'licenses'), 'licenses')]
a = Analysis([str(root / 'app.py')], pathex=[str(root)], binaries=binaries, datas=datas,
             hiddenimports=[], hookspath=[], excludes=['pytest'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Replace Audio',
          debug=False, strip=False, upx=False, console=False, argv_emulation=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Replace Audio')
if sys.platform == 'darwin':
    app = BUNDLE(coll, name='Replace Audio.app', bundle_identifier='io.github.neodisa.replace-audio',
                 info_plist={'CFBundleShortVersionString': '1.0.0', 'CFBundleVersion': '1.0.0',
                             'NSHighResolutionCapable': True, 'LSMinimumSystemVersion': '14.0'})
