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

## Preparação da 3.4.0

Migrações 19 a 21, Portfólio integrado a Radar, Mapa e Viabilidade, custo fiscal, seleção de licitação, progresso do parecer e radar de versões. Artefatos de execução e dados comerciais ficam na instalação local.
Validação da versão candidata: 206 testes isolados, 196 aprovados e 10 ignorados, sem falhas. Build e homologação pendentes.

## Portfólio — CRUD completo (2026-12-13)

`portfolio.py`: `excluir_item` (produto ou serviço, bloqueado se vinculado a cotação), `excluir_categoria`, `definir_ativo`, `duplicar_item`, `preco_por_margem` (inversa de `margem()`, arredonda para cima), `aplicar_preco`, `importar_fichas`/`importar_fornecedores`/`importar_arquivo`. `_dados_edicao` converte valores do banco em Decimal antes de regravar (evita reinterpretação pt-BR). `salvar_item` não descarta mais valores 0. `portfolio_ui.py`: `JanelaPortfolio` com busca, filtro de situação e barra de ações por aba; `DialogoPreco`; `EditorFornecedor`; calculadora de venda na aba Valores. Catálogos em `catalogos/` (incluídos no `app.spec`). Testes: `tests/test_portfolio_crud.py` (banco temporário). Regressão: 548 testes, 2 falhas preexistentes (test_interface_v30 edição com Tab e test_sobre instância única, iguais antes da mudança), 15 ignorados.

## Mapa de cotação em páginas (2026-12-13)

Mapa de cotação reorganizado em três páginas na mesma área (`main.py`: `pg_lista`, `pg_itens`, `pg_item`; `mostrar_lista_licitacoes`, `abrir_itens`, `abrir_item`, `_voltar_mapa`, `etapa_mapa`). Removidos o combobox de licitação e as abas *Itens / Mapa* e *Resumo financeiro*; `JanelaLicitacoes` continua em `licitacoes.py` mas a interface usa a página nova. Dados da lista em `mapa_lista.py` (sem widgets), interface em `mapa_lista_ui.py`. Sem migração. Regressão: 551 testes, as mesmas 2 falhas preexistentes, 15 ignorados.

## Memória do portfólio para as IAs (2026-12-13)

`portfolio_memoria.py` junta as duas fontes: `radar_dados.obter("portfolio")` (texto livre) e `portfolio.itens()` (fichas). `bloco()` gera o texto (limites: 4.000 caracteres de texto, 80 fichas, 9.000 no total; sem compra/venda/imposto/fornecedor) e entra em `conhecimento_ia.instrucoes()` via `memoria_portfolio()` (antes de `REGRAS_FIXAS`) e em `copiloto_ia.instrucoes()`. `contexto_licitacao(reg, itens)` (texto + `portfolio.contexto_ia`) substitui a junção feita em `radar.py` e passa a ser usado por `agente_whatsapp.py`. `compatibilidade.portfolio()` agora devolve `termos_busca()` (texto + nome e termos das fichas ativas), o que muda o hash e recalcula as pontuações guardadas. Sem migração. Testes: `tests/test_portfolio_memoria.py`. Regressão: 561 testes, as mesmas 2 falhas preexistentes, 15 ignorados.

## Backup e migração (2026-12-14)

Aba `Backup e migração` em `DialogoPercentuais` (main.py), `backup_ui.AbaBackup`. Exportação em `backup_manager.exportar` (banco pela API de backup do SQLite, travas e estado do Worker limpos, `journal_mode=DELETE` na cópia; `arquivos/exportacoes` e `arquivos/documentos_radar`; credenciais só com senha via `credenciais.exportar`; pacote cifrado por `backup_crypto`). Importação em `backup_restore` (`preparar` → `compatibilidade` → `importar`): cofre descartado quando a chave mestra/credenciais não abrem neste computador (`_cofre_legivel_aqui`), `radar_configuracoes.pasta_documentos` removida e `radar_documentos.arquivo_local` reescrito para a pasta padrão, `backup_historico` atual preservado, credenciais importadas depois de `esquecer_chave_em_memoria`, autoinício do Worker reaplicado no Windows. Migração 22. Regressão: 572 testes, as mesmas 2 falhas preexistentes (corrigidas no PR 10), 15 ignorados; `tests/test_backup.py` 18 testes.


## Cotação com IA — leitura do edital (2026-12-14)
`leitura_edital.py` (sem tkinter, reutilizável pelo Analisador IA): `ler_local` (pypdf; OCR via `ocr_documentos.OCRDocumento` se `ocr_disponivel()`; páginas sem texto em `Documento.sem_texto`), `partes_pdf` (faixas contíguas ≤ 20 páginas e ≤ 24 MB, divide ao meio), `montar_lotes` (texto ≤ 120 mil caracteres por pedido; uma parte de PDF por pedido), `extrair` (pede `autorizar(lista)` só para PDFs novos; cache `.leitura_ia/<sha>.json` ao lado do PDF; `messages.stream` + `output_config` json_schema; `verificar_limites` usa elegibilidade, limite de tokens/gastos do provedor e do Copiloto; registra `uso_ia` e `copiloto_consumo`), `normalizar` (arquivo/página fora do que foi enviado → pendente), `mesclar`, `cruzar` (Python; limiar de correspondência 0,3), `ficha_para_pesquisa`.
`cotacao_ia_fluxo.py` (sem tkinter): `validar`, `marcar_teto`, `gravar`, `localizar_documentos` (cache/download do Radar), `executar` (eventos etapa/linha/item). `cotacao_ia.py` só tem a janela; a autorização é pedida na thread da interface por fila + Event. A API aceita PDF base64 como bloco `document` (até 100 páginas por pedido com janela < 1M; ~1.500–3.000 tokens de texto + até 1.568 de imagem por página).
Validação: `tests/test_cotacao_ia.py` 29 OK (inclui TR_COMPRA_D_PETI real: 16 páginas sem texto; OCR RapidOCR leu todas, ~3 s/página). Leitura ao vivo pela API não validada nos testes automatizados (cliente simulado).
