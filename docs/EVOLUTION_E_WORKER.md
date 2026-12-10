# AtivaLICITEI 2.7 — Evolution API (WhatsApp), Radar Automático, Worker e Agente de IA

Este guia explica como ligar o WhatsApp Connect a um servidor **Evolution API v2**, manter o **AtivaLICITEI Worker** rodando em segundo plano e usar o **Agente de IA** pelo WhatsApp.

Tudo vem **desligado por padrão**. Nada é enviado enquanto a integração não for configurada, testada e ativada.

---

## 1. Pré-requisitos

- Um servidor Evolution API v2 (próprio ou contratado) com a **API Key global** (variável `AUTHENTICATION_API_KEY` do servidor).
- Um número de WhatsApp dedicado para o AtivaLICITEI. Use preferencialmente um número comercial, não o pessoal.
- Para receber mensagens, uma de duas opções:
  - **webhook:** o servidor Evolution precisa alcançar este computador;
  - **consulta periódica:** o servidor precisa guardar as mensagens, com `DATABASE_ENABLED=true` e `DATABASE_SAVE_DATA_NEW_MESSAGE=true`.
- As dependências da versão 2.7 (`apscheduler`). O `iniciar.bat` instala sozinho na próxima abertura.

## 2. Configurar o servidor (WhatsApp Connect › Conexão)

1. **URL da Evolution API**: por exemplo `https://evolution.seudominio.com.br`.
   - HTTPS é obrigatório. HTTP só é aceito para `localhost` ou para a rede interna (192.168.x, 10.x, 172.16–31.x).
   - A URL não pode conter usuário, senha nem parâmetros.
2. **API Key**:
   - fica no **Gerenciador de Credenciais do Windows**, no alvo `AtivaLICITEI/evolution`, e nunca vai para o banco nem para os logs;
   - a variável de ambiente `EVOLUTION_API_KEY`, se existir, tem prioridade;
   - para manter a chave já salva, deixe o campo em branco.
3. **Nome da instância**: padrão `AtivaLICITEI`. Aceita letras, números, `.`, `_` e `-`.
4. **Versão da API**: `v2`.
5. Clique em **Salvar configuração** e depois em **Testar conexão**. O status do servidor deve ficar *Online*.
6. Clique em **Conectar instância**:
   - a instância é criada no servidor se ainda não existir, e o QR Code aparece;
   - no celular, abra **WhatsApp › Aparelhos conectados › Conectar aparelho** e leia o código;
   - o status é verificado a cada 5 s por até 2 minutos.
7. Na aba **Números autorizados**, cadastre quem pode receber alertas e conversar com o agente.
   - Sem número autorizado, nada é enviado e nada é respondido. A restrição é obrigatória e não pode ser desligada.
   - Para cada número, marque *Receber alertas* e/ou *Usar o agente*.
8. Use **Enviar teste**. Ele pede confirmação e só envia para um número autorizado.
9. No rodapé, clique em **Ativar integração**.

Na aba **Instâncias** estão a lista de instâncias do servidor, o status, reiniciar e desconectar.

## 3. Receber mensagens

### Opção A — Webhook (receptor local)

O Worker abre um receptor HTTP no endereço configurado:

- padrão `127.0.0.1:8787`;
- caminho `/webhook/evolution`;
- verificação de saúde em `GET /saude`.

Cada chamada precisa trazer o cabeçalho `X-AtivaLICITEI-Token` com o token gerado na tela. Sem ele, a resposta é **401**.

O token fica no Gerenciador de Credenciais (`AtivaLICITEI/evolution_webhook`). Há botões para copiar o token e para gerar um novo.

O receptor:

- aceita só POST JSON de até 1 MB;
- ignora mensagens enviadas pelo próprio número, grupos e eventos de outra instância;
- não guarda o conteúdo bruto recebido.

**Como o servidor Evolution chega até este computador:**

- **Servidor na mesma rede:** em *Receptor local*, escolha `0.0.0.0` e libere a porta 8787 no Firewall do Windows somente para o IP do servidor. A URL de retorno fica `http://IP-DESTE-PC:8787/webhook/evolution`.
- **Servidor na internet:** use um túnel HTTPS, como Cloudflare Tunnel ou ngrok, apontando para `http://127.0.0.1:8787`. Informe a URL pública como URL de retorno, por exemplo `https://ativalicitei.seudominio.com.br/webhook/evolution`. Não exponha a porta diretamente na internet.

