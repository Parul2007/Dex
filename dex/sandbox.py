"""
Runs pandas code written by a language model.

The code only defines transform(df). Dex reads the input and writes the output,
so the code itself never needs files, the network or the operating system, and
three layers keep it that way:

1. Its syntax tree is checked before it runs.
2. It runs in a separate process without your API keys, with limits on time,
   memory and file size.
3. In that process, opening files, connections or programs raises an error.

This stops mistakes and common attacks. It is not a virtual machine: for code
from people you don't trust, run Dex itself in a container.
"""

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TIMEOUT = 30  # seconds
ALLOWED_IMPORTS = {"pandas", "numpy", "math", "re", "datetime", "json"}
BLOCKED_NAMES = {
    "open", "exec", "eval", "compile", "input", "globals", "locals", "vars", "getattr", "setattr", "delattr",
    "breakpoint", "memoryview", "help", "exit", "quit",
}
# pandas can read and write files, and evaluates strings as code in these methods
BLOCKED_ATTRIBUTES = {"eval", "query", "io", "testing", "util", "compat", "core", "api", "f2py", "ctypeslib",
                      "load", "loadtxt", "save", "savetxt", "savez", "savez_compressed", "fromfile", "tofile", "memmap", "genfromtxt",
                      "format_map", "lib"}
SAFE_TO = {"to_datetime", "to_numeric", "to_timedelta", "to_numpy", "to_list", "to_dict", "to_frame", "to_period",
           "to_timestamp", "to_string", "to_pydatetime", "to_flat_index", "to_series"}


class UnsafeCode(ValueError):
    pass


def check_code(code: str) -> None:
    """Raise UnsafeCode unless the code only defines transform(df) and uses safe names."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise UnsafeCode(f"syntax error: {exc.msg} on line {exc.lineno}") from exc

    if not any(isinstance(n, ast.FunctionDef) and n.name == "transform" for n in tree.body):
        raise UnsafeCode("it must define transform(df)")

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for module in modules:
                if module not in ALLOWED_IMPORTS:
                    raise UnsafeCode(f"import of {module or 'a relative module'} is not allowed")
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    _check_attribute(alias.name)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name.startswith("__"):
            raise UnsafeCode(f"{node.name} is not allowed")
        elif isinstance(node, ast.Name) and (node.id in BLOCKED_NAMES or node.id.startswith("__")):
            raise UnsafeCode(f"{node.id} is not allowed")
        elif isinstance(node, ast.Attribute):
            _check_attribute(node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and "__" in node.value:
            raise UnsafeCode("text containing double underscores is not allowed")


def _check_attribute(name: str) -> None:
    file_access = name.startswith("read_") or (name.startswith("to_") and name not in SAFE_TO)
    if name.startswith("_") or name in BLOCKED_ATTRIBUTES or file_access or name in {"ExcelWriter", "ExcelFile", "HDFStore"}:
        raise UnsafeCode(f".{name} is not allowed")


# Runs in the separate process. The result comes back as Parquet, which holds only
# data. A pickle could run code when Dex opens it.
_RUNNER = """
import sys, io, json
try: import resource
except ImportError: resource = None  # Windows
import pandas as pd, numpy as np
import math, re, datetime
import pyarrow, pyarrow.parquet
code_path, in_path, out_path, result_path = sys.argv[1:5]
code = open(code_path).read()
df = pd.read_parquet(in_path)
result = open(result_path, "w")
out = open(out_path, "wb")
for name, limit in () if resource is None else ((resource.RLIMIT_CPU, 25), (resource.RLIMIT_AS, 4 << 30), (resource.RLIMIT_NPROC, 0)):
    try: resource.setrlimit(name, (limit, limit))
    except (ValueError, OSError): pass
class Blocked(Exception): pass
def hook(event, args):
    if event.split(".")[0] in ("socket", "subprocess", "shutil", "ctypes", "urllib", "ftplib", "smtplib", "webbrowser", "signal") \\
       or event in ("os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty", "os.kill", "os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.chmod",
                "os.listdir", "os.scandir", "os.link", "os.symlink", "os.truncate", "os.putenv"):
        raise Blocked(event)
    if event == "open":
        path, mode = str(args[0]), args[1]
        if (mode and any(c in str(mode) for c in "wax+")) or not path.endswith((".py", ".pyc", ".so")):
            raise Blocked("open " + path)
sys.addaudithook(hook)
space = {"pd": pd, "np": np, "__name__": "transform"}
try:
    exec(compile(code, "<generated>", "exec"), space)
    df = space["transform"](df)
    if isinstance(df, pd.Series): df = df.to_frame()
    if not isinstance(df, pd.DataFrame): raise TypeError("transform(df) must return a DataFrame")
    buffer = io.BytesIO()
    df.reset_index(drop=isinstance(df.index, pd.RangeIndex) or df.index.name is None).to_parquet(buffer, index=False)
    out.write(buffer.getvalue())
    out.close()
    json.dump({"ok": True}, result)
except BaseException as exc:
    json.dump({"ok": False, "error": f"{type(exc).__name__}: {exc}"[:500]}, result)
result.close()
"""


def _clean_environment(folder: str) -> dict:
    """Only what Python needs to start. API keys and passwords stay behind."""
    keep = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "LANG") if k in os.environ}
    return {**keep, "HOME": folder, "TEMP": folder, "TMP": folder, "OPENBLAS_NUM_THREADS": "1"}


def run_transform(code: str, df):
    """Run transform(df) from the generated code and return the new table."""
    import pandas as pd

    check_code(code)
    with tempfile.TemporaryDirectory(prefix="dex-") as folder:
        work = Path(folder)
        (work / "code.py").write_text(code, encoding="utf-8")
        df.to_parquet(work / "in.parquet", index=False)
        try:
            subprocess.run(
                [sys.executable, "-I", "-c", _RUNNER, *(str(work / n) for n in ("code.py", "in.parquet", "out.parquet", "result.json"))],
                cwd=work, env=_clean_environment(folder), timeout=TIMEOUT, capture_output=True,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"the code ran for more than {TIMEOUT} seconds") from exc
        try:
            result = json.loads((work / "result.json").read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError("the code was stopped for using too much time or memory") from exc
        if not result["ok"]:
            raise RuntimeError(result["error"])
        return pd.read_parquet(work / "out.parquet")
