# Build Windows — AtivaLICITEI

## Estrutura

| Parte | Origem e localização |
| --- | --- |
| Interface Tkinter/TTK | `main.py` inicia a janela. `estilo.py`, `responsive_layout.py` e `ui_icons.py` cuidam dos estilos, do layout e dos ícones. |
| Recursos | `assets/` contém `icone.ico`, `icone.png`, logos e avatar. `paths.resource_path()` resolve os recursos na raiz do projeto ou em `sys._MEIPASS`. `database.ASSETS_DIR` atende os módulos de interface e relatórios. |
| SQLite e configurações | `database.py` define o esquema, as migrações e o acesso. Configurações gerais e dos provedores ficam no banco. O primeiro uso cria o esquema local. |
| Pasta gravável | Distribuição em `%LOCALAPPDATA%\AtivaLICITEI\data`. O banco é `database.sqlite3`. Logs, backups, exportações e documentos usam subpastas. Em desenvolvimento, a raiz de dados é `.\data`. |
| Credenciais | O sistema usa o cofre existente e as chaves por usuário no Windows. O build inclui código e recursos. Banco, credenciais, logs e exportações ficam fora. |
| Dependências | `requirements.txt` reúne as bibliotecas da aplicação. `requirements-dev.txt` inclui a suíte opcional com Pytest. `requirements-build.txt` adiciona PyInstaller. |
| Worker | O executável usa o argumento `--worker` para rodar em processo separado. |

Na primeira abertura, se houver um banco no caminho antigo conhecido e o novo ainda estiver ausente, o sistema cria uma cópia consistente com a API de backup do SQLite. Em desenvolvimento, a origem é `.\database\ativalicitei.db`. No pacote anterior por usuário, a origem é `%LOCALAPPDATA%\Programs\AtivaLICITEI\database\ativalicitei.db`. O banco antigo fica disponível. Para uma instalação em outro computador, o banco começa vazio.

As migrações usam `PRAGMA user_version` e uma transação SQLite. Cada conexão ativa chaves estrangeiras e a inicialização solicita WAL. Antes de migrar um banco existente, o sistema cria `backup_AAAAMMDD_HHMMSS.sqlite3` em `data\backups` e conserva até dez backups automáticos. Os backups manuais têm nomes separados.

## Compilar

