# Histórico de versões — AtivaLICITEI

Todas as versões preservam o banco de dados existente. As mudanças de estrutura são migrações numeradas
(`PRAGMA user_version`), com cópia de segurança automática antes de cada uma.

## Próxima versão — cache do Radar sem buscas repetidas (2026-12-29)

- **Busca mais restrita filtra o que já foi baixado**: trocar a palavra-chave, a modalidade, a faixa de valor ou
  escolher um estado/cidade dentro de uma busca completa e válida mais ampla (por exemplo, a do Brasil inteiro) não
  consulta as APIs de novo: o Radar filtra os registros guardados e grava o resultado como cache próprio, com a mesma
  validade da base. Fonte, situação e período precisam ser os mesmos; palavra-chave só pode ser mais restrita quando a
  fonte é só o PNCP (o Compras.gov.br filtra a palavra na própria API). `radar_dados.cobre` / `consulta_derivada`.
- **Atualização incremental**: até 24 h depois de uma consulta completa com os mesmos filtros (configurável em
  Configurações do Radar › Cache: desligada, 6, 12, 24 ou 48 h), atualizar pede às APIs só o que foi publicado desde
  o dia anterior ao da consulta (PNCP `/publicacao`, porque a `/proposta` não aceita data inicial; Compras.gov.br pela
  data de publicação) e junta com o resultado anterior, com prazos reavaliados e a versão nova prevalecendo. Depois do
  prazo, a consulta volta a ser completa e traz também cancelamentos e prazos alterados.
- **Aviso antes da busca nacional com o tempo esperado**: usa a duração da última consulta completa parecida (mesma
  fonte, situação e alcance) ou informa que a busca será incremental.
- Testes: `tests/test_radar_incremental.py` (11) e 2 testes de tela em `tests/test_radar_cache.py`.

## Próxima versão — telas sem travar durante buscas grandes do Radar (2026-12-18)

- **Banco sempre em WAL**: o banco do PC estava no modo DELETE (gravado assim pela importação de backup), e nesse modo a
  gravação de uma busca grande do Radar em segundo plano bloqueia as leituras da interface por até 30 s. Toda conexão
  agora confere o modo e volta para WAL, em que leitura e gravação não se bloqueiam.
- **Gravação do Radar em lotes de 400**, com uma consulta por lote em vez de uma por licitação: o banco é liberado a
  cada lote, mesmo numa busca nacional com dezenas de milhares de licitações.
- **Sincronização do Dashboard grava fora da interface**: antes as licitações eram gravadas na thread da tela.

## Próxima versão — Backup automático

- *Configurações › Backup e migração* ganhou **Backup automático**: diário ou semanal, horário, pasta e quantos
  guardar (padrão 7). Feito pelo Worker (a cada minuto) ou pelo programa aberto (a cada 15 minutos), com a mesma
  trava da exportação. Usa o pacote da exportação, sem senha e sem credenciais.
- Retenção apaga só os automáticos mais antigos da pasta configurada; manuais nunca. Falha espera 30 minutos.
- Histórico mostra a operação "Automático". Sem migração de banco. Guia: `docs/BACKUP.md`.
## Próxima versão — Veículos em Configurações

- Nova aba **Configurações › Veículos**, ao lado de Emitente, com o botão Salvar fixo da janela. O menu
  *Configurações › Veículos…* abre essa aba; o botão *Veículos…* da Logística continua abrindo o mesmo cadastro.
## Próxima versão — Central de Conectividade e Modo Offline · esquema 26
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

## 3.6.6 — tela de carregamento, estabilidade, desempenho e padronização visual (2026-12-18)

### Tela de carregamento na abertura

- **Tela de carregamento**: ao abrir o programa aparece uma janela compacta e centralizada (azul-marinho, destaque
  verde-petróleo, marca oficial) com "Carregando o sistema", a etapa em andamento e a barra com percentual. A janela
  principal fica oculta durante a preparação e aparece de uma vez, maximizada e pronta, sem piscar.
