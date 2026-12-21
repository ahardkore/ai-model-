"""Start Grove's local Ollama and stop it if the owning process exits (Linux)."""
import os
import sys
from job_supervisor import worker_parent_death


def main():
    parent, executable, *args = sys.argv[1:]
    worker_parent_death(int(parent))
    os.execv(executable, [executable, *args])


if __name__ == '__main__':
    main()
