# Mapa de cotação inteligente (versão 3.0, navegação em páginas)

## Navegação em páginas

| Página | Conteúdo | Como chegar |
|---|---|---|
| **Licitações** | Grade de licitações com abertura, status, progresso das cotações, valor do edital, lucro, margem e alertas. Busca, filtro de status, ordenação. | Menu lateral *Cotações*, *Licitações › Consultar licitações*, atalhos do Dashboard. |
| **Itens da licitação** | Cabeçalho da licitação, 4 indicadores, ações da licitação e o grid de itens (edição direta, filtros, visões, Ferramentas). | Duplo clique / Enter / *Abrir itens* na página anterior. |
| **Item** | Abas Detalhes, Portfólio, Cotações, Composição de custos, Precificação e Simular lance, com Item anterior / Próximo. | Duplo clique fora das colunas de cotação, Enter ou *Abrir item ›*. |

A trilha no topo (*‹ Licitações › Licitação X › Item N*) e Alt+← voltam um nível. Alterações não salvas do item
são confirmadas antes de sair da página. Dados da página de licitações: `mapa_lista.py` (sem widgets);
interface: `mapa_lista_ui.py`; páginas e navegação: `main.py` (`mostrar_lista_licitacoes`, `abrir_itens`,
`abrir_item`).


Guia das melhorias do Mapa de cotação. Todas as contas são feitas em Python (Decimal) com dados gravados no
sistema ou devolvidos pelas fontes oficiais. Valor desconhecido nunca é tratado como zero e nenhuma função altera
preços de venda, margens ou lances.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `mapa_cotacao.py` | Regras sem interface: itens idênticos, replicação, edição rápida, progresso, faixa de cor, validade, sugestão de fornecedores, preços de referência e pedido de cotação. |
| `mapa_cotacao_ui.py` | `EditorCelula` (edição na tabela), `DicaTabela`, `DialogoReferencias`, `DialogoPedido`, `DialogoPedidos`. |
| `main.py` | Colunas *Idênt.*, *Desc. s/ teto*, *Ref. mercado*; visões; filtros; progresso; menu *Ferramentas*. |
| `cotacoes.py` | Campos *Data da cotação*, *Válida até*, *Valor do frete*; código CATMAT/CATSER no item; sugestões no painel. |
| `database.py` | Migração 16. |

## Itens idênticos

`grupos_identicos()` agrupa itens com a mesma descrição e unidade, ignorando acentos, maiúsculas e pontuação.
`replicar_cotacoes(origem, destinos)` copia, numa transação, todas as colunas das cotações e o fornecedor
escolhido. Custos, precificação e lances não mudam.

Na edição direta, com **Replicar em idênticos** marcado, o fornecedor ou o preço editado é repetido só nos itens
do grupo que estavam iguais ao item editado naquela posição, ou vazios. Um item com preço diferente fica como está.

## Edição direta

Duplo clique numa célula de *Fornecedor* ou *Cotação* abre o campo. As teclas:

- **Tab** grava e vai para a próxima célula. **Shift+Tab** volta.
- **Enter** grava.
- **Esc** cancela.

Regras de `salvar_cotacao_rapida()`:

- Preço exige fornecedor.
- Preço vazio fica *não informado*.
- Preço negativo é recusado.
- Ao esvaziar a posição escolhida, o fornecedor escolhido volta a ser o automático (menor preço).

## Cores e desconto

`desconto = (teto − menor preço) ÷ teto × 100`. Sem cotação, o cálculo usa o valor de aquisição manual, quando
houver.

| Faixa | Condição |
|---|---|
| vermelho | menor preço acima do teto |
| laranja | preço mínimo calculado (motor existente) acima do teto |
| amarelo | desconto menor que a *margem mínima de referência* (Configurações › Percentuais) |
| verde | demais casos |

Sem teto ou sem preço, a linha fica sem cor e sem percentual.

## Validade e frete

- *Válida até* é preenchida automaticamente só quando há data da cotação e o fornecedor informou a validade em
  dias, por exemplo “30 dias”.
- Uma cotação com preço e *Válida até* anterior a hoje aparece como vencida (⌛, filtro e aviso).
- *Valor do frete* é o que o fornecedor informou. O custo de frete da licitação continua em Composição de custos
  ou Logística.

## Preços de referência

- **Compras.gov.br**: a consulta usa a API oficial de dados abertos, módulo Pesquisa de Preço:
  - `1_consultarMaterial` com `tipo=codigoItemCatalogo&codigo=<CATMAT>`;
  - `3_consultarServico` com `codigoItemCatalogo=<CATSER>`, usado quando a de material não traz resultado.

  Filtros opcionais: UF e período (`dataCompraInicio`/`dataCompraFim`). Lê no máximo 3 páginas de 100 registros
  por consulta e ignora preços zerados. Os erros 400 e 422 não são repetidos, regra de `radar_api.ClienteHTTP`.
- **Radar (PNCP)**: itens semelhantes nos editais já lidos, guardados no cache local. Ficam de fora a própria
  licitação, os orçamentos sigilosos e os valores zerados. São valores **estimados** pelos órgãos.
- O usuário marca as amostras. Mínimo, mediana e máximo são gravados em `referencias_preco`. A coluna *Ref. mercado*
  mostra a mediana dos homologados ou, se só houver estimados, a mediana com “est.”.

## Pedido de cotação

- O PDF e o Excel levam só item, descrição, unidade, quantidade e prazo de resposta.
- O e-mail é aberto no programa de e-mail do usuário (`mailto:`). Os anexos são incluídos por ele e o sistema não
  envia e-mail sozinho.
- O WhatsApp usa a fila existente do WhatsApp Connect (`whatsapp_dados.enfileirar_*`), só com a integração ativa
  e para números autorizados. É preciso confirmar o envio. Para um fornecedor, cadastre o número em *Números
  autorizados* com *Receber alertas* e *Usar agente* desmarcados.
- Cada pedido fica em `pedidos_cotacao`, com fornecedor, itens, prazo, canal, arquivos e situação.

## Migração 16

```sql
ALTER TABLE cotacoes ADD COLUMN data_cotacao TEXT NOT NULL DEFAULT '';
ALTER TABLE cotacoes ADD COLUMN validade_ate TEXT NOT NULL DEFAULT '';
ALTER TABLE cotacoes ADD COLUMN frete_valor TEXT;
ALTER TABLE itens ADD COLUMN codigo_catalogo TEXT NOT NULL DEFAULT '';
CREATE TABLE referencias_preco (...);
CREATE TABLE pedidos_cotacao (...);
```

Antes de migrar, o banco é copiado automaticamente para `backups\` (`antes_migracao_v15`).
