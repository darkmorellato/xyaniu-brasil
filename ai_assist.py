#!/usr/bin/env python3
"""
Assistente de IA (opcional) para o Goofish BR — OpenAI-compatible (opencode-go / Experiential Labs).

A chave fica somente no servidor local em ~/.config/goofish-br/ai.json (chmod 600)
ou em variáveis de ambiente. O frontend nunca recebe a chave completa.

Recursos:
  - reescrever_busca(q): sugere consultas melhores em PT/EN/中文 e termos a excluir
  - rerank(q, itens): reordena os anúncios reais por relevância para o que o usuário quer
  - analisar(item): resumo, riscos, pontos positivos e perguntas para o vendedor
  - testar(): testa a conexão com a API configurada
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

import requests

OPENCODE_GO_BASE_URL = "https://opencode.ai/inference/go/openai/v1"
OPENCODE_GO_MODEL = "deepseek-v4.1-flash"
OPENCODE_CONSOLE_BASE_URL = "https://opencode.ai/inference/openai/v1"
EXPLABS_BASE_URL = "https://api.experientiallabs.ai/v1"
EXPLABS_MODEL = "deepseek-v4.1-flash-1214"

DEFAULT_BASE_URL = os.environ.get("GOOFISH_AI_BASE_URL", OPENCODE_GO_BASE_URL)
DEFAULT_MODEL = os.environ.get("GOOFISH_AI_MODEL", OPENCODE_GO_MODEL)
AI_CONFIG_FILE = Path(
    os.environ.get("GOOFISH_AI_CONFIG")
    or (Path.home() / ".config" / "goofish-br" / "ai.json")
)
AI_USAGE_FILE = Path(
    os.environ.get("GOOFISH_AI_USAGE")
    or (Path.home() / ".config" / "goofish-br" / "ai_usage.json")
)
DAILY_LIMIT = int(os.environ.get("GOOFISH_AI_DAILY_LIMIT") or 300)
ENV_KEYS = ("GOOFISH_AI_API_KEY", "OPENCODE_GO_API_KEY", "OPENCODE_API_KEY", "EXPLABS_API_KEY")
# OpenCode Go exige um id de sessão estável por conversa/cliente.
SESSION_ID = os.environ.get("GOOFISH_AI_SESSION", "") or f"ses_goofishbr_{uuid.uuid4().hex[:16]}"

_LOCK = threading.RLock()
_CACHE: dict[str, tuple[float, object]] = {}
_CACHE_TTL = 1800.0
_CACHE_MAX = 240


class AIError(Exception):
    """Erro de configuração ou comunicação com a API de IA."""


def _config_file() -> Path:
    return Path(AI_CONFIG_FILE)


def _read_file() -> dict:
    p = _config_file()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _env_key() -> str:
    for name in ENV_KEYS:
        v = os.environ.get(name, "").strip()
        if v:
            return v
    return ""


def _normalize_base_url(url: str) -> str:
    u = str(url or "").strip().rstrip("/")
    if not u:
        return DEFAULT_BASE_URL
    if not re.match(r"^https?://", u, re.I):
        raise ValueError("A URL base deve começar com http:// ou https://")
    return u


def _normalize_model(model: str) -> str:
    m = str(model or "").strip()
    return m or DEFAULT_MODEL


def _mascarar(chave: str) -> str:
    k = str(chave or "")
    if not k:
        return ""
    if len(k) <= 8:
        return "•" * len(k)
    return "•" * 8 + k[-4:]


def _defaults_para_ambiente() -> tuple[str, str]:
    """Sem config salva: escolhe o provedor conforme a variável de ambiente presente."""
    base_env = os.environ.get("GOOFISH_AI_BASE_URL", "").strip()
    model_env = os.environ.get("GOOFISH_AI_MODEL", "").strip()
    if base_env or model_env:
        return base_env or DEFAULT_BASE_URL, model_env or DEFAULT_MODEL
    if os.environ.get("OPENCODE_GO_API_KEY") or os.environ.get("OPENCODE_API_KEY"):
        return OPENCODE_GO_BASE_URL, OPENCODE_GO_MODEL
    if os.environ.get("EXPLABS_API_KEY") and not os.environ.get("GOOFISH_AI_API_KEY"):
        return EXPLABS_BASE_URL, EXPLABS_MODEL
    return DEFAULT_BASE_URL, DEFAULT_MODEL


def load_config() -> dict:
    """Config efetiva (arquivo + variáveis de ambiente)."""
    with _LOCK:
        data = _read_file()
    key = str(data.get("api_key") or "").strip() or _env_key()
    base_padrao, model_padrao = _defaults_para_ambiente()
    return {
        "api_key": key,
        "base_url": _normalize_base_url(data.get("base_url") or base_padrao),
        "model": _normalize_model(data.get("model") or model_padrao),
    }


def _uso_hoje() -> int:
    """Contador local de chamadas de IA por dia (controle de custo)."""
    p = Path(AI_USAGE_FILE)
    hoje = time.strftime("%Y-%m-%d")
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        if data.get("dia") == hoje:
            return int(data.get("chamadas") or 0)
    except Exception:  # noqa: BLE001
        pass
    return 0


def _registrar_uso() -> int:
    p = Path(AI_USAGE_FILE)
    hoje = time.strftime("%Y-%m-%d")
    with _LOCK:
        n = _uso_hoje() + 1
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(p.suffix + ".tmp")
            tmp.write_text(json.dumps({"dia": hoje, "chamadas": n}), encoding="utf-8")
            os.replace(tmp, p)
        except Exception:  # noqa: BLE001
            pass
    return n


def public_config() -> dict:
    cfg = load_config()
    key = cfg["api_key"]
    return {
        "base_url": cfg["base_url"],
        "model": cfg["model"],
        "has_key": bool(key),
        "key_hint": _mascarar(key),
        "config_path": str(_config_file()),
        "default_base_url": DEFAULT_BASE_URL,
        "default_model": DEFAULT_MODEL,
        "uso_hoje": _uso_hoje(),
        "limite_diario": DAILY_LIMIT,
    }


def save_config(payload: dict) -> dict:
    """Salva a configuração local. api_key vazio/mascarado mantém a chave atual."""
    payload = payload if isinstance(payload, dict) else {}
    with _LOCK:
        atual = _read_file()
        base_url = payload.get("base_url")
        if base_url not in (None, ""):
            atual["base_url"] = _normalize_base_url(base_url)
        elif "base_url" in payload:
            atual["base_url"] = DEFAULT_BASE_URL
        model = payload.get("model")
        if model not in (None, ""):
            atual["model"] = _normalize_model(model)
        elif "model" in payload:
            atual["model"] = DEFAULT_MODEL
        if payload.get("clear_key"):
            atual["api_key"] = ""
        else:
            api_key = str(payload.get("api_key") or "").strip()
            if api_key and not re.fullmatch(r"[•*]+[0-9A-Za-z_-]{0,6}", api_key):
                atual["api_key"] = api_key
        if not atual.get("base_url"):
            atual["base_url"] = DEFAULT_BASE_URL
        if not atual.get("model"):
            atual["model"] = DEFAULT_MODEL
        p = _config_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(atual, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
    _CACHE.clear()
    return public_config()


def _cache_get(key: str):
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < _CACHE_TTL:
            return hit[1]
        if hit:
            _CACHE.pop(key, None)
    return None


def _cache_put(key: str, value) -> None:
    with _LOCK:
        _CACHE[key] = (time.time(), value)
        if len(_CACHE) > _CACHE_MAX:
            for k in list(_CACHE.keys())[: max(1, len(_CACHE) - _CACHE_MAX)]:
                _CACHE.pop(k, None)


def _extrair_json(texto: str):
    t = str(texto or "").strip()
    t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:  # noqa: BLE001
        pass
    for a, b in (("{", "}"), ("[", "]")):
        i, j = t.find(a), t.rfind(b)
        if i >= 0 and j > i:
            try:
                return json.loads(t[i : j + 1])
            except Exception:  # noqa: BLE001
                continue
    raise AIError("A resposta da IA não veio em JSON válido.")


def _chat(messages: list[dict], *, temperature: float = 0.1, max_tokens: int = 1200, timeout: float = 30.0, parse_json: bool = True, override: dict | None = None):
    cfg = load_config()
    if override:
        if override.get("base_url"):
            cfg["base_url"] = _normalize_base_url(override["base_url"])
        if override.get("model"):
            cfg["model"] = str(override["model"]).strip()
        k = str(override.get("api_key") or "").strip()
        if k and not re.fullmatch(r"[•*]+[0-9A-Za-z_-]{0,6}", k):
            cfg["api_key"] = k
    key = cfg["api_key"]
    if not key:
        raise AIError("Chave de API não configurada. Abra ⚙ Configurações e cole sua chave do opencode-go.")
    if DAILY_LIMIT > 0 and _uso_hoje() >= DAILY_LIMIT:
        raise AIError(f"Limite diário de {DAILY_LIMIT} chamadas de IA atingido. Ajuste GOOFISH_AI_DAILY_LIMIT se precisar.")
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    base_payload = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    try:
        from urllib.parse import urlparse

        host = (urlparse(url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        host = ""
    if host == "opencode.ai" or host.endswith(".opencode.ai"):
        # OpenCode Go recusa requisições sem x-opencode-session (erro MissingSessionID)
        headers["x-opencode-session"] = SESSION_ID
    started = time.time()
    last_err = None
    for tentativa in range(2):
        payload = dict(base_payload)
        if parse_json and tentativa == 0:
            payload["response_format"] = {"type": "json_object"}
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
        except requests.Timeout as e:
            raise AIError(f"Tempo esgotado ao chamar a API de IA ({cfg['model']}).") from e
        except requests.RequestException as e:
            raise AIError(f"Falha de conexão com a API de IA: {e}") from e
        if r.status_code in (400, 422) and "response_format" in payload:
            # alguns provedores não aceitam response_format; tenta de novo sem
            last_err = r.text[:200]
            continue
        if r.status_code >= 400:
            detalhe = ""
            try:
                j = r.json()
                detalhe = (j.get("error") or {}).get("message") if isinstance(j.get("error"), dict) else (j.get("error") or j.get("message") or "")
            except Exception:  # noqa: BLE001
                detalhe = r.text[:200]
            raise AIError(f"API de IA respondeu HTTP {r.status_code}: {str(detalhe)[:240]}")
        try:
            j = r.json()
        except ValueError as e:
            raise AIError("A API de IA respondeu algo que não é JSON.") from e
        try:
            msg = ((j.get("choices") or [{}])[0].get("message") or {})
            content = msg.get("content")
            if isinstance(content, list):
                content = "".join(str(x.get("text") or "") if isinstance(x, dict) else str(x) for x in content)
            content = str(content or "")
        except Exception as e:  # noqa: BLE001
            raise AIError("Resposta inesperada da API de IA.") from e
        _registrar_uso()
        if parse_json:
            parsed = _extrair_json(content)
            return parsed, time.time() - started
        return content.strip(), time.time() - started
    raise AIError(f"A API de IA rejeitou a requisição: {last_err or 'erro 400'}")


def testar(override: dict | None = None) -> dict:
    texto, ms = _chat(
        [
            {"role": "system", "content": "Responda apenas com a palavra OK."},
            {"role": "user", "content": "ping"},
        ],
        max_tokens=32,
        timeout=20.0,
        parse_json=False,
        override=override if isinstance(override, dict) else None,
    )
    cfg = load_config()
    return {"model": cfg["model"], "resposta": (texto or "")[:80], "ms": int(ms * 1000)}


def _limpar_lista(v, limite=5, tam=120) -> list[str]:
    out = []
    if isinstance(v, str):
        v = [v]
    if isinstance(v, list):
        for x in v:
            s = " ".join(str(x or "").split())[:tam]
            if s and s not in out:
                out.append(s)
            if len(out) >= limite:
                break
    return out


def reescrever_busca(q: str) -> dict:
    q = " ".join(str(q or "").split())[:200]
    if not q:
        raise AIError("Informe o termo de busca.")
    cache_key = f"rewrite:{load_config()['model']}:{q.lower()}"
    hit = _cache_get(cache_key)
    if hit is not None:
        return hit
    sys_prompt = (
        "Você é um especialista em busca no marketplace chinês Xianyu/Goofish. "
        "O usuário digita um termo (português, inglês ou chinês) e você ajuda a achar o produto certo. "
        "Responda SOMENTE com JSON válido no formato: "
        '{"consultas": ["..."], "excluir": ["..."], "categoria": "...", "explicacao": "..."}. '
        "Regras: até 5 consultas curtas em chinês simplificado (ou marca/modelo em latim + tipo do produto em chinês), "
        "preservando a marca e o modelo exatos; inclua sinônimos e o tipo do produto (ex.: llano v12 -> "
        "'llano散热器v12', '绿巨能 V12 笔记本散热器'); não invente modelos diferentes; "
        "em 'excluir' liste palavras chinesas de acessórios/iscas que devem ser evitadas quando o usuário quer o produto principal "
        "(ex.: 配件, 支架, 贴膜, 图纸, 维修, 出租, 定金); 'explicacao' em português, curta."
    )
    parsed, _ms = _chat(
        [{"role": "system", "content": sys_prompt}, {"role": "user", "content": q}],
        max_tokens=600,
        timeout=25.0,
    )
    if not isinstance(parsed, dict):
        parsed = {}
    consultas = _limpar_lista(parsed.get("consultas"), limite=5, tam=80)
    excluir = _limpar_lista(parsed.get("excluir"), limite=12, tam=30)
    if not consultas:
        # tenta a chave alternativa que alguns modelos usam
        consultas = _limpar_lista(parsed.get("queries"), limite=5, tam=80)
    out = {
        "consultas": consultas,
        "excluir": excluir,
        "categoria": " ".join(str(parsed.get("categoria") or "").split())[:60],
        "explicacao": " ".join(str(parsed.get("explicacao") or "").split())[:400],
    }
    _cache_put(cache_key, out)
    return out


def _sanitize_item(it: dict, *, com_descricao: bool = False) -> dict:
    it = it if isinstance(it, dict) else {}
    vinfo = it.get("vendedor_info") if isinstance(it.get("vendedor_info"), dict) else {}
    cf = vinfo.get("confiabilidade") if isinstance(vinfo.get("confiabilidade"), dict) else {}
    alertas = []
    for a in it.get("alertas") or []:
        if isinstance(a, dict):
            txt = a.get("texto") or a.get("id") or ""
        else:
            txt = str(a or "")
        txt = " ".join(str(txt).split())[:80]
        if txt and txt not in alertas:
            alertas.append(txt)
    out = {
        "id": str(it.get("id") or "")[:32],
        "titulo": " ".join(str(it.get("titulo") or "").split())[:180],
        "preco_cny": it.get("preco_cny"),
        "loja": " ".join(str(it.get("loja") or "").split())[:60],
        "cidade": " ".join(str(it.get("cidade") or "").split())[:40],
        "condicao": " ".join(str(it.get("condicao") or "").split())[:30],
        "tags": _limpar_lista(it.get("tags"), limite=6, tam=24),
        "alertas": alertas[:5],
    }
    if vinfo:
        out["vendedor"] = {
            "score": cf.get("score"),
            "rotulo": cf.get("rotulo"),
            "vendidos": vinfo.get("vendidos"),
            "total_itens": vinfo.get("total_itens"),
            "avaliacao_pct": vinfo.get("avaliacao_pct"),
        }
    if it.get("compra") and isinstance(it.get("compra"), dict):
        out["score_compra"] = it["compra"].get("score")
    if com_descricao:
        out["descricao"] = " ".join(str(it.get("descricao") or "").split())[:1400]
    return out


def rerank(q: str, itens: list[dict]) -> dict:
    q = " ".join(str(q or "").split())[:200]
    if not q:
        raise AIError("Informe o termo de busca.")
    limpos = [_sanitize_item(x) for x in (itens or []) if isinstance(x, dict)]
    limpos = [x for x in limpos if x["id"]][:40]
    if not limpos:
        return []
    import hashlib

    sig = hashlib.sha1(json.dumps([limpos, q.lower()], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    cache_key = f"rerank:{load_config()['model']}:{sig}"
    hit = _cache_get(cache_key)
    if hit is not None:
        return hit
    sys_prompt = (
        "Você ajuda um comprador brasileiro a escolher os melhores anúncios reais do Goofish/Xianyu. "
        "Avalie cada anúncio da lista para o termo de busca do usuário. "
        "Responda SOMENTE JSON: "
        '{"avaliacoes": [{"id": "...", "relevancia": 0-100, "produto_principal": true/false, '
        '"risco": "baixo|medio|alto", "motivo": "frase curta em português", "riscos": ["..."]}], '
        '"resumo": "frase curta em português"}. '
        "Regras: relevancia mede o quanto o anúncio é exatamente o produto que o usuário quer "
        "(penalize acessórios, peças, suportes, adesivos, manuais, aluguel, iscas/定金, modelo errado; "
        "valorize condição boa, preço competitivo, vendedor confiável, produto completo). "
        "Use apenas os dados fornecidos; não invente especificações. Todos os ids recebidos devem aparecer uma vez. "
        "motivo e resumo em português do Brasil, curtos."
    )
    user_msg = json.dumps({"termo_busca": q, "anuncios": limpos}, ensure_ascii=False)
    parsed, _ms = _chat(
        [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
        max_tokens=2600,
        timeout=35.0,
    )
    aval = parsed.get("avaliacoes") if isinstance(parsed, dict) else parsed
    if not isinstance(aval, list):
        aval = []
    valid_ids = {x["id"] for x in limpos}
    out = []
    vistos = set()
    for a in aval:
        if not isinstance(a, dict):
            continue
        iid = str(a.get("id") or "")
        if iid not in valid_ids or iid in vistos:
            continue
        vistos.add(iid)
        try:
            rel = int(round(float(a.get("relevancia"))))
        except (TypeError, ValueError):
            rel = 50
        rel = max(0, min(100, rel))
        risco = str(a.get("risco") or "").lower()
        if risco not in ("baixo", "medio", "alto"):
            risco = "medio"
        out.append(
            {
                "id": iid,
                "relevancia": rel,
                "produto_principal": bool(a.get("produto_principal", True)),
                "risco": risco,
                "motivo": " ".join(str(a.get("motivo") or "").split())[:180],
                "riscos": _limpar_lista(a.get("riscos"), limite=4, tam=100),
            }
        )
    out.sort(key=lambda x: -x["relevancia"])
    resumo = " ".join(str((parsed or {}).get("resumo") if isinstance(parsed, dict) else "").split())[:300]
    result = {"avaliacoes": out, "resumo": resumo}
    _cache_put(cache_key, result)
    return result


def melhorar(q: str, itens: list[dict]) -> dict:
    """Reescreve a busca + reordena os anúncios atuais. Cada parte pode falhar isoladamente."""
    erros = []
    sugestoes = {"consultas": [], "excluir": [], "categoria": "", "explicacao": ""}
    try:
        sugestoes = reescrever_busca(q)
    except AIError as e:
        erros.append(f"consulta: {e}")
    rerank_res = {"avaliacoes": [], "resumo": ""}
    try:
        rerank_res = rerank(q, itens)
    except AIError as e:
        erros.append(f"ranking: {e}")
    if len(erros) == 2:
        raise AIError("; ".join(erros))
    return {
        "consultas": sugestoes.get("consultas") or [],
        "excluir": sugestoes.get("excluir") or [],
        "categoria": sugestoes.get("categoria") or "",
        "explicacao": sugestoes.get("explicacao") or "",
        "avaliacoes": rerank_res.get("avaliacoes") or [],
        "resumo": rerank_res.get("resumo") or "",
        "erros": erros,
    }


def analisar(item: dict) -> dict:
    limpo = _sanitize_item(item, com_descricao=True)
    if not limpo.get("id") and not limpo.get("titulo"):
        raise AIError("Anúncio inválido para análise.")
    import hashlib

    sig = hashlib.sha1(json.dumps(limpo, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    cache_key = f"analise:{load_config()['model']}:{sig}"
    hit = _cache_get(cache_key)
    if hit is not None:
        return hit
    sys_prompt = (
        "Você analisa anúncios do Goofish/Xianyu para um comprador brasileiro. "
        "Baseie-se SOMENTE nos dados do anúncio; se faltar informação, diga o que confirmar com o vendedor. "
        "Responda SOMENTE JSON: "
        '{"resumo": "...", "produto_principal": true/false, "pontos_positivos": ["..."], '
        '"riscos": ["..."], "perguntas_vendedor": ["..."], '
        '"recomendacao": "comprar|avaliar|evitar", "justificativa": "..."}. '
        "Tudo em português do Brasil, curto e objetivo. As perguntas ao vendedor podem vir em chinês simplificado. "
        "Não invente fatos, preços ou especificações."
    )
    parsed, _ms = _chat(
        [{"role": "system", "content": sys_prompt}, {"role": "user", "content": json.dumps(limpo, ensure_ascii=False)}],
        max_tokens=1200,
        timeout=30.0,
    )
    if not isinstance(parsed, dict):
        parsed = {}
    rec = str(parsed.get("recomendacao") or "avaliar").lower()
    if rec not in ("comprar", "avaliar", "evitar"):
        rec = "avaliar"
    out = {
        "resumo": " ".join(str(parsed.get("resumo") or "").split())[:600],
        "produto_principal": bool(parsed.get("produto_principal", True)),
        "pontos_positivos": _limpar_lista(parsed.get("pontos_positivos"), limite=6, tam=160),
        "riscos": _limpar_lista(parsed.get("riscos"), limite=6, tam=160),
        "perguntas_vendedor": _limpar_lista(parsed.get("perguntas_vendedor"), limite=6, tam=200),
        "recomendacao": rec,
        "justificativa": " ".join(str(parsed.get("justificativa") or "").split())[:400],
    }
    _cache_put(cache_key, out)
    return out


def comparar(itens: list[dict], q: str = "") -> dict:
    """Compara 2-4 anúncios e recomenda o melhor (JSON)."""
    limpos = [_sanitize_item(x, com_descricao=True) for x in (itens or []) if isinstance(x, dict)]
    limpos = [x for x in limpos if x["id"]][:4]
    if len(limpos) < 2:
        raise AIError("Selecione ao menos 2 anúncios para comparar.")
    import hashlib

    sig = hashlib.sha1(json.dumps([limpos, q.lower()], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    cache_key = f"comparar:{load_config()['model']}:{sig}"
    hit = _cache_get(cache_key)
    if hit is not None:
        return hit
    sys_prompt = (
        "Você compara anúncios reais do Goofish/Xianyu para um comprador brasileiro. "
        "Responda SOMENTE JSON: "
        '{"melhor_id": "...", "resumo": "...", "ranking": [{"id": "...", "posicao": 1, "motivo": "..."}], '
        '"pros_contras": [{"id": "...", "pros": ["..."], "contras": ["..."]}], "alerta": "..."}. '
        "Considere preço, condição, confiabilidade do vendedor, completude, riscos e adequação ao termo de busca. "
        "Use apenas os dados fornecidos; não invente fatos. Tudo em português do Brasil, curto. "
        "Todos os ids devem aparecer no ranking."
    )
    user_msg = json.dumps({"termo_busca": q, "anuncios": limpos}, ensure_ascii=False)
    parsed, _ms = _chat(
        [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
        max_tokens=1600,
        timeout=35.0,
    )
    if not isinstance(parsed, dict):
        parsed = {}
    valid = {x["id"] for x in limpos}
    ranking = []
    for r in parsed.get("ranking") or []:
        if not isinstance(r, dict):
            continue
        iid = str(r.get("id") or "")
        if iid not in valid or any(x["id"] == iid for x in ranking):
            continue
        try:
            pos = int(r.get("posicao") or (len(ranking) + 1))
        except (TypeError, ValueError):
            pos = len(ranking) + 1
        ranking.append({"id": iid, "posicao": max(1, pos), "motivo": " ".join(str(r.get("motivo") or "").split())[:240]})
    ranking.sort(key=lambda x: x["posicao"])
    pc = []
    for p in parsed.get("pros_contras") or []:
        if not isinstance(p, dict):
            continue
        iid = str(p.get("id") or "")
        if iid not in valid:
            continue
        pc.append({
            "id": iid,
            "pros": _limpar_lista(p.get("pros"), limite=5, tam=140),
            "contras": _limpar_lista(p.get("contras"), limite=5, tam=140),
        })
    melhor = str(parsed.get("melhor_id") or "")
    if melhor not in valid:
        melhor = ranking[0]["id"] if ranking else ""
    out = {
        "melhor_id": melhor,
        "resumo": " ".join(str(parsed.get("resumo") or "").split())[:600],
        "ranking": ranking,
        "pros_contras": pc,
        "alerta": " ".join(str(parsed.get("alerta") or "").split())[:300],
    }
    _cache_put(cache_key, out)
    return out


def analisar_vendedor(seller: dict, itens: list[dict] | None = None) -> dict:
    """Resumo do vendedor por IA a partir do perfil público + amostra do catálogo."""
    s = seller if isinstance(seller, dict) else {}
    perfil = {
        "seller_id": s.get("seller_id"),
        "nick": s.get("nick"),
        "bio": str(s.get("bio") or "")[:400],
        "nivel": s.get("level"),
        "positivo_pct": s.get("praise_pct"),
        "avaliacoes": s.get("reviews"),
        "seguidores": s.get("followers"),
        "total_anuncios": s.get("items_total"),
        "tags": _limpar_lista(s.get("tags"), limite=8, tam=40),
    }
    amostra = []
    for it in (itens or [])[:20]:
        if isinstance(it, dict):
            amostra.append({
                "titulo": " ".join(str(it.get("titulo") or "").split())[:100],
                "preco_cny": it.get("preco_cny"),
                "condicao": it.get("condicao"),
            })
    if not perfil.get("nick") and not amostra:
        raise AIError("Dados insuficientes do vendedor.")
    import hashlib

    sig = hashlib.sha1(json.dumps([perfil, amostra], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    cache_key = f"vendedor:{load_config()['model']}:{sig}"
    hit = _cache_get(cache_key)
    if hit is not None:
        return hit
    sys_prompt = (
        "Você analisa um vendedor do Goofish/Xianyu para um comprador brasileiro, com base SOMENTE nos dados fornecidos. "
        "Responda SOMENTE JSON: "
        '{"resumo": "...", "pontos_fortes": ["..."], "riscos": ["..."], "faixa_preco": "...", '
        '"recomendacao": "confiar|atencao|evitar", "justificativa": "..."}. '
        "Tudo em português do Brasil, curto e objetivo; não invente fatos. "
        "Se a reputação for baixa ou houver sinais de risco, diga claramente."
    )
    parsed, _ms = _chat(
        [{"role": "system", "content": sys_prompt}, {"role": "user", "content": json.dumps({"vendedor": perfil, "amostra_anuncios": amostra}, ensure_ascii=False)}],
        max_tokens=1100,
        timeout=30.0,
    )
    if not isinstance(parsed, dict):
        parsed = {}
    rec = str(parsed.get("recomendacao") or "atencao").lower()
    rec = {"confiar": "confiar", "confiável": "confiar", "confiavel": "confiar", "atencao": "atencao", "atenção": "atencao", "evitar": "evitar"}.get(rec, "atencao")
    out = {
        "resumo": " ".join(str(parsed.get("resumo") or "").split())[:600],
        "pontos_fortes": _limpar_lista(parsed.get("pontos_fortes"), limite=6, tam=150),
        "riscos": _limpar_lista(parsed.get("riscos"), limite=6, tam=150),
        "faixa_preco": " ".join(str(parsed.get("faixa_preco") or "").split())[:120],
        "recomendacao": rec,
        "justificativa": " ".join(str(parsed.get("justificativa") or "").split())[:400],
    }
    _cache_put(cache_key, out)
    return out


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Assistente de IA do Goofish BR")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("config")
    p_t = sub.add_parser("test")
    p_r = sub.add_parser("rewrite")
    p_r.add_argument("q")
    args = ap.parse_args()
    try:
        if args.cmd == "config":
            print(json.dumps(public_config(), ensure_ascii=False, indent=2))
        elif args.cmd == "test":
            print(json.dumps(testar(), ensure_ascii=False, indent=2))
        elif args.cmd == "rewrite":
            print(json.dumps(reescrever_busca(args.q), ensure_ascii=False, indent=2))
    except AIError as e:
        print(f"Erro IA: {e}")
        raise SystemExit(2)