No Windows x64, em PowerShell, na raiz do repositório. Use Python x64 com Tcl/Tk e Inno Setup 6 ou 7.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt -r requirements-build.txt
.\.venv\Scripts\python.exe -m pip check
.\validar.bat --pytest
.\build_exe.bat
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" .\installer.iss
```

O PyInstaller produz `dist\AtivaLICITEI\AtivaLICITEI.exe` em modo onedir, sem console. Para testar sem o instalador, copie a pasta `dist\AtivaLICITEI` inteira. A compilação do Inno gera `dist\installer\AtivaLICITEI-Setup-x64.exe`. No Inno Setup 7 desta máquina, use `C:\Program Files\Inno Setup 7\ISCC.exe`. Confira se a edição instalada é adequada ao uso previsto. [Licenças do Inno Setup](https://jrsoftware.org/inno-setup/purchase)

O instalador usa Program Files para os binários e cria atalhos no Menu Iniciar e, se selecionado, na Área de Trabalho. Feche o aplicativo e pare o Worker antes de atualizar. O mutex informa ao instalador que algum deles ainda está aberto. A desinstalação remove os binários e atalhos. Os dados do perfil permanecem em LocalAppData.

A leitura de texto de PDFs usa o pypdf. O pacote distribuído exclui PyMuPDF e seu alias fitz.

## Checklist no segundo computador

- Instale com uma conta autorizada a gravar em Program Files. Abra pelo Menu Iniciar e confira a logo, o ícone e o avatar.
- Confira a criação de `%LOCALAPPDATA%\AtivaLICITEI\data\database.sqlite3`. Altere o emitente de teste, salve e abra novamente para verificar persistência.
- Inicie e encerre o Worker na interface. Verifique seu log em `data\logs`.
- Faça backup, reinstale por cima da versão anterior e confira a preservação do registro. Teste a desinstalação em uma cópia de avaliação e confirme que o banco ficou no perfil.
- A interface local dispensa porta de entrada. Radar, câmbio, clima e IA em nuvem dependem de acesso aos serviços externos. O Webhook opcional do WhatsApp usa por padrão `127.0.0.1:8787`. Se habilitado para acesso remoto, siga a política de rede da empresa.
- Se o Defender ou o SmartScreen bloquear o arquivo, confirme sua origem e consulte a TI. Para distribuição interna recorrente, siga a política da empresa para assinatura de código. [Microsoft SmartScreen](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)

### Atualizar uma instalação existente

O Setup identifica a instalação Windows anterior pelo mesmo AppId. Na execução interativa, oferece **atualizar ou cancelar**. Se aceitar, usa a pasta registrada no Windows. Em execução silenciosa, a atualização usa essa mesma pasta sem confirmação na tela. Versões mais antigas são recusadas quando a versão instalada puder ser comparada.

O instalador substitui os arquivos do programa e remove somente resíduos conhecidos do PyMuPDF dentro de `_internal`. Banco, backups e configurações continuam no perfil de dados. Antes de atualizar, feche o aplicativo e o Worker, e faça um backup pelo sistema.

Para cada release, ajuste `VERSAO` em `main.py` e execute `gerar_instalador.bat`. O script passa essa versão ao Inno Setup. O instalador portátil antigo tem um fluxo separado de cópia do banco legado descrito acima.

### Atalho na Área de Trabalho

Em **Atalhos**, a opção **Criar ícone do AtivaLICITEI na Área de Trabalho** vem marcada na instalação inicial. O atalho usa o ícone da marca instalado pelo Setup e abre o aplicativo. O Menu Iniciar também recebe um atalho.

O instalador usa `assets/ativalicitei_instalador.ico`, produzido a partir de `img/ativalicitei_icon.png`. O Setup instala esse arquivo e o referencia nos atalhos. Para trocar apenas o ícone do Setup e dos atalhos, recompile `installer.iss` sobre a distribuição existente.

### Publicar uma versão para o Radar

Publique uma versão estável em GitHub Releases, com tag no formato vMAJOR.MINOR.PATCH igual à versão do executável, e anexe AtivaLICITEI-Setup-x64.exe em Assets. A partir de uma instalação anterior com o Radar de versões, abra Configurações > Verificar nova versão e confirme o aviso no Dashboard. O botão abre a página de lançamentos para o usuário baixar e executar o Setup.

### Validação da 3.4.0

Execute `gerar_instalador.bat` no Windows x64. Na primeira abertura, confira a migração para o esquema 21 em uma instalação de teste. Valide Portfólio, busca por itens no Radar, Viabilidade e atualização sobre uma cópia com dados antigos. Publique o executável do instalador validado na Release v3.4.0.


## 2026-12-14 — OCR de PDFs digitalizados

O OCR usa pypdfium2, RapidOCR e ONNX Runtime. Instale as dependências com `.venv\Scripts\python.exe -m pip install -r requirements.txt` e valide o reconhecimento de um PDF digitalizado no executável antes de distribuir o instalador. A configuração do PyInstaller coleta os recursos do RapidOCR presentes no ambiente de build.


## 2026-12-14 — OCR local opcional e leitura pelo Claude

O executável inclui o OCR local (RapidOCR com os modelos, ONNX Runtime e pypdfium2) quando essas bibliotecas estão na `.venv` de build: `.venv\Scripts\python.exe -m pip install -r requirements.txt`. Se o OCR não estiver instalado, o `app.spec` mostra um aviso e gera o executável mesmo assim, porque a Cotação com IA lê as páginas digitalizadas pelo Claude (com autorização do usuário). O build só é interrompido se faltarem o OCR e o SDK `anthropic`.
