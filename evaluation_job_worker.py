"""Run model evaluation outside the dashboard process."""
import json
from pathlib import Path
import resource
import sys
from cpu_policy import configure_cpu_threads, lower_background_priority


def main():
    configure_cpu_threads()
    lower_background_priority()
    model, suite, result = sys.argv[1:]
    cpu = 600
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    try:
        from lab import evaluate
        cases = [json.loads(line) for line in Path(suite).read_text(encoding='utf8').splitlines() if line.strip()]
        if not cases:
            raise ValueError('Evaluation suite is empty')
        response = {'report': evaluate(Path(model), cases)}
    except Exception as error:
        response = {'error': str(error) or type(error).__name__}
    Path(result).write_text(json.dumps(response), encoding='utf8')


if __name__ == '__main__':
    main()
