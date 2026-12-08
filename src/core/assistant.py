
from src.core.config import APP_NAME, APP_VERSION


class EvoAssistant:

    def __init__(self):
        self.name = APP_NAME
        self.version = APP_VERSION
        self.is_running = True

    def start(self):
        print("=" * 40)
        print(f"Welcome to {self.name}")
        print(f"Version: {self.version}")
        print("=" * 40)
        print("Assistant initialized successfully.")
        print("Type 'exit' to close EVO AI.")

    def stop(self):
        self.is_running = False
        print("EVO AI shutting down...")
