# Validação moderada no Origin WAN — 04.7-WAN

A validação usa o Origin remoto existente e Edges exclusivos no Debian WSL2. As referências são a versão de produção `ef23055d4d3c211a10ce892260c7e27dd4b20b63` e a versão acadêmica `cb844136fd5ddfcf17ce725418c473b50d799d38`. Os resultados locais da 04.7 formam um bloco separado.

## Observações exploratórias do operador

O operador relatou startup de 307,5 ms e download mediano pela rede de 593 ms no Origin direto. No Edge 01, observou startup de 272,7 ms e mediana de 30,7 ms para HIT. Em 19 segmentos idênticos, as medianas foram 692,5 ms pelo Origin e 25 ms pelo Edge. A sessão do Edge registrou 28 HITs confirmados, um REVALIDATED, zero MISS confirmados e duas requisições inconclusivas. As duas reproduções permaneceram em 720p, sem interrupções. O modo normal permitiu interferência do cache do navegador no Origin. Os JSONs originais dessas sessões não foram fornecidos nem encontrados nos repositórios. Este registro é um relato do operador e fica fora das estimativas controladas abaixo.

## Modo de reprodução no portal

**Experimental** é o padrão em Streaming. No modo **Normal**, o navegador usa o cache HTTP conforme a política da fonte. No Experimental, o loader usa Fetch com `cache: "no-store"` e credenciais omitidas. Isso evita recuperação de objetos de sessões anteriores, inclusive os armazenados por uma sessão normal. No Origin direto a política é aplicada no cliente. CORS e TAO ainda precisam estar presentes para a transferência e a classificação de Resource Timing.

Em um Edge, a sessão só inicia após o GET local a `/_diag/browser-cache` confirmar `experimental-v1`. O loader usa um valor CORS-safelisted de `Accept` que identifica o perfil. O Fetch acrescenta `Cache-Control: no-cache` e `Pragma: no-cache`. Para a combinação exata do marcador, dos dois cabeçalhos e da origem cadastrada, o Edge normaliza esses dois campos na decisão do proxy cache. O cabeçalho de resposta confirma a política e `Cache-Control: no-store` vale para o navegador. Range, condicionais, autenticação, caminhos e as demais regras continuam passando pelas guardas anteriores. O pin do upstream, a cache key, Vary interno, TTL, cache lock e revalidação continuam independentes da política downstream.

O Edge emite `Vary: Origin, Accept` downstream quando aplicável. O loader experimental verifica o marcador, o `no-store` e a ausência de BYPASS a cada resposta. Uma fonte incompatível fica indisponível em Experimental e pode ser usada após selecionar Normal. A interface trava o seletor durante a reprodução e informa que uma nova sessão aplica a mudança. O JSON registra `browser_cache_mode_requested`, `browser_cache_mode` e `browser_cache_policy`. Se a fonte deixar de confirmar a política, o modo efetivo fica nulo e a sessão termina com erro. A seleção de servidor e a qualidade ABR são controles independentes.

O Chrome local validou 10 sessões em uma mesma aba com o portal de uso normal. O Origin e ambos os Edges transferiram objetos novamente ao passar de Normal para Experimental, com novos IDs. Cada Edge forneceu uma sequência MISS e depois HIT com o modo Experimental. O conjunto verificou ausência de BYPASS, cache downstream `no-store`, Vary, sinalização do modo e fonte sem capacidade. O ensaio complementar com TLS local verificou a revalidação marcada com resposta 200 ao cliente e 304 no Origin. Range continuou com BYPASS intencional. Requisições sem marcador com diretiva no-cache continuaram em BYPASS. Um marcador incompleto recebeu 400. A configuração mantida da VPS permite controle do cache HTTP do navegador no Origin direto por Fetch, conforme os cabeçalhos públicos verificados no ensaio. Atualize os Edges locais para habilitar Experimental nessas fontes e preserve os volumes.

