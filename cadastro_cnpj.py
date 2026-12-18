"""
cadastro_cnpj.py - Consulta pública de CNPJ (BrasilAPI, dados da Receita Federal) para completar o cadastro do
vendedor encontrado pela Cotação com IA, sem gastar buscas da IA. Sem interface.

GET https://brasilapi.com.br/api/cnpj/v1/{cnpj} → razao_social, nome_fantasia, cep, logradouro, numero, complemento,
bairro, municipio, uf, ddd_telefone_1, email, descricao_situacao_cadastral. 404 = CNPJ não encontrado; 503 = serviço
indisponível (não é erro do CNPJ).
"""

from typing import Optional

URL = "https://brasilapi.com.br/api/cnpj/v1/{}"
AGENTE = "AtivaLICITEI (cotacao)"


class CNPJNaoEncontrado(Exception):
    pass


def _digitos(v) -> str:
    return "".join(c for c in str(v or "") if c.isdigit())


def url_consulta(cnpj) -> str:
    return URL.format(_digitos(cnpj))


def consultar(cnpj, sessao=None, timeout=15) -> Optional[dict]:
    """Dados da Receita; None se o serviço estiver indisponível; CNPJNaoEncontrado se não existir."""
    d = _digitos(cnpj)
    if len(d) != 14:
        raise CNPJNaoEncontrado(f"CNPJ inválido ({cnpj})")
    try:
        if sessao is None:
            import requests
            sessao = requests
        r = sessao.get(URL.format(d), timeout=timeout, headers={"User-Agent": AGENTE, "Accept": "application/json"})
    except Exception:  # noqa: BLE001 - rede/SSL: tratado como indisponível
        return None
    if r.status_code == 404:
        raise CNPJNaoEncontrado(f"CNPJ {cnpj} não encontrado na Receita")
    if r.status_code != 200:
        return None
    try:
        dados = r.json()
    except ValueError:
        return None
    return dados if isinstance(dados, dict) else None


def _telefone(t) -> str:
    d = _digitos(t)
    if len(d) < 10:
        return ""
    return f"({d[:2]}) {d[2:-4]}-{d[-4:]}"


def _cep(c) -> str:
    d = _digitos(c)
    return f"{d[:5]}-{d[5:]}" if len(d) == 8 else ""


def completar(fornecedor: dict, dados: dict) -> dict:
    """Endereço e razão social oficiais prevalecem; contato da loja (telefone/e-mail) é mantido se informado."""
    f = dict(fornecedor)
    oficiais = {"razao_social": dados.get("razao_social"), "cep": _cep(dados.get("cep")),
                "logradouro": " ".join(filter(None, [dados.get("descricao_tipo_de_logradouro"),
                                                    dados.get("logradouro")])) or dados.get("logradouro"),
                "numero": dados.get("numero"), "complemento": dados.get("complemento"),
                "bairro": dados.get("bairro"), "municipio": dados.get("municipio"), "uf": dados.get("uf")}
    for k, v in oficiais.items():
        v = " ".join(str(v or "").split())
        if v:
            f[k] = v
    if not str(f.get("telefone") or "").strip():
        f["telefone"] = _telefone(dados.get("ddd_telefone_1")) or _telefone(dados.get("ddd_telefone_2"))
    if not str(f.get("email") or "").strip() and dados.get("email"):
        f["email"] = str(dados["email"]).strip().lower()
    if not str(f.get("nome") or "").strip():
        f["nome"] = dados.get("nome_fantasia") or dados.get("razao_social") or ""
    return f


def situacao(dados: dict) -> str:
    return str(dados.get("descricao_situacao_cadastral") or "").strip().upper()
