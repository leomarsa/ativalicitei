<p align="center">
  <img src="img/AtivaLICITEI_logo.png" alt="AtivaLICITEI" width="340">
</p>

<h1 align="center">AtivaLICITEI</h1>
<p align="center"><strong>Inteligência comercial, gestão de custos e análise estratégica de licitações públicas</strong></p>
<p align="center">Uma solução desktop da Ativa Soluções Tech · Cuiabá/MT · Brasil</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776AB">
  <img alt="Tkinter" src="https://img.shields.io/badge/Interface-Tkinter-102B49">
  <img alt="SQLite" src="https://img.shields.io/badge/Banco-SQLite-003B57">
  <img alt="Windows" src="https://img.shields.io/badge/Plataforma-Windows-0078D4">
  <img alt="MIT" src="https://img.shields.io/badge/Licen%C3%A7a-MIT-16A34A">
</p>

[Recursos](#recursos-do-sistema) · [Galeria](#galeria-de-telas) · [Instalação](#instalação-windows) · [Documentação técnica](#estrutura) · [Licença](#licença)

**Quer apenas usar o AtivaLICITEI?** Veja como [baixar o instalador para Windows](#instalação-windows).


## Sobre o projeto

O **AtivaLICITEI** centraliza a busca de oportunidades, a cotação de fornecedores, a composição de custos e a análise de viabilidade econômica das licitações públicas brasileiras. Foi desenvolvido para apoiar empresas que precisam decidir quais itens disputar, quanto investir e até onde negociar sem comprometer sua rentabilidade.

### Recursos do sistema

| Módulo | Funcionalidade |
|---|---|
| Radar Licitei | Pesquisa de oportunidades por estado, município, modalidade e palavra-chave, com integração PNCP e Compras.gov.br. |
| Gestão de licitações | Cadastro manual ou cópia do Radar, seleção de itens e validação do agrupamento por lote. |
| Mapa de cotação | Comparação de até três fornecedores por item, preço, prazo, garantia e conformidade. |
| Despesas e logística | Custos diretos e indiretos, rateios, transporte, equipe técnica e deslocamentos. |
| Precificação | Preço de equilíbrio, margem mínima, simulação de lances e desconto máximo. |
| Inteligência artificial | Análise de edital, riscos, exigências e relatório estratégico com validação do motor financeiro. |
| Relatórios | Exportação em Excel e PDF, histórico e memória das análises. |
| Radar Automático | Monitores independentes por palavra-chave, estado, município, modalidade e valor, executados em segundo plano pelo Worker, com avisos sem duplicidade. |
| WhatsApp Connect | Integração com a Evolution API: alertas do Radar, relatórios em PDF e números autorizados. |
| Agente de IA | Consultas, compatibilidade 0–100, análise de edital e viabilidade pelo WhatsApp, com confirmação antes de importar ou alterar. |
| Segurança | SQLite local, backup completo criptografado com restauração assistida, chaves protegidas no Windows e autorização de uso de IA em nuvem. |

### Fluxo de trabalho

**Buscar no Radar → Visualizar edital → Selecionar itens → Cotar fornecedores → Consolidar custos → Simular margens → Avaliar viabilidade → Decidir participação.**

O sistema trabalha com valores monetários em `Decimal` e diferencia margem sobre faturamento de acréscimo sobre custo. Nenhum lance é enviado automaticamente.

## Galeria de telas

Capturas reais renovadas com dados demonstrativos em instalação isolada do AtivaLICITEI 3.3, sem credenciais ou dados de produção. O rodapé global apresenta **Desenvolvido por Leomar Soares de Almeida**. As janelas independentes mantêm a interface original.

![Logomarca oficial](telas/AtivaLICITEI_logo.png)

### 01 — Dashboard e apoio ao projeto

**Dashboard**

![Dashboard](telas/01_dashboard.png)

**Sobre o AtivaLICITEI**

![Sobre o AtivaLICITEI](telas/14_sobre.png)

**Apoie o projeto**

![Apoie o projeto](telas/15_apoie.png)

### 02 — Radar Licitei

**Radar Licitei**

![Radar Licitei](telas/02_radar.png)

**Detalhes e itens do edital**

![Detalhes e itens do edital](telas/20_detalhes_radar.png)

**Importação de itens**

![Importação de itens](telas/21_importacao_itens.png)

**Monitoramento por itens**

![Monitoramento por itens](telas/19_monitoramento_itens.png)

### 03 — Gestão de licitações e custos

**Licitações cadastradas**

![Licitações cadastradas](telas/03_licitacoes.png)

**Fornecedores**

![Fornecedores](telas/04_fornecedores.png)

**Mapa de cotação**

![Mapa de cotação](telas/05_mapa_cotacao.png)

**Composição de custos**

![Composição de custos](telas/16_despesas.png)

### 04 — Inteligência artificial

**Diagnóstico estratégico**

![Diagnóstico estratégico](telas/06_analise_ia.png)

**Cenários de margem**

![Cenários de margem](telas/23_margens.png)

**Configuração de provedores**

![Configuração de provedores](telas/22_configuracoes_ia.png)

**Copiloto IA**

![Copiloto IA](telas/18_copiloto.png)

**Agente de IA**

![Agente de IA](telas/10_agente_ia.png)

### 05 — Automação e WhatsApp

**Central de automações**

![Central de automações](telas/07_automacoes.png)

**Cadastro de automação**

![Cadastro de automação](telas/08_cadastro_automacao.png)

**Worker**

![Worker](telas/17_worker.png)

**Histórico**

![Histórico](telas/11_historico.png)

**WhatsApp Connect**

![WhatsApp Connect](telas/09_whatsapp.png)

### 06 — Configurações e segurança

**Configurações gerais**

![Configurações gerais](telas/12_configuracoes.png)

**Configurações › Emitente e Veículos (versão 3.4.1): Salvar e Cancelar sempre visíveis**

![Configurações › Emitente](telas/v341_02_configuracoes_emitente.png)

![Configurações › Veículos](telas/v341_03_configuracoes_veiculos.png)

**Logística e deslocamento no padrão visual atual (versão 3.4.2)**

![Logística e deslocamento](telas/v342_01_logistica.png)

**Segurança e credenciais**

![Segurança e credenciais](telas/13_credenciais.png)

**Central de Backup e Restauração (versão 3.5)**

![Backup e Restauração](telas/v35_01_backup.png)

![Assistente de restauração](telas/v35_04_restaurar_info.png)

![Backup automático: agendamento, retenção e proteção](telas/v35_08_agendamento.png)

**Sem acesso à internet: Tentar novamente, Consultar cache ou Fechar (versão 3.4)**

![Sem acesso à internet](telas/v34_01_sem_internet.png)

**Central de Conectividade: estado geral, latência e serviços (versão 3.4)**

![Central de Conectividade](telas/v34_02_central_conectividade.png)

### 07 — Referências visuais para próximas funcionalidades

Mockups conceituais, não capturas da aplicação em execução.

**Alerta de internet offline**

![Alerta de internet offline](telas/24_mockup_offline.png)

**Backup e restauração**

![Backup e restauração](telas/24_mockup_backup.png)

**Central de Conectividade**

![Central de Conectividade](telas/25_mockup_central_conectividade.png)

## Instalação (Windows)

### Para usar o AtivaLICITEI

1. Abra a página de [versões e downloads](https://github.com/leomarsa/ativalicitei/releases).
2. Em **Assets** (arquivos para download), procure **`AtivaLICITEI-Setup-x64.exe`** na versão desejada.
3. Execute o instalador em um Windows de 64 bits. Ao terminar, abra o AtivaLICITEI pelo menu Iniciar.

O Setup inclui o Python e as dependências. Na primeira abertura de uma instalação nova, configure os dados do emitente. A configuração da IA é opcional para consultar licitações no Radar.

Para atualizar, feche o sistema e o Worker, faça uma cópia de segurança dos dados e execute o Setup mais recente. Ao localizar uma instalação existente, escolha **Atualizar**.

Se a versão desejada ainda não tiver o arquivo `.exe`, o instalador dessa versão ainda não foi publicado. Os arquivos **Source code** destinam-se à instalação avançada.

### Para desenvolvedores e usuários avançados

Para instalar pelo código-fonte, use Git e Python 3.10 ou superior com Tcl/Tk.

```powershell
git clone https://github.com/leomarsa/ativalicitei.git
cd ativalicitei
.\instalar.bat
.\iniciar.bat
```

Para atualizar uma instalação clonada, faça uma cópia de segurança dos dados antes de executar `git pull --ff-only` e rodar `instalar.bat` novamente. A partir da versão 3.5, o `instalar.bat` também faz um backup rápido dos dados antes de atualizar (*Arquivo › Backup e Restauração*).

## Documentação técnica

## Estrutura

```text
C:\AtivaLICITEI\
├── main.py            janela principal (menu lateral, rodapé global, Dashboard, mapa de cotação, Radar)
├── dashboard.py       Dashboard (tela inicial): clima, relógio, dólar, cards, etapas, prazos, alertas
├── dashboard_dados.py indicadores, prazos, alertas, configurações e cache do Dashboard (SQLite)
├── dashboard_api.py   Open-Meteo (clima), AwesomeAPI e PTAX/Banco Central (dólar), fusos horários
├── dashboard_ia.py    Insights da IA (opcional, sob demanda)
├── database.py        conexão SQLite, criação/migração do banco, licitação modelo e backup
├── calculos.py        regras de cálculo (Decimal), sem interface
├── configuracoes_ui.py janela Configurações (Geral, Emitente, Veículos, IA, Segurança e Credenciais)
├── conectividade.py   diagnóstico de internet e serviços, circuit breaker e modo offline (sem interface)
├── conectividade_dados.py  parâmetros, estado compartilhado e histórico de conectividade
├── conectividade_ui.py     Central de Conectividade, indicador do rodapé e alerta "Sem acesso à internet"
├── backup_manager.py  criação, verificação (SHA-256), retenção e agendamento dos backups (sem interface)
├── backup_dados.py    configuração e histórico de backups e restaurações (SQLite)
├── backup_crypto.py   proteção por senha: AES-256-GCM + Argon2id/scrypt, em blocos autenticados
├── backup_restore.py  restauração segura (extração protegida, backup preventivo, validação e reversão)
├── backup_ui.py       Central de Backup e Restauração, progresso e assistente de restauração
├── licitacoes.py      cadastro e consulta de licitações
├── fornecedores.py    cadastro de fornecedores
├── cotacoes.py        itens, cotações, custos, precificação e simulador de lance
├── relatorios.py      exportação e importação Excel
├── despesas.py        tipos de despesas e composição de custos (dados + telas)
├── despesas_calc.py   cálculo da composição: modalidades, rateio, duplicidades (Decimal)
├── calculos_viabilidade.py  motor de viabilidade, lances e cenários (Decimal, offline)
├── logistica.py       logística e deslocamento: empresa, locais, veículos, trajetos (dados + telas)
├── logistica_calc.py  cálculo do custo de deslocamento (Decimal)
├── rotas.py           ViaCEP, Google Maps Routes API e OpenRouteService
├── segredos.py        fachada das chaves de API (variável de ambiente → cofre criptografado → armazenamento anterior)
├── credenciais.py     cofre central: AES-256-GCM + DPAPI no SQLite, migração, testes, eventos e exportação por senha
├── credenciais_ui.py  Configurações › Segurança e Credenciais
├── agente_ia.py       dados enviados à IA, esquema de 16 seções e validação da resposta
├── conhecimento_ia.py base de conhecimento permanente (prompt mestre) + regras fixas da IA
├── analise_complementar.py  fornecedores, tributos, edital, capital de giro, pendências e parecer final
├── ia_provedores.py   gerenciador de provedores de IA com alternância automática (inclui Claude — Anthropic)
├── ia_config.py       Configurações › Inteligência Artificial (provedores e consumo)
├── analise_ia.py      janela "Análise com IA"
├── relatorio_estrategico.py  Relatório Estratégico de Lances em PDF e Excel
├── estilo.py          cores, fontes e componentes visuais
├── radar_api.py       Radar Licitei: cliente HTTP (requests), paginação e normalização PNCP / Compras.gov.br / IBGE
├── creditos.py        informações do desenvolvedor, contatos, PIX, licença e textos de apoio (fonte única)
├── sobre_ui.py        janela "Sobre o AtivaLICITEI" com o card "Apoie o AtivaLICITEI"
├── radar_dados.py     Radar Licitei: cache local, favoritos, consultas, logs, seleção de itens e cópia para cotação
├── radar_ia.py        Radar Licitei: "Analisar Edital com IA" (texto dos documentos + provedores existentes)
├── radar.py           Radar Licitei: telas de busca, detalhes, importação e configurações
├── radar_itens.py     Radar Licitei: monitoramento por itens (produtos, correspondência, cache e pesquisa)
├── mapa_cotacao.py    Mapa de cotação v3.0: idênticos, edição rápida, progresso, referências e pedidos (sem interface)
├── mapa_cotacao_ui.py Mapa de cotação v3.0: edição na tabela, dicas, preços de referência e pedido de cotação
├── copiloto.py        Copiloto v3.1: avatar flutuante, balão de dicas, painel integrado e configurações
├── copiloto_contexto.py  contexto do módulo/item atual e dados mínimos enviados à IA (sem interface)
├── copiloto_acoes.py  ações permitidas do Copiloto (lista fechada), comparação e busca de fornecedores
├── copiloto_dicas.py  dicas proativas por verificações locais e determinísticas (sem IA)
├── copiloto_dados.py  configurações, histórico local e consumo do Copiloto (SQLite)
├── copiloto_ia.py     perguntas à IA com alternância de provedores e pesquisa web opcional (Claude)
├── whatsapp_api.py    cliente da Evolution API v2 (validação de URL, erros, envio de texto/PDF, webhook)
├── whatsapp_dados.py  configuração, números autorizados, fila de envio com deduplicação e histórico
├── whatsapp_webhook.py  receptor do webhook (token) e consulta periódica de mensagens
├── whatsapp.py        tela WhatsApp Connect
├── automacao_dados.py monitores, agenda, travas entre processos, execuções e estado do Worker
├── automacao.py       execução dos monitores (cache do Radar, novidades, alterações, prazos, avisos)
├── compatibilidade.py pontuação 0–100 em relação ao portfólio (determinística + IA opcional)
├── agente_whatsapp.py Agente de IA pelo WhatsApp (comandos, confirmações, respostas)
├── worker.py / worker_controle.py  AtivaLICITEI Worker (APScheduler) e controle/autostart
├── automacoes.py      Central de Automações, Cadastro de automação, progresso, Agente de IA e Histórico
├── automacao_modelos.py 12 modelos de automação (oferecidos no cadastro, nunca ativados sozinhos)
├── painel_ui.py       componentes visuais das telas da versão 2.7
├── iniciar_worker.bat inicia o Worker em segundo plano
├── docs\              guia da Evolution API e do Worker
├── telas\             capturas de tela
├── logs\              logs do Worker
├── documentos_radar\  documentos baixados, uma pasta por número de controle PNCP
├── tests\             testes automatizados dos cálculos
├── requirements.txt   dependências (openpyxl, openai, reportlab, requests, pypdf)
├── instalar.bat / iniciar.bat
├── database\ativalicitei.db   banco de dados (criado automaticamente)
├── assets\            coloque aqui logo.png para exibir o logotipo
├── exports\           planilhas exportadas
└── backups\           backups da Central (AtivaLICITEI_Backup_*.zip / .zip.aes) e cópias antes de migrações
```

## Como usar

Tudo é feito na tela **Mapa de cotação**:

1. Escolha a licitação no seletor no alto à direita, ou clique em **Nova licitação**.
2. Cadastre os itens com **Novo item**, ou traga-os de uma planilha com **Importar Excel**. Para editar, use duplo clique, **Editar item** ou F2.
3. Selecione um item na tabela e preencha as abas da parte de baixo:
   - **Cotações**: até 3 fornecedores, com empresa, marca, modelo, preço, prazo, pagamento, link e observações. O sistema marca a menor cotação válida (★). Você pode escolher outro fornecedor manualmente (✔).
   - **Composição de custos**: as despesas que incidem sobre o item (lançadas nele ou rateadas do lote/licitação), com botões para lançar e editar. Se você informar um valor unitário de aquisição, ele substitui o preço da cotação.
   - **Precificação**: impostos sobre faturamento, margem desejada, margem mínima e, se quiser, um preço de venda manual.
   - **Simular lance**: digite o lance unitário e veja na hora o total, os impostos, o lucro, a margem e o desconto sobre o teto. A cor indica a situação: verde (margem satisfatória), amarelo (abaixo da desejada), laranja (abaixo da mínima) e vermelho (prejuízo). O botão **Abrir em janela flutuante** deixa o simulador sempre visível durante o pregão.
4. Clique em **Salvar alterações** (ou Ctrl+S). Os cards e a tabela são atualizados na hora.
5. Use **Exportar Excel** (Ctrl+E) para gerar a planilha completa em `exports\`. Ela tem as abas Resumo, Mapa de cotação, Cotações detalhadas, Custos e Negociação.

Outras funções ficam no menu superior e no menu lateral: cadastro de **Fornecedores**, **Visão geral** de todas as licitações, **Configurações** (percentuais padrão para novos itens), **Aplicar percentuais a todos os itens**, **Backup** do banco e geração da **planilha modelo de importação**.

## Tipos de Despesas e Composição de custos

**Configurações › Tipos de Despesas**: cadastro com código, descrição, categoria (participação, aquisição, operacional, administrativa, tributária ou financeira), modalidade de cálculo, base de cálculo, valor padrão opcional, aplicação (item, lote ou licitação), observações, situação (ativo/inativo) e a marca **Essencial**. O sistema cria 15 tipos iniciais sem valores. Frete, instalação, garantia técnica e custos financeiros vêm marcados como essenciais. Inativar um tipo não apaga as despesas já lançadas.

**Composição de custos** (menu lateral, botão no cabeçalho ou aba do item): lance cada despesa escolhendo o tipo, a aplicação (item, lote ou licitação inteira) e a situação:

- **Informada**: entra no custo.
- **Zero confirmado**: vale R$ 0,00.
- **Não aplicável**: não entra no custo e não é pendência.
- **Não informada (pendente)**: deixa o item INCONCLUSIVO até receber valor.

Item sem lançamento de um tipo essencial também fica inconclusivo.

| Modalidade | Cálculo |
|---|---|
| Valor fixo em reais | valor do escopo (rateado se for lote/licitação) |
| Valor unitário × quantidade | valor × quantidade de cada item |
| Percentual sobre aquisição | % × custo de aquisição de cada item |
| Percentual sobre faturamento | entra no divisor do preço, como impostos e comissões (margem sobre a receita, não markup) |
| Valor mensal × vigência | valor × meses (rateado) |
| Provisão financeira | taxa % ao mês × meses × aquisição ou valor de referência |
| Valor personalizado | valor em R$ calculado por você (rateado) |

Despesas de lote ou da licitação são rateadas **uma única vez** (por aquisição, quantidade, valor de referência ou percentuais manuais que somam 100 %). A soma rateada é sempre igual ao total lançado.

**Garantia financeira recuperável** (caução ou depósito devolvido) fica fora do custo e entra só no capital de giro. Prêmio de seguro-garantia ou tarifa de fiança é custo efetivo.

O sistema sinaliza:

- o mesmo tipo lançado em dois níveis;
- lançamentos repetidos;
- impostos, comissão ou reserva contados também na Precificação ou nas Premissas;
- despesas acima de 50 % da aquisição.

Qualquer alteração recalcula a precificação e marca as análises salvas como desatualizadas. Os custos por item da versão anterior foram migrados automaticamente para lançamentos.

## Logística e deslocamento

1. *Configurações › Emitente* (desde a versão 3.4.1; antes ficava na Logística): razão social, CNPJ, endereço da sede (origem padrão; **Buscar CEP** usa o ViaCEP), locais de saída (depósitos, filiais, fornecedores) e o serviço de rotas: **manual**, **Google Maps Routes API** (distância, tempo e pedágios) ou **OpenRouteService** (distância e tempo, sem pedágios).
2. *Configurações › Veículos* (aba da janela Configurações): descrição, placa, tipo, combustível, consumo km/l, preço do litro, manutenção, depreciação e outros custos por km.
3. Na licitação (*Editar licitação* ou aba *Endereços e destinos* da Logística): CEP, município, UF, endereço de entrega e de execução, coordenadas, e destinos diferentes por item ou lote.
4. *Licitações › Logística e deslocamento* (ou botão **Logística**; desde a versão 3.4.2 a janela mostra as etapas origem → veículos → destino → trajetos e o que falta em cada uma): cada **trajeto** tem modal (**rodoviário próprio**, **aéreo** com passagens + locação de veículo + transporte local, ou **transportadora** com o frete cotado), seguro de carga e carga/descarga, finalidade (entrega, instalação, manutenção preventiva/corretiva, visita técnica), origem, destino, veículo, distância de ida (**Calcular rota** ou digitada), retorno, número de viagens ou, em contrato continuado, visitas por mês × meses, profissionais, horas de deslocamento, dias de trabalho, diárias, alimentação, pedágios, estacionamento e outros custos.

O sistema calcula combustível, desgaste, depreciação, equipe, hospedagem, alimentação, pedágios, custo por viagem e total. A distância usada é sempre a **rodoviária**; a linha reta só aparece como referência. Campos ausentes não são inventados: o trajeto fica **pendente** e a análise, inconclusiva.

Cada trajeto gera **um** lançamento na Composição de custos (tipo frete, instalação, manutenção ou "Logística e deslocamento"), aplicado ao item, ao lote ou à licitação com rateio: uma viagem que atende vários itens entra uma vez e é dividida. Esse lançamento só é editado pela Logística. Mudar veículo, preço do combustível ou endereço recalcula tudo e marca as análises como desatualizadas. A IA recebe o resumo logístico, e o PDF/Excel trazem a tabela "Logística".

5. Aba **Alternativas de execução**: compara a equipe própria saindo da empresa (custo dos trajetos) com equipe local terceirizada e entrega/instalação pelo fornecedor, usando só valores cotados. A comparação é informativa: a precificação continua usando a Composição de custos.

## Base de conhecimento do AtivaLICITEI AI (versão 2.2)

- **Prompt mestre permanente**: o mesmo texto vai para Gemini, Groq, OpenRouter, Ollama e OpenAI. Edite em *Configurações › Inteligência Artificial › Base de conhecimento…* (com *Restaurar texto padrão*). As regras fixas de segurança são sempre acrescentadas e não podem ser removidas.
- **Pareceres**: RECOMENDADO, RECOMENDADO COM RESSALVAS, NÃO RECOMENDADO e DADOS INSUFICIENTES. Análises antigas são exibidas com os nomes novos. Com risco alto/crítico ou tributos não validados pela contabilidade, RECOMENDADO vira RECOMENDADO COM RESSALVAS. Se a IA divergir do motor matemático, o parecer é marcado **NÃO CONCLUSIVO** até a validação humana.
- **Estratégia de lances** (*Configurações › Geral*, administrador): lance ideal (30 %), lance competitivo (20 %) e margem mínima de referência (10 %) que define o **lance mínimo autorizado**: a margem mínima de cada item nunca fica abaixo dela (em branco no item, vale a referência; maior no item, vale a do item). Lances acima do teto aparecem como "inviável no teto"; nenhum fica abaixo do mínimo autorizado. Em branco = não usar.
- **Dados do edital** (*Editar licitação › Edital: prazos e exigências*): modalidade, prazos de entrega e de recebimento, vigência, condição de pagamento, exigências técnicas, garantias, manutenção/suporte, penalidades, habilitação, equipe presencial e terceirização.
- **Cotações**: validade da proposta, estoque, garantia, frete e seguro inclusos e se atende ao edital.
- **Empresa** (*Dados da empresa › Tributos e capital de giro*): regime tributário, validação da contabilidade, capital de giro disponível e custo financeiro mensal. Nenhuma alíquota é sugerida; o relatório lista o que validar (ICMS interestadual/DIFAL, ICMS-ST, ISS, retenções).
- **Capital de giro**: necessidade antes do recebimento × disponível, exposição em dias e atrasos de 30/60/90 dias do órgão (custo calculado só com a taxa informada). Riscos em baixo, moderado, alto e crítico.
- **Relatório de 16 seções** (tela, PDF e Excel): resumo executivo, identificação, fornecedores, composição de custos, logística, tributária, margem por item, simulações 10/20/30 %, estratégia de lances, limite mínimo, desconto máximo, capital de giro, riscos, dados pendentes, redução de custos e parecer final.
- Os percentuais ilustrativos da base (administração 2 %, comercial 1 %, reserva 3 %, garantia 2 %, imprevistos 3 %, financeiras 2 %) **não** são aplicados automaticamente.

## Análise com IA (AtivaLICITEI AI)

Abra pelo menu lateral **Análise com IA** ou pelos botões **Analisar licitação**, **Gerar relatório estratégico** e **✦ Analisar com IA** do cabeçalho. Todos os dados vêm do banco; não há formulário repetido.

**Premissas** (por licitação, botão *Premissas*): reserva de contingência %, comissões %, margem intermediária %, casas decimais do edital, critério de julgamento (item, lote ou global), cenários de aumento de custo (padrão 5;10;15) e margens automáticas (padrão 10;20;30). O item recebe o lote no cadastro (campo *Lote*).

**Despesas essenciais**: frete, instalação, garantia e custos financeiros. Quando não se aplicam, digite **0**. Em branco, o item fica com **DADOS INSUFICIENTES** e não há parecer conclusivo.

Abas da janela:

- **Diagnóstico**: RECOMENDADO, RECOMENDADO COM RESSALVAS, NÃO RECOMENDADO ou DADOS INSUFICIENTES, com os números consolidados.
- **Cenários de margem**: lance com 10 %, 20 % e 30 % de margem, lucro, desconto sobre o teto e a margem efetiva do lance informado. Verde cabe no teto; vermelho fica acima. Mostra valores unitários ou totais.
- **Estratégia de lances por item**: lance inicial (margem desejada, limitado ao teto), ideal, competitivo, intermediário, mínimo autorizado e equilíbrio. Embaixo, a análise dinâmica recalcula receita, impostos, lucro, margem, desconto e distância até o mínimo a cada digitação. *Registrar lance* grava o lance e marca as análises salvas como desatualizadas.
- **Cenários**: impacto de aumentos de custo.
- **Riscos e recomendações** (com capital de giro e dados pendentes), **Relatório / Parecer** (16 seções) e **Histórico** (análises salvas, com validação humana).

Cores: verde (margem desejada), amarelo (aceitável), laranja (abaixo da mínima), vermelho (prejuízo), cinza (pendente).

**Provedores de IA** (*Configurações › Geral e Inteligência Artificial › Inteligência Artificial*): Google Gemini, GroqCloud, OpenRouter, Ollama (local) e OpenAI (ChatGPT). Para cada um: chave, endpoint, modelo, prioridade (↑/↓), ativo, modalidade gratuita/paga/local, limite de tokens por mês, custo por milhão de tokens, timeout e número de tentativas.

- A análise usa o primeiro provedor disponível: **gratuitos e locais primeiro**, pagos por último e só com **autorização de modelo pago** marcada no provedor.
- Nada vai para a nuvem sem a caixa **"Autorizo enviar os dados para IA em nuvem"**. Sem ela só o Ollama (no seu computador) é usado.
- No OpenRouter em modo gratuito só são aceitos modelos terminados em `:free`.
- Falhou (créditos esgotados, limite de requisições, modelo indisponível, erro HTTP, tempo esgotado ou JSON inválido)? O próximo provedor é usado na hora. Créditos esgotados não são repetidos: o provedor fica 12 h em pausa (botão *Liberar pausa* para antecipar). Limite por minuto respeita o `Retry-After`.
- Se nenhum responder, o relatório sai só com os cálculos do sistema, marcado **"Parecer de IA indisponível"**.
- Todas as chamadas ficam registradas: provedor, modelo, data, tokens de entrada/saída, custo estimado, tempo, sucesso/falha e motivo da troca.
- Todos os provedores recebem as mesmas instruções e os mesmos dados. As chaves ficam protegidas pelo Windows (DPAPI) em `%APPDATA%\AtivaLICITEI`; as variáveis `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY` e `OPENAI_API_KEY` têm prioridade. Nomes de fornecedores, CNPJ, órgão, endereços completos, placas e observações não são enviados. Números são sempre do Python; valor em R$ citado pela IA que não exista nos cálculos é sinalizado. A chamada roda em segundo plano.

Nenhum lance é enviado automaticamente. A participação e cada lance exigem validação humana.

## Backup e Restauração (versão 3.5)

Em *Configurações › Backup e Restauração* (ou *Arquivo › Backup e Restauração*):

- **Backup rápido**: banco de dados (licitações, itens, fornecedores, cotações, despesas, configurações, automações,
  histórico e credenciais criptografadas), copiado pela API de backup do SQLite — consistente mesmo com o programa e o
  Worker gravando. **Backup completo**: também o programa, logotipos, avatar do Copiloto, documentos, relatórios,
  planilhas exportadas, scripts e a lista exata das dependências (`ambiente\requirements-lock.txt` e
  `restaurar_ambiente.bat` para recriar o `.venv`). Nunca entram backups anteriores, `.venv`, caches, logs ou `.git`.
- Pacote ZIP com `manifesto.json` (versões do programa e do banco, data, tipo, arquivos, tamanhos e SHA-256 de cada
  um). O pacote é montado numa pasta temporária e só aparece no destino depois de verificado.
- **Senha opcional**: o pacote inteiro é protegido com AES-256-GCM e chave derivada por Argon2id (ou scrypt). A senha
  nunca é gravada; a dos backups automáticos fica no cofre de credenciais. As credenciais de API podem ir junto,
  protegidas pela mesma senha. Credenciais protegidas só pela DPAPI funcionam apenas na mesma conta do Windows; em
  outro computador, importe as exportadas ou cadastre-as de novo.
- **Automático** pelo Worker: diário, semanal ou mensal no horário escolhido (o que foi perdido com o computador
  desligado é feito quando o Worker volta), antes de atualizar (`instalar.bat`) e, se ativado, ao encerrar o programa.
  Retenção configurável (7 diários, 4 semanais, 3 mensais); a última cópia íntegra nunca é apagada e os backups
  manuais nunca são removidos automaticamente. Destino local, disco externo, pendrive, rede ou pasta sincronizada,
  com verificação de disponibilidade, permissão e espaço.
- **Restauração** em 12 passos: arquivo, senha, verificação, informações, compatibilidade, tipo (rápida ou completa),
  confirmação, backup preventivo, parada do Worker, restauração, validação do banco e reinício. A extração recusa
  caminhos maliciosos, links e arquivos fora do manifesto; se algo falhar, o sistema anterior é recolocado.
- Avisos opcionais pelo Copiloto e pelo WhatsApp (somente destinatários autorizados). Guia:
  [docs/BACKUP.md](docs/BACKUP.md). **Nunca publique backups ou dados de produção no GitHub.**

## Conectividade e modo offline (versão 3.4)

O AtivaLICITEI monitora a internet (DNS, HTTPS e latência em vários destinos, com TLS verificado e proxy do
sistema respeitado) e separa **sem internet**, **serviço fora do ar** e **erro de autenticação, crédito ou limite**.
Uma conexão lenta aparece como *instável*, nunca como offline. Sem internet, o Radar oferece o cache anterior, a IA
em nuvem fica suspensa (sem trocar de provedor e sem respostas inventadas), o Copiloto entra em modo offline, a fila
do WhatsApp é mantida sem duplicar mensagens, o Worker suspende as tarefas externas e o Dashboard mostra os últimos
valores com a data. O ponto colorido no rodapé abre a **Central de Conectividade** (também em *Configurações ›
Conectividade e modo offline*). O diagnóstico não faz chamadas pagas de IA. Guia:
[docs/CONECTIVIDADE.md](docs/CONECTIVIDADE.md).

## Segurança e Credenciais (versão 3.2)

As chaves de API e tokens de todas as integrações ficam **cifrados no SQLite** (tabela `credenciais_api`): AES-256-GCM
com chave mestra aleatória protegida pela DPAPI do usuário do Windows. Nenhuma chave fica em texto puro no banco, no
código, em logs ou em arquivos de configuração. Guia: [docs/SEGURANCA_CREDENCIAIS.md](docs/SEGURANCA_CREDENCIAIS.md).

- **Cofre central** (`credenciais.py`): salvar, ler, alterar, ativar ou desativar, excluir com confirmação, mascarar,
  testar conexão, rotacionar a chave mestra e registrar eventos sem o segredo. Todos os módulos usam o cofre pela
  fachada `segredos.py`: IA e alternância de provedores, Copiloto, Radar Automático, Agente do WhatsApp, Evolution
  API, Worker, rotas e Dashboard. Variáveis de ambiente continuam tendo prioridade.
- **Migração automática e conferida** das chaves que estavam no Gerenciador de Credenciais do Windows e nos arquivos
  DPAPI. É idempotente e não pede as chaves de novo. A cópia antiga só é removida quando você pedir, e depois da
  conferência.
- **Configurações › Segurança e Credenciais**: credenciais mascaradas, status da criptografia e da conexão,
  cadastro com campo mascarado, teste, ativar ou desativar, excluir, eventos, restrição de acesso à pasta do banco e
  **exportação protegida por senha** (Argon2id ou scrypt com AES-256-GCM) para levar as chaves a outro computador.
- Backups do banco levam só o conteúdo cifrado. Em outro computador ou usuário do Windows, use a exportação por
  senha ou cadastre as chaves de novo. A criptografia em repouso não protege contra o comprometimento do próprio
  usuário do Windows ou do processo do programa.
- Banco: migração **18** (`credenciais_api`, `credenciais_chave_mestra`, `credenciais_eventos`). Nova dependência:
  `cryptography`; execute `instalar.bat` após atualizar.

## Copiloto AtivaLICITEI (versão 3.1)

Assistente contextual com o avatar oficial (`assets\copiloto_ia.png`). Guia: [docs/COPILOTO.md](docs/COPILOTO.md).

- **Avatar flutuante** no canto inferior direito, acima do rodapé. Clique abre ou fecha o painel; arraste para
  reposicionar (a posição fica salva); botão direito: abrir, minimizar, voltar à posição padrão, ocultar e configurar.
- **Painel integrado** à janela principal (sem janela externa): contexto em uso, ponto de atenção, ações rápidas,
  conversa e campo “Pergunte ao Copiloto…”. O contexto acompanha o módulo, a licitação e o item selecionado.
- **Dicas proativas locais** (sem IA): item sem cotação ou com uma só, garantia não informada, especificação não
  comprovada, cotação vencida, prazo do fornecedor maior que o do edital, frete ou instalação não calculados,
  possível custo duplicado, margem abaixo da mínima, lance abaixo do equilíbrio e edital perto do prazo. A frequência
  é configurável e a mesma dica não se repete.
- **Ações permitidas** (lista fechada): comparar fornecedores (preço × quantidade + frete quando informado; frete
  desconhecido nunca vira zero), buscar fornecedores (histórico do sistema, vencedores de compras públicas pelo
  código CATMAT/CATSER na API oficial do Compras.gov.br e, se habilitado, pesquisa web pelo Claude com fontes, links
  e data), informações faltantes, perguntas comerciais, análise financeira (motor Python: custo completo,
  equilíbrio, lance mínimo, margens de 10/20/30 %, desconto máximo, lucro e pendências), preços de referência,
  preparar pedido de cotação (só abre o diálogo existente; o envio exige confirmação), analisar item e analisar
  edital (IA, citando página quando o PDF baixado tiver o trecho).
- **IA**: usa os provedores configurados com alternância automática e as mesmas autorizações (nuvem, modelos pagos,
  limites de tokens e gastos), com provedor preferencial e limite mensal próprio do Copiloto. Envia só o necessário
  (sem chaves, CNPJ ou contatos de fornecedores). Documentos e mensagens são tratados como dados. A IA interpreta
  os números do motor Python, não altera registros, não envia mensagens e não dá lances.
- **Configurações** (*Configurações › Copiloto IA* ou ⚙ no painel): ativar, mostrar avatar, dicas automáticas e
  frequência, provedor preferencial, limite de consumo, histórico local (com limpeza), pesquisa web e módulos.
- Banco: migração **17** (tabelas `copiloto_mensagens` e `copiloto_consumo`). Nenhum dado existente é alterado.

## Mapa de cotação inteligente (versão 3.0)

Melhorias para cotar os itens mais rápido, sem valores inventados. Guia: [docs/MAPA_COTACAO.md](docs/MAPA_COTACAO.md).

- **Itens idênticos** (mesma descrição e unidade) recebem o grupo **G1, G2…** na coluna *Idênt.*. Cote um item e
  use *Ferramentas › Replicar cotações para os itens idênticos* (ou aceite a pergunta ao salvar). Na edição direta,
  a opção **Replicar em idênticos** repete fornecedor/preço só nos itens que estavam iguais ou vazios naquela
  posição: um preço diferente já informado nunca é sobrescrito. Custos, percentuais e preços de venda não mudam.
- **Edição direta na tabela**: duplo clique em *Fornecedor 1/2/3* ou *Cotação 1/2/3*; **Tab** grava e avança
  (Fornecedor 1 → Cotação 1 → … → próximo item), **Shift+Tab** volta, **Enter** grava, **Esc** cancela. Preço exige
  fornecedor; apagar o preço deixa “não informado” (nunca zero). A lista de fornecedores mostra primeiro os
  sugeridos pelo histórico.
- **Cores pelo desconto do menor preço sobre o teto** e coluna **Desc. s/ teto** = (teto − menor) ÷ teto:
  verde (folga), amarelo (desconto menor que a *margem mínima de referência* configurada), laranja (preço mínimo
  calculado acima do teto) e vermelho (menor preço acima do teto). Sem preço ou sem teto, a linha fica sem cor.
- **Progresso** “x de y itens cotados” com barra, e filtros **Sem cotação**, **Só 1 fornecedor**, **Cotação
  vencida** e **Itens idênticos**. **Visões** de colunas: *Cotação*, *Resultado* (custos e venda visíveis) e
  *Completa*. Parar o mouse sobre a descrição mostra o texto completo; sobre a cotação, marca, prazo, data,
  validade e frete.
- Na aba **Cotações**: *Data da cotação*, *Válida até* (calculada só quando o fornecedor informa o prazo em dias,
  ex.: “30 dias”) e *Valor do frete*. Cotação vencida aparece com ⌛ e no aviso do mapa. O frete informado é
  registro do fornecedor: o custo de frete continua sendo lançado em Composição de custos/Logística.
- **Sugestão de fornecedores** pelo histórico de cotações de itens semelhantes (nome, preço cotado e licitação).
- **Preços de referência** (*Ferramentas › Preços de referência do item*): preços **homologados** no Compras.gov.br
  (API oficial *Pesquisa de Preço*, pelo código CATMAT/CATSER, filtro de UF e período) e valores **estimados** de
  itens semelhantes nos editais já lidos pelo Radar (PNCP). O usuário marca as amostras; mínimo, mediana e máximo
  são calculados em Python e a mediana aparece na coluna **Ref. mercado** (“est.” = estimado). Referência não é
  custo de aquisição nem preço de venda.
- **Pedido de cotação** (*Ferramentas › Gerar pedido de cotação*): PDF e Excel por fornecedor com item,
  descrição, unidade e quantidade (teto, custos e margens não são enviados) e prazo de resposta. Opcionalmente abre
  o e-mail pronto no programa de e-mail do usuário ou coloca o PDF na fila do **WhatsApp Connect**, somente para
  números autorizados e após confirmação. *Pedidos de cotação enviados* lista prazo e situação e avisa os atrasados.
- Banco: migração **16** (colunas `data_cotacao`, `validade_ate`, `frete_valor` em `cotacoes`; `codigo_catalogo`
  em `itens`; tabelas `referencias_preco` e `pedidos_cotacao`). Nenhum dado existente é alterado.

## Monitoramento de licitações por itens (versão 2.9)

Localiza oportunidades pela **descrição individual dos itens**, mesmo quando o produto não aparece no objeto do
edital. Guia: [docs/MONITORAMENTO_ITENS.md](docs/MONITORAMENTO_ITENS.md).

- *Radar › ⚙ Configurações do radar › Monitoramento de itens* (as abas Consultas e Cache das buscas continuam
  iguais): produtos e serviços monitorados com termos de inclusão, termos de exclusão, correspondência
  (qualquer termo, todos os termos ou expressão exata), código CATMAT/CATSER opcional, ativar/desativar,
  **Testar busca** e a estratégia (objeto e itens, segundo plano, cache dos itens, notificação, frequência).
  Nada é gravado antes de clicar em **Salvar**.
- Na tela de busca, **Pesquisar em**: somente objeto, somente itens ou objeto e itens. Na pesquisa por itens a
  licitação **não é descartada** porque o objeto não cita o produto: os filtros de estado, cidade, modalidade,
  situação, período e valor continuam valendo; a palavra-chave digitada (ou, sem ela, os produtos monitorados) é
  procurada nos itens. Coluna **Itens compat.**, opção *Somente com itens compatíveis* e o botão
  **Itens encontrados** (produto, edital, item, descrição, quantidade, valor unitário e total, correspondência,
  município/UF e encerramento).
- Normalização de acentos, maiúsculas, hífens, plural e termos colados (*videowall* = *vídeo wall*); termos
  compostos exigem as palavras próximas. **Exclusões valem item a item** (um item de lâmpada não descarta o
  edital do painel LED).
- **Cache dos itens** no SQLite: lista completa reaproveitada até vencer a frequência configurada ou até o edital
  ser retificado (data de atualização da fonte diferente). Leitura parcial ou com falha nunca vira cache completo.
- Progresso real de 0 a 100 %, contagem de licitações e itens analisados, cancelamento seguro, até 4 consultas
  simultâneas e limite de licitações por pesquisa; pesquisa incompleta é sinalizada.
- **Detalhes**: itens compatíveis destacados e importação individual (pré-seleção na tela de criação; nada é
  criado sem confirmação).
- **Automações**: cada automação escolhe os produtos monitorados (sem repetir palavras-chave) e onde pesquisar.
  O alerta *Novo item compatível* sai só para itens novos ou com quantidade/valor alterados, **uma vez por
  contratação, item e destinatário**. A IA de compatibilidade recebe os itens compatíveis para avaliar a
  descrição técnica e apontar exigências, sem inventar códigos, especificações, valores ou quantidades.

### Copiar para cotação e favoritas (2.9.1)

- Botão **⭳ Copiar para cotação** na busca, no menu do botão direito e nos detalhes da licitação.
- Na tela *Nova licitação — copiar do Radar*, o item é marcado com um clique em qualquer ponto da linha (a caixa do
  cabeçalho marca/desmarca todos). Sem item marcado, o sistema orienta em vez de dar erro. Quando a regra de
  disputa não vem nos dados oficiais, ela é **perguntada** ao criar (por item, por lote ou por valor global,
  conferida no edital); nada é presumido.
- **★ Favoritas (n)** no topo do Radar (ou clique no cartão Favoritas) lista todas as favoritas guardadas; a opção
  **★ Somente favoritas** filtra o resultado atual; nos detalhes há o botão **☆ Favoritar**.


![Importação e seleção de itens](telas/21_importacao_itens.png)


## Cadastro de Automações e Radar Automático (versão 2.8)

Guia completo: [docs/AUTOMACOES.md](docs/AUTOMACOES.md).

- **Central de Automações**: indicadores (cadastradas, ativas, pausadas, oportunidades, alertas enviados, última e
  próxima execução, serviço), lista com categoria, região, frequência, oportunidades e status
  (Ativa / Pausada / Executando / Erro) e as abas Histórico (filtros por período, automação e status),
  Oportunidades e Worker.
- **Cadastro de automação** (página no padrão do mockup): palavras de inclusão (OU, E, expressão exata ou
  correspondência inteligente por IA) e de exclusão (com prioridade ou por contexto), Brasil inteiro, regiões,
  estados e municípios do IBGE, modalidades e situações, faixa de valor, sigilosas, mínimo de itens, prazo mínimo,
  fontes PNCP / Compras.gov.br, frequência (15 min a diária ou horários), janela, dias, fuso (America/Cuiaba por
  padrão), horários de envio separados da busca, destinatários autorizados, análise IA com pontuação mínima,
  tipos de notificação e ações automáticas.
- **12 modelos** prontos (Painéis LED, lousas, totens, CFTV, redes...) oferecidos no campo “Usar modelo”;
  nenhum é cadastrado nem ativado sozinho.
- **Execução manual** com barra de progresso real (fonte, página, registros, tempo, compatíveis e etapa) em
  segundo plano.
- Sem lances, propostas ou importações automáticas; a IA não inventa custos, valores ou margens.

## WhatsApp Connect, Radar Automático, Worker e Agente de IA (versão 2.7)

Guia completo de configuração: [docs/EVOLUTION_E_WORKER.md](docs/EVOLUTION_E_WORKER.md).

- **WhatsApp Connect** (menu lateral): integração com a **Evolution API v2**. Inclui:
  - URL do servidor, com HTTPS obrigatório fora da rede local;
  - API Key no Gerenciador de Credenciais do Windows (`AtivaLICITEI/evolution`);
  - instância, QR Code, status, reinício e teste de comunicação;
  - recebimento por webhook (receptor local com token `X-AtivaLICITEI-Token`) ou por consulta periódica;
  - números autorizados (restrição obrigatória);
  - fila de envio com deduplicação, intervalo, limite por hora e até 3 tentativas;
  - histórico de mensagens.

  A integração vem **desativada** até você configurar e ativar.
- **Automações (Radar Automático)**: monitores independentes. Cada um tem:
  - palavras de inclusão e exclusão;
  - estados e municípios;
  - modalidades e faixa de valor;
  - fontes;
  - frequência (15/30/60/120 min, diária ou horários) e janela de horário;
  - destinatários;
  - análise de compatibilidade com pontuação mínima.

  Os monitores reaproveitam o cache do Radar e usam travas entre processos. Detectam novas licitações, alterações de edital e mudanças de prazo, e cada ocorrência é avisada uma só vez (Dashboard e WhatsApp).
- **AtivaLICITEI Worker** (`worker.py`, `iniciar_worker.bat`): roda sem janela, inclusive com o programa fechado. Usa APScheduler, permite uma única instância, recupera execuções interrompidas e grava logs em `logs\worker.log`. Pode iniciar com o Windows (registro do usuário atual).
- **Agente de IA** pelo WhatsApp: busca licitações, mostra oportunidades do dia, prazos, compatibilidade 0–100, análise de edital, viabilidade pelo motor financeiro em Python e relatório em PDF. Também cria e pausa monitores e importa licitações, mas **só depois de confirmação** (`SIM <código>`).
  - Mensagens são tratadas como texto, nunca como comandos do sistema.
  - Não dá lances e não envia propostas.
  - Não inventa valores.
- **Histórico**: execuções, mensagens, eventos do Worker e do webhook.
- Telas: pasta `telas\`.

## Radar Licitei — cache inteligente e progresso (versão 2.6)

- **Cache das buscas** (persistente no SQLite): cada busca concluída é guardada com os filtros normalizados (estado, código IBGE, palavras-chave sem acento e sem ordem, modalidade, situação, fonte, período de publicação e faixa de valores), data/hora, duração e quantidade de registros. Repetindo os mesmos filtros dentro da validade (padrão **30 minutos**; 5, 15, 30, 60 ou 120), o resultado aparece na hora, sem consultar as APIs.
- **Atualizar resultados** sempre consulta as APIs (ignora o cache). Cache vencido: consulta automaticamente (configurável). Consultas incompletas ou canceladas nunca viram cache completo. Se uma API ficar indisponível, o último resultado completo é mantido (somado ao que foi lido).
- Os prazos são **reavaliados** ao exibir o cache: o que encerrou desde a consulta não aparece como aberto. Registros atualizados pelo número de controle PNCP, sem duplicidade; favoritos, importadas e análises preservados.
- **Barra de progresso de 0 a 100 %** com percentual real: verificação do cache (0–5 %), APIs e paginação (5–90 %, por página/total informado), consolidação (90–95 %), gravação no SQLite em segundo plano (95–99 %) e apresentação (100 %, só quando a consulta termina com sucesso). Mostra API, página, total de páginas, registros e tempo decorrido; botão para cancelar com segurança.
- Indicadores: origem dos dados (cache local / API oficial), última atualização e quantidade de registros.
- *Configurações do radar › Cache das buscas*: ativar/desativar, validade, atualização automática, uso do cache anterior, estatísticas e **Limpar somente o cache** (nunca apaga favoritas, importadas, analisadas, documentos baixados nem nada fora do Radar).
- Itens e documentos de um edital também ficam guardados: ao reabrir os detalhes, o PNCP só é consultado se a validade venceu (ou em *Recarregar*).

## Claude — Anthropic (versão 2.5)

- Provedor de IA pela **API oficial da Anthropic** (SDK `anthropic`, instalado pelo `instalar.bat`/`iniciar.bat`). Não depende do Claude Code CLI.
- Modelos: `claude-haiku-5-5` (econômico), `claude-sonnet-5-5` (equilíbrio) e `claude-opus-5-5` (padrão, análise mais profunda). Ao escolher o modelo, o custo por milhão de tokens é preenchido pela tabela oficial.
- Vem **inativo e sem autorização de consumo**. Para usar: *Configurações › Inteligência Artificial › Claude — Anthropic › Configurar…*, cole a chave (criada em platform.claude.com › API Keys), marque *Ativo* e *Autorizo usar este modelo PAGO*, defina o **limite de gastos por mês (US$)** e clique em *Testar conexão*.
- A chave fica no **Gerenciador de Credenciais do Windows** (`AtivaLICITEI/anthropic`); a variável `ANTHROPIC_API_KEY`, se existir, tem prioridade. Nunca vai para o banco nem para os registros.
- Recebe o mesmo prompt mestre e os mesmos dados estruturados dos outros provedores e responde em JSON validado pelo esquema (saída estruturada da API). Nenhuma ferramenta é oferecida ao modelo: ele não executa comandos, não altera arquivos e não dá lances. Os números do parecer continuam vindo do motor de cálculo em Python; divergência da IA vira "NÃO CONCLUSIVO".
- Alternância: créditos esgotados ou limite de gastos da conta → pausa de 12 h, sem repetir; limite de gastos do AtivaLICITEI atingido (ou que seria ultrapassado pela análise) → o Claude é pulado; 429 → respeita Retry-After; sobrecarga/5xx/tempo esgotado → no máximo as tentativas configuradas; requisição inválida (400) e recusa do modelo → não repete e passa ao próximo provedor.

## Radar Licitei (versão 2.3)

Menu lateral › **Radar Licitei**. Basta escolher o **estado** e a **cidade** (lista oficial do IBGE, guardada no banco) e clicar em **Buscar licitações**. Palavra-chave, modalidade, fonte, situação, período de publicação e faixa de valor são opcionais.

* **Fontes oficiais (sem scraping):** PNCP `GET /api/consulta/v1/contratacoes/proposta` (propostas em aberto até hoje + 90 dias, configurável), PNCP `/v1/contratacoes/publicacao` (por data de publicação, todas as modalidades uma a uma) e Compras.gov.br `modulo-contratacoes/1_consultarContratacoes_PNCP_14133`. As duas fontes são consultadas em paralelo e unificadas pelo **número de controle PNCP**; o `idCompra` do Compras.gov.br é preservado.
* **Situação "Aberta"** = contratação divulgada (não revogada, anulada ou suspensa) **e** prazo de recebimento de propostas ainda não encerrado. A data de publicação nunca é usada como prazo.
* **Consulta robusta:** `requests.Session`, HTTPS com certificado verificado, tempo limite de 30 s, até 3 novas tentativas (2, 4 e 8 s) para HTTP 500/502/503/504, tempo esgotado e falha de conexão; HTTP 429 respeita o `Retry-After`; 400/422 nunca são repetidos; 204 = sem resultados; JSON validado. Paginação completa pelos metadados oficiais (`paginasRestantes`/`totalPaginas`), com detecção de página repetida, barra de progresso, contador e **Cancelar consulta**. Consulta incompleta é sempre avisada.
* **Resultados:** tabela ordenável com busca, favoritas (★), cartões (encontradas/abertas, encerram em 7 dias, valor estimado, favoritas), **Exportar Excel** e cache local (a última consulta reaparece ao abrir).
* **Detalhes (duplo clique):** Visão geral, Itens (com paginação), Documentos (download validado por tipo, tamanho e nome, pasta por número de controle) e Análise IA; botão **Abrir portal oficial**.
* **Analisar com IA:** usa os provedores já configurados e a base de conhecimento. Lê o texto dos documentos baixados (PDF, DOCX, ODT, RTF, TXT) e organiza requisitos, documentos exigidos, prazos, local de entrega, pagamento, garantias, obrigações e riscos. Não define preços, margens nem lances. O portfólio da empresa é informado em **Configurações do radar**.

### Nova licitação: copiar do Radar ou cadastro manual

**Nova licitação** pergunta se o cadastro será **copiado do Radar Licitei** ou **manual** (o cadastro manual continua igual). Ao copiar, a tela de seleção mostra todos os itens oficiais com caixas de seleção, **Selecionar todos** e cartões atualizados a cada clique: itens selecionados, valor total original do edital, valor selecionado, valor não selecionado e percentual do original.

* **Regra de disputa:** *por item* (seleção livre), *por lote/grupo* (marcar um item marca o lote inteiro; o lote vem do Compras.gov.br quando informado ou é digitado conforme o edital), *por valor global* (todos os itens obrigatórios) ou *não identificada* (a licitação só é criada depois que a regra for informada).
* **Criar Licitação e Cotar** grava, numa única transação SQLite, uma cópia local independente com número do edital, órgão, município/UF, objeto, modalidade, prazo, número de controle PNCP, fonte, ID Compras.gov.br e a referência de cada item oficial. Antes, avisa se a contratação já foi copiada. Os itens vão para o mapa de cotação com os 3 fornecedores em branco.
* O **valor estimado do edital é usado só como teto** (valor máximo) dos itens. Nunca vira custo de aquisição. Custos, despesas, logística, margens, lucro e limite de lance são calculados apenas sobre os itens copiados.

Limitações conhecidas das APIs: o PNCP não publica o agrupamento por lote nem a regra de disputa (o Compras.gov.br informa `numeroGrupo` só em parte das compras); o endereço de entrega não vem nas APIs; o Compras.gov.br aceita no máximo 365 dias por consulta; a API do PNCP é lenta em horários de pico e às vezes responde 502/503/429.

## Dashboard (versão 2.4)

O AtivaLICITEI abre no **Dashboard** (menu lateral › Dashboard, primeiro item). Ele reúne:

* **Clima** (Open-Meteo, gratuito), **hora local** com fuso configurável (padrão `America/Cuiaba`) e **dólar USD/BRL** (AwesomeAPI = cotação comercial de mercado, indicativa; se ela falhar ou atingir o limite, PTAX do Banco Central = taxa oficial de referência). O tipo de cotação e a fonte aparecem sempre. O mini gráfico usa somente o histórico real devolvido pela fonte.
* **Cards** (clique abre a lista filtrada): licitações em análise (cadastro, cotação, análise de viabilidade); valor estimado em análise (soma dos tetos dos itens selecionados, nunca o edital inteiro); propostas enviadas (proposta enviada e em disputa); lucro **projetado** (somente licitações com todos os itens cotados e precificados e sem erros; as incompletas ficam de fora e são contadas).
* **Licitações por etapa** (barras clicáveis). O status gravado não é alterado: "Em análise" = Cadastro, "Em cotação" = Cotação (ou Análise de viabilidade, se já existe análise salva), "Ganha" = Adjudicada, "Cancelada/Arquivada" = Cancelada / arquivada. Os novos status (Análise de viabilidade, Aguardando disputa, Adjudicada, Homologada, Contratada, Desistência) podem ser escolhidos no cadastro.
* **Próximos prazos**: data de abertura da licitação, encerramento de propostas do PNCP (cópias do Radar), validade das cotações (quando for uma data, como 31/12/2026) e prazos cadastrados em **Gerenciar prazos…** (esclarecimentos, impugnação, entrega de documentos…). Cores: mais de 7 dias normal; até 7 dias amarelo; até 3 dias laranja; até 24 h vermelho; encerrado vermelho com "Encerrado há…" (aparece por 3 dias e nunca como prazo futuro).
* **Radar Licitei**: novas oportunidades, compatíveis com o perfil (análise IA do edital), favoritos abertos, encerrando em 7 dias, última sincronização e situação de PNCP/Compras.gov.br, lidos do cache local. Com a opção ligada, o painel refaz a última consulta (mesmos filtros, somente com estado escolhido) a cada 60 min, nunca junto com uma consulta da tela do Radar.
* **Minhas licitações recentes** (duplo clique abre; coluna Ações: visualizar, editar, continuar cotação, analisar com IA, ver documentos, abrir edital original).
* **Central de alertas** (sino no topo): prazos próximos, cotações pendentes ou vencidas, custos incompletos, margem abaixo da mínima de referência, risco de prejuízo, edital alterado, contratação suspensa/anulada/revogada, oportunidades compatíveis, favoritos encerrando, falhas de conexão e IA indisponível. Cada ocorrência aparece uma única vez; depois de lida não volta, a menos que a situação mude.
* **Insights da IA** (opcional): só quando você clica em **Gerar insights**. A IA recebe apenas indicadores agregados calculados em Python, sem fornecedores ou preços de compra, e o resultado fica salvo.

Atualizações (configuráveis no botão ⚙ do Dashboard ou em Configurações › Dashboard): relógio 1 s, indicadores 5 min (e ao voltar para o Dashboard), prazos 1 min, dólar 5 min, clima 30 min, Radar 60 min. As consultas externas rodam em segundo plano, nunca duas vezes ao mesmo tempo, com tempo limite e uma nova tentativa só em falha temporária. Sem internet, o painel mostra o último valor válido com o horário e a marca "desatualizado"; sem nenhum valor válido mostra **Dado indisponível**, nunca zero. A chave opcional da AwesomeAPI (mais consultas por mês) fica protegida pelo Windows (DPAPI) ou na variável `AWESOMEAPI_TOKEN`.

## Fórmulas

Os percentuais são digitados em % (ex.: 15) e convertidos para fração (0,15) antes do cálculo.

| Resultado | Fórmula |
|---|---|
| Custo de aquisição | quantidade × preço unitário do fornecedor selecionado |
| Custo operacional | custo de aquisição + custos adicionais |
| Preço de venda sugerido (total) | custo operacional ÷ (1 − impostos − margem desejada) |
| Preço mínimo (total) | custo operacional ÷ (1 − impostos − margem mínima) |
| Preço de equilíbrio (total) | custo operacional ÷ (1 − impostos) |
| Preço unitário | preço total ÷ quantidade |
| Lucro estimado | venda − custo operacional − impostos sobre a venda |
| Margem efetiva | lucro ÷ venda × 100 (margem sobre a **receita**, não markup) |

Análise de viabilidade (todas as porcentagens viram frações, cálculo em Decimal):

| Resultado | Fórmula |
|---|---|
| Custo completo | aquisição + despesas + reserva de contingência (% sobre aquisição + despesas) |
| Lance com margem M | custo completo ÷ (1 − impostos − comissões − M), unitário arredondado **para cima** na precisão do edital |
| Equilíbrio | custo completo ÷ (1 − impostos − comissões) |
| Desconto sobre o teto | (teto − lance) ÷ teto |
| Desconto máximo | (1 − lance mínimo autorizado ÷ valor de referência) × 100 |
| Lance mínimo autorizado | custo completo ÷ (1 − impostos − comissões − máx(margem mínima do item, referência)) |
| Custo de atraso | necessidade de capital × taxa mensal × dias ÷ 30 |

Regras de validação:

- Um campo em branco significa **não informado**, o que é diferente de zero. Cotação em branco não entra na disputa de menor preço. Sem impostos ou margem, o preço não é calculado.
- A quantidade precisa ser maior que zero. Valores e percentuais não podem ser negativos.
- Impostos + margem precisam somar menos de 100 %, para evitar divisão por zero ou preço negativo.
- O sistema mostra um alerta quando o preço de venda ou o preço mínimo ultrapassa o teto do edital, e quando há prejuízo.

Para rodar os testes: `.venv\Scripts\python.exe -m unittest discover -s tests`

## Banco de dados

O banco fica em `database\ativalicitei.db` e tem as tabelas `licitacoes`, `itens`, `fornecedores`, `cotacoes`, `custos`, `precificacao` `configuracoes`, `tipos_despesa`, `despesas` (lançamentos da composição), `premissas_licitacao`, `analises` (histórico de pareceres), `uso_ia` (tokens consumidos), `empresa`, `locais_saida`, `veiculos`, `destinos`, `trajetos`, `alternativas_execucao`, `provedores_ia` e, desde a versão 7, `radar_licitacoes`, `radar_itens`, `radar_documentos`, `radar_favoritos`, `radar_consultas`, `radar_configuracoes`, `radar_logs`, `ibge_estados` e `ibge_municipios` e, desde a versão 8, `prazos`, `alertas`, `dashboard_config`, `dashboard_cache` e `dashboard_insights`. Na versão 9 a tabela `provedores_ia` aceita o tipo `anthropic` e ganhou `limite_custo_mes`; na 10, `radar_consultas` ganhou `chave` (filtros normalizados) e `duracao_ms`, `radar_licitacoes` ganhou `detalhes_em`, e foram criados índices para o cache. Na versão 11 vieram as tabelas do WhatsApp (`whatsapp_config`, `whatsapp_instancias`, `whatsapp_autorizados`, `whatsapp_mensagens`, `whatsapp_eventos`); na 12, as das automações (`automacao_config`, `automacao_monitores`, `automacao_execucoes`, `automacao_vistos`, `automacao_notificacoes`, `travas`, `worker_estado`, `worker_eventos`); na 13, `agente_confirmacoes`, `agente_interacoes` e `radar_pontuacoes`. O banco passa a usar o modo WAL (acesso simultâneo do programa e do Worker). Na versão 14 (cadastro de automações) as tabelas existentes foram ampliadas em vez de duplicadas: `automacao_monitores` ganhou descrição, categoria, prioridade, operador, regra de exclusão, regiões, situações, sigilosas, mínimo de itens, prazo mínimo, horários e modo de envio, fuso, tipos de notificação e ações; `automacao_vistos` ganhou classificação, oportunidade e contagem de alterações; `automacao_execucoes` ganhou fonte, descartados, análises IA e falhas; e foram criadas `automacao_fila_alertas` (envios agrupados) e `automacao_entregas` (o que cada destinatário já recebeu, sem repetição). Na versão 15 (monitoramento por itens) foram criadas `radar_produtos` (produtos e serviços monitorados) e `radar_itens_match` (itens compatíveis por contratação e produto); `radar_licitacoes` ganhou `itens_em`, `itens_completos` e `itens_ref` (validade do cache dos itens); `automacao_monitores` ganhou `produtos` e `modo_pesquisa`; e `automacao_vistos` ganhou `itens` (assinatura dos itens já avisados). Na versão 16 (mapa de cotação inteligente) `cotacoes` ganhou `data_cotacao`, `validade_ate` e `frete_valor`, `itens` ganhou `codigo_catalogo` e foram criadas `referencias_preco` e `pedidos_cotacao`; na 17 (Copiloto), `copiloto_mensagens` e `copiloto_consumo`; na 18 (credenciais), `credenciais_api`, `credenciais_chave_mestra` e `credenciais_eventos`; na 19 (conectividade), `conectividade_config`, `conectividade_estado` e `conectividade_eventos`; na 20 (backup), `backup_config`, `backup_historico`, `restauracao_historico` e `backup_execucao` (nenhuma senha ou credencial é gravada nelas). Versão atual do esquema: 20. Ele usa chaves estrangeiras e consultas parametrizadas.

Os valores são gravados como texto decimal exato. `NULL` significa "não informado".

Mudanças futuras de estrutura serão feitas por migrações numeradas (`PRAGMA user_version`). O banco existente nunca é recriado, e antes de cada migração uma cópia é salva em `backups\`.

Os erros inesperados ficam registrados em `database\erros.log`.
## Privacidade e dados locais

O banco de dados de produção, credenciais, backups, documentos baixados e exportações não fazem parte do repositório. A instalação limpa não cria licitações de exemplo nem autoriza IA em nuvem automaticamente. Os endereços públicos de serviços e modelos disponíveis são padrões técnicos, não credenciais. Para migrar uma instalação, use a restauração da Central de Backup com um backup confiável. Configure as chaves de API no novo computador.

## Desenvolvedor e apoio ao projeto

**Desenvolvido por Leomar Soares de Almeida.**

- WhatsApp: [(65) 99676-0062](https://wa.me/5565996760062)
- E-mail: [leomarsa@gmail.com](mailto:leomarsa@gmail.com)
- Projeto: https://github.com/leomarsa/ativalicitei

### Apoie o projeto

O AtivaLICITEI é gratuito. Se desejar contribuir com sua continuidade, apoie o projeto com qualquer valor via PIX.

**Chave PIX (e-mail):** `leomarsa@gmail.com`

Contribuição voluntária, sem obrigação de pagamento.

No Dashboard, clique em **♡ Apoie o projeto** para abrir a janela Sobre já com o card de apoio em destaque. A mesma
janela abre em *Configurações › Sobre o AtivaLICITEI* e ao clicar em "Desenvolvido por Leomar Soares de Almeida", no
centro do rodapé.

A janela Sobre (versão 3.3) mostra a logomarca, o avatar do Copiloto, a versão atual, a licença MIT, a versão da
estrutura do banco de dados e os botões WhatsApp, E-mail, GitHub, Documentação e Versões disponíveis. O card
**Apoie o AtivaLICITEI** traz o beneficiário, o tipo de chave e os botões **Copiar chave PIX** e **Compartilhar
projeto** (copia o endereço do repositório), com confirmação visual. Funciona sem internet, abre uma única vez e fecha
com Fechar, ✕ ou ESC. Nenhuma função depende de contribuição e não há avisos automáticos. Os dados ficam centralizados
em `creditos.py`. O histórico de versões está no [CHANGELOG](CHANGELOG.md).

## Licença

Distribuído sob a [licença MIT](LICENSE).
