# Histórico de versões — AtivaLICITEI

Todas as versões preservam o banco de dados existente. As mudanças de estrutura são migrações numeradas
(`PRAGMA user_version`), com cópia de segurança automática antes de cada uma.

## 3.5 — Central de Backup e Restauração (2026-12-13) · esquema 20
- `backup_manager.py`, `backup_dados.py`, `backup_crypto.py`, `backup_restore.py`, `backup_ui.py`: backup rápido
  (banco pela API de backup do SQLite) e completo (programa, recursos, documentos, dependências exatas), pacote ZIP
  com manifesto e SHA-256 de cada arquivo, montado em pasta temporária e publicado só depois de verificado.
- Proteção opcional por senha (AES-256-GCM em blocos autenticados + Argon2id/scrypt); exportação opcional das
  credenciais com a mesma senha; nenhuma senha gravada no banco.
- Backup automático pelo Worker (diário/semanal/mensal, recupera o horário perdido), antes de atualizar
  (`instalar.bat`) e ao encerrar; retenção 7/4/3 que nunca apaga a última cópia íntegra nem backups manuais.
- Assistente de restauração em 12 passos: extração protegida contra caminhos maliciosos e links, conferência de
  compatibilidade, backup preventivo, parada do Worker, cópia transacional do banco, validação e reversão automática.
- Tela no padrão do mockup (cartões, criar backup, backup automático, histórico), em *Configurações* e no menu
  *Arquivo*; avisos pelo Copiloto e, opcionalmente, pelo WhatsApp para destinatários autorizados.
- Migração 20: `backup_config`, `backup_historico`, `restauracao_historico`, `backup_execucao`.

## 3.4.2 — Logística e deslocamento no padrão visual atual (2026-12-13)
- Cabeçalho azul-marinho com a logomarca oficial e atalhos discretos para *Configurações › Emitente* e *Veículos*.
- Cartões de indicadores com faixa de cor e ícone; etapas do fluxo (origem, veículos, destino, trajetos) mostram o
  que falta e levam ao lugar certo com um clique; resumo e pendências sempre visíveis em 1366×768.
- Botões principais em verde. Os cálculos, os lançamentos na Composição de custos e os dados não mudaram.

## 3.4.1 — Configurações reorganizadas e testes isolados (2026-12-13)
- **Configurações**: a barra *Salvar / Cancelar* fica sempre visível (antes sumia quando a aba de IA era mais alta que
  a tela com a escala do Windows). Abas longas ganharam rolagem; fechar com alterações pede confirmação.
- **Emitente** (empresa, tributos e capital de giro, locais de saída, rotas e mapas) e **Veículos** saíram da janela
  Logística e deslocamento e viraram abas de Configurações, sem migração de dados (as tabelas são as mesmas).
  *Salvar* grava só o que mudou; tributos alterados continuam marcando as análises como desatualizadas.
- Testes isolados do computador real (`tests/isolamento.py`): nenhum teste lê, grava ou apaga credenciais do
  Gerenciador de Credenciais do Windows, nem usa o banco, as pastas ou o registro reais.

## 3.4 — Central de Conectividade e Modo Offline (2026-12-11) · esquema 19
- `conectividade.py`, `conectividade_dados.py`, `conectividade_ui.py`: diagnóstico por DNS + HTTPS + latência em
  vários destinos, estados ONLINE/INSTÁVEL/OFFLINE/VERIFICANDO/INDETERMINADO, estados de serviço (disponível,
  indisponível, tempo esgotado, limite, autenticação, não configurado), cache de 30 s, tentativas limitadas,
  circuit breaker e estado compartilhado entre programa e Worker.
- Radar: alerta “Sem acesso à internet” (Tentar novamente / Consultar cache / Fechar) e cache preservado em quedas.
- IA suspensa sem internet, sem trocar de provedor; Copiloto em modo offline.
- WhatsApp: fila mantida sem duplicar; envio incerto vai para revisão humana; mensagens distintas para sem
  internet, instância desconectada e servidor fora do ar.
- Worker suspende e retoma as tarefas externas; Dashboard mostra valores com a data, marcados como desatualizados.
- Indicador colorido no rodapé e Central de Conectividade com histórico (30 dias) e configurações.

## Em desenvolvimento — Adaptive UI (2026-12-11)
- Gerenciador central de densidade automática, compacta, normal e confortável; preferência em `ui_densidade`.
- Menu lateral recolhível e Radar com filtros avançados e indicadores recolhíveis, tabela expansível e ações no rodapé.
- Diálogos centralizados na área útil do monitor; estilos TTK compartilhados.

