"""Preparação incremental de texto para fala em português brasileiro."""

from __future__ import annotations

from datetime import date
import re

from .textfilter import strip_emoji


_PRIVATE = re.compile(
    r"<(think|analysis|system|tool_call|tool_response)\b[^>]*>.*?(?:</\1\s*>|\Z)"
    r"|```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)|`[^`]*(?:`|\Z)"
    r"|\[(?:Aplicação|Sistema|System):[^\]]*(?:\]|\Z)|<\|.*?(?:\|>|\Z)", re.I | re.S
)
_BOUNDARIES = re.compile(
    _PRIVATE.pattern + r"|\[[^\]]*\]\([^)]*(?:\)|\Z)|(?P<end>[.!?…]+[”’\"')\]]*|\n{2,})",
    re.I | re.S,
)
_ABBREV = re.compile(
    r"(?i)(?:\b(?:sr|sra|srta|prof|profa|dr|dra|eng|arq|av|ex|aprox|tel|pág|art|nº|etc|obs|ref)|\b[A-Z])\.$"
)


class SentenceBuffer:
    """Aguarda o caractere seguinte para distinguir um ponto de um decimal."""

    def __init__(self):
        self._pending = ""

    def feed(self, chunk: str) -> list[str]:
        self._pending += chunk
        return self._take(False)

    def finish(self) -> list[str]:
        return self._take(True)

    def _take(self, final: bool) -> list[str]:
        text = self._pending
        start = 0
        sentences = []
        for match in _BOUNDARIES.finditer(text):
            if not match["end"]:
                continue
            end = match.end()
            if end == len(text) and not final:
                break
            if end < len(text) and not text[end].isspace() and not match["end"].startswith("\n"):
                continue
            part = text[start:end].strip()
            if match.group().startswith(".") and _ABBREV.search(part):
                continue
            if "..." in match.group() or "…" in match.group():
                remainder = text[end:].lstrip()
                if not remainder or remainder[0].islower():
                    continue
            cleaned = _PRIVATE.sub(" ", part).strip()
            if cleaned:
                sentences.append(cleaned)
            start = end
        self._pending = text[start:]
        if final:
            tail = _PRIVATE.sub(" ", self._pending).strip()
            self._pending = ""
            if tail:
                sentences.append(tail)
        return sentences


_UNITS = ("zero um dois três quatro cinco seis sete oito nove dez onze doze treze "
          "quatorze quinze dezesseis dezessete dezoito dezenove").split()
_TENS = "zero dez vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split()
_HUNDREDS = ("zero cento duzentos trezentos quatrocentos quinhentos seiscentos "
             "setecentos oitocentos novecentos").split()
_MONTHS = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()


def _number(n: int) -> str:
    if n < 20:
        return _UNITS[n]
    if n == 100:
        return "cem"
    if n < 1000:
        base, labels = (10, _TENS) if n < 100 else (100, _HUNDREDS)
        whole, rest = divmod(n, base)
        return labels[whole] + (" e " + _number(rest) if rest else "")
    if n >= 10**12:
        return " ".join(_UNITS[int(d)] for d in str(n))
    for base, singular, plural in (
        (10**9, "um bilhão", "bilhões"), (10**6, "um milhão", "milhões"), (1000, "mil", "mil")
    ):
        if n >= base:
            count, rest = divmod(n, base)
            prefix = singular if count == 1 else _number(count) + " " + plural
            if not rest:
                return prefix
            return prefix + (" e " if rest < 100 or rest % 100 == 0 else " ") + _number(rest)


def _decimal(value: str) -> str:
    whole, _, fraction = value.replace(".", "").partition(",")
    text = _number(int(whole))
    if fraction:
        decimal = " ".join(_UNITS[int(x)] for x in fraction) if fraction.startswith("0") else _number(int(fraction))
        text += " vírgula " + decimal
    return text


