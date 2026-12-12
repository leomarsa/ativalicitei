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
- [ ] Certificação visual em monitores 4K e múltiplos monitores.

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
