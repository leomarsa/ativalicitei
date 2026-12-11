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
