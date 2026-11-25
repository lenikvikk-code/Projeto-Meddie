"""Busca por relevância (BM25) só com a biblioteca padrão.

v0.3.5. Inspirado no backend BM25 da memória do OpenJarvis (Apache-2.0), reescrito
para a Maddie: sem dependências, sem embeddings (um segundo modelo na RAM disputaria
memória com o modelo de conversa) e com normalização para português.

Usado para escolher trechos de um arquivo anexado e fatos da memória permanente
que têm a ver com a mensagem do usuário.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

K1 = 1.5
B = 0.75
STEM_CHARS = 6   # radical grosseiro: "contrato", "contratos" e "contratual" viram "contra"
MIN_TOKEN = 3

STOPWORDS = frozenset("""
que para com por uma uns umas dos das nos nas pelo pela pelos pelas aos seu sua seus suas meu minha
meus minhas este esta estes estas esse essa esses essas isso isto aquilo aquele aquela ele ela eles
elas voce voces nao sim mais menos muito muita muitos muitas tambem como quando onde qual quais quem
porque pois mas entao sobre entre ate sem ser sao foi era eram tem tinha ter estar esta estao estava
fazer faz fez pode podem vai vou ira num numa the and for
""".split())


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def tokenize(text: str) -> list[str]:
    """Palavras sem acento, sem palavras vazias, cortadas no radical."""
    out = []
    for word in re.findall(r"[a-z0-9]+", normalize(text)):
        if len(word) < MIN_TOKEN or word in STOPWORDS:
            continue
        out.append(word if word.isdigit() else word[:STEM_CHARS])
    return out


class BM25Index:
    """Índice BM25 sobre uma lista fixa de textos."""

    def __init__(self, texts: list[str]):
        self._docs = [Counter(tokenize(t)) for t in texts]
        self._len = [sum(c.values()) for c in self._docs]
        self._avg = (sum(self._len) / len(self._len)) if self._len else 0.0
        df: Counter = Counter()
        for c in self._docs:
            df.update(c.keys())
        n = len(self._docs)
        self._idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def __len__(self) -> int:
        return len(self._docs)

    def scores(self, query: str) -> list[float]:
        terms = set(tokenize(query))
        out = []
        for c, length in zip(self._docs, self._len):
            s = 0.0
            for t in terms:
                f = c.get(t, 0)
                if f:
                    norm = f + K1 * (1 - B + B * length / (self._avg or 1.0))
                    s += self._idf[t] * f * (K1 + 1) / norm
            out.append(s)
        return out

    def search(self, query: str, k: int = 3, exclude: set[int] | frozenset = frozenset()) -> list[tuple[int, float]]:
        """Até k índices com pontuação > 0, do mais relevante para o menos. Empate: o que vem antes."""
        ranked = sorted(((s, -i) for i, s in enumerate(self.scores(query)) if s > 0 and i not in exclude),
                        reverse=True)
        return [(-neg_i, s) for s, neg_i in ranked[:k]]
