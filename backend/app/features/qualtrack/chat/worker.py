import traceback
import requests

from app.core.llm import CHAT_MODEL, tls_verify
from app.features.qualtrack.chat.index import ComplaintIndex

def complete(base_url, messages, max_tokens, structured=False, *, temperature=0.1, timeout=90):
    payload = {
        "model": CHAT_MODEL, "messages": messages,
        "max_tokens": max_tokens, "temperature": temperature,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if structured:
        payload["response_format"] = {"type": "json_object"}
    response = requests.post(base_url + "/chat/completions", json=payload, timeout=timeout, verify=tls_verify())
    response.raise_for_status()
    content = response.json()["choices"][0]["message"].get("content")
    return (content or "").strip()


def worker_main(connection, base_url):
    with connection:
        try:
            from functools import partial

            from app.features.qualtrack.chat import attachment_qa
            from app.features.qualtrack.chat.queries import AskQualtrack

            chatbot = AskQualtrack(base_url, ComplaintIndex())
            operations = {
                "ask": chatbot.ask,
                "review_attachment": partial(attachment_qa.review_attachment, chatbot),
                "prepare_attachments": partial(attachment_qa.prepare, chatbot),
                "answer_attachments": partial(attachment_qa.answer, chatbot),
            }
            connection.send(("ready", None))
        except Exception:
            traceback.print_exc()
            connection.send(("startup_error", "Could not initialize the QualTrack complaint index."))
            return
        while True:
            try:
                name, args, kwargs = connection.recv()
            except EOFError:
                return
            try:
                connection.send(("ok", operations[name](*args, **kwargs)))
            except ValueError as exc:
                connection.send(("ValueError", str(exc)))
            except Exception:
                traceback.print_exc()
                connection.send(("error", "Ask QualTrack could not complete the request. Try again or narrow your question."))
