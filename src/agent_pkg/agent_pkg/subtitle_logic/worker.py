"""One worker, one replaceable pending job, and one bounded result slot."""

from threading import Condition, Thread
import logging

from agent_pkg.subtitle_logic.dialogue import validate_wording

LOGGER = logging.getLogger(__name__)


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
                    raw = self._model.complete(job)
                    text = validate_wording(job, raw)
                    if text is None:
                        reason = 'empty_response' if raw is None or isinstance(raw, str) and not raw.strip() else 'validation_rejected'
                        LOGGER.warning('Subtitle wording fallback request_id=%s reason=%s', job.event.request_id, reason)
                except Exception as exc:
                    LOGGER.warning('Subtitle wording fallback request_id=%s reason=provider_error type=%s', job.event.request_id, type(exc).__name__)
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
