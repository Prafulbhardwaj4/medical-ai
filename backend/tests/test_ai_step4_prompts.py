"""Step 4: prompts, provider switch, reply parsing. No live model is called."""
import asyncio
import json

import pytest

from app.config import settings
from app.services import ai_scribe, llm
from app.services.scribe_prompts import PROMPTS


def _examples(prompt):
    lines = prompt.splitlines()
    return [(lines[i - 1][7:], json.loads(line[8:])) for i, line in enumerate(lines) if line.startswith("OUTPUT: ")]


@pytest.mark.parametrize("mode", ["dictation", "consultation"])
def test_examples_never_teach_the_model_to_invent(mode):
    examples = _examples(PROMPTS[mode])
    assert len(examples) >= 2
    for said, out in examples:
        said = said.lower()
        for med in out.get("medicines", []):
            spoken = (med.get("brand_name") or med["name"]).split()[0].split("-")[0].lower()
            assert spoken in said, med
        for test in out.get("tests", []):
            assert all(w.lower() in said for w in test.split()), test


def test_prompts_stay_small_and_mode_specific():
    assert all(len(p) < 6000 for p in PROMPTS.values())  # about 1500 tokens
    assert "ONLY the doctor's statements" in PROMPTS["consultation"]
    assert "ONLY the doctor's statements" not in PROMPTS["dictation"]


def _fake(monkeypatch, seen, status=200, finish="stop", body='```json\n{"diagnosis":"x"}\n```'):
    class Reply:
        status_code, text = status, "SECRET"

        def json(self):
            return {"choices": [{"finish_reason": finish, "message": {"content": body}}]}

    class Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False

        async def post(self, url, headers, json):
            seen.update(url=url, payload=json)
            return Reply()

    monkeypatch.setattr(llm.httpx, "AsyncClient", Client)


@pytest.mark.parametrize("provider,host,model", [("groq", "api.groq.com", "openai/gpt-oss-120b"),
                                                 ("sarvam", "api.sarvam.ai", "sarvam-105b")])
def test_provider_is_a_setting(monkeypatch, provider, host, model):
    seen = {}
    _fake(monkeypatch, seen)
    monkeypatch.setattr(settings, "LLM_PROVIDER", provider)
    out = asyncio.run(ai_scribe.structure_transcript("text", mode="dictation"))
    assert host in seen["url"] and seen["payload"]["model"] == model
    assert seen["payload"]["messages"][0]["content"] == PROMPTS["dictation"]
    assert out["diagnosis"] == "x" and out["medicines"] == [] and out["vitals"]["bp"] == ""


@pytest.mark.parametrize("kwargs", [{"status": 500}, {"finish": "length"}, {"body": "SECRET not json"}])
def test_bad_replies_fail_without_leaking(monkeypatch, kwargs):
    _fake(monkeypatch, {}, **kwargs)
    with pytest.raises(llm.LLMError) as e:
        asyncio.run(ai_scribe.structure_transcript("text"))
    assert "SECRET" not in str(e.value)