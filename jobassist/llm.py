"""Switchable LLM behind one call: chat_json(cfg, system, user) -> (dict, meta).

  gemini  (default) GOOGLE_GEMINI_API_KEY or GOOGLE_GENERATIVE_AI_API_KEY, model GEMINI_MODEL (gemini-2.5-flash)
  claude  ANTHROPIC_API_KEY, CLAUDE_MODEL
  bedrock AWS credentials (AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY or AWS_PROFILE) + Bedrock model access, BEDROCK_MODEL
  off     no LLM; deterministic scoring only

If the chosen provider is unavailable (missing key, no credit, auth error) and LLM_FALLBACK is set,
the call is retried on the fallback and meta['fallback_reason'] says why (same pattern as RAG prototype/AIS).
"""
import json, os, re, time

_UNAVAILABLE = re.compile(r"credit balance|billing|insufficient_quota|invalid x-api-key|authentication|AccessDenied|"
                          r"not authorized|UnrecognizedClient|model access|API key|NoCredentials|Unable to locate credentials|missing key", re.I)


class Unavailable(Exception):
    pass


def _key(*names):
    for n in names:
        if os.environ.get(n):
            return os.environ[n]
    raise Unavailable(f"missing key: set {' or '.join(names)}")


def model_name(cfg, provider=None):
    p = provider or cfg.llm_provider
    return {"gemini": cfg.gemini_model, "claude": cfg.claude_model, "bedrock": cfg.bedrock_model}.get(p, p)


def _parse_json(text):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        return json.loads(m.group(0)) if m else {"_raw": text}


def _gemini(cfg, system, user, max_tokens):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=_key("GOOGLE_GEMINI_API_KEY", "GOOGLE_GENERATIVE_AI_API_KEY"))
    r = client.models.generate_content(
        model=cfg.gemini_model, contents=user,
        config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=max_tokens, temperature=0.2,
                                           response_mime_type="application/json",
                                           thinking_config=types.ThinkingConfig(thinking_budget=0)))
    u = r.usage_metadata
    return r.text or "", {"in": getattr(u, "prompt_token_count", None), "out": getattr(u, "candidates_token_count", None)}


def _claude(cfg, system, user, max_tokens):
    import anthropic
    c = anthropic.Anthropic(api_key=_key("ANTHROPIC_API_KEY"))
    try:
        r = c.messages.create(model=cfg.claude_model, system=system + "\nReply with JSON only.", max_tokens=max_tokens,
                              messages=[{"role": "user", "content": user}])
    except anthropic.APIStatusError as e:
        raise Unavailable(f"Anthropic: {getattr(e, 'message', e)}") from e
    return "".join(b.text for b in r.content if b.type == "text"), {"in": r.usage.input_tokens, "out": r.usage.output_tokens}


def _bedrock(cfg, system, user, max_tokens):
    import boto3, botocore
    try:
        br = boto3.client("bedrock-runtime", region_name=cfg.aws_region)
        r = br.converse(modelId=cfg.bedrock_model, system=[{"text": system + "\nReply with JSON only."}],
                        messages=[{"role": "user", "content": [{"text": user}]}],
                        inferenceConfig={"maxTokens": max_tokens, "temperature": 0.2})
    except (botocore.exceptions.NoCredentialsError, botocore.exceptions.ClientError) as e:
        raise Unavailable(f"Bedrock: {e}") from e
    text = "".join(c.get("text", "") for c in r["output"]["message"]["content"])
    return text, {"in": r["usage"]["inputTokens"], "out": r["usage"]["outputTokens"]}


_FN = {"gemini": _gemini, "claude": _claude, "bedrock": _bedrock}


def _log_attempt(cfg, purpose, provider, model, usage, ms, ok, error=None):
    from . import tracing
    from .usage import record_call
    inn = (usage or {}).get("in")
    out = (usage or {}).get("out")
    tracing.attach_usage(provider, model, purpose, usage, ms, ok=ok, error=error)
    record_call(cfg, provider=provider, model=model, purpose=purpose,
                input_tokens=inn, output_tokens=out, latency_ms=ms, ok=ok, error=error)


def chat_json(cfg, system, user, max_tokens=900, purpose="chat_json"):
    """Call the configured provider (with fallback). Logs tokens/latency to Postgres
    and, when LANGSMITH_API_KEY is set, to LangSmith. purpose tags the call
    (e.g. rationale, interview_prep, outreach_draft, company_profile)."""
    from langsmith import traceable
    from . import tracing
    tracing.setup(cfg)

    @traceable(name=purpose or "chat_json", run_type="llm")
    def _run():
        if cfg.llm_provider == "off":
            raise Unavailable("LLM_PROVIDER=off")
        order = [cfg.llm_provider] + ([cfg.llm_fallback] if cfg.llm_fallback not in ("off", cfg.llm_provider) else [])
        reason = None
        last_err = None
        for p in order:
            t0 = time.time()
            model = model_name(cfg, p)
            try:
                text, usage = _FN[p](cfg, system, user, max_tokens)
                ms = int((time.time() - t0) * 1000)
                _log_attempt(cfg, purpose, p, model, usage, ms, True)
                return _parse_json(text), {"provider": p, "model": model, "usage": usage,
                                           "ms": ms, "fallback_reason": reason, "purpose": purpose}
            except Exception as e:
                ms = int((time.time() - t0) * 1000)
                last_err = e
                _log_attempt(cfg, purpose, p, model, {}, ms, False, error=str(e)[:300])
                if not (isinstance(e, Unavailable) or _UNAVAILABLE.search(str(e))) or p == order[-1]:
                    raise
                reason = f"{p} unavailable ({str(e)[:120]}); used {order[-1]}"
        raise last_err or Unavailable("no provider")

    return _run()


def status(cfg):
    """Which providers are configured (no network calls)."""
    have = lambda *n: any(os.environ.get(x) for x in n)
    return {"selected": cfg.llm_provider, "model": model_name(cfg), "fallback": cfg.llm_fallback,
            "gemini": have("GOOGLE_GEMINI_API_KEY", "GOOGLE_GENERATIVE_AI_API_KEY"),
            "claude": have("ANTHROPIC_API_KEY"),
            "bedrock": have("AWS_ACCESS_KEY_ID", "AWS_PROFILE")}
