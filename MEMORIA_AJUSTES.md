# Memória técnica — estabilização Windows (2026-12-11)

## Contexto
No Windows/Python 3.14, a validação anterior executava 485 testes com quatro falhas e um erro. A instalação não verificava o código de retorno. Também havia callbacks Tkinter pendentes após destruição dos widgets.

## Correções
- `tests/apoio_automacao.py`: cofre legado Windows simulado por teste e variáveis de ambiente isoladas; APPDATA não isola o Gerenciador de Credenciais do Windows.
- `tests/test_credenciais.py`: valida DPAPI + AES-256-GCM no Windows e chave local em outros sistemas; testa perda/corrupção da chave apenas em banco temporário.
- `tests/test_sobre.py`: valida o último foco interno do diálogo, sem exigir foco global da janela no Windows.
- `estilo.py`, `main.py`, `radar.py`, `credenciais_ui.py`, `copiloto.py`: cancelamento de callbacks ao destruir widgets, preservando eventos de outros widgets; Radar sinaliza cancelamento ao fechar.
- `tests/test_agendamentos.py`: dois testes de regressão.
- `validar_isolado.py`, `validar.bat`, `instalar.bat`: ambiente temporário, bloqueio de conexões externas, cofre simulado, log e código de saída coerente.
- Nenhuma modificação no algoritmo criptográfico de produção ou no esquema SQLite.

## Validação
487 testes em 112,338 s; 472 aprovados, 15 ignorados (integrações reais opt-in), zero falhas e zero erros. Sem mensagens de callback Tcl inválido nem ResourceWarning no log final. Worker duplicado é recusado intencionalmente no teste de instância única.
O backup prévio do código e do SQLite foi mantido localmente, fora do repositório; a cópia do banco passou em PRAGMA quick_check. Dados e credenciais reais não foram incluídos nas alterações.

## Continuidade para Claude Code
Ler este documento antes de retomar. Sincronizar a revisão remota preservando modificações locais, banco e credenciais. Executar validar.bat. Não reverter DPAPI nem reintroduzir acesso a credenciais reais nos testes. A central global de conectividade e o backup completo da aplicação continuam sendo funcionalidades separadas a implementar/validar. Testes de integração real exigem autorização e ambiente isolado.


## Adaptive UI — 2026-12-11
Implementação local em C:/AtivaLICITEI. Backup integral de código/recursos e banco em C:/workspace/AtivaLICITEI_adaptive_backup_20261211_194652 (não publicar).
Tkinter/TTK: estilos globais gerenciados por responsive_layout.py, menu Configurações > Densidade visual, lateral 56/190/236 px, Radar com filtros avançados e indicadores recolhíveis, avatar compacto e área útil Win32.
Banco original SHA256 preservado: BCB2DAF3EEC2284B1870A31D5CFF9E413357C762985E04C2AB4EE999845493EF. Sem mudanças nas APIs/comportamento comercial.
Regressão isolada inicial: 487 testes, 15 ignorados, zero falhas. Dois testes adicionais de densidade e geometria aprovados. Radar isolado com dados fictícios, viewport 1176×650: antes uma linha parcialmente visível, depois 13 linhas (12 completas).
Limitações: matriz de 21 combinações verifica seleção de densidade, não certifica todas as telas em monitores físicos. Auditoria visual individual dos formulários e DPI real ainda necessária.


Regressão final: 489 testes em 141,867 s; 474 aprovados, 15 ignorados, zero falhas e erros. SHA256 do banco conferido novamente, idêntico.

Detalhes do Radar: cabeçalho reduzido, resumo com objeto integral na Visão geral, rolagem explícita, tabela com colunas prioritárias e faixa de documentos compacta; rodapé com ações em linha própria. Teste geométrico em 1176×650 e regressão da interface v2.9 aprovados.

Mapa de cotação: `main.py` e `cotacoes.py` reorganizados; controle Ampliar edição/lista, divisória ajustável conforme número de itens, cartão selecionado rolável e abas com rolagem horizontal/vertical. Nenhuma alteração de cálculo. Regressão isolada 491 testes, 15 ignorados, sem erros. Teste específico de geometria e foco em 1350×680 aprovado. Backup de código em backups/mapa_redesign_20261211_200829.

