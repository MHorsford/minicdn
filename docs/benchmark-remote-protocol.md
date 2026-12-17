# Protocolo proposto para validação remota moderada

Este protocolo descreve o desenho proposto para os ensaios pareados em produção. A [validação WAN](wan-validation.md) registra as condições efetivamente observadas. A bancada local usa outros enlaces e recursos de processamento.

## Preparação aprovada pelo responsável

Fixar um corpus HLS sintético pré-publicado de versões e hashes conhecidos e uma única representação. Levantar protocolo negociado, versão dos Edges, RTT observado, topologia e janela sem transcodificação. Capturar configuração efetiva da versão 04.6.1, workers, DNS, pool upstream, timeout, SNI, CA e verificação TLS. Obter autorização também para acessar logs do Origin e para expor `X-Request-ID` às origens CORS autorizadas. A coleta de bytes do Origin exige logs sanitizados. As observações atuais de cabeçalho no Edge só demonstram o estado informado ao cliente.

## Bloco pareado de leitura

Empregar até cinco blocos sequenciais curtos, inicialmente com um segmento por condição HTTP e a mesma lista de caminhos em A direto, B Edge com cache desligado, C zona fria exclusiva e D a mesma zona após aquecimento validado. Usar perfil Chrome descartável por sessão real, resposta downstream `no-store` nos Edges experimentais, URLs canônicas sem query e verificação TLS padrão. O caminho Python usa HTTPS e o mesmo limite de conexões entre as condições. Guardar sessão, condição e IDs de cada GET/HEAD e separar pré-verificação, aquecimento, demanda, sondas e revalidação. Manter os caches definitivos fora do ensaio.

Para verificar o pool HTTPS, correlacionar `upstream_connect_time`, `upstream_header_time`, `upstream_response_time`, `request_time` e quantidade de conexões por grupo de pedidos. Se autorizado, registrar no lado Origin o ID de entrada, identificação local da conexão e reutilização de sessão TLS, em janela estrita. Diferenciar TCP reaproveitado, TLS abreviado e TLS completo. Conferir protocolo HTTP negociado no cliente e upstream. Comparar blocos cold/warm de conexão sem misturar com cold/warm de objetos.

## Teto inicial proposto

Uma conexão e um consumidor simultâneos, no máximo uma requisição a cada dois segundos no conjunto dos caminhos. Negociar teto até 48 pedidos e 120 MiB contando preparação, aquecimento e demanda, encolhendo a lista de objetos quando necessário. Timeout de 4 s por tentativa, sem retry, no máximo 12 minutos por janela autorizada. Interromper diante de indisponibilidade, resposta de proteção (429), dois erros consecutivos, limite de bytes, perda de correlação, presença de tráfego inesperado, fila de transcodificação ou memória/disco abaixo dos tetos aprovados pelo operador. Limitar tráfego de validação à franquia e janela autorizadas. Reservar um orçamento separado para as transferências de playlists e segmentos disparadas pelo Chrome. A compatibilidade CORS e TAO é pré-condição para atribuir métricas do navegador.

As velocidades da Internet, protocolo direto versus proxy, localização e carga do Origin fazem parte da descrição da janela. A análise mantém blocos WAN e WSL2 separados, registra efeitos e dispersão, e reporta o custo do warm-up juntamente com o offload da demanda. [Experimento local](benchmark-protocol.md) · [Limitações da comparação exploratória](performance-stability.md)

## Aplicação na 04.7-WAN

O registro de 29/11/2026 usa dois segmentos por bloco para distinguir conexão nova de conexão reaproveitada, com quatro dos cinco segmentos da publicação autorizada. A contabilidade acumulada preserva a tentativa preliminar e a confirmação dedicada de sockets. O relatório traz o orçamento efetivo, as condições e os limites decorrentes da indisponibilidade de logs no Origin. [Execução](wan-validation.md)
