# Backup e migração

Tela: **Configurações › Backup e migração** (também em *Arquivo › Backup e migração* e no menu Configurações).
Serve para levar uma instalação inteira do AtivaLICITEI para outro computador e como cópia de segurança manual.

## O que vai no arquivo

Um único arquivo `AtivaLICITEI_Backup_AAAA-MM-DD_HHMMSS.zip` (ou `.zip.aes`, protegido por senha):

| Parte | Conteúdo |
|---|---|
| `manifesto.json` | versão do programa e do banco, data, computador de origem, resumo do conteúdo, tamanho e SHA-256 de cada arquivo |
| `dados/ativalicitei.db` | o banco inteiro, copiado pela API de backup do SQLite (consistente mesmo com o Worker gravando) |
| `credenciais/credenciais_exportadas.json` | só com senha: as chaves de API, cifradas por AES-256-GCM com chave derivada da senha (Argon2id ou scrypt) |
| `arquivos/exportacoes/…` | relatórios, planilhas e pedidos de cotação gerados (opcional) |
| `arquivos/documentos_radar/…` | editais e anexos baixados pelo Radar (opcional) |

Todas as configurações ficam no banco e vão junto: Geral e percentuais, Emitente e locais de saída, veículos,
provedores e base de conhecimento da IA, Copiloto, Dashboard, Radar (filtros, portfólio, alertas), WhatsApp,
automações e Worker, portfólio e fichas importadas dos catálogos, tipos de despesa e todo o histórico.

Nunca entram: backups anteriores, logs, caches, a chave mestra do cofre, arquivos `.key`, `.env` ou certificados.

## Credenciais (chaves de API)

O cofre do banco é protegido pela DPAPI do Windows, vinculada ao computador e ao usuário: em outra máquina ele não
abre. Por isso:

- **Com senha** (recomendado): as credenciais legíveis são exportadas cifradas pela senha e o pacote inteiro é
  cifrado (AES-256-GCM em blocos autenticados). Na importação elas são re-cifradas com a chave do computador novo.
- **Sem senha**: o arquivo não leva credenciais; cadastre-as de novo depois de importar.
- Em nenhum caso há credencial em texto puro no arquivo. A senha nunca é gravada (nem no histórico).

## Importação

1. Escolha o arquivo (e a senha, se protegido). O pacote é decifrado e extraído numa pasta temporária, recusando
   caminhos absolutos, `..`, links simbólicos, arquivos fora do manifesto e SHA-256 divergente. Nada é alterado.
2. A tela mostra origem, versão e o resumo do conteúdo. Um banco mais novo que o programa é bloqueado (atualize o
   AtivaLICITEI antes); um banco mais antigo é migrado ao reiniciar.
3. Ao confirmar: o Worker é parado; o cofre do outro computador é descartado (se não abrir aqui); uma cópia do banco
   atual é guardada em `backups\ativalicitei_<data>_antes_importacao.db`; os arquivos são copiados para a pasta de
   dados deste computador (os caminhos dos documentos do Radar são corrigidos); o banco é gravado numa transação do
   SQLite e validado; as credenciais são importadas; a inicialização automática do Worker é recriada se estava
   ligada. Qualquer falha nesse trecho recoloca o banco e os arquivos anteriores.
4. O programa reinicia com os dados importados.

*Só verificar* faz o passo 1 e mostra o resumo, sem alterar nada.

A aba lista sozinha os backups encontrados na pasta de backups deste computador (no programa instalado,
`%LOCALAPPDATA%\AtivaLICITEI\data\backups`), em `data\backups` ou `backups` ao lado do programa, na Área de
Trabalho, Downloads, Documentos (também do OneDrive) e na raiz de pendrives e discos. Cópias simples do banco
(`.sqlite3`/`.db`) dessas pastas de backups também podem ser importadas (só o banco, sem arquivos nem credenciais).

## Backup automático

Em *Configurações › Backup e migração › 3. Backup automático*: ligue, escolha **diário** ou **semanal**, o horário, a
pasta (em branco = pasta de backups do programa; de preferência um disco externo ou pasta sincronizada com a nuvem)
e quantos backups automáticos guardar (padrão 7). *Salvar agendamento* (ou o Salvar da janela) grava.

- Quem faz: o Worker, se estiver ligado, confere a cada minuto; o programa aberto confere 2 minutos depois de abrir
  e a cada 15 minutos. A trava `backup` impede duas cópias ao mesmo tempo.
- Se o computador estava desligado no horário, o backup sai na primeira conferência depois, e o próximo não vem
  antes de 12 horas (diário).
- O pacote é o mesmo da exportação, **sem senha e sem credenciais** (para migrar, use a exportação com senha).
- Depois de uma falha (pendrive desconectado, sem espaço), nova tentativa só após 30 minutos; a falha aparece no
  histórico e no resumo da aba.
- Retenção: apaga só os backups **automáticos** mais antigos que ele mesmo criou na pasta configurada. Backups
  manuais e outros arquivos nunca são apagados.
- Configurações (tabela `configuracoes`): `backup_auto_ativo`, `backup_auto_frequencia`, `backup_auto_hora`,
  `backup_auto_destino`, `backup_auto_manter`, `backup_auto_arquivos`, `backup_auto_ultimo`, `backup_auto_falha_em`.
  Sem migração de banco.

## Teste de migração (instalação nova)

1. No computador atual: Configurações › Backup e migração › marque *Proteger com senha*, defina a senha e clique em
   *Exportar backup agora*. Copie o arquivo `.zip.aes` para um pendrive.
2. No computador novo: instale o AtivaLICITEI com o Setup e abra o programa uma vez.
3. Copie o arquivo para a Área de Trabalho, Downloads ou deixe no pendrive. Em Configurações › Backup e migração ele
   aparece em *Backups encontrados*: selecione, clique em *Só verificar* (opcional) e em *Importar selecionado*,
   com a mesma senha. Confirme.
4. Depois do reinício, confira: licitações e itens, Portfólio, Configurações (Geral, Emitente, IA), Segurança e
   Credenciais (as chaves aparecem e o *Testar conexão* funciona), Radar e Automações.
5. Se o Worker era iniciado com o Windows, confira em Automações; ele não é iniciado automaticamente após importar.

## Arquivos

- `backup_manager.py`: exportação, manifesto, histórico (sem tkinter).
- `backup_restore.py`: verificação, extração segura, importação e reversão (sem tkinter).
- `backup_crypto.py`: arquivo `.zip.aes` (AES-256-GCM em blocos de 1 MiB, KDF da senha com limites conferidos).
- `backup_ui.py`: aba de Configurações (operações em thread, progresso e cancelamento).
- `backup_agendado.py`: agendamento, execução e retenção do backup automático (sem tkinter).
- Banco: migração **22** (`backup_historico`, sem senhas).
- Testes: `tests/test_backup.py` (pastas e bancos temporários, credenciais fictícias).
- Testes do automático: `tests/test_backup_agendado.py`.