Mapa de cotação por abas: removido PanedWindow e botão Ampliar edição. Notebook único com Itens/Mapa, Resumo financeiro, Detalhes do item, Cotações, Composição de custos, Precificação e Simular lance. Rodapé de gravação apenas nas abas do item. Teste em viewport 1350×680: grid principal 430 px, formulário cotações 442 px e grid despesas 203 px. Regressão isolada: 492 testes, 477 aprovados, 15 ignorados, zero falhas. Backup em backups/mapa_abas_20261211_201604. Capturas docs/mapa_abas_*.png com dados fictícios.

Radar e Dashboard: `radar_api.py` trata Retry-After (segundos/data HTTP), espera progressiva 15/30/60 s sem cabeçalho, pausa por host em processo, interrompe uma fonte após 429 persistente sem impedir a outra. Consulta nacional PNCP: intervalo mínimo 1 s. Respostas inválidas e páginas vazias inesperadas preservam registros anteriores como parciais. `radar_dados.py` reaproveita registros locais dos últimos 30 dias como indicação parcial, sem promover a cache completa. `radar.py` diferencia origem e desabilita filtro de compatibilidade na busca por objeto. Limite PNCP mantido em 50 conforme implementação/contrato atual; não realizamos consultas reais em massa.
Dashboard e menu: `ui_icons.py` ícones próprios lineares via Tk Canvas e Pillow já existente; cabeçalho, cards e faixa compactados, menu com estado ativo discreto. Geometria 1350×680, menu 190/56 px confirmado, captura docs/dashboard_redesign.png com dados fictícios. Regressão inicial 492 testes (15 ignorados); testes específicos finais Radar 53, cache 24 e Dashboard 34 aprovados. Backup backups/radar_dashboard_20261211_202821.

Padronização global: estilos TTK comuns em `responsive_layout.py`; `estilo.QuadroRolavel` com rolagem horizontal/vertical condicional e eventos de roda isolados; `painel_ui` com grids bidirecionais. Formulários de licitação, provedor IA, despesas, empresa/logística, configurações Dashboard/Radar, item e Copiloto recebem rolagem. WhatsApp, Automações, Agente e Histórico testados em viewport 1090×584. Radar importação, análise IA e janelas financeiras compactados. Inclusão manual retirada de todas as entradas da interface: `App.nova_licitacao` abre Radar em modo cópia; diálogos de edição exigem ID. Funções de persistência preservadas.
Dashboard: indicadores com larguras equivalentes (diferença máxima de 1 px), altura uniforme; três blocos operacionais alinhados, Radar em matriz 2×2 e recentes em linha própria. Sobre 700×465, sem avatares redundantes, ações essenciais e PIX mantidos. Regressão global 499 testes, 484 aprovados, 15 ignorados, zero falhas; após os últimos ajustes, Dashboard 34 e Sobre 8 aprovados. Backup local em backups/ui_global_20261211_204213 e backups/sobre_clean. Não houve certificação física de todos os DPIs/monitores.
Copiloto contextual: modos do Radar e das abas do Mapa, diagnóstico inicial ao copiar, busca confirmada, memória local por item/licitação e parecer consolidado com dados salvos. Validação específica final: 23 testes de lógica e 3 de interface aprovados.
Auditoria do fluxo: regra de disputa copiada do Radar passa a ser o padrão das premissas do Copiloto e da Análise IA. Premissas já gravadas permanecem editáveis, com divergência sinalizada no parecer. Diagnóstico inclui mínimo e teto por item, lote ou valor global e situação do edital no cache local. Teste em SQLite temporário cobre Radar → cópia por lote → cotações → limite → edital encerrado.
Complemento da auditoria: parecer explica pendências por item e pede conferência do prazo se o edital copiado estiver sem essa informação no Radar local.

## Fase 00 — preparação do roadmap (2026-12-12)

- Backup completo em `C:\workspace\AtivaLICITEI_fase00_20261212_054853`. SQLite com integridade confirmada e esquema 18.
- A cópia oficial não tem metadados Git. Conferir as divergências locais antes de publicar na branch `dev/roadmap-estabilidade`.
- Inventário e decisões de dependências em `docs/FASE_00_AUDITORIA.md`.
- A regressão de referência aprovou 489 dos 504 casos descobertos, com 15 ignorados.
- Na Fase 01, o cliente do Radar passou a encerrar falhas TLS sem repetir a requisição. Os 12 testes direcionados do cliente HTTP passaram.
- Após a correção do Radar, a regressão isolada aprovou 490 dos 505 casos descobertos, com 15 integrações externas ignoradas.

