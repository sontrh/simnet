"""Pack the browser build of bittensor_core into a wheel Pyodide can load."""
import base64, hashlib, sys, zipfile

wasm, out = sys.argv[1], sys.argv[2]
VERSION, TAG = "0.1.24", "cp310-abi3-pyemscripten_2026_0_wasm32"
INIT = '''"""bittensor-core for the browser: the SDK's Rust core, built for WebAssembly from its source on PyPI.

What needs an operating system is left out (keyfiles, Ledger, mining, proofs, drand over HTTP). A name
that is missing here still imports, and refuses when it is called.
"""

from . import bittensor_core as _native
from .bittensor_core import *

__doc__ = __doc__
__all__ = list(getattr(_native, "__all__", []))


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)

    def missing(*args, **kwargs):
        raise NotImplementedError(f"bittensor_core.{name} is not available in the browser build")

    missing.__name__ = name
    return missing
'''
info = f"bittensor_core-{VERSION}.dist-info"
files = {
    "bittensor_core/__init__.py": INIT.encode(),
    "bittensor_core/bittensor_core.abi3.so": open(wasm, "rb").read(),
    f"{info}/METADATA": f"Metadata-Version: 2.1\nName: bittensor-core\nVersion: {VERSION}\nSummary: bittensor-core, patched and built for the browser\nLicense: Apache-2.0\nProject-URL: Source, https://pypi.org/project/bittensor-core/{VERSION}/\nProject-URL: Changes, https://github.com/sontrh/simnet/tree/main/tools/browser\n".encode(),
    f"{info}/WHEEL": f"Wheel-Version: 1.0\nGenerator: simnet\nRoot-Is-Purelib: false\nTag: {TAG}\n".encode(),
}
record = "".join(f"{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b'=').decode()},{len(d)}\n" for n, d in files.items())
files[f"{info}/RECORD"] = (record + f"{info}/RECORD,,\n").encode()
name = f"{out}/bittensor_core-{VERSION}-{TAG}.whl"
with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for n, d in files.items():
        z.writestr(zipfile.ZipInfo(n, (2026, 12, 24, 0, 0, 0)), d, zipfile.ZIP_DEFLATED, 9)
print(name)
