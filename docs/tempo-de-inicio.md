# Tempo de início da reprodução - piloto A/B/C/D

O piloto utiliza as páginas `portal/static/startup-*` e o corpus de objetos HLS da publicação de referência. O controle fica no workspace WAN e os registros em `startup-pilots/<id>/`. Durante a medição, o protocolo exclui outras sessões e intervenções no portal.

1. A imagem do portal deve conter os arquivos estáticos do piloto.
2. `python3 scripts/startup_pilot.py preflight` verifica o perfil HTTPS direto, as zonas, a página local e o corpus sem pedir mídia à VPS.
3. `python3 scripts/startup_pilot.py init --authorize-pilot` registra autorização explícita de até 64 GETs e 40 MiB de reserva de corpo (tamanho histórico + 64 KiB por GET), sem abrir janela WAN.
4. `python3 scripts/startup_pilot.py case A` emite URL local. Abra a página no mesmo perfil do navegador ao longo do piloto, clique Iniciar e exporte o JSON ao final. Feche a página.
5. `python3 scripts/startup_pilot.py record /caminho/do/arquivo.json` preserva o registro e restaura a zona normal. Só se o registro for preliminarmente elegível, prossiga com B, C, D na ordem. Se falhar, preserve e revise. Não limpe armazenamento do navegador nem repita a condição.
6. Em caso de interrupção, feche a página e execute `python3 scripts/startup_pilot.py restore` (restaura a zona normal e encerra o piloto).

O piloto usa diretamente a playlist de mídia de 720p, sem o manifesto master, pois a qualidade é fixa. Usa o HLS.js e a instrumentação de requisições do portal, com loader específico que admite apenas a playlist e os dez primeiros segmentos e verifica tamanho e SHA-256 históricos. A preparação D é feita antes do início do relógio. Cache frio usa zona nova; cache desabilitado usa off; D usa zona nova preenchida antes da demanda. As zonas são aplicadas temporariamente nos dois Edges pelo método existente do Runner; somente Edge 02 recebe demanda B/C/D. Não se altera o cache hls de uso normal.

Startup = intervalo entre loadSource e o primeiro playing; primeiro quadro = callback do primeiro quadro apresentado. O piloto exige progressão de pelo menos 7,5 s, aproximadamente oito segundos após playing, e requisições concluídas pela rede. A elegibilidade preliminar é revisada após exportar logs. Não é um resultado definitivo nem um substituto da campanha planejada.

A reserva é um teto de admissão de GETs de mídia do piloto no navegador, não um medidor físico de bytes WAN: conexões TCP/TLS, retransmissões, sondas de fundo e respostas inesperadas podem gerar tráfego adicional. Não há contabilização no gateway, que permanece fechado. Não compartilhar a página com outros navegadores/perfis. Para uso científico, correlacionar os registros com logs do Edge e, se disponíveis, do Origin. A verificação original do pacote limitou-se à sintaxe.

Os scripts `startup_batch.py`, `startup_plus.py`, `startup_plus_resume.py` e `startup_plus_navigation.py` em `scripts/` correspondem aos lotes e às retomadas. Dependem do estado da coleta e dos registros prévios. Os arquivos de corpus identificam objetos do ensaio, sem incluir a mídia.