## Fase 01 — validação de conectividade

- Dashboard: diagnóstico de timeout distinto de falha de conexão, com testes para a retentativa temporária e a interrupção após falha TLS.
- Inventário confirmado com `importlib.metadata` e `pip check`. Nenhuma dependência adicional nesta entrega.
- Consulte `docs/FASE_01_CONECTIVIDADE.md` para os cenários de Radar, Dashboard e Copiloto.
- Regressão isolada: 492 aprovados e 15 integrações externas ignoradas.

## Configurações adaptativas — 2026-12-12

- Rodapé em linha fixa da grade do diálogo. A área central recebe a expansão e as abas têm rolagem.
- Salvar e Ctrl+S atuam sobre a aba em exibição. Provedores de IA e credenciais preservam a persistência imediata das operações.
- A navegação retorna ao módulo anterior quando Configurações é fechada.
- Teste de interface em área útil simulada de 854 × 448, com verificação da gravação da aba Geral e preservação de campos enquanto se consultam as demais abas.

## Dashboard de licitações — 2026-12-12

- Os rankings contabilizam os registros da última busca em cache ou as licitações da carteira local. Modalidade é o agrupamento de categoria disponível. Registros sem UF ou modalidade aparecem como Não informado.
- Os indicadores, rankings e widgets operacionais reorganizam a grade conforme a largura. A visualização preserva as ações e os ciclos de atualização existentes.
- O resumo do sistema exibe contagens de licitações, itens e fornecedores e a versão do esquema SQLite. A mudança usa o banco e o cache existentes, sem migração.

## Tela Apoie — 2026-12-12

- O Dashboard abre o diálogo dedicado de contribuição. Os botões e links institucionais ficam na janela Sobre.
- O ReportLab existente monta o QR Code a partir do BR Code estático com CRC-16. A chave e o beneficiário vêm de creditos.py. O campo cidade usa CUIABA.
- O payload foi comparado com o vetor estático do manual do Banco Central. O teste de interface verifica o atalho, a chave e o QR Code em tela.

- O convite da tela Apoie foi centralizado em creditos.py. A altura acompanha o tamanho do texto e o diálogo usa a área útil do monitor.
- O QR Code e a chave ficaram visíveis a 100%, 125% e 150% de escala em um teste de geometria com área útil simulada de 1366 × 728.

- Sobre e Apoie compartilham a faixa de marca. A logo e o avatar são carregados dos ativos locais e o título fica centralizado entre eles.

## Cadastro do emitente — 2026-12-12

- FormEmitente reutiliza o cadastro da empresa e o FormEndereco. Os campos complementares e a autorização ficam na tabela de configurações existente. A gravação mantém o nome usado nos relatórios sincronizado e não requer migração.
- A busca de CNPJ usa timeout, valida dígitos verificadores no formato numérico ou alfanumérico e aproveita apenas campos comerciais. Só preenche o formulário. O ViaCEP continua atendendo a busca de endereço, com número confirmado pelo usuário.
- Para o contexto estruturado do emitente, provedores externos recebem município e UF por padrão. O cadastro completo é disponibilizado ao provedor de loopback ou a um provedor externo com as autorizações geral e específica.
- Referências técnicas: Manual do CNPJ alfanumérico da Receita Federal, documentação da BrasilAPI e integração ViaCEP existente. Serviços externos foram simulados na validação automatizada.

## Ordenação do Dashboard — 2026-12-12

- A faixa de clima, hora local e câmbio passou para a segunda linha do Dashboard. O panorama e os painéis operacionais ocupam as linhas seguintes, com o empilhamento compacto preservado.

## Validação com Pytest — 2026-12-12

- Pytest 9.2.0 instalado na .venv, com dependências declaradas em requirements-dev.txt. O manifesto de produção permanece separado.
- O parâmetro --pytest do executor isolado usa SQLite temporário, cofre simulado, rede externa bloqueada e carregamento automático de plugins desativado. Sem parâmetro, usa unittest.

