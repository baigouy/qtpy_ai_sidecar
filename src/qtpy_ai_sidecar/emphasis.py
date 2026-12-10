"""Shouted emphasis (MUST, NEVER, IMPORTANT...) toned down for frontier cloud models.

Capable models over-apply capitalised boosters: they read every one as an absolute rule
and spend effort on it (Anthropic, "Unhobbling agent harnesses", 2026-12-08). Local
models (Qwen, Gemma on llama.cpp) still lean on them, so their prompts are left alone
(user, 2026-12-09: "for advanced model it removes capitals ... for frontier cloud models").

Only the application's own words change: system messages and tool descriptions. The
user's messages and tool results are never touched. Only the words listed below are
lowercased, so acronyms (MCP, JSON, GUI, ROI...) and tags ([ACTION_MODE]) stay as they are.
Words that are also query or SQL syntax (AND, OR, NOT, ALL, ANY, IS, NO, BEFORE, NOTHING)
are not in the list: litsearch's search guidance and SQL tools need them in capitals. NOT
is softened only right after a booster verb ("DO NOT", "MUST NOT"). Text in `backticks`
is left as it is.
"""
import os
import re

BOOSTERS = frozenset('''
IMPORTANT CRITICAL CRUCIAL ESSENTIAL MUST NEVER ALWAYS ONLY EXACTLY STRICTLY REQUIRED
MANDATORY ABSOLUTELY SHOULD CANNOT DON'T DOESN'T REMEMBER CAREFUL VERY
'''.split())
# not "IS NOT" / "ARE NOT": SQL's IS NOT NULL
_WORD = re.compile(r"(?<![\w\[])(?:(DO|DOES|MUST|SHOULD) NOT|[A-Z]{2,}(?:'[A-Z]+)?)(?![\w\]])")
_CODE = re.compile(r'(`[^`\n]*`)')
_SENTENCE_START = re.compile(r'(?:^|[.!?:]\s+|\n\s*)$')
_LAST_WORD = re.compile(r"(?<![\w\[])([A-Z]{2,}(?:'[A-Z]+)?) +$")
_FIRST_WORD = re.compile(r" +([A-Z]{2,}(?:'[A-Z]+)?)(?![\w\]])")

# providers whose models are all frontier models, and OpenRouter's frontier families;
# Groq, custom providers and local servers run open models: left as they are
# not Mistral: in a live A/B (2026-12-10, runs/20261210_soften_ab) Mistral Large 4 deliberated
# longer on softened rules that conflict with the request and once ran out of output tokens;
# it behaves like an older model here (user)
FRONTIER_PROVIDERS = ('anthropic', 'openai')
FRONTIER_ROUTES = ('anthropic/', 'openai/gpt-5', 'openai/o', 'google/gemini')


def is_frontier(config):
    """True when the connection is a frontier cloud model."""
    if config.provider in FRONTIER_PROVIDERS:
        return True
    return config.provider == 'openrouter' and (config.model or '').lower().startswith(FRONTIER_ROUTES)


def soften(text):
    """*text* with shouted booster words in normal case ("NEVER" -> "never",
    "IMPORTANT:" at a sentence start -> "Important:")."""
    if not isinstance(text, str) or not text:
        return text
    return ''.join(part if i % 2 else _soften_prose(part) for i, part in enumerate(_CODE.split(text)))


def _soften_prose(text):
    def tone(match):
        word = match.group(0)
        if not match.group(1) and word not in BOOSTERS:
            return word
        # a word in an all-capitals heading ("SEARCH ONLY WHERE THE USER SAYS") stays:
        # softening it alone gave "SEARCH only WHERE..." (litsearch, 2026-12-10)
        before = _LAST_WORD.search(text, 0, match.start())
        after = _FIRST_WORD.match(text, match.end())
        if any(m and m.group(1) not in BOOSTERS and m.group(1) != 'NOT' for m in (before, after)):
            return word
        lower = word.lower()
        if _SENTENCE_START.search(text[:match.start()]):
            return lower[0].upper() + lower[1:]
        return lower
    return _WORD.sub(tone, text)


def soften_request(config, messages, tools):
    """(messages, tools) as sent: for a frontier cloud model, system messages and tool
    descriptions with their shouted words softened; unchanged otherwise. The inputs
    are never modified. QTPY_AI_SIDECAR_SOFTEN=0 turns it off (A/B runs)."""
    if os.environ.get('QTPY_AI_SIDECAR_SOFTEN', '1') == '0' or not is_frontier(config):
        return messages, tools
    out = [dict(m, content=soften(m['content'])) if m.get('role') == 'system' and isinstance(m.get('content'), str)
           else m for m in messages]
    if tools:
        tools = [_soften_tool(t) for t in tools]
    return out, tools


def _soften_tool(tool):
    function = tool.get('function') if isinstance(tool, dict) else None
    if isinstance(function, dict) and isinstance(function.get('description'), str):
        return dict(tool, function=dict(function, description=soften(function['description'])))
    return tool
