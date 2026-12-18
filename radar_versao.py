"""Consulta pública de versões estáveis do AtivaLICITEI."""
import re
import tkinter as tk
import webbrowser
from queue import Empty, SimpleQueue
from threading import Thread
from tkinter import messagebox

from creditos import VERSOES

API = "https://api.github.com/repos/leomarsa/ativalicitei/releases/latest"
INTERVALO_MS = 6 * 60 * 60 * 1000


def numero_versao(tag):
    if not isinstance(tag, str):
        return None
    match = re.fullmatch(r"v?([0-9]{1,6})\.([0-9]{1,6})(?:\.([0-9]{1,6}))?", tag.strip(), re.IGNORECASE)
    if match:
        return tuple(int(parte or 0) for parte in match.groups())
    return None


def consultar_release(instalada):
    import httpx  # importado só na consulta (em segundo plano): não pesa na abertura do programa

    resposta = httpx.get(
        API, headers={"Accept": "application/vnd.github+json"}, timeout=8.0,
    )
    if resposta.status_code == 404:
        return None
    resposta.raise_for_status()
    release = resposta.json()
    if not isinstance(release, dict):
        raise ValueError("Resposta inválida do GitHub")
    if release.get("draft") or release.get("prerelease"):
        return None
    remota = numero_versao(release.get("tag_name"))
    local = numero_versao(instalada)
    if remota is None or local is None:
        raise ValueError("Formato de versão inválido")
    if remota > local:
        return ".".join(map(str, remota))
    return None


class RadarVersao:
    def __init__(self, app, instalada):
        self.app = app
        self.instalada = instalada
        self.disponivel = None
        self.texto = tk.StringVar(master=app, value="Verificar versão")
        self._resultado = SimpleQueue()
        self._consultando = False
        self._manual = False
        self._agendamento = app.after(2500, self.verificar)

    def abrir_ou_verificar(self):
        if self.disponivel:
            webbrowser.open(VERSOES)
        else:
            self.verificar(manual=True)

    def verificar(self, manual=False):
        self._manual = self._manual or manual
        if self._consultando:
            return
        self.app.after_cancel(self._agendamento)
        self._consultando = True
        self.texto.set("Verificando versão…")
        Thread(target=self._buscar, daemon=True).start()
        self.app.after(150, self._receber)

    def _buscar(self):
        import httpx

        try:
            self._resultado.put((True, consultar_release(self.instalada)))
        except (httpx.HTTPError, ValueError):
            self._resultado.put((False, None))

    def _receber(self):
        try:
            sucesso, versao = self._resultado.get_nowait()
        except Empty:
            self.app.after(150, self._receber)
            return
        if sucesso:
            self.disponivel = versao
        if self.disponivel:
            self.texto.set(f"Nova versão {self.disponivel} · Ver no GitHub")
        else:
            self.texto.set("Verificar versão")
        manual = self._manual
        self._manual = self._consultando = False
        self._agendamento = self.app.after(INTERVALO_MS, self.verificar)
        if manual and not sucesso:
            messagebox.showwarning("Radar de versões", "Não foi possível consultar o GitHub. Tente novamente mais tarde.", parent=self.app)
        elif manual and not versao:
            messagebox.showinfo("Radar de versões", "Nenhuma versão estável mais recente foi encontrada.", parent=self.app)
