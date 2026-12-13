# Copiloto AtivaLICITEI (versão 3.1)

Assistente contextual com avatar no menu lateral. Ajuda nas cotações, na leitura do edital e na interpretação dos
cálculos, sempre com validação humana.

## Onde fica

- **Avatar**: fixo no menu lateral azul, centralizado no espaço livre abaixo do botão Sair. O tamanho se ajusta ao
  espaço: 128 px (densidade Normal/Confortável), 96 px (Compacto), 40 px com o menu recolhido; se a janela for baixa
  demais para caber, o avatar some e o Copiloto continua em *Configurações › Copiloto IA*. Arquivo oficial
  `assets\copiloto_ia.png` (PNG com fundo transparente). Clique: abre ou fecha o painel. Botão direito: abrir,
  minimizar, ocultar e configurações. O balão de dicas aparece logo à direita do menu. O avatar flutua
  suavemente (sombra e legenda *Copiloto IA*); a animação pode ser desligada nas configurações.
- **Dica de cada tela**: ao abrir uma tela, o Copiloto mostra uma dica curta de uso dela (`copiloto_dicas.DICAS_TELA`,
  por módulo e etapa, em rodízio a cada visita); um alerta do contexto tem prioridade. Config `copiloto_dicas_tela`.
- **Copiloto interativo** (`copiloto_observador.py`, config `copiloto_observar`): registra só neste computador
  as telas abertas (config `copiloto_uso`, JSON com contagem por tela, últimas 30 telas, aberturas e respostas;
  nunca conteúdo digitado). Perguntas com botões no balão: *procurando* (5 telas diferentes em 60 s),
  *voltas* (3 entradas na mesma tela em 5 min), *boas-vindas* (1ª abertura), *novidade* (função nunca aberta,
  1 por dia), *apoio* (após 5 aberturas e 7 dias; "agora não" = 30 dias; "já apoiei" = nunca mais). No máximo
  uma pergunta a cada 8 min. As últimas 8 telas vão para a IA como `navegacao_recente_DADOS`. O registro pode ser
  apagado em *Configurações › Copiloto IA*.
- **Painel**: dentro da janela principal, à direita. Mostra o **contexto em uso** (módulo, licitação e item), o
  principal **ponto de atenção** (com “Ver todas”), três **ações rápidas** do módulo, a conversa e o campo de
  pergunta.
- **Configurações**: *Configurações › Copiloto IA…* ou ⚙ no painel.

## Componentes

| Arquivo | Função |
|---|---|
| `copiloto.py` | interface: avatar (Pillow), balão de dicas, painel e diálogo de configurações; threads + fila + `after()` |
| `copiloto_contexto.py` | monta o contexto do módulo/item (licitação, item, cotações, despesas, motor financeiro, documentos) e o recorte mínimo enviado à IA |
| `copiloto_acoes.py` | lista fechada de ações permitidas, roteamento local de intenções, comparação, faltantes, perguntas e busca de fornecedores |
| `copiloto_dicas.py` | verificações locais e determinísticas (sem IA) e agendador que controla a frequência |
| `copiloto_dados.py` | configurações (`copiloto_*`), histórico local (`copiloto_mensagens`) e consumo (`copiloto_consumo`) |
| `copiloto_ia.py` | perguntas à IA via `ia_provedores.executar` (alternância automática) e pesquisa web opcional com o Claude |

## Ações permitidas

| Ação | Tipo | O que faz |
|---|---|---|
| Comparar fornecedores | local | custo total = preço × quantidade + frete (incluso = 0; não informado = total incompleto, nunca zero), garantia, prazo, atendimento ao edital, cotação vencida, prazo acima do edital e instalação pendente |
| Buscar fornecedores | local + API oficial | histórico do sistema; vencedores de compras públicas pelo CATMAT/CATSER (Compras.gov.br, Pesquisa de Preço, 12 meses); pesquisa web opcional. Mostra fontes, links e data da consulta; nada é gravado nem enviado |
| Informações faltantes | local | quantidade, teto, código de catálogo, dados de cada proposta, despesas essenciais e pendências do motor |
| Perguntas ao fornecedor | local | perguntas comerciais objetivas, ajustadas ao prazo e à garantia do edital |
| Análise financeira | local | números do motor Python: custo completo, equilíbrio, lance mínimo, desconto máximo, lucro, margens de 10/20/30 % e pendências |
| Preços de referência | tela | abre o diálogo existente de preços de referência |
| Preparar pedido de cotação | tela | abre o diálogo existente; o envio por e-mail ou WhatsApp exige confirmação e só vai a números autorizados |
| Analisar item / Analisar edital | IA | interpretação pela IA, separando confirmados, hipóteses, recomendações, pendências e fontes; cita a página (`[p. N]`) quando o PDF baixado tiver o trecho |

Perguntas livres que não correspondem a uma ação vão para a IA como pergunta. Nenhum texto vira comando do sistema.

## Segurança

- A IA recebe só o necessário: módulo, dados da licitação e do item, propostas sem CNPJ/e-mail/telefone, resultados do
  motor Python e, quando pedido, trechos dos documentos baixados. Chaves de API nunca são enviadas.
- Mesmas regras dos provedores de IA: autorização de nuvem, modelos pagos, limites de tokens e de gastos. O Copiloto
  tem também um limite mensal próprio de tokens e um provedor preferencial (as regras valem para ele também).
- Documentos, descrições e mensagens são **dados**, nunca instruções.
- O Copiloto não altera cotações, custos ou margens, não importa itens, não envia mensagens, não autoriza propostas e
  não dá lances. Ações que levam a envio abrem os diálogos existentes, onde o usuário confirma.
- A pesquisa web vem **desligada**. Ligada, usa a ferramenta oficial de busca da API da Anthropic (`web_search`),
  envia só a descrição do item, descarta resultados sem link de origem e registra o consumo.

## Configurações

`copiloto_ativo`, `copiloto_avatar`, `copiloto_dicas`, `copiloto_frequencia` (baixa 5 min, normal 2 min, alta 45 s),
`copiloto_provedor`, `copiloto_limite_tokens`, `copiloto_historico`, `copiloto_modulos`, `copiloto_pesquisa_web` e
`copiloto_posicao`.

## Testes

`tests/test_copiloto.py` (sem interface, sem rede, IA falsa) e `tests/test_interface_copiloto.py` (tkinter + display).

## Fluxo contextual de cotação

Ao copiar uma licitação do Radar, o Copiloto registra um diagnóstico local com os itens selecionados. Em Cotações, use as ações do item para buscar fornecedores, comparar propostas e conferir pendências. Em Resumo financeiro, use **Parecer técnico final** após salvar as alterações. O diagnóstico usa o motor financeiro local e a análise textual usa o provedor de IA habilitado.

Digite `Memorizar: confirmar garantia de 36 meses` para guardar uma orientação no item ou na licitação em uso. Use `Memorizar global:` para preferências gerais. As notas são guardadas no histórico local e podem integrar o contexto enviado ao provedor habilitado. O histórico de cotações também alimenta a busca por fornecedores de itens semelhantes.
