import traceback
from pathlib import Path

import Vision
from Foundation import NSURL


class ScreenReader:
    """Capture screen contents and extract text locally with Apple Vision OCR."""

    def __init__(self, controller):
        self.controller = controller

    def read_screen(self):
        """Take a local screenshot and run Apple Vision text recognition."""
        screenshot_result = self.controller.take_screenshot()

        if not screenshot_result["success"]:
            message = screenshot_result.get("message", "Screenshot failed.")
            if "screencapture" in message:
                message = (
                    f"{message} Check System Settings > Privacy & Security > "
                    "Screen Recording for the app running EVO."
                )
            return {"success": False, "message": message}

        image_path = Path(screenshot_result["path"])

        try:
            from PIL import Image

            with Image.open(image_path) as image:
                screen_width, screen_height = image.size

            image_url = NSURL.fileURLWithPath_(str(image_path))

            # Initialize Apple's local Vision OCR engine.
            request = Vision.VNRecognizeTextRequest.alloc().init()

            # 1 = accurate recognition.
            request.setRecognitionLevel_(1)

            # Avoid passing a Python dictionary as Objective-C options.
            handler = (
                Vision.VNImageRequestHandler
                .alloc()
                .initWithURL_options_(image_url, None)
            )

            success, error = handler.performRequests_error_(
                [request],
                None,
            )

            if not success:
                return {
                    "success": False,
                    "message": f"Vision OCR failed: {error}",
                }

            observations = request.results() or []
            detected_items = []

            for observation in observations:
                candidates = observation.topCandidates_(1)
                if not candidates:
                    continue

                text = candidates[0].string()
                box = observation.boundingBox()

                x = round(box.origin.x * screen_width)
                y = round(
                    (1 - box.origin.y - box.size.height) * screen_height
                )
                width = round(box.size.width * screen_width)
                height = round(box.size.height * screen_height)

                detected_items.append(
                    {
                        "text": text,
                        "position": {
                            "x": x,
                            "y": y,
                            "width": width,
                            "height": height,
                        },
                    }
                )

            return {
                "success": True,
                "message": "Screen analyzed locally.",
                "screen_size": {
                    "width": screen_width,
                    "height": screen_height,
                },
                "items": detected_items,
                "screenshot": str(image_path),
            }

        except Exception:
            return {
                "success": False,
                "message": traceback.format_exc(),
            }
