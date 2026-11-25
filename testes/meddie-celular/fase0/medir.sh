#!/data/data/com.termux/files/usr/bin/bash
# Meddie no celular - Fase 0: medir o qwen3.5 4B (mesmo arquivo do notebook) no aparelho.
# Rodar no Termux:  bash /sdcard/Download/meddie-fase0/medir.sh
# Leva ~15 a 20 min. Tela ligada, Termux em primeiro plano, fora da tomada.
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="$DIR/resultados_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"
LOG="$OUT/resumo.txt"
PORT=8099
API="http://127.0.0.1:$PORT"
log(){ echo "$*" | tee -a "$LOG"; }

bateria(){
  if command -v termux-battery-status >/dev/null 2>&1; then
    termux-battery-status | jq -r '"bateria \(.percentage)% · \(.temperature) C · \(.status)"'
  else
    c=$(cat /sys/class/power_supply/battery/capacity 2>/dev/null || echo "?")
    t=$(cat /sys/class/power_supply/battery/temp 2>/dev/null || echo "")
    [ -n "$t" ] && t=$(awk "BEGIN{print $t/10}")
    echo "bateria ${c}% · ${t:-?} C (sem Termux:API; anote na mao se vier ?)"
  fi
}

# ---------- 1. dependencias ----------
need=""
command -v llama-server >/dev/null 2>&1 || need="$need llama-cpp"
command -v jq >/dev/null 2>&1 || need="$need jq"
command -v curl >/dev/null 2>&1 || need="$need curl"
if [ -n "$need" ]; then pkg update -y && pkg install -y $need; fi
command -v llama-server >/dev/null 2>&1 || { log "ERRO: llama-server nao instalou. Mande o terminal para o Claude."; exit 1; }

