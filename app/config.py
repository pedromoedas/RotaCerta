"""
config.py - lê as configurações (login, senha, endereço do portal).

As senhas NÃO ficam no código: ficam no arquivo .env (que não vai para o Git)
ou em variáveis de ambiente.
"""

import os
from pathlib import Path

PASTA_PROJETO = Path(__file__).resolve().parent.parent


def carregar_env():
    """Lê o arquivo .env (linhas no formato NOME=valor) se ele existir."""
    arquivo = PASTA_PROJETO / ".env"
    if not arquivo.exists():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            nome, valor = linha.split("=", 1)
            os.environ.setdefault(nome.strip(), valor.strip())


carregar_env()

PORTAL_URL = os.environ.get("RC_URL", "https://rotacerta.solucoesterceirizadas.com.br")
PORTAL_LOGIN = os.environ.get("RC_LOGIN", "")
PORTAL_SENHA = os.environ.get("RC_SENHA", "")
ARQUIVO_BANCO = os.environ.get("ARQUIVO_BANCO", str(PASTA_PROJETO / "dados" / "rotacerta.db"))
INTERVALO_SEGUNDOS = int(os.environ.get("INTERVALO_SEGUNDOS", "30"))
