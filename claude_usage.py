"""Uso do Claude Code lido dos registros locais (~/.claude/projects/**/*.jsonl).

Tudo é local: nenhum dado sai do PC e nenhuma credencial é lida. Cada resposta do Claude grava a contagem de
tokens e a hora; aqui isso é somado em duas janelas:
  - bloco de 5 horas: começa na primeira mensagem (arredondada para a hora cheia) e dura 5 h;
  - últimos 7 dias: janela deslizante.
Conta entrada + saída + criação de cache. A leitura de cache fica de fora (é barata e inflaria o total).

ATENÇÃO: o Claude não grava no PC o seu limite real, então a porcentagem é relativa ao limite que você informa
(ou, em automático, ao seu maior uso anterior). Os tokens e o tempo até o bloco virar são medidos de verdade.
"""
import datetime as dt
import json
import logging
import os
import threading
import time

log = logging.getLogger("pcmonitor")

BLOCK = dt.timedelta(hours=5)
WEEK = dt.timedelta(days=7)
HISTORY = dt.timedelta(days=30)      # arquivos mais antigos que isso não são lidos
REFRESH_S = 20


def default_dir():
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(base, "projects")


def _parse_ts(s):
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _tokens(usage):
    total = 0
    for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens"):
        v = usage.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            total += int(v)
    return total


def parse_line(line):
    """Linha do .jsonl -> (chave, momento, tokens) ou None se não for uma resposta com uso."""
    if b'"usage"' not in line or b'"assistant"' not in line:
        return None
    try:
        o = json.loads(line)
    except ValueError:
        return None
    if not isinstance(o, dict) or o.get("type") != "assistant":
        return None
    msg = o.get("message")
    usage = msg.get("usage") if isinstance(msg, dict) else None
    ts = _parse_ts(o.get("timestamp"))
    if not isinstance(usage, dict) or ts is None:
        return None
    # a mesma resposta aparece em várias linhas (uma por bloco de conteúdo): a chave evita contar em dobro
    key = (msg.get("id") or o.get("uuid"), o.get("requestId"))
    return key, ts, _tokens(usage)


def blocks(events):
    """[(início, fim, tokens)] dos blocos de 5 h; `events` = [(momento, tokens)] em qualquer ordem."""
    out = []
    for ts, tok in sorted(events):
        if out and ts < out[-1][1]:
            out[-1][2] += tok
        else:
            start = ts.replace(minute=0, second=0, microsecond=0)
            out.append([start, start + BLOCK, tok])
    return [tuple(b) for b in out]


def best_week(events):
    """Maior soma de tokens em qualquer janela de 7 dias do histórico."""
    ev = sorted(events)
    best = run = lo = 0
    for hi, (ts, tok) in enumerate(ev):
        run += tok
        while ev[lo][0] <= ts - WEEK:
            run -= ev[lo][1]
            lo += 1
        best = max(best, run)
    return best


def summarize(events, now, limit_5h=0, limit_7d=0):
    """Calcula as métricas a partir dos eventos [(momento, tokens)]. Limite 0 = automático (maior já visto)."""
    bl = blocks(events)
    active = bl[-1] if bl and now < bl[-1][1] else None
    t5 = active[2] if active else 0
    reset = (active[1] - now).total_seconds() if active else None
    t7 = sum(tok for ts, tok in events if ts > now - WEEK)
    auto5 = max([b[2] for b in bl] or [0])
    auto7 = best_week(events) if events else 0
    lim5 = limit_5h or auto5
    lim7 = limit_7d or auto7
    return {
        "claude.5h.tokens": float(t5),
        "claude.5h.pct": min(999.0, t5 * 100.0 / lim5) if lim5 else None,
        "claude.5h.reset": reset,
        "claude.7d.tokens": float(t7),
        "claude.7d.pct": min(999.0, t7 * 100.0 / lim7) if lim7 else None,
    }


EMPTY = {"claude.5h.tokens": None, "claude.5h.pct": None, "claude.5h.reset": None,
         "claude.7d.tokens": None, "claude.7d.pct": None}


class ClaudeUsage:
    """Lê os registros de forma incremental (só o que foi acrescentado) e mantém as somas atualizadas.

    `values()` é barato e pode ser chamado a cada segundo; a leitura roda numa thread própria a cada ~20 s,
    para a primeira varredura (centenas de MB) não travar os sensores."""

    def __init__(self, cfg_getter, folder=None):
        self._cfg = cfg_getter
        self._folder = folder
        self._files = {}          # caminho -> posição já lida
        self._events = {}         # chave -> (momento, tokens)
        self._lock = threading.Lock()
        self._next = 0.0
        self._busy = False
        self.ready = False

    def folder(self):
        return self._folder or (self._cfg() or {}).get("dir") or default_dir()

    def available(self):
        return os.path.isdir(self.folder())

    # ---- leitura
    def refresh(self):
        cutoff = time.time() - HISTORY.total_seconds()
        for root, _dirs, names in os.walk(self.folder()):
            for name in names:
                if not name.endswith(".jsonl"):
                    continue
                path = os.path.join(root, name)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                pos = self._files.get(path, 0)
                if st.st_mtime < cutoff or st.st_size == pos:
                    continue
                if st.st_size < pos:       # arquivo reescrito: começa de novo
                    pos = 0
                self._files[path] = self._read(path, pos)
        self.ready = True

    def _read(self, path, pos):
        found = {}
        try:
            with open(path, "rb") as f:
                f.seek(pos)
                data = f.read()
        except OSError as e:
            log.info("Não foi possível ler %s: %s", path, e)
            return pos
        end = data.rfind(b"\n") + 1          # ignora a última linha se ainda estiver sendo escrita
        for line in data[:end].splitlines():
            r = parse_line(line)
            if r:
                found[r[0]] = (r[1], r[2])
        with self._lock:
            self._events.update(found)
        return pos + end

    def _refresh_safe(self):
        try:
            self.refresh()
        except Exception:  # noqa: BLE001
            log.exception("Falha ao ler o uso do Claude")
        finally:
            self._busy = False

    # ---- consulta
    def values(self, now=None):
        mono = time.monotonic()
        if not self._busy and mono >= self._next:
            self._next = mono + REFRESH_S
            self._busy = True
            threading.Thread(target=self._refresh_safe, daemon=True, name="claude-usage").start()
        if not self.ready:
            return dict(EMPTY)
        cfg = self._cfg() or {}
        now = now or dt.datetime.now(dt.timezone.utc)
        with self._lock:
            events = list(self._events.values())
        cutoff = now - HISTORY
        events = [e for e in events if e[0] > cutoff]
        return summarize(events, now, int(cfg.get("limit_5h") or 0), int(cfg.get("limit_7d") or 0))
