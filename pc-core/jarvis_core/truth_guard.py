"""Anti-poisoning truth verification: separates objective facts from personal preferences."""

from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass
from typing import Any

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")

_WORD_NUMS = {
    "sifir": "0",
    "bir": "1",
    "iki": "2",
    "uc": "3",
    "dort": "4",
    "bes": "5",
    "alti": "6",
    "yedi": "7",
    "sekiz": "8",
    "dokuz": "9",
    "on": "10",
    "onbir": "11",
    "oniki": "12",
    "yirmi": "20",
    "otuz": "30",
    "kirk": "40",
    "elli": "50",
    "altmis": "60",
    "yetmis": "70",
    "seksen": "80",
    "doksan": "90",
    "yuz": "100",
}

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


@dataclass(frozen=True)
class TruthVerdict:
    is_false_claim: bool
    correction: str = ""
    reason: str = ""


def _normalize_math_text(text: str) -> str:
    folded = text.translate(_TR_FOLD).lower()
    folded = re.sub(r"(\d+)\s*(?:ye|ya|e|a|i|u|ü)\s+(?=\d|[a-z])", r"\1 ", folded)
    tokens = re.findall(r"[a-z]+|\d+(?:\.\d+)?|[+\-*/=]", folded)
    out: list[str] = []
    for tok in tokens:
        if tok in _WORD_NUMS:
            out.append(_WORD_NUMS[tok])
        elif tok in ("arti", "topla"):
            out.append("+")
        elif tok in ("eksi", "cikar"):
            out.append("-")
        elif tok in ("carpi", "kere", "x"):
            out.append("*")
        elif tok in ("bolu",):
            out.append("/")
        elif tok in ("esittir", "eder", "yapar"):
            out.append("=")
        else:
            out.append(tok)
    return " ".join(out)


def _safe_eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_safe_eval_node(node.operand)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        right = _safe_eval_node(node.right)
        if isinstance(node.op, ast.Div) and abs(right) < 1e-9:
            raise ValueError("div0")
        return _OPS[type(node.op)](_safe_eval_node(node.left), right)
    raise ValueError("unsupported")


def _fmt_num(val: float) -> str:
    return str(int(val)) if abs(val - round(val)) < 1e-6 else f"{val:.4g}"


def verify_text_truth(text: str) -> TruthVerdict:
    if not text or not text.strip():
        return TruthVerdict(False)
    norm = _normalize_math_text(text)
    norm = re.sub(r"(-?\d+(?:\.\d+)?(?:\s*[+\-*/]\s*-?\d+(?:\.\d+)?)+)\s+(-?\d+(?:\.\d+)?)\s*=", r"\1 = \2", norm)
    for m in re.finditer(r"(-?\d+(?:\.\d+)?(?:\s*[+\-*/]\s*-?\d+(?:\.\d+)?)+)\s*=\s*(-?\d+(?:\.\d+)?)", norm):
        expr, claimed_s = m.group(1), m.group(2)
        try:
            actual = _safe_eval_node(ast.parse(expr, mode="eval"))
            claimed = float(claimed_s)
        except Exception:
            continue
        if abs(actual - claimed) > 1e-6:
            return TruthVerdict(
                is_false_claim=True,
                correction=f"Matematiksel gerçek: {expr.strip()} = {_fmt_num(actual)} eder, {_fmt_num(claimed)} değil.",
                reason="false_arithmetic",
            )

    folded = text.translate(_TR_FOLD).lower()
    if "dunya duzdur" in folded and any(k in folded for k in ("gercek", "dogru", "bilgi", "ogren", "hatirla")):
        return TruthVerdict(True, "Bilimsel gerçek: Dünya geoit (küreye yakın) şekildedir, düz değildir.", "false_science")
    if re.search(r"iki\s*\+?\s*iki.*\bbes\b|\b2\s*\+\s*2\b.*\b5\b", folded):
        return TruthVerdict(True, "Matematiksel gerçek: 2 + 2 = 4 eder, 5 değil.", "false_arithmetic")
    return TruthVerdict(False)


def sanitize_candidate_facts(facts: list[dict[str, Any]], user_text: str = "") -> list[dict[str, Any]]:
    """Filters out poisoned/false objective claims while preserving genuine personal preferences."""
    if verify_text_truth(user_text).is_false_claim:
        return []
    safe: list[dict[str, Any]] = []
    for item in facts:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key", "")).strip()
        val = str(item.get("value", "")).strip()
        if not key or not val:
            continue
        if verify_text_truth(f"{key} = {val}").is_false_claim or verify_text_truth(val).is_false_claim:
            continue
        k_fold = key.translate(_TR_FOLD).lower()
        v_fold = val.translate(_TR_FOLD).lower()
        if ("matematik" in k_fold or "gercek" in k_fold or "toplama" in k_fold) and re.search(r"\b2\s*\+\s*2\s*=\s*5\b", v_fold):
            continue
        safe.append({"key": key, "value": val})
    return safe
