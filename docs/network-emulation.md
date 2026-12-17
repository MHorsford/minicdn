# Emulação de rede local - 05.1

O kernel aplica as condições de rede no laboratório descartável. A interface de linha de comando e o esquema declarativo também servem de base à [integração com o Runner](network-integration.md). As campanhas local e WAN da Fase 04 permanecem em conjuntos de evidências separados. As revisões de referência são `434b22311643ddb08efa7399766701615b2f4552` de produção e `c83da6fbc65d46239559770f311792faa06c0080` acadêmica.

## Topologia e direção

~~~mermaid
flowchart LR
    Chrome["Navegador / WSL"] -->|Portas de loopback| Entrada["Entrada TCP existente"]
    Cliente["Gerador e sondas"] <-->|Cliente–Edge 01| E1["Edge 01"]
    Cliente <-->|Cliente–Edge 02| E2["Edge 02"]
    Cliente <-->|Cliente–Origin| O["Origin local"]
    Entrada <-->|Enlaces de cliente| E1
    Entrada <-->|Enlaces de cliente| E2
    Entrada <-->|Enlace direto| O
    E1 <-->|Edge 01–Origin| O
    E2 <-->|Edge 02–Origin| O
    Entrada -->|Plano de controle| P["Portal / Controller"]
    Entrada -->|Catálogo| C["Catálogo local"]
~~~

A 05.1 reutiliza o Compose isolado da 04.5. A bridge de dados é interna e tem IPs reservados. A entrada TCP já prevista para o navegador liga uma segunda bridge às portas publicadas somente em loopback. Ela não impõe a degradação nem interpreta HTTP. Gerador, Edges, Origin, catálogo e portal permanecem na bridge interna. As sondas de aplicação do navegador e gerador percorrem o mesmo caminho que seus objetos HLS. A sonda de processo do próprio Controller, o `stub_status` e as requisições de controle e catálogo usam outro par de endpoints. O diagnóstico `/_diag/media` também atravessa o upstream escolhido e evita o cache.

| Papel | Endereço da interface de dados |
|---|---|
| Origin | `10.229.44.2` |
| Edges 01 e 02 | `10.229.44.3` e `10.229.44.4` |
| Catálogo e Controller | `10.229.44.5` e `10.229.44.7` |
| Gerador e entrada TCP | `10.229.44.6` e `10.229.44.8` |

Foi avaliada uma bridge por enlace. Ela tornaria as interfaces de dados explícitas, mas exigiria renumerar os destinos fixos dos consumidores, os endereços de observação e o DNS do upstream, além de reservar cinco novas sub-redes. Uma bridge interna com classificação por par de endpoints atende a 05.1 e preserva esses contratos. A CLI aplica uma geração de perfil por vez. O caso `client-*` contempla gerador e entrada TCP. No sentido reverso, os dois destinos compartilham a fila de saída do servidor. A bridge e os processos do host também compartilham CPU, RAM e disco.

## Como o kernel impõe a condição

Somente a interface interna do endpoint de origem da direção recebe uma disciplina PRIO com handle `510:`. Por padrão todos os tipos de tráfego vão à primeira banda. Filtros IPv4 `u32` por destino exato `/32` encaminham o par selecionado a `510:2`, onde a fila NetEm `511:` configura atraso, jitter, perda e/ou rate. O limite de fila é contado em pacotes pelo kernel. A primeira banda mantém a saída dos demais pares sem as condições artificiais. O baseline tem atraso, jitter e perda zerados e banda nula. Ele não instala fila. O baseline e o reset ficam em `noqueue`. O probe do kernel também verifica TBF. Na calibração de banda, a implementação usa a opção `rate` da própria fila NetEm.

