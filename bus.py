"""Passes news from Yui's engine to whoever is watching (the app window)."""
listeners = []
current_state = None


def emit(kind, **data):
    for listener in listeners:
        listener({"type": kind, **data})


def state(name):
    """loading, idle, listening, thinking or speaking. Sent only when it changes."""
    global current_state
    if name != current_state:
        current_state = name
        emit("state", name=name)


def notice(text):
    print(f"\n({text})")
    emit("notice", text=text)
