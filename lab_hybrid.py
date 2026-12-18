"""Score the complete assistant separately from the model-only suite."""
import argparse
from time import perf_counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from assistant import Assistant
from memory import history
from worker import Worker


def run(path, cases):
    with TemporaryDirectory() as folder:
        bot=Assistant(dict(models={'Generated':str(path)},profiles={'Default':''},index=False),Path(folder)/'test.db')
        results=[]
        try:
            for i,case in enumerate(cases):
                for pair in case.get('history',[]):
                    history(bot.db,str(i),append=pair)
                start=perf_counter()
                route,answer=bot.ask(case['prompt'],str(i),'Generated','Default')
                results.append(dict(seconds=perf_counter()-start,prompt=case['prompt'],route=route,response=answer,passed=answer.strip() in case['accept']))
        finally:
            if isinstance(bot.engine,Worker):
                bot.engine.close()
    return dict(model=path.name,passed=sum(r['passed'] for r in results),total=len(results),results=results)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model',type=Path)
    args=parser.parse_args()
    cases=[json.loads(line) for line in Path('evaluation.jsonl').read_text().splitlines() if line]
    print(json.dumps(run(args.model,cases),indent=2))
