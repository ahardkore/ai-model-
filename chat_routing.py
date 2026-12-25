"""Opt-in live-chat model routing. No discovery, downloads or model-selected targets."""
from contextlib import contextmanager
import json
from pathlib import Path
import re

import file_locks as fcntl
from cluster_setup import private_json

AUTO = 'Auto'
CATEGORIES = ('coding', 'research', 'writing')
MAX_MODELS = 8
MAX_REVISION = 2**53-1
HANDOFF = 'GROVE_HANDOFF'
HANDOFF_POLICY = ('If this request is outside your capability, stop and put GROVE_HANDOFF on a new line followed by a brief reason. '
                  'If you already wrote a partial answer, close any open Markdown code fence and put the marker after it on a new line. '
                  'Do not select or name another model. Do not use this marker for ordinary uncertainty; ask a focused question instead.')


class RoutingConflict(ValueError):
    pass


class Handoff(ValueError):
    def __init__(self, partial='', reason=''):
        super().__init__('Model requested a handoff')
        self.partial = partial if isinstance(partial, str) else ''
        self.reason = ''.join(char for char in reason if not (ord(char) < 32 or 127 <= ord(char) <= 159))[:160] if isinstance(reason, str) else ''


def defaults():
    return dict(revision=0, enabled=False, default='', models=[], routes={key:'' for key in CATEGORIES},
                handoff=True, allow_remote=False)


def _name(value):
    return (isinstance(value, str) and bool(value.strip()) and len(value) <= 200
            and value not in (AUTO, 'Local tools') and not any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value))


def remote(name, configured):
    value = configured.get(name) if isinstance(configured, dict) else None
    return isinstance(value, str) and value.startswith('cluster:')


def validate(data, configured=None):
    if not isinstance(data, dict) or set(data) - {'revision','enabled','default','models','routes','handoff','allow_remote'}:
        raise ValueError('Auto chat settings contain unsupported fields.')
    revision = data.get('revision', 0)
    if type(revision) is not int or not 0 <= revision <= MAX_REVISION:
        raise ValueError('Invalid Auto chat settings revision.')
    enabled = data.get('enabled', False)
    handoff = data.get('handoff', True)
    allow_remote = data.get('allow_remote', False)
    if any(type(value) is not bool for value in (enabled, handoff, allow_remote)):
        raise ValueError('Auto chat switches must be true or false.')
    models = data.get('models', [])
    if (not isinstance(models, list) or len(models) > MAX_MODELS or not all(_name(name) for name in models)
            or len(set(models)) != len(models)):
        raise ValueError('Choose up to eight distinct configured models for Auto chat.')
    default = data.get('default', '')
    if default != '' and not _name(default):
        raise ValueError('Choose a valid default model.')
    routes = data.get('routes', {})
    if not isinstance(routes, dict) or set(routes) - set(CATEGORIES):
        raise ValueError('Auto chat routes support coding, research and writing only.')
    clean_routes = {key:routes.get(key, '') for key in CATEGORIES}
    if any(value != '' and not _name(value) for value in clean_routes.values()):
        raise ValueError('Choose a valid model for each Auto chat route.')
    if default and default not in models:
        raise ValueError('The default model must be in the Auto chat allowlist.')
    if any(value and value not in models for value in clean_routes.values()):
        raise ValueError('Each category model must be in the Auto chat allowlist.')
    if enabled and (not default or not models):
        raise ValueError('Enable Auto chat only after choosing a default and allowed models.')
    if configured is not None:
        if not isinstance(configured, dict):
            raise ValueError('Configured models are unavailable.')
        for name in models:
            if name not in configured or not isinstance(configured[name], str) or not configured[name].strip():
                raise ValueError('Auto chat can only use explicitly configured models: '+name)
            if remote(name, configured) and not allow_remote:
                raise ValueError('Enable cluster models explicitly before allowing '+name+' in Auto chat.')
    return dict(revision=revision, enabled=enabled, default=default, models=list(models), routes=clean_routes,
                handoff=handoff, allow_remote=allow_remote)


def state_root(config, database):
    if config.get('chat_routing_root'):
        return Path(config['chat_routing_root']).resolve()
    home = Path(__file__).resolve().parent
    path = Path(database)
    parent = path.absolute().parent
    if parent == home or path.parent == Path('.'):
        parent = home/'grove-data'
    else:
        parent = parent/'grove-data'
    return parent


