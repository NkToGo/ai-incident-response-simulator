"""Rebuild the checkout facts from a local copy of the OpenTelemetry demo."""

import argparse
import hashlib
import json
import re
from pathlib import Path


REVISION = "a099e92e31106ccd7466378655365bcafbfd5ccf"
SOURCE = Path(__file__).resolve().parents[1] / "cases/checkout/source.json"
SHA256 = {
    ".env": "920920fe4f67665257060a6a39c7b03cf8647a6499de5cb2f6b81fa35cd48b46",
    "compose.yaml": "4c3cf59c0f348c116419cd8c03e0e3c57ec65985fde16c5415d606b87ba4f10a",
    "src/checkout/main.go": "115180446c8226bf3e60713bc7198d86a4236d1350e95a92282398180ee15c44",
    "src/payment/charge.js": "4fa181f360c0454df7a7f49cbecfa68d89a75906e9e76bf800d7062356aa58ec",
    "src/flagd/demo.flagd.json": "15416e2c818eb5b44cea168957b9a7a1a20c48323c5b2014e96ec91b676511d6",
    "src/postgresql/init.sql": "798b032626c9846b4140e8b2cf9a51c9207fb2c7f6bf2b04bf30ec1eefb98c2f",
}


def read_pinned(root, name):
    # Git can check these text files out with CRLF on Windows.
    data = (root / name).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != SHA256[name]:
        raise ValueError(f"{name} differs from the pinned file. Check the revision and local edits.")
    return data.decode("utf-8")


def capture(text, pattern):
    matches = re.findall(pattern, text, re.MULTILINE)
    if len(matches) != 1:
        raise ValueError(f"Expected one match for {pattern!r}, found {len(matches)}")
    return matches[0]


def extract(root):
    env = read_pinned(root, ".env")
    checkout = read_pinned(root, "src/checkout/main.go")
    charge = read_pinned(root, "src/payment/charge.js")
    flags = json.loads(read_pinned(root, "src/flagd/demo.flagd.json"))["flags"]
    port = capture(env, r"^PAYMENT_PORT=(\d+)$")
    target = capture(env, r"^PAYMENT_ADDR=(.+)$").replace("${PAYMENT_PORT}", port)
    start = checkout.index("txID, err := cs.chargeCard(")
    failure = checkout[start:checkout.index('span.AddEvent("charged"', start)]
    return {
        "revision": REVISION,
        "configured_address": target,
        "logged_field": capture(failure, r'slog\.String\("([^"]+)", cs\.paymentSvcAddr\)'),
        "checkout_failure": capture(failure, r'logger\.ErrorContext\(ctx, "([^"]+): "'),
        "paymentUnreachable": {
            "default": flags["paymentUnreachable"]["defaultVariant"],
            "alternate_address": capture(checkout, r'badAddress := "([^"]+)"'),
        },
        "paymentFailure": {
            "default": flags["paymentFailure"]["defaultVariant"],
            "error": capture(charge, r"Payment request failed\. ([^.]+)\."),
        },
    }


def verify(root):
    actual = extract(root)
    if actual != json.loads(SOURCE.read_text(encoding="utf-8")):
        raise ValueError("The published checkout facts differ from the source.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Local OpenTelemetry demo directory")
    args = parser.parse_args()
    try:
        verify(args.source)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("Verified four pinned files and all checkout facts.")


if __name__ == "__main__":
    main()
