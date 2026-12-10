# Cadastro de Automações e Radar Automático (AtivaLICITEI 2.8)

As automações vigiam o PNCP e o Compras.gov.br, filtram as licitações que interessam, pontuam a compatibilidade
(opcionalmente com IA) e avisam pelo WhatsApp Connect. Elas rodam no **AtivaLICITEI Worker**, inclusive com o
programa fechado. Configuração do Worker e da Evolution API: [EVOLUTION_E_WORKER.md](EVOLUTION_E_WORKER.md).

## Central de Automações

Menu lateral › **Automações**.

| Área | Conteúdo |
|---|---|
| Indicadores | cadastradas, ativas, pausadas, oportunidades identificadas, alertas enviados, última e próxima execução, situação do Worker |
| Aba Automações | Nome, Categoria, Região, Frequência, Última execução, Próxima execução, Oportunidades e Status (Ativa, Pausada, Executando, Erro). Botões Executar agora, Editar, Duplicar, Pausar / retomar, Histórico e Excluir |
| Aba Histórico | automação, início, fim, duração, fonte, registros, novas, descartadas, análises IA, notificações, falhas e status, com filtros por período, automação e status |
| Aba Oportunidades | licitações que passaram nos filtros e na pontuação mínima (duplo clique abre o edital no PNCP) |
| Aba Worker | iniciar/parar, inicialização com o Windows, intervalos e eventos |

“Pausar todas” suspende todas as automações sem alterar o cadastro de cada uma. Os links **Agente de IA** e
**Histórico completo** (mensagens WhatsApp, eventos do Worker e webhook) ficam no topo da Central.

## Cadastro de automação

Abre na própria área principal (botão **＋ Nova automação** ou **Editar**). O campo **Usar modelo** preenche o
formulário com um dos 12 modelos; nada é salvo até clicar em **Salvar automação**.

| Cartão | Campos |
|---|---|
| Dados da automação | nome*, descrição, categoria, prioridade (alta é executada primeiro), ativa/pausada |
| Palavras-chave de inclusão* | etiquetas verdes; regra **OU** (qualquer palavra), **E** (todas), **Expressão exata** ou **Correspondência inteligente por IA** (pré-filtro amplo + avaliação pelos provedores configurados; sem IA disponível volta para OU e registra o aviso) |
| Palavras-chave de exclusão | etiquetas vermelhas; **Exclusão sempre tem prioridade** ou **Exclusão por contexto** (a licitação fica se ainda casar a inclusão sem o trecho excluído) |
| Estados* / Municípios | Brasil inteiro, regiões do IBGE, estados e municípios (lista oficial do IBGE, baixada e guardada no cache do Radar). Nenhum município = todos. Mais de 9 estados viram uma única consulta nacional |
| Modalidade e situação | modalidades oficiais do PNCP; situações abertas, recebendo propostas, publicadas recentemente, retificadas, republicadas, encerramento próximo |
| Valor da contratação | mínimo e máximo (opcionais), incluir valor sigiloso/não informado, mínimo de itens (só quando os itens já são conhecidos), prazo mínimo restante em dias |
| Fonte de dados* | PNCP e/ou Compras.gov.br — o mesmo motor do Radar Licitei (cache, paginação, novas tentativas, deduplicação); não há uma segunda integração |
| Frequência de busca* | 15 ou 30 min, 1, 2, 6 ou 12 horas, diária ou horários personalizados; janela de funcionamento, dias da semana e fuso horário (America/Cuiaba por padrão) |
| Horários de envio* | horários em que os avisos agrupados saem (ex.: busca a cada hora, envio às 08:00, 12:00 e 17:00). “Imediato” envia a cada execução. Oportunidade de alta prioridade sai na hora |
| Destinatários do WhatsApp* | apenas números autorizados no WhatsApp Connect com “receber alertas”; nenhum marcado = todos eles |
| Análise IA | liga a avaliação de compatibilidade (0–100) e define a pontuação mínima |
| Notificações e ações | tipos de aviso (nova, alta prioridade, alteração de edital, republicação, mudança de prazo, encerramento próximo, resumo diário, falha) e ações (registrar no Radar, favoritar, gerar resumo, relatório PDF, solicitar aprovação para importar) |

### Classificação da compatibilidade

| Pontuação | Classe |
|---|---|
| 80–100 | Alta prioridade |
| 60–79 | Oportunidade interessante |
| 40–59 | Necessita avaliação |
| 0–39 | Baixa compatibilidade |

A IA usa somente os dados oficiais da licitação e o portfólio da empresa. Ela não inventa custos, valores ou
margens; sem dados financeiros o parecer é sempre **preliminar**. A decisão de participar é do usuário.

## Mensagem enviada

```
🔔 *AtivaLICITEI — Nova oportunidade*
📋 Pregão Eletrônico nº 018/2026
🏛 Órgão
📍 Município/UF
📦 Objeto
💰 Valor estimado (ou “sigiloso / não informado”)
📅 Encerramento: dd/mm/aaaa às hh:mm
🎯 Compatibilidade: 85/100
🟢 Prioridade: Alta
🤖 Parecer preliminar
🔗 Edital: https://pncp.gov.br/app/editais/...
_Automação: nome_
```

## Garantias

- Nenhuma mensagem sai com a integração desativada, sem credenciais ou sem destinatário autorizado.
- Cada licitação é identificada pelo número de controle do PNCP; cada destinatário recebe cada ocorrência uma
  vez, mesmo que duas automações a encontrem (`automacao_entregas`). Mudanças relevantes (prazo, objeto, valor,
  situação, documentos) geram um novo aviso.
- Nada de lances, propostas ou importações automáticas: importar exige a confirmação do usuário.
- Editais e mensagens recebidas são tratados como dados, nunca como comandos.

## Banco de dados (esquema 14)

As tabelas sugeridas na especificação foram mapeadas para as tabelas já existentes, sem duplicar dados:

| Sugerida | Usada |
|---|---|
| automacoes | `automacao_monitores` (ampliada) |
| automacoes_execucoes | `automacao_execucoes` (ampliada) |
| automacoes_oportunidades | `automacao_vistos` + `radar_licitacoes` |
| automacoes_notificacoes | `automacao_notificacoes`, `automacao_fila_alertas`, `automacao_entregas`, `whatsapp_mensagens` |
| automacoes_logs | `worker_eventos` |

A migração 14 apenas acrescenta colunas e tabelas; automações, licitações e dados comerciais existentes são
preservados.
