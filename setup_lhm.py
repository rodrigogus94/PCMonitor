"""Baixa uma versão fixa do LibreHardwareMonitor, conferindo o SHA-256 (biblioteca que lê temperaturas da CPU/placa/SSD) para a pasta libs/.
Uso:  python setup_lhm.py"""
import hashlib
import io
import os
import sys
import urllib.request
import zipfile

# Versão fixa + SHA-256 do zip (hash publicado na página da release). Para atualizar, troque as duas linhas.
LHM_TAG = "v0.9.6"
LHM_ASSET = "LibreHardwareMonitor.zip"
LHM_SHA256 = "086d9f1b5a99e643edc2cfaaac16051685b551e4c5ac0b32a57c58c0e529c001"
URL = f"https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/{LHM_TAG}/{LHM_ASSET}"
LIBS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "libs")
MANUAL = ("\nSe o download automático falhar, faça manualmente:\n"
          f"  1. Abra https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/tag/{LHM_TAG}\n"
          "  2. Baixe o arquivo .zip principal (LibreHardwareMonitor.zip)\n"
          f"  3. Extraia TODOS os arquivos .dll dele para: {LIBS}\n")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "pcmonitor-setup"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main():
    os.makedirs(LIBS, exist_ok=True)
    try:
        print(f"Baixando {LHM_ASSET} ({LHM_TAG})…")
        data = get(URL)
        got = hashlib.sha256(data).hexdigest()
        if got != LHM_SHA256:
            raise RuntimeError(f"SHA-256 diferente do esperado (recebido {got}). Download descartado por segurança.")
        count = 0
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for info in z.infolist():
                if info.filename.lower().endswith(".dll"):
                    with open(os.path.join(LIBS, os.path.basename(info.filename)), "wb") as f:
                        f.write(z.read(info))
                    count += 1
        if not os.path.exists(os.path.join(LIBS, "LibreHardwareMonitorLib.dll")):
            raise RuntimeError("LibreHardwareMonitorLib.dll não veio no zip")
        print(f"OK: {count} DLLs em {LIBS}")
    except Exception as e:  # noqa: BLE001
        print(f"ERRO: {e}")
        print(MANUAL)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