- Pytest usa captura no nível do Python para evitar a incompatibilidade da captura por descritores com Tkinter no Windows.
- HTTPX 0.29.0 e Tenacity 9.2.1 foram instalados em uma pasta temporária de avaliação. O piloto com respostas simuladas conferiu Retry-After em HTTP 429, recuperação de HTTP 503, ausência de repetição em HTTP 400 e classificação do timeout de leitura.
- A migração do cliente de produção continua pendente de homologação da conectividade real e dos cenários de cancelamento, TLS e download em fluxo.

## Homologação do transporte — 2026-12-12

- Uma chamada pública a cada fonte (IBGE, PNCP, Compras.gov.br, Open-Meteo, PTAX e AwesomeAPI) terminou em timeout de leitura no ambiente atual. O limite de leitura do diagnóstico foi de seis segundos. A homologação das APIs segue pendente.
- O piloto local recusou o certificado HTTPS sem confiança e concluiu um download HTTPS de 1 MiB com o certificado de teste confiável. Fechou também uma leitura parcial.
- No teste com Tenacity, uma verificação do sinal de cancelamento antes da solicitação impediu uma segunda chamada após o primeiro HTTP 503. Nenhuma dependência de produção foi alterada.

## Bibliotecas de análise — instalação piloto (2026-12-12)

- Instaladas em C:\workspace\AtivaLICITEI_bibliotecas_piloto\site_analise: beautifulsoup4 4.15.0, pandas 3.1.2, PyMuPDF 1.28.2 e RapidFuzz 3.14.7. Execução com o Python 3.14.4 do ambiente virtual existente e PYTHONPATH limitado ao processo de avaliação.
- Amostras verificaram leitura de HTML, gravação e reabertura de Excel com agrupamento, extração de texto de PDF e correspondência de descrições. O pip check passou no aplicativo e no piloto.
- Regressão do aplicativo: 497 testes aprovados e 15 integrações externas ignoradas. Instalação piloto não altera as etapas de homologação do roadmap.

## Dependências do instalador — 2026-12-12

- `instalar.bat` instala os manifestos de aplicação e de desenvolvimento numa única operação, reaproveita uma .venv válida e valida conflitos com pip check.
- O instalador preserva a separação entre disponibilidade das bibliotecas e sua ativação nos módulos. O PyMuPDF é baixado pelo pip, com o licenciamento da dependência indicado no README.

## Empacotamento Windows — 2026-12-13

- `paths.py` separa os recursos empacotados da pasta gravável. O Worker usa o mesmo executável empacotado com `--worker`.
- O instalador preserva o perfil de dados. A primeira inicialização importa de forma consistente o banco de um caminho legado conhecido se o destino ainda não existir.
- O esquema só avança junto com a transação de migração. Instruções de build e homologação estão em BUILD_WINDOWS.md.

- A inicialização chama o formulário de emitente se a razão social ou o CNPJ estiverem faltando. Adiar mantém o cadastro pendente para a próxima abertura.

- O PyMuPDF foi removido dos requisitos e do empacotamento. O pypdf continua atendendo ao Radar e ao Copiloto. O Setup antigo deve ser substituído por uma compilação limpa.

## Atualização pelo instalador Windows

- Mantido o AppId da instalação original. O Setup usa o diretório registrado e oferece atualização ou cancelamento no modo interativo.
- O pipeline lê a versão de main.py. A compilação do script Inno foi validada com conteúdo de teste e versão 3.4. A instalação por cima de uma versão real ainda requer teste no computador de destino.

## Avisos de configuração e versão instalada

- O Dashboard mostra somente as pendências atuais. A verificação da IA considera configuração e permissões do provedor, sem tratar pausas temporárias ou cotas como pendência de cadastro.
- O Setup grava atualizado_em.txt na pasta do programa após a instalação. O Dashboard informa quando essa data não está registrada. A compilação do script Inno 3.3.1 foi validada com conteúdo de teste.
- O README público orienta usuários finais a procurarem o Setup em Releases. Ainda falta gerar e validar o Setup real v3.3.1 antes da publicação.

## Ícone do instalador 3.3.1

