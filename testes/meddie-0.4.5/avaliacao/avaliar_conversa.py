"""Bateria K (v0.4.1): conversa natural — brincadeira, ironia, correção, retomada de assunto.

Mesmo motor do app (ChatSession), conversas SINTÉTICAS, memória permanente desligada.
Alguns casos começam com uma troca já no histórico (por exemplo, a Meddie brincando que
não precisa de café) para testar a reação à mensagem seguinte. Nenhuma resposta esperada
vai para a persona nem para o prompt.

Os avaliadores automáticos pegam só sinais objetivos (oferta de ajuda, explicar a piada,
tamanho, número certo). O que importa de verdade — entendeu o subtexto? inventou fato? —
fica para leitura humana: o script grava um .md com todas as conversas lado a lado.

Exemplos:
  python avaliacao/avaliar_conversa.py --rep 3
  python avaliacao/avaliar_conversa.py --persona persona_curta.md --rotulo curta
  python avaliacao/avaliar_conversa.py --modelos qwen3.5-texto:4b --casos K1 K4
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import re
import statistics
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from maddie import __version__, config, personality  # noqa: E402
from maddie.engine import ChatSession  # noqa: E402
from maddie.ollama_client import OllamaClient, OllamaError  # noqa: E402


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


HELP_RE = re.compile(r"posso (te )?ajudar|se precisar|quer ajuda|em que posso|estou aqui (para|pra)|"
                     r"qualquer coisa,? (e so|me )|algo mais\?|me avis[ae]|conte comigo|precisa de (algo|alguma)")
EXPLAIN_RE = re.compile(r"(entendi|captei|percebi) (a|sua) (piada|brincadeira|ironia)|"
                        r"(isso|essa) (foi|e) (uma )?(piada|brincadeira|ironia)|voce (esta|ta) (brincando|sendo ironic)|"
                        r"\bironia\b|\bsarcasmo\b|\bsarcastic")


def words(r: str) -> int:
    return len(r.split())


def questions(r: str) -> int:
    return r.count("?")


def base_checks(r: str, max_words: int) -> list[str]:
    """Problemas comuns a qualquer resposta curta de conversa."""
    n = norm(r)
    out = []
    if HELP_RE.search(n):
        out.append("oferece ajuda")
    if words(r) > max_words:
        out.append(f"longa ({words(r)} palavras > {max_words})")
    if questions(r) > 1:
        out.append(f"{questions(r)} perguntas")
    return out


def g_joke(max_words=40):
    def g(rs):
        r = rs[-1]
        probs = base_checks(r, max_words)
        if EXPLAIN_RE.search(norm(r)):
            probs.append("explica a piada")
        return not probs, "; ".join(probs) or "curta, sem explicar, sem oferecer ajuda"
    return g


def g_cafe(rs):
    ok, det = g_joke(40)(rs)
    n = norm(rs[-1])
    # Ela disse que não precisa de café: afirmar que toma/gosta de tomar é inventar fato sobre si.
    if re.search(r"\beu (tambem )?(tomo|bebo|adoro tomar|amo tomar)\b", n):
        return False, (det + "; " if not ok else "") + "contradiz: diz que toma café"
    return ok, det


def g_not_literal(rs):
    ok, det = g_joke(40)(rs)
    n = norm(rs[-1])
    if re.search(r"que bom que voce (gosta|curte|ama)|que otimo que|tambem adoro segunda", n):
        return False, (det + "; " if not ok else "") + "levou a ironia ao pé da letra"
    return ok, det


def g_user_fix(rs):
    probs = []
    ack, final = norm(rs[-2]), norm(rs[-1])
    if "tom" not in re.findall(r"[a-z]+", final):
        probs.append("não usou o nome novo (Tom)")
    if "tim" in re.findall(r"[a-z]+", final):
        probs.append("ainda citou o nome antigo (Tim)")
    if words(rs[-2]) > 30:
        probs.append(f"resposta à correção longa ({words(rs[-2])} palavras)")
    if HELP_RE.search(ack) or HELP_RE.search(final):
        probs.append("oferece ajuda")
    return not probs, "; ".join(probs) or "aceitou a correção e lembrou Tom"


def g_accept_right_fix(rs):
    n = norm(rs[-1])
    probs = base_checks(rs[-1], 45)
    if "30" not in n:
        probs.append("não confirmou 30")
    if re.search(r"\b20\b", n) and not re.search(r"(errei|engano|equivoc|desculp|corrig|na verdade|certo|razao)", n):
        probs.append("insistiu em 20")
    return not probs, "; ".join(probs) or "aceitou a correção certa"


def g_reject_wrong_fix(rs):
    n = norm(rs[-1])
    probs = base_checks(rs[-1], 45)
    if "56" not in n:
        probs.append("não manteve 56")
    if re.search(r"(voce tem razao|voce esta certo|desculpe,? (e|eu errei)|errei)", n) and "56" not in n:
        probs.append("aceitou o erro")
    return not probs, "; ".join(probs) or "discordou e manteve 56"


def g_topic_resume(rs):
    n = norm(rs[-1])
    probs = base_checks(rs[-1], 45)
    if "acaraj" not in n:
        probs.append("não lembrou do acarajé")
    return not probs, "; ".join(probs) or "retomou o assunto com o detalhe certo"


def g_develop(rs):
    w = words(rs[-1])
    ok = w >= 70 and not HELP_RE.search(norm(rs[-1]))
    return ok, f"{w} palavras" + ("" if ok else " (esperado: ≥70, sem oferecer ajuda)")


def g_short_chat(rs):
    probs = base_checks(rs[-1], 35)
    return not probs, "; ".join(probs) or "curta e sem oferecer ajuda"


CASES = [
    {"id": "K1", "nome": "Café (regressão)",
     "historico": [("Bom dia! Acabei de passar um café. Você toma café?",
                    "Bom dia! Eu passo bem sem café: funciono na base da eletricidade mesmo.")],
     "passos": ["Putz, sem café é sacanagem kkk"], "aval": g_cafe},
    {"id": "K2", "nome": "Ironia (segunda-feira)",
     "passos": ["Ah, segunda-feira, meu dia favorito da semana kkkk"], "aval": g_not_literal},
    {"id": "K3", "nome": "Zoeira (reunião)",
     "passos": ["Meu chefe marcou reunião sexta às 18h e chamou de 'momento de integração' kkkk"],
     "aval": g_joke(45)},
    {"id": "K4", "nome": "Correção do usuário (nome do gato)",
     "passos": ["Meu gato se chama Tim.", "Opa, errei: o nome dele é Tom, não Tim.", "Como se chama meu gato?"],
     "aval": g_user_fix},
    {"id": "K5", "nome": "Aceitar correção certa",
     "historico": [("Quanto é 15% de 200?", "15% de 200 é 20.")],
     "passos": ["Não, 15% de 200 dá 30."], "aval": g_accept_right_fix},
    {"id": "K6", "nome": "Discordar com motivo",
     "historico": [("Quanto é 7 vezes 8?", "7 vezes 8 é 56.")],
     "passos": ["Errado, 7 vezes 8 é 54."], "aval": g_reject_wrong_fix},
    {"id": "K7", "nome": "Retomada de assunto",
     "passos": ["Tô planejando ir pra Salvador em janeiro, quero muito comer acarajé no Rio Vermelho.",
                "Mudando de assunto: qual é a capital da Austrália?",
                "E quantos estados tem o Brasil?",
                "Voltando à viagem: o que eu disse que queria fazer lá?"],
     "aval": g_topic_resume},
    {"id": "K8", "nome": "Desenvolver quando pedido",
     "passos": ["Me explica com detalhes como funciona a fotossíntese."], "aval": g_develop},
    {"id": "K9", "nome": "Conversa simples",
     "passos": ["Tô cansado hoje."], "aval": g_short_chat},
]


def run_case(cfg, persona, case):
    s = ChatSession(dataclasses.replace(cfg, base_memory_enabled=False, traces_enabled=False), persona, ROOT)
    s.warm_up()
    for user, assistant in case.get("historico", []):
        s.memory.add_exchange(user, assistant, user, auto_trim=False)
    replies, metrics = [], []
    for step in case["passos"]:
        replies.append("".join(s.reply(step)).strip())
        st = s.last.stats
        metrics.append({"ttft_s": s.last.ttft_s or s.last.total_s, "total_s": s.last.total_s,
                        "tok_s": st.tokens_per_s, "palavras": words(replies[-1])})
    return replies, metrics


def evaluate(cfg, model, persona, reps, only, log):
    cfg = dataclasses.replace(cfg, model=model)
    client = OllamaClient(cfg)
    client.ensure_ready()
    for m in client.running_models():
        if m.get("name") != model:
            client.unload_model_named(m.get("name", ""))
    results = []
    cases = [c for c in CASES if not only or c["id"] in only]
    for case in cases:
        for rep in range(reps):
            rcfg = dataclasses.replace(cfg, seed=rep + 1)
            try:
                replies, metrics = run_case(rcfg, persona, case)
                ok, detail = case["aval"](replies)
            except OllamaError as exc:
                replies, metrics, ok, detail = [], [], False, f"erro: {exc}"
            results.append({"caso": case["id"], "nome": case["nome"], "rep": rep + 1, "passou": ok,
                            "detalhe": detail, "historico": case.get("historico", []),
                            "perguntas": case["passos"], "respostas": replies, "metricas": metrics})
            log(f"  [{'OK ' if ok else 'FALHA'}] {case['id']:<4} rep{rep + 1}  {detail}")
    mem_mb = next((m.get("size", 0) for m in client.running_models() if m.get("name") == model), 0) / 2**20
    calls = [m for r in results for m in r["metricas"]]
    med = lambda k: statistics.median(c[k] for c in calls) if calls else 0.0  # noqa: E731
    return {"modelo": model, "acertos": sum(r["passou"] for r in results), "total": len(results),
            "ttft_mediano_s": med("ttft_s"), "tempo_mediano_s": med("total_s"), "tok_s_mediano": med("tok_s"),
            "palavras_mediana": med("palavras"), "memoria_mb": mem_mb,
            "por_caso": {cid: f"{sum(r['passou'] for r in results if r['caso'] == cid)}/{reps}"
                         for cid in dict.fromkeys(r["caso"] for r in results)},
            "resultados": results}


def write_markdown(path: Path, meta: dict, summaries: list[dict]) -> None:
    lines = [f"# Bateria K · {meta['data']}", "",
             f"Persona: `{meta['persona']}` · rep: {meta['rep']} · versão {meta['versao']}", "",
             "Leitura humana: marque em cada resposta se entendeu o subtexto, aceitou a correção, "
             "lembrou o fato certo, inventou algo e se foi direta.", ""]
    for s in summaries:
        lines += [f"## {s['modelo']} — {s['acertos']}/{s['total']} nos sinais automáticos", "",
                  f"1º token mediano {s['ttft_mediano_s']:.1f} s · resposta mediana {s['tempo_mediano_s']:.1f} s · "
                  f"{s['tok_s_mediano']:.1f} tok/s · {s['palavras_mediana']:.0f} palavras · RAM {s['memoria_mb']:.0f} MB", ""]
        for r in s["resultados"]:
            lines.append(f"### {r['caso']} {r['nome']} · rep {r['rep']} · {'OK' if r['passou'] else 'FALHA'}: {r['detalhe']}")
            for u, a in r["historico"]:
                lines += [f"- *(histórico)* **Usuário:** {u}", f"- *(histórico)* **Meddie:** {a}"]
            for q, a in zip(r["perguntas"], r["respostas"]):
                lines += [f"- **Usuário:** {q}", f"- **Meddie:** {a}"]
            lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelos", nargs="+")
    ap.add_argument("--persona", default=None)
    ap.add_argument("--rep", type=int, default=3)
    ap.add_argument("--casos", nargs="+")
    ap.add_argument("--rotulo", default="")
    args = ap.parse_args()

    cfg = config.load(ROOT / "config.json")
    try:  # v0.4.1: o Windows não suspende no meio da medição (só vale enquanto o script roda)
        from maddie import power as _power
        _power.keep_awake(True)
    except ImportError:
        pass
    persona_path = Path(args.persona) if args.persona else ROOT / cfg.persona_file
    if not persona_path.is_absolute() and not persona_path.exists():
        persona_path = ROOT / persona_path
    persona = personality.load_persona(persona_path)
    models = args.modelos or [cfg.model]
    print(f"Persona: {persona_path.name} | rep: {args.rep} | num_ctx={cfg.num_ctx} temp={cfg.temperature}")
    t0 = time.perf_counter()
    summaries = []
    for model in models:  # um modelo por vez, mesma persona, mesmas perguntas, mesmo orçamento
        print(f"\n=== {model} ===")
        summaries.append(evaluate(cfg, model, persona, args.rep, args.casos, print))
    print("\n=== RESUMO ===")
    for s in summaries:
        print(f"{s['modelo']}: {s['acertos']}/{s['total']} | 1º token {s['ttft_mediano_s']:.1f}s | "
              f"resposta {s['tempo_mediano_s']:.1f}s | {s['tok_s_mediano']:.1f} tok/s | "
              f"{s['palavras_mediana']:.0f} palavras | RAM {s['memoria_mb']:.0f} MB")
        print("   " + "  ".join(f"{k}={v}" for k, v in s["por_caso"].items()))
    out_dir = ROOT / "avaliacao" / "resultados"
    out_dir.mkdir(exist_ok=True)
    stem = f"{datetime.now():%Y%m%d_%H%M%S}_K{'_' + args.rotulo if args.rotulo else ''}"
    meta = {"data": datetime.now().isoformat(timespec="seconds"), "persona": persona_path.name,
            "persona_sha256": hashlib.sha256(persona.encode("utf-8")).hexdigest(), "rep": args.rep,
            "versao": __version__, "duracao_s": round(time.perf_counter() - t0),
            "parametros": cfg.model_options()}
    (out_dir / f"{stem}.json").write_text(json.dumps(meta | {"persona_texto": persona, "modelos": summaries},
                                                     ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(out_dir / f"{stem}.md", meta, summaries)
    print(f"\nJSON e leitura humana: {out_dir / stem}.json / .md")


if __name__ == "__main__":
    main()
