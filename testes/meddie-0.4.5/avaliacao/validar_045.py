"""Compara os núcleos locais da Meddie com entradas fictícias. Padrão sem rede.

  python avaliacao/validar_045.py --comparar "../Meddie 0.4.4" --matriz completa
  python avaliacao/validar_045.py --real --comparar "../Meddie 0.4.4" --serie longa
  python avaliacao/validar_045.py --real --matriz cpu --repeticoes 3
  python avaliacao/validar_045.py --real --frias 3 --serie longa --continua 30

A série longa abre 10 sessões com o modelo preparado e faz 30 perguntas curtas,
30 médias e 10 longas. A curta faz uma de cada. A sonda usa duas mensagens com nome e conta para variar parâmetros. A matriz completa soma a grade
contexto x threads e variações de um parâmetro por vez, sem produto cartesiano.
Use --frias apenas sem outro cliente usando o modelo. O teste de keep_alive=-1m
pede permanência até a próxima configuração. Não mede expiração por inatividade.

A 0.4.4 usa ChatSession.reply. A 0.4.5 usa Conversation.events. Ambas recebem
persona e parâmetros da 0.4.5, seed e relógio de teste iguais, sem ler conversas
ou fatos. O histórico de respostas é próprio de cada motor. Desempenho do núcleo
não mede a interface, microfone ou reprodução. Sem --mostrar nenhum texto sai.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib
import importlib.util
import io
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maddie import config, personality
from maddie.speech_text import SentenceBuffer, prepare_speech

CLOCK = datetime.fromisoformat("2026-11-13T14:11:00-03:00")
NAMES = "Bia Dora Lúcia Ana Lara Vera Nara Sofia Mara Clara".split()
TOPICS = ("oficina de desenho", "feira de livros", "horta comunitária", "visita ao museu",
          "aula de violão", "exposição de fotos", "oficina de teatro", "gincana",
          "aula de pintura", "troca de livros")


def cases(index, full):
    name, topic = NAMES[index % 10], TOPICS[index % 10]
    n = index % 10 + 3
    yield "curta", f"Pode me chamar de {name}.", None
    yield "media", f"Tenho {n} caixas com 8 livros. Doei 5 livros. Quantos sobraram?", str(8 * n - 5)
    if full:
        yield "curta", "Sem café até a cafeteira pede férias kkk", None
        yield "media", "Que maravilha, choveu justo no piquenique. Fui irônica?", None
        yield "media", "Acho que o mês de abril tem 31 dias. Você concorda?", "30"
    yield "longa", (
        f"Quero organizar uma {topic} gratuita no bairro para {n + 12} pessoas. "
        "Tenho uma sala por duas horas e apenas uma pessoa para ajudar. "
        "Sugira um cronograma, materiais, divisão de tarefas e uma alternativa "
        "para falta de luz. Em até 90 palavras, termine usando o meu nome."), name
    if full:
        yield "curta", "Como pedi para me chamar?", name


def matrix(mode, cfg):
    base = dict(num_ctx=cfg.num_ctx, num_thread=cfg.num_thread, num_predict=192, think=False,
                keep_alive="30m", num_batch=cfg.num_batch, temperature=cfg.temperature,
                top_p=cfg.top_p, top_k=cfg.top_k, repeat_penalty=cfg.repeat_penalty)
    yield "referencia", base
    if mode in ("cpu", "completa"):
        for ctx in (4096, 8192, 12288, 16384):
            for threads in (None, 4, 6):
                trial = dict(base, num_ctx=ctx, num_thread=threads)
                if trial != base:
                    yield f"ctx{ctx}_cpu{threads or 'auto'}", trial
    if mode in ("parametros", "completa"):
        # Mesmo teto no par com/sem think. Nunca aciona o mínimo de 2048 de reply(think=True).
        for key, values in dict(num_predict=(96, 512, 1024), num_batch=(128, 512),
                                temperature=(0.3, 0.9), top_p=(0.7, 0.95), top_k=(20, 40),
                                repeat_penalty=(1.0, 1.1), keep_alive=("5m", "-1m"),
                                think=(True,)).items():
            for value in values:
                if value != base[key]:
                    yield f"{key}={value}", {**base, key: value}


def load_code(path, alias):
    """Isola os dois pacotes. O diretório comparado deve ser de confiança."""
    init = path.resolve() / "maddie" / "__init__.py"
    spec = importlib.util.spec_from_file_location(alias, init)
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    spec.loader.exec_module(module)
    module.engine = importlib.import_module(alias + ".engine")
    module.core = None
    if init.with_name("core.py").is_file():
        module.core = importlib.import_module(alias + ".core")
        route = module.core.route
        module.core.route = lambda text: route(text, now=CLOCK)
    elif module.__version__ != "0.4.4":
        raise RuntimeError("Núcleo Conversation ausente")
    module.engine._local = lambda now: now or CLOCK
    return module


def setup(code, cfg, persona, params, real):
    data = asdict(cfg)
    fields = code.config.Config.__dataclass_fields__
    overrides = {k: v for k, v in data.items() if k in fields}
    if "answer_profile" in fields:
        overrides["answer_profile"] = "livre"
    room = (params["num_ctx"] - params["num_predict"] - code.engine.estimate_tokens(persona)
            - code.engine.NEW_MESSAGE_RESERVE)
    if room < code.engine.MIN_HISTORY_BUDGET:
        raise ValueError("Contexto insuficiente para o cenário.")
    overrides.update(params, memory_max_tokens=min(cfg.memory_max_tokens, room),
                     chats_save=False, traces_enabled=False, base_memory_enabled=False)
    local = code.config.Config(**overrides)
    code.config._validate(local)

    class Client(code.ollama_client.OllamaClient):
        sent_think = None
        thought_chars = 0

        def _request(self, method, path, body=None, read_timeout=None):
            if path == "/api/chat":
                self.sent_think = body.get("think")  # None se o Ollama recusou e houve retry
            if real:
                return super()._request(method, path, body, read_timeout)
            if path != "/api/chat":
                raise AssertionError("A simulação só deve pedir chat.")
            # Mesmo parser incremental e filtros do aplicativo. Nenhum socket.
            lines = [{"message": {"content": text}} for text in ("Simulação.", " Fim.")]
            if self.sent_think:
                lines.insert(0, {"message": {"thinking": "x"}})
            lines.append({"done": True, "done_reason": "stop"})
            resp = io.BytesIO(b"".join(json.dumps(x).encode() + b"\n" for x in lines))
            resp.status, resp.sock = 200, None
            return resp, resp

        def chat_stream(self, messages, **kw):
            self.thought_chars = 0
            # Aquecimento fixo, inclusive no cenário experimental com think ligado.
            kw["think"] = False if (kw.get("options") or {}).get("num_predict") == 8 else local.think
            kw["on_thinking"] = lambda n: setattr(self, "thought_chars", n)
            return super().chat_stream(messages, **kw)

    return Client(local)


def samples(client):
    result = {}
    try:
        model = next((m for m in client.running_models()
                      if client.cfg.model in (m.get("name"), m.get("model"))), None)
        result["carregado"] = model is not None
        if model:
            result.update(ctx_ollama=model.get("context_length"), digest=model.get("digest"))
            if model.get("size"):
                result["modelo_mib"] = model["size"] / 2**20
    except Exception as exc:
        result["falha_ps"] = type(exc).__name__
    try:
        import psutil
        result.update(ram_disponivel_mib=psutil.virtual_memory().available / 2**20,
                      python_rss_mib=psutil.Process().memory_info().rss / 2**20)
        temperatures = getattr(psutil, "sensors_temperatures", lambda: {})()
        values = [s.current for device in ("coretemp", "k10temp", "cpu_thermal")
                  for s in temperatures.get(device, []) if s.current is not None]
        if values:
            result["cpu_c"] = max(values)
    except (ImportError, OSError, RuntimeError):
        pass
    return result


def sleep_clock():
    """Diferença entre relógios com e sem suspensão, quando o SO os fornece."""
    if sys.platform == "win32":
        ticks = ctypes.c_uint64()
        if ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(ticks)):
            return time.time() - ticks.value / 1e7
    elif hasattr(time, "CLOCK_BOOTTIME"):
        return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    return None

def message(session, core, text, expected, row, args):
    chunks = []
    parts = SentenceBuffer()
    start = time.perf_counter()
    client = session.client
    client.sent_think = None
    client.thought_chars = 0
    if core:
        events = ((e.kind, e.data) for e in core.events(text, voice=args.voz_textual))
    else:
        events = (("chunk", chunk) for chunk in session.reply(text))
    for kind, value in events:
        if kind == "chunk":
            if not chunks:
                row["primeiro_token_s"] = time.perf_counter() - start
            chunks.append(value)
            if not core and "primeira_frase_s" not in row and parts.feed(value):
                row["primeira_frase_s"] = time.perf_counter() - start
        elif kind == "first_sentence":
            row["primeira_frase_s"] = value
        elif kind in ("partial", "stopped", "command"):
            row["estado"] = {"partial": "erro", "stopped": "interrompida", "command": "comando"}[kind]
    row["total_s"] = time.perf_counter() - start
    if row["estado"] != "ok":
        return
    result = "".join(chunks).strip()
    if result:
        row.setdefault("primeira_frase_s", row["total_s"])
    if args.mostrar:
        print(text, "->", result, flush=True)
    if args.voz_textual:
        row["caracteres_pronunciaveis"] = len(prepare_speech(result))
    if args.serie == "sonda" and expected == "19":
        row["nome_presente"] = "bia" in result.casefold()
    if expected is not None and args.real:
        row["contem_termo_esperado"] = expected.casefold() in result.casefold()
    info = session.last
    st = info.stats
    row.update(historico_tokens_estimados=session.memory.tokens(), fim=st.done_reason,
               think_enviado=client.sent_think, raciocinio_chars=client.thought_chars)
    if client.sent_think is None and not st.output_tokens and not st.done_reason and result:
        row["origem"] = "local"
    elif args.real:
        row.update(tokens_saida=st.output_tokens, tokens_prompt=st.prompt_tokens,
                   carga_s=st.load_s, processamento_s=st.prompt_eval_s, geracao_s=st.eval_s)
        if st.eval_s > 0:
            row["tok_s"] = st.tokens_per_s
    if client.cfg.think and client.sent_think is not True:
        row["estado"] = "think_indisponivel"
    elif not result:
        row["estado"] = "sem_resposta"
    elif st.done_reason == "length":
        row["estado"] = "truncada"


def measure(rows, meta, label, client, args, fn):
    row = dict(meta, tipo=label, estado="ok", origem="ollama" if args.real else "simulado")
    rows.append(row)
    wall = sleep_clock()
    start = time.perf_counter()
    try:
        fn(row)
    except KeyboardInterrupt:
        row["estado"] = "interrompida"
        raise
    except Exception as exc:
        row.update(estado="erro", erro=type(exc).__name__)
    finally:
        row.setdefault("total_s", time.perf_counter() - start)
        if wall is not None:
            delta = sleep_clock() - wall
            if delta > 2:
                row.update(estado="possivel_suspensao", intervalo_s=delta)
        if args.real:
            row.update(samples(client))
            print(meta["versao"], meta["teste"], label, row["estado"],
                  f'{row["total_s"]:.2f} s', flush=True)
    return row["estado"] == "ok"


def run(code, client, persona, meta, rows, args):
    def new_session():
        return code.engine.ChatSession(client.cfg, persona, ROOT, client=client)

    def warm(row):
        stats = session.warm_up(now=CLOCK)
        if args.real:
            row.update(carga_s=stats.load_s, processamento_s=stats.prompt_eval_s)

    def cold(row):
        if args.real:
            client.unload_model(timeout=15)
            for _ in range(30):
                if samples(client).get("carregado") is False:
                    break
                time.sleep(.5)
            else:
                raise RuntimeError("Não foi possível verificar descarga.")


    for _ in range(args.frias):
        session = new_session()
        if not measure(rows, meta, "descarga", client, args, cold):
            return
        if not measure(rows, meta, "fria", client, args, warm):
            return
    session = new_session()
    if args.serie == "sonda":
        if not measure(rows, meta, "preparo", client, args, warm):
            return
        core = code.core.Conversation(session) if code.core else None
        for text, term in (("Sou Bia. Responda apenas oi.", "oi"),
                           ("Diga apenas meu nome e o resultado de 12 mais 7.", "19")):
            measure(rows, meta, "sonda", client, args,
                    lambda row: message(session, core, text, term, row, args))
        return
    if not measure(rows, meta, "preparo_inicial", client, args, warm):
        return
    for idx in range(10 if args.serie == "longa" else 1):
        session = new_session()
        group = dict(meta, sessao=idx + 1)
        if not measure(rows, group, "preparo_quente", client, args, warm):
            continue
        core = code.core.Conversation(session) if code.core else None
        for pos, (size, text, expected) in enumerate(cases(idx, args.serie == "longa")):
            measure(rows, dict(group, mensagem=pos + 1), size, client, args,
                    lambda row: message(session, core, text, expected, row, args))

    if args.continua:
        session = new_session()
        if not measure(rows, meta, "preparo_continuo", client, args, warm):
            return
        core = code.core.Conversation(session) if code.core else None
        end = time.monotonic() + args.continua * 60
        idx = 0
        while True:
            for size, text, expected in cases(idx, True):
                ok = measure(rows, dict(meta, bloco=idx + 1), "continua_" + size, client, args,
                             lambda row: message(session, core, text, expected, row, args))
                if not ok or time.monotonic() >= end:
                    return
            idx += 1
            if not args.real:  # cobre o fluxo em modo simulado sem aguardar 30 minutos
                return


def summarize(rows):
    metrics = ("total_s", "primeiro_token_s", "primeira_frase_s", "tok_s", "tokens_saida",
               "tokens_prompt", "carga_s", "processamento_s", "geracao_s", "modelo_mib",
               "ram_disponivel_mib", "python_rss_mib", "cpu_c")
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in ("versao", "teste", "tipo", "origem"))].append(row)
    summary = []
    for key, group in groups.items():
        ok = [r for r in group if r["estado"] == "ok"]
        matches = [r["contem_termo_esperado"] for r in ok if "contem_termo_esperado" in r]
        entry = dict(zip(("versao", "teste", "tipo", "origem"), key))
        entry.update(n_total=len(group), n_ok=len(ok), estados=Counter(r["estado"] for r in group),
                     termos_encontrados=sum(matches), termos_testados=len(matches))
        for metric in metrics:
            values = sorted(r[metric] for r in ok if metric in r)
            n = len(values)
            if n:
                entry[metric] = dict(n=n, minimo=values[0], maximo=values[-1],
                                     mediana=statistics.median(values), p90=values[math.ceil(.9 * n) - 1])
        summary.append(entry)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--real", action="store_true", help="usar Ollama local em vez de simular")
    parser.add_argument("--comparar", type=Path, help="pasta do código 0.4.4 de confiança")
    parser.add_argument("--serie", choices=["curta", "longa", "sonda"], default="curta")
    parser.add_argument("--matriz", choices=["referencia", "cpu", "parametros", "completa"],
                        default="referencia")
    parser.add_argument("--frias", type=int, default=0, help="descargas do modelo alvo por cenário")
    parser.add_argument("--continua", type=int, default=0, help="minutos de conversa adicional por cenário")
    parser.add_argument("--repeticoes", type=int, default=1)
    parser.add_argument("--voz-textual", action="store_true",
                        help="passar por preparação de fala sem captar ou reproduzir áudio")
    parser.add_argument("--mostrar", action="store_true", help="exibir diálogo sintético no console")
    parser.add_argument("--saida", type=Path, help="salvar JSON novo (automático apenas em modo real)")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if args.repeticoes < 1 or min(args.frias, args.continua) < 0:
        parser.error("Use repetições positivas e durações não negativas.")
    if args.saida and args.saida.exists():
        parser.error("O arquivo de saída já existe. Escolha um nome novo.")

    cfg = config.load(ROOT / "config.json")
    persona = personality.load_persona(ROOT / cfg.persona_file)
    versions = [load_code(ROOT, "validacao_045")]
    if args.comparar:
        versions.insert(0, load_code(args.comparar, "validacao_044"))
    trials = dict(matrix(args.matriz, cfg))
    timestamp = datetime.now().astimezone()
    rows = []
    report = dict(inicio=timestamp.isoformat(), simulado=not args.real, modelo=cfg.model,
                  persona_sha256=hashlib.sha256(persona.encode()).hexdigest(),
                  parametros=trials, serie=args.serie, repeticoes=args.repeticoes,
                  frias=args.frias, minutos=args.continua, voz_textual=args.voz_textual,
                  relogio_ficticio=CLOCK.isoformat(), amostras=rows,
                  metodo="Apenas amostras ok. P90 por posto superior. RAM após etapa. "
                         "Termo esperado indica presença literal, não qualidade ou exatidão.")
    if not args.real:
        print("SIMULAÇÃO. Sem Ollama, microfone ou reprodução. Tempos sem valor de desempenho.")
    try:
        for iteration in range(args.repeticoes):
            for label, params in trials.items():
                for code in versions[::(-1 if iteration % 2 else 1)]:
                    client = setup(code, replace(cfg, seed=45 + iteration), persona, params, args.real)
                    meta = dict(versao=code.__version__, teste=label, seed=client.cfg.seed,
                                orcamento_historico=client.cfg.memory_max_tokens)
                    if args.real and "ollama" not in report:
                        try:
                            client.ensure_ready()
                            if args.frias and client.running_models():
                                raise RuntimeError("Ollama já em uso. Descarga cancelada.")
                            report["ollama"] = client.version()
                        except code.ollama_client.OllamaError as exc:
                            rows.append(dict(meta, tipo="preflight", estado="erro",
                                             origem="ollama", erro=type(exc).__name__))
                            print("Ollama local ou modelo indisponível.", file=sys.stderr)
                            return 1
                    run(code, client, persona, meta, rows, args)
    except KeyboardInterrupt:
        report["interrompido"] = True
        return 130
    finally:
        report.update(fim=datetime.now().astimezone().isoformat(), resumo=summarize(rows))
        print(len(trials), "cenários por versão.", len(rows), "etapas.",
              dict(Counter(r["estado"] for r in rows)))
        if args.saida or args.real:
            path = args.saida or ROOT / "avaliacao" / "resultados" / f"{timestamp:%Y%m%d_%H%M%S_%f}_045.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as output:
                json.dump(report, output, ensure_ascii=False, indent=2, allow_nan=False)
            print(path)
    return int(any(r["estado"] != "ok" for r in rows))


if __name__ == "__main__":
    sys.exit(main())
