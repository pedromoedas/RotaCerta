"""
web.py - a tela web. Só lê a nossa base; quem fala com o portal é o coletor.

Rodar:  python web.py   e abrir http://localhost:8000
"""

import json

from flask import Flask, abort, jsonify, request, send_from_directory

import banco

app = Flask(__name__)
POR_PAGINA = 20


@app.get("/")
def pagina_inicial():
    return send_from_directory("static", "index.html")


@app.get("/api/entregas")
def lista_entregas():
    """Lista com filtro por status, busca e paginação."""
    status = request.args.get("status", "")
    busca = request.args.get("busca", "").strip()
    pagina = max(int(request.args.get("pagina", 1)), 1)

    condicoes, valores = [], []
    if status:
        condicoes.append("status = ?")
        valores.append(status)
    if busca:
        condicoes.append("(codigo_rastreio LIKE ? OR nota_fiscal LIKE ? OR destinatario_nome LIKE ?)")
        valores += [f"%{busca}%"] * 3
    where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""

    con = banco.conectar()
    total = con.execute(f"SELECT COUNT(*) FROM entregas {where}", valores).fetchone()[0]
    linhas = con.execute(f"""
        SELECT codigo_rastreio, nota_fiscal, destinatario_nome, destinatario_cidade,
               destinatario_uf, status, previsao_entrega, atualizado_em
        FROM entregas {where}
        ORDER BY atualizado_em DESC
        LIMIT ? OFFSET ?""", valores + [POR_PAGINA, (pagina - 1) * POR_PAGINA]).fetchall()
    con.close()

    return jsonify({
        "itens": [dict(l) for l in linhas],
        "pagina": pagina,
        "total": total,
        "total_paginas": max((total + POR_PAGINA - 1) // POR_PAGINA, 1),
    })


@app.get("/api/entregas/<codigo>")
def detalhe_entrega(codigo):
    con = banco.conectar()
    entrega = con.execute("SELECT * FROM entregas WHERE codigo_rastreio = ?", (codigo,)).fetchone()
    if entrega is None:
        abort(404)
    ocorrencias = con.execute("""SELECT tipo, descricao, local, ocorrido_em FROM ocorrencias
                                 WHERE codigo_rastreio = ? ORDER BY ordem""", (codigo,)).fetchall()
    con.close()

    dados = dict(entrega)
    dados["dados_portal"] = json.loads(dados["dados_portal"] or "{}")
    dados["ocorrencias"] = [dict(o) for o in ocorrencias]
    return jsonify(dados)


@app.get("/api/resumo")
def resumo():
    """Números do topo da tela: total, por status e situação do coletor."""
    con = banco.conectar()
    por_status = con.execute("SELECT status, COUNT(*) AS n FROM entregas GROUP BY status").fetchall()
    total = con.execute("SELECT COUNT(*) FROM entregas").fetchone()[0]
    faltam = con.execute("SELECT COUNT(*) FROM entregas WHERE historico_pendente = 1").fetchone()[0]
    sincronizado = banco.ler_controle(con, "sincronizado_ate")
    ultima_rodada = banco.ler_controle(con, "ultima_rodada")
    con.close()
    return jsonify({"total": total, "historicos_faltando": faltam,
                    "sincronizado_ate": sincronizado,
                    "ultima_rodada": ultima_rodada,
                    "por_status": {l["status"]: l["n"] for l in por_status}})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
