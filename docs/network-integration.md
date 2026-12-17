# NetEm no Experiment Runner - 05.2

A emulação mantém os filtros, as filas e as verificações do laboratório local. O portal envia cenários tipados ao spool do workspace. Somente o processo local do operador aplica a fila. FastAPI, HLS.js, o gerador e Nginx conservam suas responsabilidades. [Infraestrutura, direção e limites](network-emulation.md)

As revisões de referência são `524c57b75a5122085a994ab9d3f716dc74efd282` de produção e `6760c6c17456a853c8de2c5ffd1b21acdfb8e849` acadêmica.

## O que mudou no contrato

| Aspecto | Schema 1 do laboratório | Schema 2 do laboratório |
|---|---|---|
| Emulação real | O plano legado era descritivo | Agenda de perfis efetivos NetEm v1 |
| Instante | `at_s` | `offset_s` em relação à liberação da demanda |
| Banda | `mbps` com intervalo amplo | `rate_mbps` inteiro de 1 a 100 ou `null` |
| Enlaces | Quatro | Cinco, incluindo `client-origin` |
| Faixas e sentido | Sem semântica de kernel | Mesmo validador da CLI 05.1, com direção, distribuição, fila, duração e seed opcional |

Os históricos são lidos como arquivo. Cenário v1 sem rede continua executável em baseline. A submissão de v1 com eventos retorna erro explícito. Para recriar o ensaio, escolha o sentido e os campos efetivos em um cenário v2. Uma taxa de 50 Mb/s ainda é um limite artificial. O baseline usa atrasos e perdas zerados e `rate_mbps: null`. Tanto `scenario()` quanto as operações manuais chamam `validate_profile()`.

A sondagem de capacidade de `serve --netem` instala PRIO, NetEm e U32 num contêiner sem rede. A CLI testa seed nessa mesma prova quando a sintaxe é reconhecida. O formulário só oferece seed quando a prova confirma suporte. As operações de rede ficam inativas no portal de uso normal.

## Linha do tempo e restauração

1. O Runner confere o projeto Docker, as redes autorizadas, as portas de loopback, os dois upstreams locais e a identidade das interfaces. Auxiliares NetEm usam os namespaces dos endpoints desse mesmo projeto. O portal monta apenas o spool e os artefatos, sem socket Docker ou NET_ADMIN.
2. Preparação, planejamento, aquecimento de D/R e troca dos pools ocorrem em baseline. Se o primeiro evento usa offset zero, o kernel precisa confirmá-lo antes da liberação do gerador e do navegador. A duração desse primeiro perfil conta a partir da liberação.
3. Eventos posteriores são despachados no instante-alvo do relógio monotônico. A duração conta da confirmação. A fila anterior é removida e conferida antes da próxima aplicação. A janela global da rodada limita a agenda. O `network.json` guarda instante solicitado, início, confirmação, duração administrativa, atraso de despacho, tempo em baseline entre restauração e início da próxima aplicação, intervalo total entre confirmações, contadores e fim. A diferença entre esses intervalos pode incluir aplicação parcial em curso. Um evento atrasado pode deslocar-se dentro do orçamento. Um perfil que não cabe ou fica truncado impede o sucesso do tratamento.
4. Em exploração, aplicar um perfil agora ou restaurar baseline descarta as transições ainda programadas. As intervenções entram na trilha e impedem a comparação científica. No modo científico, o plano fica congelado e comandos manuais são recusados. A condição R continua com uma rodada e baseline.
5. Em cancelamento, a demanda é encerrada, a thread de agenda termina, e a fila e o cache são restaurados. Após SIGKILL, use `serve --recover --netem` no mesmo workspace. O Runner valida a identidade antes de retirar as filas da geração interrompida e registra falha na execução. Se a identidade mudou, o executor só encerra seus próprios auxiliares e serviços. Reabra a recuperação sobre o projeto parado para reconciliar o journal antigo.

## Como operar

Com o Debian WSL2, Docker Desktop, Chrome/Node para o piloto de navegador e FFmpeg disponíveis:

~~~bash
NET052=$(mktemp -d /tmp/minicdn-052.XXXXXXXX)
chmod 755 "$NET052"
mkdir "$NET052/fixture"
PYTHONPATH="$PWD/media-manager" timeout -k 10s 7m python3 tests/portal_fixture.py \
  generate "$NET052/fixture" 00000000000000000000000000000052 netem
chmod -R a+rX "$NET052/fixture"
python3 scripts/experiment.py init "$NET052/lab" --fixture "$NET052/fixture"
python3 scripts/experiment.py serve "$NET052/lab" --netem
~~~

