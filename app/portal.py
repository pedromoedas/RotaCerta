"""
portal.py - conversa com o portal da RotaCerta.

O portal não tem API pública, mas o próprio site busca os dados numa
API interna (/api/_/...). Aqui fazemos os mesmos pedidos que o site faz.

Regras que descobrimos olhando o site:
- login: POST /api/_/auth/sessao com {login, senha} -> devolve um token (vale 10 min)
- todo pedido manda o token no cabeçalho "Authorization: Bearer <token>"
- todo pedido precisa do cabeçalho "X-RC-Client" com a versão do site
- token vencido: o portal responde 401 -> pedimos um novo em /auth/renovar
- limite: 60 pedidos por janela (cabeçalhos x-ratelimit-*)
"""

import logging
import re
import time

import requests

log = logging.getLogger("portal")


class Portal:
    def __init__(self, url, login, senha):
        self.url = url.rstrip("/")
        self.login = login
        self.senha = senha
        self.token = None
        self.versao_site = None          # ex.: "portal-web/3.4.1"
        self.http = requests.Session()   # guarda os cookies sozinho

    # ---------- pedidos que o coletor usa ----------

    def listar_entregas(self, pagina, atualizado_desde=None):
        """Uma página da lista de entregas (50 por página, o máximo do portal)."""
        params = {"pagina": pagina, "por_pagina": 50, "ordenar": "-atualizado_em"}
        if atualizado_desde:
            params["atualizado_desde"] = atualizado_desde
        return self.pedir("GET", "/v2/entregas", params=params)

    def detalhe_entrega(self, codigo):
        """Detalhe de uma entrega, com o histórico completo de ocorrências."""
        return self.pedir("GET", f"/v2/entregas/{codigo}")

    # ---------- login ----------

    def entrar(self):
        log.info("Fazendo login como %s", self.login)
        dados = self.pedir("POST", "/auth/sessao",
                           json={"login": self.login, "senha": self.senha})
        self.token = dados["access_token"]

    def renovar_token(self):
        log.info("Token venceu. Pedindo um novo.")
        try:
            dados = self.pedir("POST", "/auth/renovar")
            self.token = dados["access_token"]
        except Exception:
            log.info("Não deu para renovar. Fazendo login de novo.")
            self.token = None
            self.entrar()

    def descobrir_versao_site(self):
        """O portal só aceita pedidos com a versão atual do site no cabeçalho
        X-RC-Client. Achamos essa versão dentro do JavaScript do site."""
        html = self.http.get(self.url + "/", timeout=20).text
        for js in re.findall(r'src="(/assets/[^"]+\.js)"', html):
            codigo = self.http.get(self.url + js, timeout=20).text
            achou = re.search(r'"(portal-web/[\d.]+)"', codigo)
            if achou:
                self.versao_site = achou.group(1)
                log.info("Versão do site: %s", self.versao_site)
                return
        raise RuntimeError("Não achei a versão do site")

    # ---------- um pedido, com novas tentativas ----------

    def pedir(self, metodo, caminho, params=None, json=None):
        espera = 2  # segundos; dobra a cada falha, até 60

        while True:
            try:
                if self.versao_site is None:
                    self.descobrir_versao_site()
                if self.token is None and caminho != "/auth/sessao":
                    self.entrar()

                cabecalhos = {"X-RC-Client": self.versao_site, "Accept": "application/json"}
                if self.token:
                    cabecalhos["Authorization"] = "Bearer " + self.token

                resp = self.http.request(metodo, self.url + "/api/_" + caminho,
                                         params=params, json=json,
                                         headers=cabecalhos, timeout=20)
            except requests.RequestException as erro:
                # portal fora do ar, lento demais, conexão caiu...
                log.warning("Portal não respondeu (%s). Tentando de novo em %ss.",
                            type(erro).__name__, espera)
                time.sleep(espera)
                espera = min(espera * 2, 60)
                continue

            self.esperar_se_perto_do_limite(resp)

            if resp.ok:
                return resp.json()

            erro = ler_erro(resp)

            if resp.status_code == 401 and caminho == "/auth/sessao":
                raise RuntimeError("Login ou senha errados. Confira o arquivo .env")

            if resp.status_code == 401 and caminho == "/auth/renovar":
                raise RuntimeError("Renovação recusada")

            if resp.status_code == 401:          # token vencido ou sessão caiu
                self.renovar_token()
                continue

            if resp.status_code == 400 and erro == "cliente_nao_suportado":
                log.warning("Portal mudou de versão. Descobrindo a nova.")
                self.versao_site = None
                time.sleep(espera)
                espera = min(espera * 2, 60)
                continue

            if resp.status_code == 429:          # pedimos rápido demais
                segundos = float(resp.headers.get("retry-after")
                                 or resp.headers.get("x-ratelimit-reset") or espera)
                log.warning("Limite de pedidos atingido. Esperando %ss.", segundos)
                time.sleep(max(segundos, 1))
                continue

            if resp.status_code >= 500:          # erro do portal ou manutenção
                log.warning("Portal deu erro %s em %s. Tentando de novo em %ss.",
                            resp.status_code, caminho, espera)
                time.sleep(espera)
                espera = min(espera * 2, 60)
                continue

            # outros erros (ex.: 404) não adianta repetir
            raise RuntimeError(f"Erro {resp.status_code} em {caminho}: {erro}")

    def esperar_se_perto_do_limite(self, resp):
        """Se só restam 2 pedidos na janela, espera a janela reiniciar."""
        restantes = resp.headers.get("x-ratelimit-remaining")
        reinicia = resp.headers.get("x-ratelimit-reset")
        if restantes and reinicia and int(restantes) <= 2:
            log.info("Perto do limite de pedidos. Pausa de %ss.", reinicia)
            time.sleep(float(reinicia) + 0.5)


def ler_erro(resp):
    """Pega o código de erro que o portal manda no corpo, se houver."""
    try:
        return resp.json().get("erro")
    except ValueError:
        return None
