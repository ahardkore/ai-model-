"""Shared terminal/dashboard assistant. Hardware access is opt-in."""
import json
from datetime import datetime
from pathlib import Path
from hybrid import evidence
import reader
import books
from reasoning import resolve
from knowledge import correction, search, excerpts
from tools import invoke
from natural import route as route_request
from workspace import recall, context as project_context
from worker import Worker, discover
from memory import history, messages
from pi_ai import classify, vision


class Assistant:
    def __init__(self, config, db):
        self.cfg, self.db = config, db
        self.commands = json.loads(Path('commands.json').read_text())
        self.loaded = self.engine = self.led = None

    def ask(self, text, session, model, profile):
        self.token_probability = None
        text = text.strip()
        if not text:
            raise ValueError('Enter a message')
        policy = self.cfg['profiles'][profile]
        library=books.command(self.db,session,text)
        if library is not None:
            history(self.db,session,append=(text,library))
            return 'Library',library
        if text.startswith('/ask ') and not reader.answer(self.db,session,text[5:]):
            library=books.reply(self.db,session,text[5:])
            if library:
                history(self.db,session,append=(text,library))
                return 'Library',library
        reading=reader.command(self.db,session,text)
        if reading is not None:
            history(self.db,session,append=(text,reading))
            return 'Reader',reading
        recent = history(self.db, session)
        recalled = recall(self.db,session,text)
        if recalled is not None:
            return 'Memory', recalled
        key = text.casefold().rstrip('?.!')
        result = classify(key, self.commands)
        route = 'Command'
        grounding = ''
        if text.casefold().startswith('/ground '):
            question = text[8:].strip()
            sources = [self.cfg.get('index','knowledge.db'), self.cfg.get('studio_index')]
            hits = [hit for path in sources if path for hit in search(path,question)]
            library=books.search(self.db,session,question)
            grounding = evidence(library+hits,question)
            if not grounding or model=='Local tools':
                answer = grounding or 'No matching indexed passages.'
                history(self.db,session,append=(text,answer))
                return 'Documents',answer

        saved = correction(self.db, session, text)
        if saved is None:
            commands, followup = route_request(text, recent, self.cfg)
            if followup:
                history(self.db, session, append=(text,followup))
                return 'Reminder', followup
            tools = [invoke(self.db, session, cmd, self.cfg) for cmd in commands]
            if tools and all(tools):
                answer = '\n'.join(reply for _,reply in tools)
                history(self.db, session, append=(text, answer))
                return ' + '.join(name for name,_ in tools), answer
        indexes = [p for p in (self.cfg.get('index', 'knowledge.db'), self.cfg.get('studio_index')) if p]
        if text.lower().startswith('/search '):
            hits = [hit for path in indexes for hit in search(path, text[8:])][:3]
            route = 'Documents'
            answer = '\n\n'.join(f'{source}: {body}' for source, body in hits) or 'No matching indexed passages.'
        elif saved is not None:
            route, answer = 'Saved answers', saved
        elif not text.startswith('/') and not grounding and (learned := reader.answer(self.db,session,text)):
            route,answer = 'Reader',learned
        elif not grounding and (solution := resolve(text,recent)):
            route,answer = solution
        elif key == 'camera':
            from devices import capture
            from tempfile import TemporaryDirectory
            if not self.cfg.get('camera'):
                raise ValueError('Camera not configured')
            with TemporaryDirectory() as folder:
                frame = Path(folder)/'frame.jpg'
                capture(frame)
                answer = vision(frame, self.cfg['camera'], self.cfg['labels'])
            route = 'Vision'
        elif key in ('lights on','lights off') and self.cfg.get('led_pin') is not None:
            from gpiozero import LED
            if self.led is None:
                self.led = LED(self.cfg['led_pin'])
            self.led.value = int(key == 'lights on')
            answer = 'LED on' if self.led.value else 'LED off'
        elif result['similarity'] >= .78:
            answer = datetime.now().strftime('%H:%M:%S') if result['intent']=='time' else result['intent']+' · classified only'
        elif key == 'recall':
            route = 'Memory'
            answer = recent[0][0] if recent else 'No previous message.'
        else:
            notes = self.cfg.get('knowledge', {})
            match = max(notes, key=lambda k: len(k) if k.casefold() in key else 0, default='')
            if not grounding and match and match.casefold() in key:
                route, answer = 'Knowledge', notes[match]
            elif not grounding and (quotes := '\n'.join(filter(None, (excerpts(path, text) for path in indexes)))):
                route, answer = 'Documents', 'From local documents:\n'+quotes
            elif not grounding and text.endswith('?') and (quoted := books.reply(self.db,session,text,automatic=True)):
                route,answer='Library',quoted
            elif model == 'Local tools':
                route, answer = 'Guide', 'Try “current time”, “recall” or a knowledge topic. Select a model for text generation.'
            else:
                prefs, older = project_context(self.db,session,text)
                if prefs:
                    policy = (policy+'\nPreferences: '+prefs).strip()
                recent = recent[:2]+older+recent[2:]
                if grounding:
                    request = text
                    text = question
                route = model
                path = self.cfg['models'][model]
                gguf = path.endswith('.gguf')
                if self.loaded != model:
                    if isinstance(self.engine, Worker):
                        self.engine.close()
                    self.loaded = self.engine = None
                    if gguf:
                        from llama_cpp import Llama
                        self.engine = Llama(model_path=path, n_ctx=1024, verbose=False)
                    elif path.endswith('.grove'):
                        self.engine = Worker(path,stats=True)
                    else:
                        from tiny import Engine
                        self.engine = Engine(path)
                    self.loaded = model
                if gguf:
                    if grounding:
                        policy += '\nAnswer from these excerpts and cite their filenames:\n'+grounding
                    prompt = messages(text, policy, recent, self.engine.tokenize)
                    answer = self.engine.create_chat_completion(messages=prompt, max_tokens=128)['choices'][0]['message']['content']
                else:
                    if grounding:
                        # The question is last; put the strongest evidence immediately before it.
                        budget = max(0,self.engine.context-len(text.encode('utf8'))-6)
                        compact = '\n'.join(reversed(grounding.splitlines())).encode('utf8')
                        if budget:
                            policy += '\n'+compact[-budget:].decode('utf8',errors='ignore')
                        recent=[]
                    context = policy+'\n'+''.join(f'User: {q}\nPi: {a}\n' for q,a in reversed(recent))
                    if self.engine.chat:
                        from dialogue import prompt as chat_prompt
                        prompt = chat_prompt(text,recent,policy)
                    elif self.engine.byte:
                        prompt = context+'User: '+text+'\nPi: '
                    else:
                        known = set(self.engine.chars)
                        prefix = ''.join(c for c in context+'User: ' if c in known)
                        prompt = prefix+text+''.join(c for c in '\nPi: ' if c in known)
                    answer = self.engine.generate(prompt, 64)[len(prompt):].split('\n')[0] or '(empty completion)'
                self.token_probability = getattr(self.engine,'token_probability',None)
                if grounding:
                    text = request
                    answer += '\n\nRetrieved evidence:\n'+grounding
                    route = 'Grounded · '+model
        history(self.db, session, append=(text, answer))
        return route, answer

    def listen(self):
        from devices import listen
        if not self.cfg.get('vosk'):
            raise ValueError('Microphone not configured')
        return listen(self.cfg['vosk'], 5)


if __name__ == '__main__':
    import argparse
    from devices import speak
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', default='Local tools')
    parser.add_argument('--profile', default='Default')
    parser.add_argument('--wake', help='Require this phrase at the start of each five-second recording')
    parser.add_argument('--session', default='terminal')
    args = parser.parse_args()
    config = json.loads(Path('settings.json').read_text())
    discover(config)
    bot = Assistant(config, 'assistant.db')
    while True:
        try:
            if args.wake:
                phrase = bot.listen()
                if not phrase.casefold().startswith(args.wake.casefold()+' '):
                    continue
                text = phrase[len(args.wake):].strip()
            else:
                text = input('You: ')
            if text == '/exit':
                break
            route, answer = bot.ask(text, args.session, args.model, args.profile)
            print(route, answer)
            if args.wake and bot.cfg.get('speaker'):
                speak(answer)
        except (EOFError, KeyboardInterrupt):
            break
        except ValueError as error:
            print(error)
            if args.wake and str(error) != 'No speech recognized':
                break