Abra [127.0.0.1:8090](http://127.0.0.1:8090), adicione grupos em **Clientes virtuais** e selecione o tratamento em **Laboratório experimental**. Use uma única rodada de exploração quando incluir Streaming. Selecione um grupo pequeno com limite explícito de bytes, conexões e duração. O orçamento de carga virtual é independente do navegador. No piloto, um navegador tocou uma publicação sintética de 64 s, com no máximo 78 s de janela, uma sessão e sem acesso externo. Deixe folga entre eventos para permitir restaurar e instalar filas. Depois de validar o orçamento, exporte o cenário ou execute no Runner.

No segundo terminal, reutilize o workspace:

~~~bash
python3 scripts/experiment.py submit "$NET052/lab" scenarios/experiments/netem-timeline.json --wait
python3 scripts/experiment.py status "$NET052/lab" "$RUN_ID"
python3 scripts/experiment.py export "$NET052/lab" "$RUN_ID" r1 network.json
python3 scripts/experiment.py export "$NET052/lab" "$RUN_ID" r1 controller.json
python3 scripts/experiment.py network "$NET052/lab" "$RUN_ID" apply scenarios/network/rate-5-forward.json
python3 scripts/experiment.py network "$NET052/lab" "$RUN_ID" reset
python3 scripts/experiment.py cancel "$NET052/lab" "$RUN_ID"
~~~

As intervenções manuais usam offset zero e uma duração que caiba na janela restante. As operações de rede retornam recibos de ingresso na fila. O estado e o último instante confirmado no kernel aparecem no painel. Encerre o Runner com Ctrl+C. A operação para os contêineres do workspace e preserva dados e caches. Para recuperar uma execução interrompida:

~~~bash
python3 scripts/experiment.py serve "$NET052/lab" --recover --netem --no-build
~~~

### Reproduzir os pilotos

Use a fixture do procedimento anterior, com o Runner manual já encerrado. Cada estágio usa um workspace novo. Para Chrome no Windows, configure `EXPERIMENT_BROWSER_TMP` com o caminho WSL de um diretório temporário do Windows que o Node nativo possa ler. Use o Chrome instalado e o `node.exe` visível no Debian WSL.

~~~bash
for stage in delivery recovery browser; do
  timeout -k 160s 20m python3 tests/netem_runner.py \
    "$NET052/$stage" "$NET052/fixture" "$NET052/evidence-$stage" "$stage" || break
done
docker ps --filter name=minicdn-experiment --format '{{.Names}}'
docker network inspect minicdn-loadgen-044_lab minicdn-controller-ingress \
  --format '{{.Name}} endpoints={{len .Containers}}'
~~~

Os pilotos executam no máximo dois clientes virtuais nos contrastes por rodada, com teto de 12 MiB, oito requisições por segundo e conexões limitadas ao número de clientes. Os testes TCP usam um fluxo de 2,8 MB por ensaio de entrega. A sessão de navegador tem TTL experimental definido pela janela da rodada e apenas a fixture local. Os artefatos do Runner ficam em `public/runs/ID/`. Para recriar as figuras offline com Matplotlib:

~~~bash
python scripts/netem/plot_integration.py "$NET052/browser/public/runs/$RUN_ID" "$NET052/figuras"
~~~


## Medições e limites

- O gráfico de atraso e banda mostra o **parâmetro confirmado**. A série de latências vem dos diagnósticos reais. A sonda sem cache exercita a ida ao Origin. O HIT fresco evita esse trajeto. O Controller mantém as mesmas políticas e pesos, com dados separados por classe de observação. A classe do navegador e a do gerador trafegam pelo enlace relevante. Saúde de processo e diagnóstico de mídia têm pontos de observação distintos.
- O limite de banda se aplica à fila de saída. A volta para navegador e gerador pode compartilhar uma fila no mesmo servidor. Na ida, cada origem tem sua fila. Os ACKs usam o sentido oposto ao dos dados. O mesmo alvo agregado pode ser dividido entre conexões e consumidores ativos.
- A telemetria do HLS.js conserva startup, primeiro quadro, interrupções, representação, buffer, bitrate apresentado, estimativa do ABR, vazão útil e cache. O export da sessão traz o ID da rodada e seu marco de rede. O Runner guarda até 128 amostras resumidas por sessão. O gráfico de QoE alinha o UTC estimado da ação do Chrome ao UTC do Runner e usa offsets monotônicos dentro de cada processo. A sessão exportada pelo navegador preserva a série completa. A estimativa do ABR e o goodput dos segmentos têm significados próprios. O gerador virtual segue fazendo downloads de qualidade fixa.
- Os hashes distinguem trace/corpus, tratamento de rede solicitado, tratamento verificado e cronologia real. A comparação estrita exige baseline ou perfil estático verificado durante toda a demanda virtual. O contraste de rede é identificado separadamente e exige demanda, cache e distribuição equivalentes. Offload automático fica restrito a runs completos, reconciliados e baseline. Os JSONs de eventos preservam medições incompletas.
- As filas dependem do agendamento deste host. As sondas do Controller mantêm sua janela de observação. Deixe o diagnóstico se estabilizar antes de interpretar seleção. Uma mudança de tratamento pode afetar novas sessões antes de alterar o fluxo de uma sessão já estabelecida. Afinidade e failover seguem as regras anteriores. A 05.2 mede o mecanismo em ensaios curtos. A 05.3 tem protocolo próprio.

## Resultados e gates

### Entrega e cache

A fixture sintética tem 64 s nominais e 133 arquivos, com 49.659.725 bytes. As variantes adaptativas têm bitrates médios de cerca de 0,96, 1,58 e 2,72 Mb/s. O manifesto da evidência inclui hashes de playlists e segmentos. A codificação ocorreu antes dos pilotos.

| Fluxo de entrega | Limite agregado | Vazão TCP útil observada |
|---|---:|---:|
| Edge → cliente | 5 Mb/s | 4,793 Mb/s |
| Origin → Edge | 5 Mb/s | 4,794 Mb/s |
| Origin → cliente direto | 5 Mb/s | 4,794 Mb/s |
| Dois GETs HLS simultâneos pelo Edge | 5 Mb/s na mesma fila | 4,756 Mb/s em conjunto |

A tolerância de confirmação do TCP foi de 4,0 a 5,3 Mb/s. A sonda enviou 2,8 MB úteis por fluxo. Os segmentos HLS corresponderam ao SHA-256 e os contadores aumentaram no sentido selecionado. O ensaio de cliente direto selecionou Origin na exploração e validou o transporte. A classificação de cache C dessa tentativa não se aplica ao caminho direto. O caso bidirecional de ACK mediu 4,793 Mb/s úteis. A fila no sentido cliente → Edge observou 80 pacotes e 6.232 bytes do retorno TCP, incluindo estabelecimento e encerramento. O emissor não registrou retransmissões. O recorte confirma a direção dos ACKs e não estima o efeito de perda ou atraso de ACK sobre outras cargas.

Com 25 ms por sentido em Edge 01-Origin, o primeiro piloto científico C registrou quatro MISS e quatro HIT. A mediana de tempo total foi 83,43 ms em MISS e 2,57 ms em HIT. A condição D aqueceu e conferiu os objetos antes de instalar o perfil. A regressão do protocolo R manteve o baseline e os HITs esperados.

### Agenda e reprodução

O Chrome completou uma reprodução Experimental pelo Edge 01. Foram **978,4 ms** até iniciar, **967,3 ms** até o primeiro quadro e **63,83 s** de reprodução ativa. Os dois marcadores usam eventos distintos. A sessão registrou uma interrupção de **1,25 s** e quatro mudanças efetivas de representação. Começou em 720p, passou por 360p e 480p e terminou em 480p. O Chrome DevTools Protocol observou 39 respostas MISS no Edge indicado. No portal, Resource Timing confirmou 11 transferências pela rede e deixou 28 amostras inconclusivas. O goodput ficou disponível em 11 dos 35 registros de segmentos. O gráfico conserva essas lacunas. O trecho não produziu REVALIDATED. O modo contém o suporte de leitura desse estado, estabelecido nas regressões anteriores. A série registra a evolução temporal. Uma única sessão sob rede local e sem repetição não permite estimar o efeito causal de cada taxa sobre QoE.

Na agenda confirmada, os offsets solicitados de 9 s e 28 s para 1 e 2 Mb/s viraram confirmações em 18,61 s e 38,21 s. O baseline final foi solicitado em 52 s e confirmado em 61,33 s. A condição inicial foi verificada antes de liberar a demanda. Os tempos brutos distinguem restauração, intervalo livre conhecido e tempo de instalação. Um primeiro piloto perdeu o último slot com o corte ligado ao fim nominal do próprio evento. O Runner passou a limitar o atraso pela janela global e a conservar a duração efetiva, e o cenário recebeu folga explícita. As tentativas iniciais do driver Chrome que falharam durante bootstrap ou carregamento do documento foram mantidas.

### Recuperação

SIGINT e SIGTERM deixaram as rodadas canceladas, com rede e cache restaurados. A falha dirigida após instalação parcial deixou o run com estado de falha e o baseline recuperado. O teste SIGKILL confirmou o journal remanescente. `serve --recover --netem` recuperou os namespaces da geração anterior, retirou a fila, reabriu o projeto e marcou o run como interrompido. Os artefatos parciais continuam disponíveis.

### Controller e interface

Com 65 ms por sentido no enlace Cliente-Edge 01, a política Menor Latência atribuiu a sessão do gerador ao Edge 02, que recebeu os cinco GETs registrados. As medianas das leituras do painel da classe gerador foram 132,63 ms no Edge 01 e 127,63 ms no Edge 02, em 20 snapshots com ambas as métricas. Os snapshots podem repetir uma amostra dentro da janela. O limite de 8 requisições por segundo também afeta a espera da sonda do gerador. Esses tempos HTTP não são RTT puro e não provam uma superioridade geral do Edge 02. A decisão arquivada usa a mediana da classe observada. Os algoritmos e pesos não mudaram.

O reteste da interface importou um cenário v2, criou um perfil de 2 Mb/s no sentido de entrega, exportou o JSON e voltou a importá-lo. A página mostrou 28 figuras no resultado da rodada, incluindo condições confirmadas, latência, buffer, bitrate, estimativa ABR, goodput, interrupções e drops. O botão de cancelamento encerrou uma rodada com o perfil ativo e o estado final confirmou restauração de rede e cache. O reteste reaproveitou o resultado HLS arquivado e preservou a primeira tentativa do verificador de formulário.

| Gate | Estado | Evidência |
|---|---|---|
| I01 | PASSOU | API, CLI e interface aceitaram o mesmo schema. Legado não vazio, sobreposição, seed indisponível e edição científica foram recusados. |
| I02 | PASSOU | Aplicação inicial do perfil Edge 01-Origin confirmada nas interfaces autorizadas. Preparação em baseline, portas administrativas locais e checks de saúde preservados. |
| I03 | PASSOU | Quatro etapas verificadas, com confirmação, atraso de instalação, intervalos e restauração arquivados. |
| I04 | PASSOU | Cliente virtual e Chrome transferiram HLS local. Calibração reversa, SHA-256 e contadores confirmaram a direção da fila. |
| I05 | PASSOU | Sondas e decisão real do Controller arquivadas sob atraso no Edge 01. |
| I06 | PASSOU | Export e gráficos mostram séries distintas de parâmetros confirmados, observações e QoE. |
| I07 | PASSOU | Intervenção exploratória, botão de cancelamento, SIGINT, SIGTERM, falha parcial e recuperação após SIGKILL. |
| I08 | PASSOU | Baseline v1, C, D com aquecimento em baseline, R sem emulação e sete testes do portal. |

O inventário final confirmou zero contêineres Docker ativos, zero endpoints nas duas redes de teste inspecionadas e zero processos de ensaio no Debian ou no Windows. Foram encerrados Runner, gerador, Chrome, portal, Controller, Origin, Edges, auxiliares NetEm e sondas temporárias. Os contêineres parados, volumes e evidências foram preservados. Nenhum recurso temporário ficou ativo.

O pacote acadêmico inclui as tentativas parciais, as séries e o inventário. [Evidências 05.2](https://github.com/MHorsford/minicdn-full/tree/main/evidence/phase05/20261129-052-integracao)

## Perguntas para a defesa

**Por que o relógio do Runner inicia a agenda?** Ele marca quando autoriza a demanda. O início efetivo da aplicação e o primeiro quadro têm relógios e eventos próprios. O atraso administrativo fica visível na evidência.

**Por que a vazão de dois consumidores fica abaixo de duas vezes o limite?** As duas conexões usam a mesma fila de saída. Seus bytes competem pelo mesmo limite agregado.

**Uma sonda lenta prova que um HIT ficou lento?** A sonda diagnóstica sem cache depende do Origin. Um HIT pode pular esse caminho, mas continua atravessando o enlace Cliente-Edge.

**Por que conservar o tratamento solicitado e o efetivo?** A intenção diz o que deveria acontecer. As verificações, horários e restauração mostram o tratamento que foi realmente entregue. Essa diferença limita quais rodadas podem ser comparadas.


## Evolução na 05.3

As medições desta página pertencem à 05.2. A campanha seguinte mede o custo de cada etapa, usa troca de taxa em linha quando aplicável e conserva a cronologia efetiva. O protocolo R ganhou um perfil estático restrito no enlace de acesso, com janela de estabilização antes das chegadas. [Campanha e metodologia](network-campaign.md)
