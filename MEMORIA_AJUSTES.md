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
