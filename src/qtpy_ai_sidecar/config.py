from dataclasses import dataclass, field
from pathlib import Path
import json

# true of every model and every host: hosts may word it for their own risks
DEFAULT_NOTICE = 'Models can make mistakes. Check what they do.'
# shown only when the model is not on this computer; {provider} and {host} are filled in
DEFAULT_REMOTE_NOTICE = ('Online provider ({provider}, {host}): your messages, the content the chat reads '
                         'and any images are sent outside this computer, to that provider.')
LOOPBACK_HOSTS = ('127.0.0.1', 'localhost', '::1')
VISION_MODES = ('auto', 'on', 'text', 'none')
CHAT_LAYOUTS = ('bubbles', 'compact')


@dataclass
class Config:
    application: str = 'Application'
    model: str = 'local-model'
    base_url: str = 'http://127.0.0.1:1234/v1'
    api_key_env: str = ''
    context_tokens: int = 32768
    output_tokens: int = 8192
    max_steps: int = 32
    servers: dict = field(default_factory=dict)
    instructions: str = ''
    state_dir: str = ''
    adapter: dict = field(default_factory=dict)
    runtime: dict = field(default_factory=dict)
    thinking_backend: str = 'unsupported'
    thinking: str = 'default'
    thinking_strength: str = 'default'
    thinking_budget: int = -1
    provider: str = 'local'
    generation_timeout_seconds: int = 120
    # the cap on a text-only answer asked for after a stalled turn (a summary, "what was
    # done"): 30 s cut reasoning models off (Mistral Large 4 thinks 30-110 s); 60 s by
    # default, set in the settings (user, 2026-11-18: "not more than 1 min, a parameter")
    response_timeout_s: int = 60
    compact_history: bool = True  # false: send every earlier tool result in full (the behaviour before 2026-10-27)
    # Compact history and searches once the payload fills this share of the context; 0 = always (default).
    # 0.5 was tried on 2026-10-27: Qwen 9B never crossed it yet was no faster, and Qwen3.5-4B did worse.
    compact_from: float = 0.0
    # the line always shown under the chat; empty = DEFAULT_NOTICE
    notice: str = ''
    # the line added when the provider is online (data leaves the computer);
    # empty = DEFAULT_REMOTE_NOTICE; never shown for a model on this computer
    remote_notice: str = ''
    # what the model may learn of how things look: 'auto' (real images when the
    # server reports a vision model, else text), 'on' (real images: preview
    # pixels are sent to the model), 'text' (measured descriptions only: no
    # pixels ever leave for the model), 'none' (nothing visual: previews and
    # their descriptions are withheld). The old 'off' = 'text'.
    vision: str = 'auto'
    # a numbered or bulleted list ending in a question becomes clickable follow-up
    # buttons. Right for an app whose model offers options ("1. Remove h, f…  2. …"),
    # wrong for one that answers with lists of findings (litsearch's paper summaries
    # all became buttons, 2026-11-17); a host sets its default, the user can change it
    list_choices: bool = True
    # how messages are drawn: 'bubbles' (a title line inside each bubble) or 'compact'
    # (two letters beside a tight bubble, time in their tooltip: 3-4 times more answers in
    # the same height, user 2026-12-14). A host sets it; QTPY_AI_SIDECAR_CHAT_LAYOUT overrides.
    chat_layout: str = 'bubbles'

    def __post_init__(self):
        if self.chat_layout not in CHAT_LAYOUTS:
            raise ValueError("chat_layout must be 'bubbles' or 'compact'")
        if not 512 <= self.output_tokens < self.context_tokens:
            raise ValueError('output_tokens must be >=512 and smaller than context_tokens')
        if not 10 <= self.generation_timeout_seconds <= 3600:
            raise ValueError('generation_timeout_seconds must be 10-3600')
        if isinstance(self.response_timeout_s, bool) or not isinstance(self.response_timeout_s, int) or not 10 <= self.response_timeout_s <= 3600:
            raise ValueError('response_timeout_s must be an integer from 10 to 3600')
        if self.vision == 'off':          # saved by earlier versions: images were never sent
            self.vision = 'text'
        if self.vision not in VISION_MODES:
            raise ValueError("vision must be 'auto', 'on', 'text' or 'none'")
        if not 1 <= self.max_steps <= 50:
            raise ValueError('max_steps must be between 1 and 50')
        if not self.base_url.startswith(('http://', 'https://')):
            raise ValueError('base_url must be an HTTP(S) OpenAI-compatible endpoint')
        if self.thinking_backend not in ('unsupported', 'llama_cpp', 'reasoning_effort', 'anthropic_adaptive', 'anthropic_budget'):
            raise ValueError('Unknown thinking backend capability')
        if self.thinking not in ('default', 'enabled', 'disabled'):
            raise ValueError('Unknown thinking mode')
        if self.thinking_strength not in ('default', 'low', 'medium', 'high'):
            raise ValueError('Unknown thinking strength')
        if self.thinking_backend == 'unsupported' and (self.thinking != 'default' or self.thinking_strength != 'default'):
            raise ValueError('Configure a supported thinking backend before overriding thinking')
        from . import providers
        if self.provider not in providers.BUILTIN and self.provider not in providers.keys():
            raise ValueError('Unknown model provider')
        if self.runtime and self.provider != 'local':
            raise ValueError('Owned runtimes are available only in local mode')
        from .credentials import validate_endpoint
        validate_endpoint(self.base_url)
        from urllib.parse import urlsplit
        if self.provider in ('local', 'relay') and urlsplit(self.base_url).hostname not in ('127.0.0.1', 'localhost', '::1'):
            raise ValueError('Local mode and the developer relay require a loopback endpoint; select a remote API provider explicitly')

    def online_host(self):
        """The host requests go to when the model is not on this computer, else None.

        A custom provider on a loopback address (a local server) is not online.
        """
        from urllib.parse import urlsplit
        if self.provider == 'relay':
            # on this computer, but the conversation goes to whoever answers (Claude Code)
            return 'the developer relay'
        host = urlsplit(self.base_url).hostname or ''
        if self.provider == 'local' or host in LOOPBACK_HOSTS:
            return None
        return host or self.provider

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding='utf-8')))

    @classmethod
    def from_dict(cls, value):
        """A host's built-in configuration (the same keys as an application
        JSON file), then the user's saved connection, performance and MCP
        settings for that application on top, as load() does."""
        value = dict(value)
        value['servers'] = value.pop('mcpServers', value.get('servers', {}))
        config = cls(**value)
        preferences = config.storage() / 'performance.json'
        if preferences.exists():
            saved = json.loads(preferences.read_text(encoding='utf-8'))
            for key in ('context_tokens', 'output_tokens', 'thinking', 'thinking_strength', 'thinking_budget', 'generation_timeout_seconds', 'response_timeout_s', 'max_steps', 'vision', 'list_choices'):
                if key in saved:
                    value = saved[key]
                    if key == 'response_timeout_s' and (isinstance(value, bool) or not isinstance(value, int)
                                                        or not 10 <= value <= 3600):
                        continue                  # a hand-edited, invalid value: keep the profile's
                    setattr(config, key, value)
            if config.runtime:
                config.runtime = {**config.runtime, **{k: saved[k] for k in ('gpu_layers', 'threads', 'force_cpu') if k in saved}}
        connection = config.storage() / 'connection.json'
        if connection.exists():
            saved = json.loads(connection.read_text(encoding='utf-8'))
            for key in ('provider', 'model', 'base_url', 'api_key_env', 'thinking_backend', 'runtime'):
                if key in saved:
                    setattr(config, key, saved[key])
        config.__post_init__()
        servers = config.storage() / 'servers.json'
        if servers.exists():
            config.servers = json.loads(servers.read_text(encoding='utf-8'))
        return config

    def import_servers(self, path):
        import re
        value = json.loads(Path(path).read_text(encoding='utf-8'))
        servers = value.get('mcpServers', value.get('servers'))
        if not isinstance(servers, dict):
            raise ValueError('Select a JSON file with an mcpServers object')
        for server in servers.values():
            if not isinstance(server, dict) or not any(k in server for k in ('command', 'url')):
                raise ValueError('Each MCP server needs a command or URL')
            for section in ('headers', 'env'):
                for name, item in server.get(section, {}).items():
                    if re.search(r'authorization|api.?key|token|secret|password', name, re.I) and not re.search(r'\$\{\w+\}|%\w+%', str(item)):
                        raise ValueError('MCP credentials must reference environment variables; secret literals are not imported')
        self.storage().mkdir(parents=True, exist_ok=True)
        (self.storage() / 'servers.json').write_text(json.dumps(servers, indent=2), encoding='utf-8')
        self.servers = servers

    def export_servers(self, path):
        """Write the MCP servers in use as a standard {"mcpServers": …} file,
        for another MCP client or another computer. Credentials stay environment
        references (import refuses secret literals), so the file holds none."""
        if not self.servers:
            raise ValueError('No MCP server is configured')
        Path(path).write_text(json.dumps({'mcpServers': self.servers}, indent=2), encoding='utf-8')

    def save_connection(self):
        value = {k: getattr(self, k) for k in ('provider', 'model', 'base_url', 'api_key_env', 'thinking_backend', 'runtime')}
        self.storage().mkdir(parents=True, exist_ok=True)
        (self.storage() / 'connection.json').write_text(json.dumps(value, indent=2), encoding='utf-8')
        if self.provider != 'local' and self.model and self.model != 'unknown':
            # the last model used with each provider, filled in again when that
            # provider is chosen (switching OpenRouter -> Mistral refilled the default)
            models = self.saved_models()
            models[self.provider] = self.model
            (self.storage() / 'models.json').write_text(json.dumps(models, indent=2), encoding='utf-8')

    def saved_models(self):
        """{provider: the model last used with it}."""
        try:
            value = json.loads((self.storage() / 'models.json').read_text(encoding='utf-8'))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_performance(self):
        value = {k: getattr(self, k) for k in ('context_tokens', 'output_tokens', 'thinking', 'thinking_strength', 'thinking_budget', 'generation_timeout_seconds', 'response_timeout_s', 'max_steps', 'vision', 'list_choices')}
        value.update({k: self.runtime[k] for k in ('gpu_layers', 'threads', 'force_cpu') if k in self.runtime})
        self.storage().mkdir(parents=True, exist_ok=True)
        (self.storage() / 'performance.json').write_text(json.dumps(value, indent=2), encoding='utf-8')

    def usable_context(self):
        """The context a conversation may fill: the setting, or less when the shared local model
        server holds a smaller pool (context_cap, set while using it; never saved)."""
        cap = getattr(self, 'context_cap', 0)
        return min(self.context_tokens, cap) if cap else self.context_tokens

    def storage(self):
        if self.state_dir:
            return Path(self.state_dir).expanduser().resolve()
        from platformdirs import user_data_path
        import re
        name = re.sub(r'[^a-zA-Z0-9_-]', '_', self.application)
        return user_data_path('qtpy-ai-sidecar', appauthor=False) / name
