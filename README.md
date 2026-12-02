# Mini-CDN experimental

Ambiente local de vídeo sob demanda para Redes Multimídia (EN05228), FACOMP/UFPA. Um painel FastAPI recebe MP4, processa em fila e publica HLS VOD. O Nginx entrega o manifesto e os segmentos diretamente ao navegador. A validação da fase está em [docs/validation.md](docs/validation.md).

> **Vai instalar ou demonstrar a Mini-CDN?** Comece pelo [manual operacional para o integrante](docs/manual-operacional.md).

## Plataforma integrada com a VPS

Execute `bash scripts/platform.sh start` no Debian e abra o [portal](http://127.0.0.1:8090). O catálogo e o streaming usam o Origin da VPS por HTTPS. Em **Streaming**, escolha a mídia e clique no play do vídeo. A barra à direita abre os painéis fornecidos para ABR, rede, cache, clientes e roteamento. Durante a reprodução por um Edge, use **Streaming adaptativo** para aplicar e restaurar a banda do enlace. **Preparar aula** oferece recortes reutilizáveis como opção. Os formulários científicos ficam em **Avançado**. Use `bash scripts/platform.sh stop` para cancelar tarefas, restaurar as filas e parar a infraestrutura local. [Configuração e comandos](docs/wan-integration.md) [Roteiros guiados e leitura dos resultados](docs/experiment-lab.md#roteiros-guiados-no-portal-integrado)

## Instalação da fixture local no Debian WSL2

Para atualizar uma coleção existente, faça e confira um backup antes de recriar os serviços. [Operação e reversão](docs/operations.md#antes-de-atualizar-uma-coleção-existente)

Abra o Debian e entre na raiz Linux deste projeto. Use o Docker Desktop com a integração WSL habilitada para Debian e o Docker Compose. O build baixa as imagens e as dependências. Python, FFmpeg e Nginx da aplicação executam nos contêineres.

~~~bash
cd ~/projects/minicdn
docker version
docker compose version
docker info --format '{{.OSType}} {{.Architecture}}'
test -f .env || (umask 077; cp .env.example .env)
nano .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps
~~~

Em `.env`, preencha `ADMIN_PASSWORD` com uma senha ASCII exclusiva de pelo menos 16 caracteres. Para gerar uma senha aleatória no terminal local, use `openssl rand -hex 24` quando disponível. Mantenha `.env` com permissão `600` e fora do Git. `ADMIN_USER` é `admin` por padrão.

| Serviço | URL local padrão |
|---|---|
| Painel e API | [http://127.0.0.1:8083](http://127.0.0.1:8083) |
| Saúde do painel | [http://127.0.0.1:8083/healthz](http://127.0.0.1:8083/healthz) |
| Saúde do Origin | [http://127.0.0.1:8080/healthz](http://127.0.0.1:8080/healthz) |

## Primeiro upload no navegador

1. Gere um MP4 sintético de oito segundos com `bash scripts/generate-demo.sh audio demo-com-audio.mp4`. Para selecionar um arquivo do Debian no Windows, abra `explorer.exe .` na raiz do projeto. A opção `silent` gera um vídeo sem áudio.
2. Abra o painel, autentique-se com `ADMIN_USER` e `ADMIN_PASSWORD`, informe o título e selecione o MP4. Use **720p** e **2 segundos** para o primeiro teste.
3. Escolha qualidade fixa ou adaptativa (ABR), a resolução máxima e a duração alvo de 2, 4, 6 ou 10 s. Clique em **Enviar e converter**. A barra de upload acompanha o envio. O cartão da biblioteca acompanha a fila e o tempo processado pelo FFmpeg.
4. Quando aparecer **Publicado**, clique em **Copiar URL** ou **Abrir player**. Inicie a reprodução pelo controle do vídeo. A URL aponta para `/videos/<id>/<versão>/index.m3u8` na porta do Origin.
5. Compare os acessos ao manifesto e aos segmentos no Origin com `docker compose logs -f origin`. Guarde o MP4 original com você. O Manager elimina a cópia de trabalho quando encerra a tarefa.

## Operação diária

~~~bash
docker compose logs -f origin
docker compose logs -f media-manager
docker compose stop
docker compose start
docker compose restart
docker compose down
~~~

`stop` pausa os serviços e `start` reaproveita os contêineres. `down` sem `-v` remove contêineres e rede e mantém os volumes nomeados. Para recriar depois de `down`, execute `docker compose up -d --build --wait`. Alterações em `.env` entram com `up`, pois `restart` reutiliza o ambiente existente.

Se surgir `Cannot connect to the Docker daemon`, confira o Docker Desktop, a integração Debian e `docker version`. Se uma porta estiver ocupada, mude `*_PORT` e a respectiva `*_URL` em conjunto. Use a origem exata do painel ao abrir no navegador. Em caso de `401`, confira as credenciais e tente em uma janela privada. Para `413` ou `507`, confira os limites e o espaço. Em falha de conversão, leia a mensagem do cartão e envie novamente uma cópia válida do original. Se o vídeo não tocar, verifique `/healthz` do Origin, use a URL configurada do painel e consulte os logs.

## Implantação na VPS

Para a topologia HTTPS, as variáveis de produção, a recuperação e o acesso direto por HTTPS ao painel com Basic Auth, consulte o [manual de implantação](docs/deployment-vps.md) e o [guia de segurança e acesso SSH](docs/security.md).

O catálogo e o ABR estão em produção na revisão `40f3ba6`. Use `docker compose -p minicdn-abr --env-file /srv/minicdn/.env` ao operar na release ativa da VPS. O projeto original está parado e preservado. [Ativação e rollback](docs/deployment-vps.md#ativação-do-catálogo-e-do-abr-em-27112026)

## Streaming adaptativo

O modo fixo preserva os links e o formato legado. O modo ABR codifica pelo menos duas qualidades distintas em sequência, publica um master e mostra o progresso por representação. Use a opção fixa para entradas que comportam uma única resolução. Em atualização ou rollback, trabalhe com backups verificados e volumes separados. [Guia e comandos de operação](docs/adaptive-hls.md) · [Validação local](docs/validation.md#fase-042--streaming-adaptativo)

## Catálogo público

A revisão local oferece listagem e detalhe de mídias publicadas em `/api/v1/catalog`. Consulte o contrato, a política CORS e o teste isolado. [Catálogo público](docs/public-catalog.md)

## Edges locais

O `.env.edges` vem no checkout e aponta para o Origin HTTPS da VPS. Inicie os Edges em loopback nas portas 8081 e 8082.

~~~bash
docker compose --env-file .env.edges -f compose.edges.yml up -d --wait
~~~

Use um `.env.edges.local` ignorado pelo Git para substituir o upstream ou a origem web do player na sua máquina. [Manual dos Edges](docs/edges.md)

## Portal de streaming

No Debian WSL2, abra `http://127.0.0.1:8090` depois de iniciar o portal. Para usar os Edges locais, inicie-os na mesma estação.

~~~bash
docker compose -p minicdn-edges --env-file .env.edges -f compose.edges.yml up -d --wait
docker compose -p minicdn-portal --env-file .env.edges -f compose.portal.yml up -d --build --wait
~~~

~~~bash
docker compose -p minicdn-portal --env-file .env.edges -f compose.portal.yml stop
docker compose -p minicdn-edges --env-file .env.edges -f compose.edges.yml stop
~~~

Selecione vídeo, fonte e qualidade, inicie a sessão e exporte o JSON pelo histórico. Para usar somente Origin, inicie só o portal. [Configuração local, métricas e diagnóstico](docs/portal.md)

As séries do player marcam intervenções reais e decisões de rota. Consulte os [campos de exportação](docs/instrumentation.md).

## Clientes virtuais

Durante a reprodução, abra **Clientes virtuais** na barra do player. Escolha o Edge em que o vídeo está tocando para compartilhar o limite de banda ou escolha **Automático** e uma política para observar o roteamento. Use **+**, **−** e **Restaurar** para controlar os consumidores da mídia atual. O painel distingue o player real, os virtuais ativos e a distribuição observada. [Limites e funcionamento pela VPS](docs/wan-integration.md#clientes-rápidos-durante-a-reprodução)

A 04.4 entrega um gerador HTTP assíncrono com CLI, API local e exportação de trace, CSV e JSON. Para repetir o ensaio isolado com mídia sintética:

~~~bash
timeout -k 65s 9m bash tests/run-phase04-4.sh "/tmp/carga-044-$(date +%s)"
~~~

O executor verifica os upstreams e encerra os serviços temporários. Consulte os [comandos de início, execução, acompanhamento, cancelamento, parada e análise](docs/loadgen.md).

## CDN Controller local

O laboratório da 04.5 habilita seleção automática de Edge no portal, observabilidade dos nós e roteamento por sessão no gerador. [Comandos, políticas e limites](docs/controller.md)

## Laboratório experimental

O Experiment Runner integra as cinco áreas do portal e a CLI com cenários locais A/B/C/D, controle de grupos e resultados persistentes. Prepare o corpus antes de iniciar o projeto. [Instalação, início, recuperação e parada](docs/experiment-lab.md)

## Revisão 04.6.1

O [relatório de desempenho e estabilidade](docs/performance-stability.md) traz comandos reproduzíveis, comparação HTTPS, controle do cache no navegador, ensaio de failover local e condições para preparar A/B/C/D.

## Campanha local

A 04.7 usa corpus sintético, projeto Docker de laboratório e protocolo congelado antes das medições. O [relatório da campanha](docs/benchmark-report.md) reúne comandos, métricas, gates e evidências acadêmicas.

## Validação WAN e modo Experimental

Streaming abre com o modo Experimental selecionado. Em uma instalação existente, recrie os contêineres dos Edges para aplicar o template atualizado. Confira os [comandos de atualização que preservam os volumes](docs/portal.md#normal-e-experimental). O [relatório WAN](docs/wan-validation.md) separa as medições do Origin remoto, os testes locais do seletor e os dados exploratórios do operador.

## Emulação de rede local

A 05.1 oferece um laboratório isolado com NetEm e perfis declarativos para os enlaces Cliente–Edge, Edge–Origin e Cliente–Origin. Use o [manual de emulação](docs/network-emulation.md) para confirmar o kernel, iniciar com mídia sintética, controlar a fila e recuperar o estado após interrupção.

A 05.2 integra os mesmos perfis ao Experiment Runner. Use `serve --netem` no workspace local e importe um cenário v2 para programar transições. [Operação, recuperação e métricas](docs/network-integration.md)

O roteiro da 05.3 inclui corpus sintético, execução da matriz NetEm e análise a partir dos arquivos brutos. [Campanha de rede e defesa](docs/network-campaign.md)

## Documentação técnica

- [Arquitetura e fluxo HTTP](docs/architecture.md)
- [Guia de estudo do código](docs/implementation.md)
- [Operação e restauração](docs/operations.md)
- [Decisões de arquitetura](docs/decisions.md)
- [Matriz de validação e reprodução dos testes](docs/validation.md)
- [Histórico de mudanças](docs/CHANGELOG.md)

## Origin independente e Fase 01.1

Com dados já publicados no volume do mesmo projeto, `docker compose up -d --wait origin` sobe apenas a entrega HLS. O Origin pode subir com volume vazio, situação em que sua saúde responde e os vídeos ainda não existem. A senha é validada pelo Manager quando ele inicia. Para restaurar ou recriar sobre dados existentes, confira os passos de [backup e operação](docs/operations.md). O [guia de robustez](docs/robustness-implementation.md) mostra como executar a regressão com dados sintéticos.
