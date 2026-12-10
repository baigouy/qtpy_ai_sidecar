"""Shouted boosters are toned down for frontier cloud models only (user, 2026-12-09)."""
from types import SimpleNamespace

from qtpy_ai_sidecar.emphasis import soften, soften_request, is_frontier


def cfg(provider, model='m'):
    return SimpleNamespace(provider=provider, model=model)


def test_boosters_lowercased_and_sentence_start_capitalised():
    assert soften('IMPORTANT: you MUST check. NEVER guess.') == 'Important: you must check. Never guess.'
    assert soften('Ask first. DO NOT repeat it.') == 'Ask first. Do not repeat it.'
    assert soften('it MUST NOT run') == 'it must not run'


def test_acronyms_tags_syntax_and_code_kept():
    text = ('[ACTION_MODE] Use MCP and JSON on the ROI. Query: muscle AND (aging OR sarcopenia) NOT plastic; '
            'SQL: WHERE x IS NOT NULL AND y = ALL; ON CONFLICT DO NOTHING; run `NEVER_MIND --ONLY`.')
    assert soften(text) == text


def test_all_capitals_heading_kept_whole():
    # litsearch's rule heading became "SEARCH only WHERE THE USER SAYS" (2026-12-10)
    text = "RULE 2 -- SEARCH ONLY WHERE THE USER SAYS: 'my PDFs' -> search_library."
    assert soften(text) == text
    assert soften('NEVER EVER guess.') == 'NEVER EVER guess.'
    assert soften('Use it ALWAYS. MUST NOT fail.') == 'Use it always. Must not fail.'


def test_frontier_detection():
    assert is_frontier(cfg('anthropic')) and is_frontier(cfg('openai'))
    assert not is_frontier(cfg('mistral'))                      # live A/B 2026-12-10
    assert not is_frontier(cfg('openrouter', 'mistralai/mistral-large-4'))
    assert is_frontier(cfg('openrouter', 'anthropic/claude-opus-5-5'))
    assert not is_frontier(cfg('openrouter', 'qwen/qwen3.8-27b'))
    assert not is_frontier(cfg('openrouter', 'openai/gpt-oss-120b'))
    assert not is_frontier(cfg('local')) and not is_frontier(cfg('groq'))


def test_only_system_messages_and_tool_descriptions_change():
    messages = [{'role': 'system', 'content': 'NEVER guess.'},
                {'role': 'user', 'content': 'I MUST have it NOW'},
                {'role': 'tool', 'tool_call_id': '1', 'content': 'CRITICAL value'}]
    tools = [{'type': 'function', 'function': {'name': 'f', 'description': 'ALWAYS call first.'}}]
    out, out_tools = soften_request(cfg('anthropic'), messages, tools)
    assert out[0]['content'] == 'Never guess.'
    assert out[1:] == messages[1:]
    assert out_tools[0]['function']['description'] == 'Always call first.'
    assert messages[0]['content'] == 'NEVER guess.'                          # inputs untouched
    assert tools[0]['function']['description'] == 'ALWAYS call first.'


def test_local_models_get_the_prompt_unchanged():
    messages = [{'role': 'system', 'content': 'NEVER guess.'}]
    tools = [{'type': 'function', 'function': {'name': 'f', 'description': 'ALWAYS call first.'}}]
    out, out_tools = soften_request(cfg('local'), messages, tools)
    assert out is messages and out_tools is tools


def test_switch_turns_softening_off(monkeypatch):
    messages = [{'role': 'system', 'content': 'NEVER guess.'}]
    monkeypatch.setenv('QTPY_AI_SIDECAR_SOFTEN', '0')
    out, _ = soften_request(cfg('anthropic'), messages, None)
    assert out is messages
    monkeypatch.setenv('QTPY_AI_SIDECAR_SOFTEN', '1')
    assert soften_request(cfg('anthropic'), messages, None)[0][0]['content'] == 'Never guess.'
