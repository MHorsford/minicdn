# Instrumentação das intervenções e da reprodução

## O que o portal registra

Em **Streaming → Séries da sessão**, as linhas tracejadas usam o mesmo eixo de tempo de buffer, vazão e bitrate reproduzido. Passe o mouse sobre a linha para ver a intervenção. O **Histórico da sessão** mostra os mesmos eventos em ordem temporal. A tela de execução guiada acrescenta as marcas às séries HTTP existentes quando há amostras com tempo compatível. **Resultados** reaproveita os registros das rodadas para marcar as séries disponíveis.

| Evento | Instante registrado | Dados disponíveis |
|---|---|---|
| Aplicação ou restauração do NetEm | Confirmação do executor, depois da verificação do kernel | Enlace, sentido, atraso adicional, jitter, perda e banda configurada. A restauração indica retorno ao baseline. |
| Entrada de virtual | Transição efetiva a ativo no gerador | Execução, grupo, cliente, sessão, mídia, versão, representação, Edge e política. |
| Saída de virtual | Saída do estado ativo no gerador | Mesma identificação e estado terminal, incluindo cancelamento. |
| Atribuição ou reatribuição | Decisão UTC do Controller, quando disponível | ID da decisão, sessão, política, Edge, motivo e Edge anterior quando há troca. Na seleção manual direta, o navegador registra a escolha. |

O clique no controle pode preceder a mudança. Uma banda configurada é um limite agregado do enlace. O throughput é medido na transferência. Jitter e perda são parâmetros do tratamento e ficam separados dos tempos HTTP, descartes e retransmissões observados.

## Exportação e correlação

- **Streaming → Histórico da sessão → Exportar JSON**. Guarde o arquivo antes de recarregar ou fechar a página. O JSON inclui `started_utc`, `session_id`, `run_id`, mídia, versão, seleção e `experiment_condition`. A condição informa ambiente, rodada guiada quando houver e o perfil rápido encontrado no início. Os registros trazem `offset_ms` no eixo da sessão e, para eventos externos, `utc`, `instrumentation_id` e os IDs do consumidor que produziu o evento.
- **Resultados → Recursos, diagnósticos e arquivos da execução**. Baixe `scenario.json`, `manifest.json`, `requests.csv` ou `requests.json`, `network.json`, `events.json`, `browser.json` e `routing.json` conforme o roteiro. O `events.json` da rodada do gerador traz os IDs e instantes de entrada e saída. Use `decision_id` para cruzar decisões, sessões e requisições. Use `request_id` para reconciliar com logs, quando disponível.
- As intervenções rápidas circulam em uma janela recente na interface. A coleta do navegador ocorre por consulta periódica. Um evento perto do fechamento da sessão pode aparecer só no registro do produtor. O histórico do NetEm permanece em `netem/events.jsonl` do workspace e as execuções rápidas do gerador em `quick-runs/`.
- Para alinhar fontes, mantenha o relógio monotônico dentro de cada processo, use a âncora UTC correspondente ao cruzar arquivos e ordene pelo tempo da origem. No Streaming, `offset_ms` é relativo a `started_utc`. No gerador, o offset é relativo a `manifest.started_utc`. O `network.json` também guarda a âncora de demanda e os instantes solicitados e confirmados. A amostragem do navegador e a diferença entre relógios limitam a precisão submilissegundo.

## Uso dos dados exportados

Para comparar o mesmo segmento use caminho, representação e SHA-256. Guarde o cenário e o manifesto junto aos dados e mantenha as falhas identificadas. Os gráficos do artigo e da apresentação são produzidos externamente. As campanhas históricas e o índice de brutos ficam no acervo acadêmico, separado deste manual de operação.

**Pergunta para a defesa.** Por que o gráfico deve marcar o instante confirmado? Porque existe um intervalo entre a ação do operador e a verificação da fila no kernel. Alinhar o efeito ao clique atribuiria parte do intervalo de preparação ao tratamento.
