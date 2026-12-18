
## Portfólio e Radar

O menu Portfólio reúne Itens, Fornecedores e Categorias. Cadastre a ficha técnica por modelo, os termos de busca, os links de evidência e os valores comerciais. Custo, venda e imposto são opcionais; a margem após imposto só aparece com os três preenchidos e venda positiva.

No Radar, aplique os filtros oficiais e marque **Portfólio** e clique em **Buscar licitações** para consultar todos os produtos e serviços ativos. Nesse modo, os termos vêm do catálogo e são cruzados com os itens oficiais disponíveis. O objeto ajuda a abrir e identificar a licitação, mas uma coincidência só no título não gera resultado. Consulte **Itens encontrados** para ver divergências ou dados pendentes. A triagem reconhece alguns requisitos técnicos explícitos. Para cruzamento com os documentos baixados, abra a licitação e use **Analisar com IA** com um provedor configurado. As fichas técnicas candidatas seguem para essa análise; custo, venda, imposto e cadastro do fornecedor ficam fora do contexto enviado.

A migração 19 cria as tabelas do Portfólio e reutiliza o cadastro de fornecedores. Os modelos comerciais foram cadastrados somente no banco local de desenvolvimento.

### Fichas de produtos e serviços

**Produtos** mantém marca, modelo, ficha técnica, custo de compra e preço unitário. **Serviços** registra forma de execução, escopo, entregáveis, unidade e regra de medição, prazo, abrangência, equipe, recursos, suporte e comprovações de habilitação. O custo e a venda são cadastrados por unidade de medição. Categorias e fornecedores são compartilhados entre as abas.

| Exemplo | Como representar no cadastro |
| --- | --- |
| Locação de ônibus escolar e caminhão baú | Cadastre cada serviço que a empresa oferece com sua própria medição, como km rodado ou mensalidade. Registre motoristas no escopo e a vigência em Prazo. |
| Software de gestão cemiterial | Registre geolocalização, mapeamento e hospedagem no escopo. Descreva manutenção, suporte e nível de serviço na ficha. |
| Subscrições e consultoria Qlik/Talend | Registre as plataformas e licenças em Recursos, a transferência de conhecimento em Entregáveis e as horas em Medição. Confirme se o edital admite disputa por item ou exige o conjunto. |

O Radar usa os termos cadastrados na busca. Quando o texto combina unidades diferentes, a triagem sinaliza revisão por item ou lote. Uma coincidência de unidade também fica em revisão, pois escopo, recursos e habilitação podem exigir conferência. A ação **Analisar com IA** recebe as fichas candidatas de serviço com seus campos próprios.

### Usar o Portfólio no Mapa de cotação

Selecione o item oficial no Mapa e abra **Portfólio → Adicionar do Portfólio**. A oferta fornece a empresa e os dados da ficha. O Mapa aceita até três ofertas externas por item e mantém as cotações anteriores. Para um serviço sem fornecedor vinculado, o Mapa permite associar execução própria.

A opção **Copiar também o custo de referência** é voluntária e só funciona se as unidades do Portfólio e do edital forem equivalentes. Confira preços históricos, frete e condições antes de aplicar o custo. Venda, imposto e teto do edital não são preenchidos por essa ação. Salve para gravar uma cópia da ficha na cotação junto aos valores. Alterações futuras na ficha do Portfólio não mudam essa cópia.

A migração 20 acrescenta a natureza do item oficial e a cópia das fichas vinculadas. Itens antigos sem natureza mantêm seus dados e podem usar a ficha escolhida para orientar a apresentação.

### Viabilidade e Estratégia de Lances

No menu **Viabilidade**, escolha a licitação já copiada do Radar. A troca recalcula o diagnóstico usando a cotação salva daquela licitação. A aba **Portfólio e localização** mostra o município/UF do emitente e do edital, a unidade de medição e as fichas relacionadas aos itens, com custo, venda e imposto de referência quando cadastrados. A tela prioriza a ficha vinculada ao salvar a cotação e mostra até cinco fichas relacionadas por item.

**Gerar parecer com IA** usa esse contexto, a cotação e os trajetos cadastrados. Consulte a unidade, o local real de execução e as despesas antes de usar a referência do catálogo para alterar uma cotação. O motor financeiro continua calculando a partir dos valores lançados na cotação.

Ao gerar um parecer, a tela exibe uma barra animada, a etapa e o tempo decorrido. Em caso de sucesso, abre Relatório / Parecer. Se a consulta falhar, a tela indica a falha e libera os controles para nova tentativa.

### Fiscal e custo final do produto

Em **Portfólio → Produtos**, abra a ficha e preencha o preço da mercadoria e o DAS efetivo na aba **Valores**. Na aba **Fiscal e custo final**, ative a composição fiscal e informe os dados da operação e os acréscimos por unidade que ainda estão fora do preço. Use zero somente quando tiver confirmado a ausência do encargo. Se algum encargo de entrada ficar em branco, o custo calculado fica pendente.

Alíquota interestadual, IPI percentual, base fiscal e RBT12 são campos de referência. Informe em reais o IPI, o ICMS de entrada e o frete apurados na operação, sem repetir valores já incluídos no preço. Os campos de exclusão de ICMS e PIS/Cofins recebem pontos percentuais apurados no PGDAS. DIFAL de saída e IRRF têm campos para registrar seu tratamento. Inclua os tributos e taxas efetivamente incidentes sobre a venda na simulação e mantenha as retenções como informação para conferência com o órgão.

Com despesas fixas, taxas sobre venda e margem informadas, a ficha calcula ponto de equilíbrio e lance mínimo. O Mapa copia o custo final apenas por ação explícita e quando as unidades são equivalentes. Valores já salvos em cotações anteriores são mantidos.

