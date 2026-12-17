# HLS de qualidade fixa e adaptativa

O modo fixo mantém uma representação durante a reprodução. No modo adaptativo, o HLS.js escolhe entre as representações disponíveis. O [protocolo W2](#protocolo-w2) descreve como as condições de banda foram definidas para comparar esses modos.

## Publicar

No painel, selecione Qualidade fixa ou Qualidade adaptativa (ABR), a resolução máxima e a duração alvo de **2, 4, 6 ou 10 s**. O modo fixo é o padrão. Um cliente administrativo que omite o campo multipart `stream_type` conserva o comportamento anterior.

O perfil é um limite de resolução e uma taxa alvo para o encoder. O Manager preserva a proporção e o tamanho máximo da entrada, ajusta as dimensões para números pares e elimina resoluções duplicadas. Uma entrada de 800 × 450 produz 360p e 480p com a opção 720p. A segunda representação pode ter 800 × 450 efetivos. Um vídeo que comporta somente uma qualidade continua publicável no modo fixo. O upload adaptativo correspondente termina com uma mensagem de erro.

A playlist dos vídeos legados continua em index.m3u8. Uma publicação adaptativa nova usa master.m3u8. O master aponta para playlists de mídia relativas, por exemplo 480p/index.m3u8, que apontam para seus próprios arquivos segment00000.ts. Os originais são temporários. Para republicar um vídeo legado em ABR, envie o MP4 original como nova mídia e valide a reprodução antes de decidir o que fazer com a versão antiga.

## Caminho da publicação

1. uploads.receive_upload valida a modalidade e os parâmetros. Catalog.claim entrega um job ao único trabalhador. A interface exibe o perfil atual, a posição e o total de representações e o avanço do job.
2. adaptive.transcode_adaptive mede a entrada e reserva uma margem estimada para todas as variantes. Chama transcoder.encode_hls por perfil em sequência e usa um único prazo para o job. O FFmpeg usa 30 fps, GOP de 30 × duração alvo, quadros-chave forçados, corte de cena desativado e MPEG-TS com H.264 e AAC-LC se houver áudio.
3. adaptive.packet_boundaries lê o primeiro pacote de vídeo de cada segmento com ffprobe. Confere a marca de quadro-chave, os PTS iniciais e o final de vídeo do último segmento. As variantes devem cobrir a mesma linha do tempo, com tolerância de um quadro a 30 fps mais 2 ms para arredondamento. O teste de decodificação verifica vídeo e áudio quando presentes. O teste sintético também compara o primeiro e o último PTS de áudio entre as variantes, com tolerância de um frame AAC a 44,1 kHz mais 2 ms.
4. adaptive.codec_and_raster lê o raster e o SPS do H.264. Os bytes de perfil, compatibilidade e nível do SPS compõem o identificador avc1. A presença de AAC-LC acrescenta mp4a.40.2. A média usa todos os bytes MPEG-TS × 8 divididos pela duração total. O pico é o máximo entre todas as janelas contíguas com duração entre 0,5 e 1,5 vezes o TARGETDURATION da variante. As duas taxas incluem o áudio muxado e o overhead de transporte. [RFC 8216, §§4.1 e 4.3.4.2](https://www.rfc-editor.org/rfc/rfc8216.html#section-4.1)
5. O master nasce em staging após todas as variantes. Jobs.finish_publication verifica o diretório e os metadados da intenção gravada em SQLite, renomeia o conjunto para a pasta pública e conclui o estado publicado. A troca de nome publica o diretório inteiro no mesmo filesystem. Entre o rename e o commit SQL, uma URL conhecida pode responder enquanto o catálogo ainda omite a mídia. A recuperação reconhece a intenção durável, reinspeciona o destino e finaliza a operação sem duplicar dados.

O método usa FFmpeg e ffprobe já presentes na imagem. Executar uma única invocação com várias representações pelo var_stream_map simplificaria o mux, com custo diferente de CPU, memória e progresso. Jobs paralelos também disputariam o único núcleo da VPS. O fluxo sequencial dá prioridade à estabilidade e gera um master somente depois de inspecionar os arquivos efetivos. [Muxer HLS do FFmpeg](https://ffmpeg.org/ffmpeg-formats.html#hls)

## Catálogo, cache e recuperação

Catalog aplica a migração SQLite em uma transação de versão 0 para 1. Linhas existentes recebem fixed sem recodificação. A coluna `variants_json` guarda uma coleção pequena, obtida do master e das playlists, no mesmo registro da intenção. A alternativa de uma tabela filha exigiria outra consulta ou join e coordenação das linhas relacionadas para uma coleção de até três itens que sempre é publicada como unidade.

O catálogo público mantém as rotas de lista e detalhe, campos e paginação da 04.1. Para ABR retorna adaptive, o caminho do master e as qualidades com dimensões, taxa alvo, pico, média e contagem de segmentos. Um erro de publicação mantém o item fora da lista pública. A inspeção durante a recuperação verifica referências, limites, taxas e metadados registrados. A verificação de SHA-256 é usada na validação e na proteção do arquivo de backup.

Os Nginx do Origin e dos Edges permitem explicitamente master.m3u8, index.m3u8 e segmentos com cinco dígitos nos locais válidos. IDs e versões têm 32 caracteres hexadecimais. O Origin recusa normalizações e queries nesses caminhos, impede links simbólicos e usa HLS/TS com os tipos MIME correspondentes. Os Edges mantêm a chave upstream + URI: 360p/segment00000.ts e 720p/segment00000.ts ocupam entradas próprias. Cada Edge pode ter um estado diferente para o mesmo objeto. O HLS.js existente seleciona a qualidade quando recebe o master.

A recuperação preserva material incompleto ou estranho em quarentena privada. Ao excluir uma mídia publicada, o diretório de todas as representações sai do namespace público e o catálogo retira a entrada. Um Edge pode responder a partir de uma cópia com TTL ainda válido. A exclusão no Origin conserva a política histórica de cache.

## Limites e defesa

- Por que dois tipos de playlist? A variante descreve uma sequência reproduzível no tempo. O master anuncia opções do mesmo conteúdo no mesmo intervalo.
- **Por que 480p pode estar abaixo de 480 linhas?** O nome identifica o perfil de codificação. O raster real resulta da proporção e dos limites da fonte e do perfil.
- O que a troca no navegador demonstra? Que o decoder conseguiu apresentar os dois rasters e continuar o relógio de mídia após uma troca solicitada. Qualidade escolhida automaticamente em redes degradadas, estabilidade do algoritmo e QoE exigem ensaios próprios.
- Por que só renomear o release é perigoso? O Manager legado procura index.m3u8 na raiz e pode recolher a versão ABR para quarentena. O rollback seguro usa snapshot pré-ABR verificado em volumes novos e preserva os dados ABR para recuperação. [Procedimento de atualização e rollback](deployment-vps.md#atualização-conjunta-do-catálogo-e-do-abr)

[Catálogo v1](public-catalog.md) · [Operação](operations.md) · [Validação](validation.md)

## Protocolo W2

A campanha usa o NetEm na saída do Edge para os clientes da rede experimental. A referência A não aplica emulação. As condições A a F conservaram seus critérios. G1 e G2 distinguem duas referências de tempo para a condição G. A diferença altera a exposição do player ao tratamento, por isso as duas séries devem ser analisadas separadamente.

### G1 - agenda a partir da liberação da demanda

O piloto usou vídeo sob demanda e cache aquecido. O desenho previa o Edge 02 e uma publicação com variantes de 360p, 480p e 720p. O preparo exigia 84 s de cobertura nas três variantes. A observação durava 72 s de relógio após `playing`, com a aba visível, sem pausa, busca ou troca manual de qualidade.

| Offset nominal após liberação da demanda (s) | Duração (s) | Limite (Mb/s) |
|---:|---:|---:|
| 0 | 24 | 8 |
| 24 | 20 | 1 |
| 44 | 16 | 2,2 |
| 60 | 45 | 8 |

A janela de demanda tinha um limite de 110 s, com 5 s de folga administrativa após os quatro intervalos. O encerramento da sessão terminava o último perfil. A análise considera os instantes confirmados pelo kernel, a exposição às quatro taxas, a restauração da fila, a reconciliação dos HITs e a estabilidade do contador WAN.

Na tentativa `71f192acf75f41099ae70792`, a reprodução começou cerca de 37 s após a liberação da demanda. O player perdeu o primeiro intervalo e a programação do último perfil falhou. A tentativa ficou fora da comparação definitiva. O exportador `scripts/abr_dynamic_collect.py` inclui os registros inelegíveis.

### G2 - agenda a partir da reprodução

G2 mantém 8 Mb/s até o evento `playing` autenticado pelo Runner. Os instantes nominais relativos a esse evento são 0, 20, 40 e 54 s, com taxas 8, 1, 2,2 e 8 Mb/s. A reprodução continua por 72 s; o perfil final fica ativo até o encerramento, sujeito ao limite global de 140 s. As mudanças usam `change_rate` no mesmo enlace; se falharem, o mecanismo de restauração existente continua responsável pelas filas. Os instantes confirmados pelo kernel são registrados. Exige-se confirmação de cada transição até 5 s após seu instante-alvo, além das verificações anteriores. Mudança de resolução não é requisito de validade.

O comando `python3 scripts/abr_dynamic_collect_v2.py` exporta as tentativas, inclusive as falhas. O exportador consulta o marcador do cenário, o nome e o arquivo W2. Para localizar a tentativa anterior, o comando é `python3 scripts/abr_dynamic_collect_v2.py --run 71f192acf75f41099ae70792`.

A verificação original de G2 incluiu sintaxe Python, aplicação sobre a base W2 com G1 e relógio simulado com inícios em 5, 37 e 62 s e atraso administrativo de 3 s por transição. Essa verificação não incluiu Docker, NetEm real, tráfego de mídia ou validação integral no WSL.

### H e I - comparação de 120 segundos

H usa ABR automático e I fixa 720p. O desenho mantém um navegador, o mesmo Edge, a mesma publicação e o mesmo recorte. A agenda segue o primeiro `playing` com as taxas de G2. A janela de observação dura 120 s de relógio, com limite global de 180 s. As interrupções reduzem o avanço do vídeo e fazem parte do resultado.

O preparo compartilhado exige 132 s de cobertura nas três variantes, com zona de 128 MiB e limite de 112 MiB para os corpos. A demanda e a revalidação mantêm o gateway selado. Para recuperar um registro truncado, o HIT local exige resposta 200, tamanho íntegro, MISS anterior com 412 na mesma zona, recorte e Edge, e correspondência do SHA-256 do prefixo.

A telemetria comporta 128 requisições, 128 amostras resumidas e 48 intervalos de interrupção. Exceder o limite de requisições compromete a instrumentação. Em I, as amostras permitem conferir a qualidade reproduzida. Em H, a ausência de mudança de resolução é admissível. O exportador `scripts/abr_hi_collect.py` reúne as tentativas e os preparos.

### Interpretação dos registros

A análise distingue a qualidade baixada da efetivamente reproduzida. O registro inclui bitrate, buffer, goodput dos segmentos, quantidade e duração das interrupções e tempo de adaptação. Uma sessão sem mudança de resolução continua informativa. Os dados do piloto ficam separados dos resultados anteriores da W2.
