"""
configuracoes_ui.py - Janela Configurações do AtivaLICITEI (v3.4.1).

Abas: Geral, Emitente (empresa, tributos e capital de giro, locais de saída, rotas e mapas), Veículos,
Inteligência Artificial e Segurança e Credenciais.

* A barra Salvar/Cancelar é empacotada ANTES das abas (side="bottom"): ela fica sempre visível, mesmo quando uma aba
  é mais alta que a tela (escala de 125 %/150 % do Windows). As abas longas rolam.
* Salvar grava Geral, Emitente (só o que mudou) e IA. Locais de saída e Veículos são cadastros com botões próprios
  ("Salvar local", "Salvar veículo"), gravados na hora.
* Emitente e Veículos saíram da janela Logística e deslocamento; lá ficaram apenas atalhos para estas abas.
"""

import tkinter as tk
from tkinter import ttk

import database
import estilo as E
from calculos import de_db, para_campo

ABAS = ("geral", "emitente", "veiculos", "ia", "credenciais")
TITULOS = {"geral": "  Geral  ", "emitente": "  Emitente  ", "veiculos": "  Veículos  ",
           "ia": "  Inteligência Artificial  ", "credenciais": "  Segurança e Credenciais  "}
CAMPOS_GERAL = ("impostos_padrao", "margem_padrao", "margem_minima_padrao", "empresa", "lance_margem_ideal",
                "lance_margem_competitivo", "margem_minima_referencia")

_instancia = None


def abrir(master, aba="geral", sub=0, ao_salvar=None, ao_alterar=None):
    """Abre (ou traz para frente) a janela Configurações na aba pedida. Retorna a janela."""
    global _instancia
    if _instancia is not None:
        try:
            if _instancia.winfo_exists():
                _instancia.selecionar(aba, sub)
                _instancia.lift()
                _instancia.focus_set()
                return _instancia
        except tk.TclError:
            pass
    _instancia = DialogoConfiguracoes(master, aba=aba, sub=sub, ao_salvar=ao_salvar, ao_alterar=ao_alterar)
    return _instancia


def validar_geral(valores: dict) -> list:
    """valores: Decimal|None por chave de percentual. Retorna a lista de erros (vazia se tudo certo)."""
    erros = []
    nomes = {"impostos_padrao": "Impostos", "margem_padrao": "Margem desejada", "margem_minima_padrao": "Margem mínima",
             "lance_margem_ideal": "Margem do lance ideal", "lance_margem_competitivo": "Margem do lance competitivo",
             "margem_minima_referencia": "Margem mínima de referência"}
    for k, nome in nomes.items():
        d = valores.get(k)
        if d is not None and not (0 <= d < 100):
            erros.append(f"{nome} deve estar entre 0 e 99,99 %.")
    ref = valores.get("margem_minima_referencia")
    if ref is not None and any(valores.get(k) is not None and valores[k] < ref
                               for k in ("lance_margem_ideal", "lance_margem_competitivo")):
        erros.append("As margens dos lances ideal e competitivo não podem ficar abaixo da margem mínima de referência.")
    imp = valores.get("impostos_padrao") or 0
    for k, nome in (("margem_padrao", "margem desejada"), ("margem_minima_padrao", "margem mínima")):
        if valores.get(k) is not None and imp + valores[k] >= 100:
            erros.append(f"Impostos + {nome} devem somar menos de 100 %.")
    return erros


