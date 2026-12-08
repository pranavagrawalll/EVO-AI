
from src.automation.mac_controller import MacController


controller = MacController()

print("\n--- EVO AI AUTOMATION TEST ---")

print("\n1. Opening Safari:")
print(controller.open_app("safari"))

print("\n2. Opening Notes:")
print(controller.open_app("notes"))

print("\n3. Opening Downloads:")
print(controller.open_folder("~/Downloads"))

print("\n4. Opening a website:")
print(controller.open_website("https://www.wikipedia.org"))

print("\n5. Checking screen size:")
print(controller.get_screen_size())

print("\n--- TEST COMPLETED ---")