Depois, clique em **Salvar webhook** e em **Aplicar na Evolution**. O sistema chama `POST /webhook/set/{instância}` com o cabeçalho do token e os eventos `MESSAGES_UPSERT`, `CONNECTION_UPDATE` e `QRCODE_UPDATED`. Use **Verificar** para conferir.

### Opção B — Consulta periódica (sem expor o computador)

Escolha **Consulta periódica**. O Worker consulta `POST /chat/findMessages/{instância}` a cada 30 s e lê somente as mensagens novas dos números autorizados.

O servidor precisa estar com `DATABASE_SAVE_DATA_NEW_MESSAGE=true`.

## 4. Fila de envio

Toda mensagem passa pela fila, gravada na tabela `whatsapp_mensagens`:

- **Deduplicação:** o mesmo conteúdo para o mesmo número não é enfileirado duas vezes.
- **Intervalo entre envios:** padrão 3 s.
- **Limite por hora:** padrão 60.
- **Tentativas:** no máximo 3, com espera de 30 s, 2 min e 10 min.
- **Erros que não repetem:** chave inválida (401) e erros de configuração (4xx).
- **Envio interrompido:** uma mensagem que ficou "enviando" (queda de energia, por exemplo) vira *falha* com o aviso "verifique no WhatsApp antes de reenviar". Assim, o sistema não envia em duplicidade.
- **Números que perderam a autorização:** os envios pendentes são cancelados.
- **Documentos:** só PDF, até 16 MB.

O histórico fica em **WhatsApp Connect › Mensagens** e em **Histórico**, com as ações *Reenviar*, *Cancelar* e *Processar fila agora*.

## 5. Radar Automático (Automações)

Cada **monitor** é independente e tem:

- nome;
- palavras de inclusão (basta uma) e de exclusão;
- estados e municípios (lista do IBGE);
- modalidades (nenhuma marcada significa todas);
- faixa de valor estimado (licitação sem valor fica fora quando há faixa);
- fontes (PNCP e/ou Compras.gov.br);
- frequência: 15, 30, 60 ou 120 min, diária ou horários personalizados;
- dias da semana e janela de horário;
- avisos: WhatsApp, Dashboard, alterações de edital e mudança de prazo;
- análise de compatibilidade (opcionalmente com IA) com pontuação mínima;
- destinatários (números autorizados);
- status ativo ou pausado.

**Como cada execução funciona:**

- Reaproveita o **cache inteligente do Radar**. Se uma busca com os mesmos filtros estiver válida, as APIs não são chamadas.
- Usa uma trava global, `radar_api`. Só uma busca nas APIs acontece por vez, entre o programa e o Worker. Se as APIs estiverem ocupadas, usa o cache anterior ou tenta de novo em 2 minutos.
- Uma trava por monitor impede execuções simultâneas do mesmo monitor.
- Compara com o que já foi visto (`automacao_vistos`) e detecta três tipos de ocorrência:
  - **novas licitações**;
  - **alterações** no objeto, valor, situação ou data de atualização da fonte;
  - **mudanças de prazo** de propostas.
- A **primeira execução** apenas registra a base e envia um único resumo.
- Cada ocorrência é avisada **uma só vez** (`automacao_notificacoes`), no Dashboard (alertas) e no WhatsApp, em uma mensagem agrupada por destinatário (máximo configurável por execução).
- Falha de uma execução fica registrada em *Execuções* e o monitor é reagendado. Execuções interrompidas por queda do Worker aparecem como *Interrompida*.

**Pausar todas** suspende todos os monitores sem alterar os cadastros.

## 6. AtivaLICITEI Worker

O Worker é o processo `worker.py`. Ele roda sem janela e **continua com o programa fechado**. É responsável por:

- executar os monitores;
- processar a fila do WhatsApp;
- receber mensagens (webhook ou consulta);
- responder pelo agente;
- fazer a limpeza periódica.

