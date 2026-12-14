"""Comandos deliberadamente restritos. Texto ambíguo volta ao modelo."""
from __future__ import annotations

import ast
import operator
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, DecimalException, localcontext

from .context import DIAS, MESES


@dataclass(frozen=True)
class Intent:
    action: str
    reply: str = ""


def normalize(text):
    plain = unicodedata.normalize("NFD", text.casefold())
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).split())


COMMANDS = {
    "parar": "stop", "pare de falar": "stop", "interromper resposta": "stop",
    "ativar modo voz": "voice_on", "ligar modo voz": "voice_on",
    "desativar modo voz": "voice_off", "voltar ao chat": "voice_off",
    "abrir ajustes": "settings", "abrir diagnostico": "diagnostics",
    "ocultar barra lateral": "hide_sidebar", "mostrar barra lateral": "show_sidebar",
    "estado da meddie": "status", "status da meddie": "status",
}
UNITS = {
    "mm": ("length", "0.001"), "cm": ("length", "0.01"), "m": ("length", "1"),
    "km": ("length", "1000"), "m2": ("area", "1"), "cm2": ("area", "0.0001"),
    "ha": ("area", "10000"), "g": ("mass", "0.001"), "kg": ("mass", "1"),
    "t": ("mass", "1000"), "ml": ("volume", "0.001"), "l": ("volume", "1"),
    "m3": ("volume", "1000"), "s": ("time", "1"), "min": ("time", "60"),
    "h": ("time", "3600"),
}
ALIASES = {"metros": "m", "metro": "m", "quilometros": "km", "centimetros": "cm",
           "litros": "l", "quilos": "kg", "gramas": "g", "horas": "h", "minutos": "min",
           "segundos": "s", "metros quadrados": "m2", "metros cubicos": "m3"}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def number(value):
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _calculate(node, expr):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Decimal(ast.get_source_segment(expr, node))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _calculate(node.operand, expr)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](_calculate(node.left, expr), _calculate(node.right, expr))
    raise ValueError("Expressão não suportada")


def route(text: str, now=None) -> Intent | None:
    if len(text) > 160:
        return None
    q = normalize(text).rstrip(" ?!.")
    q = re.sub(r"^meddie[, ]+", "", q)
    if q in COMMANDS:
        return Intent(COMMANDS[q])
    clock = now or datetime.now().astimezone()
    if q in ("que horas sao", "que hora e", "qual a hora", "qual o horario agora", "hora atual"):
        return Intent("answer", clock.strftime("%H:%M"))
    if q in ("qual o dia da semana", "que dia da semana e hoje", "qual dia da semana e hoje"):
        return Intent("answer", DIAS[clock.weekday()].capitalize() + ".")
    if q in ("qual a data de hoje", "qual e a data de hoje", "que dia e hoje", "data de hoje", "data atual"):
        return Intent("answer", f"{DIAS[clock.weekday()].capitalize()}, {clock.day} de {MESES[clock.month-1]} de {clock.year}.")
    if re.fullmatch(r"(?:\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}-\d{1,2}-\d{1,2})", q):
        return None
    q = re.sub(r"^(?:quanto (?:e|da|sao)|(?:diga|me diga) (?:so |apenas )?o resultado de|calcule|converta|converter) ", "", q)
    q = q.replace("²", "2").replace("³", "3")
    conv = re.fullmatch(r"(-?\d{1,12}(?:,\d{1,8})?) *([a-z][a-z0-9 ]*?) (?:em|para) ([a-z][a-z0-9 ]*)", q)
    if conv:
        value, src, dst = conv.groups()
        src, dst = ALIASES.get(src, src), ALIASES.get(dst, dst)
        if src in UNITS and dst in UNITS and UNITS[src][0] == UNITS[dst][0]:
            converted = Decimal(value.replace(",", ".")) * Decimal(UNITS[src][1]) / Decimal(UNITS[dst][1])
            return Intent("answer", f"{number(converted)} {dst.replace('2', '²').replace('3', '³')}")
        return None
    for word, op in (("vezes", "*"), ("dividido por", "/"), ("mais", "+"), ("menos", "-"), ("×", "*"), ("÷", "/"), ("x", "*")):
        q = q.replace(word, op)
    if not re.fullmatch(r"[\d(), +*/-]{3,96}", q) or not re.search(r"\d\s*[+*/-]", q):
        return None
    try:
        expr = q.replace(",", ".")
        node = ast.parse(expr, mode="eval").body
        if not isinstance(node, ast.BinOp):
            return None
        with localcontext() as ctx:
            ctx.prec = 24
            return Intent("answer", number(_calculate(node, expr)))
    except (DecimalException, ValueError, SyntaxError):
        return None

