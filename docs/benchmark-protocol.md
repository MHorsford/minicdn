# Protocolo da campanha local (04.7)

O arquivo `protocol.json`, fechado após o piloto, é a especificação executável. Seu SHA-256, o corpus e os hashes do código ficam junto aos dados. A [avaliação de desempenho](performance-stability.md) da versão 04.6.1 fornece a linha de base. Os resultados dos pilotos anteriores documentam a evolução do sistema.

## Perguntas e hipóteses

1. O proxy acrescenta custo quando precisa consultar o Origin? Compare A/B com os mesmos objetos e horários. Meça o tempo até o primeiro byte útil e até completar o corpo.
2. Em que medida o cache reduz tráfego do Origin e altera a latência de cauda? Compare B/C/D mantendo distribuição. Espera-se que compartilhamento do cache já beneficie C conforme os clientes repetem objetos. Em D, teste a ausência de consultas de demanda e registre o custo inicial que permite esse resultado.
3. Como as cinco políticas escolhem Edge sob carga desigual? Compare decisões automáticas e mantenha a carga dirigida equivalente dentro de cada bloco. A distribuição pode mudar sem vantagem de latência relevante numa bridge de baixa latência.
4. Há diferença observável em startup e interrupções no navegador? Reproduza o mesmo VOD pelo Chrome em A/B/C/D. Use mídia ABR da mesma fonte para validação funcional separada.

## Variáveis, controles e unidade

Os tratamentos são presença do proxy, estado inicial do cache, quantidade de clientes ou política de seleção, conforme o bloco. Os desfechos são tempo de resposta, tráfego, integridade, erros, recursos, decisões e indicadores do portal. A unidade experimental é uma **execução inteira**, com um run ID e uma zona definida. Uma requisição é uma observação dependente dentro dessa execução.

A campanha usa Debian WSL2, bridge Docker interna, mesmo Origin, mesmo par de Edges, HTTP/1.1 local, cotas constantes e nenhuma emulação. O controlador conhece apenas serviços locais autorizados. O ambiente definitivo fica fora do Compose de ensaio. Arquive as versões, as portas, as cotas, a topologia e a configuração Nginx efetiva. Hashes distinguem alterações do laboratório da configuração da 04.6.1. A ausência de TLS no caminho HTTP principal é explícita. A evidência HTTPS da 04.6.1 serve ao mecanismo da otimização, sem entrar nas estatísticas da 04.7.

Corpus autoral sintético de três sinais com movimento distinto, H.264/AAC, 1280 × 720 fixos e dois segmentos de seis segundos por mídia. A variante ABR compartilha a fonte intermediária. O gerador cria, mede e calcula os hashes antes da campanha. Os arquivos de mídia ficam fora do Git. A duração de 12 s substitui a referência de 180 s para sustentar cinco repetições por condição e reduzir tempo de transcodificação, aquecimento e armazenamento. O estudo mede VOD curto em host compartilhado.

## Matriz e fases

| Bloco | Desenho | Estado medido |
|---|---|---|
| Cache HTTP | A/B/C/D × 1/5/10 × cinco repetições independentes | 60 runs de uma rodada. A ordem dos blocos e das quatro condições é sorteada com seed 470471. Dentro de cada bloco o trace é idêntico. |
| Roteamento HTTP | Random, RR, Least Latency, Least Load e Adaptive × três repetições | Seis sessões dirigidas ao Edge 01, depois quatro automáticas no instante planejado +1 s. Mesma versão e representação fixa. Cache integralmente aquecido em ambos os nós. Controller começa uma nova geração a cada run. |
| QoE real | A/B/C/D × três sessões mais uma ABR funcional | Chrome com perfil descartável por sessão. VOD fixo intermediário a cada comparação, Edge 01 em B/C/D, Edge 02 no controle funcional ABR. Sem carga Python concorrente. |

Para A/B/C/D, cada cliente pede uma playlist e dois segmentos. O modo ritmado usa EXTINF e relógio monotônico. O prefetch de cinco segundos coloca a segunda requisição de segmento em aproximadamente um segundo após a primeira. Em R, o prefetch é um segundo para manter a primeira coorte em sessão quando chegam os automáticos. Em B/C/D a colocação fixa alterna Edges. Com um cliente, usa Edge 01. A rotação de mídias é função do par cliente/repetição e é preservada nas condições de cada bloco. A inferência de efeito do cache é pareada. Para comparar escalas, explicite que a mistura de mídias pode mudar com o número de clientes.

A sequência de cada run é pré-verificação, geração do trace congelado, verificação do corpus, preparo do cache, demanda e restauração. B usa proxy cache desabilitado nos dois Edges. C cria zona vazia exclusiva e precisa de um MISS por par endereço/objeto, com HITs posteriores permitidos. Em concorrência, a ordem de admissão no cliente pode divergir da liderança do cache lock no servidor. D aquece todos os pares planejados, valida SHA e confirma HIT com HEAD. R aquece o mesmo conjunto nos dois Edges antes de escolher destinos. As sondas periódicas usam URI diagnóstica separada do corpus. As sondas de pré-verificação medem HTTP no loopback ao serviço, incluindo ingresso e processamento. Esse tempo não é RTT TCP nem atraso de um único enlace.

