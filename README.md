# Desafio RotaCerta: coletor de entregas

Aplicação local que entra no portal da RotaCerta, guarda as entregas da empresa numa base própria e mostra tudo numa tela web, sempre atualizado.

```
 Portal RotaCerta  ──►  coletor.py  ──►  base SQLite  ──►  web.py  ──►  navegador
 (API interna)          (a cada 30 s)    (dados/rotacerta.db)   (localhost:8080)
```

## Como rodar

### Com Docker (recomendado)

```bash
cp .env.example .env          # no Windows: copy .env.example .env
# abra o .env e preencha RC_LOGIN e RC_SENHA
docker compose up --build
```

No Windows também dá para dar dois cliques no arquivo `iniciar.bat`, que faz o mesmo.

Abra http://localhost:8080. Os logs do coletor aparecem no terminal.

Para começar do zero (base vazia), apague a pasta `dados/` antes de subir.

### Sem Docker

```bash
pip install -r requirements.txt
cp .env.example .env          # e preencha
cd app
python coletor.py             # num terminal
python web.py                 # em outro terminal
```

## Arquivos

| Arquivo | O que faz |
|---|---|
| `app/portal.py` | Conversa com o portal: login, renovação do token, limite de pedidos e novas tentativas |
| `app/banco.py` | Cria as tabelas e grava entregas e históricos sem duplicar |
| `app/coletor.py` | O ciclo que mantém a base igual ao portal |
| `app/web.py` | A API da tela (lista, detalhe, resumo) |
| `app/static/index.html` | A tela: lista com filtro, busca, paginação e detalhe |
| `app/config.py` | Lê o `.env` (login e senha nunca ficam no código) |

## Como descobri o funcionamento do portal

O portal não tem API pública, então abri o site no navegador e observei os pedidos de rede (ferramentas de desenvolvedor, aba Network) enquanto navegava.

1. **O site é uma aplicação React.** O servidor manda só a "casca", e os dados chegam por pedidos a `/api/_/...`.
2. **Login:** `POST /api/_/auth/sessao` com `{"login", "senha"}` devolve um `access_token` (JWT) que vale **10 minutos**.
3. **Todo pedido** leva `Authorization: Bearer <token>` e o cabeçalho **`X-RC-Client`** com a versão do site (ex.: `portal-web/3.4.1`). Sem esse cabeçalho, o portal responde `400 cliente_nao_suportado`.
4. **Token vencido:** o portal responde `401` com `token_expirado`, e o site chama `POST /api/_/auth/renovar`, que usa um cookie da sessão para gerar um token novo.
5. **Lista:** `GET /api/_/v2/entregas`, com `pagina`, `por_pagina` (máximo 50), `ordenar`, `status`, `uf_destino`, `busca` e **`atualizado_desde`**.
6. **Detalhe:** `GET /api/_/v2/entregas/{codigo}`. Só aqui vem o **histórico completo** de ocorrências (a lista traz só a última).
7. **Limite de pedidos:** os cabeçalhos `x-ratelimit-limit` (60), `x-ratelimit-remaining` e `x-ratelimit-reset` dizem quantos pedidos ainda podem ser feitos na janela.
8. **Instabilidade:** recebi um `500` que deu certo ao repetir. O código do site também trata `503` com HTML como "portal em manutenção".

Para confirmar detalhes (nomes dos filtros, como o token é renovado), li o JavaScript do próprio site.

## Como a solução funciona

O coletor repete este ciclo para sempre:

1. **"O que mudou?"** Busca a lista com `atualizado_desde` = horário do início da rodada anterior **menos 2 minutos** (a folga cobre diferença de relógio e mudanças que acontecem durante a rodada). Na primeira vez não há horário guardado, então ele busca **todas** as entregas: essa é a carga inicial.
2. **Grava** cada entrega na base. Se ela mudou, é marcada como "histórico pendente".
3. **Busca o detalhe** de até 40 entregas pendentes por rodada, das mais recentes para as mais antigas, e grava o histórico completo.
4. Se ainda há históricos pendentes, começa a próxima rodada na hora. Se não, espera 30 segundos.