- **Iniciar e parar:** em *Automações › Worker* (*Iniciar Worker* / *Parar*), pelo `iniciar_worker.bat` ou com `.venv\Scripts\pythonw.exe worker.py`. Para diagnóstico, `.venv\Scripts\python.exe worker.py --uma-vez` executa um ciclo e encerra.
- **Iniciar com o Windows:** a opção cria o valor `AtivaLICITEI Worker` em `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. Vale só para o usuário atual e não precisa de administrador. Desmarcar remove o valor.
- **Iniciar junto com o AtivaLICITEI:** abre o Worker quando o programa é aberto, se ele ainda não estiver rodando.
- **Uma instância só:** a trava `worker` é renovada a cada 30 s. Um segundo Worker encerra sozinho.
- **Recuperação:** ao iniciar, as execuções e os envios que ficaram pela metade são marcados e reagendados.
- **Agenda:** fica no banco (`proxima_execucao` de cada monitor), então sobrevive a reinícios. Usa o APScheduler (BackgroundScheduler, coalesce, max_instances=1). Se ele faltar, usa um agendador interno equivalente.
- **SQLite entre processos:** modo WAL, `busy_timeout` de 30 s, uma conexão por thread e travas atômicas em transação.
- **Logs:** `logs\worker.log` (rotativo, 1 MB × 5) e eventos em *Automações › Worker* e *Histórico*. Chaves e tokens nunca são registrados.

## 7. Agente de IA no WhatsApp (Agente de IA)

**Para ligar:**

1. Ative *Agente ativo* na tela **Agente de IA**.
2. Ative *Respostas do agente de IA* em **WhatsApp Connect**.
3. Marque *Usar o agente* no número autorizado.
4. Deixe o Worker rodando.

Exemplos de mensagens:

| Mensagem | O que faz |
|---|---|
| `buscar licitações de painéis LED em MT` | busca no Radar (cache primeiro) e lista as melhores, com pontuação de compatibilidade |
| `oportunidades de hoje` | novidades dos monitores no dia |
| `o que encerra amanhã` / `encerram em 3 dias` | prazos de propostas próximos |
| `monitorar lousas interativas em MT` | cria um monitor (pede confirmação) |
| `pausar automação` / `pausar monitor X` / `retomar` | pausa ou retoma (pede confirmação) |
| `analisar edital 12345678000190-1-000123/2026` | análise do edital com os provedores de IA configurados |
| `compatibilidade 1234...` | pontuação 0–100 em relação ao portfólio |
| `importar licitação 1234... global` (ou `item 1,2` / `lote`) | cria a licitação no sistema (pede confirmação) |
| `enviar relatório de viabilidade` | gera o PDF do Relatório Estratégico e envia |
| `viabilidade` | parecer preliminar com o motor financeiro em Python |
| `resumo` / `ajuda` | resumo do sistema / lista de comandos |

**Regras de segurança:**

- **Confirmação:** ações que modificam dados (importar, criar ou pausar monitores) só acontecem depois de o mesmo número responder `SIM <código>` dentro da validade (padrão 15 min).
- **Texto, nunca comando:** as mensagens recebidas são tratadas apenas como texto. Nenhuma é executada como comando do sistema operacional. O agente não altera arquivos, não altera cotações nem margens, e **não dá lances nem envia propostas**.
- **IA só classifica:** a IA (opcional) apenas entende frases livres e pontua a compatibilidade. Números financeiros vêm sempre do motor de cálculo em Python. Dados ausentes resultam em **DADOS INSUFICIENTES**, sem valores inventados.
- **Provedores:** são usados os provedores de IA já configurados, com a alternância existente. Provedores pagos só são usados se estiverem autorizados.
- **Mensagens antigas:** mensagens com mais de 30 minutos ao chegar são ignoradas (por exemplo, depois de o computador ficar desligado).
- **Simulação:** a tela tem **Testar o agente**, uma simulação local que não envia nada.

## 8. Solução de problemas

| Sintoma | Verifique |
|---|---|
| "Chave inválida (401)" | API Key global do servidor |
| QR Code não aparece | a instância pode já estar conectada (veja *Instâncias*); reinicie a instância |
| Mensagens não chegam | Worker rodando? webhook aplicado (*Verificar*)? token correto? túnel ativo? Em consulta periódica: `DATABASE_SAVE_DATA_NEW_MESSAGE=true` |
| Mensagem "ignorada" no histórico | número não autorizado, agente desligado para o número, ou mensagem que não é texto |
| Envios em "falha" | veja a mensagem de erro; envio interrompido deve ser conferido no WhatsApp antes de *Reenviar* |
| Worker não inicia | `logs\worker.log`; rode `python worker.py --uma-vez` no prompt para ver o erro |
