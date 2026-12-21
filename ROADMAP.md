# Roadmap AtivaLICITEI

## Adaptive UI
- [x] Backup e auditoria inicial Tkinter/TTK.
- [x] Gerenciador global, menu recolhível e Radar compacto.
- [x] Teste de seleção de densidade para sete resoluções e três DPIs.
- [x] Teste geométrico do Radar em viewport de notebook.
- [ ] Auditoria visual de cada diálogo, formulário e painel em todos os DPIs reais.
- [x] Refinar barras de ação, telas de cotação por abas, rolagem em formulários e grids compartilhados.
- [x] Padronizar Dashboard, menu, iconografia e janela Sobre.
- [x] Remover inclusão manual de licitações da interface.
- [x] Mapa de cotação em páginas: Licitações › Itens da licitação › Item.
- [ ] Certificação visual em monitores 4K e múltiplos monitores.
- [x] Tela de carregamento na abertura com etapas reais (v3.6.6, `docs/INICIALIZACAO.md`).

## Estabilidade e evolução

- [x] Fase 00 — auditoria, backup, conferência de sincronização e regressão isolada.
- [ ] Fase 01 — estabilizar conectividade, diagnóstico e respostas a indisponibilidade.
- [ ] Fase 02 — otimizar paginação, filtros, resultados parciais e cache do Radar.
- [ ] Fase 03 — avaliar processamento e análise de dados com os fluxos reais de exportação.
- [ ] Fase 04 — validar extração de editais com amostras controladas.
- [ ] Fase 05 — validar alertas e correspondência inteligente no Radar.
- [ ] Fase 06 — homologar no Windows e publicar os commits validados.

### Validação de conectividade

- [x] Simular falhas no Radar, Dashboard e Copiloto na regressão isolada.
- [ ] Homologar consultas às APIs reais em ambiente com acesso externo.

## Backup e migração

- [x] Exportar e importar todos os dados e configurações entre computadores (Configurações › Backup e migração).
- [x] Credenciais cifradas por senha e re-cifradas no computador novo.
- [ ] Homologar a importação numa instalação nova pelo Setup em outro computador.
- [ ] Backup automático agendado pelo Worker (opcional).

## Configurações

- [x] Compactar o diálogo e manter Salvar acessível em todas as abas.
- [x] Manter Configurações ativa no menu lateral enquanto o diálogo estiver aberto.

## Dashboard de licitações

- [x] Priorizar indicadores operacionais e rankings no início da tela.
- [x] Exibir Top 10 por UF e modalidade com seleção entre Radar e carteira local.
- [x] Reorganizar os widgets em janelas estreitas.

## Apoie o projeto

- [x] Separar a contribuição Pix da janela Sobre e exibir QR Code e chave em uma tela compacta.
- [x] Explicar como o apoio voluntário contribui com a manutenção e o desenvolvimento do projeto.
- [x] Unificar o cabeçalho de Sobre e Apoie com a logo oficial e o avatar do Copiloto.

### Cadastro do emitente

- [x] Centralizar o cadastro de identificação, contato e endereço da empresa em Configurações.
- [x] Preencher o formulário por CNPJ e CEP, com revisão manual antes de salvar.
- [x] Disponibilizar o contexto do emitente à IA conforme o tipo de provedor e as autorizações.

### Ordenação do Dashboard

- A faixa de clima, hora local e câmbio fica na segunda linha de widgets do Dashboard.

### Bibliotecas de desenvolvimento

- [x] Implantar Pytest como executor opcional da suíte isolada.

### Piloto de conectividade

- [x] Validar TLS, download em fluxo e cancelamento de retentativa em servidor local.
- [ ] Repetir a homologação das APIs públicas a partir de uma rede com acesso aos serviços.

### Bibliotecas de análise em avaliação

- [x] Instalar BeautifulSoup, Pandas, PyMuPDF e RapidFuzz em ambiente isolado e verificar compatibilidade com Python 3.14 no Windows.

### Instalador Windows

- [x] Incluir as nove bibliotecas no instalador oficial de dependências.

## Empacotamento Windows

- [x] Preparar PyInstaller onedir, Inno Setup e migrações com backup consistente.
- [ ] Validar o executável e o instalador compilados em outro Windows.

- [x] Solicitar o cadastro do emitente ao abrir o aplicativo com identificação empresarial incompleta.

- [x] Retirar PyMuPDF dos requisitos e do pacote público. A leitura de PDFs usa pypdf.

- [x] Detectar instalações Windows existentes e oferecer atualização na mesma pasta.

- [x] Exibir no Dashboard as configurações pendentes de emitente e IA e mostrar a versão e a data de atualização.

## Instalador Windows

- [x] Adotar o ícone da marca no Setup e nos atalhos do Windows.

