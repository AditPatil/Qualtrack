import traceback
from functools import partial
from app.shared.vision.question_answering import ask_image


def worker_main(connection, base_url):
    with connection:
        connection.send(("ready", None))
        while True:
            try:
                name, args, kwargs = connection.recv()
            except EOFError:
                return
            try:
                if name != "ask_image":
                    raise ValueError("Unsupported vision operation")
                connection.send(("ok", ask_image(base_url, *args, **kwargs)))
            except Exception:
                traceback.print_exc()
                connection.send(("error", "The vision model could not read the attachment image."))
