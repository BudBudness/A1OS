#!/usr/bin/env python3
import getpass
import json
import urllib.request
import urllib.error

URL = "https://api.sunbird.ai/tasks/translate"

tests = {
    "Luganda": ("lug", "Good morning. Welcome to our school."),
    "Runyankole": ("nyn", "Good morning. Welcome to our school."),
    "Rukiga": ("cgg", "Good morning. Welcome to our school."),
    "Swahili": ("swa", "Good morning. Welcome to our school."),
}

token = getpass.getpass("Paste Sunbird API key (input hidden): ").strip()
if not token:
    raise SystemExit("No API key supplied.")

headers = {
    "Authorization": f"Bearer {token}",
    "Accept": "application/json",
    "Content-Type": "application/json",
}

print("\nSunbird translation API test")
print("============================")

for language, (code, phrase) in tests.items():
    payload = {
        "source_language": "eng",
        "target_language": code,
        "text": phrase,
    }

    request = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    print(f"\nTesting {language} ({code})...")

    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            result = json.loads(response.read().decode("utf-8"))
            print("HTTP:", response.status)
            print("Status:", result.get("status", "not supplied"))
            output = result.get("output", {})
            print("Translation:", output.get("translated_text", result))

    except urllib.error.HTTPError as error:
        print("HTTP ERROR:", error.code)
        print(error.read().decode("utf-8", errors="replace")[:1500])
    except Exception as error:
        print("ERROR:", str(error))

print("\nTest completed.")