## Atualizações do aplicativo

- [x] Monitorar versões estáveis do GitHub dentro do sistema.
- [ ] Homologar o aviso com uma versão pública mais recente e o instalador anexado.

## Portfólio

- [x] Cadastro local e triagem técnica no Radar.
- [x] Contexto do catálogo na análise de edital com IA.
- [ ] Homologar consulta real com editais oficiais e gerar instalador.

- [x] Separar cadastro de produtos e ficha de execução de serviços, com triagem de unidades no Radar.

- [x] Integrar as fichas de produtos e serviços ao Mapa de cotação.

- [x] Ativar a busca por todos os itens do Portfólio diretamente nos filtros do Radar.

- [x] Validar a busca do Portfólio com respostas simuladas de itens oficiais e editais de objeto genérico.

- [x] Validar a organização do cabeçalho e a visibilidade do filtro Portfólio em quatro tamanhos de janela.

- [x] Selecionar a licitação dentro da Viabilidade e incluir Portfólio e municípios no contexto do parecer.

- [x] Exibir andamento do parecer de IA e testar sucesso, falha e fechamento da janela.

- [x] Integrar custo fiscal informado por produto à simulação de lance e ao Mapa.

- [x] Exibir e calcular o frete unitário por rateio no cadastro fiscal.

- [x] Registrar endereço dos fornecedores e conectá-lo à ficha fiscal do produto.

- [x] Incorporar custos, parâmetros fiscais e comparação com o teto no parecer de viabilidade.

- [x] Validar dados mínimos para ativar produtos no Radar e proteger exclusões de fichas vinculadas.

## Preparação da 3.4.0

- [x] Sincronizar versão do código e do script Inno Setup.
- [ ] Gerar e homologar o instalador Windows 3.4.0.

## Portfólio
- [x] CRUD completo com botões visíveis em Produtos, Serviços, Fornecedores e Categorias.
- [x] Formação do preço de venda pela margem após imposto, individual e em lote.
- [x] Importação de fichas (JSON) com fornecedores; catálogos Qualipix, Novalogi e AtivaSGA.
- [ ] Confirmar custos e impostos reais das fichas importadas e ativá-las no Radar.
- [x] IA com memória do portfólio (texto da empresa + fichas) em todas as análises e no Copiloto.


## 2026-12-14 — Memória do Copiloto em Cotação

Procedimento contextual de cotação aplicado. Pesquisa e gravação integradas em lote seguem como etapa futura.


## 2026-12-14 — Cotação com IA

Implementado o fluxo de pesquisa e gravação assistida em Cotação. Homologação com o serviço Claude e uma licitação real pendente.


## 2026-12-14 — Anexos na Cotação com IA

A pesquisa tenta baixar os PDFs oficiais do PNCP pelo fluxo do Radar antes de consultar fornecedores.


## 2026-12-14 — Pesquisa por modelo e anexos PNCP

A Cotação com IA tenta ler anexos oficiais com título sem extensão e pesquisa primeiro o modelo de referência, seguido de equivalentes técnicos.


## 2026-12-14 — Prompt de ofertas da Cotação com IA

O botão usa instruções de busca por modelo e equivalentes, validação do vendedor, citações na resposta e oferta estruturada para a prévia.


## 2026-12-14 — Lançamento da Cotação com IA

A confirmação inicial autoriza a pesquisa e o lançamento das ofertas elegíveis ao final. O sistema cadastra ou reutiliza o fornecedor pelo CNPJ e preserva as posições ocupadas.


## 2026-12-14 — Progresso da Cotação com IA

A janela mostra percentual por etapas, histórico por item, gravação e falhas. O cancelamento impede a gravação da pesquisa em andamento.


## 2026-12-14 — Leitura obrigatória na Cotação com IA

O fluxo baixa e lê os PDFs oficiais antes da busca e interrompe a cotação quando falta texto legível, inclusive quando o arquivo exige OCR.


## 2026-12-14 — OCR de PDFs digitalizados

OCR de PDFs integrado ao código. Instalação do motor, preparação dos modelos e homologação do executável pendentes.


## 2026-12-14 — Leitura do edital na Cotação com IA

- [x] Leitura em camadas dos anexos oficiais (texto nativo, OCR local, Claude com autorização) em `leitura_edital.py`.
- [x] Extração estruturada por item com arquivo e página; cruzamento com os itens da licitação.
- [x] Etapas, cancelamento e pendências na janela de progresso; build sem OCR quando o Claude está disponível.
- [ ] Incluir RapidOCR/ONNX Runtime/pypdfium2 na `.venv` do PC de build e no instalador (OCR local como caminho principal).
- [ ] Homologar a leitura ao vivo pela API do Claude com o TR_COMPRA_D_PETI (DL 005/SMSOCIAL).
- [ ] Analisador IA de Licitação: reutilizar `leitura_edital.py` para ler os PDFs do edital no parecer.
- [ ] Avaliar leitura de PDF por outros provedores com visão (OpenAI/Gemini) quando o Claude não estiver configurado.


