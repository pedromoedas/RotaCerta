"""
banco.py - a nossa base de dados (SQLite: um arquivo, sem servidor).

Três tabelas:
- entregas     : uma linha por entrega. A chave é o código de rastreio,
                 então a mesma entrega nunca aparece duas vezes.
- ocorrencias  : o histórico de cada entrega (várias linhas por entrega).
- controle     : anotações do coletor, ex.: até que horário já sincronizou.
"""

import json
import sqlite3
from pathlib import Path

from config import ARQUIVO_BANCO

TABELAS = """
CREATE TABLE IF NOT EXISTS entregas (
    codigo_rastreio     TEXT PRIMARY KEY,
    nota_fiscal         TEXT,
    pedido_cliente      TEXT,
    destinatario_nome   TEXT,
    destinatario_cidade TEXT,
    destinatario_uf     TEXT,
    origem_cidade       TEXT,
    origem_uf           TEXT,
    peso_kg             REAL,
    volumes             INTEGER,
    valor_mercadoria    REAL,
    valor_frete         REAL,
    status              TEXT,
    previsao_entrega    TEXT,
    entregue_em         TEXT,
    criado_em           TEXT,
    atualizado_em       TEXT,
    dados_portal        TEXT,               -- a entrega inteira, como veio do portal
    historico_pendente  INTEGER DEFAULT 1   -- 1 = ainda falta buscar o histórico
);

CREATE TABLE IF NOT EXISTS ocorrencias (
    codigo_rastreio TEXT,
    ordem           INTEGER,                -- 1 = primeira ocorrência
    tipo            TEXT,
    descricao       TEXT,
    local           TEXT,
    ocorrido_em     TEXT,
    PRIMARY KEY (codigo_rastreio, ordem)
);

CREATE TABLE IF NOT EXISTS controle (
    chave TEXT PRIMARY KEY,
    valor TEXT
);
"""


def conectar():
    Path(ARQUIVO_BANCO).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ARQUIVO_BANCO, timeout=30)
    con.row_factory = sqlite3.Row
    # WAL deixa a tela web ler enquanto o coletor escreve
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(TABELAS)
    return con


def salvar_entrega(con, e, veio_do_detalhe=False):
    """Grava uma entrega. Se ela já existe, atualiza (nunca duplica).

    Devolve True se a entrega é nova ou mudou."""
    antes = con.execute("SELECT atualizado_em FROM entregas WHERE codigo_rastreio = ?",
                        (e["codigo_rastreio"],)).fetchone()

    if antes:
        guardado = antes["atualizado_em"] or ""
        novo = e.get("atualizado_em") or ""
        # O que chegou é mais velho do que o que já temos? Ignora.
        if novo < guardado:
            return False
        # É a mesma versão que já temos? Só interessa se trouxer o histórico.
        if novo == guardado and not veio_do_detalhe:
            return False

    destinatario = e.get("destinatario") or {}
    origem = e.get("origem") or {}
    # Quando a entrega muda, o histórico precisa ser buscado de novo.
    # Quando os dados vêm do detalhe, o histórico já veio junto.
    pendente = 0 if veio_do_detalhe else 1

    con.execute("""
        INSERT OR REPLACE INTO entregas VALUES
        (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        e["codigo_rastreio"], e.get("nota_fiscal"), e.get("pedido_cliente"),
        destinatario.get("nome"), destinatario.get("cidade"), destinatario.get("uf"),
        origem.get("cidade"), origem.get("uf"),
        e.get("peso_kg"), e.get("volumes"), e.get("valor_mercadoria"), e.get("valor_frete"),
        e.get("status"), e.get("previsao_entrega"), e.get("entregue_em"),
        e.get("criado_em"), e.get("atualizado_em"),
        json.dumps(e, ensure_ascii=False), pendente,
    ))
    return True


def salvar_historico(con, detalhe):
    """Troca o histórico guardado pelo histórico completo que veio do portal."""
    codigo = detalhe["codigo_rastreio"]
    con.execute("DELETE FROM ocorrencias WHERE codigo_rastreio = ?", (codigo,))
    for ordem, o in enumerate(detalhe.get("ocorrencias") or [], start=1):
        con.execute("INSERT INTO ocorrencias VALUES (?, ?, ?, ?, ?, ?)",
                    (codigo, ordem, o.get("tipo"), o.get("descricao"),
                     o.get("local"), o.get("ocorrido_em")))
    salvar_entrega(con, detalhe, veio_do_detalhe=True)


def codigos_sem_historico(con, quantos):
    """As entregas que ainda precisam do histórico, das mais recentes para as mais antigas."""
    linhas = con.execute("""SELECT codigo_rastreio FROM entregas
                            WHERE historico_pendente = 1
                            ORDER BY atualizado_em DESC LIMIT ?""", (quantos,))
    return [l["codigo_rastreio"] for l in linhas]


def ler_controle(con, chave):
    linha = con.execute("SELECT valor FROM controle WHERE chave = ?", (chave,)).fetchone()
    return linha["valor"] if linha else None


def gravar_controle(con, chave, valor):
    con.execute("INSERT OR REPLACE INTO controle VALUES (?, ?)", (chave, valor))