Assim a lista fica atualizada a cada rodada, mesmo durante a carga inicial dos históricos, que é a parte demorada (um pedido por entrega).

### Sessão
O token é guardado em memória. Quando vence, o coletor tenta renovar; se não der, faz login de novo. A versão do site (`X-RC-Client`) é descoberta sozinha lendo o JavaScript do portal. Se o portal mudar de versão e recusar o cliente, o coletor descobre a versão nova.

### Limite de pedidos
Depois de cada resposta, o coletor olha `x-ratelimit-remaining`. Se restam 2 ou menos, espera o tempo de `x-ratelimit-reset`. Se mesmo assim receber `429`, espera o que o portal mandar (`Retry-After`).

### Falhas
Portal fora do ar, lento (mais de 20 s), erro `5xx` ou manutenção: o coletor espera e tenta de novo, dobrando a espera a cada falha (2 s, 4 s, 8 s… até 60 s). Nada é apagado. Como o horário da última sincronização fica gravado na base, se o coletor for desligado ele continua de onde parou.

### Duplicidade
O **código de rastreio é a chave primária** da tabela `entregas`. Gravar uma entrega que já existe atualiza a linha em vez de criar outra. Uma versão mais antiga do que a guardada (comparando `atualizado_em`) é ignorada.

### Histórico
A cada detalhe buscado, o histórico guardado daquela entrega é **substituído** pelo histórico completo que o portal mandou. Assim ele fica sempre igual ao do portal, do registro até a última ocorrência.

### Portal que evolui
Além das colunas conhecidas, cada entrega é guardada inteira, como veio do portal (coluna `dados_portal`). Campos novos não quebram nada e não se perdem. Status desconhecidos aparecem na tela como vieram.

## Decisões técnicas

- **Python:** a linguagem que estou aprendendo, com bibliotecas simples (`requests` e `flask`).
- **SQLite:** a base é um arquivo só, sem servidor para instalar. Para alguns milhares de entregas é mais do que suficiente. O modo WAL deixa a tela ler enquanto o coletor escreve.
- **Coletor e tela separados:** cada um faz uma coisa. Se o portal cair, a tela continua mostrando o que já está na base.
- **Sem frameworks no front:** um HTML com JavaScript simples, que se atualiza sozinho a cada 10 segundos.

## Testes

Testei o coletor contra um portal falso que imita a API e falha de propósito: erros 500 e 503, demora além do tempo limite, token vencendo a cada 4 segundos, limite de pedidos e campos novos. Depois comparei a base com o portal falso: nenhuma entrega duplicada, status iguais e históricos completos.

## O que ficou de fora / com mais tempo

- **Varredura completa periódica:** de tempos em tempos, reler a lista inteira para conferir se nada escapou do filtro `atualizado_desde`.
- **Detectar entregas removidas do portal**, caso isso aconteça.
- **Testes automatizados** dentro do repositório.
- **Postgres** no lugar do SQLite, se a base crescer muito ou houver vários coletores.

## Como usei IA

Usei o Claude (IA da Anthropic) durante o desafio. Pedi para ele investigar como o portal funcionava. Ele abriu o site, olhou os pedidos de rede e encontrou a API interna, o login com token e o filtro "atualizado_desde".

Pedi para ele escrever o código de forma simples e me explicar passo a passo o que cada parte faz. Também pedi para colocar na tela um painel igual ao desenho do desafio.

O que precisou ser corrigido:

- a porta 8000 já estava ocupada no meu PC, e trocamos para 8080;
- o primeiro envio ao GitHub falhou por causa de uma credencial antiga;

Para conferir se estava certo, comparei a tela da aplicação com o portal e vi as mesmas entregas e os mesmos status. Também acompanhei pelos logs o coletor lidando com erros do portal.