Na ficha fiscal, o frete pode ser informado por unidade ou como frete total da compra dividido pela quantidade. O rateio unitário arredonda para cima ao centavo. A ficha também registra MVA, convênio/protocolo e responsável pelo recolhimento, conforme a proposta fiscal ou NF-e.

### Endereço do fornecedor

Em **Portfólio → Fornecedores → Gerenciar fornecedores**, use **Cadastro e contato** para nome comercial, razão social e contatos, e **Endereço** para CEP, logradouro, número, complemento, bairro, município e UF. **Buscar CEP** consulta o ViaCEP para preencher os campos disponíveis. Confira o número e o complemento e salve.

A aba fiscal do produto mostra município e UF do fornecedor vinculado. **Usar UF do cadastro** copia a UF quando ela corresponder à do estabelecimento que emite a NF-e. Confirme a informação na proposta antes de calcular o custo fiscal de uma filial diferente.

Para produtos com composição fiscal, a análise recebe o subtotal dos valores conhecidos, a UF cadastral e a de emissão separadas, as pendências fiscais e os cenários calculados pelo sistema. Sem DAS confirmado na ficha, o percentual padrão entra apenas como premissa de simulação. A comparação numérica com o teto é feita somente quando a unidade do edital é equivalente à do Portfólio.

Na ficha do produto, a aba Cadastro mostra razão social, CNPJ e endereço do fornecedor selecionado. Em Valores, use Preço histórico para uma oferta anterior sem confirmação atual. Essa referência fica fora do cálculo e da cópia para cotação.

### Ativação e exclusão no Radar

Para ativar um produto, preencha nome, categoria, fornecedor com município e UF, unidade, termos de busca, custo de compra e preço de venda positivos. Se a composição fiscal estiver ativa, complete também os valores de entrada necessários para calcular o custo. Preço histórico não habilita o cadastro. É possível manter uma ficha incompleta como rascunho com a ativação desmarcada. O Radar verifica os requisitos em cada busca, inclusive para cadastros antigos.

Em **Portfólio → Produtos**, selecione uma linha e use **Excluir produto**. Produtos vinculados a cotações permanecem disponíveis para desativação e consulta do histórico.

### Cadastro completo (incluir, editar, excluir e buscar)

Cada aba do Portfólio tem busca e uma barra de botões:

| Aba | Botões |
| --- | --- |
| Produtos e Serviços | Novo, Editar, Duplicar, Ativar / desativar, Formar preço de venda, Importar fichas, Excluir. Filtro de Situação (Ativo, Inativo, Cadastro pendente). Ctrl ou Shift selecionam várias linhas. |
| Fornecedores | Novo, Editar, Excluir e Janela completa de fornecedores. A coluna Itens no Portfólio mostra os vínculos. |
| Categorias | Nova, Editar, Excluir. Categorias em uso não podem ser excluídas. |

Duplo clique ou Enter abrem a ficha; Delete aciona a exclusão com confirmação. Itens vinculados a cotações não são excluídos: desative-os.

![Produtos](portfolio_crud_produtos.png)

### Formar preço de venda

As colunas Venda, Imposto e Margem ficam com "—" enquanto a ficha não tiver venda e imposto. Selecione um ou mais itens e clique em **Formar preço de venda**. Informe a margem desejada após imposto e, se quiser, o imposto sobre a venda (em branco mantém o de cada ficha). A prévia mostra a nova venda: custo ÷ (1 − (imposto + margem) ÷ 100), arredondada para cima ao centavo. Com a composição fiscal ativa, entram também as taxas e a despesa de saída da ficha. Na ficha, a aba Valores tem **Calcular venda** e mostra a margem resultante enquanto se digita.

![Formar preço](portfolio_formar_preco.png)

### Importar fichas

**Importar fichas** lê arquivos JSON com `fornecedores` (opcional) e `fichas`. Categorias e fornecedores são localizados pelo nome e criados se faltarem; fornecedores existentes só recebem os campos vazios. As fichas entram como rascunho (inativas no Radar) e não são duplicadas em nova importação. A pasta `catalogos/` traz:

- `qualipix_totens.json`: Totem Touch Qualipix 32″, 43″ e 55″ (preço de tabela do site, consultado em 19/11/2026).
- `novalogi_totem_ft3.json`: fornecedor NOVALOGI e o Totem de Autoatendimento FT3 (preço "a partir de" da configuração de entrada).
- `ativa_ativasga.json`: fornecedor ATIVA SOLUÇÕES TECH e o serviço AtivaSGA (assinatura mensal; preço por proposta).
- `ativa_servicos.json`: 9 serviços próprios do texto "Portfólio da empresa" (painéis de LED, AtivaSGE, iluminação cênica, estruturas e palcos, geradores, climatização, internet Starlink/fibra, infraestrutura de TI e AtivaPOS), sem preço.

Confirme custo, frete e imposto com o fornecedor antes de ativar as fichas no Radar.

### Memória do portfólio na IA

Todas as IAs do sistema (análise do Radar, viabilidade, Dashboard, Agente do WhatsApp e Copiloto) recebem, nas instruções permanentes, as duas fontes do portfólio: o texto **Portfólio da empresa** (Agente de IA / Radar › Configurações) e um resumo de cada ficha de produto ou serviço (tipo, nome, marca/modelo, categoria, unidade, termos de busca e se está ativa ou em rascunho). Custos, preços, impostos e fornecedores nunca vão para a IA. Basta manter o texto e as fichas atualizados: a próxima consulta já usa a versão nova.

A pontuação de compatibilidade do Radar usa o texto e os nomes e termos das fichas **ativas**. Ao alterar o portfólio, as pontuações guardadas são recalculadas.
