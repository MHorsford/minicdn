# Servidores de cache Nginx

Para usar os Edges com o portal e o Origin da equipe, siga o [manual do integrante](manual-operacional.md). Os comandos deste guia se aplicam ao perfil avulso. Na operação WAN rápida, `edges/15-edge.envsh` pode fixar o endereço do upstream autorizado. Consulte a [configuração privada](instalacao.md#endereços-da-infraestrutura).

## Subir os dois Edges no Debian WSL2

O Compose dos Edges tem projeto, rede e dois volumes próprios. O checkout inclui o `.env.edges`, com parâmetros de cache e o endereço público do Origin HTTPS da VPS. O `.env.edges.example` serve para recompor essa configuração. Use o `.env` principal apenas para o Origin e o Media Manager e mantenha nele as credenciais administrativas.

~~~bash
docker compose --env-file .env.edges -f compose.edges.yml config --quiet
docker compose --env-file .env.edges -f compose.edges.yml up -d --wait
curl -fsS http://127.0.0.1:8081/healthz
curl -fsS http://127.0.0.1:8082/healthz
docker compose --env-file .env.edges -f compose.edges.yml logs -f edge1 edge2
~~~

Repita um GET do mesmo manifesto ou segmento, sem cabeçalhos condicionais, via `127.0.0.1:8081`. Preserve o caminho `/videos/ID/VERSAO/index.m3u8` da mídia. Teste o mesmo caminho em 8082. Manifestos VOD usam nomes relativos de segmentos, então o player continua encaminhando objetos ao mesmo Edge. O cache do manifesto é independente do cache de cada segmento.

`EDGE_CACHE_MODE=disabled` deixa o proxy ativo e desliga o cache. `EDGE_CACHE_LOCK=off` expõe preenchimentos concorrentes em laboratório. `EDGE_CACHE_STALE=resilient` permite usar uma entrada expirada em falhas selecionadas. O padrão `strict` prioriza a validade. Aplique mudanças com `up -d --wait`. Use `stop` para parar mantendo volumes. Os limites são 0,5 CPU, 128 MiB e 32 PIDs por Edge. Os containers locais compartilham o mesmo host e a mesma rede física.

## Usar outro Origin

Crie `.env.edges.local` com o parâmetro que deseja substituir. A URL de upstream consiste em esquema, hostname e porta opcional, com HTTPS para Origins remotos. O segundo arquivo passado com `--env-file` tem precedência. Use `EDGE_PLAYER_ORIGIN` nesse mesmo arquivo se o player estiver em outra origem web.

~~~dotenv
EDGE_UPSTREAM=https://origin-alternativo.example.invalid
~~~

~~~bash
docker compose --env-file .env.edges --env-file .env.edges.local -f compose.edges.yml up -d --wait
~~~

Para usar o Origin local do `compose.yml`, defina `EDGE_UPSTREAM=http://origin` em `.env.edges.local`. Com o Origin local já em execução, salve a configuração de rede abaixo em `~/minicdn-edges.local.yml`. O nome `minicdn_default` corresponde ao projeto Compose padrão do Origin.

~~~yaml
networks:
  default:
    external: true
    name: minicdn_default
~~~

~~~bash
docker compose --env-file .env.edges --env-file .env.edges.local \
  -f compose.edges.yml -f ~/minicdn-edges.local.yml up -d --wait
~~~

O Docker resolve `origin` na rede compartilhada. `EDGE_PLAYER_ORIGIN` continua definindo CORS, e o endereço do Origin continua fazendo parte da chave de cache.

## Aquecer e limpar um cache

~~~bash
python3 scripts/warm-edge.py http://127.0.0.1:8081/videos/ID/VERSAO/index.m3u8
bash scripts/reset-edge-cache.sh edge1 .env.edges --confirm
~~~

Substitua ID e VERSAO pelo caminho autorizado. O aquecimento lê o manifesto e os segmentos relativos sequencialmente, com intervalo, exibindo estado e hash por objeto. O script de limpeza verifica o volume montado e as etiquetas do Compose, para apenas o Edge escolhido, limpa a sua árvore HLS em contêiner auxiliar com rede desligada e volta a subir esse Edge. A autorização explícita está no `--confirm`. Execute em janela sem requisições ao alvo. O cache do outro Edge e a publicação ficam em volumes diferentes.

## Da requisição aos bytes

~~~mermaid
sequenceDiagram
    participant C as Cliente
    participant E as Edge 01
    participant O as Origin
    C->>E: GET segmento
    E->>O: GET mesmo caminho com X-Request-ID
    O-->>E: 200 + Cache-Control
    E-->>C: 200 + MISS
    C->>E: GET mesmo segmento
    E-->>C: 200 + HIT
~~~

| Diretiva ou grupo | Efeito verificável |
|---|---|
| `proxy_cache_path` | Disco em `/var/cache/nginx/hls`, dois níveis de diretórios, 10 MiB de índice em memória, `max_size=1g`, `inactive=24h` por padrão. O gerenciador verifica o tamanho periodicamente. Pode haver excesso transitório. |
| `proxy_cache` e `proxy_cache_key` | Zona `hls` por processo ou `off`. Chave é upstream literal, incluindo esquema e porta, mais URI canônica versionada. Os dois contêineres têm discos separados mesmo com o mesmo nome de zona. |
| Frescor | Vem dos cabeçalhos do Origin. Sem `proxy_cache_valid` subsidiário. `Cache-Control`, `Set-Cookie` e `Vary` continuam processados pelo Nginx. Apenas 200 e validações 304 ficam elegíveis à gravação. 404 e 5xx transitam para o cliente. |
| `proxy_cache_convert_head on` | HEAD compartilha a entrada de GET e retorna sem corpo. Use GET completo quando a evidência exigir os bytes. |
| `proxy_cache_bypass` e `proxy_no_cache` | Range, condicionais ou diretivas de cache do cliente saltam a leitura e a gravação. Assim, 206 não contamina um objeto completo e uma resposta 304 pedida pelo cliente se distingue da revalidação automática. |
| `proxy_cache_revalidate` | Envia ETag ou Last-Modified da entrada vencida quando disponíveis. Um upstream 304 pode produzir 200 com corpo no cliente, rotulado REVALIDATED. Isso ainda consulta o upstream. |
| `proxy_cache_lock` | Coordena preenchimentos concorrentes da mesma chave no mesmo nó. Espera e idade têm 20 s. Exceder a janela admite nova consulta. Os processos dos dois Edges não dividem o lock. |
| `proxy_cache_use_stale` | Referência estrita usa `off`. Modo resiliente admite erro de conexão, timeout e 500/502/503/504. 403 e 404 ficam fora. Esse modo pode ampliar a janela de dados antigos e não define um limite máximo de stale. Uma falha de resolução DNS pode impedir o fallback, como observado ao parar a fixture. A política estrita pressupõe o contrato atual do Origin, sem extensões de stale no Cache-Control. |
| `resolver` e `proxy_ssl_*` | DNS interno do Docker, Host e SNI do destino fixado pelo operador, validação obrigatória do certificado e da cadeia com as CAs da imagem. O proxy não segue redirecionamentos upstream. |

A validade HTTP, a inatividade do objeto e a capacidade do cache são controles distintos. O cache em disco sobrevive ao contêiner. O page cache do SO guarda páginas do disco em memória de acordo com a política do kernel. Para comparar cenários, registre o estado do cache HTTP e as condições do host.

Uma URL versionada permanece estável para aquele conteúdo. Depois da exclusão no Origin, o Edge pode servir uma cópia ainda fresca. A remoção converge com expiração e consulta, ou com limpeza explícita do Edge. A presença de um manifesto em cache não garante segmentos disponíveis nem revogação imediata.

## HTTP, CORS e segurança

Somente GET/HEAD em `/healthz` e nos nomes canônicos de HLS são aceitos. Métodos mutáveis, query strings e, na distribuição, cookies, credenciais e caminhos não canônicos são recusados. O Edge envia uma lista explícita de cabeçalhos e um ID próprio. O upstream vem de configuração do operador. O Edge não publica painel, volumes, arquivos de cache nem endpoint de purge.

O Edge omite o `Origin` no upstream e calcula o CORS para uma origem autorizada no navegador. Preserva as demais variantes no `Vary`, inclui `Origin` quando necessário e evita cabeçalhos CORS duplicados. O Nginx ainda pode separar entradas pela variante recebida. CORS regula leituras do navegador. A mídia distribuída é pública.

## Cabeçalhos e logs

`X-Edge-ID` identifica o nó, `X-Cache-Status` expõe o estado do Nginx e `X-Request-ID` é gerado no Edge e encaminhado para correlação. DISABLED identifica o proxy sem cache, NONE indica ausência de estado de cache e BYPASS identifica reuso contornado. O health indica disponibilidade do Edge, sem consulta upstream e sem evento de mídia.

Cada evento JSON de mídia tem `timestamp_utc_epoch` e `request_time_s` numéricos em segundos, `status` e `body_bytes_sent` numéricos e método, URI, identificadores e estado de cache como texto. Campos upstream são texto com segundos, bytes, códigos ou textos vazios ou `-` quando ausentes. `upstream_bytes_received` inclui dados de transporte HTTP recebidos do upstream, enquanto `upstream_response_length` registra o comprimento da resposta upstream. `body_bytes_sent` exclui os cabeçalhos enviados ao cliente. IDs do Edge e do Origin coincidem somente quando o Origin registrar o cabeçalho propagado. A fixture faz essa correlação. O Origin de produção não é administrado nesta fase. Logs têm driver `local`, 3 arquivos de 10 MiB, sem query ou credenciais no formato.

[Cache HTTP, RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html) · [HLS, RFC 8216](https://www.rfc-editor.org/rfc/rfc8216.html) · [Módulo proxy do Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) · [Variáveis upstream do Nginx](https://nginx.org/en/docs/http/ngx_http_upstream_module.html)

## Reproduzir a validação

No Debian WSL2, confirme que o contexto de Docker aponta para o engine local, que o FFmpeg e o OpenSSL estão disponíveis e que as portas 38080-38083 estão livres. Para usar outra faixa, defina `MINICDN_EDGE_TEST_PORT_BASE` com a primeira de quatro portas consecutivas. O laboratório cria projetos Compose novos, um Origin de teste com HTTP/TLS, um par de chaves TLS descartáveis e um VOD sintético de 8 s. O código da fixture usa atraso por objeto para testar o lock. Nenhuma das falhas depende do estado de um serviço da VPS.

~~~bash
scratch=$(mktemp -d)
python3 -u tests/edges.py "$scratch/labrun"
~~~

O diretório temporário contém chaves TLS descartáveis, mídia e configuração da fixture. Exporte apenas os resultados revisados. Por padrão o laboratório para seus serviços e preserva os volumes. Para repetir, escolha outro diretório de execução com um nome curto em minúsculas e deixe as portas em repouso.

Para revisão de navegador, disponibilize o HLS.js fixado pela imagem do Manager e mantenha a fixture ativa até acabar o teste:

~~~bash
scratch=$(mktemp -d)
docker build -t minicdn-edge-player:local media-manager
docker run --rm --network none --entrypoint cat minicdn-edge-player:local /opt/minicdn/static/hls.min.js > "$scratch/hls.min.js"
python3 -u tests/edges.py "$scratch/browserrun" --hls-js "$scratch/hls.min.js" --leave-running
~~~

No computador onde Playwright e um navegador compatível já estiverem disponíveis, execute `node tests/browser-edges.cjs` com os cinco argumentos impressos na linha `Browser:`. A página da fixture serve apenas ao ensaio funcional. O caminho inclui Origin direto, Edge sem cache e ambos os Edges com cache. Feche a fixture e os Edges após a verificação:

~~~bash
docker compose -p minicdn-e3-browserrun-off -f compose.edges.yml -f "$scratch/browserrun/fixture-network.yml" --env-file "$scratch/browserrun/off.env" stop
docker compose -p minicdn-e3-browserrun-lab -f compose.edges.yml -f tests/compose.edges-test.yml --env-file "$scratch/browserrun/lab.env" stop
~~~

Para o ensaio HTTPS remoto, informe explicitamente um manifesto HLS de teste já autorizado, com até oito segmentos. O programa usa projetos separados, portas 38181/38182, sequência de GET/HEAD e intervalo entre misses. Ele confere hashes e estados e para os Edges quando termina. O servidor remoto permanece fora do controle do teste.

~~~bash
scratch=$(mktemp -d)
python3 -u tests/edges.py "$scratch/httpsrun" --remote-manifest "$MANIFESTO_AUTORIZADO"
~~~

## Objetos de mídia adaptativa

O Edge da 04.2 aceita o master e as rotas `360p|480p|720p/index.m3u8` e `360p|480p|720p/segmentNNNNN.ts` sob a versão. A URI completa já é parte da chave. Um MISS em 360p pode coexistir com um HIT em 480p. Os limites, CORS, headers, verificação TLS e a ausência de coordenação entre caches continuam valendo.

Para validar com um Origin local, use upstream local explícito e cache de laboratório. O helper de aquecimento da 03 continua voltado ao layout fixo. Para verificar um ABR manualmente, faça GET repetido na mesma rota de mídia versionada e observe o cabeçalho X-Cache-Status em cada Edge. [Ensaios locais](validation.md)

## Política de cache do navegador no portal

`EDGE_BROWSER_CACHE=no-store` fornece um cabeçalho downstream que impede armazenamento pelo navegador e conserva TTL, chave e armazenamento interno dos Edges. O padrão `inherit` acompanha o Cache-Control da origem. O Edge expõe Timing-Allow-Origin para a origem configurada e mantém X-Request-ID e X-Cache-Status. O portal usa esses dados e Resource Timing para atribuir respostas de rede ao histórico. [Operação e evidência](portal.md)

## Pool de conexões upstream

O entrypoint separa protocolo, Host, SNI e autoridade da URL de upstream. Em mídia canônica, o template encaminha a URI ao grupo `edge_origin_backend`. A zona compartilhada usa DNS Docker com `resolve`. O pool mantém até oito conexões ociosas por worker por até 15 s. HTTPS conserva verificação de cadeia e de hostname. As entradas existentes de cache conservam a mesma chave por Origin e URI. Um HIT continua sem abrir conexão upstream. Para rollback local, restaure em conjunto os dois arquivos do Edge da revisão anterior e recrie apenas os Edges em uma janela autorizada, preservando os volumes de cache. [Medições comparativas](performance-stability.md#o-custo-de-um-miss)

## Perfil Experimental da 04.7-WAN

O Edge confirma a capacidade em `/_diag/browser-cache` para a origem do portal. O marcador CORS-safelisted em Accept identifica a opção de Fetch `no-store`. O Edge aceita como perfil somente a combinação com a origem habilitada e o par de diretivas de navegador esperado. A resposta marcada é `no-store` downstream e declara o perfil aceito. As validações de Range, condicionais, autorização, paths e query continuam. O cache interno conserva a chave e a política de frescor do upstream. É possível deixar `EDGE_BROWSER_CACHE=inherit` para o modo normal. [Fundamentação e validação](wan-validation.md)
