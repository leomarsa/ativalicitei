# Segurança e Credenciais (versão 3.2)

Todas as credenciais das integrações (OpenAI, Anthropic Claude, Google Gemini, Groq, OpenRouter, Evolution API e o
token do webhook, Google Maps, OpenRouteService, AwesomeAPI, pesquisa de fornecedores e outras personalizadas) ficam
**cifradas no banco SQLite**, na tabela `credenciais_api`. Nenhuma coluna guarda a chave em texto puro.

## Como a proteção funciona

| Camada | Detalhe |
|---|---|
| Chave mestra | 256 bits aleatórios (`secrets`), criada no computador de cada usuário na primeira abertura. Fica em `credenciais_chave_mestra` **somente protegida pela DPAPI** do usuário do Windows. Nunca vem no instalador nem no repositório. |
| Valores | AES-256-GCM (biblioteca `cryptography`), nonce aleatório de 96 bits e dados associados (provedor, nome e versão). Qualquer alteração do conteúdo, ou troca entre linhas, é detectada na leitura. |
| Sem `cryptography` | No Windows, cada valor é protegido diretamente pela DPAPI (também autenticada), com entropia vinculada à linha. Execute `instalar.bat` para ativar a camada AES-256-GCM. |
| Leitura | A chave só é decifrada quando uma requisição autorizada precisa dela, ou para mostrar a versão mascarada na tela. Só nomes do catálogo (ou personalizados `custom_*`) podem ser lidos. |
| Auditoria | `credenciais_eventos` registra cadastro, alteração, exclusão, ativação, teste, migração, exportação e falhas, **sem o segredo**. |

Variáveis de ambiente (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY` etc.) continuam valendo e têm prioridade. Elas não são
copiadas para o banco.

> A criptografia em repouso protege o banco e os backups contra leitura por ferramentas de banco de dados ou em outro
> computador. Ela **não** protege contra o comprometimento do próprio usuário do Windows ou do processo do
> AtivaLICITEI, que conseguem decifrar as chaves como o programa faz.

## Migração do armazenamento anterior

Ao abrir o programa (e o Worker), as chaves que estavam no Gerenciador de Credenciais do Windows
(`AtivaLICITEI/<nome>`) ou nos arquivos DPAPI (`%APPDATA%\AtivaLICITEI\<nome>.key`) são lidas, cifradas, gravadas,
conferidas e só então confirmadas. A migração é idempotente e não pede as chaves de novo. As cópias antigas
**continuam** onde estavam até você usar **Remover armazenamento anterior** na tela. Essa remoção só acontece se a
cópia do cofre for idêntica e legível.

## Tela Segurança e Credenciais

Em *Configurações › Segurança e Credenciais…*, ou na aba de mesmo nome em *Configurações › Geral e Inteligência
Artificial*:

- tabela com provedor, integração, credencial **mascarada**, criptografia, integridade, situação, conexão, data de
  atualização e último teste;
- ações: cadastrar (campo mascarado), alterar, testar conexão, ativar ou desativar, e excluir (com confirmação);
- remover o armazenamento anterior, exportar com senha, importar, restringir o acesso à pasta do banco e ver os
  eventos.

O botão **Restringir acesso ao banco** aplica, com confirmação, `icacls` com argumentos fixos na pasta `database`:
somente o seu usuário, SYSTEM e Administradores.

## Backup e outro computador

Os backups do banco levam apenas o conteúdo cifrado. Como a chave mestra é ligada à sua conta do Windows, em outro
computador ou usuário as credenciais aparecem como **ilegíveis**. Nesse caso, há duas opções:

1. **Exportar com senha** (arquivo `.alcred`): AES-256-GCM com a chave derivada da senha por **Argon2id** (ou scrypt,
   quando a versão da biblioteca não tiver Argon2id). Use no mínimo 12 caracteres. A senha não é guardada e nada sai
   em texto puro.
2. Cadastrar as chaves de novo na tela.

## Worker

O Worker roda no mesmo usuário do Windows (inicialização em `HKCU\...\Run`), dono da proteção DPAPI. Ele usa o mesmo
cofre e também executa a migração ao iniciar. Se o Worker for iniciado por outro usuário, as credenciais aparecem
como ilegíveis e o problema fica registrado no log, sem o segredo.

## Instalação limpa

O banco é criado com `credenciais_api` vazia e sem chave mestra. A chave mestra é gerada no primeiro uso, no
computador de cada usuário. O repositório e o instalador não contêm chaves, e o `.gitignore` bloqueia `*.db`,
`*.key`, `*.alcred` e `chave_mestra.bin`.

## Testes

`tests/test_credenciais.py` cobre cifra e decifra, ausência de texto puro no banco, chave mestra fora do banco,
adulteração, troca de linhas, chave perdida, migração idempotente, remoção segura do armazenamento anterior, DPAPI
simulada, exportação e importação com senha errada ou arquivo corrompido, instalação limpa, preservação dos dados,
provedores de IA e Worker. `tests/test_interface_credenciais.py` testa a tela. Todos os testes usam credenciais
fictícias.
