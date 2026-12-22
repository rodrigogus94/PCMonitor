"""Configuração persistente do PC Monitor (JSON em %APPDATA%/PCMonitor)."""
import copy
import datetime
import json
import logging
import os
import shutil
import uuid

APP_NAME = "PCMonitor"
log = logging.getLogger("pcmonitor")


def data_dir():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def history_dir():
    path = os.path.join(data_dir(), "historico")
    os.makedirs(path, exist_ok=True)
    return path


def diag_base_dir(cfg=None):
    """Pasta-base dos diagnósticos salvos (padrão: Documentos/PCMonitor)."""
    custom = (cfg or {}).get("diag_dir")
    return custom or os.path.join(os.path.expanduser("~"), "Documents", "PCMonitor")


def diag_dirs(cfg=None):
    """(pasta de relatórios, pasta de dados brutos); cria as duas se não existirem."""
    base = diag_base_dir(cfg)
    rep, raw = os.path.join(base, "Relatorios"), os.path.join(base, "Dados brutos")
    os.makedirs(rep, exist_ok=True)
    os.makedirs(raw, exist_ok=True)
    return rep, raw


def config_path():
    return os.path.join(data_dir(), "config.json")


DEFAULT_METRICS = ["cpu.load", "cpu.temp", "ram.pct", "nv0.load", "nv0.temp"]


def new_widget(name="Widget"):
    return {
        "id": uuid.uuid4().hex[:8],
        "name": name,
        "visible": True,
        "metrics": list(DEFAULT_METRICS),
        "x": 40,
        "y": 40,
        "opacity": 0.88,
        "scale": 1.0,
        "layout": "vertical",   # "vertical" | "horizontal"
        "bars": True,
        "title": True,
        "locked": False,
        "click_through": False,
        "always_on_top": True,  # False: outras janelas podem ficar por cima do widget
        "accent": "#4cc9f0",
    }


DEFAULT = {
    "interval_ms": 1000,
    "thresholds": {"temp": [75, 88], "pct": [80, 95]},
    "alerts": {"enabled": True, "temp_c": 90, "ram_pct": 95, "cooldown_s": 300},
    "logging": {"enabled": True, "interval_s": 5, "retention_days": 30},
    # Uso do Claude Code. use_api: pede a % e o reset ao servidor da Anthropic (igual ao VS Code). Sem isso, ou se
    # falhar, estima pelos registros locais; aí os limites (em tokens, 0 = automático) definem a %.
    "claude": {"dir": None, "use_api": True, "limit_5h": 0, "limit_7d": 0},
    "start_with_windows": False,
    "diag_scenario": "geral",
    "diag_dir": None,        # pasta-base dos relatórios salvos (None = Documentos/PCMonitor)
    "diag_autosave": True,
    "milestone": None,   # {"ts": "...", "note": "..."} marco de comparação do diagnóstico
    "widgets": [],
}


def _merge(base, over):
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def _backup_bad_config(path):
    """Guarda uma cópia da config ilegível, para ela não ser sobrescrita sem deixar rastro."""
    try:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(path, f"{path}.corrompido-{stamp}")
    except OSError:
        pass


def _valid_thresholds(cfg):
    """Garante os pares [amarelo, vermelho] numéricos; senão volta ao padrão."""
    th = cfg.get("thresholds")
    for key in ("temp", "pct"):
        pair = th.get(key) if isinstance(th, dict) else None
        ok = (isinstance(pair, list) and len(pair) == 2
              and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in pair))
        if not ok:
            log.warning("Limites '%s' inválidos na config; usando o padrão.", key)
            if not isinstance(th, dict):
                th = cfg["thresholds"] = copy.deepcopy(DEFAULT["thresholds"])
            th[key] = list(DEFAULT["thresholds"][key])


def load():
    cfg = copy.deepcopy(DEFAULT)
    path = config_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("a raiz do JSON não é um objeto")
        _merge(cfg, data)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, AttributeError) as e:
        log.error("Config ilegível (%s); usando o padrão e guardando uma cópia.", e)
        _backup_bad_config(path)
        cfg = copy.deepcopy(DEFAULT)
    _valid_thresholds(cfg)
    if not isinstance(cfg.get("claude"), dict):
        cfg["claude"] = copy.deepcopy(DEFAULT["claude"])
    widgets = []
    for w in cfg.get("widgets") or []:
        if isinstance(w, dict):
            full = new_widget(w.get("name", "Widget"))
            full.update(w)
            widgets.append(full)
    if not widgets:
        widgets = [new_widget("Principal")]
    cfg["widgets"] = widgets
    return cfg


def save(cfg):
    path = config_path()
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as e:
        log.error("Não foi possível salvar a config: %s", e)
