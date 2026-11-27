# Manual de operação

## Publicar e reproduzir

Abra a URL do painel e responda ao desafio HTTP Basic. Escolha um MP4 que contenha vídeo. Um MP4 sem faixa de áudio é válido. Dê um título que ajude a identificar a mídia e selecione o perfil. A interface mostra a transferência primeiro e depois o estado da fila. O vídeo original deve permanecer com o integrante que o enviou.

| Estado | Ação |
|---|---|
| Recebendo upload | Mantenha a página aberta. O arquivo ainda está sendo escrito. |
| Aguardando conversão | Aguarde a tarefa anterior. |
| Convertendo | Observe os segundos de saída reportados pelo FFmpeg. Pode aparecer uma barra indeterminada até a inspeção obter a duração. |
| Publicado | Copie a URL HLS ou abra o player e pressione reproduzir. |
| Falhou | Leia o motivo, guarde o original e envie uma nova cópia após corrigir o problema. Remova a linha falha se quiser limpar a biblioteca. |

Ao confirmar **Remover**, o item sai da biblioteca e sua URL deixa de ser servida pelo Origin. Um cliente pode conservar cópias que já recebeu durante a validade de cache.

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

O desenho previsto publica apenas um proxy TLS autenticado para o painel e um endpoint HTTPS para o Origin, com DNS direto, CORS configurado, certificados válidos e proteção contra abuso. Definir e aprovar a exposição de portas, preservando um segundo acesso SSH testado antes de mudar o firewall. O procedimento e o rollback remoto dependem do inventário da Fase 02.

## Quarentena na recuperação

Quando o Manager inicia, retira da árvore entregue pelo Origin diretórios de publicação sem registro correspondente e versões recusadas pelo catálogo. Também recolhe resíduos legados sem exclusão pendente. Os dados vão para `/media/staging/quarantine` no mesmo volume, por rename, com nome que inclui o ID e um sufixo único. O log registra o ID e o tipo da retirada.

A quarentena é privada, ocupa espaço no volume e entra no backup atual, que inclui staging. A revisão e eventual descarte ou recuperação são ações administrativas separadas. Não republicar diretamente pelo filesystem. A exclusão confirmada pelo painel continua seguindo a exclusão registrada no catálogo.

## Antes de atualizar uma coleção existente

Planeje a janela e use o procedimento de backup acima, preservando arquivo e checksum fora dos volumes Docker. Verifique a cópia por restauração em volumes novos. Os contêineres da mesma instância devem usar o mesmo nome de projeto e volumes. O Origin pode ser operado independentemente para conteúdo que já está no volume. O Manager da Fase 01.1 muda o modo de journal do SQLite sob lock. Não volte a uma imagem anterior sobre dados com transições novas pendentes. Para desfazer a atualização com segurança, use a imagem anterior e o backup anterior em volumes novos.

O restore escreve primeiro em staging privado. O marcador `/state/.restore-incomplete` bloqueia a subida do Manager se a importação falhar. Preserve a tentativa e o arquivo de origem para diagnóstico. Para uma nova tentativa use volumes exclusivos e vazios. O [modelo de proxy TLS](../origin/https-proxy.conf.example) é configuração de referência, para uso após autorização e validação da Fase 02.

## Operar na VPS

Use o [túnel SSH](security.md) para abrir o painel e siga o mesmo fluxo de publicação e exclusão do ambiente local. Para diagnóstico, confirme primeiro o HTTPS do Origin e depois os dois health checks internos. Use sempre `--env-file /srv/minicdn/.env` ao operar na pasta `/srv/minicdn/current`. Se precisar reiniciar o Manager, confirme no catálogo que nenhuma conversão está ativa. Se o HTTPS falhar após uma mudança de proxy, valide o Nginx e restaure sua cópia anterior. [Comandos de implantação, backup e reversão](deployment-vps.md)