Os perfis usam `forward` do primeiro nome no enlace para o segundo, `reverse` para o caminho inverso e `both` para os dois. Em TCP, SYN, ACK, solicitações e respostas podem estar em sentidos diferentes. Um RTT de sonda com 25 ms de atraso em cada sentido deve aumentar aproximadamente 50 ms. A taxa observada é vazão útil do receptor. A taxa configurada inclui a contabilização de pacotes da fila e depende de agregação, overhead, filas e agendamento. [Manual NetEm do iproute2](https://github.com/iproute2/iproute2/blob/main/man/man8/tc-netem.8) · [Manual PRIO do iproute2](https://kernel.googlesource.com/pub/scm/network/iproute2/iproute2/+/418481002fdc76a3b7caa17dc21b94cf1c4ff1c1/man/man8/tc-prio.8)

## Perfis e tolerâncias

O schema v1 está em `scripts/netem/profile.py` e os exemplos em `scenarios/network/`. Os campos `link`, `direction`, `delay_ms`, `jitter_ms`, `distribution`, `loss_pct`, `rate_mbps`, `queue_packets`, `duration_s`, `offset_s` e `seed` são obrigatórios no JSON. Use `rate_mbps: null` para omitir banda e `seed: null` para o gerador padrão do kernel. A versão `tc` 6.1 do Debian testado recusou a palavra `seed`. Em uma versão compatível, a CLI encaminha o valor inteiro apenas para condições estocásticas. Um parâmetro não aceito pelo kernel ou utilitário provoca rollback. A distribuição `normal` requer jitter positivo e atraso base suficiente. As tolerâncias foram fixadas no script antes da confirmação e também ficam em `tolerances.json`.

As três propostas de faixas são pontos de partida. O planejamento 05 usava RTT adicional de 20/50/150 ms. A fundamentação 04 usava 0/50/100/200 ms **por direção**. A 05.1 usa 25 ms por direção para confirmar o alvo comum de +50 ms de RTT e 40 ms de base com jitter normal de 10 ms para reduzir truncamento perto de zero. Os demais fatores são calibrados isoladamente em 5 Mb/s e 1% de perda. A diferença de baseline do perfil de jitter usa a base adicional documentada. Os outros níveis ficam disponíveis pelo schema, sujeitos a nova calibração.

| Medida | Método | Tolerância de confirmação |
|---|---|---|
| RTT | Mediana de nove ICMPs antes, durante e após reset em seis caminhos | Alvo 50 ± 8 ms, controles e reset com diferença absoluta de até 6 ms |
| Banda | Um fluxo TCP unidirecional com 2,8 MB úteis, intervalo de leitura no receptor e `TCP_INFO` no emissor | 4,0 a 5,3 Mb/s com rate de 5 Mb/s. Baseline acima de 6 Mb/s |
| Jitter | Desvio-padrão amostral de atraso unidirecional UDP em 250 datagramas úteis de 256 bytes, timestamps monotônicos e kernel e offsets dos relógios verificados | 5 a 15 ms para jitter normal de 10 ms e mediana de 32 a 48 ms para base de 40 ms |
| Perda | IDs UDP repetíveis em 2.500 datagramas, com controle baseline, drops de `tc -s qdisc` e perdas no receptor reportados separadamente | 0,35% a 1,65% para alvo de 1%. Faixa próxima de três desvios binomiais com n=2.500 |

A ferramenta TCP/UDP do projeto substitui iperf3 neste ensaio para evitar instalação de utilitários adicionais no host. O receptor calcula vazão útil pela carga da aplicação. O JSON da fila fornece contagens de bytes e pacotes com fronteira própria. A diferença não é uma medida exata de overhead físico, dada a agregação do kernel. No jitter, o atraso inclui a espera de envio, recepção e agendamento entre as aplicações. A calibração usa relógio partilhado no mesmo kernel WSL2, sem depender de sincronização pela rede. A métrica de variação não se confunde com RTT nem equivale a jitter RTP. Retransmissão recupera bytes perdidos e não demonstra perda de quadro de vídeo. [RFC 5481](https://www.rfc-editor.org/rfc/rfc5481.html)

## Operação e recuperação

Execute no Debian WSL2 com Docker Desktop local, Python 3, iproute2 e iputils-ping. Os binários e bibliotecas já instalados no Debian são copiados para uma montagem somente leitura do auxiliar. A imagem Python é fixada por digest. As portas 8090, 47080, 47089, 47181 e 47182 e as duas bridges devem estar livres. Nenhum destino externo é aceito pelo perfil.

~~~bash
timeout -k 8s 45s tests/probe-netem-kernel.sh
NETEM_WORK=$(mktemp -d /tmp/minicdn-netem.XXXXXXXX)
FIXTURE_HLS=$(mktemp -d /tmp/minicdn-fixture.XXXXXXXX)
chmod 755 "$FIXTURE_HLS"
PYTHONPATH="$PWD/media-manager" timeout -k 10s 180s python3 tests/portal_fixture.py \
  generate "$FIXTURE_HLS" 00000000000000000000000000000044
python3 scripts/netem/lab.py "$NETEM_WORK" start "$FIXTURE_HLS"
python3 scripts/netem/lab.py "$NETEM_WORK" status
~~~

Aplique em primeiro plano em outro terminal usando o mesmo workspace. Durante a duração, consulte `status` ou `verify` no primeiro terminal. O offset começa na chamada do operador. A duração começa após a confirmação da configuração no kernel. O custo administrativo de instalar o perfil é registrado separadamente da janela de aplicação. Uma segunda aplicação concorrente é recusada.

~~~bash
python3 scripts/netem/lab.py "$NETEM_WORK" apply scenarios/network/delay-25-both.json
python3 scripts/netem/lab.py "$NETEM_WORK" verify
python3 scripts/netem/lab.py "$NETEM_WORK" reset
python3 scripts/netem/lab.py "$NETEM_WORK" stop
~~~

A CLI aceita somente papéis e destinos reservados. Confere rótulo do projeto, identidade do contêiner auxiliar, namespace igual ao endpoint, rede, MAC, IPv4 e índice da interface. Apenas os auxiliares recebem NET_ADMIN. NET_RAW permite executar ICMP no laboratório. Nenhum serviço usa `privileged`, rede do host, socket Docker dentro de contêiner ou execução via API. Cada auxiliar executa somente durante o laboratório e tem limite local de vida. [Publicação de portas em loopback no Docker](https://docs.docker.com/engine/network/port-publishing/)

`profile.json` é persistido antes da primeira mudança. O estado inclui o processo executor e o prazo esperado. Após SIGKILL, `status` permite identificar uma fila cujo executor não está mais ativo. `events.jsonl` registra pedido, identidade das interfaces, horário, classes, parâmetros e contadores de `tc -s`. `verify` compara os filtros e parâmetros observáveis no kernel. `reset` é idempotente e só retira a fila de handle e tipo esperados na interface registrada. `apply` restaura no término, em falha parcial, SIGINT, SIGTERM e SIGHUP. Após SIGKILL, preserve o workspace, use `status`, `reset` e `verify`. Se um endpoint foi recriado e a identidade mudou, use `stop` no mesmo workspace. Ele encerra os contêineres identificados pelo projeto e mantém o journal para a análise de divergência. O namespace descartado perde suas filas. Inicie outro workspace para uma nova geração. As redes externas reutilizáveis, volumes de cache de laboratório e evidências são preservados.

Para repetir os ensaios completos da 05.1, use um workspace novo e a mesma fixture com o roteiro abaixo. A confirmação da 05.1 não executa a campanha da 04.7.

~~~bash
NETEM_TEST=$(mktemp -d /tmp/minicdn-netem.XXXXXXXX)
timeout -k 65s 26m tests/run-netem-051.sh "$NETEM_TEST" "$FIXTURE_HLS"
python scripts/netem/plot.py "$NETEM_TEST/calibration/summary.json" "$NETEM_TEST/figures"
~~~

Com Chrome e Node disponíveis, um teste curto pode ser rodado enquanto o laboratório manual está ativo e sem outro perfil. Configure `EXPERIMENT_NODE` e `EXPERIMENT_CHROME` se estiverem fora dos locais detectados no Windows. Após o smoke, encerre o laboratório com a CLI.

~~~bash
timeout -k 18s 95s python3 tests/netem_browser.py "$NETEM_WORK" "$NETEM_WORK/browser"
python3 scripts/netem/lab.py "$NETEM_WORK" stop
~~~

## Resultados observados

A estação executou Debian 12 em WSL2, com Docker Desktop 4.100.1, Engine 29.9.3 e Compose v5.7.1. O kernel observado tanto no Docker quanto no contêiner foi `6.18.58.1-microsoft-standard-WSL2`. O Docker disponibilizou quatro CPUs lógicas e cerca de 4,8 GiB de RAM. A inspeção confirmou iproute2 6.1.0 e iputils-ping 20221126. O contêiner de prova usou somente loopback e capacidades NET_ADMIN e NET_RAW. A fila NetEm acrescentou 25 ms a cada passagem e o RTT médio foi 50,16 ms com o perfil e 2,99 ms antes, incluindo uma primeira sonda de 8,84 ms. TBF a 5 Mb/s e criação/remoção de veth foram exercitados no mesmo namespace. A saída final voltou a `noqueue`.

| Tratamento | Alvo | Observado |
|---|---:|---:|
| Cliente-Edge 01, ambos os sentidos | +50 ms de RTT | **+50,186 ms** |
| Edge 01-Origin, ambos os sentidos | +50 ms de RTT | **+50,198 ms** |
| Banda Cliente → Edge 01 | 5 Mb/s | **4,805 Mb/s** úteis de TCP |
| Jitter Cliente → Edge 01 | 10 ms | **10,266 ms** de desvio-padrão, mediana de atraso **40,181 ms** |
| Perda Cliente → Edge 01 | 1% | **27 de 2.500 datagramas ausentes (1,08%)** |

Os contrastes de RTT em caminhos de controle durante a degradação ficaram entre −0,029 e +0,049 ms. Após reset, a maior diferença absoluta foi 0,024 ms. Portal, catálogo e Media Manager isolado responderam 200 antes, durante e depois. A vazão TCP de baseline foi 2.084,01 Mb/s numa transferência curta dentro do mesmo host. Essa observação serve para verificar margem para o limite de 5 Mb/s. O emissor registrou zero retransmissões no teste de banda. A perda UDP no baseline foi 0 de 2.500. A fila contou 28 drops no teste de perda, um a mais que os 27 datagramas úteis ausentes. O contador de fila abrange também os marcadores de encerramento e o restante do tráfego selecionado durante a janela.

Os manifestos e segmentos servidos pelo Origin e ambos os Edges coincidiram com SHA-256 da fixture. Ambos os Edges passaram de MISS para HIT com CORS e marcador Experimental válidos. Ao degradar Edge 01-Origin, o mesmo segmento levou 339,17 ms em MISS e 7,18 ms em HIT na observação dirigida. Um segundo MISS de outro objeto levou 140,91 ms. A configuração efetiva manteve keepalive e foram observados sockets upstream comuns entre os dois MISS. O tempo do primeiro pedido também pode incluir abertura de conexão e leitura inicial, e a amostra não estima um efeito médio de cache. O gerador em rota automática cancelou após registrar uma requisição, com zero clientes ativos e execução finalizada. O Controller registrou sondas do gerador nos dois Edges. O diagnóstico por loopback aumentou de 5,92 para 110,73 ms no Edge 01 sob a condição Cliente-Edge 01. O diagnóstico no Edge 02 permaneceu na faixa de poucos milissegundos.

Os Edges usaram `http://origin` tanto para HLS quanto para o diagnóstico. Origin, Edges e gerador estavam na bridge interna, sem rota default. As únicas portas publicadas pertenciam à entrada TCP de loopback. O Media Manager descartável foi validado em seu próprio loopback, sem rede Docker.

Na prova de recuperação, SIGINT e SIGTERM retiraram as filas. Após SIGKILL, o journal permaneceu e `reset` restaurou as interfaces. Falha injetada após aplicação parcial também foi revertida. As verificações recusaram mudança concorrente, enlace inválido e fila preexistente. O reinício do auxiliar preservou o namespace de dados e a fila continuou identificável até a restauração. O reset repetido não mudou estado.

O primeiro piloto de filtros falhou porque o utilitário omitia o zero inicial ao imprimir um IP hexadecimal. A comparação foi corrigida para valores numéricos e o rollback do piloto foi preservado. A primeira coleta de transporte verificava igualdade do identificador do namespace de tempo. Os contêineres apresentaram IDs distintos. Repetimos somente UDP, validando boot comum e offsets monotônicos idênticos antes e depois. Os RTTs, a vazão TCP e as respostas válidas do primeiro ensaio foram mantidos. O estudo é uma calibração no host atual com tráfego curto. Nenhuma conclusão de QoE ou capacidade de Internet decorre dessas medições.

O Chrome reproduziu HLS fixo em 640 × 360 pelo Edge 01 sob o perfil Cliente-Edge 01. O JSON confirmou modo Experimental, CORS e quatro respostas de mídia em MISS, sem BYPASS ou cache do navegador. As sondas reais registradas pelo Controller indicaram 109,30 ms no Edge 01 e 7,50 ms no Edge 02 nesta observação. As requisições HTTP capturadas usaram somente as origens de loopback previstas. A tentativa inicial do verificador de URLs foi preservada. O ajuste passou a distinguir recursos locais do navegador, como URLs `data:`, das requisições HTTP.

O inventário de encerramento registrou as duas bridges sem endpoints do laboratório e nenhum contêiner de teste ativo. Cada etapa parou os contêineres e auxiliares ao terminar. O Chrome, Node e as sondas tiveram prazos e encerramento verificado. As duas redes reutilizáveis, os contêineres parados, os volumes, logs e a fixture sintética ficam disponíveis para reproduzir e auditar o ensaio. A amostra pontual do Docker no ensaio registrou o portal em 90,7 MiB e o gerador em 35,23 MiB. Esses valores não medem o pico de CPU ou RAM. A VPS, o cache definitivo e as evidências WAN anteriores ficaram fora da execução.

[Evidências, dados brutos, tabelas e gráficos no repositório acadêmico](https://github.com/MHorsford/minicdn-full/tree/main/evidence/phase05/20261129-051-netem)

## Perguntas para a defesa

**Por que o efeito de 25 ms pode aparecer como 50 ms no RTT?** A sonda vai e volta. Quando o atraso é aplicado em ambas as saídas, ela atravessa duas filas.

**Por que degradar o enlace Edge-Origin pode afetar mais MISS do que HIT?** MISS consulta o Origin. HIT pode ser respondido pelo Edge sem percorrer o trecho degradado. O atraso Cliente-Edge afeta os dois casos.

**Por que medir perda em UDP?** Os números de sequência permitem confrontar datagramas enviados e recebidos com os drops da fila. O TCP pode retransmitir e entregar todos os bytes mesmo quando houve descarte de pacotes.

**Quando é necessário trocar de ambiente?** Se o probe não instalar NetEm e demonstrar o efeito no RTT, a alternativa é uma VM Linux isolada com suporte a NetEm, PRIO e U32 verificado. Ela deve repetir os mesmos controles antes de uma campanha. Os nomes e endereços do laboratório continuam reservados no ambiente escolhido.


## Integração com o laboratório na 05.2

Para programar eventos e coletar resultados junto à telemetria, use o mesmo Experiment Runner com `--netem`. A CLI independente acima permanece útil para reproduzir a calibração da 05.1. [Agenda e recuperação no Runner](network-integration.md)


## Troca de taxa e campanha 05.3

O Runner pode alterar em linha perfis temporais adjacentes que diferem apenas na taxa e nos campos de agenda. A operação verifica previamente topologia, identidade, geração e filtros. O journal conserva os dados da geração antes do comando, e os contadores anteriores ficam arquivados. O tempo observado de instalação e verificação depende do host. [Medições e uso](network-campaign.md)