O cache de mídia e o estado das conexões são tratados separadamente. A preparação cria ou seleciona uma zona. Após o warm-up, a recarga troca os workers Nginx e o Runner verifica o desaparecimento dos PID anteriores. O grupo upstream mantém política de oito conexões ociosas por worker com 15 s, verificação TLS ativa quando o esquema é HTTPS e resolução Docker. O conector aiohttp é novo na demanda congelada. A inatividade posterior permite reaproveitamento dentro de um run. O Chrome usa um novo perfil por sessão. A resposta do Edge usa `Cache-Control: no-store` somente no downstream. O Origin direto usa reload do Fetch e o navegador mantém o comportamento padrão perante o Edge. Nenhum controle do navegador acrescenta query buster ou exige BYPASS.

## Orçamento e decisões de validade

- Até dez clientes, dez conexões, 40 requisições por segundo e 64 MiB de demanda por run. Cada cliente agenda até três objetos. A janela permitida do motor é 17 s, com três segundos por tentativa e zero retries HTTP. Reatribuições reativas são registradas à parte.
- Um run tem deadline de 105 s incluindo preparação. Até 7 GiB contabilizados no bloco HTTP para corpos entregues, aquecimento e leituras de preparação observáveis. O executor aborta com menos de 3 GiB livres em disco, RAM disponível abaixo de 384 MiB ou três runs falhos/inválidos. O cancelamento do gerador aguarda tarefas e restaura a seleção da zona no Runner.
- Sucesso técnico requer confirmação do cache esperado, integridade, status, equivalência de trace, logs atribuídos e conclusão. Para R exige também quatro decisões automáticas e seis manuais registradas. Perda de telemetria ou desvio de trace é invalidade metodológica, com resultado bruto preservado. Erros e timeouts de entrega são desfechos reportados. Não se substitui uma observação válida desfavorável.
- A reprodução fixa requer sessão concluída, progresso real, startup mensurável e estados A/B/C/D observados pelo Chrome. A validação ABR exige master e alguma resolução efetivamente exibida. Poucas trocas de qualidade são possíveis em dois segmentos sem degradação. O failover D05 usa a evidência dirigida da 04.6.1.
- Mantêm-se as tentativas originais do piloto, incluindo startup do gerador e rejeição de schema. O índice distingue piloto, matriz congelada e razões de falha. Em caso de interrupção, preserve o workspace e o índice antes de reexecutar. Mudança de parâmetros ou código medido exige novo manifesto de protocolo. A análise lista as sequências planejadas que ficaram sem resultado.

Amostragem de CPU/memória por contêiner em intervalo alvo de 2 s. Observe a cobertura da janela de demanda, que pode ser menor que o intervalo. Os picos de rodada incluem a preparação. Registre cotas, CPU acumulada e RSS do gerador, além de atraso amostrado do event loop. Use esses dados para qualificar gargalos do gerador, disco e host. Eles não estimam capacidade da VPS.

## Análise a partir dos brutos

Offload de requisições e bytes divide o observado no Origin pelo A de trace equivalente e calcula `100 × (1 − caso / A)`. Faça a conta com demanda e, separadamente, acrescente aquecimento para mostrar o custo inicial. Preparação e sondagem se mantêm identificadas. Conserve bytes reais de corpo e contagens reconciliadas de logs, mesmo quando a cache key recebe vários clientes ao mesmo tempo. As proporções de HIT usam respostas 200 elegíveis e respectivos bytes entregues. A/B não produzem proporção elegível.

As estatísticas por execução usam agregados do próprio run. O conjunto de requisições pode descrever distribuição e cauda, com o denominador rotulado. p95 exige pelo menos 20 pontos e p99 pelo menos 100. A análise pareada compara diferenças entre condições no nível do bloco. Qualquer intervalo bootstrap usa pares de execuções, seed congelada e no mínimo cinco pares. Com cinco pares, o intervalo é exploratório. Rebuffering e startup vêm do Chrome e ficam em tabelas distintas dos downloads Python.

O bloco de interpretação de redes reais, TLS, emulação e generalização continua separado. [Configurações e diagnóstico da 04.6.1](performance-stability.md) · [Executor e métricas](experiment-lab.md)

## Desvios de execução registrados

O hash da matriz original foi mantido. A rodada de cache que parou antes da demanda foi repetida uma vez com o cenário original. A falha de entrega do grupo dirigido na matriz R faz parte do resultado. O ensaio do Chrome exigiu corrigir a variante de warm-up `Vary: Origin` e retirar a segunda navegação CDP. A revisão do bloco de navegador registra os hashes dos drivers e as posições repetidas. Arquive cada tentativa anterior, reinicie com perfil novo e mantenha a janela de reprodução. Uma terceira posição D ficou sem exportação. A análise do navegador usa os tamanhos de amostra observados.