O Inno Setup distribui um ICO separado, derivado de `img/ativalicitei_icon.png`, para atualizar a aparência do instalador e dos atalhos usando a distribuição já compilada.
Validação: Inno Setup 7 compilou o instalador; SHA-256 do executável da aplicação permaneceu idêntico. Regressão isolada: 515 testes, 15 ignorados e nenhuma falha. Verificação visual do atalho pendente em instalação real.

## Radar de versões

Consulta pública ao endpoint releases/latest na abertura e a cada seis horas com o aplicativo aberto. A thread de rede entrega o resultado pela fila, e a interface atualiza o botão do Dashboard no loop Tkinter. A consulta manual está no menu Configurações. A atualização permanece a cargo do instalador oficial.
Validação do Radar de versões: 518 testes na regressão isolada, 503 aprovados e 15 ignorados. Os novos testes simularam comparação de versões, ausência de release, prévias, rascunhos e limite da API.

## Portfólio e Radar

Migração 19 com backup; interface em abas e triagem no Radar. Fichas Santana e PLUGMAIS confirmadas no SQLite de desenvolvimento. Testes focalizados e abertura Tkinter concluídos; regressão completa interrompida pela revisão automática devido a uma tentativa inesperada de telemetria externa.

Em 13/12/2026, quatro ofertas foram cadastradas ou atualizadas por fornecedor e modelo no banco de desenvolvimento. Condições e preços históricos ficam em observação comercial, fora do contexto de IA. Backup SQLite íntegro e chaves estrangeiras verificadas.

Produtos e Serviços têm abas, formulários e contexto de IA próprios. Os campos do serviço usam os dados complementares da tabela existente. Cinco testes focalizados passaram. Em uma cópia SQLite, o teste Tkinter abriu as fichas, salvou um serviço e reabriu seu escopo e sua unidade.

Mapa e Portfólio integrados pela migração 20. Custo opcional com equivalência de unidade, alternativa de execução própria para serviços e cópia da ficha ao salvar. Dezesseis testes do Mapa aprovados e verificação em Tkinter com salvamento de produto e serviço em cópia SQLite.

Checkbox Portfólio adicionado ao Radar. A busca usa todos os itens ativos e mantém os filtros oficiais. O botão de atualizar relê o catálogo para repetir a consulta. Oito testes focalizados e teste visual do controle no Tkinter aprovados. Consulta oficial ao vivo pendente.

Busca por Portfólio passou a consultar somente as descrições de itens oficiais, preservando os filtros. Validação com 31 testes focalizados sem falhas, incluindo natureza incompatível e coincidência restrita ao objeto.

Topo do Radar reorganizado antes da revisão funcional. Smoke Tkinter em 860x480, 1176x690, 1366x768 e 1920x1080. Suíte do Radar: 118 testes, 10 ignorados, nenhuma falha. A revisão funcional recomenda separar descoberta, evidência por item e decisão de copiar para cotação.

Viabilidade: seletor local usa primeiro a licitação ativa, com a primeira da lista como alternativa. O contexto por item combina fichas vinculadas e referências do catálogo, sem substituir o custo da cotação. Endereços e fornecedores não entram no novo bloco de contexto. Validação com 24 testes focalizados e troca real de duas licitações em Tkinter com cópia SQLite; parecer com provedor externo não executado.

A geração de parecer usa progresso indeterminado durante a espera pelo provedor. A fila informa a etapa no Tkinter. O encerramento restaura o seletor de licitação e direciona o sucesso para Relatório / Parecer. Validação em Tkinter com provedor simulado e 24 testes de viabilidade aprovados.

A composição fiscal é opcional e persiste nos dados complementares do produto. Campos vazios de encargos ativos bloqueiam a cópia do custo bruto. O motor usa valores informados, sem enquadrar NCM ou apurar tributos legais por conta própria. Validação: 27 testes focalizados e smoke Tkinter com cálculo, gravação e reabertura em cópia SQLite.

Ficha local da lousa AUROLA configurada para composição fiscal com destino MT, preço comercial preservado e tributos/frete a confirmar. Backup e integridade do SQLite verificados. Validação com 27 testes focalizados e simulação visual do rateio no Tkinter.

Migração 21 adiciona razão social e endereço dos fornecedores. O cadastro existente da AUROLA recebeu os dados do showroom e a razão social LEFORTE ELETRONICOS LTDA, sem alterar o vínculo com a lousa. SP é a UF cadastral, sem confirmação de UF de emissão. Backup verificado, 28 testes focalizados e smoke Tkinter com ViaCEP simulado.

