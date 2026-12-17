# Validação da Mini-CDN

As matrizes registram os resultados de cada configuração na data indicada. Os identificadores das fases relacionam ensaios, revisões e evidências. Um resultado obtido com serviços simulados tem alcance limitado ao cenário descrito.

## Origin local (fase 01)

**Data local:** 26/11/2026 (America/Sao_Paulo). **Ambiente:** Debian 12.9 x86_64 em WSL2, Docker Desktop 4.100.1, Engine/CLI 29.9.3 e Compose v5.7.1. O Engine informou 4 CPUs e cerca de 4,8 GiB de RAM disponíveis. Os casos usam somente mídia sintética. A equipe arquiva as saídas brutas localmente por identificador de execução. Os procedimentos abaixo permitem repetir os ensaios.

## Critérios de aceitação

| ID | Procedimento | Resultado observado |
|---|---|---|
| O01 | Validar Compose, testar configuração Nginx e inspecionar saúde dos dois serviços. | PASSOU · Compose v5.7.1, dois serviços saudáveis e validação de configuração Nginx. Montagem de mídia só leitura confirmada no Origin. |
| O02 | Enviar MP4 sintético com áudio e MP4 sem áudio por multipart, obter ID e acompanhar o catálogo. | PASSOU · os dois POST retornaram 202 e chegaram a publicado, com H.264/AAC e com H.264 sem áudio. |
| O03 | Confrontar manifesto VOD e segmentos e decodificar por HTTP. | PASSOU · manifesto fechado, todos os segmentos obtidos e decodificação FFmpeg via HTTP com saída 0 nas duas mídias. |
| O04 | Verificar GET, HEAD, MIME, Cache-Control, ETag/304, Range e 404. | PASSOU · GET/HEAD 200, MIME, Cache-Control, ETag/304, Range 206, CORS restrito e 404 com no-store. |
| O05 | Calcular SHA-256 dos bytes via GET e no volume. | PASSOU · SHA-256 do primeiro segmento baixado igual à cópia do volume em cada vídeo. |
| O06 | Usar o player no navegador e verificar quadros e relógio de reprodução. | PASSOU · Chrome 158.0.8127.37 selecionou um MP4 no formulário, obteve manifesto e segmentos, chegou a 2,023 s de reprodução e registrou 66 quadros no caminho nativo. Em uma segunda execução, HLS.js/MSE atingiu 2,021 s e 64 quadros. |
| O07 | Reiniciar e recriar os serviços, mantendo volumes. | PASSOU · restart do Manager e recriação dos dois contêineres preservaram IDs, catálogo, URL e disponibilidade do manifesto. |
| O08 | Exercitar autorização, vazio, arquivo inválido, limite em upload chunked e rotas privadas. | PASSOU · 401 sem credencial, 403 sem cabeçalho de ação ou a partir de outra origem, 422 para ID inválido, 404 para staging e SQLite, arquivo vazio e MP4 inválido recusados e 413 em upload chunked. |
| O09 | Observar recusa de MP4 corrompido, ausência de mídia parcial e recuperação após restart. | PASSOU · MP4 corrompido falhou no FFmpeg sem publicação parcial. Após reinício, staging e original interrompidos foram removidos e a versão completa foi recuperada. |
| O10 | Exportar logs reais do Origin, diferenciando HEAD e GET parcial. | PASSOU · exportação JSON incluiu HEAD sem corpo e GET parcial com 206 e 188 bytes. Endereço remoto redigido na evidência. |
| O11 | Fazer upload e copiar URL, confirmar remoção, gerar backup e recriar catálogo e mídia. | PASSOU · formulário, URL copiada e exclusão confirmada no navegador. Backup com os serviços ativos recusado. Restauração recuperou SQLite e os cinco segmentos com os mesmos hashes. |
| O12 | Usar dois projetos locais, trocar portas e URLs, verificar binds de loopback e CORS. | PASSOU · duas instâncias simultâneas em loopback com portas 18080/18083 e 28080/28083. URLs e CORS seguiram a configuração, sem alteração dos objetos HLS. |

Para a Fase 01, tarefas interrompidas antes do rename são marcadas falhas. O cenário de teste injeta estados e arquivos sintéticos que representam interrupção durante staging e após rename, e reinicia efetivamente o Manager. Essa simulação determinística cobre a reconciliação.

## Execuções e versões efetivas

- `20261126-local-01` registrou o ambiente e a tentativa que recebeu HTTP 503 durante consulta concorrente ao catálogo. A mídia chegou a `publicado` e o `integrity_check` retornou `ok` posteriormente. A causa interna específica do 503 não foi capturada. O catálogo passou a serializar as operações curtas com o trabalhador.
- `20261126-local-02` executou o smoke test, o navegador e a restauração em volumes isolados. O 503 não voltou a ocorrer no teste.
- `20261126-local-03` repetiu a publicação, as falhas, a persistência e os logs após ajustar o diagnóstico sanitizado do FFmpeg. O vídeo corrompido saiu com código 183 e gerou a categoria «unidade de vídeo inválida».

Contêineres e navegador usados: Nginx 1.30.8, Python 3.13.11, SQLite 3.46.1, FastAPI 0.135.1, Starlette 0.52.1, Uvicorn 0.41.0, python-multipart 0.0.26, FFmpeg e ffprobe 8.0.1, HLS.js 1.7.4 e Chrome 158.0.8127.37. O Docker confirmou 1 vCPU e 768 MiB de RAM para o Manager.

## Reproduzir o teste HTTP

Use um projeto Compose exclusivo com catálogo vazio. O teste recria os dois contêineres, testa remoção de mídia sintética e injeta estados no SQLite. Escolha outras portas se 18080 e 18083 estiverem ocupadas e ajuste as URLs.

~~~bash
umask 077
test -f .env.phase01-test || (set -o noclobber; cp .env.example .env.phase01-test)
nano .env.phase01-test
# Preencha ADMIN_PASSWORD e configure MAX_UPLOAD_MIB=2.
# Configure ORIGIN_PORT=18080 e ORIGIN_URL=http://127.0.0.1:18080.
# Configure MANAGER_PORT=18083 e MANAGER_URL=http://127.0.0.1:18083.
export COMPOSE_ENV_FILES=.env.phase01-test COMPOSE_PROJECT_NAME=minicdn-phase01-check
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T origin nginx -t
docker compose ps
MINICDN_TEST_EXCLUSIVE=1 python3 tests/smoke.py
~~~

