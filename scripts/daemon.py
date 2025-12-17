import sys
import os
import time
import subprocess
import threading
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from colorama import Fore, Style, init

init(autoreset=True)

WATCHED_FOLDERS = ["src"]


class ReloadHandler(FileSystemEventHandler):
    def __init__(self, run_cmd):
        self.run_cmd = run_cmd
        self.process = None
        self.wait_for_fix = False
        self.start_process()

    def start_process(self):
        if self.process:
            self.process.terminate()
            self.process.wait()

        print(f"{Fore.GREEN}> Запуск бота...{Style.RESET_ALL}")
        self.process = subprocess.Popen(
            self.run_cmd,
            stdout=None,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )

        threading.Thread(target=self._watch_process_output,
                         daemon=True).start()

    def _watch_process_output(self):
        _, stderr = self.process.communicate()

        if stderr:
            print(
                f"\n{Fore.YELLOW}{'='*50}\n"
                f"{Fore.RED}[ERROR]: \n{stderr}"
                f"\n{Fore.YELLOW}{'='*50}{Style.RESET_ALL}"
            )
            print(
                f"{Fore.YELLOW}[INFO]{Style.RESET_ALL} "
                f"Перезапуск приостановлен. "
                f"Ожидаю изменения файла..."
            )
            self.wait_for_fix = True

    def on_modified(self, event):
        if not event.src_path.endswith(".py"):
            return

        print(
            f"\n{Fore.YELLOW}[INFO]{Fore.RESET} "
            f"{Fore.GREEN}Изменён файл: {event.src_path}{Fore.RESET}"
        )

        if self.wait_for_fix:
            self.wait_for_fix = False
            print(
                f"{Fore.YELLOW}[INFO]{Style.RESET_ALL} Ошибка исправлена. Перезапуск...")

        self.start_process()

    def on_created(self, event):
        self.on_modified(event)


def daemon():
    run_command = [sys.executable, "-m", "src.main"]

    os.system('cls')

    event_handler = ReloadHandler(run_command)
    observer = Observer()

    for folder in WATCHED_FOLDERS:
        observer.schedule(event_handler, folder, recursive=True)

    observer.start()

    print(
        f"{Fore.YELLOW}[INFO]{Style.RESET_ALL} "
        f"Наблюдение за изменениями включено..."
    )

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print(
            f"\n{Fore.YELLOW}[INFO]{Style.RESET_ALL} Завершение daemon по Ctrl+C...")
    finally:
        if event_handler.process:
            event_handler.process.terminate()

        observer.stop()
        observer.join()

        print(f"{Fore.BLUE}[INFO]{Style.RESET_ALL} Daemon завершён.")


if __name__ == "__main__":
    daemon()
