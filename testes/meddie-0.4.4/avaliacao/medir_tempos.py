"""Tempos comparáveis entre versões (v0.4.1): abertura a frio, modelo carregado, retomada longa.

Roda o motor (ChatSession) da pasta indicada em --codigo, com o config.json DESTA pasta
(Meddie 0.4), para comparar versões com os mesmos parâmetros. Conversa SINTÉTICA; não lê
conversas nem memória do usuário. Rode na tomada, com o app fechado.

  python avaliacao/medir_tempos.py --codigo "..\\Testes\\maddie 0.4.0" --rotulo v040
  python avaliacao/medir_tempos.py --rotulo v041
  python avaliacao/medir_tempos.py --rotulo fumaca --retomada-tokens 1500 --carregado 1

Cenários:
- fria: modelo fora da RAM -> preparo (carga + abertura) e 1ª resposta.
- carregado: respostas seguintes na mesma conversa (cache quente).
- retomada: outra conversa, longa (--retomada-tokens), reaberta com o modelo já carregado,
  como ao clicar numa conversa salva -> preparo e 1ª resposta. Na 0.4.0 o preparo relê tudo;
  na 0.4.1 relê só resumo + recentes.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

SENTENCES = [
    "Hoje fui ao mercado e comprei frutas para a semana.",
    "Estou pensando em reorganizar a estante da sala no fim de semana.",
    "Li um artigo sobre energia solar e fiquei curioso com o custo das placas.",
    "Meu time perdeu de novo, mas o segundo tempo foi melhor.",
    "Preciso lembrar de pagar a conta de luz até sexta.",
    "Vi um documentário sobre o fundo do mar e os peixes que brilham.",
    "Estou testando uma receita de pão de fermentação natural.",
    "Andei pensando se vale a pena trocar o celular este ano.",
]
REPLIES = [
    "Faz sentido. Planejar a semana assim economiza tempo e dinheiro.",
    "Boa ideia; separar por assunto costuma deixar tudo mais fácil de achar.",
    "O preço caiu bastante nos últimos anos, mas depende do consumo da casa.",
    "Pelo menos houve reação; às vezes o resultado vem na próxima rodada.",
    "Anotado. Deixar programado no banco evita esquecer.",
    "A bioluminescência é fascinante: muitos usam para atrair presas.",
    "Fermentação natural pede paciência, mas o sabor compensa.",
    "Se o atual ainda atende bem, esperar um modelo novo pode valer mais.",
]


def make_session(mod, cfg, persona):
    return mod.ChatSession(cfg, persona, HERE)


def stats_row(session, label):
    st = session.last.stats
    return {"cenario": label, "primeiro_token_s": round(session.last.ttft_s, 2),
            "total_s": round(session.last.total_s, 2), "carga_s": round(st.load_s, 2),
            "prompt_s": round(st.prompt_eval_s, 2), "tokens_prompt": st.prompt_tokens,
            "tok_s": round(st.tokens_per_s, 2)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--codigo", default=str(HERE), help="pasta da versão a medir (tem a pasta maddie/)")
    ap.add_argument("--rotulo", default="")
    ap.add_argument("--retomada-tokens", type=int, default=9000)
    ap.add_argument("--carregado", type=int, default=3, help="respostas com o modelo carregado")
    args = ap.parse_args()

    code = Path(args.codigo).resolve()
    sys.path.insert(0, str(code))
    try:  # v0.4.1: o Windows não suspende no meio da medição (só vale enquanto o script roda)
        from maddie import power as _power
        _power.keep_awake(True)
    except ImportError:
        pass
    import maddie  # noqa: E402
    from maddie import config, engine, personality  # noqa: E402
    from maddie.ollama_client import OllamaClient  # noqa: E402

    cfg = config.load(HERE / "config.json")
    changes = {"base_memory_enabled": False}
    if any(f.name == "traces_enabled" for f in dataclasses.fields(cfg)):
        changes["traces_enabled"] = False
    cfg = dataclasses.replace(cfg, **changes)
    persona = personality.load_persona(HERE / cfg.persona_file)
    print(f"Código: {code} (versão {maddie.__version__}) | modelo {cfg.model} | num_ctx {cfg.num_ctx}")

    client = OllamaClient(cfg)
    client.ensure_ready()
    for m in client.running_models():
        client.unload_model_named(m.get("name", ""))
    time.sleep(2)
    rows = []

    # 1) fria
    s = make_session(engine, cfg, persona)
    t0 = time.perf_counter()
    s.warm_up()
    prep = time.perf_counter() - t0
    "".join(s.reply("Oi, tudo bem?"))
    rows.append(stats_row(s, "fria") | {"preparo_s": round(prep, 2)})
    print(f"fria: preparo {prep:.1f}s, 1º token {rows[-1]['primeiro_token_s']}s")

    # 2) carregado
    for i in range(args.carregado):
        "".join(s.reply(SENTENCES[i % len(SENTENCES)]))
        rows.append(stats_row(s, "carregado"))
    loaded = [r["primeiro_token_s"] for r in rows if r["cenario"] == "carregado"]
    print(f"carregado: 1º token {loaded}")

    # 3) retomada de conversa longa (estado salvo sintético, sem passar pelo modelo)
    src = make_session(engine, cfg, persona)
    i = 0
    while src.memory.tokens() < args.retomada_tokens:
        u = f"{SENTENCES[i % len(SENTENCES)]} (dia {i + 1})"
        src.memory.add_exchange(u, REPLIES[i % len(REPLIES)], u, auto_trim=False)
        i += 1
    src.memory.add_exchange("Meu nome é Rafael e moro em Natal.", "Prazer, Rafael.", auto_trim=False)
    state = src.export_state()
    r = make_session(engine, cfg, persona)
    r.load_state(state)
    live = r.memory.tokens()
    t0 = time.perf_counter()
    r.warm_up()
    prep = time.perf_counter() - t0
    prep_tokens = r.last.stats.prompt_tokens if hasattr(r, "last") else 0
    reply = "".join(r.reply("Como eu me chamo e onde moro?"))
    rows.append(stats_row(r, "retomada") | {"preparo_s": round(prep, 2), "historico_salvo_tokens": src.memory.tokens(),
                                             "historico_lido_tokens": live,
                                             "lembrou_nome_cidade": "rafael" in reply.lower() and "natal" in reply.lower()})
    print(f"retomada: histórico salvo {src.memory.tokens()} tokens, lido {live}; preparo {prep:.1f}s, "
          f"1º token {rows[-1]['primeiro_token_s']}s; lembrou nome e cidade: {rows[-1]['lembrou_nome_cidade']}")

    mem_mb = next((m.get("size", 0) for m in client.running_models() if m.get("name") == cfg.model), 0) / 2**20
    client.unload_model()
    out = HERE / "avaliacao" / "resultados" / f"{datetime.now():%Y%m%d_%H%M%S}_tempos{'_' + args.rotulo if args.rotulo else ''}.json"
    out.write_text(json.dumps({"data": datetime.now().isoformat(timespec="seconds"), "codigo": str(code),
                               "versao": maddie.__version__, "modelo": cfg.model, "num_ctx": cfg.num_ctx,
                               "memoria_mb": round(mem_mb), "linhas": rows,
                               "carregado_mediana_s": statistics.median(loaded) if loaded else None},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"JSON: {out}")


if __name__ == "__main__":
    main()
