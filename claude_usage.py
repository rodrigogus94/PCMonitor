"""Uso do Claude Code lido dos registros locais (~/.claude/projects/**/*.jsonl).

Tudo é local: nenhum dado sai do PC e nenhuma credencial é lida. Cada resposta do Claude grava a contagem de
tokens e a hora; aqui isso é somado em duas janelas:
  - bloco de 5 horas: começa na primeira mensagem (arredondada para a hora cheia) e dura 5 h;
  - últimos 7 dias: janela deslizante.
Conta entrada + saída + criação de cache. A leitura de cache fica de fora (é barata e inflaria o total).

Os registros locais NÃO bastam para a porcentagem nem para a hora do reset: o limite é da conta (conta também
o claude.ai e outros dispositivos) e o Claude não grava a % no PC. Por isso, quando permitido, o programa consulta
o servidor da Anthropic (o mesmo endpoint que o VS Code usa) com o token de login do Claude Code. O token é lido
só em memória, nunca é gravado nem registrado no log, e não é renovado aqui (o Claude Code é quem renova). Se a
consulta falhar, usa-se a estimativa local (porcentagem relativa ao limite informado ou ao maior uso anterior).
"""
import datetime as dt
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("pcmonitor")

BLOCK = dt.timedelta(hours=5)
WEEK = dt.timedelta(days=7)
HISTORY = dt.timedelta(days=30)      # arquivos mais antigos que isso não são lidos
REFRESH_S = 20
API_URL = "https://api.anthropic.com/api/oauth/usage"
API_EVERY_S = 60           # intervalo normal entre consultas ao servidor
ROLLOVER_GAP_S = 15        # quando uma janela (5 h / 7 d) vence: reconsulta logo, e repete a cada 15 s...
ROLLOVER_TRIES = 4         # ...até 4 vezes por janela vencida (o servidor pode demorar a virar)
API_RETRY_S = 300          # depois de uma falha
API_STALE_S = 900          # dado do servidor mais velho que isso não é mais usado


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
        "claude.5h.reset_at": reset_label(active[1], "5h") if active else None,
        "claude.7d.tokens": float(t7),
        "claude.7d.pct": min(999.0, t7 * 100.0 / lim7) if lim7 else None,
        "claude.7d.reset": None,          # a data do reset semanal só o servidor sabe
        "claude.7d.reset_at": None,
    }


def credentials_path():
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(base, ".credentials.json")


def read_token(path=None, now=None):
    """Token de acesso do Claude Code, só em memória. None se não existir ou já tiver expirado."""
    try:
        with open(path or credentials_path(), "r", encoding="utf-8") as f:
            oauth = json.load(f).get("claudeAiOauth") or {}
        token, exp = oauth.get("accessToken"), oauth.get("expiresAt")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(token, str) or not token:
        return None
    if isinstance(exp, (int, float)) and exp / 1000 <= (now or time.time()) + 30:
        return None                      # expirado: o Claude Code renova sozinho quando for usado
    return token


def parse_limits(data):
    """Resposta do servidor -> {"5h": (%, reinício ou None), "7d": (...)}; só o que veio válido."""
    out = {}
    if not isinstance(data, dict):
        return out
    for key, name in (("five_hour", "5h"), ("seven_day", "7d")):
        item = data.get(key)
        if not isinstance(item, dict):
            continue
        pct, reset = item.get("utilization"), _parse_ts(item.get("resets_at"))
        if isinstance(pct, (int, float)) and not isinstance(pct, bool):
            out[name] = (float(pct), reset)        # reset None = janela ainda não começou
    return out


