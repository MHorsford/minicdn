# Operação técnica e administrativa

O [manual do integrante](manual-operacional.md) cobre a instalação limpa e o uso cotidiano com a VPS. Este guia reúne os procedimentos de administração, manutenção e recuperação.

## Plataforma com Origin na VPS

Use `./start.sh` e abra o portal em `http://127.0.0.1:8090`. O catálogo e as três rotas de reprodução ficam disponíveis no uso cotidiano por HTTPS. Autorize a janela apenas para rodadas WAN do Laboratório. `./stop.sh` cancela, persiste o estado e para os componentes locais. [Manual da operação unificada](wan-integration.md)

## Fixture local para desenvolvimento e regressões

Para atualizar uma coleção existente, faça e confira um backup antes de recriar os serviços. [Operação e reversão](#antes-de-atualizar-uma-coleção-existente)

Abra o Debian e entre na raiz Linux deste projeto. Use o Docker Desktop com a integração WSL habilitada para Debian e o Docker Compose. O build baixa as imagens e as dependências. Python, FFmpeg e Nginx da aplicação executam nos contêineres.

~~~bash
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

## Publicar e reproduzir

Na fixture local, gere uma entrada curta com `bash scripts/generate-demo.sh audio demo-com-audio.mp4`. A opção `silent` gera a versão sem áudio. Use o navegador em `http://127.0.0.1:8083`. No Windows, abra `explorer.exe .` a partir do Debian para localizar o arquivo. A configuração inicial de 720p com segmentos de 2 s permite conferir publicação, manifesto e reprodução.

Abra a URL do painel e responda ao desafio HTTP Basic. Escolha um MP4 que contenha vídeo. Um MP4 sem faixa de áudio é válido. Dê um título que ajude a identificar a mídia e selecione o perfil. A interface mostra a transferência primeiro e depois o estado da fila. O vídeo original deve permanecer com o integrante que o enviou.

| Estado | Ação |
|---|---|
| Recebendo upload | Mantenha a página aberta. O arquivo ainda está sendo escrito. |
| Aguardando conversão | Aguarde a tarefa anterior. |
| Convertendo | Observe os segundos de saída reportados pelo FFmpeg. Pode aparecer uma barra indeterminada até a inspeção obter a duração. |
| Publicado | Copie a URL HLS ou abra o player e pressione reproduzir. |
| Falhou | Leia o motivo, guarde o original e envie uma nova cópia após corrigir o problema. Remova a linha falha se quiser limpar a biblioteca. |

Ao confirmar Remover, o item sai da biblioteca e sua URL deixa de ser servida pelo Origin. Um cliente pode conservar cópias que já recebeu durante a validade de cache.

## Configuração e limites

Os padrões residem em `compose.yml` e `.env.example`. Use o painel na mesma origem de `MANAGER_URL`. Escreva as duas URLs no formato de origem usado pelo navegador, sem caminho ou barra final. Se escolher `localhost`, atualize a URL e abra o endereço exatamente com esse host.

| Parâmetro | Padrão |
|---|---|
| `BIND_IP`, `MANAGER_PORT`, `ORIGIN_PORT` | 127.0.0.1, 8083, 8080 |
| `MANAGER_URL`, `ORIGIN_URL` | http://127.0.0.1:8083 e http://127.0.0.1:8080 |
| `ADMIN_USER`, `ADMIN_PASSWORD` | admin e senha ASCII explícita com no mínimo 16 caracteres |
| `MAX_UPLOAD_MIB`, `MAX_DURATION_SECONDS` | 256 MiB e 600 s |
| `MIN_FREE_MIB` | Reserva de 512 MiB no filesystem que recebe cada escrita |
| `FFMPEG_THREADS`, `JOB_CONCURRENCY` | 1 thread solicitada por estágio configurado e 1 conversão |
| `MAX_PENDING_JOBS` | 4 entre recebimento, espera e processamento |
| `UPLOAD_TIMEOUT_SECONDS` | 300 s para receber um upload |
| `PROCESS_TIMEOUT_SECONDS` | 900 s para FFmpeg, inspeção inicial limitada a 30 s |
| `ORIGIN_MAX_AGE` | 3600 s |

## Backup e restauração

Aguarde a fila terminar para evitar interromper uma conversão. Guarde o arquivo e seu SHA-256 em local privado. Os arquivos podem conter títulos e mídia. O snapshot copia o SQLite por sua API de backup e inclui as árvores de mídia e de trabalho, com os serviços parados para consistência entre as duas partes.

~~~bash
install -d -m 700 backups
docker compose stop
(umask 077; bash scripts/backup.sh backup backups/phase01.tar.gz)
docker compose up -d --wait
~~~

Para testar a recuperação, crie um projeto Compose distinto com volumes vazios. Uma das formas é parar o principal durante o ensaio e reaproveitar a configuração loopback em outro nome de projeto. Após restaurar, autentique-se e confira catálogo, manifesto e hash de um segmento. Em caso de erro durante a importação, preserve o arquivo original e use volumes vazios em outra tentativa.

~~~bash
docker compose stop
COMPOSE_PROJECT_NAME=minicdn-restaurado docker compose build media-manager
COMPOSE_PROJECT_NAME=minicdn-restaurado bash scripts/backup.sh restore backups/phase01.tar.gz
COMPOSE_PROJECT_NAME=minicdn-restaurado docker compose up -d --wait
COMPOSE_PROJECT_NAME=minicdn-restaurado docker compose ps
COMPOSE_PROJECT_NAME=minicdn-restaurado docker compose stop
docker compose up -d --wait
~~~

Para executar os dois ao mesmo tempo, use um arquivo local separado com outras portas e URLs. A URL registrada no catálogo é montada na leitura a partir de `ORIGIN_URL`. O caminho HLS dentro do volume permanece o mesmo.

## Logs e diagnóstico

~~~bash
docker compose logs -f origin
docker compose logs -f media-manager
~~~

Aplique uma janela curta e guarde apenas as requisições de mídia. O exemplo abaixo redige o endereço remoto. Revise manualmente o resultado antes de compartilhar, especialmente se usou mídia real.

~~~bash
docker compose logs --since 10m --no-color --no-log-prefix origin |
python3 -c 'import json,sys
for line in sys.stdin:
    if line.startswith("{\"timestamp_utc\""):
        row = json.loads(line)
        row["remote_addr"] = "[redigido]"
        print(json.dumps(row, ensure_ascii=False))'
~~~

`timestamp_utc` guarda segundos Unix em UTC com fração de milissegundo. `body_bytes_sent` exclui cabeçalhos. `request_time` é o tempo total percebido pelo Nginx em segundos. Interprete GET 200 e 206 separadamente de HEAD 200 ou 304 e filtre pelo caminho da mídia e pela janela de coleta.

## Preparação para VPS

Na Fase 02, conferir SSH com chave e chave do host por canal confiável, arquitetura, Debian, espaço útil, franquia, política de firewall e forma de backup. A referência de planejamento é 1 vCPU e 4 GB. Manter 1 tarefa FFmpeg, medir CPU, RAM, fila e espaço antes de ajustar limites, e parar a transcodificação durante medições de rede. Preferir recriar as imagens com Compose e restaurar catálogo e mídia por arquivo verificado com SHA-256.

O Nginx do host publica os virtual hosts HTTPS do Origin e do Admin. O painel usa Basic Auth e limites de requisições e conexões. O SSH com chave permanece como acesso ao sistema operacional e via de contingência para restaurar o painel restrito por túnel.

## Quarentena na recuperação

Quando o Manager inicia, retira da árvore entregue pelo Origin diretórios de publicação sem registro correspondente e versões recusadas pelo catálogo. Também recolhe resíduos legados sem exclusão pendente. Os dados vão para `/media/staging/quarantine` no mesmo volume, por rename, com nome que inclui o ID e um sufixo único. O log registra o ID e o tipo da retirada.

A quarentena é privada, ocupa espaço no volume e entra no backup atual, que inclui staging. A revisão e eventual descarte ou recuperação são ações administrativas separadas. Não republicar diretamente pelo filesystem. A exclusão confirmada pelo painel continua seguindo a exclusão registrada no catálogo.

## Antes de atualizar uma coleção existente

Planeje a janela e use o procedimento de backup acima, preservando arquivo e checksum fora dos volumes Docker. Verifique a cópia por restauração em volumes novos. Os contêineres da mesma instância devem usar o mesmo nome de projeto e volumes. O Origin pode ser operado independentemente para conteúdo que já está no volume. O Manager da Fase 01.1 muda o modo de journal do SQLite sob lock. Não volte a uma imagem anterior sobre dados com transições novas pendentes. Para desfazer a atualização com segurança, use a imagem anterior e o backup anterior em volumes novos.

O restore escreve primeiro em staging privado. O marcador `/state/.restore-incomplete` bloqueia a subida do Manager se a importação falhar. Preserve a tentativa e o arquivo de origem para diagnóstico. Para uma nova tentativa use volumes exclusivos e vazios. O [modelo de proxy TLS](../origin/https-proxy.conf.example) é configuração de referência, para uso após autorização e validação da Fase 02.

## Operar na VPS

Abra o hostname HTTPS do Admin no navegador e autentique-se com a conta compartilhada do painel e siga o mesmo fluxo de publicação e exclusão do ambiente local. Para diagnóstico, confirme primeiro o HTTPS do Origin e depois os dois health checks internos. Use sempre `--env-file /srv/minicdn/.env` ao operar na pasta `/srv/minicdn/current`. Se precisar reiniciar o Manager, confirme no catálogo que nenhuma conversão está ativa. Se o HTTPS falhar após uma mudança de proxy, valide o Nginx e restaure sua cópia anterior. [Comandos de implantação, backup e reversão](deployment-vps.md)

Na VPS, inclua sempre `-p minicdn-abr` nos comandos Compose da release ativa. Para o script de backup, passe `COMPOSE_PROJECT_NAME=minicdn-abr` e `COMPOSE_ENV_FILES=/srv/minicdn/.env` explicitamente. O nome do projeto seleciona os volumes de produção e mantém os volumes originais reservados para rollback.

### Trocar a senha compartilhada

Em janela sem uploads ou conversões, edite somente `ADMIN_PASSWORD` em `/srv/minicdn/.env` pelo SSH e mantenha o arquivo privado. Use uma senha forte e exclusiva de pelo menos 16 caracteres ASCII. Valide a configuração e recrie somente o Manager para o processo ler o valor novo.

~~~sh
cd /srv/minicdn/current
sudo docker compose -p minicdn-abr --env-file /srv/minicdn/.env config --quiet
sudo docker compose -p minicdn-abr --env-file /srv/minicdn/.env up -d --no-deps --no-build --force-recreate --wait media-manager
sudo docker compose -p minicdn-abr --env-file /srv/minicdn/.env ps
~~~

Confirme o login em uma janela privada do navegador para evitar credenciais Basic Auth em cache. O operador relatou que o Manager voltou saudável após a troca e o Origin permaneceu ativo. Um GET sem credencial no Admin deve receber 401 em condições normais. Se receber 429, aguarde e reduza a concorrência. Consulte os logs `/var/log/nginx/minicdn-admin-access.log` e `/var/log/nginx/minicdn-admin-error.log` na VPS. [Acesso e rollback](security.md)

## Operação dos Edges

Use `compose.edges.yml` com o `.env.edges` compartilhado para consultar a VPS. Para ajustes individuais, inclua `.env.edges.local` como segundo arquivo de ambiente. Coloque nele apenas os parâmetros a substituir, como `EDGE_UPSTREAM` ou `EDGE_PLAYER_ORIGIN`. O `.env` do Media Manager continua privado. Use a fixture local para falhas, expiração, invalidação e concorrência. Confirme `X-Edge-ID` e `X-Cache-Status` em cada modo. Para expulsar objetos antigos de um nó, use a limpeza confirmada daquele cache. [Comandos](edges.md)

## Catálogo público - 04.1

Use o catálogo somente para leitura da lista e dos detalhes publicados. Ele não exige a senha do painel. O teste isolado cobre paginação, filtros, proxy/CORS, limites e a falha do Manager com HLS preservado. O proxy HTTPS do Origin está ativo com as duas rotas públicas previstas. [Comandos e contrato](public-catalog.md)

## Publicação adaptativa - 04.2

No upload, selecione Qualidade adaptativa (ABR), resolução máxima e duração alvo. O painel indica a representação atual. O botão Abrir player usa o master e habilita adaptação no HLS.js ou no player nativo. Publicações fixas e antigas continuam com uma playlist única. Publique com antecedência e use o intervalo sem transcodificação para a apresentação.

Se o vídeo gerar menos de duas resoluções distintas, envie em modo fixo. Se falhar por espaço, examine o espaço livre de mídia e staging e o arquivo de log do Manager. A margem inicial usa a soma das representações e o prazo de conversão é compartilhado. Após confirmar a integridade do armazenamento, trate o material de quarentena pelo procedimento já descrito acima.

Na exclusão ABR, todas as variantes saem juntas do Origin. Cópias de cache podem continuar até a expiração. Em restauração, use projeto Compose com volumes vazios. A opção `restore-fixed` é exclusiva para preparar rollback de snapshot de esquema 0. Antes de retornar ao Manager antigo, preserve os volumes ABR e faça o backup misto com a imagem nova.

[Guia de ABR](adaptive-hls.md) · [Atualização e rollback na VPS](deployment-vps.md#atualização-conjunta-do-catálogo-e-do-abr)

## Inventário das redes dos laboratórios Docker

O Docker Desktop local tinha 32 redes e 76 contêineres encerrados. As 30 bridges incluíam a bridge padrão e 29 redes de projetos Mini-CDN. O ensaio anterior recebeu o erro de esgotamento dos pools automáticos ao criar outra rede. Um contêiner parado pode conservar referência a uma rede mesmo com zero endpoints ativos, e uma bridge sem endpoints ainda reserva sua sub-rede.

A limpeza seletiva proposta começa por `minicdn-phase01-1-b64db8-incomplete_default`, `minicdn-phase01-1-b71e37-incomplete_default` e `minicdn-phase01-1-ecc06d-incomplete_default`. Para cada rede, conferir o rótulo do projeto, `docker network inspect`, as referências de todos os contêineres e as evidências históricas. Nesse inventário, as três redes pertenciam a ensaios encerrados e estavam sem endpoints, contêineres do projeto ou referências de outros projetos. Mediante autorização, a remoção explícita só dessas redes com `docker network rm REDE` preserva os volumes, logs e backups. Reavalie a necessidade das demais redes separadamente. [Docker network inspect](https://docs.docker.com/reference/cli/docker/network/inspect/) · [Docker network rm](https://docs.docker.com/reference/cli/docker/network/rm/)

## Operar o portal da 04.3

Use o endereço de loopback publicado e inicie os Edges apenas quando quiser selecioná-los. A página registra dados de reprodução a partir de Iniciar sessão. A origem de CORS é `http://127.0.0.1:8090`. Se uma fonte falhar, consulte o histórico e encerre a sessão antes de mudar o destino. Se o catálogo estiver indisponível, a indicação de cópia desatualizada informa a idade e mantém a última lista completa da página.

Selecione Experimental em Streaming para controlar o cache HTTP do navegador. O Edge atualizado precisa confirmar a capacidade antes de iniciar. Em testes, use contexto isolado e mantenha o formulário com a mesma fonte até concluir ou encerrar. O JSON exportado contém offsets, UTC, códigos HTTP e identificadores que podem ser localizados nos logs. [Comandos de início e parada](portal.md#iniciar-e-parar)

## Operar clientes virtuais

O gerador tem contêiner, volume de resultados e rede próprios. Use os Edges do laboratório, com upstream interno conferido antes da carga. Acompanhe grupos pela CLI, pare a emissão com cancelamento explícito e copie os arquivos antes de desmontar uma sessão de teste. O comando stop preserva volume e logs. [Instalação, operação, análise e retorno aos mesmos artefatos](loadgen.md)

## CDN Controller local

Use a composição explícita de laboratório para estudar políticas de seleção e assimetria de carga. O portal do perfil padrão continua adequado para seleção manual. Verifique primeiro as duas bridges, os upstreams e o bind das portas. Conserve o mesmo projeto ao parar os serviços. [Início, checagem, execução e parada](controller.md#iniciar-o-laboratório)

## Perfis e recuperação do laboratório

O perfil normal mantém os Edges configurados via `.env.edges`. Para carga e roteamento experimental inicie um workspace com o Runner. Use Ctrl+C para parar seu projeto. Cancele um experimento pelo portal para preservar a interface e restaurar a zona comum. Retome o mesmo workspace com `serve --recover` quando houver uma interrupção inesperada. [Comandos e trilha acadêmica](experiment-lab.md)

## Preparar repetição controlada

Use o laboratório isolado e um Chrome com perfil dedicado. Confira o upstream e as cotas antes dos testes. Use a mesma distribuição pelos Edges em B/C/D, preserve os logs de warm-up e encerre as sessões de navegador antes de uma rodada científica. No histórico preserve o ID do bloco e da revisão junto ao trace. [Comandos de diagnóstico e limites](performance-stability.md#reprodução)

## Campanha científica local

Prepare corpus e espaço livre, confira as redes isoladas e encerre sessões interativas. Preserve o SHA-256 do protocolo antes de iniciar a matriz. Durante uma rodada use somente a interface para inspeção de baixo impacto, ou acompanhe o índice em disco. Em interrupção, o supervisor encerra Runner e tarefas temporárias. Guarde o run original antes de qualquer repetição e distingua timeout de preparo de falha durante a demanda. [Comandos e recuperação](benchmark-report.md#reprodução)


## Operar a emulação da 05.1

Use um workspace privado e a mídia sintética em um projeto descartável. Rode o probe do kernel antes de iniciar. Ao encerrar, use `stop` na CLI para restaurar a rede e parar só o projeto de laboratório. Se o executor foi morto à força, use o mesmo workspace com `status`, `reset` e `verify`. Os serviços normais do Mini-CDN mantêm seus projetos e caches separados. [Comandos e recuperação](network-emulation.md#operação-e-recuperação)


## Agendar e recuperar emulação da 05.2

Use `serve --netem` no laboratório do Runner e importe `scenarios/experiments/netem-timeline.json`. No modo exploratório, restaure baseline pelo painel ou CLI. As transições futuras desse plano serão descartadas e registradas. Cancele a rodada para fechar conexões e restaurar filas e cache. Para retomar um workspace interrompido, use `serve --recover --netem`. [Comandos exatos](network-integration.md#como-operar)


## Campanha de rede local

Use `scripts/network_campaign/run.py` para congelar e executar a matriz em um workspace dedicado. O relatório inclui preparação, orçamento, cancelamento, reprodução e geração de gráficos. Use as séries arquivadas para a apresentação. [Guia e roteiro de defesa](network-campaign.md)

## Cabeçalho da MiniCDN 2.0

Use Início para a biblioteca, Laboratório para os roteiros e Clientes para grupos. Em Início, Assistir agora seleciona a publicação no player. Player e controles abre o Streaming diretamente, inclusive quando o catálogo estiver vazio. Infraestrutura, Resultados e Arquitetura têm acesso direto. Avançado abre o painel de configuração existente. Preparar aula abre o fluxo de recortes. No teclado, use Tab para alcançar Ir para o conteúdo e Enter para ativar o link. O procedimento de publicação continua no Media Manager. [Manual do integrante](manual-operacional.md)

## Painéis e tela cheia do player

Configurações deixa acessíveis os seletores reais. Teste rápido e Métricas podem ser usados no mesmo contexto enquanto se acompanha o vídeo. Encerrar sessão finaliza a sessão. Pausar mantém a sessão. Na W2 os controles manuais de mídia permanecem bloqueados. Ver séries e histórico leva às séries existentes e à exportação quando disponível. [Avaliação visual isolada](interface.md#avaliar-o-player-sem-infraestrutura)

## Reprodução dedicada

Voltar à biblioteca, Teste rápido e Estatísticas para nerds ficam na barra superior. Qualidade, Configurações, tela cheia e encerramento ficam na barra inferior. Cada painel pode ser fechado no próprio cabeçalho. Nos celulares em retrato, role dentro da folha do Teste rápido para alcançar os demais controles durante a reprodução. Em **Estatísticas para nerds → Séries e histórico**, use os filtros e Exportar JSON pelo mesmo player. [Capturas e procedimento isolado](interface.md#capturas-isoladas)

## Navegar em telas estreitas

Abra Menu para acessar a biblioteca e as áreas técnicas no celular. Na biblioteca, a busca por título é local. A seta circular atualiza a lista de publicações pela consulta existente. No player, revise as opções da sessão na área de configuração e inicie explicitamente quando desejar. [Prévia isolada e capturas](interface.md#capturas-comparativas-da-etapa-51)

## Trabalho no Laboratório dedicado

Escolha um dos roteiros no menu de cenários. Revise os campos e use Revisar plano antes de executar. O painel Execução reúne os estados do Runner, cancelamento e Histórico técnico da execução. No celular, use Ver execução para chegar a esse painel. Para arquivo JSON, abra **Configuração avançada e importação de cenários**. [Procedimento isolado](interface.md#capturas-das-etapas-60-e-61)

## Acompanhar grupos na aba Clientes

Abra Clientes para consultar a saúde do Runner e a fase da rodada. A coluna Planejada acompanha o rascunho. Rotas reportadas mostra as associações dos consumidores ativos na amostra. Em Entrega HTTP por destino, consulte tentativas, volume, taxa, cache e a identificação em respostas recentes.

Selecione um grupo para ver parâmetros e contagens. Remover do plano altera o rascunho no navegador. Aplicar quantidade e Encerrar grupo usam os comandos e recibos do Runner. Cancelar execução atua na rodada. Para criar grupos, abra Laboratório. Para operar os consumidores rápidos, use o painel no player. [Prévia isolada e capturas](interface.md#capturas-e-revisão-visual)

## Demonstração dos ambientes técnicos

Em Infraestrutura, percorra o fluxo de conteúdo e o painel de controle. Selecione um Edge para consultar as medições. A seção de roteamento registra reatribuições quando há evento do Controller. Em Resultados, escolha a execução pelo nome e condição, e use Arquivos da execução para abrir os downloads. Em Clientes, consulte os grupos da rodada e o rascunho sem perder a configuração do Laboratório ao navegar. [Prévia isolada](validation.md#minicdn-20---consolidação-da-etapa-6)

## Demonstração em sala

O roteiro breve está no [guia para apresentação](manual-operacional.md#guia-rápido-para-apresentação-em-sala). Use a estimativa do preparo e os estados de execução para orientar a operação. Na reutilização, aguarde a revalidação pelo Runner. Encerre separadamente tratamentos rápidos, clientes virtuais, player e rodadas ativas quando aplicável. A [prévia estática](../portal/static/architecture-preview.html) permite explicar os fluxos com a instalação desligada.

## Capa opcional e acesso ao Admin

No Media Manager, selecione uma capa opcional ao publicar o MP4. Para uma publicação existente, abra Adicionar capa ou Editar capa na Biblioteca. Use a prévia e então salve a imagem. Remover capa mantém o vídeo publicado. São aceitos JPEG, PNG e WebP até 3 MiB, com limite de 16.777.216 pixels na decodificação. A MiniCDN gera um JPEG com até 960 × 540 e preserva a proporção. Recomenda-se 16:9.

Na [fixture local](#fixture-local-para-desenvolvimento-e-regressões), use o Admin em `127.0.0.1:8083` e o Origin em `127.0.0.1:8080`, com mídia e volumes de teste. Se desejar conferir o portal com o mesmo conjunto, use o proxy local da [fixture do catálogo](public-catalog.md#reproduzir-localmente), que reúne catálogo e Origin em `127.0.0.1:47089`. O link Admin do portal aponta para a VPS. Abra o endereço local diretamente para avaliar o painel de desenvolvimento. Preparar aula fica dentro de Laboratório.

Para conferir Admin e portal juntos sem rodar a suíte, prepare um arquivo privado `.env.capas-local` com uma senha administrativa de teste, `BIND_IP=127.0.0.1`, `ORIGIN_PORT=47080`, `MANAGER_PORT=47083`, `ORIGIN_URL=http://127.0.0.1:47089`, `MANAGER_URL=http://127.0.0.1:47083` e `PORTAL_ORIGIN=http://127.0.0.1:8090`. Use portas livres e um checkout no WSL.

```bash
docker compose --env-file .env.capas-local -p minicdn-demo-capas -f compose.yml -f tests/compose.phase04_1.yml up -d --build
PORTAL_CATALOG_ORIGIN=http://127.0.0.1:47089 docker compose --env-file .env.capas-local -p minicdn-demo-capas-portal -f compose.portal.yml up -d --build
```

Abra o Admin em `http://127.0.0.1:47083` e o portal em `http://127.0.0.1:8090`. Use somente um MP4 de teste. Atualize o catálogo após editar a imagem. Para encerrar, execute os mesmos comandos Compose com `stop` no lugar de `up -d --build`.

Antes de uma implantação autorizada, faça backup e guarde a revisão anterior. Atualize juntos o Media Manager e a configuração do Origin. No proxy HTTPS do Admin, confira o limite total multipart de 260 MiB para os limites padrão. Valide a sintaxe do Nginx antes de recarregar e confirme o catálogo público, o JPEG e o acesso autenticado. Distribua o portal atualizado aos integrantes.

Para rollback, preserve um backup feito com a versão com capas. Restaure a revisão anterior do Manager, do Origin e do proxy. Para preservar as capas de publicações adaptativas, faça o rollback usando uma cópia dos volumes anterior à implantação ou exporte as capas antes de iniciar o Manager antigo. A recuperação antiga pode mover `cover.jpg` para quarentena. Um portal antigo ignora o campo opcional, e o portal novo usa a capa gráfica quando a API antiga omite o campo.

O portal carrega as imagens do Origin configurado no catálogo. Vídeos sem
capa exibem a arte padrão. Para atualizar um portal instalado, siga o
[procedimento de reconstrução](instalacao.md#atualização-para-exibir-as-capas-do-origin).
