import os

from aistemsplitter import AIStemSplitter


def main() -> None:
    api_key = os.environ.get("AISTEMSPLITTER_API_KEY")
    if not api_key:
        print("Set AISTEMSPLITTER_API_KEY to run the AIStemSplitter smoke example.")
        return

    credits = AIStemSplitter(api_key).get_credits()
    print(f"AIStemSplitter credits: {credits['balance']} {credits['unit']}")


if __name__ == "__main__":
    main()