Contexto fiscal do parecer inclui parcela conhecida do custo, tributos pendentes e cenários computados localmente. Verificados 52 testes e conferida a ficha real da Aurola com subtotal R$ 10.190,00, UF de emissão pendente e simulações de 10%/30%. Corrigidos os termos de busca da Aurola após backup local. Nenhuma consulta externa de IA executada.

Auditoria dos seis fornecedores locais. Endereços estruturados completados para Qualipix (Belo Horizonte/MG), Plugmais (Cuiabá/MT), Eletrônica Santana (São Paulo/SP) e filial Repremig (Serra/ES). Showroom Aurola preservado. Ponto BR ficou com referência cadastral em observação, aguardando confirmação do emitente da oferta FourServ. Backup SQLite verificado e vínculos, preços e chaves estrangeiras conferidos.

Ficha Santana DS-D5B65RB/A: preço histórico R$ 9.999,90 separado do custo corrente; endereço exibido pelo vínculo já existente. Backup SQLite, testes do Portfólio e abertura da ficha no Tkinter conferidos.

Ativação do Radar exige custo e venda positivos, categoria, fornecedor com cidade/UF, unidade e termos. Tarifas de entrada pendentes bloqueiam produto com fiscal ativo. Exclusão e proteção de vínculos verificadas em Tkinter com cópia SQLite. 146 testes executados, 10 ignorados e nenhuma falha. Nenhum produto do banco local está elegível nesta conferência; cadastro de serviços conserva a regra anterior.

Preparação da 3.4.0 com código e Inno Setup sincronizados. A compilação e homologação do instalador são etapas posteriores à publicação da branch de desenvolvimento.
Validação da versão candidata 3.4.0: 206 testes isolados, 196 aprovados e 10 ignorados, sem falhas. Build e homologação pendentes.

## Portfólio — CRUD completo (2026-12-13)

`portfolio.py`: excluir_item, excluir_categoria, definir_ativo, duplicar_item, preco_por_margem, aplicar_preco, importar_fichas/importar_fornecedores/importar_arquivo; salvar_item não descarta mais valores 0. `portfolio_ui.py`: busca e botões de CRUD em todas as abas, DialogoPreco, EditorFornecedor, calculadora de venda na ficha. Catálogos em `catalogos/` (incluídos no app.spec). Testes: tests/test_portfolio_crud.py. Backup do código anterior: backups/codigo_antes_portfolio_crud_20261213_165429.

## Mapa de cotação em páginas (2026-12-13)

Mapa de cotação reorganizado em três páginas na mesma área (`main.py`: `pg_lista`, `pg_itens`, `pg_item`; `mostrar_lista_licitacoes`, `abrir_itens`, `abrir_item`, `_voltar_mapa`, `etapa_mapa`). Removidos o combobox de licitação e as abas *Itens / Mapa* e *Resumo financeiro*. Dados da lista em `mapa_lista.py` (sem tkinter), interface em `mapa_lista_ui.py`. Sem migração. PR 4 mesclado na release/3.4.0. Regressão: 551 testes, as mesmas 2 falhas preexistentes, 15 ignorados.

## Backup e migração (2026-12-14)

Aba `Backup e migração` em `DialogoPercentuais` (main.py), `backup_ui.AbaBackup`. Exportação em `backup_manager.exportar` (banco pela API de backup do SQLite, travas e estado do Worker limpos, `journal_mode=DELETE` na cópia; `arquivos/exportacoes` e `arquivos/documentos_radar`; credenciais só com senha via `credenciais.exportar`; pacote cifrado por `backup_crypto`). Importação em `backup_restore` (`preparar` → `compatibilidade` → `importar`): cofre descartado quando a chave mestra/credenciais não abrem neste computador (`_cofre_legivel_aqui`), `radar_configuracoes.pasta_documentos` removida e `radar_documentos.arquivo_local` reescrito para a pasta padrão, `backup_historico` atual preservado, credenciais importadas depois de `esquecer_chave_em_memoria`, autoinício do Worker reaplicado no Windows. Migração 22. Regressão: 572 testes, as mesmas 2 falhas preexistentes (corrigidas no PR 10), 15 ignorados; `tests/test_backup.py` 18 testes.


