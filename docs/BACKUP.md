# Central de Backup e Restauração (versão 3.5)

Abra em **Configurações › Backup e Restauração** (botão na janela Configurações ou menu *Configurações*) ou em
**Arquivo › Backup e Restauração**. O menu *Arquivo* também tem *Fazer backup rápido agora*, *Restaurar backup…* e
*Abrir pasta de backups*.

> **Nunca publique backups ou dados de produção no GitHub.** Os padrões `AtivaLICITEI_Backup_*`, `*.aes`, `*.db`,
> `backups/` e `database/` estão no `.gitignore`.

## Tipos de backup

| Tipo | Conteúdo |
|------|----------|
| Rápido | Banco SQLite completo: licitações, itens, fornecedores, cotações, despesas, configurações, automações, histórico e o cofre de credenciais (que continua criptografado). |
| Completo | Tudo do rápido + arquivos do programa (`.py`, scripts `.bat`, `assets`, avatar do Copiloto, `docs`, documentos baixados, editais, relatórios, planilhas exportadas e configurações locais) + `ambiente\requirements-lock.txt`, `ambiente\runtime.json` e `ambiente\restaurar_ambiente.bat`. |

Nunca entram: backups anteriores, `.venv`, `__pycache__`, caches, temporários, logs, `.git`, `.env`, arquivos `.key`
e a cópia "solta" do banco (o banco vai sempre pela API de backup do SQLite, consistente mesmo com o programa e o
Worker gravando em modo WAL). O `.venv` não é copiado porque não é portátil; o `restaurar_ambiente.bat` (ou o
`instalar.bat`) recria o ambiente com as versões exatas registradas.

Com senha, o backup também leva os arquivos de `%APPDATA%\AtivaLICITEI` (configurações locais).

## Pacote

`AtivaLICITEI_Backup_Completo_2026-12-10_180000.zip` (ou `.zip.aes` quando protegido por senha), com:

```text
manifesto.json                     versão do programa e do banco, data, tipo, computador, runtime,
                                   compatibilidade e a lista de arquivos com tamanho e SHA-256
dados/ativalicitei.db              banco (API de backup do SQLite, conferido com PRAGMA integrity_check)
credenciais/credenciais_exportadas.json   (opcional) credenciais protegidas pela senha do backup
aplicacao/...                      arquivos do programa (backup completo)
appdata/...                        configurações locais (somente com senha)
ambiente/...                       dependências exatas e script de recriação do ambiente
```

O pacote é montado numa pasta temporária dentro do destino, verificado (SHA-256 de cada arquivo; com senha, também
decifrado de novo para conferência) e só então recebe o nome definitivo. Um cancelamento ou falha não deixa arquivo
parcial no destino.

## Proteção por senha

- AES-256-GCM em blocos de 1 MiB, cada bloco autenticado (com número de sequência e marca de último bloco: arquivos
  truncados, reordenados ou alterados são detectados).
- Chave derivada da senha por **Argon2id** (64 MiB, 3 iterações) ou, se a biblioteca não oferecer, **scrypt**
  (N = 2¹⁷). Não é usada a criptografia fraca do formato ZIP.
- Senha com no mínimo 12 caracteres, misturando letras e números ou símbolos. Ela **nunca** é gravada no banco nem em
  arquivo. A senha dos backups automáticos protegidos fica no cofre de credenciais (*Segurança e Credenciais*,
  item "Backup do AtivaLICITEI").
- Sem a senha, o backup não pode ser restaurado. Guarde-a em local seguro.

### Credenciais em outro computador

As credenciais do cofre são protegidas pela DPAPI do Windows: funcionam apenas na mesma conta do Windows. Para levar
as chaves para outro computador, marque *Incluir credenciais de API* ao criar um backup com senha; na restauração,
marque *Importar as credenciais exportadas*. Caso contrário, cadastre-as de novo em *Segurança e Credenciais*.

## Backup automático

Executado pelo **AtivaLICITEI Worker** (tarefa verificada a cada minuto):

- frequência diária, semanal (dia da semana) ou mensal (dia 1 a 28), no horário escolhido;
- se o computador estava desligado no horário, o backup é feito quando o Worker voltar;
- após uma falha, nova tentativa depois de 1 hora;
- antes de atualizar o sistema: o `instalar.bat` executa `backup_manager.py --antes-atualizacao`;
- antes de cada migração do banco, o programa continua salvando a cópia automática em `backups\`;
- ao encerrar o programa (opcional), com barra de progresso.

**Retenção** (configurável): 7 diários, 4 semanais, 3 mensais e 5 preventivos/outros. Backups manuais nunca são
removidos automaticamente e a **última cópia íntegra nunca é excluída**.

**Destino**: padrão `backups\` da instalação; pode ser disco externo, pendrive, pasta de rede ou pasta sincronizada
com a nuvem. Antes de cada backup o destino é testado (existe, aceita gravação e tem espaço livre); um destino
indisponível aparece na tela e gera aviso.

## Restauração (12 passos)

1. Selecionar o arquivo; 2. senha (se protegido); 3. verificar a integridade e extrair para pasta temporária;
4. informações do backup; 5. compatibilidade; 6. tipo (rápida = somente dados; completa = dados e programa);
7. confirmação; 8. backup preventivo do estado atual; 9. interrupção do Worker e das operações em segundo plano;
10. restauração; 11. validação do banco; 12. reinício do programa.

Proteções:

- extração somente dos arquivos listados no manifesto, com tamanho e SHA-256 conferidos; caminhos absolutos, `..`,
  unidades (`C:`), barras invertidas e links simbólicos são recusados;
- banco de versão mais nova que o programa: a restauração rápida é bloqueada (atualize o programa ou use a completa);
  banco mais antigo: é atualizado pelas migrações ao reiniciar, sem perda de dados;
- restauração completa de uma versão mais antiga do programa exige confirmação explícita;
- o cancelamento só é aceito antes de o sistema ser alterado; depois disso a restauração conclui ou é revertida
  (banco recolocado a partir da cópia `ativalicitei_*_antes_restauracao.db` e arquivos do programa recolocados);
- o banco é substituído por uma transação do SQLite (nunca fica meio restaurado) e validado com `integrity_check`;
- o histórico de backups e restaurações e a configuração de backup atuais são mantidos.

## Avisos

- **Copiloto** (padrão ligado): backup desatualizado (sem backup há mais de *N* dias, padrão 7), falha no último
  backup, falha de integridade ou destino indisponível.
- **WhatsApp** (opcional): backup concluído, falha, espaço insuficiente, falha de integridade ou de restauração —
  somente para os números autorizados a receber alertas em *WhatsApp Connect*. Nenhuma senha ou credencial é enviada.

## Banco de dados (migração 20)

`backup_config` (parâmetros), `backup_historico` (arquivo, destino, data, tamanho, tipo, versões, SHA-256,
integridade, resultado, duração), `restauracao_historico` e `backup_execucao` (operação em andamento). Nenhuma senha
ou credencial é gravada nessas tabelas.