def _currency(match: re.Match) -> str:
    amount = int(match[1].replace(".", ""))
    cents = int((match[2] or "").ljust(2, "0"))
    parts = []
    if amount or not cents:
        unit = "real" if amount == 1 else "reais"
        connector = " de " if amount and amount % 1000000 == 0 else " "
        parts.append(_number(amount) + connector + unit)
    if cents:
        parts.append(_number(cents) + (" centavo" if cents == 1 else " centavos"))
    return " e ".join(parts)


def _date(match: re.Match) -> str:
    day, month, year = map(int, match.groups())
    if year < 100:
        year += 2000
    try:
        date(year, month, day)
    except ValueError:
        return match.group()
    return f"{_number(day)} de {_MONTHS[month - 1]} de {_number(year)}"


def _clock(match: re.Match) -> str:
    hour, minute = map(int, match.groups())
    label = {1: "uma hora", 2: "duas horas"}.get(hour, _number(hour) + " horas")
    if minute:
        label += " e " + _number(minute) + (" minuto" if minute == 1 else " minutos")
    return label


_MEASURES = {
    "m²": ("metro quadrado", "metros quadrados"), "m³": ("metro cúbico", "metros cúbicos"),
    "m": ("metro", "metros"), "km": ("quilômetro", "quilômetros"), "cm": ("centímetro", "centímetros"),
    "mm": ("milímetro", "milímetros"), "kg": ("quilo", "quilos"), "g": ("grama", "gramas"),
    "l": ("litro", "litros"), "ml": ("mililitro", "mililitros"), "°c": ("grau Celsius", "graus Celsius"),
    "ms": ("milissegundo", "milissegundos"), "h": ("hora", "horas"), "s": ("segundo", "segundos"),
}
_ABBREVIATIONS = {
    "sr.": "senhor", "sra.": "senhora", "dr.": "doutor", "dra.": "doutora",
    "eng.": "engenheiro", "av.": "avenida", "aprox.": "aproximadamente", "ex.": "exemplo",
    "art.": "artigo", "pág.": "página", "etc.": "etcétera",
}
_NUMBER = r"(?:\d{1,3}(?:\.\d{3}){1,4}|\d{1,15})"
_MEASURE_PATTERN = re.compile(r"\b(" + _NUMBER + r"(?:,\d{1,9})?)\s*(" + "|".join(_MEASURES) + r")\b", re.I)


def _measure(match: re.Match) -> str:
    value, unit = match[1], match[2].lower()
    if unit == "h" and value in ("1", "2"):
        return "uma hora" if value == "1" else "duas horas"
    return _decimal(value) + " " + _MEASURES[unit][value != "1"]


def prepare_speech(text: str) -> str:
    """Remove detalhes visuais e lê números em português, somente na saída de voz."""
    text = strip_emoji(_PRIVATE.sub(" ", text))
    text = re.sub(r"<[^>]*>", " ", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?i)(?:https?://|www\.)\S+|[\w.+-]+@[\w.-]+\.\w+|(?:[A-Z]:[\\/]|(?<!\w)/|\\\\)\S+", " ", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}|[-+>•]|\d+\.)\s+", "", text)
    text = re.sub(r"[*_~#|]", " ", text)
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b", _date, text)
    text = re.sub(r"\b([01]?\d|2[0-3])[:h]([0-5]\d)\b", _clock, text)
    text = re.sub(r"R\$\s*(" + _NUMBER + r")(?:,(\d{1,2}))?(?!\d)", _currency, text)
    text = re.sub(r"\b(" + _NUMBER + r"(?:,\d{1,9})?)\s*%", lambda m: _decimal(m[1]) + " por cento", text)
    text = _MEASURE_PATTERN.sub(_measure, text)
    text = re.sub(r"\b[A-Za-zÀ-ÿ]+\.", lambda m: _ABBREVIATIONS.get(m.group().lower(), m.group()), text)
    text = re.sub(r"\b(?:DRE|DFC|CPF|CNPJ|MCP|IA|PDF|API|ICMS|ISS|NFS|NF|XML|CPU|RAM)\b", lambda m: " ".join(m.group()), text)
    text = re.sub(r"\s+([.,;:!?])", r"\1", " ".join(text.split()))
    return text if re.search(r"\w", text) else ""