O teste HTTP constata existência e integridade, estrutura do manifesto, codecs e decodificação com saída zero. O roteiro do [primeiro upload](operations.md#publicar-e-reproduzir) permite validação manual do player. Quando houver Playwright disponível, `tests/browser.cjs` recebe o caminho do MP4 sintético e usa variáveis `MINICDN_BROWSER_URL`, `MINICDN_BROWSER_USER`, `MINICDN_BROWSER_PASSWORD` e `MINICDN_BROWSER_PROGRAM`. O script usa Chrome em modo headless e detecta avanço do tempo, quadros, resolução e requisições para o Origin. Execute `node tests/browser.cjs caminho/do/video-sintetico.mp4` com Playwright instalado ou já disponível no ambiente. No Windows, execute a partir de uma pasta local quando o Node não puder resolver módulos no caminho UNC do WSL. `MINICDN_BROWSER_FORCE_MSE=1` exercita o caminho de HLS.js ao ocultar do script a indicação de suporte HLS nativo do elemento de vídeo.

## Reproduzir a restauração em portas alternativas

Crie `.env.phase01-restore` a partir do ambiente de teste, preserve credenciais em arquivo local e ajuste para `ORIGIN_PORT=28080`, `MANAGER_PORT=28083` e URLs correspondentes. Use volumes novos no projeto de restauração.

~~~bash
install -d -m 700 backups
docker compose stop
bash scripts/backup.sh backup backups/validacao-phase01.tar.gz
docker compose up -d --wait

COMPOSE_ENV_FILES=.env.phase01-restore COMPOSE_PROJECT_NAME=minicdn-phase01-restore \
  docker compose build media-manager
COMPOSE_ENV_FILES=.env.phase01-restore COMPOSE_PROJECT_NAME=minicdn-phase01-restore \
  bash scripts/backup.sh restore backups/validacao-phase01.tar.gz
COMPOSE_ENV_FILES=.env.phase01-restore COMPOSE_PROJECT_NAME=minicdn-phase01-restore \
  docker compose up -d --wait
python3 tests/restore.py
~~~

## Limites da validação

Os cenários locais validam o fluxo de origem. Avaliação de cache Edge, desempenho comparativo, QoE sob carga e condições da VPS dependem das próximas fases. Métricas de reprodução do teste são confirmações funcionais.

## Regressão da quarentena

Execução `20261126-recovery-01` em Debian WSL2, com credenciais e dois volumes de teste novos, binds loopback nas portas 48080 e 48083 e somente mídia sintética. Para repetir os testes do módulo a partir da raiz:

~~~bash
docker build -t minicdn-recovery-test:local media-manager
docker run --rm --network none -e PYTHONPATH=/opt/minicdn \
  --mount "type=bind,src=$PWD/tests/test_recovery.py,dst=/tmp/test_recovery.py,readonly" \
  minicdn-recovery-test:local python /tmp/test_recovery.py -v
~~~

O teste de integração usa o procedimento HTTP desta página com nome de projeto exclusivo. `exercise_recovery` faz uma cópia sintética sem linha no catálogo, cria um resíduo legado e reinicia somente o Manager para acionar a reconciliação. O segmento órfão retornou HTTP 200 antes e 404 depois. O SHA-256 na quarentena coincidiu com o original. O conteúdo do resíduo legado foi preservado, e a versão registrada continuou acessível com o mesmo hash. Os cinco testes de módulo do código final passaram no SQLite temporário do host.

A regressão HTTP também passou por publicação, leitura, recriação, logs e exclusão via API. A imagem do smoke foi construída antes da extensão que trata um diretório no lugar do manifesto. A imagem final teve o SHA-256 de `jobs.py` equivalente ao do checkout e passou os cinco testes do módulo em contêiner isolado.

O ambiente de uso normal não foi recriado. O navegador e a restauração de backup continuam com a evidência histórica da Fase 01.

## Fase 01.1

R01.1-R10.1 passaram no recorte registrado no [relatório de implementação](robustness-implementation.md#matriz-observada). A execução final conferiu 15 testes de módulo, nove hashes de objetos no restart/rebuild/restore e interrupção real do FFmpeg. O limite de um núcleo valeu para os serviços do laboratório e o teste de disco usou somente tmpfs descartável.

## Fase 02 - implantação inicial de 27/11/2026

| Gate | Resultado observado |
|---|---|
| V01 | PASSOU. Inventário SSH e baseline Git conferidos. Franquia e prazo são dados históricos do painel. Custos, excedentes e vigência atual continuam pendentes de confirmação. |
| V02 | NÃO EXECUTADO integralmente. SSH com fingerprint validado, Docker e serviços saudáveis, bind em 127.0.0.1 e portas 8080, 8083 e 5355 inacessíveis do WSL. Naquele momento, vínculo visual do firewall e console do provedor aguardavam confirmação. Consulte o registro complementar abaixo. |
| V03 | PASSOU. DNS A esperado, TLS 1.2 e 1.3 com certificado verificado, SNI desconhecido rejeitado, 301 nos dois nomes em HTTP, webroot ACME preservado, Admin público 403, túnel sem credenciais 401, mutação indevida 403 e CORS restrito. Renovação simulada relatada pelo operador. |
| V04 | PASSOU. Upload sintético, manifesto e cinco segmentos por HTTPS, hashes iguais aos do volume, Range 206, FFmpeg decodificou e Chrome reproduziu com HLS.js/MSE por cerca de 2,016 s com 64 quadros em 640×360. Exclusão do teste de navegador confirmada. |
| V05 | PASSOU. Restart preservou seis hashes, cópia da VPS saiu com SHA-256 igual e restore em volumes isolados preservou catálogo e seis hashes. Rollback do proxy 200 → 503 → 200. Rollback entre revisões de aplicação documentado para a primeira atualização. |
| V06 | PASSOU no recorte leve. Upload interno e publicação em 2,54 s. Manager com máximos amostrados de 97,87% CPU e 114,4 MiB RAM. Origin até 2,773 MiB. Cinco GETs externos com TCP acumulado 141-182 ms e TTFB 427-468 ms. ICMP indisponível no WSL e sem resposta em quatro tentativas do Windows. |
| V07 | Manual operacional, estado e evidências sanitizadas atualizados. Os 15 testes de módulo passaram na imagem implantada, em contêiner isolado sem rede. A execução de produção usa a revisão de aplicação registrada no manual. |

O tempo TCP é acumulado até a conexão, incluindo a resolução local. As amostras são de um cliente no WSL e descrevem o caminho direto nesta sessão. O ensaio deixa uma mídia sintética do teste interno publicada para verificação. A mídia separada usada pelo navegador foi excluída. [Implantação e resultados](deployment-vps.md) · [Acesso administrativo](security.md)

## Fase 02 - verificação complementar do operador em 27/11/2026

| Verificação | Resultado informado pelo operador |
|---|---|
| V02 · Infraestrutura | Grupo de firewall ativo e associado à VPS no hPanel. Login de recuperação pelo console web confirmado. Exceção temporária de sudo revogada e exigência de senha restabelecida. Com a inspeção inicial, completa o V02. |
| V03 · Acesso direto | Sintaxe do Nginx aprovada. GET do Admin e da API sem credencial retornaram 401. Origin `/healthz` retornou 200. Login pelo navegador aprovado após rotação da senha e recriação exclusiva do Manager. |
| V04 · Fluxo de mídia | Upload, conversão, reprodução, persistência após atualizar a página e exclusão no catálogo aprovados. Vídeo de 275,7 s, 1280 × 640, 2.516,9 kb/s, 84.706,5 KiB de HLS, 46 segmentos com duração alvo de 6 s. |
| Limitação do Admin | 40 GETs sem credencial, concorrência máxima de dez tarefas. 28 respostas 401 e 12 respostas 429. O ensaio mede o efeito agregado e não isola os controles de taxa e concorrência. |
| Rollback para túnel | Backup funcional anterior relatado. Reversão após a abertura do Admin não executada. |

Resultados provenientes do runbook do operador. A persistência desse teste se refere ao recarregamento da página. O restart e a restauração isolada pertencem à implantação inicial. O operador confirmou a exclusão no catálogo, sem inspeção física de cada objeto HLS. [Manual de implantação](deployment-vps.md)

## Fase 03 - Edges, 27/11/2026

| Critério | Execução e evidência |
|---|---|
| A01 / E01 | PASSOU. Dois serviços saudáveis e `nginx -t` local aprovado. Stack HTTPS iniciada apenas com Edges. |
| A02-A04 / E02-E04 | PASSOU. Fixture com manifesto e quatro segmentos iguais por SHA-256, MISS → HIT em cada Edge e MISS inicial independente no segundo. Nos HITs, a fixture não recebeu outro GET. Os IDs de logs do Edge e da fixture coincidiram nos fetches observados. |
| A05 | PASSOU. O manifesto retornou HIT após reinício e após recriação do Edge 1 no mesmo volume. |
| A06 / E06 | PASSOU. Após limpeza explícita do volume de Edge 1, esse nó voltou a MISS e o Edge 2 manteve HIT. Bytes do Origin intactos. Aquecimento por manifesto e leitura do último segmento em HIT. |
| A07 / E05 | PASSOU. Dois GETs em modo DISABLED chegaram à fixture, com corpos iguais aos da referência. |
| A08 | PASSOU. Dez clientes locais sincronizados em um segmento frio, fixture com 0,65 s de atraso. Lock ligado gerou 1 consulta upstream e 9 HITs. Desligado gerou 10 consultas. |
| A09 / E06 | PASSOU. TTL curto, 304 no upstream e 200 REVALIDATED no Edge. |
| A10 | PASSOU. Entrada expirada com 503 no Origin resultou em 503 no modo estrito e 200 STALE no resiliente. Entrada fresca continuou HIT e ausência resultou em falha. Parar a fixture demonstrou que perda de resolução DNS pode impedir STALE. Prova de recuperação com fixture local retomada. |
| A11 / E06 | PASSOU. 404 não foi armazenado. Após exclusão simulada houve HIT até expiração e depois 404. Range 206 preservou bytes, Range inválido retornou 416, HEAD sem corpo e ambos os validadores produziram 304. GET inteiro manteve a integridade. |
| A12 | PASSOU. Origin HTTPS real validado. Fixture TLS respondeu 502 com CA não confiável, 200 com cadeia confiável e 502 por hostname errado. Rotas, métodos, cookies, credenciais, query, CORS permitido e CORS recusado verificados. |
| A13 | PASSOU. Rebuild local do Manager, 15 testes de módulo e suíte de integração da Fase 01.1 com saída zero. O ensaio preservou publicação, HTTP/HLS, persistência, restauração, recuperação e limites nos projetos descartáveis. |
| A14 | PASSOU. Logs JSON interpretados, upstream ausente em HIT, volumes e portas de loopback inspecionados. Driver local com limite de três arquivos de 10 MiB, 0,5 CPU, 128 MiB e 32 PIDs por Edge. |
| E07 | PASSOU. Chrome 158.0.8127.37 com HLS.js 1.7.4 reproduziu a mesma mídia no acesso direto, no Edge sem cache e nos dois Edges com cache. Cada caminho fez cinco requisições HLS, passou de um segundo e apresentou 28-30 quadros na amostra. |
| E08 | PASSOU no escopo de leitura autorizado. No HTTPS remoto, manifesto e cinco segmentos coincidiram por SHA-256. Edge 1 fez seis MISS e seis HIT, Edge 2 apresentou independência e dois GETs em DISABLED. Evidência do upstream vem dos logs dos Edges. Consultas ao Origin foram contadas diretamente na fixture. |

A implementação foi verificada em Docker Desktop e Debian WSL2, x86_64, Engine 29.9.3 e Compose 5.7.1. O início exigiu recuperar a disponibilidade do Docker Desktop local. O primeiro ensaio de limpeza demorou além do TTL de 120 s e o Edge 2 revalidou. A repetição usou frescor longo, mantendo TTL curto apenas na expiração. Os códigos 502/504 de indisponibilidade dependem da falha e do DNS. Esses ensaios demonstram mecanismos sob cenários específicos. A comparação quantitativa de desempenho e QoE permanece para a fase prevista. [Comandos, contratos e limitações](edges.md)

## Fase 04.1 - catálogo público e CORS, 27/11/2026

| Gate | Resultado observado |
|---|---|
| P01 | **PASSOU.** Lista vazia, página com cursor, limite de 100, detalhe, campos públicos explícitos e metadados ausentes como `null`. IDs inválidos, inexistentes, falhos e excluídos ficaram fora da leitura. O teste SQLite isolado verificou todos os estados privados. |
| P02 | **PASSOU no recorte local.** Proxy aceitou GET apenas nas rotas previstas. Rotas administrativas seguiram fora do host de mídia e Admin preservou 401/403. O catálogo manteve `no-store`, CORS permitido/negado e ausência de credenciais. No HLS, Admin e portal tiveram CORS autorizado. O proxy registrou 429 de taxa e de conexões por IP. |
| P03 | **PASSOU.** Após parar o Manager de teste, o catálogo devolveu 504. O manifesto e os quatro segmentos conservaram SHA-256 no acesso direto ao Origin e via proxy. |
| Regressão O02-O05 e exclusão | **PASSOU no recorte.** Upload autenticado, publicação HLS fixa, FFmpeg decodificando por HTTP, MIME, condicionais, Range, CORS e exclusão de outra mídia sintética. |
| Modelo HTTPS | **Sintaxe aprovada.** `nginx -t` em contêiner sem rede, com certificado sintético e os mesmos includes de catálogo. |

O limite total do virtual host está configurado e passou na validação de sintaxe. O ensaio de conexões exercitou o limite por IP, sem forçar o limite total com múltiplas origens. Os tempos são limites operacionais iniciais e a validação não estabelece capacidade da VPS. Aplicação remota e comportamento no portal dependem de entregas próprias. [Reprodução e contrato](public-catalog.md)

## Fase 04.2 - Streaming adaptativo

Execução local em Debian WSL2 com Docker Desktop e mídias sintéticas. O perfil de execução do Manager é 1 CPU, 768 MiB e 96 PIDs. O FFmpeg usa uma thread por encoder por padrão. Essas cotas verificam o laboratório. A execução não mede o desempenho da VPS.

### Reproduzir os gates B01-B06

Pré-requisitos do laboratório: Docker Compose, Bash com GNU timeout, Git com o histórico da 04.1, Python 3, FFmpeg e OpenSSL já disponíveis. Para a troca no navegador, disponibilize Node, Playwright e Chrome/Chromium de uma instalação existente. O Compose da aplicação distribui HLS.js fixo e não precisa destes três últimos componentes.

~~~bash
# Preencha os caminhos da sua instalação Playwright/Chrome para o teste de navegador.
export ABR_NODE=/caminho/para/node
export ABR_CHROME=/caminho/para/chrome
export ABR_PLAYWRIGHT=/caminho/para/node_modules/playwright
timeout -k 180s 19m bash tests/run_phase04_2.sh "/tmp/minicdn-abr-$(date +%s)"
~~~

No WSL com Node nativo do Windows, use o caminho Linux de `node.exe`, os caminhos Windows de `ABR_CHROME` e `ABR_PLAYWRIGHT` e um `ABR_BROWSER_TMP` sob `/mnt/c`. Sem `ABR_NODE`, o roteiro segue com a decodificação FFmpeg e registra a troca no navegador como não executada. Cada execução usa as portas de loopback 47080, 47083, 47089, 47181 e 47182, projetos Compose exclusivos em uma única rede de laboratório, credencial efêmera, upstream local explícito, cópia do código 04.1 e armazenamento isolado. Em saída, erro ou sinal, para seus contêineres e preserva logs, volumes e os backups sintéticos sob `backups/` ignorado pelo Git.

Se o Docker esgotar as sub-redes automáticas, `ABR_TEST_NETWORK` permite reaproveitar uma rede exclusiva de laboratório ABR sem contêineres conectados. O roteiro confere o rótulo e os endpoints dessa rede e usa volumes novos.

A regressão dedicada da 04.1 usa as mesmas primeiras três portas. Execute após a parada da 04.2. [Comando da 04.1](#fase-041---catálogo-público-e-cors-27112026)

### Resultado observado em 27/11/2026

| Gate | Estado | Evidência |
|---|---|---|
| B01 | PASSOU | Snapshot da revisão 04.1 com esquema 0 restaurado em volumes novos e migrado para 1. Catálogo, URL fixa e dois SHA-256 legados preservados. Nova publicação fixa decodificada por HTTP. |
| B02 | PASSOU | Job de 8,4 s gerou 640 × 360, 854 × 480 e 1280 × 720. Entrada menor gerou duas qualidades, incluindo 800 × 450 sem upscale. Foram observados cortes de 2, 4, 6 e 10 s, GOP e PTS de vídeo alinhados, áudio muxado e vídeo sem áudio. Chrome/HLS.js reproduziu e trocou de 640 para 854 pixels de largura. |
| B03 | PASSOU | Ordem observada 360p → 480p → 720p, progresso por perfil, uma tarefa de conversão, 1 thread, quota de 1 CPU/768 MiB/96 PIDs. Fila 4 com POST 429 acima do limite, exclusão 409 durante upload e vagas liberadas. Orçamento único de prazo e espaço, com teste de parada por reserva insuficiente. |
| B04 | PASSOU | SIGKILL real na segunda representação, ENOSPC real em tmpfs durante codificação, falha de espaço antes de rename e falha SQLite após rename. O catálogo omitiu transições incompletas, a recuperação idempotente preservou o conteúdo e o teste de módulo legado passou. |
| B05 | PASSOU | Restore misto preservou 36 hashes ABR e dois legados, com exclusão da árvore adaptativa em volumes de teste. `restore-fixed` rejeitou o backup misto. O código 04.1 rodou em volumes novos restaurados do snapshot anterior e preservou a URL e os hashes legados. |
| B06 | PASSOU | Nos dois Edges, master/variantes/segmentos preservaram MIME e SHA-256 e passaram de MISS para HIT. Houve 206, 304, CORS previsto, bloqueios de método, query, URI não canônica e link simbólico. TLS local retornou 502 sem CA, 200 com a CA, 502 com nome divergente. Com Manager parado o catálogo retornou 504, o Origin entregou HLS e ambos os Edges responderam HIT. |

**Cotas e consumo.** `cpu.max = 100000 100000`, `memory.max = 805306368` e `pids.max = 96` no Manager. O job de 8,4 s com três representações demorou 28,88 s entre o POST e o polling de conclusão. A amostra de `memory.peak` foi de 232.058.880 bytes (221,3 MiB) e `cpu.stat` contabilizou 60,45 s de CPU desde a partida, incluindo os outros jobs e a decodificação do teste.

**Regressões.** Fase 01, upload fixo por padrão e explícito, autenticação, MIME, HEAD, Range, ETag e decodificação. Fase 01.1, 15 testes de recuperação e persistência, recusa HTTP 507 em tmpfs cheia, SIGKILL, migração e snapshots. Fase 03, regressão direcionada dos dois Edges, cache, erros, CORS e TLS. Fase 04.1, P01-P03 novamente aprovados na suíte dedicada. As medições ficam no repositório acadêmico, em `evidence/phase04/20261127-abr-local/`.

**Ciclo de vida.** Iniciados Manager, Origin e proxy de catálogo em projetos de laboratório, dois Edges, um servidor TLS de teste, contêineres descartáveis de módulos/backup e uma sessão Chrome. Serviços foram parados por etapas, navegador foi fechado e processos de teste finalizaram. Contêineres parados, volumes, backups sintéticos e logs foram preservados. O inventário encontrou zero contêineres em execução ou pausados de teste.

### O que não se conclui a partir do ensaio

Taxa de codificação, uso de memória, duração e tamanho dos fixtures não estimam capacidade sustentada, carga de usuários, estabilidade de adaptação sob degradação ou QoE. O ensaio verificou publicação e protocolo. O cenário real da VPS depende de autorização e validação próprios. A restauração exercitada usa o baseline local da 04.1, enquanto a versão atualmente implantada foi registrada na Fase 02. [Procedimento coordenado](deployment-vps.md#atualização-conjunta-do-catálogo-e-do-abr)

## F04-DEPLOY - verificação inicial da VPS

| Verificação | Estado | Observação |
|---|---|---|
| Revisões e acesso SSH | PASSOU | A candidata coincide com Git local e remoto. O marcador e o symlink da VPS apontam para a revisão anterior. A host key ED25519 foi conferida. |
| Saúde externa e TLS existentes | PASSOU | Origin HTTPS 200 e Admin anônimo 401. Ambos redirecionam HTTP para HTTPS. Certificados válidos e timer Certbot ativo. |
| Precondições privilegiadas | NÃO EXECUTADO | Falta autorização para consultar o daemon Docker, confirmar nomes de projeto e volumes, medir a coleção, a fila e conferir sintaxe/configuração ativa com privilégio. |
| Backup, restore, ativação e smoke operacional | NÃO EXECUTADO | Janela de manutenção pendente das precondições anteriores. P01-P03 e B01-B06 seguem válidos no laboratório. |

Na pré-inspeção, F04-DEPLOY ficou bloqueado pelo acesso administrativo. Os 42 GiB livres no filesystem são uma medição do host. O cálculo de coexistência depende dos volumes em uso. [Operação da atualização](deployment-vps.md#pré-inspeção-da-ativação-conjunta---f04-deploy)

## F04-DEPLOY - validação operacional

**PASSOU em 27/11/2026.** A produção roda `40f3ba6fd8272bdc6195d01e5fdfc6843d7dde26` em `minicdn-abr`. A pré-inspeção acima foi completada após o operador liberar sudo.

| Verificação | Resultado observado |
|---|---|
| Precondições, backup e restore | Serviços saudáveis, fila vazia, projetos separados e espaço suficiente no recorte medido. Snapshot externo verificado por SHA-256. Migração 0→1 feita nos volumes novos. Seis objetos legados iguais na homologação, no bind definitivo e pelo HTTPS público. |
| Catálogo e Admin | GET de lista e detalhe, esquema público, paginação e CORS de `http://127.0.0.1:8090`. Outra origem recebeu resposta sem CORS. HEAD/POST do catálogo retornaram 405, o caminho administrativo no Origin retornou 404, o Admin anônimo retornou 401 e o login HTTPS retornou 200. |
| Publicação e navegador | Dois vídeos sintéticos de 4,5 s. Fixo com três segmentos em 3,09 s do POST à confirmação. ABR com três segmentos por variante em 5,91 s, na ordem 360p → 480p → 720p. O Chrome 158 com HLS.js 1.7.4 reproduziu fixo e ABR, com troca real de 640 × 360 para 854 × 480. |
| Integridade e Edges | Quatro objetos fixos e treze ABR verificados com MIME, CORS e SHA-256 pelo Origin. Sete objetos ABR passaram de MISS para HIT em cada Edge, conferidos contra o Origin. Os caches definitivos foram reutilizados e os dois Edges voltaram ao estado parado. |
| Limites e consumo | Manager com 1 vCPU, 768 MiB e 96 PIDs. Pico de 285.597.696 bytes (272,4 MiB), 12,13 s de CPU acumulada desde a partida da instância e zero períodos de throttling na amostra. No inventário final, Manager em 36,84 MiB e Origin em 2,74 MiB. |
| Limpeza e recuperação | Os dois sintéticos saíram do catálogo e suas URLs retornaram 404 no Origin. Ficou a mídia legada. Apenas os dois contêineres de `minicdn-abr` permanecem ativos na VPS. Zero one-offs, FFmpeg de teste, portas de homologação, Chrome de teste e contêineres ativos ou pausados no Docker local. |

O resultado mede o funcionamento e o consumo durante um smoke sequencial curto. Capacidade sustentada, QoE experimental, saturação e NetEm ficam nas etapas apropriadas. Os fragmentos de cache dos sintéticos seguem o TTL normal. O ensaio preservou os caches definitivos. [Implantação e retorno compatível](deployment-vps.md#ativação-do-catálogo-e-do-abr-em-27112026)

## Fase 04.3 - portal e QoE

**Data:** 28/11/2026. **Ambiente:** Debian WSL2, Docker Engine 29.9.3, Compose 5.7.1, Origin e Edges Nginx 1.30.8, Python 3.13.11, Chrome 158.0.8127.37 no Windows e HLS.js 1.7.4. O catálogo de ensaio paginou duas publicações sintéticas. O Origin serviu diretamente o HLS gerado pelo código fixo e adaptativo do projeto. Os Edges usaram caches exclusivos. O portal e a mídia foram acessados por loopback.

| Gate | Estado | Evidência observada |
|---|---|---|
| U01 | PASSOU | O navegador percorreu as páginas do catálogo e reproduziu o fixo e o ABR no Origin, Edge 01 e Edge 02, com fonte manual. O portal respondeu 404 para `/api/media`. Em HTTP 503 do catálogo, a lista em memória se manteve sinalizada como desatualizada e voltou a atualizar quando o serviço respondeu. |
| U02 | PASSOU | O comando de início precedeu a primeira requisição e o relógio registrou o primeiro playing. O Chrome apresentou uma mudança entre as duas qualidades sintéticas de ABR. Pausa, seek e encerramento normal passaram sem falso stall. Um segmento retido no ensaio produziu uma interrupção de 1,932 s e taxa observada de 30,82% naquela sessão parcial. HTTP 503 de manifesto e autoplay bloqueado foram exportados como sessões incompletas, com startup e stalls nulos. |
| U03 | PASSOU | O navegador exportou o JSON com IDs, UTC, offsets, erros e cache. Houve MISS e HIT sem BYPASS nas amostras correlacionadas. Foram conferidos `X-Request-ID`, URI e status de 21 respostas do Origin local, 18 do Edge 01 e sete do Edge 02. Dezessete requisições ficaram sem atribuição HTTP confirmada. O cenário com atraso dirigido foi separado dos ensaios de cache. |
| C06 · parcela 04.3 | PASSOU | Seis sessões completas e exportadas, com fixo e ABR em cada uma das três fontes. O portal mostrou o raster efetivo, distinguiu a estimativa do HLS.js e manteve a navegação responsiva no viewport móvel de 390 px. |

Os seis startups observados ficaram entre 227,2 ms e 392,4 ms. São amostras funcionais independentes das campanhas comparativas. A suíte unitária executou seis casos de URLs, paginação e semântica de QoE. Uma primeira tentativa de stall ficou inconclusiva porque a espera não durou até a parada efetiva. Foi substituída pela retenção de um segmento até o esgotamento do buffer. Na rodada das três fontes, um seletor ambíguo no teste interrompeu somente os passos seguintes ao stall. Uma rodada dirigida validou o tratamento do erro, o bloqueio de autoplay injetado, a estimativa ABR e a liberação após o stall.

O smoke remoto usou somente seis pedidos HTTPS GET/HEAD. Conferiu catálogo, manifesto fixo, HEAD de segmento, master ABR e HEAD de uma variante, todos com CORS de 8090. A reprodução e a falha dirigidas ocorreram no laboratório. As demais validações de produção continuam registradas em F04-DEPLOY.

### Reproduzir

Informe caminhos existentes para Node, Playwright e Chrome. Na instalação com Node do Windows, forneça o caminho Linux até node.exe, caminhos Windows para Chrome/Playwright e um diretório `PORTAL_TEST_BROWSER_TMP` acessível por ambos.

~~~bash
export PORTAL_TEST_NODE=/caminho/para/node
export PORTAL_TEST_CHROME=/caminho/para/chrome
export PORTAL_TEST_PLAYWRIGHT=/caminho/para/node_modules/playwright
timeout -k 65s 7m bash tests/run-phase04-3.sh /tmp/minicdn-portal-evidencia
python3 tests/portal-evidence.py /tmp/minicdn-portal-evidencia
node --test tests/portal-unit.mjs
~~~

Quando os pools de endereços estiverem esgotados, use `PORTAL_TEST_NETWORK` para uma rede ABR/portal de laboratório previamente verificada e com zero endpoints. O executor valida rótulo e disponibilidade antes de subir serviços. `PORTAL_TEST_FOCUS=faults` restringe o navegador aos casos dirigidos. `PORTAL_TEST_REUSE` permite ler um fixture sintético já gerado por outra execução, no caminho de laboratório registrado. A estação conservou os logs, artefatos HLS e volumes de teste. Portal, Origin, catálogo, Edges e Chrome foram encerrados. O inventário final mostrou zero contêineres ativos ou pausados, zero endpoints de laboratório e zero perfis temporários de Chrome da etapa.

O relatório correlacionado, JSONs de sessões e inventário são mantidos no repositório acadêmico sob `evidence/phase04/20261128-portal-local/`. [Operação e definições](portal.md)

## Fase 04.4 - gerador HTTP

**Data** 28/11/2026. **Ambiente** Debian 12.9 x86_64 no WSL2, Docker Engine 29.9.3, Compose 5.7.1, Nginx 1.30.8, Python 3.13.11 e aiohttp 3.14.5. A rodada principal usou dois VOD sintéticos, fixo e ABR, em um catálogo de duas páginas com o contrato público. Origin e Edges utilizaram as configurações Nginx do projeto.

| Gate | Estado | Evidência observada |
|---|---|---|
| L01 | PASSOU | A CLI executou 1, 5 e 10 clientes. A API alterou grupos no mesmo motor. Master, variante 480p, EXTINF, ritmado, saturação, rajada, misto e carga dirigida foram exercitados. |
| L02 | PASSOU | O replay conservou o trace e inverteu os destinos. Entradas graduais em 0, 0,3 e 0,6 s. A mesma seed repetiu a chegada aleatória no teste dirigido. A API adicionou grupo, aumentou o principal e, ao reduzir, cancelou `principal-0003` e `principal-0004`. |
| L03 | PASSOU | A bridge interna tinha cinco endpoints e zero portas publicadas. Ambos os upstreams efetivos apontaram para `http://origin`. URI externa, traversal, live e chaves foram recusados. Houve HTTP 503 e timeout com duas tentativas cada, HTTP 302 sem follow e cancelamento em trânsito que o servidor observou. Orçamento de 1 MiB, espera pelo pool e exclusão mútua CLI/API testados. O ensaio final confirmou timeout de 100 ms e zero retries para o Origin em loopback, com o teto global preservado. |
| C01 | PASSOU | Schema compartilhado pela CLI e API, instalação fixada com `pip check` e GETs limitados ao Origin e aos dois Edges isolados. |
| C02 | PASSOU | A demanda completa das três rodadas congeladas recebeu 6, 30 e 66 respostas. Cada objeto transferido teve o SHA-256 conferido contra o arquivo sintético. O campo de cache foi conferido no log do Edge com URI, status e bytes. |
| C03 | PASSOU | Duas tarefas HTTP disputaram uma única conexão no teste dirigido, com espera acima de 100 ms. A rodada consolidada forneceu 186 correspondências por ID, URI, status e bytes, incluindo replay e exploração. A rodada dirigida final acrescentou 11. |

| Execução | Clientes configurados | GETs de demanda | Cache observado |
|---|---:|---|---|
| `load-one` | 1 | 6 no Origin | Indisponível |
| `load-five` | 5 | 30 no Edge 01 | 24 HIT, 6 MISS |
| `load-ten` | 10 | 45 no Edge 01, 21 no Edge 02 | 52 HIT, 14 MISS |
| `load-replay` | 10 | 21 no Edge 01, 45 no Edge 02 | 60 HIT, 6 MISS |

Na rodada de 10 clientes, 14.867.116 bytes úteis em 7,607 s equivaleram a 15,63 Mb/s e 8,68 requisições/s. O p50/p95/p99 do tempo total de tentativas bem-sucedidas foi 3,83/9,00/10,41 ms. A mediana do atraso até a admissão foi 611,66 ms, sob os limites configurados. O hit ratio foi 78,79% por requisições e 76,43% por bytes. A rodada principal observou pico de uma tentativa admitida pendente de cada vez, apesar de dez consumidores concorrentes. Os caches aqueceram durante a rodada, por isso a inversão dos destinos verificou o replay e a distribuição, sem comparação de desempenho entre os Edges.

O gerador estava limitado a 1 CPU e 256 MiB. A RSS de pico entre os cinco runs foi de 53.652 KiB. No cenário de 10 clientes, a CPU acumulada durante o run cresceu 0,284 s e o maior atraso amostrado no loop foi 2,18 ms. O `docker stats` após a carga registrou 41,7 MiB do contêiner ocioso. Essas amostras caracterizam o piloto. Capacidade sustentada e gargalos sob cargas maiores ficam por medir.

### Reproduzir

~~~bash
timeout -k 65s 9m bash tests/run-phase04-4.sh "/tmp/carga-044-$(date +%s)"
LOAD_FOCUS=final timeout -k 65s 6m bash tests/run-phase04-4.sh "/tmp/trava-044-$(date +%s)"
node --test tests/portal-unit.mjs
~~~

A primeira tentativa da última rodada dirigida encontrou a API local ainda indisponível. O executor passou a sondar a prontidão com prazo antes do teste. A repetição passou com a mesma imagem e verificou os limites por destino.

A regressão do portal passou seis testes sem navegador. Em um contêiner sem rede, 19 testes Python de recuperação e ABR passaram. Três que dependem de fixtures FFmpeg e tmpfs específicos ficaram **NÃO EXECUTADOS** nesta rodada, com evidências anteriores preservadas. O Compose de laboratório, Edges e portal passou por validação de configuração. As evidências brutas, inventários e logs sanitizados estão no repositório acadêmico em `evidence/phase04/20261128-loadgen-local/`.

Cada rodada usou cinco contêineres de laboratório e encerrou todos ao final. O inventário registrou zero contêineres ativos ou pausados. Foram preservados os volumes de cache e resultados e a rede interna dedicada, sem endpoints. O objeto HTTP local permitiu observar a atividade do pool e o cancelamento, com TLS indisponível. O teste mede entrega HTTP. QoE real, ABR simulado, capacidade sustentada, offload exato e a campanha A/B/C/D permanecem fora do escopo.

[Operação, dados e denominadores](loadgen.md)

## Fase 04.5 - CDN Controller

**Data** 28/11/2026. **Ambiente** Debian 12.9 x86_64 no WSL2, Docker Engine 29.9.3, Compose 5.7.1, Nginx 1.30.8, Python 3.13.11 e Chrome 158.0.8127.37 no Windows com HLS.js 1.7.4. O ensaio usou VOD sintético fixo e ABR em dois Edges locais. As medidas do navegador, gerador e Controller têm caminhos registrados separadamente.

| Gate | Estado | Evidência |
|---|---|---|
| D01 | PASSOU | `nginx -V` confirmou `--with-http_stub_status_module` em ambos os Edges. O gerador recebeu 403 no listener privado. O Controller leu contadores, estados de cache, bytes, saúde e sondas das classes. Testes unitários exercitaram idade, reinício de contador, rotação, deduplicação e amostra ausente. |
| D02 | PASSOU | HTTP local exercitou Manual, Random, Round Robin, Menor latência, Menor carga e Adaptativa. Oito POST concorrentes de Menor carga reservaram 4/4. Seis testes unitários cobriram desempate, custos, indisponibilidade e deduplicação. Host, Origin, cabeçalho de controle, destino absoluto e versão desconhecida foram recusados. |
| D03 | PASSOU | Quatro consumidores dirigidos abriram carga real no Edge 01. Em três decisões subsequentes, a carga anterior era 4 contra 0, 1 e 2. Menor carga enviou os três automáticos ao Edge 02 com os dois candidatos elegíveis. As 45 respostas da demanda foram correlacionadas pelo ID e verificadas por SHA-256. O Chrome reproduziu fixo e ABR no Edge 02, identificado nos cabeçalhos observados, e exibiu o painel de infraestrutura. |
| D04 | PASSOU | O Edge 01 foi excluído após três falhas e reintegrado após dois sucessos. Reatribuição sem falha e reatribuição de sessão manual foram recusadas. TTL sem heartbeat encerrou a reserva. Origin parado manteve processo dos Edges ativo e derrubou o diagnóstico. O Controller recusou nova rota. Em ensaio dirigido, a mesma sessão do gerador recebeu GET 200 no Edge 01, sofreu timeout e recuperou o mesmo segmento no Edge 02 com um único failover. |
| D05 | NÃO EXECUTADO | Migração proativa por melhora de custo pendente de revisão. O Chrome validou atribuição automática inicial. A continuidade do failover real no player, o erro de retomada e a interrupção total ficam para medição dirigida. |

O piloto de sete clientes entregou 24 respostas no Edge 01 e 21 no Edge 02, somando 9.611.596 bytes, 32 HIT e 13 MISS. Uma amostra de `docker stats` durante o ensaio mostrou 81,99 MiB e 15,75% de CPU no portal com Controller, 69,69 MiB e 2,70% no gerador e menos de 8,5 MiB em cada Edge. Os percentuais são os emitidos pelo Docker naquele instante. O ensaio dirigido registrou 18 respostas bem-sucedidas e uma falha de transporte para 18 objetos planejados. O segmento que sofreu timeout foi reiterado e retornou 200 no Edge alternativo aproximadamente 7,24 s depois da admissão da primeira tentativa. Esse tempo do gerador inclui timeout e espera por confirmação da falha.

A publicação direta via rede interna e uma tentativa de anexar a bridge padrão foram descartadas após incompatibilidade com o Docker Desktop. O ingresso com bridge dedicada publicou apenas loopback. Um primeiro piloto revelou erros no controle de lotes de telemetria e ausência de contexto de trace nas sondas do gerador. O teste de múltiplos lotes e a rodada seguinte confirmaram a correção. O ensaio do Chrome passou depois que o executor passou a abrir a URL diretamente no navegador e controlar o CDP por pipe.

### Reprodução

~~~bash
export CONTROLLER_NODE=/caminho/para/node
export CONTROLLER_CHROME=/caminho/para/chrome
timeout -k 95s 9m bash tests/run-phase04-5.sh "/tmp/controller-045-$(date +%s)"
~~~

Com Node do Windows, use caminho Linux para `node.exe`, caminho Windows para Chrome e `CONTROLLER_BROWSER_TMP` em um diretório acessível de ambos. Para teste dirigido, use `CONTROLLER_FOCUS=protocol`, `browser` ou `targeted`. A última opção reúne Chrome e failover do gerador. Consulte as baselines, os dados e os inventários em `evidence/phase04/20261128-controller-local/` no repositório acadêmico.

A suíte do portal manteve seis testes aprovados. As configurações do portal, Edges e laboratório passaram. Uma verificação dirigida do gerador exercitou o mesmo contêiner com o Controller desabilitado. O inventário final registrou parada de sondas, processos, Chrome e serviços de teste. Caches, logs, resultados e bridges dedicadas foram preservados.

O estudo confere função, consistência dos registros e influência observável da carga. Quantificar efeito sobre QoE, comparar políticas em repetições controladas e medir capacidade sustentada ainda exige campanha experimental. [Manual do Controller](controller.md)

## Fase 04.6 - Laboratório experimental

**Data** 28/11/2026. **Ambiente** Debian WSL2 x86_64, Docker Engine 29.9.3, Compose 5.7.1, Nginx 1.30.8, Python 3.13.11 e Chrome 158.0.8127.37 no Windows. Os pilotos usaram dois VOD sintéticos fixo e ABR, publicados no Origin local. O Runner usou a rede interna já reservada e o ingresso de loopback da 04.5.

| Gate | Estado | Observação |
|---|---|---|
| X01 | PASSOU | No Chrome, as cinco áreas mostraram dados reais. O navegador importou e exportou cenário, consultou resultados e reproduziu HLS real durante uma exploração autorizada. A API confirmou inclusão, aumento, redução e encerramento de grupos, com recusa de cota excedida. Histórico, estado e trace também foram lidos pela CLI. |
| X02 | PASSOU | A/B/C/D executaram a mesma demanda, com zonas exclusivas e restauração da seleção padrão. O aquecimento D verificou os pares Edge/objeto antes da demanda. Cancelamentos em preparação, aquecimento e execução chegaram a estado terminal. Parada do Origin gerou falha explícita. Após interrupção do Runner com carga ativa, a recuperação preservou o resultado parcial e confirmou zero requisições ativas. |
| X03 | PASSOU | O laboratório aceitou somente seu projeto e upstream local. Rejeitou Host ou Origin fora da política, cabeçalho ausente ou inválido, execução concorrente, shell, destino arbitrário, cota excedida, ambiente remoto e tentativa de autorizá-lo via JSON. |

| Condição | GETs concluídos | Cache observado na demanda | GETs no Origin durante demanda |
|---|---:|---|---:|
| A · direto | 13 | Indisponível | 13 |
| B · sem cache | 13 | 13 DISABLED | 13 |
| C · frio | 13 | 13 MISS | 13 |
| D · quente | 13 | 13 HIT | 0 |

Cada condição transferiu 2.840.859 bytes ao gerador. Em D, o preparo emitiu 13 GETs com MISS e 13 HEAD com HIT. O Origin registrou os 13 GETs de aquecimento, fora da demanda. O offload atribuído da demanda D foi 100% contra A naquele piloto. O custo do aquecimento foi registrado separadamente. Uma rodada por condição verifica o método e não sustenta conclusão de desempenho.

A amostragem de recursos dos quatro pilotos reuniu 41 medições por serviço. Os maiores valores observados foram 72,38 MiB no portal com Controller, 52,52 MiB no gerador, 18,34 MiB no Edge 02 e 6,10 MiB no Origin. A maior amostra de CPU foi 85,60% da cota no Edge 02. São picos amostrados, com intervalo-alvo 2 s. A coleta pode alongar o intervalo e o diário do gerador preserva a latência do event loop.

No Chrome, a sessão abriu a mídia fixa com raster 640 × 360. O navegador avançou a posição e a interface mostrou as séries e os totais. As cinco respostas observadas por CDP tinham MISS e nenhuma tinha BYPASS. Quatro transferências foram confirmadas como rede pelo Resource Timing do portal e uma ficou sem confirmação, com bytes apresentados em categoria separada. O botão de cancelamento aguardou estado terminal com cache restaurado.

### Comandos

~~~bash
timeout -k 80s 12m bash tests/run-phase04-6.sh "/tmp/validação-046-$(date +%s)"
export EXPERIMENT_TEST_WORKSPACE=/tmp/minicdn-experiment.XXXXXX/lab
EXPERIMENT_STAGE=actions timeout -k 95s 7m bash tests/run-phase04-6.sh /tmp/acoes-046
EXPERIMENT_STAGE=recovery timeout -k 95s 8m bash tests/run-phase04-6.sh /tmp/recuperacao-046
~~~

O executor registra o workspace no inventário. Para o estágio `browser`, informe `EXPERIMENT_NODE` e `EXPERIMENT_CHROME`. Ao usar o Node do Windows, informe também `EXPERIMENT_BROWSER_TMP` em diretório compartilhado, com caminho Linux para o Node e Windows para o Chrome. A rodada usa um perfil dedicado e encerra o Chrome ao concluir. O servidor original e o perfil de uso normal ficam fora dos ensaios.

[Operação e formatos](experiment-lab.md)

### D05 · failover dirigido com reprodução real

**FALHOU no ensaio dirigido.** O Chrome começou a reprodução pelo Edge 01. A última posição observada antes de parar o contêiner foi 0,999 s. O executor reteve um GET de segmento pelo CDP e o liberou após a parada. A condição de retomada pelo Edge 02 não foi observada dentro de 52 s após essa liberação. A repetição de diagnóstico expirou antes da prontidão do player. A rota posterior, o tempo até retomada e as interrupções atribuíveis à troca ficaram indisponíveis. O prazo de observação não é duração de rebuffering.

**Migração proativa - NÃO EXECUTADO.** D05 permanece experimental. A evidência da reatribuição limitada no gerador e os gates D01-D04 continuam registrados na 04.5.

~~~bash
timeout -k 95s 9m bash tests/run-experiment-failover.sh "$LAB" /tmp/failover-browser-046
~~~

A checagem usa um workspace sintético previamente preparado pelos testes, precisa das variáveis do navegador descritas acima e para o Edge 01 daquele projeto. O processo encerra o laboratório depois de coletar o resultado.

A regressão dirigida da 04.4 passou no mesmo candidato com o Controller desabilitado. Confirmou seis GETs, exclusão mútua de execução, cancelamento em voo, timeout por destino, orçamento de bytes e espera por conexão. A regressão de JavaScript do portal passou sete testes, incluindo a separação de HITs de rede e cabeçalhos vindos do cache do navegador.

## Fase 04.6.1 - Revisão dirigida de desempenho e estabilidade

Debian WSL2, Docker Engine 29.9.3, Compose 5.7.1, Nginx 1.30.8 e Chrome com HLS.js 1.7.4. As cargas e alterações de infraestrutura deste ensaio ficaram nas redes do laboratório local. Evidências no repositório acadêmico, em `evidence/phase04/20261128-0461-local/`.

| Caso | Resultado local em 28/11/2026 |
|---|---|
| A/B/C/D HTTPS comparados ao template anterior | **PASSOU**. Dez segmentos por condição com SHA-256 válido. MISS passou de dez conexões upstream para uma. HIT teve zero solicitação upstream. |
| Guardas de cache e HTTP | **PASSOU**. CORS, Range 206 com BYPASS, query rejeitada, revalidação 304, uma ida ao Origin para quatro requests concorrentes e separação do cache do navegador. |
| Resolução dinâmica | **PASSOU**. O Origin mudou de endereço e o Edge o reencontrou após a janela DNS, com SHA-256 idêntico. |
| Cache do Chrome | **PASSOU**. Quatro sessões e 28 objetos via CDP. Edge MISS → HIT preservado e sem BYPASS. Amostras inconclusivas excluídas. |
| Failover dirigido no Chrome | **PASSOU** no caso fixo com falha de rede dirigida e parada real do Edge 01. O Chrome retomou no Edge 02, com interrupção medida. O **D05 permanece experimental** fora desse recorte. |
| Prontidão do Runner | **PASSOU**. Auditoria offline de quatro pilotos e duas rodadas B novas com distribuição igual a C/D e logs reconciliados. Quatro repetições, destino Origin em B e grupo automático científico rejeitados. |
| Regressão de Streaming | **PASSOU**. Sete testes dirigidos de segurança de escopo, catálogo e instrumentação. |
| WAN, saturação, migração proativa e campanha da 04.7 | **NÃO EXECUTADO**. Exigem novos recortes autorizados. |

X01-X03 e D01-D04 preservam a validação já registrada. O caso de D05 da 04.6 continua arquivado com seu resultado original. [Método, comandos, números e limitações](performance-stability.md)

## Fase 04.7 - Campanha experimental local

As medições ocorreram em 28/11/2026, em Debian WSL2, com Docker Engine 29.9.3, Compose 5.7.1, Nginx 1.30.8, aiohttp 3.14.5 e Chrome 158.0.8127.37. O protocolo, os checksums, as tentativas originais e as figuras foram preservados no repositório acadêmico. [Relatório](benchmark-report.md)

| Gate | Resultado | Evidência |
|---|---|---|
| M01 e C04 local | **PASSOU** | 60 runs válidos, cinco por condição e quantidade de clientes. Mesmo trace e corpus por bloco. Um timeout antes da demanda foi repetido uma vez em zona nova. |
| M02 e C05 | **PASSOU** | Análise a partir dos JSON/JSONL exportados, reconciliação do Origin e dos Edges, CSV, gráficos SVG/PDF/PNG e hash de integridade. Aquecimento e demanda com denominadores separados. |
| M03 e C06 local | **PASSOU no escopo local** | Cinco políticas com três runs cada e trace equivalente. Um timeout de entrega dirigido retido. Os quatro caminhos do Chrome e o ABR passaram funcionalmente. Houve 12 de 13 sessões exportadas válidas, com duas das três planejadas em D. |
| C07 | **PASSOU** | Resultados pareados, p95/p99 descritivos, consumo de recursos, distribuição por política, gráficos de QoE e ameaças à validade. |
| M04 e C08 | **PASSOU no escopo aplicável** | Regressões dirigidas, manual, análise, inventários, protocolos local e remoto futuro. |
| C04 remoto e emulação | **NÃO EXECUTADO nesta subetapa** | Campanha restrita ao laboratório. O ensaio remoto exige autorização própria. A Fase 05 segue em planejamento. |

A regressão 01/01.1 obteve 14 aprovações no host e a 15.ª em Python 3.13 no contêiner isolado, usando o FastAPI instalado na imagem. O host não tinha a dependência e a primeira tentativa no contêiner usou o diretório de trabalho do portal, que sombrou o módulo do Manager. A execução com diretório de trabalho isolado passou. Em F02, a regressão aplicável foi a renderização da configuração Compose de exemplo. A comparação TLS de F03 passou em laboratório, incluindo identidade de objetos, revalidação, Range, CORS e cache lock. Quatro casos direcionados de publicação e recuperação ABR e sete testes unitários do portal passaram. Backup externo, SSH, DNS público e Certbot conservam suas evidências anteriores de implantação. A 04.7 não reexecutou esses casos operacionais.

[Artefatos e inventários](https://github.com/MHorsford/minicdn-full/tree/main/evidence/phase04/20261128-047-local)


## 04.7-WAN e seletor de Streaming - 29/11/2026

| Verificação | Estado | Evidência |
|---|---|---|
| Padrão Experimental, seleção, indicação, exportação e troca de modo | PASSOU | Dez sessões Chrome locais com perfil persistente, Origin direto e os dois Edges. |
| Nova transferência no Origin e nos Edges após sessão Normal | PASSOU | CDP, IDs diferentes e classificação de rede no JSON da sessão. |
| Política Edge Experimental sem alterar cache interno | PASSOU | MISS seguido de HIT em ambos, zero BYPASS experimental, `no-store` e `Vary` downstream. Fonte sem capacidade recusada. |
| TLS, Range, condicionais e revalidação | PASSOU | Regressão local HTTPS com REVALIDATED e 304 upstream, Range 206/BYPASS, no-cache comum em BYPASS e marcador incompleto com 400. |
| A/B/C/D WAN com igualdade de corpos | PASSOU | Dois blocos, quatro segmentos, SHA-256 e tamanhos pareados. Uma falha inicial de cliente registrada antes da retomada. |
| Reutilização TCP/TLS WAN | PASSOU | Confirmação dirigida com captura bidirecional, SYN e IDs de socket. Um fluxo para dois MISS no Edge atual. |
| REVALIDATED na WAN | NÃO EXECUTADO | TTL de 3.600 s, acima da janela autorizada. |
| Offload exato no Origin WAN | NÃO EXECUTADO | Logs do Origin indisponíveis e ID de correlação ausente nas respostas. |
| Reprodução Chrome WAN e comparação QoE controlada | NÃO EXECUTADO | Exige autorização e orçamento de mídia próprios. |

[Detalhes, comandos, orçamento e registros exploratórios](wan-validation.md).


## Fase 05.1 - Emulação local em 29/11/2026

| Gate | Estado | Evidência |
|---|---|---|
| N01 | PASSOU | Contêiner sem rede instalou NetEm e TBF. Ping com duas passagens por 25 ms mostrou RTT médio de 50,16 ms. Veth foi criada e removida. |
| N02 | PASSOU | Apply, status, verify, reset, repetição, concorrência, falha parcial, SIGINT, SIGTERM, SIGKILL com recuperação manual, reinício do auxiliar e preservação de fila preexistente. |
| N03 | PASSOU | Dois alvos de +50 ms de RTT, 4,805 Mb/s úteis para 5 Mb/s configurados, jitter de 10,266 ms para 10 ms configurados e perda observada de 27/2.500 para 1%. |
| N04 | PASSOU | Controle em seis caminhos com apenas o alvo modificado. Acesso administrativo 200. SHA-256, MISS/HIT, configuração efetiva dos Edges, diagnósticos do Controller, cancelamento do gerador e upstream local. Chrome confirmou modo Experimental, CORS, quatro MISS e as sondas reais no Controller. |
| N05-N06 | NÃO EXECUTADO | Campanha e validação final reservadas às subetapas seguintes. |

[Dossiê de comandos, tolerâncias, limitações e evidências](network-emulation.md).


## Fase 05.2 - Integração local em 29/11/2026

I01-I08 passaram nos pilotos dirigidos. O contrato v2 unifica CLI e portal. A aplicação inicial foi confirmada antes de liberar a demanda. O Chrome percorreu as etapas de 1 e 2 Mb/s e baseline final. A calibração reversa usou três caminhos. O Controller reagiu às sondas observadas e o Runner restaurou estado após falhas e sinais. O cancelamento pela interface foi verificado com perfil ativo. Os dados locais 04.7 e 04.7-WAN preservam seus próprios protocolos. N05-N06 seguem reservados à campanha definitiva.

[Resultados por gate, instrumentos, registros parciais e reprodução](network-integration.md#resultados-e-gates)

O inventário 05.2 encerrou com zero contêineres ativos e zero processos de teste no Debian e Windows. Os logs e volumes isolados continuam disponíveis. A sessão real em Chrome confirmou transferência de rede no portal para 11 dos 39 objetos observados pelo CDP. Consulte a distinção de instrumentos e as lacunas na série de goodput no [manual da integração](network-integration.md).


## Fase 05.3 - Campanha científica local

| Gate | Estado | Recorte |
|---|---|---|
| N05 | PASSOU | 34 rodadas válidas na matriz de recuperação, incluindo dois pares de QoE em Chrome, E01 em blocos pareados e seis rodadas E06. Duas inválidas preservadas. |
| N06 | PASSOU | Contrato e correlação (3), portal (7), Controller (6), sintaxe e inventário. |

A leitura dos arquivos de Runner comprova a restauração das rodadas persistentes. Os 345 objetos da passagem volátil foram conciliados separadamente e ficam fora da análise principal. A meta de 2 s nas transições não foi atingida. O contraste temporal permanece piloto. [Método, resultados e comandos de reprodução](network-campaign.md)

## Fase 05.4 - Operação integrada com a VPS

Ensaio de leitura em 30/11/2026, Debian WSL2, Docker Engine 29.9.3 e Compose v5.7.1. Um único consumidor no teste, sem Chrome contra a VPS. O mesmo manifesto e o mesmo segmento obtiveram HTTP 200 e o mesmo SHA-256 via gateway direto e via os dois Edges. A segunda leitura no Edge 01 observou HIT. O catálogo retornou duas publicações e uma sessão do Controller recebeu Edge 01 pela política Adaptativa. Os 41 GET/HEAD WAN obtiveram 200. O gateway registrou 13.736.495 bytes de corpo e 16.423.471 bytes contabilizados, 15,66 MiB. Decorreram aproximadamente 233 s da abertura à última leitura do orçamento. Nenhum comando administrativo foi executado na VPS.

| Condição | Rota | Demanda concluída | Estado observado |
|---|---|---:|---|
| A | Gateway direto | 3/3 | Sem cache Edge |
| B | Edge 01 | 3/3 | 3 DISABLED |
| C | Edge 01 | 3/3 | 3 MISS |
| D | Edge 01 | 3/3 | 3 HIT |

Cada rodada transferiu 1.454.867 bytes na demanda, com o mesmo conjunto de objetos. A condição C recebeu mais 25 ms nominais no sentido de entrega gateway → Edge 01. O kernel confirmou a fila antes da demanda. Em 20 s, a fila registrou 1.533.135 bytes e 1.095 pacotes, sem drops, e foi retirada ao fim da janela. C demonstra aplicação e restauração desse enlace. Como C tem tratamento de rede diferente, a tabela é evidência funcional e não estima o efeito isolado do cache. As quatro rodadas registraram restauração de rede/cache e exportaram JSON por HTTP 200. A latência medida incorpora o limitador WAN.

| Gate | Situação | Evidência e alcance |
|---|---|---|
| U01 | APROVADO | `./start.sh` abriu 8090 e API local confirmou seis serviços, sem aplicação Origin ou catálogo locais. |
| U02 | APROVADO no recorte HTTP | O portal serviu as cinco áreas e as APIs de catálogo, seleção, execução e histórico. A validação visual com reprodução WAN está no U04. |
| U03 | APROVADO | Catálogo remoto retornou duas publicações autorizadas. A mídia fixa usada foi escolhida no resultado real. |
| U04 | PENDENTE | Manifesto e segmento iguais nas três rotas. Reprodução em Chrome de mídia WAN e ABR precisam de janela autorizada. |
| U05 | APROVADO no recorte de seleção | API criou e liberou sessão Adaptativa, com decisão Edge 01 e HTTPS do Origin observado. |
| U06 | APROVADO | Gerador entregou 12 objetos, com um consumidor por rodada e zero falhas. Maior concorrência fica fora deste recorte. |
| U07 | APROVADO no recorte de API | As mesmas rotas do portal aceitaram e executaram os quatro planos e conservaram os recibos. |
| U08 | PENDENTE | Uma das direções gateway → Edge teve fila, contadores e reset comprovados. Faltam verificações WAN dos outros pares e do tráfego do navegador. |
| U09 | APROVADO | Quatro rodadas no histórico com exportação HTTP 200, corpus, trace, configuração e contadores persistidos. |
| U10 | PENDENTE | Oito testes JS passaram. O replay dirigido reclassificou 49 esperas de 49 ao fornecer posição estacionária, usando tempos e buffer do arquivo histórico. Falta demonstrar a correção de stalls em uma nova reprodução real. |
| U11 | APROVADO no encerramento | `./stop.sh` retornou sucesso e deixou os contêineres e auxiliares do perfil de teste parados. Nenhuma operação administrativa remota. |
| U12 | APROVADO | Toda a janela WAN ocorreu sem Origin local, com alias interno para o gateway. |

A API do laboratório devolveu 429 no catálogo antes da abertura da janela, sem tentativa WAN. Na inicialização foi corrigida uma falha de importação de `os` no Controller. O log inicial também registrou desconexões de leitura de snapshots locais. Após a janela, o Controller foi desacoplado da espera de admissão e o prazo da tentativa passou a abranger a resolução DNS e o estabelecimento TCP/TLS. Essas mudanças têm regressão local. A janela WAN ficou restrita à implementação observada naquela execução. Duas tentativas de regressão de reprodução em fixture local pararam na conexão CDP, antes da reprodução. Os contêineres e os navegadores de teste foram encerrados. Arquivos brutos sanitizados e inventário ficam no repositório acadêmico.

[Procedimento e interpretação](wan-integration.md)

## Correção da regressão da Fase 05.4

Os dois JSONs do operador descrevem sessões sem ensaio ativo. Foram correlacionados com os logs do Nginx e do gateway disponíveis no Debian. Os exports originais ficam com o operador.

| Sintoma na revisão `203a673` | Evidência e correção |
|---|---|
| Catálogo HTTP 429 fora da janela | A admissão do gateway impedia a leitura. O perfil cotidiano volta a consultar o catálogo por HTTPS direto. |
| Edge 02 com startup de 6,66 s, 1,99 s ativos e 13,21 s de interrupção | O Edge registrou 6,352 s até os cabeçalhos da playlist de 4.833 bytes e 0 ms indicados de conexão ao gateway. O segmento repetido foi observado em 2.960,8 ms em MISS e 9 ms em HIT. A serialização e o intervalo do gateway explicam espera no caminho, sem separar todos os componentes da latência. O tráfego normal volta ao Nginx HTTPS com pool persistente. |
| Manifesto 502 no Edge 01 | O manifesto coincidiu por caminho e hora no log do Edge, que recebeu 502 do gateway. A linha correlacionada do gateway não registrou status HTTP da VPS. O log disponível não distingue DNS, TLS, socket reutilizado e outras causas antes da resposta. |
| Cinco recusas HTTP 409 em reatribuição | O player registrou as recusas, mas o log de controle disponível não confirmou a razão específica da instância. O Controller agora pode usar 502/503/504 recente do mesmo Edge, publicação e ID de requisição como evidência de falha. A seleção mantém as políticas anteriores. |
| Três cancelamentos HLS e goodput instável | O export distingue cancelamento de erro HTTP. O goodput do corpo exige mais de uma leitura e pelo menos 2 ms de intervalo. A medição total, o detector de interrupções e a estimativa do HLS.js permanecem independentes. |

Na fixture HTTPS isolada, o Edge validou o certificado de teste e reutilizou a mesma conexão upstream em dois MISS. Os dois objetos e o HIT repetido tinham o mesmo SHA-256. Os tempos locais observados foram 16,91 ms, 6,74 ms e 2,43 ms. O modo Experimental manteve HIT com `no-store` downstream. Uma marca de sessão do ensaio enviada ao Edge normal recebeu 409 antes do upstream, e o catálogo interno recusou um cliente fora da ACL. Esses tempos de loopback têm metodologia distinta dos números enviados pelo operador.

O perfil real do Compose também foi iniciado localmente com uma autoridade HTTPS loopback, sem aplicação Origin. O controle normal iniciou sem janela útil. O ensaio offline confirmou a saída isolada no modo contabilizado e a restauração do caminho normal após uma falha de catálogo induzida. O estado falho, os recibos e os eventos foram preservados. As suítes do Controller, admissão WAN e contratos de campanha foram direcionadas.

O Chrome respondeu ao CDP por WebSocket em uma página vazia. A tentativa de reproduzir a fixture local expirou em `Page.navigate`, antes do player. Nenhuma sessão de Chrome contra a VPS foi executada.

A comparação de desempenho com `93434c3` em Chrome e na VPS requer autorização adicional para incluir a cadência real do HLS. A solicitação é uma janela de até 15 min, 96 GET/HEAD e 180 MiB, uma sessão Chrome por vez com até quatro requisições de mídia em andamento, sem carga virtual na VPS e sem mudanças remotas. Até essa validação, os critérios de reprodução WAN contínua nas três rotas, comparação quantitativa, ABR WAN, seleção automática no navegador com o Origin real e a rodada integrada sob emulação na nova topologia continuam pendentes.

[Arquitetura e procedimento de operação](wan-integration.md)

### Regressão de reinício no Docker Desktop

O workspace do operador registrou falha no bind mount de `probe.conf` durante a reinicialização. O Runner anterior substituía atomicamente o arquivo que o Docker Desktop montava nos Edges, reabrindo a origem com outra identidade no WSL. O entrypoint do Nginx agora monta um diretório estável e gera o arquivo dentro do contêiner. Com Docker Engine 29.9.3 e Compose 5.7.1, dois ciclos de `./start.sh` e `./stop.sh` em um projeto persistente isolado preservaram os IDs dos Edges e devolveram 200 no portal e nos dois Edges. `nginx -T` aprovou os perfis HTTPS e experimental. O teste usou autoridade loopback e verificou a partida, sem demanda de mídia WAN.

### Roteiros guiados da 05.4

No Chrome em laboratório Debian WSL2 isolado, a interface exibiu oito cartões e ajuda contextual. O piloto **Cache inicialmente frio** passou por configuração, revisão, envio, acompanhamento e gráfico de resultados. O gerador observou 3 respostas e 3 MISS. A primeira tentativa foi preservada após a rejeição do nome do cenário com maiúscula. O nome gerado passou a usar minúsculas e a revisão passou a validar o contrato antes do envio.

O piloto **Balanceamento · Round Robin** revisou 4 clientes e 12 tentativas. As 12 respostas da demanda foram HITs. Dos três clientes automáticos, dois receberam Edge 01 e um recebeu Edge 02. O cliente dirigido permaneceu no Edge 01. A aba Resultados mostrou o gráfico de clientes automáticos distintos por rota. As duas rodadas confirmaram restauração. Portas e contêineres de teste foram encerrados e a infraestrutura remota ficou fora do ensaio.

Os testes de contrato aceitaram concorrência D/R sob os tetos novos e recusaram concorrência fria, excesso, retries e saturação. Os testes de configuração cobriram a matriz A/B/C/D, distinção entre roteiro de browser e carga virtual e tratamentos separados de jitter e perda. Os demais roteiros não foram executados de ponta a ponta nesta rodada de regressão. O cartão de disponibilidade observa o Controller. Injeção guiada de falha permanece pendente. A validação quantitativa com a VPS continua separada.

[Operação e leitura dos resultados](experiment-lab.md#roteiros-guiados-no-portal-integrado)

### Finalização dos roteiros da 05.4

O operador confirmou streaming normal com HIT, MISS e mudanças de qualidade em sessões próprias. A admissão experimental continua fora desse caminho. O ensaio HTTP de 41 tentativas e o piloto de interface com Origin local permanecem registros distintos.

| Experimento | Fluxo na interface | Evidência com a VPS | Métricas disponíveis | Limitação |
|---|---|---|---|---|
| Cache A/B/C/D | Uma condição por rodada, com trace exportável | Ensaio HTTP anterior observou A, DISABLED, MISS e HIT. Cache frio passou na interface com fixture local | TTFB, tempo total, vazão, estados do cache e observações do gateway | Nova passagem A/B/C/D completa pela interface aguarda janela. O gateway acrescenta espera em A/B/C |
| Latência | Baseline ou atraso Cliente-Edge/Edge-Origin, cache frio ou aquecido | Ensaio HTTP anterior aplicou atraso local até o gateway. Nova interface WAN pendente | RTT adicional nominal, condição confirmada no kernel, TTFB e HTTP | O NetEm atua no trecho local. A parcela WAN natural varia |
| Banda e congestionamento | Limite de saída opcional e grupos de até oito em cache aquecido | Pendente pela interface com a VPS | Vazão agregada, média do corpo de segmentos por consumidor e tempo HTTP | Mudança no número de clientes altera a demanda planejada. O limite pertence ao enlace |
| Jitter e perda | Compare com o mesmo atraso base e altere um fator por rodada | Pendente pela interface com a VPS | Atraso/jitter configurados, drops, retransmissões locais e tempos HTTP | A distribuição normal não delimita o atraso a uma faixa de mais ou menos o jitter. Drops não medem quadros de vídeo |
| ABR | Escolha qualidade fixa ou automática na mesma publicação. Inicie o player após confirmação do cache | Chrome local reproduziu a fixture com limite de 5 Mb/s. Medição WAN pendente. Streaming cotidiano confirmado pelo operador | Startup, bitrate e representação apresentados, buffer, interrupções e estimativa de banda quando observados | O recorte pode terminar sem troca de representação. Comparações requerem rodadas completas e condições equivalentes |
| Balanceamento | Selecione política e atraso de acesso opcional | Controller selecionado no ensaio HTTP anterior. Round Robin com 12 HITs e quatro clientes passou pela interface local | Clientes distintos por Edge, decisões e medidas do Controller | Concorrência medida em cache local é diferente de concorrência na VPS |
| Disponibilidade | Visualização de saúde e decisões | Evidência de roteamento no ensaio HTTP anterior | Saúde Nginx, diagnóstico de entrega e decisões | Injeção guiada de falha não executada. O failover dirigido histórico pertence ao laboratório local |

No ensaio dirigido em Chrome com fixture sintética, o roteiro ABR aplicou 5 Mb/s no sentido Edge 01 → navegador. O player apresentou 720p e completou o recorte de 8 s, com 8,12 s de reprodução ativa, startup de 2.249,4 ms e nenhuma interrupção ou troca de qualidade observada. Foram verificados 34 HITs após o aquecimento. A interface mostrou o gráfico de buffer e a execução marcou cache e rede como restaurados. Um ensaio em baseline registrou 16,07 s de reprodução. Ele ficou como falho após o encerramento do teste interromper a restauração do cache. Outra tentativa saiu de Streaming antes do fim do recorte e ficou sem telemetria terminal, com cache e rede restaurados. As três observações ficam preservadas separadamente. São pilotos de integração. A comparação entre qualidade fixa e automática e a atribuição de diferenças ao tratamento exigem rodadas pareadas.

As 27 verificações dirigidas cobriram admissão WAN, interpretação e aquecimento de variantes HLS, contratos e comparabilidade, Controller e métricas do portal. Também passaram a compilação dos módulos alterados e a sintaxe dos scripts de operação.

A demonstração final depende da validação guiada com o Origin da VPS. Uma janela única de até 120 GET/HEAD, 240 MiB e 25 min foi proposta para a preparação dos roteiros, com conexão WAN única, intervalo mínimo de 2 s e zero retries. Após aquecimento, a reprodução ABR deve acontecer com saída WAN bloqueada. [Procedimento e roteiro para 20 minutos](experiment-lab.md#roteiros-guiados-no-portal-integrado)


### Laboratório visual da 05.4

O workspace WAN anterior do operador registrou 39 objetos preparados e 12,15 MiB quando o aquecimento ABR foi interrompido. Entre a entrada em aquecimento e o encerramento decorreram 121,28 s, compatíveis com o teto de 120 s. Os números vêm dos artefatos locais daquela execução. A revisão do plano agora estima o custo a partir do catálogo, e o Runner usa a contagem exata das playlists antes da transferência dos segmentos. A comparação quantitativa permanece fora deste ensaio de interface.

No Chrome do laboratório isolado, a condição C começou com um consumidor. O painel mostrou MISS, TTFB, tempo total e topologia durante a execução. O executor registrou a inclusão de um segundo consumidor pelo botão **+**. A rodada terminou com 8 MISS e 8 HIT e restaurou cache e rede.

No roteiro ABR, a revisão estimou 58 GETs de mídia e 22,42 MiB de segmentos. O Runner confirmou 58 objetos e 58 HITs de verificação, com 22,63 MiB preparados. O Chrome reproduziu o recorte de 24 s no próprio Laboratório. Durante a reprodução, a interface mostrou a confirmação do limite de 4 Mb/s pelo kernel quando o vídeo estava em 13,65 s. O recorte permaneceu em 720p, sem interrupções ou trocas de qualidade observadas. O gráfico de buffer apareceu em Resultados. Cache e rede foram restaurados.

Passaram 23 testes dirigidos de contratos, preparação HLS, agenda NetEm, cálculo de cotas e instrumentação do player. Os ensaios de interface acima usaram o Origin sintético isolado. Latência, jitter, perda e roteamento não foram repetidos nesta rodada visual. A janela WAN mais recente já estava encerrada. A validação visual com o Origin da VPS segue pendente de nova autorização.


### Interface definitiva da 05.4, primeira etapa

O Chrome com Origin sintético isolado iniciou uma publicação adaptativa pelo botão sobre o vídeo. Acionar o ícone ABR abriu o painel ao lado da única instância do player. A reprodução continuou ao visitar Infraestrutura CDN e retornar a Streaming. A interface comum permaneceu sem formulário de janela WAN. Passaram 13 testes de guias, catálogo e instrumentação.

A primeira tentativa automatizada com NetEm expirou ao navegar no Chrome. A leitura de estado preservada da tentativa posterior registrou três MISS reais no Edge 01 antes de o encerramento da automação cancelar a rodada. A validação com o Origin remoto permanece pendente. A janela registrada estava encerrada e esta execução enviou zero requisições à VPS.

O reteste do cache frio pelo ícone lateral exibiu MISS e o gráfico TTFB na própria tela de Streaming. A rodada terminou com 3 MISS. O Runner confirmou a restauração do cache e da rede. A aplicação de banda durante o recorte pela interface nova ficou pendente de novo ensaio.

### Interface definitiva da 05.4, segunda etapa

- **Cache por objeto - PASSOU localmente.** Em **Eficiência do cache**, o Chrome mostrou MISS seguido de HIT para `segment00000.ts`. Os dois GETs retornaram HTTP 200 e 996.964 bytes com o mesmo SHA-256. TTFB e tempo total foram 871,86 ms e 4.146,51 ms no MISS e 3,86 ms e 9,76 ms no HIT. São duas leituras de uma fixture no Debian WSL2. A rodada terminou com restauração registrada. O primeiro roteiro automatizado atingiu seu prazo de observação durante o encerramento do Runner. Os artefatos do Runner registram a conclusão posterior.
- **Clientes virtuais - PARCIAL localmente.** Pelo atalho, o Chrome iniciou três consumidores e acionou a redução para dois. O gerador registrou o redimensionamento, 11 tentativas e dois timeouts. A automação expirou aguardando o recibo visual e cancelou a rodada, com restauração registrada. A consulta de recibos agora tolera falhas transitórias dentro do prazo original. O comando enviado é único.
- **Segurança e regressões - PASSOU nos testes dirigidos.** 25 testes cobriram contrato, identidade e integridade do recorte, recusa de objetos ausentes, cotas do gateway, lógica da agenda de rede, guias e instrumentação do player.
- **Recorte reutilizável - PASSOU na API com cache Nginx real.** A preparação do recorte sintético de 8 s aqueceu 34 objetos e confirmou 34 HITs. A rodada de reaproveitamento, configurada em 720p fixo, releu os mesmos 13.308.266 bytes e confirmou 34 HITs e seus SHA-256, com zero objetos novamente aquecidos. O teste cancelou a rodada depois da revalidação. A tentativa separada no Chrome expirou aguardando a interface habilitar o play. A reprodução integral e a comparação entre ABR e qualidade fixa continuam pendentes nesta revisão.
- **NetEm durante o recorte - NÃO EXECUTADO nesta entrega.** A criação de um auxiliar do Edge 02 excedeu o prazo de inicialização no Docker. O contêiner residual foi identificado pelos rótulos e parado. A confirmação histórica de intervenção durante a reprodução continua nas evidências anteriores.
- **Origin da VPS - NÃO EXECUTADO.** A janela registrada havia encerrado. O orçamento consumido na VPS nesta etapa foi de zero tentativas e zero bytes. A validação integrada WAN e o aceite manual continuam pendentes.

Comandos de regressão. `python3 tests/wan-gateway-unit.py`, `python3 tests/network-campaign-unit.py` e `node --test tests/lab-guides-unit.mjs tests/portal-unit.mjs`.

### Painéis rápidos da 05.4

Ensaio dirigido em 01/12/2026, no Debian WSL2 com Docker Engine 29.9.3, Origin sintético isolado e Chrome em viewport de 1.450 px. O CSS confere byte a byte com o pacote. A interface apresentou um vídeo, os dez ícones fornecidos, controles e métricas simultaneamente visíveis e ausência de rolagem horizontal no painel.

Com o vídeo adaptativo no Edge 01 e sem preparar recorte, o botão de banda confirmou 1,5 Mb/s no kernel. A reprodução avançou de 0,40 s para 6,83 s até a confirmação. A fila NetEm entregou 2.641.645 bytes e 1.763 pacotes antes da restauração. O portal observou 1,4 Mb/s úteis e 3,9 s de buffer a 14,14 s de reprodução. O vídeo apresentou 720p durante a intervenção e 480p na observação após a restauração, aos 20,93 s. Esse ensaio demonstra intervenção e continuidade na mesma sessão. A comparação causal entre qualidades exige condições controladas.

O Chrome confirmou atraso de 50 ms por sentido. Em uma sessão seguinte, o botão também confirmou jitter de 10 ms sobre base de 50 ms, perda de 1% e restauração. Os valores representam perfis verificados no kernel. Os contadores observados ficam nas evidências.

Pelos botões de clientes, o gerador confirmou a sequência 1 → 2 → 1 → 0 durante reprodução. A execução encerrada registrou dez tentativas bem-sucedidas. A tentativa anterior, encerrada após o prazo da automação, registrou 42 respostas bem-sucedidas e um erro em 43 tentativas. Em Cache, os dois GETs do mesmo segmento retornaram HTTP 200, 996.964 bytes e SHA-256 idêntico. A interface mostrou MISS e HIT, com tempos totais de 22,18 ms e 37,48 ms neste par. O par serve como teste funcional. A rota automática seguinte usou Menor Latência e escolheu o Edge 01. Disponibilidade exibiu os dois processos Nginx como disponíveis.

Passaram 14 testes dirigidos em Python e a verificação de sintaxe dos módulos JavaScript alterados. A validação usa uma fixture local, com zero requisições à VPS. O ensaio pela integração do navegador expirou na abertura. A execução dirigida pelo Chrome local produziu as evidências acima. O uso dos painéis pela VPS e o aceite manual permanecem pendentes.

Reprodução local. Inicie o workspace sintético com `python3 scripts/experiment.py serve "$LAB" --netem --recover`, abra o portal no Chrome, selecione a publicação adaptativa e inicie pelo Edge 01. No painel ABR, selecione 1,5 Mb/s, aplique, aguarde a confirmação e restaure sem encerrar o vídeo. Use os outros ícones após a confirmação do executor e restaure a fila antes do ensaio de cache.


### Diagnóstico dirigido de jitter da 05.4

Transferência TCP de 256 KiB, com o mesmo SHA-256 em todas as condições, em loopback de um contêiner isolado sem acesso à VPS. Aplicou-se NetEm com distribuição normal, fila de 1.000 pacotes e perda configurada em zero. A fila atuou sobre dados e ACKs no loopback. Uma única transferência por condição serve para identificar o mecanismo.

| Atraso base / jitter | Tempo total | `TCPOFOQueue` | `RetransSegs` | Drops NetEm |
|---|---:|---:|---:|---:|
| 0 / 0 ms | 8,41 ms | 0 | 0 | 0 |
| 50 / 0 ms | 605,21 ms | 0 | 0 | 0 |
| 50 / 30 ms | 977,14 ms | 89 | 38 | 0 |
| 100 / 0 ms | 1.203,32 ms | 0 | 1 | 0 |
| 100 / 80 ms | 3.706,59 ms | 48 | 31 | 0 |

O NetEm agenda cada liberação separadamente, o que pode inverter a ordem de pacotes quando há jitter. Os deltas TCP indicam que houve enfileiramento fora de ordem e retransmissões mesmo sem descartes observados na fila. O primeiro ensaio, com 2 MiB, expirou com 50/30 ms e foi preservado. A fila foi restaurada. Os números deste contraste isolado não atribuem causa única às interrupções do operador, que incluíam WAN, reprodução e buffer. O ABR e a configuração do player foram preservados. [Manual do NetEm](https://manpages.debian.org/unstable/iproute2/tc-netem.8.en.html)


### Clientes virtuais rápidos na VPS

Em 01/12/2026, o Chrome e o gerador usaram uma publicação real do catálogo HTTPS. O primeiro piloto confirmou mídia e um consumidor com HIT e MISS. A tentativa de adicionar o segundo antes da confirmação do grupo revelou um erro de sincronização. O executor agora guarda a quantidade solicitada e redimensiona o grupo quando o gerador fica pronto. Os testes do contrato cobrem essa transição, a recuperação e a recusa de saída não contabilizada.

No segundo piloto autorizado, o Chrome mostrou **Edge 01 · Seleção manual**, startup de 1.929,4 ms e 28,56 s de posição de reprodução, em 360p fixo e sem interrupções observadas. Os botões rápidos confirmaram **1 → 2 → 1 → 0**. O Round Robin atribuiu um virtual a cada Edge. Até o encerramento, o gerador registrou 13 HITs no Edge 01 e seis MISS no Edge 02. Houve dois cancelamentos associados ao encerramento. O gateway registrou seis admissões e 1.383.982 bytes contabilizados. A cota de teste foi verificada no workspace, com limite superior conservador de 32 tentativas incluindo navegador, loopback e sondas.

O NetEm confirmou 1,5 Mb/s no sentido Edge 01 → consumidores, em uma única classe para o ingresso do player e o gerador. A fila entregou 2.725.826 bytes, com zero drops. O buffer do player foi observado em 10,6 s antes do limite, 4,5 s sob o limite e 7,6 s após a retirada dos virtuais e restauração. Trata-se de uma trajetória funcional. A reprodução em 360p fixa permite verificar QoE e concorrência sem depender de trocas de representação. O efeito causal sobre o ABR sob concorrência continua sem comparação controlada. As trocas para 360p, 480p e retorno a 720p foram relatadas pelo operador em teste separado.

Para reproduzir, suba com `./start.sh` e escolha um vídeo da VPS no Edge 01. Use **Clientes virtuais**, selecione **Automático** e **Round Robin**, use **+** duas vezes e confira os ativos. Em **Largura de banda**, aplique 1,5 Mb/s à entrega do player. Observe a fila e as rotas em **Infraestrutura CDN**. Reduza em **−**, encerre o restante em **Restaurar**, retire o limite de banda e finalize com `./stop.sh`. Respeite as cotas exibidas no painel. As evidências do segundo piloto ficam no repositório acadêmico.


### Auditoria da instrumentação da 05.4

Em 01/12/2026, no Debian WSL2 com Docker Engine 29.9.3, passaram 37 testes dirigidos. A validação cobriu marcas das séries no DOM de teste, exportação, correlação por UTC, restauração rápida, contratos de rede e políticas do Controller. Um ensaio funcional isolado, em contêiner com `--network none`, usou HTTP de loopback e confirmou entrada, saída normal e saída por cancelamento durante uma requisição ativa. Num reteste, as asserções foram registradas antes de a CLI Docker atingir o limite de encerramento. A inspeção posterior não encontrou o contêiner de teste.

Reprodução dos testes de módulo. Execute `python3 tests/wan-gateway-unit.py`, `python3 tests/network-campaign-unit.py`, `node tests/portal-unit.mjs` e `node tests/lab-guides-unit.mjs`. Para o Controller, disponibilize as dependências do portal e rode `PYTHONPATH=portal python3 tests/controller_unit.py`.

Os checksums históricos da 04.7 local, 04.7-WAN, 05.1 e 05.3 foram conferidos. Os artefatos anteriores permaneceram intactos. O inventário preservou os serviços do operador e encerrou os contêineres isolados. Não houve nova campanha WAN. A reprodução ponta a ponta da revisão instrumentada ficou fora desta validação. Os PDFs da disciplina não foram reabertos nesta revisão porque o Debian não dispõe do extrator. A fundamentação usada está registrada em `ACADEMIC.md`.

[Campos e fontes para as figuras](instrumentation.md)


### Conferência final da instrumentação e da exportação

Em 01/12/2026, a verificação isolada contou com Chrome, mídia HLS sintética e um cliente virtual. O ensaio ao vivo verificou a rota Round Robin, a entrada e a saída do cliente e as marcas dos perfis de banda, atraso, jitter, perda e restauração. A conferência de arquivos juntou os oito eventos de rede ao registro do NetEm e vinculou o CSV do gerador à decisão pelo ID. A diferença máxima entre o registro do NetEm e o evento publicado foi de 0,297 ms no host de teste.

A reconstituição em Chrome confirmou os mesmos 11 eventos em cada uma das três séries de validação e no JSON emitido pelo botão existente, com os tempos relativos coerentes com o UTC de origem. Na verificação ao vivo, exportar imediatamente após restaurar deixou a última marca fora do JSON porque a consulta periódica ainda estava pendente. Aguarde a última marca antes de exportar. Uma tentativa de aplicação de perda também terminou a espera da automação antes da confirmação do executor. Os dados brutos e os limites constam no índice acadêmico.

Os contêineres e o Chrome de validação foram encerrados e as duas bridges de teste ficaram sem endpoints. Os serviços do operador estiveram fora do controle do ensaio. A etapa não acrescenta funcionalidades. Em 01/12/2026, o operador autorizou a publicação do manual e a sincronização dos repositórios para encerrar a 05.4 no escopo validado.

## MiniCDN 2.0 - Etapa 1

Execução de interface `20261212-minicdn20-etapa1` em 12/12/2026. Debian WSL2 x86_64, Docker Engine 29.10.1, Compose v5.8.1, Node.js v22.14.0 e Chrome 158.0.8127.108. Os testes do navegador usaram um perfil descartável e interceptação de todas as requisições em uma origem `.invalid`. Somente o canal de automação do Chrome usou uma porta efêmera de loopback.

| Gate | Procedimento | Resultado observado |
|---|---|---|
| UI1-01 | Comparar os tokens e o CSS computado, checar contraste e selecionar os componentes reais. | **PASSOU.** Fundo, foco, controles e estados estilizados. Seis pares de cores atingiram os limiares verificados. |
| UI1-02 | Acionar os seis links, Avançado e Preparar aula. Usar Tab e Enter. Medir a área de Início em 320 a 1440 px. | **PASSOU.** Destinos e ações visíveis. Foco pelo teclado e link de salto confirmados. Nenhuma rolagem lateral em Início ou no cabeçalho nas seis larguras testadas. |
| UI1-03 | Interceptar catálogo vazio, uma resposta 503 e recuperação. Abrir Avançado em perfil WAN interceptado. Abrir a prévia de Arquitetura. | **PASSOU.** Estados de carregamento, vazio e erro observados. As nove condições W2 ficaram acessíveis a 390 px. A prévia renderizou SVG e abriu e fechou a ampliação. |
| UI1-04 | Comparar DOM e referências, revisar `git diff --check`, aplicar `node --check` e rodar os testes unitários existentes. | **PASSOU.** 219 IDs existentes, DOM operacional e chamadas conferidos. 229 arquivos externos ao diff de código comparados por SHA-256. Passaram 15 testes e a sintaxe de 15 scripts ou módulos. |
| UI1-05 | Vigiar requisições durante a navegação isolada. | **PASSOU.** Zero POST, pedidos de mídia, pedidos não previstos ou exceções JavaScript na execução final. |
| UI1-06 | Conferir a matriz desta sessão com a matriz e o inventário originais da Etapa 0. | **NÃO EXECUTADO.** Artefatos originais não localizados. O relatório contém a matriz suplementar baseada no checkout. |
| UI1-07 | Reproduzir mídia, operar o Runner, concorrência, cache, NetEm, publicação e VPS. | **NÃO EXECUTADO.** O escopo autoriza verificações estáticas e locais isoladas. |

No Windows, os comandos `node tests/portal-unit.mjs` e `node tests/lab-guides-unit.mjs` exercitam os módulos existentes com dados de teste. `node --check` confere sintaxe. A validação visual pode ser repetida com `node evidence/phase05/20261212-minicdn20-etapa1/validacao-visual.cjs`, usando o Chrome local. O HLS.js empacotado entra no build do portal. O verificador isolado ocupa seu ponto de carregamento com um arquivo vazio, pois o teste não inicia sessões.

O Docker respondeu na inspeção final após a indisponibilidade inicial do socket. Nenhum serviço foi iniciado por comando de teste. O navegador isolado foi encerrado e seu perfil removido. O inventário final registrou zero contêineres em execução e zero projetos Compose ativos. Os contêineres parados e volumes preexistentes foram preservados. [Evidência sanitizada](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa1/verificacoes.txt) · [Relatório da etapa](interface.md)

## MiniCDN 2.0 - Etapa 2

Execução `20261212-minicdn20-etapa2` em 12/12/2026. Ambiente Debian WSL2 x86_64, Docker Engine 29.10.1, Compose v5.8.1, Node.js 22.14.0 e Chrome 158.0.8127.108. A comparação teve como base os arquivos de trabalho na abertura da etapa, sobre o histórico `448b65f`. Os dados da vitrine de teste vieram de respostas interceptadas, com proxy de bloqueio e domínios `.invalid`.

| Gate | Procedimento | Resultado observado |
|---|---|---|
| UI2-01 | Abrir a biblioteca vazia, atualizar com um item e, depois, com quatro itens em duas páginas. Interceptar um 503 entre atualizações bem-sucedidas. | **PASSOU.** Carregamento, vazio, estado de erro, snapshot retido, paginação e recuperação foram observados. Nenhuma fotografia foi buscada. |
| UI2-02 | Avançar e voltar no destaque, pesquisar por termo sem acento, abrir detalhes por teclado e fechar com Escape e com o botão. | **PASSOU.** Título, duração e qualidades observados quando presentes. Os casos legados omitiram duração e qualidade desconhecidas. Sem resultados e restauração de foco confirmados. |
| UI2-03 | Verificar apresentação e rolagem em 320, 390, 768, 1024, 1201 e 1440 px com um título longo selecionado. | **PASSOU.** Cabeçalho e biblioteca couberam nas seis larguras. Capturas de desktop, celular, biblioteca e diálogo conferidas. |
| UI2-04 | Clicar no cartão e em **Assistir agora** no diálogo. Confirmar a fonte, o modo e o ID antes de iniciar. Acionar também `#start` diretamente a partir da biblioteca. | **PASSOU.** A seleção e os controles do player permaneceram acessíveis. Somente depois do início explícito, o loader solicitou o manifesto esperado do Edge de teste. Os dois pedidos manuais foram interceptados, com resposta 503. |
| UI2-05 | No cenário de Controller interceptado, selecionar servidor automático, menor latência e 720p e iniciar. | **PASSOU.** Houve diagnóstico do Edge de teste, registro interceptado da observação e pedido interceptado de sessão com ID, versão, perfil e política corretos. A fixture recusou a rota e encerrou o início antes de qualquer manifesto nesse cenário. |
| UI2-06 | Exercitar as seis áreas do cabeçalho, Avançado, Preparar aula, retorno ao player, W2 e prévia da Arquitetura. Comparar DOM, eventos de início, chamadas e documentos. | **PASSOU.** Mantidos o cabeçalho, os 220 IDs anteriores, o DOM operacional do player e os contratos de rede e temporizadores. O laboratório alterou apenas os destinos de navegação. 229 arquivos protegidos por comparação SHA-256. 17 testes unitários e checagens de sintaxe passaram. |
| UI2-07 | Vigiar a fronteira de rede durante navegação, destaque, pesquisa, detalhes e transferência de seleção. | **PASSOU.** Nenhum manifesto, segmento ou POST antes do início explícito. Na execução inteira, zero segmentos, pedidos externos, requisições fora do previsto ou exceções JavaScript. |
| UI2-08 | Conferir os artefatos originais da Etapa 0 e executar reprodução, campanhas, carga, NetEm, cache, publicação ou VPS. | **NÃO EXECUTADO.** Validação desta etapa baseada na matriz suplementar e restrita à interface isolada. |

Use `node tests/portal-unit.mjs` e `node tests/lab-guides-unit.mjs` para a unidade. O `node --check` verificou os 16 scripts e módulos do portal e os verificadores modificados. O verificador visual reproduz os cenários a partir do checkout, conforme as [instruções de avaliação](interface.md#avaliação-sem-infraestrutura). O HLS.js no teste foi substituído por uma fixture de ligação ao loader real, que tentou apenas o manifesto interceptado. A suíte integrada que depende de reprodução HLS efetiva teve seus pontos de navegação atualizados e ficou fora da execução autorizada.

Inventário inicial e final com zero contêineres ativos e zero projetos Compose ativos. Os 1.147 contêineres cadastrados e 5 volumes preexistentes foram preservados. O Chrome de teste usou uma porta efêmera de loopback para automação, foi encerrado ao término e teve seu perfil temporário removido. O Docker foi consultado em leitura. [Saída sanitizada](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa2/verificacoes.txt)

## MiniCDN 2.0 - Etapa 3

Execução `20261212-minicdn20-etapa3` em 12/12/2026. Debian WSL2 x86_64, Docker Engine 29.10.1, Compose v5.8.1, Node.js 22.14.0 e Chrome 158.0.8127.108. A comparação partiu dos arquivos de trabalho anteriores à Etapa 3, incluindo as alterações das etapas anteriores. O navegador usou perfil descartável, domínios `.invalid`, interceptação CDP e proxy de bloqueio. A porta de automação foi efêmera e limitada ao loopback.

| Gate | Procedimento | Resultado observado |
|---|---|---|
| UI3-01 | Repetir a navegação e a seleção da Etapa 2. A partir do catálogo, confirmar publicação, fonte, modo, qualidade e início explícito. | **PASSOU.** Opções originais visíveis na configuração. O acionamento da automação e o Controller interceptado receberam os mesmos parâmetros esperados. |
| UI3-02 | Simular metadados e eventos de mídia somente no navegador de teste. Acionar pausa, retomada, busca, volume, mudo e buffer. | **PASSOU.** Efeitos observados no mesmo elemento de vídeo. Barra renderizou dois intervalos separados. Indicadores de espera, erro e encerramento foram observados. |
| UI3-03 | Aguardar inatividade. Restaurar com mouse, toque e teclado. Alternar controles nativos, abrir configurações e testar modo W2 com estado de apresentação injetado só no verificador. | **PASSOU.** Ocultação e retorno da barra, seletor real de ABR e variantes, permanência dos painéis e bloqueio dos controles manuais sob W2. O fluxo W2 da aplicação ficou protegido pela comparação estática. |
| UI3-04 | Abrir Teste rápido e Métricas, entrar em tela cheia por gesto de teclado no Chrome e voltar pelas séries. Revisar acesso ao painel rápido no celular. | **PASSOU.** A Fullscreen API ampliou o contêiner com as duas áreas visíveis. A ligação para séries saiu da tela cheia e preservou o fragmento. O acesso ao painel rápido manteve o vídeo visível no celular. |
| UI3-05 | Redimensionar, abrir painéis, trocar a localização para catálogo e voltar ao player durante a sessão simulada. Monitorar identidade, instância, callback e operações. | **PASSOU.** Mesmos objetos de vídeo e HLS durante a sessão simulada, um callback inicial, uma destruição após **Encerrar sessão**. Nenhuma requisição a mais causada pelas mudanças de apresentação. |
| UI3-06 | Inspecionar desktop e celular em 320, 390, 768, 1024, 1201 e 1440 px com vídeo em configuração e reprodução. | **PASSOU.** Sem rolagem lateral nas larguras verificadas. Encaixe proporcional e capturas dos estados conferidos. |
| UI3-07 | Revisar diff e contratos e rodar as suítes unitárias. | **PASSOU.** 248 IDs anteriores, atributos do vídeo, cabeçalho, catálogo e áreas técnicas preservados. Funções operacionais HLS, eventos, telemetria, exportação e temporizadores coincidem. 231 arquivos protegidos por SHA-256. 19 testes unitários passaram e a sintaxe dos 17 scripts e módulos foi conferida. |
| UI3-08 | Reproduzir conteúdo efetivo, medir QoE, aplicar intervenções, testar concorrência e failover reais, acessar VPS ou validar Safari nativo com dispositivo físico. | **NÃO EXECUTADO.** Escopo limitado a testes locais e visuais isolados. A pendência dos artefatos originais da Etapa 0 também permanece. |

Use `node tests/portal-unit.mjs` e `node tests/lab-guides-unit.mjs` para a regressão unitária e o [verificador visual](interface.md#avaliar-o-player-sem-infraestrutura) para as capturas. O cenário de reprodução substitui HLS.js por uma fixture que usa o loader real, intercepta a leitura de manifesto e simula o estado do HTMLMediaElement. Nenhum segmento HLS foi solicitado. Os POSTs observados em um cenário explícito de início automático foram interceptados e não chegaram ao Controller. Zero operações externas, requisições imprevistas e exceções JavaScript.

O inventário inicial e final registrou zero contêineres em execução e zero projetos Compose ativos. Foram preservados os 1.147 contêineres cadastrados e 5 volumes preexistentes. O navegador de teste foi encerrado e seu perfil removido. [Registro sanitizado](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/verificacoes.txt)

## MiniCDN 2.0 - Etapa 3.1

Execução `20261212-minicdn20-etapa31` em 12/12/2026. Debian WSL2 x86_64, Docker Engine 29.10.1, Compose v5.8.1, Node.js 22.14.0 e Chrome 158.0.8127.108. O navegador usou perfil descartável, interceptação CDP, domínios `.invalid` e proxy de bloqueio. O verificador injeta os dados e a ilustração sintética apenas na execução isolada.

| Gate | Procedimento | Resultado observado |
|---|---|---|
| UI31-01 | Revisar configuração e reprodução em desktop e celular. | **PASSOU.** Título e comandos ficam sobre o vídeo. A configuração apresenta os seletores reais e o início explícito. O endereço, a atualização do catálogo e o cabeçalho global ficam nos contextos de consulta. |
| UI31-02 | Abrir e fechar Configurações, Teste rápido, Métricas e acompanhamento. | **PASSOU.** 19 comparações de `getBoundingClientRect()` em `#video` e `#player-screen` com diferença zero em x, y, largura e altura. As medições incluem desktop, retrato, paisagem e tela cheia. |
| UI31-03 | Verificar foco, ocultação por inatividade, tela cheia, métricas e Teste rápido simultâneos. | **PASSOU.** Ocultação apenas da barra convencional, dois painéis com fechamentos independentes e acesso às séries, aos filtros e à exportação no contêiner de tela cheia. |
| UI31-04 | Revisar as dez capturas previstas e o encaixe em 320, 390, 768, 1024, 1201 e 1440 px, além de paisagem. | **PASSOU.** Sem rolagem da página no player dedicado. O Teste rápido rolou internamente e pelo menos 70% da altura da imagem de teste 16:9 ficou acima dele no cenário 390 × 844. |
| UI31-05 | Repetir seleção, início explícito, transporte, retorno à biblioteca e bloqueio W2. Monitorar a sessão. | **PASSOU.** Mesmo vídeo e mesma instância HLS durante a sessão simulada. Os contadores de inicialização e encerramento permaneceram inalterados nas interações visuais. Pausa, retomada, avanço, volume, buffering e encerramento explícito passaram. |
| UI31-06 | Verificar sintaxe, regressão unitária e integridade da superfície anterior. | **PASSOU.** 19 testes unitários, 17 scripts e módulos do portal, 273 IDs preservados e 233 arquivos de implementação e teste conferidos por SHA-256. A alteração no módulo principal é uma marcação visual da rota. |
| UI31-07 | Inspecionar requisições do navegador durante navegação, início e ações visuais. | **PASSOU.** Zero segmentos HLS, operações externas, requisições imprevistas ou exceções JavaScript. Manifestos e chamadas de Controller ocorreram no cenário explícito e interceptado. |
| UI31-08 | Executar reprodução de mídia, campanhas, carga, intervenções, cache, VPS ou teste em aparelho móvel físico com tela cheia nativa. | **NÃO EXECUTADO.** A etapa foi restrita à interface isolada. A pendência dos artefatos originais da Etapa 0 continua registrada. |

A regressão unitária usou `node tests/portal-unit.mjs` e `node tests/lab-guides-unit.mjs`. O [relatório](interface.md#etapa-31---fidelidade-visual-e-experiência-cinematográfica) reúne os dez estados, instruções para repetir a prévia e as decisões de apresentação. [Medições brutas](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/geometria.json)

Os inventários inicial e final registraram zero contêineres em execução, zero projetos Compose ativos, 1.147 contêineres cadastrados e 5 volumes preexistentes. O Chrome isolado foi encerrado e o perfil removido. [Registro sanitizado](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/verificacoes.txt)

## MiniCDN 2.0 - Etapa 4

Execução `20261212-minicdn20-etapas45` em 12/12/2026. Debian WSL2 x86_64, Docker Engine 29.10.1, Compose v5.8.1, Node.js 22.14.0 e Chrome 158.0.8127.108. Ambiente isolado em perfil temporário com proxy de bloqueio, domínios `.invalid` e interceptação CDP. O quadro, a mídia simulada e as respostas são exclusivos do verificador.

| Gate | Verificação | Resultado |
|---|---|---|
| UI4-01 | Conferir densidade, alinhamento, valores indisponíveis e diferença entre as três vistas. | **PASSOU.** Inspeção das capturas em escala integral. Compacto tem linhas monoespaçadas, Detalhado expõe os grupos e Séries e histórico preserva os gráficos e as listas. |
| UI4-02 | Conferir preservação das métricas e distinção de qualidade, vazão, ABR e cache. | **PASSOU.** Verificados IDs, renderizador e cálculos anteriores. O navegador exibiu qualidade, resolução, buffer, estimativa ABR, rota e oito linhas de acumulado da sessão da fixture. |
| UI4-03 | Exercitar filtros e exportação. | **PASSOU.** Filtro de eventos, filtro de entrega junto de **Somente segmentos**, três gráficos e JSON exportado com o segmento da fixture. |
| UI4-04 | Abrir vistas no player e em tela cheia, medir o palco e inspecionar o ciclo de vida. | **PASSOU.** Mesmos objetos de vídeo e HLS. Abertura, arraste, redimensionamento, recolhimento e troca de vista mantiveram x, y, largura e altura do vídeo nas 21 medições compartilhadas. |
| UI4-05 | Comparar integralmente a interface com o inventário original da Etapa 0, reproduzir mídia real, validar tela cheia nativa móvel. | **NÃO EXECUTADO.** Inventário original indisponível. Reprodução real e hardware móvel ficaram fora deste recorte. |

[Matriz da Etapa 4](interface.md#matriz-suplementar-da-etapa-4) · [Galeria](interface.md#galeria-das-etapas-4-e-5) · [Medições do vídeo](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/geometria.json)

## MiniCDN 2.0 - Etapa 5

| Gate | Verificação | Resultado |
|---|---|---|
| UI5-01 | Abrir as dez categorias, inspecionar controles, presets, estados e rascunhos. | **PASSOU.** Seletor textual, formulário sem cartões aninhados e rascunho por categoria. Valor em edição distinto da condição confirmada. |
| UI5-02 | Acionar explicitamente cada percurso autorizado no navegador isolado. | **PASSOU.** 11 comandos interceptados cobriram banda no player, banda em outro enlace, latência e direção, jitter, perda, contagem e restauração de clientes, roteamento, solicitação de cache, restauração de banda e restauração global. A saúde usou uma consulta interceptada ao Controller. |
| UI5-03 | Fechar uma janela com recibo pendente e alternar as janelas em paralelo. | **PASSOU.** A operação interceptada foi concluída. Cada janela preservou seu estado e o ajuste de uma manteve a outra no lugar. A inatividade do player escondeu a barra convencional e conservou os painéis. |
| UI5-04 | Conferir sobreposição e escala integral. | **PASSOU.** Capturas desktop a 100% em 1280, 1440 e 1920 px, além do recorte de 320 a 1024 px com retrato e paisagem. Ambos os painéis visíveis na tela cheia do contêiner. |
| UI5-05 | Executar experimentos, cache, intervenções, concorrência, failover ou WAN. | **NÃO EXECUTADO.** As respostas do executor, inclusive as do cenário de cache, foram geradas pelo interceptador. Os contratos e bloqueios W2 foram preservados e verificados no recorte isolado. |

Nos testes compartilhados, 19 verificações unitárias passaram e 18 módulos ou scripts do portal passaram na sintaxe. A inspeção preservou 278 IDs anteriores, um elemento de vídeo e o conteúdo das áreas globais. 168 arquivos de implementação e teste foram comparados por SHA-256. O roteiro observou uma requisição de segmento sintético atendida pelo interceptador, zero segmentos operacionais, zero tráfego externo e zero exceções do navegador.

O inventário inicial e uma conferência intermediária registraram 11 contêineres ativos e um projeto Compose ativo preexistente. A conferência final observou zero contêineres e zero projetos ativos. Os 1.152 contêineres cadastrados e 5 volumes permaneceram registrados. A etapa realizou apenas consultas de leitura ao Docker e o verificador não usou esses serviços. O Chrome e seu perfil temporário foram removidos ao fim. [Matriz da Etapa 5](interface.md#matriz-suplementar-da-etapa-5) · [Comandos interceptados](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/comandos-interceptados.json) · [Registro sanitizado](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/verificacoes.txt)

## MiniCDN 2.0 - Etapa 5.1

Execução `20261213-minicdn20-etapa51` em 13/12/2026. Node.js 22.14.0 e Chrome 158.0.8127.108 no Windows, checkout em Debian WSL2 x86_64. Docker Engine 29.10.1 e Compose v5.8.1 consultados somente em leitura.

| Gate | Procedimento | Resultado observado |
|---|---|---|
| UI51-01 | Abrir o protótipo original no navegador e inspecionar a linha de base antes das alterações. | **PASSOU.** Capturas da referência em desktop e mobile, 29 medições da base e diagnóstico da largura, da escala e dos controles. |
| UI51-02 | Conferir o resultado com as mesmas publicações de demonstração. Revisar hierarquia, alinhamento, formas, estados de foco e densidade em escala integral. | **PASSOU.** Produzidos e conferidos 15 pares solicitados. Foram corrigidos a quebra das ações do destaque e o espaço de pesquisa em 320 px após a primeira inspeção. |
| UI51-03 | Variar dimensões e conferir zoom, navegação e reflow. | **PASSOU.** Desktop 1280 × 720, 1440 × 900, 1920 × 1080 e 2560 × 1440 a 100%, mobile em 320, 390 e 430 px e paisagem em 844 × 390. Sem overflow lateral. Menu aberto com Enter, navegado por Tab e fechado com Escape sem perder o foco. Redução de movimento verificada no Chrome. |
| UI51-04 | Abrir ferramentas, alternar a vista, minimizar, mover, redimensionar e entrar em tela cheia. | **PASSOU.** Dez comparações após o refinamento e dez no estado anterior mantiveram o mesmo retângulo do palco e vídeo nas respectivas execuções. O comparativo conferiu o mesmo elemento e a mesma instância HLS. A regressão acrescentou 21 comparações invariantes. |
| UI51-05 | Repetir catálogo, início explícito, interfaces de navegação, telemetria, exportação e dez categorias do Teste rápido. | **PASSOU.** 19 testes unitários, sintaxe de 19 módulos ou scripts do portal, 286 IDs preservados e 169 hashes da base. Modelo de transporte e instrumentação preservados. Regressão interceptou 11 comandos com recibos e verificou os bloqueios W2. |
| UI51-06 | Reprodução real, WAN, NetEm, concorrência, cache, publicações, deploy, tela cheia nativa em aparelhos físicos. | **NÃO EXECUTADO.** Comparativo e regressão usaram quadro sintético, respostas interceptadas e bloqueio de tráfego externo. Um segmento sintético por execução de validação recebeu resposta do interceptador. |

[Diagnóstico, medidas e matriz](interface.md#etapa-51---refinamento-estético-da-experiência-de-streaming) · [Galeria](interface.md#capturas-comparativas-da-etapa-51) · [Registro sanitizado](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/verificacoes.txt)

O inventário original da Etapa 0 não estava disponível para comparação.

## MiniCDN 2.0 - Etapas 6.0 e 6.1

Execução `20261213-minicdn20-etapas60-61` em 13/12/2026. Windows com Chrome 158.0.8127.108 e Node.js 22.14.0. Checkout no Debian WSL2 x86_64. Inventário Docker Engine 29.10.1 e Compose 5.8.1 consultado somente em leitura.

| Gate | Procedimento | Resultado |
|---|---|---|
| UI60-01 | Abrir protótipo e registrar a implementação anterior. Inventariar markup, módulos, estado, APIs, eventos e timers. | **PASSOU.** 18 estados de base, mais a referência do protótipo. A rota de Clientes exibia o laboratório, o player e a gaveta compartilhada. [Matriz e diagnóstico](interface.md#etapa-60---auditoria-dos-ambientes-técnicos) |
| UI61-01 | Navegar pelos oito cenários, inspecionar campos próprios, avançado e ajuda de métricas. | **PASSOU.** Oito roteiros acessíveis, condições dinâmicas, grupos e condições de rede. Condições longas legíveis no celular. |
| UI61-02 | Comparar composição a 100% em 1280 × 720, 1440 × 900, 1920 × 1080, 390 × 844, 320 × 640 e 844 × 390. | **PASSOU.** Comparativos inspecionados e problemas corrigidos após revisão. Em 1440 × 900, a largura rolável da base no cenário de cache era 1637 px e passou a 1425 px. Os 22 estados finais não tiveram rolagem horizontal. |
| UI61-03 | Navegar com hash, avançar e voltar, acompanhar grupo ativo em Clientes e verificar a identidade dos elementos. | **PASSOU.** Mesmos formulários, execução, player e consentimento no documento. Rascunho e rodada preservados ao trocar de destino. Estrutura de Clientes permanece a anterior. |
| UI61-04 | Revisar plano, importar JSON, observar online, indisponível, executando, condição aplicada, histórico e cancelamento. | **PASSOU.** Dois POSTs de validação e um comando explícito de cancelamento interceptados. Seleção e navegação sem comandos operacionais. Ao pedir o recorte, o portal abriu o player com a seleção correta e preservou a recusa do Runner simulada. |
| UI61-05 | Conferir funções, intervalos e áreas protegidas. Repetir regressão de catálogo, player e ferramentas. | **PASSOU.** 288 IDs anteriores, vídeo único, 190 arquivos protegidos, 19 testes unitários e sintaxe de 19 scripts/módulos. A regressão isolada preservou acesso ao Teste rápido, estatísticas, Preparar aula, Avançado e W2. As 21 medições do player na regressão mantiveram sua geometria. |
| UI61-06 | Rodar campanhas, NetEm, clientes reais, cache, WAN, VPS ou testes em aparelhos físicos. | **NÃO EXECUTADO.** A validação usou um Chrome isolado e dados interceptados. O comparativo do Laboratório não emitiu requisições de mídia. A regressão anterior apenas pediu um segmento sintético interceptado. |

Inventários inicial e final registraram 11 contêineres ativos preexistentes, 1.162 cadastrados, 5 volumes e um projeto Compose ativo preexistente. O verificador usou apenas perfis de Chrome em loopback, removidos ao término. [Galeria e comando](interface.md#capturas-das-etapas-60-e-61) · [Registro de execução](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/verificacoes.txt)

## MiniCDN 2.0 - Etapa 6.2

Validação de 13/12/2026 em Windows com Debian WSL2 x86_64, Node.js 22.14.0 e Chrome 158.0.8127.108. O comparativo roda em processo Chrome dedicado, com escala 1, proxy bloqueado e respostas interceptadas pelo CDP. A instalação e os contêineres do usuário permaneceram fora dos testes.

| Verificação | Estado | Resultado observado |
|---|---|---|
| Linha de base e inspeção visual | PASSOU | 14 capturas comparáveis antes e 20 capturas depois, além da referência do protótipo. Inspeção levou a compactar cabeçalhos e aproximar ações da inspeção em mobile |
| Responsividade | PASSOU | 1280 × 720, 1440 × 900, 1920 × 1080, retrato em 320, 390 e 430 px e paisagem em 844 × 390. Escala 1 e sem rolagem horizontal da página nos enquadramentos medidos |
| Runner e estados de rodadas | PASSOU | Runner ocioso e indisponível, preparação sem snapshot, execução ativa, cancelamento, falha com motivo e conclusão. Totais sem amostra ficam indisponíveis |
| Distribuição e grupos | PASSOU | Grupos dirigidos, automáticos e Origin direto, rota não confirmada, política reportada e contagem de respostas com Edge identificado. A carga do Teste rápido ficou fora da rodada |
| Foco e identidades | PASSOU | Enter abriu a inspeção, fechar restaurou o foco e o rascunho e a quantidade em edição sobreviveram à troca de rota. Elementos compartilhados mantiveram identidade |
| Mecanismos de atualização | PASSOU | Uma inscrição no polling de 1.400 ms e dois ouvintes de hash já previstos no portal, com os mesmos totais depois de alternar entre as rotas. Nenhum identificador duplicado no HTML |
| Operações e bloqueios | PASSOU | Remover e recolocar o grupo do rascunho sem comando. Resize, stop e cancel com três comandos e recibos interceptados, gerador atualizado por fixtures e trava W2 verificada |
| Regressão isolada | PASSOU | Catálogo, rotas, Avançado, Preparar aula, W2, player e seus painéis. 21 comparações de geometria, dez categorias do Teste rápido e onze comandos interceptados na regressão |
| Sintaxe e unidades | PASSOU | node --check nos módulos e executor de validação, 14 testes de portal e cinco de guias do Laboratório. git diff --check no recorte de arquivos alterados e parser do HTML com 343 IDs únicos |
| Infraestrutura real e dispositivos físicos | NÃO EXECUTADO | Validação restrita a operações interceptadas e emulação móvel. Sem clientes reais, campanha, WAN, NetEm, cache, VPS ou deploy |

### Comandos para repetir

~~~powershell
node --check portal/static/clients.mjs
node --check portal/static/lab.mjs
node --check portal/static/portal.mjs
node tests/portal-unit.mjs
node tests/lab-guides-unit.mjs
node evidence/phase05/20261213-minicdn20-etapa62/validacao-clientes.cjs depois
node evidence/phase05/20261213-minicdn20-etapa62/regressao.cjs
~~~

A prévia usa o Chrome local e lê o frontend do checkout. Os processos de teste foram encerrados e os perfis temporários removidos. O inventário Docker permaneceu com 11 contêineres ativos de 1.167 cadastrados, cinco volumes e um projeto Compose ativo. Não foram criados contêineres ou volumes. A validação e as imagens não registram medições de desempenho experimental. [Galeria](interface.md#capturas-e-revisão-visual) · [Recursos e verificações](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/verificacoes.txt)

## MiniCDN 2.0 - Consolidação da Etapa 6

Validação em Debian WSL2 e Chrome 158.0.8127.108 com Node.js 22.14.0. O navegador recebeu respostas isoladas para diagnóstico, disponibilidade, rotas, arquivos de execução e exportação.

| Verificação | Estado | Resultado observado |
|---|---|---|
| Testes unitários existentes | PASSOU | 14 testes de portal e cinco de guias |
| Navegação e continuidade | PASSOU | Laboratório, Clientes, Infraestrutura e Resultados preservaram rascunho, rodada e elementos compartilhados. A contagem de ouvintes de hash e intervalos permaneceu igual |
| Distribuição e infraestrutura | PASSOU | Grupos diferenciados do rascunho, estados confirmado e sem amostra, processo indisponível, Controller e Runner indisponíveis, última amostra sinalizada e reatribuição reportada. A inspeção preservou abertura e foco após atualização |
| Resultados e exportação | PASSOU | Seleção, comparação compatível e bloqueio do par incompatível, resultados parciais, falha, cancelamento e perda temporária do histórico. Exportação testada com nome e conteúdo do arquivo original interceptado |
| Revisão visual e responsividade | PASSOU | 14 capturas de estados, além do protótipo. 1280 × 720, 1366 × 768, 1440 × 900, 1920 × 1080 e mobile em 390 px, com escala 1, sem rolagem horizontal |
| Isolamento | PASSOU | Os únicos POSTs foram as cinco observações da sondagem preexistente, interceptadas. Nenhum comando operacional ou requisição de mídia |
| Projeção física e infraestrutura real | NÃO EXECUTADO | Interface conferida a 100% em resoluções de apresentação e mobile emulado |

Na raiz do checkout, no PowerShell, execute.

~~~powershell
node tests/portal-unit.mjs
node tests/lab-guides-unit.mjs
node .\evidence\phase05\20261213-minicdn20-etapa6\validacao-tecnica.cjs
~~~

O navegador de validação usa perfil descartável e CDP local. Os testes não criam contêineres, volumes ou serviços. A contagem Docker variou independentemente da validação entre as leituras de inventário. [Capturas](interface.md#galeria-da-apresentação) · [Registro e inventário](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/verificacoes.txt)

## MiniCDN 2.0 - Validação final da interface

Validação em 13/12/2026 no Chrome 158.0.8127.108 com Node.js 22.14.0 e Debian WSL2 x86_64. O Chrome descartável interceptou consultas e operações. A prévia de Arquitetura foi aberta diretamente por file:// e verificada sem requisições HTTP.

| Verificação | Estado | Resultado observado |
|---|---|---|
| Sintaxe, IDs e inventário | PASSOU | Módulos JS e script de validação passaram na checagem de sintaxe. 377 IDs estáticos são únicos. SHA-256 de architecture-data.js preservado. 16 links visuais conferidos |
| Testes unitários | PASSOU | 14 testes do portal, cinco de guias e três da W2. A fixture de preparo fracionado precisou simular Content-Length e o logger já esperados pelo código |
| Navegação e continuidade | PASSOU | Início, player, Laboratório, Clientes, Infraestrutura, Resultados, Avançado, Arquitetura e Preparar aula abertos. Preservadas referências ao vídeo, aos formulários, aos nós compartilhados e ao seed em edição. Um intervalo por atividade preexistente e dois ouvintes de hash |
| Avançado e W2 | PASSOU | Nove condições, parâmetros mutáveis e bloqueados conforme a seleção e preparo/execução desabilitados no estado sem autorização ou recorte |
| Preparar aula | PASSOU | Runner indisponível, revisão, estimativa, autorização explícita, preparo, conclusão, lista de recortes e revalidação. Três validações de plano e três comandos interceptados. Nenhuma mídia requisitada pela preparação |
| Arquitetura | PASSOU | 14 capítulos e 47 visualizações montadas. Inspeção por teclado, passo de sequência, zoom, Ajustar, ampliação, Escape, árvore e exportação SVG. Prévia file:// conferida |
| Player e revisão visual | PASSOU | Uma instância HLS simulada durante abertura simultânea dos painéis e retorno da biblioteca. Mesma geometria do palco e vídeo. Encerramento explícito confirmado. 16 capturas revisadas a 100%, em 1280 × 720, 1366 × 768, 1920 × 1080 e mobile 390 × 844 |
| Isolamento | PASSOU | Um manifesto sintético, zero segmentos ou operações reais. 1 observações da sondagem preexistente interceptadas. Zero exceções JavaScript ou tráfego externo |
| Operação real e projeção física | NÃO EXECUTADO | A avaliação visual usou navegador e emulação móvel. Condições de sala, conectividade, reprodução real, intervenções e operações de cache não foram testadas nesta entrega |

Para repetir a prévia isolada, execute na raiz do checkout no PowerShell com Chrome local.

~~~powershell
node tests/portal-unit.mjs
node tests/lab-guides-unit.mjs
node .\evidence\phase05\20261213-minicdn20-final\validacao-final.cjs
~~~

No Debian, a verificação unitária da W2 é PYTHONDONTWRITEBYTECODE=1 python3 tests/experiment-w2-unit.py. O teste usa transporte simulado e diretórios temporários. Chrome e perfis descartáveis foram encerrados após cada tentativa. [Galeria final](interface.md#galeria-final) · [Inventário e evidências](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/verificacoes.txt)

## MiniCDN 2.0 - Instalação e distribuição

**13/12/2026 · Recorte local e descartável.** Debian 12 x86-64 no WSL2, Python 3.11.2, Docker Desktop Engine 29.10.1 e Compose 5.8.1. O checkout e o workspace de teste foram isolados. O checkout tinha espaço no caminho, o portal usou a porta alternativa 18090 e o Origin foi um hostname de teste reservado em .invalid.

| Verificação | Resultado |
|---|---|
| Bash e Python | PASSOU. Sintaxe Bash dos scripts operacionais. ShellCheck indisponível no ambiente |
| Diagnóstico de dependências Docker | PASSOU com respostas simuladas para Docker ausente, socket ausente, permissão negada, daemon sem resposta, falta de Compose e Compose incompatível |
| Primeira configuração e repetição | PASSOU. Diagnóstico inicial recusou configuração incompleta. A instalação criou o arquivo privado, a repetição preservou seu conteúdo e a substituição por outro endereço foi recusada |
| Primeira subida, parada e nova subida | PASSOU. O Runner publicou heartbeat, seis serviços foram iniciados e o portal retornou status ok em /healthz. A próxima subida reaproveitou as imagens e respondeu ao mesmo endpoint |
| Regressão unitária dirigida | PASSOU. tests/portal-unit.mjs, tests/lab-guides-unit.mjs, tests/experiment-w2-unit.py, tests/wan-gateway-unit.py e tests/network-campaign-unit.py. O Controller passou com PYTHONPATH=/opt/portal na imagem do portal, com a rede desabilitada |
| Pacote limpo | PASSOU. A exportação do índice instalou em caminho com espaços, diagnosticou configuração ausente e recusou sobrescrita sem criar o workspace |
| Instalação em outro computador, Docker Engine nativo recém-instalado e acesso ao Origin real | NÃO EXECUTADO. A configuração inicial do Windows, a instalação do Docker e a conectividade do integrante precisam ser verificadas no computador dele |

O projeto descartável terminou com zero contêineres ativos. Seus cinco volumes foram preservados para manter o estado de teste disponível. O ensaio não alterou os volumes das instalações anteriores. Os contêineres de serviços e de configuração de rede desse projeto ficaram parados. O teste não executou campanhas nem solicitou mídia da VPS.

[Registro de inicialização isolada](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-distribuicao/inicializacao-isolada.txt)

## MiniCDN 2.0 - Capas e atalho Admin

- **PASSOU.** Verificações estáticas Python e JavaScript, 14 testes unitários do portal e uma verificação dirigida do caminho opcional da capa.
- **PASSOU.** O Manager em contêiner isolado, sem rede, normalizou PNG/JPEG, rejeitou imagem inválida e exercitou armazenamento pendente, apresentação pública da capa, substituição com nova revisão, remoção e exclusão da publicação com o arquivo HLS da fixture preservado até a exclusão.
- **PARCIAL.** No ensaio local com HTTP, o Origin subiu, e o upload multipart com capa foi aceito após limitar as threads do filtro de imagem. O vídeo sintético parou no timeout de inspeção por ffprobe, antes de completar a publicação. A entrega HTTP da capa após publicar, a recuperação completa depois de reiniciar e a revisão visual em navegador ficaram pendentes. Os contêineres de teste foram parados e seus volumes preservados.

### Verificação funcional pré-implantação das capas

No ambiente isolado, os volumes disponíveis não continham publicação válida. Um MP4 sintético já existente foi empacotado em HLS por cópia de streams e registrado em volumes novos. Nenhuma retranscodificação foi executada.

- **PASSOU.** Upload de capa pelo Admin para a publicação existente. O Origin entregou JPEG por HTTP e o catálogo público anunciou `thumbnail_path`.
- **PASSOU.** O navegador carregou a capa no destaque e no card. A troca alterou o caminho e os bytes. Após reiniciar os serviços locais, a capa permaneceu disponível. A remoção omitiu o campo do catálogo, fez o antigo caminho retornar 404 e restaurou a arte gráfica. O manifesto HLS foi preservado.
- **PASSOU.** O link Admin abriu nova aba com o destino e os atributos esperados. O ambiente de navegador bloqueou o acesso ao destino remoto.
- **FALHOU na revisão visual do card.** A arte gráfica de fallback continua sobre a capa carregada e encobre parte do JPEG na biblioteca. O destaque não apresenta essa sobreposição. A verificação não alterou a implementação.
- **Timeout não reproduzido.** O mesmo MP4 que falhou no ensaio anterior foi inspecionado em 0,22 s pela função de produção no Media Manager e em 0,24 s no WSL. O achado aponta para uma condição transitória do ambiente, sem estabelecer sua causa exata.

## 14/12/2026 - Expiração dos auxiliares do Teste rápido

A inspeção da geração ativa mostrou os cinco auxiliares esperados encerrados com código 0 após o prazo fixo de 7.500 s. Os endpoints seguiam ativos. IDs, labels, redes, compartilhamento do namespace configurado e capacidades conferiram. A condição de auxiliar ativo em `Lab.identity()` foi a única que recusou os cinco pares. O Laboratório usa a mesma verificação em operações NetEm.

A renovação passou a acompanhar o heartbeat do Runner. Em um contêiner descartável sem rede, a mesma rotina com prazo reduzido se manteve ativa durante as renovações e encerrou normalmente quando elas cessaram. O contêiner foi removido. A instância existente não foi interrompida. O reinício local com `./stop.sh` e `./start.sh` é necessário para recriar os auxiliares com a nova rotina.

## 14/12/2026 · Sincronização das capas personalizadas

| Checagem | Resultado |
|---|---|
| Regressões unitárias do portal e dos guias | **PASSOU.** 19 testes em Node.js 24.24.0. |
| Portal em Chrome com respostas HTTP de teste | **PASSOU.** JPEG no destaque, biblioteca, detalhes e tela inicial do player. Arte padrão com campo ausente, versão divergente, URL externa ou HTTP 404. Atualização de revisão, CSP e catálogo experimental alternativo conferidos. |
| API local e FFmpeg no Debian WSL2 | **PASSOU.** JPEG, PNG e WebP, rejeição de arquivo inválido, autorização administrativa, multipart com e sem capa, substituição, remoção, validação do backup fixo e manifesto preservado. |
| Compatibilidade do Origin implantado | **PASSOU.** A consulta HTTPS ao catálogo listou 14 publicações com `thumbnail_path`. Cada capa retornou HTTP 200 e `Content-Type: image/jpeg` por HEAD. |
| Reconstrução da instalação do integrante | **NÃO EXECUTADO.** Depende da atualização no computador do integrante. A validação local usou processos isolados. |
