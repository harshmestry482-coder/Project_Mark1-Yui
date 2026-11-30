"""Run once after an upgrade: downloads the models, tests speed and sets up web search."""
import getpass

import ollama

import config
import tools
from memory import data_folder


def download(name):
    print(f"\nDownloading {name} ...")
    shown = ""
    for step in ollama.pull(name, stream=True):
        total, done = step.get("total"), step.get("completed")
        text = f"{step.get('status')} {done * 100 // total}%" if total and done else step.get("status")
        if text != shown:
            print(f"\r{text:<70}", end="", flush=True)
            shown = text
    print()


def speed_test():
    print("\nTesting speed...")
    answer = ollama.chat(model=config.MODEL, think=False, options={"num_ctx": config.CONTEXT},
                         messages=[{"role": "user", "content": "Say hello in two sentences."}])
    if answer.get("eval_duration"):
        print(f"Speed: {answer['eval_count'] / (answer['eval_duration'] / 1e9):.0f} tokens per second")
    for model in ollama.ps()["models"]:
        if model.get("size"):
            share = 100 * (model.get("size_vram") or 0) // model["size"]
            print(f"{model.get('model')}: {share}% on the graphics card")
            if share < 90:
                print('Part of it runs on the CPU. For faster replies set MODEL = "qwen3.5:4b" '
                      "in config.py and run this again.")


def web_setup():
    if not tools.api_key():
        print("\nWeb search needs a free key: sign in at ollama.com, then open ollama.com/settings/keys")
        key = getpass.getpass("Paste the key here (it stays hidden), or press Enter to skip: ").strip()
        if not key:
            return
        (data_folder() / "ollama_key.txt").write_text(key, encoding="utf-8")
    try:
        tools.web_request("web_search", {"query": "Ollama", "max_results": 1})
        print("Web search works.")
    except Exception as error:
        print(f"Web search failed: {error}. To enter the key again, delete data/ollama_key.txt")


if __name__ == "__main__":
    download(config.MODEL)
    download(config.EMBED_MODEL)
    speed_test()
    web_setup()
    print("\nSetup finished. So I only listen to you, now run: python enroll_voice.py")