## 2026-12-14 — Memória do Copiloto em Cotação

O prompt de pesquisa de mercado é carregado apenas em Cotação. A gravação continua pelas ações existentes do Mapa de Cotação e o Copiloto não confirma operações que não constem no contexto.


## 2026-12-14 — Cotação com IA

Pesquisa opcional reutiliza a busca web do Claude. A confirmação grava apenas ofertas com fontes citadas, fornecedor completo e posição disponível. O cadastro é reutilizado pelo CNPJ.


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

O módulo ocr_documentos.py centraliza renderização com PDFium e reconhecimento pelo RapidOCR. A instalação do motor foi bloqueada pela revisão automática devido a uma tentativa de telemetria externa.


## 2026-12-14 — Verificação do OCR no build

O PyInstaller verifica as dependências do OCR antes de criar o executável. O módulo apresenta uma mensagem de atualização se o motor estiver ausente.


## Cotação com IA — leitura do edital (2026-12-14)
`leitura_edital.py` (sem tkinter, reutilizável pelo Analisador IA): `ler_local` (pypdf; OCR via `ocr_documentos.OCRDocumento` se `ocr_disponivel()`; páginas sem texto em `Documento.sem_texto`), `partes_pdf` (faixas contíguas ≤ 20 páginas e ≤ 24 MB, divide ao meio), `montar_lotes` (texto ≤ 120 mil caracteres por pedido; uma parte de PDF por pedido), `extrair` (pede `autorizar(lista)` só para PDFs novos; cache `.leitura_ia/<sha>.json` ao lado do PDF; `messages.stream` + `output_config` json_schema; `verificar_limites` usa elegibilidade, limite de tokens/gastos do provedor e do Copiloto; registra `uso_ia` e `copiloto_consumo`), `normalizar` (arquivo/página fora do que foi enviado → pendente), `mesclar`, `cruzar` (Python; limiar de correspondência 0,3), `ficha_para_pesquisa`.
`cotacao_ia_fluxo.py` (sem tkinter): `validar`, `marcar_teto`, `gravar`, `localizar_documentos` (cache/download do Radar), `executar` (eventos etapa/linha/item). `cotacao_ia.py` só tem a janela; a autorização é pedida na thread da interface por fila + Event. A API aceita PDF base64 como bloco `document` (até 100 páginas por pedido com janela < 1M; ~1.500–3.000 tokens de texto + até 1.568 de imagem por página).
Validação: `tests/test_cotacao_ia.py` 29 OK (inclui TR_COMPRA_D_PETI real: 16 páginas sem texto; OCR RapidOCR leu todas, ~3 s/página). Leitura ao vivo pela API não validada nos testes automatizados (cliente simulado).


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


## Homologação 3.6.5

PyInstaller e Inno Setup concluídos. O instalador tem versão 3.6.5. A suíte de IA e Copiloto passou com 72 testes. A regressão geral em pasta isolada executou 634 testes, com 6 falhas e 18 ignorados. A publicação ficou pendente de homologação e de autenticação válida do GitHub (HTTP 401).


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

## Estabilidade e desempenho (2026-12-18)

App._encerrando marca o fechamento; main.widget_destruido() filtra TclError de widget morto (só log). Copiloto agrupa reposicionamentos em _agendar_posicao (40 ms, sem update_idletasks). relatorios carrega o OpenPyXL em _carregar_openpyxl(). Dashboard._na_tela() controla relógio e indicadores. radar_dados.interromper_sincronizacao_painel(): a busca manual cancela a sincronização do Dashboard. Dialogo integrado esconde o cabeçalho quando o conteúdo repete o título.

## Tela de carregamento na abertura — 2026-12-18 (v3.6.6)
Pedido do Leomar com mockup ("Carregando o sistema"). Base: PR 22 (`225797b`, estabilidade/desempenho e botão
verde-petróleo). Backup verificável do código do PC antes da instalação: `C:\AtivaLICITEI\backups\codigo_antes_carregamento_20261218_225338`
(21 arquivos, `MANIFESTO_SHA256.txt` conferido contra os originais). O banco não é alterado por esta entrega.

