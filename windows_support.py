"""Explicit Windows capability fallbacks; never emulate Linux isolation guarantees."""

class UnavailableJobs:
    """Reject jobs until a Windows watchdog and resource limits are implemented."""
    def __init__(self, **kwargs):
        pass

    def _unavailable(self, *args, **kwargs):
        raise ValueError('Background imports, model setup, indexing and evaluation are not supported on Windows yet; existing data was not changed.')

    start = start_evaluation = start_comparison = start_embeddings = start_index = start_chat_model = get = _unavailable