[Padrão Fetch](https://fetch.spec.whatwg.org/#http-network-or-cache-fetch)

## Protocolo aplicado na WAN

A inspeção SSH foi somente leitura com a chave do host ED25519 previamente fixada. Foram consultados a revisão, o destino do link ativo, os recursos e a presença de processos FFmpeg. Os logs do vhost não estavam legíveis pela conta usada. A comparação usou a publicação sintética anteriormente autorizada, conferida pelo catálogo e manifesto. O TLS foi verificado pelo cliente direto e pelo proxy. Cada bloco usa dois segmentos da mesma representação e compara SHA-256 e bytes.

A mede HTTPS direto. B mede o proxy Edge atual com cache desabilitado. B anterior repete B com a configuração anterior ao pool, extraída da revisão `fd4bf46`. C usa objetos distintos em um cache experimental inicialmente vazio e D repete imediatamente os mesmos objetos como HIT. O arranjo alterna a ordem de A e B nos blocos e conserva a precedência de C para D. A estratégia utiliza um worker por Edge e encerra o pool ao trocar de grupo, com verificação de sockets elegíveis no namespace. Para identificar reutilização, `scripts/wan/tcp_observer.py` observa SYN e contagens de bytes de payload TCP por conexão, sem salvar conteúdo de pacotes. O analisador liga as janelas UTC às linhas de acesso e aos IDs declarados pelos Edges. As contagens TCP incluem overhead e eventual retransmissão. Os bytes de orçamento contam corpos HTTP.

Cada GET/HEAD é sequencial, com limite de 4 s e sem novas tentativas automáticas. O limite de bytes usa os corpos lidos pelo cliente e uma reserva conservadora para corpos upstream. HEAD tem corpo zero. A janela global começa no primeiro pedido, e uma retomada inclui a primeira tentativa na mesma contabilidade. Os limites são 48 pedidos, 120 MiB e 12 min. O ensaio WAN HTTP não inicia Chrome. A reprodução experimental adicional exige orçamento separado.

## Resultados da comparação WAN

A inspeção em 29/11/2026 encontrou a revisão `40f3ba6fd8272bdc6195d01e5fdfc6843d7dde26` ativa, Nginx externo 1.26.3, 1 vCPU, 3.920 MiB de RAM, 2.047 MiB de swap e cerca de 41,5 GiB livres. Não houve FFmpeg ativo nas inspeções que precederam e sucederam os ensaios. O cliente HTTPS direto negociou TLS 1.3 e ALPN HTTP/1.1. Os Edges usaram HTTP/1.1 em loopback e HTTP/1.1 upstream, com SNI e verificação de cadeia ativos. A configuração atual resolve DNS no Docker com validade de 30 s e IPv4, usa `keepalive 8 local` por worker e limita o tempo ocioso a 15 s. A anterior resolve DNS dinamicamente no bloco de localização e abre a conexão por pedido. A versão TLS e a negociação de tickets no trecho Edge–Origin não foram medidas separadamente.

Foram medidos dois blocos pareados com quatro dos cinco segmentos da publicação autorizada. O catálogo classifica a publicação sintética como fixa com perfil nominal 720p, dimensões efetivas 640 × 360 sem ampliação e segmentos alvo de 2 s. Os corpos preservaram SHA-256 e número de bytes em todos os caminhos. Os valores são medianas de quatro transferências por condição. TTFB é o intervalo até o primeiro byte do corpo no cliente, enquanto goodput do corpo divide seus bits pelo intervalo do primeiro byte até o fim da leitura.

| Condição | n | TTFB (ms) | Tempo total (ms) | Goodput do corpo (Mb/s) |
|---|---:|---:|---:|---:|
| A · Origin direto | 4 | 361,45 | 791,25 | 15,28 |
| B · Edge atual sem cache | 4 | 404,81 | 924,03 | 12,07 |
| B anterior · Edge sem cache | 4 | 577,33 | 1.285,01 | 8,22 |
| C · Edge frio, MISS | 4 | 371,16 | 1.016,92 | 9,03 |
| D · Edge aquecido, HIT | 4 | 2,23 | 7,09 | 1.241,83 |

Na mediana de B, a configuração atual reduziu o tempo total em 28,1% em relação à anterior. O segundo pedido dos pares B atual e C registrou `upstream_connect_time` de 0 ms. Na versão anterior, os dois pedidos dos pares registraram cerca de 283–284 ms de conexão. C ficou cerca de 226 ms acima de A no tempo total mediano. O passo a mais de proxy, o preenchimento do cache e a espera na rede podem contribuir. O ensaio não isolou o custo de disco, buffering, DNS ou cache lock. O goodput de D caracteriza uma transferência local curta. No Origin, as respostas de manifesto e segmentos autorizaram a origem web do portal por CORS e TAO. O smoke de cabeçalhos Experimental sobre HIT remoto confirmou o marcador e o `no-store` downstream.

### Confirmação independente da conexão

A captura do comparativo inicial não registrou os pacotes e foi mantida como tentativa. A confirmação dirigida usou os mesmos dois segmentos do primeiro bloco, seis GETs e captura corrigida. Nos dois pares atuais, um em B e outro em C, houve **um SYN de saída por par**, tráfego cifrado bidirecional no mesmo fluxo nos dois pedidos e a mesma identificação do socket Linux em estado estabelecido após cada resposta. Na versão anterior houve **dois SYNs de saída**, dois fluxos e nenhum socket upstream estabelecido após as respostas. Na confirmação, os tempos de conexão do primeiro para o segundo pedido foram 283→0 ms em B, 289→0 ms em C e 293→299 ms em B anterior. A comparação usa `upstream_header_time`, `upstream_response_time` e `request_time` nos dados brutos para distinguir conexão, cabeçalhos, transferência upstream e processamento total no proxy. O tráfego e os sockets confirmam reutilização da mesma conexão TCP/TLS. A reutilização de tickets em novos handshakes é uma questão separada.

### Orçamento e limitações

Ao todo foram 39 tentativas contabilizadas, 38 respostas HTTP 200 e uma tentativa local do catálogo sem resposta HTTP registrada. O cliente inicial manteve a resposta de `/healthz` aberta após ler seu corpo e abortou com `ResponseNotReady`. O cliente corrigido fecha a resposta consumida antes de reutilizar a conexão. A retomada explícita preservou o orçamento e a janela da tentativa inicial. O intervalo mínimo entre inícios de pedidos foi 2,050 s, a janela do primeiro pedido ao fim do último foi 5 min 45 s e os corpos recebidos pelo cliente somaram 20.871.891 bytes. A contagem conservadora, incluindo reserva de transferência upstream, ficou em **32,96 MiB**. Houve zero retries automáticos, 429 ou 5xx.

- D teve quatro HITs e nenhuma consulta upstream registrada nesses pedidos pelo Edge. O aquecimento observável corresponde a C. Os logs do Origin ficaram indisponíveis para a conta SSH autorizada e o `X-Request-ID` remoto não estava presente nas respostas inspecionadas. O offload exato do Origin fica indisponível. Os relógios do Origin e da estação também não foram reconciliados. [Operação remota e proposta de correlação](deployment-vps.md)
- O TTL observado no Origin foi de 3.600 s, acima da janela de 12 min. A WAN não produziu REVALIDATED. O caso controlado em HTTPS local observou 304 upstream e 200 REVALIDATED ao cliente, com integridade preservada.
- O Chrome foi usado localmente. A captura WAN contém transferências HTTP, que permitem descrever QoS. Para medir startup, rebuffering e ABR reais pela WAN é necessário um ensaio de navegador com orçamento próprio.
- Os dois blocos usaram um consumidor, objetos equivalentes, um worker por Edge, cotas de 0,5 CPU e 128 MiB por proxy e rede sem emulação. São poucas amostras dependentes por par. Não foram estimados intervalos de confiança ou p95/p99. A estação, os Edges e o cliente dividem o host. A VPS, o enlace, os protocolos disponíveis, a carga e o momento variam em relação ao laboratório e aos relatos do operador. A evidência sustenta o mecanismo de reutilização observado e o benefício no caminho B desse ensaio. O primeiro MISS de um pool vazio ainda abre uma conexão.

### Encerramento

Foram usados três Edges e três capturadores temporários por tentativa WAN. Os contêineres foram parados, com evidências e volumes experimentais preservados. Os serviços de Origin, Edges e portal do ensaio local, o Chrome, o cliente Node e os recursos do ensaio HTTPS local foram encerrados. As redes de ensaio ficaram sem endpoints, sem alterações em serviços definitivos ou configurações da VPS. Os capturadores anteriores precisaram do encerramento forçado do Docker após 2 s. Um teste isolado posterior, sem rede, confirmou saída pelo novo tratamento de SIGTERM com código 0.

Os dados brutos sanitizados, as tabelas e as figuras PNG, SVG e PDF estão em `evidence/phase04/20261129-047-wan/` no repositório acadêmico.

## Reprodução e operação

Antes do ensaio obtenha autorização para exatamente um Origin e uma publicação. Use um workspace novo, confirme que a rede `minicdn-controller-ingress` está livre e que o host do usuário não tem transcodificação ativa. Substitua o hostname e o caminho somente em configuração local. Guarde o diretório de testes temporários junto da hora inicial e da revisão.

~~~sh
ROOTWAN=$(mktemp -d /tmp/minicdn-wan.XXXXXXXX)
chmod 700 "$ROOTWAN"
# UPSTREAM e PLAYLIST são a origem HTTPS e o manifesto canônico previamente autorizados.
timeout -k 45s 14m python3 scripts/wan/experiment.py "$UPSTREAM" "$PLAYLIST" "$ROOTWAN/wan"
python3 scripts/wan/analyze.py "$ROOTWAN/wan" "$ROOTWAN/tables"
# Use um Python com Matplotlib para renderizar as tabelas já calculadas.
python scripts/wan/plot.py "$ROOTWAN/tables" "$ROOTWAN/figures"
~~~

Se a execução abortar, conserve seu índice original. `--prior "$ROOTWAN/wan"` admite uma retomada explícita em diretório irmão enquanto houver saldo e tempo na autorização original. O analisador mantém os dados originais identificáveis. O comando `tests/run-playback-modes.sh` cobre o seletor em Chrome local. Ele espera a localização de uma fixture sintética, diretório novo para evidências e rede de ensaio anterior sem endpoints, além de `EXPERIMENT_NODE`, `EXPERIMENT_CHROME` e, no WSL com executáveis Windows, `EXPERIMENT_BROWSER_TMP`.

Em ambos os casos, interromper com SIGTERM ou Ctrl+C fecha o processo previsivelmente. Os projetos de teste param, guardam logs e preservam volumes. A infraestrutura definitiva não participa da limpeza.

## Perguntas para a defesa

**Por que connect time igual a zero é insuficiente?** O tempo tem resolução limitada e descreve a medição da etapa no Nginx. Para atribuir reuso, verifique que a segunda troca de dados ocorreu no mesmo fluxo TCP com tráfego cifrado de ida e volta e sem novo SYN.

**Por que desabilitar o cache HTTP do navegador sem desabilitar o cache do Edge?** São dois armazenamentos em fronteiras diferentes. A sessão chega ao Edge e mede seu estado mesmo quando o objeto já foi transferido em outra sessão.

**O que distingue bytes observados do offload do Origin?** Logs do Edge mostram resposta e sua própria consulta upstream. Um offload exato do Origin exige logs de entrada reconciliados, com a mesma janela e os grupos de demanda separados. [Protocolo](benchmark-remote-protocol.md)
