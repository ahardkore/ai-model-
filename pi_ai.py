"""Offline Pi assistant: load only the component requested."""
import sys
import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path
from time import perf_counter


def features(text):
    words = re.findall(r'\w+', text.casefold())
    return Counter(words + [a+' '+b for a,b in zip(words, words[1:], strict=False)])


def classify(text, examples):
    query = features(text)
    best = 0
    label = 'unknown'
    for intent, phrases in examples.items():
        for phrase in phrases:
            vector = features(phrase)
            norm = math.sqrt(sum(x*x for x in vector.values()) * sum(x*x for x in query.values()))
            score = sum(query[k]*v for k,v in vector.items()) / norm if norm else 0
            if score > best:
                best, label = score, intent
    return {'intent': label, 'similarity': round(best, 3)}


def predict(text, classes):
    query = features(text)
    known = {key: n for key, n in query.items()
             if any(key in c['weights'] for c in classes.values())}
    if not known:
        return {'intent': 'unknown'}
    scores = {}
    for label, c in classes.items():
        scores[label] = sum(n * (c['base'] + c['weights'].get(key, 0))
                            for key, n in known.items())
    best = max(scores.values())
    matches = [label for label, value in scores.items() if math.isclose(value, best)]
    return {'intent': matches[0] if len(matches) == 1 else 'unknown'}


def vision(path, model, labels):
    import numpy as np
    from PIL import Image, ImageOps
    from tflite_runtime.interpreter import Interpreter
    engine = Interpreter(model_path=model, num_threads=2)
    engine.allocate_tensors()
    inp = engine.get_input_details()[0]
    batch, height, width, channels = inp['shape']
    if (batch, channels) != (1, 3) or inp['dtype'] != np.uint8:
        raise ValueError('Expected batch-one RGB uint8 input')
    with Image.open(path) as image:
        rgb = ImageOps.fit(ImageOps.exif_transpose(image).convert('RGB'), (width, height))
        engine.set_tensor(inp['index'], np.asarray(rgb)[None])
    engine.invoke()
    scores = engine.get_tensor(engine.get_output_details()[0]['index'])
    names = Path(labels).read_text().splitlines()
    if scores.shape != (1, len(names)):
        raise ValueError('Need one label per classifier output, including background if present')
    return names[int(scores.argmax())]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['command', 'chat', 'image', 'complete', 'hardware', 'benchmark', 'interactive', 'camera'])
    parser.add_argument('input', nargs='?', help='text or image path')
    parser.add_argument('--model')
    parser.add_argument('--labels', default='labels.txt')
    parser.add_argument('--policy', help='optional chat system prompt file')
    parser.add_argument('--memory', type=Path, help='chat SQLite file')
    parser.add_argument('--session', default='default')
    parser.add_argument('--length', type=int, default=120)
    parser.add_argument('--temperature', type=float, default=.65)
    parser.add_argument('--top-k', type=int, default=0)
    parser.add_argument('--top-p', type=float, default=1.)
    parser.add_argument('--listen', type=Path, help='Vosk model directory instead of typed input')
    parser.add_argument('--seconds', type=int, choices=range(1,31), default=5)
    parser.add_argument('--speak', action='store_true')
    parser.add_argument('--native', action='store_true', help='use C++ int8 projections for tiny models')
    args = parser.parse_args()
    from devices import speak
    if args.listen:
        if args.input or args.mode not in ('command','chat','complete'):
            parser.error('Use --listen instead of input with command, chat or complete')
        from devices import listen
        args.input = listen(args.listen, args.seconds)
    sampling = dict(temperature=args.temperature, top_k=args.top_k, top_p=args.top_p)
    if args.length < 1:
        parser.error('length must be positive')
    if args.mode == 'hardware':
        from hardware import report
        print(json.dumps(report(), indent=2))
        return
    if args.mode not in ('interactive','camera') and not args.input:
        parser.error('input required')
    if args.memory and args.mode != 'chat':
        parser.error('--memory is only available for chat')
    start = perf_counter()
    if args.mode == 'command':
        data = Path(args.model) if args.model else Path(__file__).with_name('commands.json')
        model = json.loads(data.read_text())
        if model.get('format') == 'intent-v1':
            result = predict(args.input, model['classes'])
        else:
            result = classify(args.input, model)
        print(json.dumps(result))
        if args.speak:
            speak(result['intent'])
    elif not args.model:
        parser.error('provide --model with a local model path')
    elif args.mode in ('complete', 'benchmark', 'interactive'):
        from tiny import Engine
        engine = Engine(args.model, native=args.native)
        ready = perf_counter()
        if args.mode == 'interactive':
            for line in sys.stdin:
                try:
                    print(engine.generate(line.rstrip('\n'), args.length, **sampling), flush=True)
                except ValueError as error:
                    print(error, file=sys.stderr)
        elif args.mode == 'benchmark':
            import resource
            engine.generate(args.input, args.length, temperature=0)
            elapsed = perf_counter() - ready
            print(json.dumps(dict(load_seconds=ready-start, generation_seconds=elapsed,
                                  tokens_per_second=engine.generated_tokens/elapsed,
                                  peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss), indent=2))
            return
        else:
            output = engine.generate(args.input, args.length, **sampling)
            print(output)
            if args.speak:
                speak(output[len(args.input):])
    elif args.mode in ('image', 'camera'):
        if args.mode == 'camera':
            from devices import capture
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as folder:
                path = Path(folder) / 'frame.jpg'
                capture(path)
                label = vision(path, args.model, args.labels)
        else:
            label = vision(args.input, args.model, args.labels)
        print(label)
        if args.speak:
            speak(label)
    else:
        from llama_cpp import Llama
        llm = Llama(model_path=args.model, n_ctx=1024, n_threads=3, verbose=False)
        from memory import history, messages
        recent = history(args.memory, args.session) if args.memory else []
        policy = Path(args.policy).read_text() if args.policy else ''
        prompt = messages(args.input, policy, recent, llm.tokenize, budget=max(0, llm.n_ctx() - 224))
        answer = []
        for chunk in llm.create_chat_completion(messages=prompt, stream=True, max_tokens=128, **sampling):
            piece = chunk['choices'][0]['delta'].get('content') or ''
            answer.append(piece)
            print(piece, end='', flush=True)
        print()
        if args.speak:
            speak(''.join(answer))
        if args.memory and any(answer):
            history(args.memory, args.session, append=(args.input, ''.join(answer)))
    print(f'Elapsed including model load: {perf_counter()-start:.3f}s', file=sys.stderr)


if __name__ == '__main__':
    main()