- `tela_carregamento.py` (novo): janela sem bordas em Canvas, escala do Windows, marca em PNG branco
  (`assets/logo_carregamento*.png`, gerados de `logo_original.png`). Não importa módulos pesados.
- `main.py`: importações das telas em `carregar_modulos(grupo)` (3 grupos), `App(inicializar=False)` +
  `App.etapas_inicializacao()` (gerador com 10 etapas reais, `ETAPAS` com mensagem e %), `App.revelar()`
  (maximizada de uma vez), `iniciar_com_carregamento()` (after_idle, falha → log + mensagem + saída 1), `main()`.
  `__getattr__` do módulo carrega sob demanda para acesso externo; `RodapeGlobal` e `DialogoPercentuais` chamam
  `carregar_modulos()`. `App()` sem argumentos continua síncrono (testes).
- Primeiro uso: Emitente aberto em `ao_concluir`, depois de `revelar()`. `--worker` inalterado (sem Tk).
- Testes: `tests/test_tela_carregamento.py` (16): importação leve, Worker sem Tk, hierarquia/percentual/escala 150 %
  e 1366 × 768, inicialização limpa, banco existente, sem internet, falhas simuladas (banco e tela inicial), `main()`
  com mensagem e código 1, Emitente depois da janela visível.
- Documentação: `docs/INICIALIZACAO.md`.
- Validação no Windows (PC, .venv, 2026-12-18): `validar_isolado.py` 659 testes, 4 falhas só em
  `tests/test_backup.py` (as mesmas do `regressao_365_reteste.log` de 17/12, anteriores a esta entrega; uma delas lê
  `data\backups` real porque o teste não isola a pasta portátil). `tests.test_tela_carregamento` 16 OK. Tempos reais com
  o banco do PC: 2,21 s (interface 0,84; Radar/Dashboard/IA 0,46; tela inicial 0,34; demais < 0,2). Fonte e
  executável (PyInstaller 6.22.3, `build\dist_carregamento`) abrem com a tela e revelam a janela maximizada e completa;
  o exe em pasta de dados nova abriu o Emitente com a janela visível. `AtivaLICITEI.exe --worker --uma-vez`: código 0,
  sem janela. Capturas em `docs\validacao_carregamento` (só no PC). A janela principal aparece um instante antes de a
  tela sair, de propósito, para não mostrar a área de trabalho entre as duas.


## Radar — detalhes do edital (2026-12-21)

Base `main` 3.6.6, commit ee7c6b70406b9e9db0f7a2476c9a2e05bc2a2f8f. Copiadas as fontes para área isolada antes da edição; hashes das fontes originais conferidos com os blobs do GitHub. Nenhum acesso ou alteração ao banco operacional, credenciais ou instalação Windows. Branch `feat/radar-detalhes-20261221` independente da correção de Voltar no mapa de cotações.

- `radar.py`: detalhes com quatro cartões, badge de situação atualizado a cada minuto, cronograma com encerramento, dados complementares roláveis, abas com contagens e rodapé fixo responsivo. Voltar preserva origem e detalhes durante a importação; alias `documentos` abre aba correta; portal valida URL HTTP(S).
- `dashboard.py` e `main.py`: retorno ao Dashboard quando origem, acesso pelo menu Radar volta à busca.
- `radar_pdf.py`: PDF persistente em exports/radar, com dados oficiais; nenhum custo interno, parecer de IA ou anexo original. Seleção explícita de contato ativo, validação de configuração/autorização, fila já existente (origem radar), cancelamento e remoção de PDF incompleto/recusado. Nenhum envio real nos testes.
- `tests/test_radar_detalhes.py`: 10 testes (9 aprovados, 1 requer display). Regressão isolada `validar_isolado.py`: 669 testes em 21,625 s, 561 aprovados, 108 ignorados, sem falhas/erros. Runtime Python 3.12, dependências existentes; diretório de pacotes do sistema acrescentado ao fim de sys.path para requests. Sem instalação de bibliotecas.
- Pendência: ambiente Linux não dispõe de display Tk funcional. Validar em Windows com DPI 100/125/150%, 1366×768 e 1920×1080, confirmar fluxos reais com destinatário de teste autorizado, conferir diferença da versão instalada antes do merge e gerar novo EXE/Setup. Ver `docs/RADAR_DETALHES.md`.