# ---------- 2. modelo para o armazenamento interno do Termux (mais rapido que /sdcard) ----------
SRC=$(ls "$DIR"/modelo/*.gguf 2>/dev/null | head -1)
[ -z "$SRC" ] && { log "ERRO: nenhum .gguf em $DIR/modelo"; exit 1; }
mkdir -p "$HOME/meddie/modelos" "$HOME/meddie/slots"
M="$HOME/meddie/modelos/$(basename "$SRC")"
if [ ! -f "$M" ] || [ "$(stat -c %s "$M")" != "$(stat -c %s "$SRC")" ]; then
  echo "Copiando o modelo (2,5 GB)..."; cp "$SRC" "$M"
fi

log "=== Meddie fase 0 · $(date '+%d/%m/%Y %H:%M') ==="
log "aparelho: $(getprop ro.product.model) · Android $(getprop ro.build.version.release) · nucleos: $(nproc)"
log "llama.cpp: $(llama-server --version 2>&1 | head -2 | tr '\n' ' ')"
log "RAM livre: $(awk '/MemAvailable/{printf "%.1f GB", $2/1048576}' /proc/meminfo)"
log "modelo: $(basename "$M")"
log "inicio: $(bateria)"

# ---------- 3. llama-bench: leitura de 1000 tokens (~persona) e escrita de 128, por threads ----------
log ""; log "--- A. llama-bench (pp1000 = leitura do prompt, tg128 = escrita) ---"
if llama-bench -m "$M" -p 1000 -n 128 -t 4,6,8 -r 2 -o json > "$OUT/bench.json" 2> "$OUT/bench.err"; then
  jq -r '.[] | "threads \(.n_threads) · \(if .n_prompt>0 then "leitura" else "escrita" end): \(.avg_ts*100|round/100) tok/s"' "$OUT/bench.json" | tee -a "$LOG"
  T=$(jq -r '[.[]|select(.n_gen>0)]|max_by(.avg_ts).n_threads' "$OUT/bench.json")
else
  log "llama-bench falhou (ver bench.err). Se falar de arquitetura 'qwen35' desconhecida, o pacote do Termux esta velho."
  T=6
fi
log "threads escolhidas: $T"
log "apos bench: $(bateria)"

# ---------- 4. servidor ----------
iniciar(){
  llama-server -m "$M" -c 8192 -t "$T" -np 1 --host 127.0.0.1 --port $PORT \
    --slot-save-path "$HOME/meddie/slots/" >> "$OUT/server.log" 2>&1 &
  SPID=$!
  t0=$(date +%s.%N)
  for i in $(seq 1 240); do
    curl -s "$API/health" 2>/dev/null | grep -q '"ok"' && break; sleep 0.5
  done
  awk "BEGIN{printf \"%.1f\", $(date +%s.%N)-$t0}"
}
parar(){ kill $SPID 2>/dev/null; wait $SPID 2>/dev/null; }

PERSONA=$(cat "$DIR/persona.md")
printf -v SYS '<|im_start|>system\n%s<|im_end|>\n' "$PERSONA"
turno(){ printf '<|im_start|>user\n%s<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n' "$1"; }

# req <rotulo> <prompt> <n_predict> -> imprime tempos, guarda texto em RESP
req(){
  jq -n --arg p "$2" --argjson n "$3" \
    '{prompt:$p,n_predict:$n,cache_prompt:true,temperature:0.7,top_p:0.8,top_k:20}' > "$OUT/req.json"
  curl -s "$API/completion" -H 'Content-Type: application/json' -d @"$OUT/req.json" > "$OUT/resp_$1.json"
  RESP=$(jq -r '.content // ""' "$OUT/resp_$1.json")
  jq -r --arg r "$1" '"\($r): leu \(.timings.prompt_n) tok em \(.timings.prompt_ms/1000*10|round/10) s (\(.timings.prompt_per_second*10|round/10) tok/s) · escreveu \(.timings.predicted_n) tok a \(.timings.predicted_per_second*100|round/100) tok/s"' \
    "$OUT/resp_$1.json" 2>/dev/null | tee -a "$LOG" || log "$1: sem resposta valida (ver resp_$1.json)"
}

log ""; log "--- B. abertura e persona ---"
log "carga do modelo (servidor pronto): $(iniciar) s"
req "B1_persona_fria" "$SYS" 0
curl -s -X POST "$API/slots/0?action=save" -H 'Content-Type: application/json' \
  -d '{"filename":"persona.bin"}' > "$OUT/slot_save.json"
log "gravar persona em disco: $(jq -r '"\(.n_saved) tok em \(.timings.save_ms) ms"' "$OUT/slot_save.json" 2>/dev/null || cat "$OUT/slot_save.json")"
U1=$(turno "Oi, tudo bem? Me explica em duas frases o que é inflação.")
req "B2_continua_persona" "$SYS$U1" 200
log "(B2 ideal: leu so a pergunta, ~25 tok. Se leu ~1000, o cache nao foi reaproveitado.)"

log ""; log "--- C. reabrir o app com a persona salva ---"
parar
log "carga do modelo: $(iniciar) s"
curl -s -X POST "$API/slots/0?action=restore" -H 'Content-Type: application/json' \
  -d '{"filename":"persona.bin"}' > "$OUT/slot_restore.json"
log "restaurar persona: $(jq -r '"\(.n_restored) tok em \(.timings.restore_ms) ms"' "$OUT/slot_restore.json" 2>/dev/null || cat "$OUT/slot_restore.json")"
U2=$(turno "Qual a diferença entre juros simples e compostos? Seja breve.")
req "C1_apos_restaurar" "$SYS$U2" 200
log "(C1 ideal: leu ~25 tok. Esse e o numero que decide a abertura rapida.)"

log ""; log "--- D. conversa longa (calor): 6 respostas de ate 300 tok seguidas ---"
CONV="$SYS$U2$RESP<|im_end|>"$'\n'
for i in 1 2 3 4 5 6; do
  U=$(turno "Continue o assunto com um exemplo numérico diferente do anterior, uns três parágrafos.")
  req "D$i" "$CONV$U" 300
  CONV="$CONV$U$RESP<|im_end|>"$'\n'
  log "   $(bateria)"
done
parar

log ""; log "fim: $(bateria)"
log "=== pronto. Copie a pasta $(basename "$OUT") para o PC (Projetos\\Meddie Celular\\fase0) ==="