def fetch_limits(token, timeout=15):
    req = urllib.request.Request(API_URL, headers={
        "Authorization": "Bearer " + token, "anthropic-beta": "oauth-2025-04-20",
        "Accept": "application/json", "User-Agent": "pcmonitor"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return parse_limits(json.load(r))


def from_server(limits, now):
    """Métricas a partir dos limites do servidor. Janela já vencida = 0% até a próxima consulta."""
    v = {}
    for name in ("5h", "7d"):
        item = limits.get(name)
        if not item:
            continue
        pct, reset = item
        if reset is None:
            v[f"claude.{name}.pct"], v[f"claude.{name}.reset"], v[f"claude.{name}.reset_at"] = pct, None, None
            continue
        left = (reset - now).total_seconds()
        v[f"claude.{name}.pct"] = pct if left > 0 else 0.0
        v[f"claude.{name}.reset"] = left if left > 0 else None
        v[f"claude.{name}.reset_at"] = reset_label(reset, name) if left > 0 else None
    return v


def reset_label(reset, name):
    """Hora local do reset: '14:30' (5 h) ou 'qua 24/12 02:00' (7 dias)."""
    local = reset.astimezone()
    if name == "5h":
        return local.strftime("%H:%M")
    return ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")[local.weekday()] + local.strftime(" %d/%m %H:%M")


EMPTY = {"claude.5h.tokens": None, "claude.5h.pct": None, "claude.5h.reset": None, "claude.5h.reset_at": None,
         "claude.7d.tokens": None, "claude.7d.pct": None, "claude.7d.reset": None, "claude.7d.reset_at": None,
         "claude.source": None}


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
        self._token_path = None           # permite testar sem tocar no ~/.claude real
        self._limits = {}                 # último retorno do servidor
        self._limits_t = 0.0              # monotonic da última resposta boa
        self._api_next = 0.0
        self._api_busy = False
        self._rollover_next = 0.0         # janela vencida: quando pode reconsultar
        self._rollover_tries = {}         # reinício vencido -> tentativas já feitas

    def folder(self):
        return self._folder or (self._cfg() or {}).get("dir") or default_dir()

    def available(self):
        return os.path.isdir(self.folder()) or os.path.exists(self._token_path or credentials_path())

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

    # ---- servidor
    def _use_api(self):
        return bool((self._cfg() or {}).get("use_api", True))

    def poll_server(self):
        """Uma consulta ao servidor. True se trouxe dados."""
        token = read_token(self._token_path)
        if not token:
            log.info("Uso do Claude: sem token válido (o Claude Code renova ao ser usado); usando a estimativa local.")
            return False
        limits = fetch_limits(token)
        if not limits:
            return False
        self._limits, self._limits_t = limits, time.monotonic()
        return True

    def _rollover_due(self, now, mono):
        """Reinício (já vencido) de uma janela cujos dados precisam ser buscados de novo, ou None."""
        if mono < self._rollover_next:
            return None
        for _pct, reset in self._limits.values():
            if reset is not None and reset <= now and self._rollover_tries.get(reset, 0) < ROLLOVER_TRIES:
                self._rollover_tries[reset] = self._rollover_tries.get(reset, 0) + 1
                self._rollover_next = mono + ROLLOVER_GAP_S
                return reset
        return None

    def _poll_safe(self):
        ok = False
        try:
            ok = self.poll_server()
        except urllib.error.HTTPError as e:
            log.info("Uso do Claude: o servidor respondeu HTTP %s; usando a estimativa local.", e.code)
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.info("Uso do Claude: consulta ao servidor falhou (%s); usando a estimativa local.", e)
        except Exception:  # noqa: BLE001
            log.exception("Falha inesperada ao consultar o uso do Claude")
        finally:
            self._api_next = time.monotonic() + (API_EVERY_S if ok else API_RETRY_S)
            self._api_busy = False

    # ---- consulta
    def values(self, now=None):
        mono = time.monotonic()
        if not self._busy and mono >= self._next:
            self._next = mono + REFRESH_S
            self._busy = True
            threading.Thread(target=self._refresh_safe, daemon=True, name="claude-usage").start()
        cfg = self._cfg() or {}
        now = now or dt.datetime.now(dt.timezone.utc)
        if self._use_api() and not self._api_busy:
            # na hora em que a janela de 5 h ou de 7 dias vence, busca o valor novo sem esperar o próximo ciclo
            if mono >= self._api_next or self._rollover_due(now, mono):
                self._api_busy = True
                threading.Thread(target=self._poll_safe, daemon=True, name="claude-usage-api").start()
        out = dict(EMPTY)
        if self.ready:
            with self._lock:
                events = list(self._events.values())
            cutoff = now - HISTORY
            events = [e for e in events if e[0] > cutoff]
            out.update(summarize(events, now, int(cfg.get("limit_5h") or 0), int(cfg.get("limit_7d") or 0)))
            out["claude.source"] = "Estimativa local"
        if self._use_api() and self._limits and mono - self._limits_t < API_STALE_S:
            out.update(from_server(self._limits, now))
            out["claude.source"] = "Servidor"
        return out
