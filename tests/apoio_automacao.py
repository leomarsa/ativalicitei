"""Apoio dos testes do WhatsApp Connect, Radar Automático, Worker e agente: banco temporário, segredos em pasta
temporária e uma sessão HTTP falsa (nenhuma mensagem real é enviada; nenhuma requisição sai da máquina)."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import database  # noqa: E402

URL = "https://evo.exemplo.com.br"
CHAVE = "chave-global-de-teste-123"


class Resposta:
    def __init__(self, status=200, dados=None, cabecalhos=None, texto=None):
        self.status_code = status
        self._dados = dados
        self.headers = cabecalhos or {}
        if texto is not None:
            self.content = texto.encode("utf-8")
        else:
            self.content = b"" if dados is None else json.dumps(dados).encode("utf-8")

    def json(self):
        if self._dados is None:
            raise ValueError("sem json")
        return self._dados


class SessaoFalsa:
    """Responde por (método, trecho do caminho). Registra todas as chamadas; erro se algo não previsto for chamado."""

    def __init__(self, rotas=None):
        self.rotas = list(rotas or [])
        self.chamadas = []

    def adicionar(self, metodo, trecho, resposta):
        self.rotas.append((metodo, trecho, resposta))

    def request(self, metodo, url, json=None, params=None, headers=None, timeout=None):
        self.chamadas.append({"metodo": metodo, "url": url, "json": json, "params": params, "headers": headers})
        for i, (m, trecho, resp) in enumerate(self.rotas):
            if m == metodo and trecho in url:
                if isinstance(resp, list):            # sequência de respostas
                    r = resp.pop(0) if len(resp) > 1 else resp[0]
                else:
                    r = resp
                if isinstance(r, Exception):
                    raise r
                return r
        raise AssertionError(f"chamada inesperada: {metodo} {url}")

    def de(self, trecho):
        return [c for c in self.chamadas if trecho in c["url"]]


class BaseBanco(unittest.TestCase):
    """Banco SQLite temporário + segredos isolados (APPDATA temporário)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        import segredos
        cofre = {}
        # O Gerenciador de Credenciais do Windows não é isolado por APPDATA.
        for nome, fn in (
            ("_cred_ler", lambda n: cofre.get(n)),
            ("_cred_gravar", lambda n, v: cofre.__setitem__(n, v) or True),
            ("_cred_apagar", lambda n: cofre.pop(n, None)),
        ):
            patch = mock.patch.object(segredos, nome, fn)
            patch.start()
            self.addCleanup(patch.stop)
        env = mock.patch.dict(os.environ, {})
        env.start()
        self.addCleanup(env.stop)
        for chave in segredos.VARIAVEIS.values():
            os.environ.pop(chave, None)
        database.fechar()
        self._bk = database.BACKUP_DIR
        database.BACKUP_DIR = self.dir
        self._env = {k: os.environ.get(k) for k in ("APPDATA", "EVOLUTION_API_KEY")}
        os.environ["APPDATA"] = self.dir
        os.environ.pop("EVOLUTION_API_KEY", None)
        database.inicializar(os.path.join(self.dir, "t.db"))
        import conectividade                       # v3.4: nenhum monitor real de rede nos testes
        conectividade.AUTOINICIAR = False
        conectividade.redefinir(None)

    def tearDown(self):
        database.fechar()
        database.BACKUP_DIR = self._bk
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.dir, ignore_errors=True)

    def configurar_whatsapp(self, ativo=True, numeros=("5565999990001",)):
        import whatsapp_dados as D
        D.salvar_configuracao(URL, "AtivaLICITEI", CHAVE)
        D.salvar("ativo", "1" if ativo else "0")
        D.salvar("intervalo_envio_s", "0")
        for n in numeros:
            D.salvar_autorizado(n, "Teste")
        return D
