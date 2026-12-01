# PyInstaller spec for the desktop app's server (one folder, not one file: a one-file build unpacks itself
# into a temp folder on every start and runs behind a second bootloader process).
# Built by desktop/scripts/build_sidecar.py.
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata


def stable_abi_dlls():
    """Windows: stable-ABI extensions (cryptography's _rust.pyd is built for abi3/abi3t) link python3.dll or
    python3t.dll, which PyInstaller does not resolve by itself; without it the server stops at `import jwt`.
    Load the extension here and ask Windows which files it actually used."""
    if sys.platform != "win32":
        return []
    import ctypes
    import cryptography.hazmat.bindings._rust  # noqa: F401  (loads the DLLs)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
    k32.GetModuleHandleW.restype = ctypes.c_void_p
    k32.GetModuleFileNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
    found = []
    for name in ("python3.dll", "python3t.dll"):
        h = k32.GetModuleHandleW(name)
        if h:
            buf = ctypes.create_unicode_buffer(32768)
            k32.GetModuleFileNameW(h, buf, len(buf))
            print(f"bundling {buf.value}")
            found.append((buf.value, "."))
    return found


stable_abi = stable_abi_dlls()

a = Analysis(
    ["snowlit_server.py"],
    binaries=stable_abi,
    datas=collect_data_files("snowlit") + copy_metadata("snowlit"),  # web/, locales/, templates/; the version
    # uvicorn picks loops/protocols by name at run time; keyring finds its OS backends through entry points
    hiddenimports=collect_submodules("uvicorn") + collect_submodules("keyring.backends"),
    excludes=[
        "snowlit.mcp_server", "mcp",  # `snowlit mcp` is for pip installs; not part of the app
        "tkinter", "_tkinter", "pytest", "IPython", "numpy",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="snowlit-server",
    console=True,  # stdin/stdout are the app's control pipe
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="snowlit-server", upx=False)