## DeepSeek e NVIDIA Nemotron

Em **Configurações → Provedores de IA**, edite o provedor, informe a chave e autorize o uso conforme a modalidade. Os conectores começam inativos. Também reconhecem `DEEPSEEK_API_KEY` e `NVIDIA_API_KEY`. A migração v23 preserva as configurações existentes.


## Qwen

O conector Qwen usa o Alibaba Cloud Model Studio com qwen-plus e endpoint padrão de Singapura. Configure a chave DashScope da região do endpoint em Configurações → Provedores de IA. A variável DASHSCOPE_API_KEY também é aceita. O provedor começa inativo.


## NVIDIA Nemotron como provedor padrão

O perfil oficial NVIDIA NIM usa nvidia/nemotron-3.5-super-vl-120b-a12b no modo de prototipagem. A migração v25 promove o perfil oficial anterior. O roteador usa os demais provedores elegíveis quando a NVIDIA estiver indisponível.


## Seleção do provedor de IA padrão

Em Provedores de IA, selecione uma linha e clique em Definir como padrão. A estrela identifica a preferência. O roteador verifica a elegibilidade e alterna após falhas de crédito ou indisponibilidade. Usar ordem automática limpa a preferência.


## Configuração dos novos provedores

O diálogo de IA reconhece NVIDIA, DeepSeek e Qwen e usa uma orientação padrão para tipos sem dica específica.


## 3.6.5

Inclui DeepSeek, NVIDIA Nemotron e Qwen, seleção da IA padrão e correção de abertura da configuração dos novos provedores.


## Configuração de provedores de IA

Salvar e Cancelar ficam no rodapé fixo dos diálogos. As dicas explicam a cobrança da API direta do DeepSeek e a cota promocional do Qwen.


## Grid compacto do Radar Licitei

A tabela usa dez colunas. A prévia por linha mostra horários, objeto, valor, fonte e compatibilidade. Favoritos ficam sinalizados no edital e podem ser alterados pelo menu de contexto.


## Detalhes do edital no Radar

A visão geral ganha resumo de valor, prazo e local, objeto em destaque, dados complementares recolhíveis e rodapé fixo.


## Carteira de licitações

O menu Licitações agrupa cadastro, itens e custos. A carteira tem visualizações de acompanhamento e financeira, filtros identificados e ações no rodapé.


## Telas integradas ao AtivaLICITEI

Portfólio, módulos e formulários abrem na área principal com navegação de volta. Confirmações, seletores nativos e prévias breves mantêm seu comportamento.


## Copiloto integrado

O Copiloto abre na janela principal. Usa a coluna lateral em telas largas e a área central em telas estreitas.


## Voltar no rodapé

As páginas integradas e o Copiloto exibem a ação Voltar no rodapé fixo, alinhada à esquerda.

## Estabilidade da interface (análise de 2026-12-18)

- [x] Fechar o programa com telas integradas abertas sem janelas de erro.
- [x] Copiloto sem redesenho forçado a cada troca de tela.
- [x] OpenPyXL/NumPy e httpx fora da abertura do programa.
- [x] Dashboard escondido não redesenha relógio nem indicadores.
- [x] Busca manual do Radar com prioridade sobre a sincronização do Dashboard.
- [ ] Unificar a cor do botão principal (verde #16A34A × verde-petróleo) e o estilo dos botões Excluir.
- [ ] Remover botões Fechar internos das páginas integradas (o rodapé já tem Voltar).
- [ ] Dividir as funções mais complexas (analise_ia.gerar_relatorio, automacao_dados.validar, automacao._executar).
- [ ] Publicar nova versão do instalador (o PC roda o executável 3.6.1, que ainda tem o erro KeyError 'nvidia').

## Radar — detalhes da licitação (2026-12-21)
- [x] Implementar hierarquia visual, indicadores dinâmicos, cronograma, dados complementares e rodapé adaptável.
- [x] Conectar ações ao Radar, Dashboard, IA, documentos, cotação e fila de WhatsApp Connect; retorno pela origem.
- [x] Gerar resumo PDF com dados oficiais, conferir destinatário autorizado e testar fila simulada.
- [x] Regressão isolada em Linux sem acesso externo (669 testes; 108 ignorados; sem falhas).
- [ ] Homologar layout e comandos em Windows (1366×768 e 1920×1080, DPI 100/125/150%), revisar integração real com destinatário de teste e compatibilidade com a instalação local; integrar branch e gerar novo instalador.