- **Progresso real**: dez etapas (módulos, banco de dados, credenciais, preferências, interface, licitações,
  Copiloto, tela inicial); 100 % só quando o Dashboard está pronto. Fluxo em `docs/INICIALIZACAO.md`.
- **Abertura responsiva e sem internet**: as etapas rodam pelo laço de eventos do Tk, na thread principal; Radar,
  clima, câmbio e versão continuam em segundo plano.
- **Falha na abertura**: a tela fecha, o erro vai para `logs\erros.log` com a etapa, e aparece uma mensagem clara.
- O cadastro do Emitente no primeiro uso abre depois que a janela principal está visível; o Worker
  (`--worker`) continua sem interface e agora nem carrega os módulos das telas.
- **Executável**: `app.spec` inclui `PIL._tkinter_finder` (o Pillow o carrega pelo módulo C e o PyInstaller não o
  detectava; no executável, os ícones do Dashboard falhavam com "No module named PIL._tkinter_finder").

### Estabilidade, desempenho e padronização visual

Análise geral do sistema com o código do PC e uma cópia do banco real (69 MB). Detalhes em
`docs/ANALISE_TECNICA_2026-12-18.md`.

- **Fim do "Erro inesperado: invalid command name .!frame"**: fechar o programa com uma tela integrada aberta
  (Portfólio, Composição de custos, Logística, Análise) disparava callbacks em widgets já destruídos (menu lateral,
  Copiloto, layout adaptável). A janela principal marca o fechamento e esses callbacks não fazem mais nada.
  Callbacks atrasados sobre widgets que já saíram da tela ficam só no `erros.log`, sem janela de erro; erros reais
  continuam aparecendo.
- **Troca de tela mais rápida**: o Copiloto chamava `update_idletasks()` (redesenho forçado da janela inteira) a cada
  troca de tela e a cada evento de redimensionamento, até ~1 s por tela no PC. Agora os pedidos são agrupados num
  único cálculo, feito quando a tela já está desenhada.
- **Abertura mais leve**: o OpenPyXL (e o NumPy que ele carrega) só é importado na primeira exportação/importação de
  planilha (~1,1 s a menos na abertura no PC); o `httpx` do radar de versões só na consulta em segundo plano.
- **Dashboard escondido não trabalha**: relógio (a cada segundo) e indicadores (a cada 5 min) só redesenham quando o
  Dashboard está à vista; os alertas de prazo continuam sendo gerados.