class DialogoConfiguracoes(E.Dialogo):
    def __init__(self, master, aba="geral", sub=0, ao_salvar=None, ao_alterar=None):
        super().__init__(master, "Configurações", 1240, 780)
        self.ao_salvar, self.ao_alterar = ao_salvar, ao_alterar
        self.protocol("WM_DELETE_WINDOW", self.cancelar)
        self.bind("<Escape>", lambda e: self.cancelar())

        # 1) barra de botões primeiro: nunca é empurrada para fora da tela
        barra = tk.Frame(self, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        barra.pack(side="bottom", fill="x")
        self.barra = barra
        self.bt_salvar = ttk.Button(barra, text="Salvar", style="Accent.TButton", command=self.salvar)
        self.bt_salvar.pack(side="right", padx=(4, 16), pady=10)
        self.bt_cancelar = ttk.Button(barra, text="Cancelar", command=self.cancelar)
        self.bt_cancelar.pack(side="right", padx=4, pady=10)
        self.bt_backup = ttk.Button(barra, text="Backup e Restauração…", command=self.abrir_backup)
        self.bt_backup.pack(side="left", padx=(16, 0), pady=10)
        self.lb_dica = tk.Label(barra, bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA, anchor="w", justify="left",
                                text="Salvar grava Geral, Emitente e Inteligência Artificial. Locais de saída e "
                                     "Veículos têm botões próprios e são gravados na hora.")
        self.lb_dica.pack(side="left", padx=16, fill="x", expand=True)

        # 2) abas
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(12, 8))
        self.abas = {}
        self._montar_geral()
        import logistica
        self.emitente = logistica.PainelEmpresa(self.nb, ao_alterar=self._cadastro_alterado,
                                                aba=sub if aba == "emitente" else 0)
        self._adicionar("emitente", self.emitente)
        self.veiculos = logistica.PainelVeiculos(self.nb, ao_alterar=self._cadastro_alterado)
        self._adicionar("veiculos", self.veiculos)
        import ia_config
        q = E.QuadroRolavel(self.nb, fundo=E.FUNDO, estilo_interior="TFrame", padding=0)
        self.aba_ia = ia_config.AbaConfigIA(q.interior)
        self.aba_ia.pack(fill="both", expand=True)
        self._adicionar("ia", q)
        import credenciais_ui
        self._adicionar("credenciais", credenciais_ui.AbaCredenciais(self.nb))
        self._alterou_cadastro = False
        self.selecionar(aba, sub)
        self.mostrar()

    # ------------------------------------------------------------------
    def _adicionar(self, chave, widget):
        self.nb.add(widget, text=TITULOS[chave])
        self.abas[chave] = widget

    def selecionar(self, aba="geral", sub=0):
        if aba in self.abas:
            self.nb.select(self.abas[aba])
        if aba == "emitente" and isinstance(sub, int) and 0 <= sub < len(self.emitente.nb.tabs()):
            self.emitente.nb.select(sub)

    def _montar_geral(self):
        import logistica
        corpo = logistica._aba_rolavel(self.nb, TITULOS["geral"])
        self.abas["geral"] = self.nb.nametowidget(self.nb.tabs()[-1])
        corpo.columnconfigure(1, weight=1)
        self.v = {k: tk.StringVar() for k in CAMPOS_GERAL}
        ttk.Label(corpo, text="Percentuais padrão e empresa", style="Titulo.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(corpo, style="Suave.TLabel", text=(
            "Percentuais padrão usados ao cadastrar novos itens (deixe em branco para não preencher).\n"
            "Eles não alteram itens já cadastrados.")).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 12))
        E.campo(corpo, 2, 0, "Impostos sobre faturamento (%)", self.v["impostos_padrao"], 12, sticky="w")
        E.campo(corpo, 3, 0, "Margem de lucro desejada (%)", self.v["margem_padrao"], 12, sticky="w")
        E.campo(corpo, 4, 0, "Margem mínima aceitável (%)", self.v["margem_minima_padrao"], 12, sticky="w")
        E.campo(corpo, 5, 0, "Empresa (relatórios)", self.v["empresa"], 36)
        ttk.Label(corpo, style="Suave.TLabel", text=(
            "Os dados completos da empresa emitente (CNPJ, endereço da sede, tributos e capital de giro) ficam na aba "
            "Emitente.")).grid(row=6, column=1, sticky="w")
        ttk.Label(corpo, text="Estratégia de lances (administrador)", style="Titulo.TLabel").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(18, 0))
        ttk.Label(corpo, style="Suave.TLabel", wraplength=1080, justify="left", text=(
            "Margens sobre a receita usadas no relatório estratégico: lance ideal, lance competitivo e a margem "
            "mínima de referência que define o LANCE MÍNIMO AUTORIZADO (nenhum item fica abaixo dela; se a "
            "margem mínima do item for maior, vale a do item). Deixe em branco para não usar.")).grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(4, 8))
        E.campo(corpo, 9, 0, "Margem do lance ideal (%)", self.v["lance_margem_ideal"], 12, sticky="w")
        E.campo(corpo, 10, 0, "Margem do lance competitivo (%)", self.v["lance_margem_competitivo"], 12, sticky="w")
        E.campo(corpo, 11, 0, "Margem mínima de referência (%)", self.v["margem_minima_referencia"], 12, sticky="w")
        for k in self.v:
            val = database.obter_config(k)
            self.v[k].set(val if k == "empresa" else para_campo(de_db(val)))
        self._geral_inicial = {k: v.get() for k, v in self.v.items()}

    # ------------------------------------------------------------------
    def _cadastro_alterado(self):
        self._alterou_cadastro = True
        if self.ao_alterar:
            self.ao_alterar()

    def alterado(self) -> bool:
        return ({k: v.get() for k, v in self.v.items()} != self._geral_inicial) or self.emitente.alterado()

    def abrir_backup(self):
        """v3.5: a Central de Backup é uma tela da janela principal; fecha Configurações (confirmando descarte)."""
        if self.alterado() and not E.confirmar(self, "Descartar alterações",
                                               "Há alterações não salvas em Configurações. Fechar sem salvar?"):
            return None
        app = self.master
        self.destroy()
        if hasattr(app, "abrir_backup"):
            return app.abrir_backup()
        return None

    def cancelar(self):
        if self.alterado() and not E.confirmar(self, "Descartar alterações",
                                               "Há alterações não salvas em Configurações. Fechar sem salvar?"):
            return
        self.destroy()

    def salvar(self):
        erros, vals = [], {}
        nomes = {"impostos_padrao": "Impostos", "margem_padrao": "Margem desejada",
                 "margem_minima_padrao": "Margem mínima", "lance_margem_ideal": "Margem do lance ideal",
                 "lance_margem_competitivo": "Margem do lance competitivo",
                 "margem_minima_referencia": "Margem mínima de referência"}
        for k, nome in nomes.items():
            vals[k] = E.ler_decimal(self.v[k], nome, erros)
        if not erros:
            erros = validar_geral(vals)
        if erros:
            self.selecionar("geral")
            E.erro(self, "\n".join(erros))
            return
        try:
            self.aba_ia.salvar()
        except ValueError as exc:
            self.selecionar("ia")
            E.erro(self, f"Inteligência Artificial: {exc}")
            return
        try:
            self.emitente.salvar_tudo()          # grava o emitente antes do nome da empresa (que ele também define)
        except ValueError as exc:
            self.selecionar("emitente")
            E.erro(self, str(exc))
            return
        for k, d in vals.items():
            database.salvar_config(k, "" if d is None else str(d))
        empresa = self.v["empresa"].get().strip()
        if empresa != self._geral_inicial["empresa"].strip():
            database.salvar_config("empresa", empresa or "Ativa Soluções Tech")
        self._geral_inicial = {k: v.get() for k, v in self.v.items()}
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar()
