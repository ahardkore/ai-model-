"""Dependency-free terminal chat UI, with a quiet pipe-friendly mode."""
import os
import re
import sys
from time import monotonic

# Model output and session names are data, not terminal control sequences.
_ESCAPES = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]')


def safe_text(value):
    text = _ESCAPES.sub('', str(value))
    return ''.join(c for c in text if c in '\n\t' or (ord(c) >= 32 and not 127 <= ord(c) <= 159))


HELP = """Console commands
  /help                Show this guide
  /status              Show current session, model and profile
  /models              List available models
  /model NAME          Select a model (spaces allowed); /model Auto uses dashboard opt-in settings
  /profiles            List available profiles
  /profile NAME        Select a profile
  /session NAME        Switch memory session; does not erase history
  /release             Release local inference and cached speech models
  /exit, /quit         Close the console

Assistant commands such as /teach, /tasks, /history and /summary still work.
Context memory: /icm status | files | tidy | workspaces | brief NAME | run NAME |
save NAME | check NAME pass | map [PATH], or /icm QUESTION to search its leaves.
Reliability helpers: /coach help (evidence, verification, memory, plans, cases).
Logic checker: /reason help (explicit facts/rules; no model needed).
Optional internet: /online wiki QUERY, /online github QUERY, /online-read TITLE.
Web access is on by default (set internet.enabled=false in settings.json to turn it off); only explicit queries go online.
Use Ctrl-D or Ctrl-C to exit. Blank lines are ignored.
"""


class Console:
    def __init__(self, bot, session='terminal', model='Local tools', profile='Default',
                 plain=False, source=None, output=None):
        self.bot, self.session, self.model, self.profile = bot, session, model, profile
        self.source = sys.stdin if source is None else source
        self.output = sys.stdout if output is None else output
        self.interactive = self.source.isatty() and self.output.isatty()
        self.decorated = self.interactive and not plain
        self.color = self.decorated and 'NO_COLOR' not in os.environ and os.environ.get('TERM') != 'dumb'

    def say(self, text='', color=None):
        text = safe_text(text)
        if color and self.color:
            text = f'\033[{color}m{text}\033[0m'
        print(text, file=self.output, flush=True)

    def state(self):
        self.say(f'Session: {self.session} | Model: {self.model} | Profile: {self.profile}')

    def command(self, text):
        name, _, value = text.partition(' ')
        value = value.strip()
        if name in ('/exit', '/quit'):
            return 'exit'
        if name == '/help':
            self.say(HELP)
        elif name == '/status':
            self.state()
            self.say(f'Local model loaded: {self.bot.loaded or "none"}')
        elif name in ('/models', '/profiles'):
            choices = self.models() if name == '/models' else list(self.bot.cfg.get('profiles', {}))
            for choice in choices:
                selected = self.model if name == '/models' else self.profile
                self.say(f'  {"*" if choice == selected else "-"} {choice}')
        elif name in ('/model', '/profile'):
            choices = self.models() if name == '/model' else self.bot.cfg.get('profiles', {})
            if value not in choices:
                raise ValueError(f'Choose a name from {"/models" if name == "/model" else "/profiles"}.')
            if name == '/model':
                if value != self.model:
                    self.bot.release_engine()
                self.model = value
            else:
                self.profile = value
            self.state()
        elif name == '/session':
            if not value or len(value) > 200 or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value):
                raise ValueError('Use /session NAME with 1–200 characters and no control characters.')
            self.session = value
            self.state()
        elif name == '/release':
            self.bot.release_engine()
            from devices import release_speech_model
            release_speech_model()
            self.say('Local models released. Files and conversation history are unchanged; Ollama uses its own keep-alive policy.')
        else:
            return False
        return True

    def models(self):
        return list(dict.fromkeys(['Local tools', 'Auto', *self.bot.cfg.get('models', {})]))

    def run(self):
        try:
            if self.decorated:
                self.say('GROVE / offline assistant', '1;32')
                self.state()
                self.say('Type /help for commands. Ctrl-D or Ctrl-C to exit.\n', '2')
            while True:
                if self.interactive:
                    self.output.write('You > ')
                    self.output.flush()
                line = self.source.readline()
                if not line:
                    break
                text = line.strip()
                if not text:
                    continue
                try:
                    handled = self.command(text)
                    if handled == 'exit':
                        break
                    if handled:
                        continue
                    start = monotonic()
                    route, answer = self.bot.ask(text, self.session, self.model, self.profile)
                    if self.decorated:
                        self.say(f'\nGrove / {route} / {monotonic()-start:.2f}s', '1;32')
                        self.say(answer)
                        self.say()
                    else:
                        self.say(f'{route} {answer}')
                except ValueError as error:
                    self.say(f'Error: {error}', '31')
        except (KeyboardInterrupt, EOFError):
            if self.interactive:
                self.say()
        finally:
            self.bot.release_engine()
        if self.decorated:
            self.say('Goodbye. Conversation history stays on this device.', '2')
