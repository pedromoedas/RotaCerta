"""
coletor.py - mantém a nossa base igual ao portal.

Repete para sempre, a cada 30 segundos:

  1. Pergunta ao portal: "quais entregas mudaram desde a última vez?"
     (na primeira vez, sem base, a resposta é: todas)
  2. Grava cada uma na base (nova ou atualizada, nunca duplicada).
  3. Para as que mudaram, busca o detalhe, que traz o histórico completo.

Rodar:  python coletor.py
"""

import logging
import time
from datetime import datetime, timedelta, timezone

import banco
from config import INTERVALO_SEGUNDOS, PORTAL_LOGIN, PORTAL_SENHA, PORTAL_URL
from portal import Portal

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(name)-8s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("coletor")

HORARIO_BRASILIA = timezone(timedelta(hours=-3))  # o portal usa -03:00
MARGEM = timedelta(minutes=2)    # folga para não perder nada por diferença de relógio
HISTORICOS_POR_RODADA = 40       # quantos detalhes buscar antes de olhar a lista de novo


def agora():
    return datetime.now(HORARIO_BRASILIA)


def sincronizar_lista(portal, con, desde):
    """Passo 1 e 2: busca a lista (só o que mudou desde 'desde') e grava."""
    pagina, total_paginas, mudaram = 1, 1, 0
    while pagina <= total_paginas:
        resposta = portal.listar_entregas(pagina, atualizado_desde=desde)
        total_paginas = resposta["total_paginas"]
        for entrega in resposta["itens"]:
            if banco.salvar_entrega(con, entrega):
                mudaram += 1
        con.commit()
        if total_paginas > 1:
            log.info("Lista: página %s de %s", pagina, total_paginas)
        pagina += 1
    return mudaram


def buscar_historicos(portal, con):
    """Passo 3: busca o detalhe (com histórico) das entregas que mudaram."""
    codigos = banco.codigos_sem_historico(con, HISTORICOS_POR_RODADA)
    for codigo in codigos:
        try:
            detalhe = portal.detalhe_entrega(codigo)
        except RuntimeError as erro:
            log.warning("Não consegui o detalhe de %s: %s", codigo, erro)
            continue
        banco.salvar_historico(con, detalhe)
        con.commit()
    return len(codigos)


def main():
    if not PORTAL_LOGIN or not PORTAL_SENHA:
        raise SystemExit("Faltam RC_LOGIN e RC_SENHA. Copie .env.example para .env e preencha.")

    portal = Portal(PORTAL_URL, PORTAL_LOGIN, PORTAL_SENHA)
    con = banco.conectar()
    log.info("Coletor iniciado. Base: %s entregas.",
             con.execute("SELECT COUNT(*) FROM entregas").fetchone()[0])

    while True:
        try:
            inicio = agora()
            desde = banco.ler_controle(con, "sincronizado_ate")  # vazio na primeira vez

            if desde is None:
                log.info("Base vazia: carga inicial de todas as entregas.")
            mudaram = sincronizar_lista(portal, con, desde)

            # Próxima rodada pergunta "o que mudou desde o início desta, menos 2 min"
            banco.gravar_controle(con, "sincronizado_ate",
                                  (inicio - MARGEM).isoformat(timespec="seconds"))
            con.commit()

            buscados = buscar_historicos(portal, con)
            # Anota quando o portal respondeu pela última vez (aparece na tela)
            banco.gravar_controle(con, "ultima_rodada", agora().isoformat(timespec="seconds"))
            con.commit()
            faltam = con.execute(
                "SELECT COUNT(*) FROM entregas WHERE historico_pendente = 1").fetchone()[0]
            total = con.execute("SELECT COUNT(*) FROM entregas").fetchone()[0]
            log.info("Rodada ok: %s novas/alteradas, %s históricos buscados, "
                     "%s históricos faltando, %s entregas na base.",
                     mudaram, buscados, faltam, total)

            # Se ainda falta histórico, continua já. Se não, espera o intervalo.
            if faltam == 0:
                time.sleep(INTERVALO_SEGUNDOS)

        except KeyboardInterrupt:
            log.info("Coletor parado.")
            break
        except Exception as erro:
            # Qualquer problema inesperado: registra, espera e tenta de novo.
            # Nada é apagado, então a próxima rodada continua de onde parou.
            log.exception("Erro na rodada: %s. Tentando de novo em %ss.", erro, INTERVALO_SEGUNDOS)
            time.sleep(INTERVALO_SEGUNDOS)


if __name__ == "__main__":
    main()
