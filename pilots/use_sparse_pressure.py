"""Solve the pressure of the pinned shared engine with cfd_sparse_pressure.py.

The engine factorizes the matrix directly, which needs more memory than one runner has on fine meshes.
The matrix is the same; only its solution changes. cfd-recover-missing.yml applies the same replacement.
"""
import shutil
import sys
from pathlib import Path


def apply(folder):
    engine = Path(folder) / "engine.py"
    text = engine.read_text(encoding="utf-8")
    first, last = "        rows=[]; cols=[]; vals=[]; diag=np.zeros(self.mask.sum());", "self.project(1.)"
    if text.count(first) != 1:
        raise ValueError("The shared engine changed: review the replacement")
    start = text.index(first)
    end = text.index(last, start) + len(last)
    new = ("        from cfd_sparse_pressure import build_pressure_solver\n"
           "        self.solve=build_pressure_solver(ids,self.mask,(self.mx,self.my,self.mz),(grid.dx,grid.dx,grid.dz))\n"
           "        self.project(1.)")
    engine.write_text(text[:start] + new + text[end:], encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("cfd_sparse_pressure.py"), engine.with_name("cfd_sparse_pressure.py"))


if __name__ == "__main__":
    apply(sys.argv[1])
