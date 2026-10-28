"""One worker, one replaceable pending job, and one bounded result slot."""

from threading import Condition, Thread

from agent_pkg.subtitle_logic.dialogue import validate_wording


class WordingWorker:
    def __init__(self, model):
        self._model = model
        self._condition = Condition()
        self._pending = None
        self._result = None
        self._closed = False
        self._thread = Thread(target=self._run, name='subtitle-wording', daemon=True)
        self._thread.start()

    def submit(self, job):
        with self._condition:
            if not self._closed:
                self._pending = job
                self._condition.notify()

    def invalidate(self):
        with self._condition:
            self._pending = None
            self._result = None

    def take(self):
        with self._condition:
            result, self._result = self._result, None
            return result

    def _run(self):
        try:
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: self._closed or self._pending is not None)
                    if self._closed:
                        return
                    job, self._pending = self._pending, None
                try:
                    text = validate_wording(job, self._model.complete(job))
                except Exception:
                    text = None
                with self._condition:
                    if not self._closed:
                        self._result = (job.event, text)
        finally:
            try:
                self._model.close()
            except Exception:
                pass

    def close(self):
        with self._condition:
            self._closed = True
            self._pending = None
            self._result = None
            self._condition.notify()
        self._thread.join()