- Mapa de cotação: cabeçalho e indicadores compactos, painel de edição com foco alternável, rolagem em abas e ações de gravação protegidas do avatar.

- Mapa de cotação: sete abas de trabalho em tela cheia, eliminando a divisão vertical; grid principal e despesas acessíveis, seleção e alterações não salvas preservadas entre abas.

- Radar: espera adaptativa após HTTP 429, pausa compartilhada por servidor no processo, preservação de páginas válidas e resultados locais parciais identificados.
- Dashboard e menu: ícones lineares originais, destaque suave de navegação, cards compactos e cabeçalho reorganizado.

- Interface global: tokens de densidade compartilhados, formulários e grids com rolagem bidirecional, espaçamentos e cabeçalhos alinhados.
- Inclusão de licitações exclusiva via busca e cópia no Radar; cadastro manual retirado da interface, edição preservada.
- Dashboard: cards financeiros uniformes, blocos alinhados e métricas do Radar em 2×2; recentes em linha própria.
- Sobre: apresentação compacta de versão, licença, desenvolvedor, contatos e apoio voluntário.

## 3.3 — Estabilização Windows (2026-12-11)
- Isolamento do cofre legado Windows e validação dos backends de criptografia.
- Cancelamento de callbacks Tkinter e testes de regressão.
- Instalador verifica o retorno; validação isolada em `validar.bat`.
- 487 testes: 472 aprovados, 15 ignorados, zero falhas e erros.
- Consulte `MEMORIA_AJUSTES.md` para continuidade do desenvolvimento.

## 3.3 — Sobre e Apoio ao Projeto (2026-12-11)
- Nova janela **Sobre o AtivaLICITEI** (`sobre_ui.py`): logomarca oficial, avatar do Copiloto, versão atual, licença
  MIT, versão da estrutura do banco e botões WhatsApp, E-mail, GitHub, Documentação e Versões disponíveis.
- Card **Apoie o AtivaLICITEI**: beneficiário, tipo de chave, chave PIX, **Copiar chave PIX** com confirmação e
  agradecimento, **Compartilhar projeto** (copia o endereço do repositório). Contribuição sempre voluntária.
- Dashboard: botão discreto **♡ Apoie o projeto** com a dica "Ajude a manter o AtivaLICITEI gratuito"; abre a janela
  Sobre com o card de apoio em destaque. Sem avisos automáticos.
- Rodapé: "Desenvolvido por Leomar Soares de Almeida" abre a janela Sobre.
- Janela de instância única, funciona offline, fecha com Fechar, ✕ ou ESC e rola em telas pequenas.
- Contatos, PIX, licença e textos centralizados em `creditos.py`.

## 3.2 — Segurança e Credenciais (2026-12-11) · esquema 18
- Cofre central (`credenciais.py`): chaves de API cifradas no SQLite com AES-256-GCM e chave mestra aleatória
  protegida pela DPAPI do Windows; migração verificada do Gerenciador de Credenciais; tela
  *Configurações › Segurança e Credenciais*; exportação protegida por senha.

## 3.1 — Copiloto AtivaLICITEI (2026-12-11) · esquema 17
- Assistente contextual com avatar flutuante, painel integrado, dicas locais e apoio às cotações.

## 3.0 — Mapa de cotação inteligente (2026-12-11) · esquema 16
- Edição rápida no mapa, replicação entre itens idênticos, referências de preço do Compras.gov.br e pedidos de cotação.

## 2.9 — Monitoramento por itens (2026-12-10) · esquema 15
- Produtos e serviços monitorados nos itens das contratações; 2.9.1: copiar para cotação e favoritas.

## 2.8 — Cadastro de automações (2026-12-10) · esquema 14
- Central de Automações, modelos, alertas agrupados, menu lateral e rodapé padronizados.

## 2.7 — WhatsApp Connect, Worker e Agente de IA (2026-12-10) · esquema 13
- Evolution API, Radar Automático, Worker em segundo plano e agente pelo WhatsApp.

## 2.6 — Cache inteligente do Radar (2026-12-10) · esquema 10
## 2.5 — Provedor Claude — Anthropic (2026-12-10) · esquema 9
## 2.4 — Dashboard (2026-12-10) · esquema 8
## 2.3 — Radar Licitei (2026-12-10) · esquema 7
## 2.2 — Base de conhecimento da IA e análise complementar · esquema 6

