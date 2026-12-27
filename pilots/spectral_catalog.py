"""Versioned candidate spectral registry. Formulas use physical surface reflectance, not DN.

The six core indices retain their original SQL parameters/mask. Additional indices are
explicit opt-in candidates; they do not enlarge the daily production download by default.
Immutable definitions shared through the JSON catalog; no images or credentials.
"""
import math
import json
import re
from pathlib import Path

CATALOG = json.loads((Path(__file__).parent/"spectral_catalog.json").read_text(encoding="utf-8"))
VERSION = CATALOG["version"]
BAND_RESOLUTION = CATALOG["bands"]
INDICES = {row["id"]:row for row in CATALOG["indices"]}
CORE = tuple(row["id"] for row in CATALOG["indices"] if row["core"])
ALIASES = CATALOG["aliases"]

def resolve(name):
    key=ALIASES.get(name,name)
    if key not in INDICES: raise ValueError("Unknown spectral index")
    return key

def js_expr(expr):
    # Expressions are trusted, versioned registry data; only replace exact band tokens.
    return re.sub(r"\bB(?:0[1-9]|1[012]|8A)\b", lambda m:"s."+m.group(),expr).replace("sqrt(","Math.sqrt(")

def specs():
    return {k:(r["resolution_m"],tuple(r["bands"]),js_expr(r["numerator"]),js_expr(r["denominator"])) for k,r in INDICES.items()}

def evaluate(name,reflectance,scl,valid=True):
    """Provider-neutral scalar check; suitable for aligned numerical samples in any engine.
    Formula strings are parsed from this checked, offline catalog only.
    """
    import ast
    import operator
    row=INDICES[resolve(name)]
    if not valid or scl not in row["scl"]: return None
    if not all(type(reflectance.get(k)) in (int,float) and math.isfinite(reflectance[k]) and reflectance[k]>=0 for k in row["bands"]):return None
    ops={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,ast.Pow:operator.pow}
    def ev(n):
        if isinstance(n,ast.Constant) and type(n.value) in (int,float):return n.value
        if isinstance(n,ast.Name) and n.id in row["bands"]:return reflectance[n.id]
        if isinstance(n,ast.BinOp) and type(n.op) in ops:return ops[type(n.op)](ev(n.left),ev(n.right))
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.USub):return -ev(n.operand)
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="sqrt" and len(n.args)==1 and not n.keywords:return math.sqrt(ev(n.args[0]))
        raise ValueError("Unsupported registry formula")
    try:
        n=ev(ast.parse(row["numerator"],mode="eval").body)
        d=ev(ast.parse(row["denominator"],mode="eval").body)
        if not math.isfinite(d) or (abs(d) if row["denominator_policy"]=="nonzero" else d)<=1e-6:return None
        v=n/d
        return v if math.isfinite(v) else None
    except (ValueError,ZeroDivisionError,OverflowError):return None
