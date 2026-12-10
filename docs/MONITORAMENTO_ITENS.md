# Monitoramento de licitações por itens (AtivaLICITEI 2.9)

Muitos editais têm um objeto genérico ("aquisição de equipamentos diversos") e o produto que interessa aparece só
na lista de itens. O monitoramento por itens lê essa lista nas fontes oficiais e avisa quando um item corresponde
aos produtos cadastrados.

## 1. Cadastrar os produtos

*Radar Licitei › ⚙ Configurações do radar › Monitoramento de itens*

| Campo | Uso |
|---|---|
| Nome do produto | Nome exibido nos resultados e nas automações (único). Sem termos, o próprio nome é usado. |
| Termos de inclusão | Separados por `;` (ex.: `painel de led; painel led outdoor; videowall`). |
| Termos de exclusão | Valem **item a item**: o item excluído é ignorado, o edital não. |
| Correspondência | *Qualquer termo*, *Todos os termos* ou *Expressão exata* (palavras contíguas, aceita plural). |
| Código CATMAT/CATSER | Opcional. Item com o mesmo código casa mesmo sem o termo na descrição. |

Botões: **Novo item**, **Editar**, **Remover**, **Desativar/Ativar** e **Testar busca** (usa os filtros da tela de
busca; o teste não grava correspondências). As alterações só valem ao clicar em **Salvar**.

### Estratégia de monitoramento

- *Pesquisar objeto e itens da licitação*: marcado = objeto **e** itens; desmarcado = somente itens.
- *Consultar itens em segundo plano*: a leitura roda numa tarefa separada, sem travar a tela.
- *Reutilizar cache dos itens*: listas completas guardadas no banco são reaproveitadas.
- *Notificar novas correspondências via automações WhatsApp*: habilita o alerta "Novo item compatível".
- *Frequência de consulta (minutos)*: intervalo mínimo para reler os itens de uma mesma licitação. Os alertas
  seguem a frequência de cada automação.
- *Monitorar itens das licitações* (no topo): desligado, as automações ignoram os produtos.

Limites internos (tabela `radar_configuracoes`): `itens_concorrencia` (1–4 consultas simultâneas, padrão 2) e
`itens_max_candidatas` (padrão 300 licitações por pesquisa; acima disso a pesquisa é marcada como incompleta).

## 2. Pesquisar na tela do Radar

Escolha **Pesquisar em** = *Somente descrição dos itens* ou *Objeto e itens da licitação* e clique em
**Buscar licitações**.

1. As licitações são listadas com os filtros de estado, cidade, modalidade, situação, fonte, período e valor,
   **sem** filtrar pela palavra no objeto (lista reaproveitada do cache das buscas quando válida).
2. Os itens de cada licitação são lidos no PNCP (todas as páginas) ou recuperados do cache.
3. A palavra-chave digitada é procurada nos itens. Sem palavra-chave, valem os produtos monitorados ativos.

A barra mostra o percentual real, as licitações e os itens analisados. **Cancelar** interrompe com segurança e
mantém o que já foi lido. Pesquisas incompletas (limite atingido, falha da API, licitação sem identificação no
PNCP) aparecem como **INCOMPLETA**.

## 3. Cache dos itens

Para cada contratação o banco guarda os itens (número, descrição, CATMAT/CATSER, unidade, quantidade, valor
unitário e total estimados) e quando foram lidos. A lista só é reaproveitada se estiver **completa**, dentro da
frequência configurada e lida depois da última atualização conhecida do edital (retificação invalida o cache).
A limpeza do cache do Radar remove apenas correspondências de licitações que já não existem.

## 4. Automações

No cadastro da automação, escolha os **Produtos monitorados** e **Pesquisar em**. Palavras-chave passam a ser
opcionais quando há produtos. Os alertas:

- licitação nova: a mensagem lista os itens compatíveis com os dados oficiais (quantidade × valor unitário =
  total; valor ausente aparece como "não informado", nunca como zero);
- licitação já conhecida com item compatível novo ou com quantidade/valor alterados: alerta
  **Novo item compatível**;
- cada item é avisado **uma única vez por contratação, item e destinatário** (tabela `automacao_entregas`).

Nada é importado, cotado ou enviado ao órgão automaticamente.

## 5. IA

Quando a análise por IA está ligada, os itens compatíveis (descrição, unidade, quantidade e produto) vão junto
para avaliar equivalência, descrição técnica e exigências. A IA não inventa códigos, especificações, valores ou
quantidades; textos dos editais são tratados como dados.
