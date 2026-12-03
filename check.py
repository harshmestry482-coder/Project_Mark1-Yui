"""Finds out what is failing on your PC. Close her first, then run: python check.py"""
import ollama

import config
import pc
import settings
from memory import data_folder


def step(title, work):
    print(f"\n== {title}")
    try:
        work()
    except Exception as error:
        print(f"FAILED: {type(error).__name__}: {error}")


def apps():
    found = pc.installed_apps()
    print(f"{len(found)} apps found")
    for wanted in ("notepad", "calculator", "chrome", "edge", "settings", "file explorer", "vs code"):
        name, other = pc.find_app(wanted)
        print(f"  {wanted:15} -> {name or 'NOT FOUND ' + str(other)}")


picture = []


def screen():
    picture.append(pc.screenshot())
    path = data_folder() / "check_screen.jpg"
    path.write_bytes(picture[0])
    print(f"Saved {path} - open it and check that it shows your screen. Delete it afterwards.")


def vision():
    abilities = list(ollama.show(config.MODEL).capabilities or [])
    print(f"{config.MODEL} can do: {', '.join(abilities)}")
    if "vision" not in abilities:
        print("FAILED: this model can't see pictures.")
    if picture:
        print("Asking the model to look (this can take a while)...")
        answer = ollama.chat(model=config.MODEL, think=False, options={"num_ctx": config.CONTEXT},
                             messages=[{"role": "user", "images": picture,
                                        "content": "In two sentences, what is on this screen?"}])
        print(answer["message"]["content"])


def browser_test():
    import browser
    print(browser.shared.open("https://example.com")[:300])
    browser.shared.close()


if __name__ == "__main__":
    settings.load()
    step("Apps", apps)
    step("Screen picture", screen)
    step("Screen vision", vision)
    step("Her browser", browser_test)
