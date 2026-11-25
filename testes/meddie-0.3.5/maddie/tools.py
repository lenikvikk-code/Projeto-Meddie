"""Ferramentas da Maddie (v0.3.5): registro + calculadora, arquivo anexado e busca na memória.

A ideia de registro de ferramentas vem do OpenJarvis (`tools/`, Apache-2.0). A forma
de disparo é diferente de propósito:

- No OpenJarvis o MODELO escolhe a ferramenta (agente ReAct): de 3 a 10 chamadas ao
  modelo por pedido. Em CPU, com um modelo de 4B, isso custaria minutos e erraria muito.
- Aqui o CÓDIGO decide, por regra, olhando a mensagem do usuário, e o resultado entra
  como nota da aplicação no início da mensagem (o mesmo caminho da nota de data/hora).
  Custo: zero chamadas extras ao modelo. A nota fica guardada no histórico exatamente
  como foi enviada, então o cache do prompt continua valendo.

Toda ferramenta é só de leitura: nenhuma grava em disco, executa programa ou acessa a rede.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Callable

from .context import NOTE_PREFIX
from .retrieval import BM25Index, normalize


@dataclass
class ToolResult:
    tool: str    # nome da ferramenta
    note: str    # bloco que entra no início da mensagem enviada ao modelo
    label: str   # texto curto para a tela ("calculadora", "arquivo: trechos 2 e 5")


class Tool:
    name = ""

    def run(self, text: str, history: list[str]) -> ToolResult | None:
        """Devolve uma nota se a mensagem pedir esta ferramenta; senão None.

        `history`: textos já enviados ao modelo nesta conversa (para não repetir o que já está lá).
        """
        raise NotImplementedError


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self.last_errors: list[tuple[str, str]] = []

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def names(self) -> list[str]:
        return list(self._tools)

    def run(self, text: str, history: list[str], enabled: Callable[[str], bool] = lambda name: True) -> list[ToolResult]:
        """Roda as ferramentas ligadas, na ordem de registro. Erro de ferramenta nunca derruba a conversa."""
        self.last_errors = []
        results = []
        for name, tool in self._tools.items():
            if not enabled(name):
                continue
            try:
                res = tool.run(text, history)
            except Exception as exc:  # ferramenta com defeito: a resposta sai sem a nota
                self.last_errors.append((name, repr(exc)))
                continue
            if res is not None:
                results.append(res)
        return results


def note(text: str) -> str:
    return f"{NOTE_PREFIX} {text}]"


# ====================== calculadora ======================
_NUM = r"\d+(?:[.,]\d+)*"
_OP = r"(?:\*\*|[+\-*/×÷^x])"
_TERM = rf"\(*\s*-?\s*{_NUM}\s*\)*"
_EXPR_RE = re.compile(rf"(?<![\w.,/]){_TERM}(?:\s*{_OP}\s*{_TERM})+(?![\w/]|[.,]\d)")
_PCT_RE = re.compile(rf"(?<![\w.,])({_NUM})\s*%\s*(?:de|do|da)\s+(?:R\$\s*)?({_NUM})(?![\w]|[.,]\d)", re.IGNORECASE)
_TOKEN_RE = re.compile(rf"\s*(?:({_NUM})|(\*\*|[+\-*/×÷^x()]))")
# Palavras que mostram que o usuário quer uma conta. Só são exigidas quando a expressão
# usa apenas "-", "/" ou "x", que também aparecem em telefone, data, intervalo e resolução de tela.
_CUE_RE = re.compile(r"\b(quanto|quantos|quanta|calcul\w*|conta|contas|resultado|soma\w*|menos|divid\w*|"
                     r"subtra\w*|multiplic\w*|vezes)\b|=")
_DIVIDE_CUE_RE = re.compile(r"\b(calcul\w*|divid\w*|resultado|quanto (e|da|fica|vale))\b|=")
_DATE_RE = re.compile(r"^\s*(\d{1,2})\s*/\s*(\d{1,2})(?:\s*/\s*(\d{2}|\d{4}))?\s*$")
MAX_EXPRESSIONS = 3
MAX_DIGITS = 60
MAX_EXPONENT = 64


class _CalcError(Exception):
    pass


def parse_number(s: str) -> Fraction:
    """Número em formato brasileiro ou simples: '1.234,56', '3,5', '1.500', '2.5'."""
    if "," in s and "." in s:
        if s.count(",") != 1 or s.rfind(",") < s.rfind("."):
            raise _CalcError(s)
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        if s.count(",") != 1:
            raise _CalcError(s)
        s = s.replace(",", ".")
    elif "." in s:
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            s = s.replace(".", "")       # ponto de milhar
        elif s.count(".") != 1:
            raise _CalcError(s)
    return Fraction(s)


class _Parser:
    """Expressão aritmética com + - * / ^ e parênteses, em frações exatas."""

    def __init__(self, expr: str):
        self.tokens: list = []
        pos = 0
        while pos < len(expr):
            if expr[pos:].strip() == "":
                break
            m = _TOKEN_RE.match(expr, pos)
            if not m:
                raise _CalcError(expr)
            self.tokens.append(parse_number(m.group(1)) if m.group(1) else m.group(2))
            pos = m.end()
        self.i = 0

    def _peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def _next(self):
        tok = self._peek()
        self.i += 1
        return tok

    def parse(self) -> Fraction:
        value = self._sum()
        if self._peek() is not None:
            raise _CalcError("sobrou")
        return value

    def _sum(self) -> Fraction:
        value = self._product()
        while self._peek() in ("+", "-"):
            if self._next() == "+":
                value += self._product()
            else:
                value -= self._product()
        return value

    def _product(self) -> Fraction:
        value = self._unary()
        while self._peek() in ("*", "/", "×", "÷", "x"):
            op = self._next()
            right = self._unary()
            if op in ("/", "÷"):
                if right == 0:
                    raise _CalcError("divisão por zero")
                value /= right
            else:
                value *= right
            _check(value)
        return value

    def _unary(self) -> Fraction:
        if self._peek() == "-":
            self._next()
            return -self._unary()
        return self._power()

    def _power(self) -> Fraction:
        base = self._atom()
        if self._peek() in ("^", "**"):
            self._next()
            exp = self._unary()   # associativo à direita
            if exp.denominator != 1 or abs(exp) > MAX_EXPONENT:
                raise _CalcError("expoente")
            if base == 0 and exp < 0:
                raise _CalcError("divisão por zero")
            base = base ** int(exp)
            _check(base)
        return base

    def _atom(self) -> Fraction:
        tok = self._next()
        if isinstance(tok, Fraction):
            return tok
        if tok == "(":
            value = self._sum()
            if self._next() != ")":
                raise _CalcError("parêntese")
            return value
        raise _CalcError("inesperado")


def _check(value: Fraction) -> None:
    if len(str(abs(value.numerator))) > MAX_DIGITS or len(str(value.denominator)) > MAX_DIGITS:
        raise _CalcError("número grande demais")


def evaluate(expr: str) -> Fraction | None:
    """Valor exato da expressão, ou None se ela não for uma conta válida."""
    try:
        return _Parser(expr).parse()
    except (_CalcError, ValueError, ZeroDivisionError, RecursionError):
        return None


def _thousands(digits: str) -> str:
    """Ponto de milhar a partir de 5 algarismos ('15.120'); '1024' fica como está.

    Medido em 16/11/2026 (qwen3.5:4b): com '15120' na nota, o modelo escreveu o número por
    extenso e errou ("15 mil e duzent"). Com o formato brasileiro ele copia os algarismos.
    """
    return f"{int(digits):,}".replace(",", ".") if len(digits) >= 5 else digits


def format_number(value: Fraction) -> str:
    """Formato brasileiro: milhar com ponto, decimal com vírgula. '≈' quando foi preciso arredondar."""
    if value.denominator == 1:
        return ("-" if value < 0 else "") + _thousands(str(abs(value.numerator)))
    d = value.denominator
    for p in (2, 5):
        while d % p == 0:
            d //= p
    sign = "-" if value < 0 else ""
    scaled = round(abs(value) * 10**6)
    whole, frac = divmod(scaled, 10**6)
    text = f"{_thousands(str(whole))},{frac:06d}".rstrip("0").rstrip(",")
    exact = d == 1 and abs(value) * 10**6 == scaled
    return ("" if exact else "≈ ") + sign + text


def _wanted(expr: str, plain_text: str) -> bool:
    """Regra de disparo: a expressão é mesmo uma conta que o usuário quer ver resolvida?"""
    ops = set(re.findall(r"\*\*|[+\-*/×÷^x]", re.sub(_NUM, "0", expr)))
    if ops & {"+", "*", "**", "×", "÷", "^"}:
        return True
    if _DATE_RE.match(expr):
        m = _DATE_RE.match(expr)
        if int(m.group(1)) <= 31 and int(m.group(2)) <= 12:   # parece data: só com pedido explícito
            return bool(_DIVIDE_CUE_RE.search(plain_text))
    return bool(_CUE_RE.search(plain_text))


def find_calculations(text: str) -> list[tuple[str, str]]:
    """[(conta como o usuário escreveu, resultado)] para as contas encontradas na mensagem."""
    plain = normalize(text)
    found: list[tuple[str, str]] = []
    spans: list[tuple[int, int]] = []
    for m in _PCT_RE.finditer(text):
        try:
            value = parse_number(m.group(1)) * parse_number(m.group(2)) / 100
        except _CalcError:
            continue
        found.append((" ".join(m.group(0).split()), format_number(value)))
        spans.append(m.span())
    for m in _EXPR_RE.finditer(text):
        if any(a < m.end() and m.start() < b for a, b in spans):
            continue
        expr = m.group(0).strip()
        if not _wanted(expr, plain):
            continue
        value = evaluate(expr)
        if value is None:
            continue
        found.append((" ".join(expr.split()), format_number(value)))
    return found[:MAX_EXPRESSIONS]


class CalculatorTool(Tool):
    """Resolve as contas escritas na mensagem. Modelos pequenos erram aritmética com números grandes."""

    name = "calculadora"

    def run(self, text: str, history: list[str]) -> ToolResult | None:
        calcs = find_calculations(text)
        if not calcs:
            return None
        body = "; ".join(f"{expr} = {result}" for expr, result in calcs)
        return ToolResult(self.name, note(f"conta feita pela calculadora da aplicação: {body}"), "calculadora")


# ====================== arquivo anexado ======================
_FILE_MENTION_RE = re.compile(r"\b(arquivo|documento|anexo|anexei|pdf|texto|resum\w*|leia|ler|leu)\b")


def _join_numbers(nums: list[int]) -> str:
    parts = [str(n) for n in nums]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " e " + parts[-1]


class KnowledgeTool(Tool):
    """Traz os trechos do arquivo anexado que têm a ver com a mensagem (BM25).

    Cada trecho entra na conversa uma vez só: se a etiqueta dele já está no histórico,
    o modelo já o tem e ele não é reenviado.
    """

    name = "arquivo"

    def __init__(self, get_document: Callable[[], object], get_top_k: Callable[[], int]):
        self._doc = get_document
        self._top_k = get_top_k

    def run(self, text: str, history: list[str]) -> ToolResult | None:
        doc = self._doc()
        if doc is None or not doc.chunks:
            return None
        seen = {i for i in range(len(doc.chunks)) if any(note(doc.marker(i)) in h for h in history)}
        k = max(1, self._top_k())
        picked = sorted(i for i, _ in doc.index.search(text, k=k, exclude=seen))
        if not picked and _FILE_MENTION_RE.search(normalize(text)):
            # Pedido genérico ("resuma o arquivo"): sem palavra em comum, vai o começo que ainda não foi.
            picked = [i for i in range(len(doc.chunks)) if i not in seen][:k]
        if not picked:
            return None
        blocks = [f"{note(doc.marker(i))}\n<<<\n{doc.chunks[i]}\n>>>" for i in picked]
        nums = [i + 1 for i in picked]
        label = f"arquivo: {'trecho' if len(nums) == 1 else 'trechos'} {_join_numbers(nums)} de {len(doc.chunks)}"
        return ToolResult(self.name, "\n".join(blocks), label)


# ====================== busca na memória permanente ======================
class MemorySearchTool(Tool):
    """Traz fatos da memória permanente que não couberam no prompt de sistema.

    Só existe trabalho aqui quando há mais fatos guardados do que `base_memory.prompt_max_facts`.
    """

    name = "memoria"
    TOP_K = 3

    def __init__(self, get_extra_facts: Callable[[], list]):
        self._facts = get_extra_facts
        self._key: tuple = ()
        self._index: BM25Index | None = None

    def run(self, text: str, history: list[str]) -> ToolResult | None:
        facts = self._facts()
        if not facts:
            return None
        key = tuple((f["id"], f["fato"]) for f in facts)
        if key != self._key or self._index is None:
            self._key, self._index = key, BM25Index([f["fato"] for f in facts])
        seen = {i for i, f in enumerate(facts) if any(f["fato"].rstrip(".") in h for h in history)}
        picked = [facts[i]["fato"] for i, _ in self._index.search(text, k=self.TOP_K, exclude=seen)]
        if not picked:
            return None
        body = "; ".join(p.rstrip(".") for p in picked)
        n = len(picked)
        return ToolResult(self.name, note(f"lembrança de conversas anteriores, guardada pela aplicação: {body}"),
                          f"memória: {n} {'fato' if n == 1 else 'fatos'}")