def load(root):
    path = Path(root)/'chat-routing.json'
    if path.is_symlink():
        raise ValueError('Auto chat settings must be a regular private file.')
    if not path.exists():
        return defaults()
    with path.open('rb') as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError('Auto chat settings exceed 64 KiB.')
    try:
        return validate(json.loads(raw))
    except (UnicodeDecodeError, ValueError) as error:
        raise ValueError('Auto chat settings are invalid: '+str(error)) from error


@contextmanager
def _lock(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = root/'chat-routing.lock'
    if path.is_symlink():
        raise ValueError('Auto chat settings lock is unsafe.')
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield root


def save(root, data, configured):
    if not isinstance(data, dict):
        raise ValueError('Auto chat settings must be an object.')
    revision = data.get('revision', 0)
    if type(revision) is not int or not 0 <= revision <= MAX_REVISION:
        raise ValueError('Invalid Auto chat settings revision.')
    with _lock(root) as root:
        current = load(root)
        if revision != current['revision']:
            raise RoutingConflict('Auto chat settings changed elsewhere. Your edits were not saved; reload and merge them.')
        clean = validate(data, configured)
        if current['revision'] >= MAX_REVISION:
            raise ValueError('Auto chat settings revision is exhausted; inspect local storage.')
        clean['revision'] += 1
        private_json(root/'chat-routing.json', clean)
    return clean


def _configured(name, configured):
    return (isinstance(configured, dict) and isinstance(name, str) and _name(name)
            and isinstance(configured.get(name), str) and bool(configured[name].strip()))


def snapshot(root, configured):
    settings = load(root)
    if not isinstance(configured, dict):
        raise ValueError('Configured models are unavailable.')
    return dict(settings=settings, models=[dict(name=name, remote=remote(name, configured))
                for name in configured if _name(name) and _configured(name, configured)],
                available=bool(settings['enabled'] and _configured(settings['default'], configured)
                               and (not remote(settings['default'], configured) or settings['allow_remote'])))


def _category(text):
    value = text.casefold()
    # An explicit writing or research action takes precedence over technical
    # nouns in its subject (for example, a prose edit of an error message).
    if re.search(r'\b(?:rewrite|revise|proofread|rephrase|polish|reword|shorten|simplify)\b.{0,65}\b(?:email|letter|message|paragraph|prose|article|essay|story|draft|text|tone|sentence|wording)\b', value):
        return 'writing'
    if re.search(r'\b(?:research|investigate|find|look for|compare|verify|fact.check|provide|give|list|show)\b.{0,45}\b(?:sources?|citations?|studies|paper|papers|peer.reviewed|evidence|primary documents|references?)\b', value):
        return 'research'
    geographic_java = bool(re.search(r'\b(?:java island|island of java|java,? indonesia|(?:visit|travel to|trip to) java)\b', value))
    if ('```' in value or re.search(r'\b(?:python|javascript|typescript|rust|golang|c\+\+|sql|html|css|regex|git|docker|api|traceback|stack trace|unit test|pytest|unittest|refactor|debug|compile|function|class|script|coding|programming|repository|pull request|bug|error message)\b', value)
            or (not geographic_java and re.search(r'\bjava\b', value))
            or re.search(r'\b[\w-]+\.(?:py|js|ts|tsx|jsx|json|sh|sql|html|css)\b', value)
            or re.search(r'\b(?:write|fix|review|implement|explain|generate|run|test|debug|refactor|show|read|change|edit|analyze|analyse)\s+(?:(?:some|the|this|my|a|an|existing|following)\s+){0,2}code\b', value)
            or re.search(r'\b(?:source code|code snippet|code block|program code|error in (?:the |my )?code)\b', value)):
        return 'coding'
    if re.search(r'\b(?:research|sources?|citations?|evidence|studies|study|paper|papers|peer.reviewed|compare sources|latest|current events|verify|fact.check|scholarly|bibliography)\b', value):
        return 'research'
    if re.search(r'\b(?:write|draft|rewrite|edit|story|essay|email|poem|article|prose|tone|paragraph|chapter|letter|summary|summarize|proofread|rephrase|wording|blog post|cover letter|shorten|polish)\b', value):
        return 'writing'
    return 'general'


def _topic_change(text):
    return bool(re.search(r'\b(?:different|new|another|unrelated|separate) (?:topic|subject|question|task)\b|'
                          r'\b(?:switch|change|move) (?:the )?(?:topic|subject)\b|'
                          r'\b(?:let[’\']?s|let us) (?:talk|discuss|start) (?:about|with)\b|'
                          r'\b(?:instead|forget (?:that|this|it))\b', text.casefold()))


def followup(text):
    value = text.casefold().strip().strip('?.!')
    if not value or len(value) > 120 or _topic_change(value):
        return False
    if value in {'yes', 'no', 'sure', 'ok', 'okay', 'thanks', 'thank you', 'why', 'how', 'how so', 'what next', 'go on', 'continue', 'please continue', 'tell me more', 'more', 'shorter', 'longer', 'simpler', 'try again', 'another example', 'give an example', 'show an example'}:
        return True
    if re.search(r'\b(?:it|that|this|same|continue|more|again|previous|above|earlier|follow.up|fix it|explain it)\b', value):
        return True
    if re.search(r'^(?:(?:can|could|would) you |please )?(?:go on|(?:give|show)(?: me)? (?:an?|another|one) example|(?:make|keep) (?:it|that|this) (?:shorter|longer|simpler|clearer)|what do you mean|how so)(?: please)?$', value):
        return True
    return bool(re.search(r'^(?:(?:can|could|would) you |please )?(?:explain|elaborate|clarify|expand|summarize|make (?:it|that|this))\b', value))


def category(text, recent=()):
    current = _category(text)
    if current != 'general' or _topic_change(text):
        return current
    if followup(text):
        for row in recent[:3]:
            if isinstance(row, (list, tuple)) and len(row) == 2 and isinstance(row[0], str):
                if _topic_change(row[0]):
                    break
                previous = _category(row[0])
                if previous != 'general':
                    return previous
    return 'general'


def _selection(settings, configured, text, recent=(), last=None):
    if not isinstance(configured, dict):
        raise ValueError('Configured models are unavailable.')
    if not settings.get('enabled'):
        raise ValueError('Auto chat is off. Enable it in Conversation settings and choose allowed models.')
    default = settings.get('default')
    if not _configured(default, configured):
        raise ValueError('The Auto chat default model is no longer configured. Update Auto settings.')
    if remote(default, configured) and not settings.get('allow_remote'):
        raise ValueError('The Auto chat default is a cluster model; enable cluster models explicitly.')
    kind = category(text, recent)
    configured_route = settings.get('routes', {}).get(kind)
    primary = configured_route or default
    reason = 'configured '+kind+' route' if kind != 'general' and configured_route else 'configured default'
    if not _configured(primary, configured) or (remote(primary, configured) and not settings.get('allow_remote')):
        primary = default
        reason = 'configured default (category model unavailable)'
    if isinstance(last, dict) and followup(text) and last.get('state') not in ('error', 'failed') and last.get('category') == kind:
        preferred = last.get('selected')
        if (preferred in settings.get('models', []) and _configured(preferred, configured)
                and (not remote(preferred, configured) or settings.get('allow_remote'))):
            primary = preferred
            reason = 'continued with the previous Auto model'
    ordered = [primary]
    if settings.get('handoff'):
        alternatives = [default, *settings.get('models', [])]
        alternatives = list(dict.fromkeys(name for name in alternatives if name != primary and _configured(name, configured)
                                          and name in settings.get('models', [])))
        locations = {configured[primary]}
        if remote(primary, configured):
            # A configured cluster chat never silently falls back to local inference.
            alternatives = [name for name in alternatives if remote(name, configured) and settings.get('allow_remote')]
        else:
            alternatives.sort(key=lambda name: remote(name, configured))
            alternatives = [name for name in alternatives if not remote(name, configured) or settings.get('allow_remote')]
        for name in alternatives:
            if configured[name] not in locations:
                ordered.append(name)
                locations.add(configured[name])
                break
    return kind, ordered, reason


def candidates(settings, configured, text, recent=(), last=None):
    kind, ordered, _ = _selection(settings, configured, text, recent, last)
    return kind, ordered


def marker(text):
    if not isinstance(text, str):
        return None
    ranges = []
    opening = None
    for line in re.finditer(r'(?m)^[ \t]{0,3}(`{3,}|~{3,})([^\r\n]*)', text):
        fence, rest = line.group(1), line.group(2)
        if opening is None:
            if fence[0] != '`' or '`' not in rest:
                opening = (line.start(), fence[0], len(fence))
        elif fence[0] == opening[1] and len(fence) >= opening[2] and not rest.strip():
            ranges.append((opening[0], line.end()))
            opening = None
    for match in re.finditer(r'(?im)^[ \t]*'+HANDOFF+r'(?=[ \t:;.!?\-–—\r\n]|$)', text):
        if not any(start <= match.start() < end for start, end in ranges):
            return match
    return None


def partial(text, match):
    return text[:match.start()].strip()[-1000:]


def marker_reason(text, match):
    tail = text[match.end():].split('\n', 1)[0].strip(' \t\r:;.!?–—-')
    return ''.join(char for char in tail if not (ord(char) < 32 or 127 <= ord(char) <= 159))[:160].strip()


def observe(text):
    match = marker(text)
    if match:
        raise Handoff(partial(text, match), marker_reason(text, match))


def declined(answer):
    if not isinstance(answer, str) or not answer.strip() or answer.strip() == '(empty completion)':
        return 'empty', ''
    text = answer.strip()
    match = marker(text)
    if match:
        return 'declined', partial(text, match)
    # Generic safety refusals are not evidence of poor model suitability.
    if len(text) <= 500 and re.match(r'(?i)^(?:i (?:am|’m|\'m) (?:sorry[, ]*)?(?:not able|unable|not capable|not equipped|not suited|not designed|not trained)|'
            r'i (?:cannot|can’t|can\'t|do not|don’t|don\'t) (?:handle|perform|do) (?:this|that) (?:type of |kind of )?(?:request|task)|'
            r'i (?:do not|don’t|don\'t) know how to|this (?:request|task) is (?:outside|beyond) (?:my|the model\'s) (?:capability|capabilities|scope|expertise)|'
            r'this (?:request|task) (?:requires|would benefit from) a (?:different|specialist|coding|research|writing) model|'
            r'i am not the right model)', text):
        return 'declined', ''
    return None, ''


def retryable(error, location):
    message = str(error).casefold()
    if any(value in message for value in ('context budget','exceeds context','input exceeds','inference input exceeds',
                                         'shorten','no automatic retry','reconcile','uncertain','unresolved','deadline exceeded',
                                         'paused by owner','invalid request','unsupported operation','budget must be','keep_alive must',
                                         'history must contain','history must be')):
        return False
    if isinstance(error, (OSError, RuntimeError)):
        return True
    if isinstance(error, ValueError):
        return not (location.startswith('cluster:') and ('worker rejected' in message or 'mismatched' in message))
    return False


def label(kind, attempts, base_route=''):
    names = [row['model'] for row in attempts]
    route = 'Auto · '+kind+' · '+' → '.join(names)
    if base_route.startswith('Grounded · '):
        route = 'Grounded · '+route
    elif base_route.startswith('Reference QA · '):
        route = 'Reference QA · '+route
    return route


class Run:
    def __init__(self, settings, configured, text, recent=(), last=None, request_id=None):
        self.settings = settings
        self.category, self.names, self.selection_reason = _selection(settings, configured, text, recent, last)
        self.request_id = request_id
        self.attempts = []
        self.state = 'new'
        self.selected = None
        self.handoff_reason = ''

    def start(self, name):
        self.state = 'running'
        self.selected = name
        self.attempts.append(dict(model=name, status='running'))

    def result(self, status, reason=None):
        self.attempts[-1]['status'] = status
        if reason:
            self.attempts[-1]['reason'] = reason

    def data(self):
        data = dict(category=self.category, selected=self.selected, attempts=[dict(row) for row in self.attempts],
                    switched=len(self.attempts)>1, state=self.state, selection_reason=self.selection_reason)
        if self.handoff_reason:
            data['handoff_reason'] = self.handoff_reason
        return data
