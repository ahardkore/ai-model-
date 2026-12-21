"""Keep Grove's Windows Ollama runtime within a kill-on-close job."""
import sys
from windows_job import wait_for_authorization


def main():
    wait_for_authorization()
    import windows_ollama
    import time
    proc = windows_ollama.serve_child(sys.argv[1])
    if proc is not None:
        proc.wait()
    else:
        # Another runtime won the race. The owner retains this worker until it
        # notices the service has gone away or the dashboard exits.
        while windows_ollama.healthy():
            time.sleep(1)


if __name__ == '__main__':
    main()