- **Radar: a busca do usuário não é mais bloqueada** pela sincronização automática do Dashboard ("O Dashboard está
  sincronizando…"). A busca manual cancela a sincronização (que repetiria a mesma consulta) e roda na hora; o aviso
  não fica mais preso se a sincronização terminar sem avisar.
- **Páginas integradas sem título duplicado**: quando a tela já mostra o próprio título (Logística, Composição de
  custos), o cabeçalho da página não o repete.
- **Botão principal em verde-petróleo em todas as telas** (antes conviviam o verde #16A34A e o verde-petróleo); o
  verde continua só em ícones e indicadores de situação.
- **Sem "Fechar" duplicado**: páginas integradas escondem o botão "Fechar" próprio, porque o rodapé já tem "Voltar".
- Testes: 5 módulos desatualizados após a integração das telas (Portfólio, Sobre, Copiloto, Radar, Mapa) foram
  ajustados ao comportamento atual; o teste do Copiloto, que travava a regressão, voltou a terminar. Novo
  `tests/test_estabilidade_ui.py`. Regressão isolada: 659 testes OK no Linux (18 ignorados por dependerem de rede/Windows); no Windows, 655 OK e as 4 falhas antigas de `test_backup.py` (o teste lê pastas reais de backup).

## 3.6.4 — Cotação com IA: mais pesquisa por item e releitura de trechos do OCR (2026-12-14)

Primeiro teste completo na DL 005/SMSOCIAL: leitura e extração funcionaram, mas nenhum preço foi gravado.

- **Cadastro do vendedor pela consulta pública do CNPJ** (`cadastro_cnpj.py`, BrasilAPI com dados da Receita): o Claude só precisa achar a oferta e o CNPJ do vendedor na loja; razão social, endereço, CEP, município, UF e telefone vêm da Receita, sem gastar buscas da IA. CNPJ inexistente, baixado, suspenso ou inapto recusa a oferta. Se a consulta estiver fora do ar, valem os dados da página da loja. No teste ao vivo, cada item custava US$ 1 a 2 porque as buscas iam atrás de endereço e telefone.
- **Pesquisa por item com páginas abertas**: até 8 buscas e até 5 páginas abertas por item com a ferramenta oficial `web_fetch` (anúncio, "quem somos", rodapé com CNPJ); a pesquisa encerra assim que houver uma oferta elegível dentro do teto. Links abertos também valem como fonte verificável. Antes de cada item, os limites de tokens/gastos configurados são conferidos.
- **"Ou similar" não é conflito**: trechos do mesmo item que só diferem por "ou similar/equivalente…" ou por um complemento no fim não deixam mais o item pendente (itens 2 e 5 da DL 005/SMSOCIAL); fica o texto mais completo.
- **O log diz a causa**: "Limite de busca por item atingido…" quando a ferramenta esgota, e "Oferta descartada: <motivo>" quando o Claude devolve uma oferta que não passa na validação (ex.: cadastro incompleto — falta telefone; link que não veio das páginas consultadas; CNPJ inválido). Antes aparecia só o comentário do modelo (caso do item 10).
- **Erros óbvios de OCR não travam mais o item**: quando a correção é inequívoca (ex.: "1 ½4" = 1/4"), a extração grava o valor corrigido com o trecho original e situação **conferir**; o item segue para a pesquisa e a janela pede conferência no documento.
- **Releitura pelo Claude**: se ainda restar requisito obrigatório ilegível numa página lida pelo OCR, o sistema oferece enviar **só essa página** como PDF para o Claude ler a imagem original (com autorização). Recusar não interrompe a cotação: o item fica pendente.

## 3.6.3 — Extração do edital em grupos de itens (2026-12-14)

### Correção

- **"resposta ilegível do Claude (resposta interrompida pelo limite de tokens)"** na *Extração técnica pelo Claude* do TR_COMPRA_D_PETI (16 páginas lidas pelo OCR local, 10 itens): a ficha técnica dos 10 itens não cabia numa única resposta. Agora a extração pede no máximo 4 itens por chamada, com limite de saída de 32 mil tokens; se mesmo assim a resposta for cortada, o grupo é dividido ao meio automaticamente (até 1 item por pedido) e os resultados são unidos. O texto do edital vai com cache de prompt, reaproveitado entre os grupos, e cada grupo fica no cache local de leituras. A cotação só para se um único item ainda não couber.

## 3.6.2 — Cotação com IA lê o edital e o Termo de Referência (2026-12-14)

### Correção

- **"requisição recusada pela API (HTTP 400): Schemas contains too many parameters with union types"** na etapa *Extração técnica pelo Claude* (visto no primeiro teste real, com o TR_COMPRA_D_PETI lido pelo OCR local): o esquema da resposta usava 30 campos anuláveis (`["string","null"]`), acima do que a API aceita em saídas estruturadas. O esquema agora não tem nenhum tipo união — campo ausente vem como texto vazio e página desconhecida como 0, convertidos em nulo/pendente pelo AtivaLICITEI — e um teste impede que uniões voltem (`leitura_edital.tipos_uniao`). O OCR local, o download e a autorização não mudaram.

### Cotação com IA

- Antes de pesquisar fornecedores, o botão **Cotação com IA** baixa (ou reaproveita do cache do Radar) os anexos oficiais do PNCP, com o Termo de Referência e o edital primeiro. O PDF é reconhecido pelo conteúdo, então anexos listados com título sem extensão funcionam; anexos compactados (.zip/.rar) são informados e ficam fora da leitura.
- Leitura em camadas (`leitura_edital.py`, módulo reutilizável): texto nativo com pypdf → OCR local (RapidOCR + ONNX Runtime) nas páginas digitalizadas → **leitura pelo Claude** das páginas que continuarem sem texto (por exemplo, quando o OCR local não está instalado). A falta do RapidOCR/ONNX não interrompe mais a cotação.
- Antes de enviar qualquer PDF ao Claude, a janela mostra os arquivos e as páginas, explica que serão enviados ao provedor e pede autorização. Só as páginas que não puderam ser lidas localmente são enviadas, como bloco `document` (PDF em base64) pela API oficial, em partes de até 20 páginas contíguas, com a numeração original informada ao modelo e conferida na resposta. Usa a mesma chave, autorizações, limites de tokens/gastos do provedor Claude e o limite mensal do Copiloto. Recusa, falta de internet, limite atingido ou resposta ilegível interrompem a cotação e informam o documento pendente.
- Extração técnica estruturada (JSON Schema) por item: número, quantidade, unidade, descrição, modelo de referência, requisitos obrigatórios, acessórios, garantia, certificações, prazo e local de entrega, cada informação com arquivo e página. Campo ausente fica nulo; ilegível fica pendente. As leituras ficam em cache ao lado do PDF (`.leitura_ia`), sem novo envio nem nova autorização ao repetir a cotação.
- Cruzamento em Python com os itens da licitação: divergências de quantidade e unidade são mostradas e vale o documento oficial; item não localizado, descrição que não corresponde, requisito obrigatório ilegível ou conflito entre trechos deixam o item pendente, e a pesquisa segue com os demais.
- A pesquisa recebe a ficha técnica extraída (com fontes) e procura primeiro a marca/modelo de referência e depois equivalentes. Ofertas acima do teto são marcadas em Python como **ACIMA DO TETO — referência de compra**. Ofertas com divergência técnica comprovada são descartadas.
- Gravação: reutiliza o fornecedor pelo CNPJ (ou completa um cadastro antigo de mesmo nome sem CNPJ), cadastra nome e razão social em caixa alta, preserva posições ocupadas, evita duplicatas (mesmo link ou mesmo fornecedor no item) e grava como cotação de compra, sem criar lances. As observações registram as páginas do edital usadas.
- Janela de progresso com as etapas Download › Leitura local › Leitura pelo Claude › Extração › Pesquisa por item › Gravação. Cancelar antes da gravação impede o lançamento. Ao final, lista os itens gravados e as pendências por item.

### Empacotamento

- `app.spec`: o OCR local (RapidOCR com modelos, ONNX Runtime e pypdfium2) entra no executável quando instalado na `.venv`. Sem ele, o build continua com aviso, desde que o SDK `anthropic` esteja presente (leitura pelo Claude); só para se nenhum dos dois existir.

### Testes

- `tests/test_cotacao_ia.py` (29 testes, banco isolado e cliente da API simulado): PDF com texto, PDF digitalizado sem OCR, falha do OCR, título sem extensão, divisão com numeração original, envio recusado, sem conexão, resposta ilegível, cache, limite de tokens, divergências, pendências, fornecedor já cadastrado, posições ocupadas, duplicatas, teto, cancelamento. TR_COMPRA_D_PETI real opcional via `ATIVALICITEI_PDF_TR_PETI` e `ATIVALICITEI_PDF_TEXTO`.

## 3.6.1 — Correção dos alertas do Dashboard (2026-12-14)

### Correções

- **"Erro inesperado: FOREIGN KEY constraint failed" a cada minuto, em qualquer tela** (visto em Cotações): o ciclo de agenda do Dashboard reaproveita o retrato dos indicadores tirado no último ciclo; depois que uma licitação era excluída, ele tentava gravar um alerta (prazo, cotação pendente…) para o id que não existe mais. Agora alertas de licitação excluída são descartados (os do Radar ficam, sem o vínculo) e uma falha nesse ciclo em segundo plano só vai para o `erros.log`, sem abrir janela de erro.

## 3.6.0 — Backup e migração; IA com memória do portfólio (2026-12-14)

### Backup e migração

- **Nova aba Configurações › Backup e migração** (também em *Arquivo* e no menu Configurações) para instalar o AtivaLICITEI em outro computador com tudo o que já existe.
- **Exportar**: um único arquivo com o banco inteiro (licitações, itens, cotações, fornecedores, portfólio, despesas, logística, Radar, automações, WhatsApp, Copiloto e todas as configurações), relatórios exportados e documentos do Radar, com manifesto e SHA-256 de cada arquivo, conferido antes de ser publicado.
- **Senha (recomendado)**: protege o arquivo inteiro com AES-256-GCM e leva as credenciais (chaves de API) cifradas; sem senha elas ficam de fora. Nunca há credencial em texto puro.
- **Importar**: confere a senha e a integridade numa pasta temporária, mostra origem, versão e resumo do conteúdo, para o Worker, guarda uma cópia do banco atual, descarta o cofre do outro computador (DPAPI), grava o banco numa transação do SQLite, corrige os caminhos dos documentos do Radar, re-cifra as credenciais com a chave do computador novo e reinicia o programa. Qualquer falha recoloca os dados anteriores.
- *Só verificar um backup* confere um arquivo sem alterar nada; histórico de exportações e importações na própria aba.
- A importação **lista sozinha os backups encontrados** na pasta de backups do computador, nas pastas `data\backups`/`backups` ao lado do programa instalado, na Área de Trabalho, Downloads, Documentos (também do OneDrive) e na raiz de pendrives e discos (D: a Z:); *Procurar arquivo…* continua disponível.
- Também importa **cópias simples do banco** (`.sqlite3`/`.db`, como as de *Cópia rápida do banco* e as automáticas antes de migração), sem arquivos nem credenciais.
- Correção: ao reiniciar depois de importar, eventos pendentes da janela (Copiloto, menu lateral, Configurações) não abrem mais várias janelas "Erro inesperado: bad window path name".
- Correção: a importação falhava com "PermissionError [WinError 5] Acesso negado" ao substituir um documento do Radar já existente (bloqueado por antivírus/indexador ou somente leitura). Agora arquivos iguais são mantidos, a substituição tenta de novo e tira o "somente leitura", e um documento que continua em uso fica como estava, com aviso, sem impedir a importação dos dados.
- Bloqueia backup de banco mais novo que o programa; banco mais antigo é migrado ao reiniciar.
- Banco: migração **22** (`backup_historico`). Novos módulos `backup_manager.py`, `backup_restore.py`, `backup_crypto.py` e `backup_ui.py` (reaproveitados da Central de Backup do PR 1). Documentação em `docs/BACKUP.md`.
- Correção: fechar uma janela própria (ex.: *Percentuais*) enquanto o balão de dica do Copiloto estava por cima dela fazia aparecer "Erro inesperado — bad window path name" ao trocar de tela ou abrir *Configurações*. O balão some junto com a janela e o Copiloto descarta a referência antes de reposicioná-lo.

### IA com memória do portfólio

- **Todas as IAs passam a conhecer o portfólio da empresa pelas duas fontes**: o texto *Portfólio da empresa* (Agente de IA / Radar) e as fichas de produtos e serviços da janela Portfólio. O bloco entra nas instruções permanentes de todos os provedores (análise do Radar, viabilidade, Dashboard, Agente do WhatsApp e Copiloto).
- Preços, custos, impostos e fornecedores **não** são enviados: a IA sabe o que a empresa oferece, não quanto custa. Fichas em rascunho aparecem marcadas como tal.
- A análise de uma licitação no Radar e no WhatsApp recebe o texto do portfólio e as fichas que combinam com o objeto e os itens.
- Logo do menu lateral centralizada e 50% maior (redimensionada com Pillow, sem serrilhado).
- A pontuação de compatibilidade do Radar usa o texto e também os nomes e termos de busca das fichas **ativas**; já funciona quando só há fichas cadastradas.

## 3.5.0 — Mapa de cotação em páginas e Copiloto no menu (2026-12-13)

- **Nova navegação do Mapa de cotação em três níveis**, com trilha clicável *Licitações › Licitação › Item* e Alt+← para voltar:
  1. **Licitações**: grade com número, órgão, objeto, abertura com contagem regressiva, status, itens, progresso das cotações (■■□□□ 2/5), valor do edital, lucro, margem, alertas, venda e município. Busca, filtro por status (padrão *Em andamento*, sem as perdidas/canceladas/arquivadas), ordenação por coluna, menu de contexto e indicadores no topo. Duplo clique ou Enter abre os itens.
  2. **Itens da licitação**: título e status da licitação, os quatro indicadores financeiros sempre visíveis, ações da licitação (Composição de custos, Logística, Análise, Relatório estratégico, IA) e o grid de itens em altura total, com edição direta das cotações, filtros, visões e Ferramentas.
  3. **Item**: Detalhes, Portfólio, Cotações, Composição de custos, Precificação e Simular lance em tela cheia, com *Item anterior / Próximo item*, *Editar dados do item* e *Voltar aos itens*.
- Removidos o combobox de licitação e as abas mistas *Itens / Mapa* e *Resumo financeiro*; nenhuma função foi retirada.
- *Licitações › Consultar licitações*, *Relatórios › Visão geral* e os atalhos do Dashboard abrem a nova página (filtros do Dashboard aparecem como aviso removível).
- Duplo clique numa coluna que não é de cotação e Enter abrem o item; *Editar item* continua abrindo o cadastro.
- Copiloto reconhece a nova etapa *Lista de licitações*.
- Novos módulos `mapa_lista.py` (dados, sem tkinter) e `mapa_lista_ui.py`; sem mudança no banco de dados.
- **Copiloto fixo no menu lateral**: o avatar (imagem do agente em fundo transparente) saiu de cima do conteúdo e fica centralizado no espaço azul livre abaixo de *Sair*, com flutuação suave, sombra e a legenda *Copiloto IA* (ao passar o mouse ele "levanta" e para; animação desligável em *Configurações › Copiloto IA*). O painel de conversa continua abrindo do lado direito.
- **Dica de cada tela**: ao abrir uma tela (Dashboard, Radar, Licitações, Portfólio, cada etapa do Mapa de cotação, Despesas, Logística, Viabilidade, Relatórios, Automações, WhatsApp, Configurações) o Copiloto mostra uma dica curta de uso, em rodízio a cada visita. Alertas do contexto (ex.: prazo do edital) têm prioridade. Em telas que abrem em janela própria (Portfólio, Despesas…) o balão aparece por cima dela. Opção *Dica de uso ao abrir cada tela* para desligar.
- O avatar ajusta o tamanho ao espaço disponível (menor com o menu recolhido ou na densidade Compacta), continua visível com o painel aberto (clique abre/fecha) e o balão de dicas aparece logo à direita do menu. O arraste e a opção *Voltar à posição padrão* foram retirados; a posição antiga salva é ignorada.
- Correção: recolher e expandir o menu lateral não desloca mais a logomarca e os itens para cima.
- Catálogo `ativa_servicos.json` com 9 serviços próprios (rascunho, sem preço) a partir do texto "Portfólio da empresa"; AtivaSGA passa para a categoria Sistemas de atendimento.

## 3.4.0 — Portfólio: cadastro completo (2026-12-13)

- Todas as abas do Portfólio com busca e botões visíveis de incluir, editar e excluir: Produtos, Serviços, Fornecedores e Categorias.
- Produtos e Serviços: filtro por situação no Radar, seleção múltipla, Duplicar, Ativar / desativar, Excluir (também serviços) e contador de registros.
- **Formar preço de venda**: calcula a venda pela margem desejada após imposto (mesma fórmula da coluna Margem), com prévia e gravação em lote; a ficha também ganhou "Calcular venda" e margem resultante em tempo real.
- Fornecedores editados dentro do Portfólio (com Buscar CEP) e coluna de itens vinculados; categorias com contagem de uso e exclusão protegida.
- **Importar fichas** (JSON) com fornecedores e categorias; catálogos em `catalogos/`: Totens Qualipix 32″/43″/55″, Totem Novalogi FT3 (com o fornecedor NOVALOGI) e o serviço AtivaSGA (fornecedor ATIVA SOLUÇÕES TECH). Fichas entram como rascunho e não duplicam se reimportadas.
- Correção: imposto, custo ou venda iguais a 0 não são mais apagados ao salvar a ficha.

## 3.4.0 — Portfólio, Radar e Viabilidade

- Portfólio com fichas de produtos e serviços, endereços de fornecedores, custo fiscal e frete por unidade ou rateado.
- Radar pesquisa itens oficiais a partir de serviços ativos e produtos com cadastro comercial completo.
- Mapa de cotação vincula fichas e oferece cópia do custo quando a unidade coincide.
- Viabilidade permite escolher a licitação e reúne localização, composição fiscal, cenários e parecer com IA com indicador de andamento.
- Atualização Windows com migrações SQLite e backup, ícone nos atalhos e aviso sobre novas versões no GitHub.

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


## Preparação do roadmap — 2026-12-12

- Inventário das dependências, backup completo e verificação de integridade do SQLite.
- Comparação da cópia local com a main e preparação da branch de desenvolvimento.
- Registro técnico da Fase 00 em `docs/FASE_00_AUDITORIA.md`.
- Radar: falhas de validação do certificado HTTPS são informadas sem retentativa. A correção foi validada com uma falha TLS simulada.

## Estabilidade do Dashboard — 2026-12-12

- O Dashboard diferencia tempo limite de falha de conexão e mantém as retentativas existentes para falhas temporárias.
- Novos testes do cliente externo cobrem tempo limite e interrupção imediata em falhas TLS.

## Configurações adaptativas — 2026-12-12

- Diálogo menor com abas roláveis e rodapé fixo para salvar ou fechar.
- Salvar na aba Geral persiste seus campos. IA e Segurança confirmam as operações gravadas pelas próprias ações.
- O menu lateral destaca Configurações até o fechamento do diálogo.

## Panorama do Dashboard — 2026-12-12

- Indicadores operacionais no topo com grade responsiva.
- Top 10 por UF e modalidade, com seletor de fonte, recorte e aviso de resultado parcial.
- Resumo da base SQLite no Dashboard. Clima, relógio e câmbio movidos para a área inferior.

## Tela Apoie — 2026-12-12

- O atalho Apoie abre uma janela compacta com QR Code Pix, beneficiário e chave selecionável.
- O QR Code é gerado localmente, com valor livre e a chave Pix já cadastrada.

- A tela Apoie traz um convite breve à contribuição, com informação sobre gratuidade, finalidade e valor livre.

- Os diálogos Sobre e Apoie usam um cabeçalho compacto com a logo oficial e o avatar do Copiloto.

## Cadastro do emitente — 2026-12-12

- Nova aba Emitente em Configurações, com o cadastro único já usado pela Logística.
- Busca de CNPJ pela BrasilAPI e endereço por CEP pelo ViaCEP. Campos podem ser revisados antes da gravação.
- Copiloto e análise de licitações passam a receber dados do emitente de acordo com o provedor e as permissões.

## Organização do Dashboard — 2026-12-12

- Dashboard: clima, hora local e câmbio aparecem abaixo dos indicadores principais.

## Validação com Pytest — 2026-12-12

- Pytest é uma dependência de desenvolvimento. Execute `validar.bat --pytest` para usar a suíte existente com o isolamento do aplicativo.

## Homologação do transporte — 2026-12-12

- Piloto HTTPX e Tenacity ampliado com verificação TLS, download em fluxo e cancelamento antes da próxima tentativa.

## Bibliotecas de análise em avaliação — 2026-12-12

- BeautifulSoup, Pandas, PyMuPDF e RapidFuzz disponíveis no piloto local. A instalação e os testes de amostra foram concluídos, sem alterar o manifesto do aplicativo.

## Dependências do instalador — 2026-12-12

- Instalador Windows inclui HTTPX, Tenacity, BeautifulSoup, Pandas, PyMuPDF e RapidFuzz, além de APScheduler, OpenPyXL e Pytest.
- A instalação valida conflitos de dependências antes da regressão.

## Empacotamento Windows e atualização segura — 2026-12-13

- Configuração PyInstaller e Inno Setup com dados persistentes no perfil do usuário.
- Migrações SQLite transacionais, com backup pela API SQLite e retenção dos dez backups automáticos mais recentes.

- A primeira abertura solicita o cadastro do emitente, com busca por CNPJ e CEP e opção de configurar depois.

## Distribuição Windows — remoção do PyMuPDF

- PyMuPDF removido do manifesto e excluído do build. O instalador recusa empacotar uma saída antiga com a biblioteca.

## Atualização pelo instalador Windows

- O Setup detecta uma instalação existente, oferece atualizar ou cancelar e preserva a pasta de dados do usuário.
- O instalador recebe a versão declarada em `main.py` e impede instalar uma versão inferior quando consegue comparar com a versão registrada.

## AtivaLICITEI 3.3.1

- Dashboard exibe pendências do emitente e da IA até a configuração, com atalhos para as abas correspondentes. O Radar permanece disponível.
- Dashboard mostra a versão em execução e a data da última instalação ou atualização registrada pelo Setup.
- README separa o instalador Windows para usuários finais da instalação pelo código-fonte para usuários avançados.

## Instalador 3.3.1

- Ícone da marca no Setup, na Área de Trabalho e no Menu Iniciar.

## Em desenvolvimento — Radar de versões

- O Dashboard sinaliza versões estáveis mais recentes publicadas no GitHub e permite abrir a página de lançamentos.

## Em desenvolvimento — Portfólio

- Cadastro de produtos e serviços com ficha técnica, valores e vínculos a categorias e fornecedores. Busca pelo Portfólio no Radar e fichas candidatas na análise de edital com IA.

- O Portfólio exibe observações comerciais por item para registrar condições da oferta e preços históricos.

- Portfólio separa Produtos e Serviços em abas e fichas próprias. A busca considera a unidade de medição e destaca objetos com medição mista.

- Mapa de cotação vincula ofertas de produtos e serviços do Portfólio, exibe fornecedor somente para leitura e guarda a ficha aplicada com a cotação.

- Radar usa o checkbox Portfólio para pesquisar todos os produtos e serviços ativos pela ação Buscar licitações.

- O modo Portfólio do Radar cruza o catálogo com as descrições dos itens oficiais e respeita a natureza de produto ou serviço quando informada.

- Cabeçalho do Radar reúne palavra-chave, Portfólio e ação de busca na mesma faixa. Filtros oficiais ficam em uma linha, com filtros avançados e indicadores recolhíveis.

- Viabilidade tem seletor de licitação, ações de parecer e exportação agrupadas e painel das fichas e localização consideradas pela IA.

- Viabilidade exibe progresso animado por etapa e tempo decorrido ao gerar o parecer, e abre o resultado quando concluído.

- A ficha de produtos ganhou composição fiscal unitária, custo de entrada, DAS após exclusões e simulação de lance mínimo. O Mapa usa o custo final quando solicitado.

- Campo de frete da compra em destaque na ficha fiscal, com opção de rateio pela quantidade.

- Fornecedores têm razão social, endereço estruturado e busca de CEP. A ficha fiscal do produto mostra a localização cadastrada e permite copiar a UF para o campo de emissão.

- O parecer recebe a composição fiscal por item e os cenários calculados localmente, com tributos pendentes e comparação de teto por unidade equivalente.

- Ficha do produto exibe o endereço do fornecedor vinculado e permite registrar preço histórico separado do custo de compra.

- Produtos incompletos ficam fora da busca pelo Portfólio. A aba Produtos ganhou exclusão com proteção de referências em cotações.


## 2026-12-14 — Memória do Copiloto em Cotação

O Copiloto do Mapa de Cotação passa a aplicar critérios de pesquisa, identificação de fornecedores e revisão de ofertas.


## 2026-12-14 — Cotação com IA

O botão Cotação com IA pesquisa ofertas, apresenta uma prévia e grava cotações aprovadas vinculadas aos fornecedores.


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

A Cotação com IA usa OCR como alternativa para páginas digitalizadas, mantendo a extração de texto nativo para os demais PDFs.


## 2026-12-14 — Verificação do OCR no build

O PyInstaller verifica as dependências do OCR antes de criar o executável. O módulo apresenta uma mensagem de atualização se o motor estiver ausente.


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
