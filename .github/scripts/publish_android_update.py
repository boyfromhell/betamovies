import hashlib
import json
import os
import re
import subprocess
from pathlib import Path


def validate_payload(directory, repository):
    manifest = json.loads((directory / "latest.json").read_text())
    version = manifest.get("versionName", "")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        raise ValueError("Invalid Android version")
    if manifest.get("applicationId") != "ro.gametrack.betamovies":
        raise ValueError("Unexpected Android application ID")
    for key in ("versionCode", "minSdk", "size"):
        if type(manifest.get(key)) is not int or manifest[key] < 1:
            raise ValueError(f"Invalid {key}")
    filename = f"BetaMovies-{version}.apk"
    url = f"https://github.com/{repository}/releases/download/android-latest/{filename}"
    if manifest.get("apkUrl") != url:
        raise ValueError("Update APK URL does not match the publication target")
    apk = directory / filename
    if manifest["size"] > 64 * 1024 * 1024 or not apk.is_file() or apk.stat().st_size != manifest["size"]:
        raise ValueError("Update APK size does not match its manifest")
    with apk.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    if manifest.get("sha256") != checksum:
        raise ValueError("Update APK SHA-256 does not match its manifest")
    return manifest, apk


def gh(*arguments):
    return subprocess.check_output(["gh", *arguments], text=True)


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    directory = Path(".github/android-update")
    manifest, apk = validate_payload(directory, repository)
    sdk = Path(os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk"))
    signers = sorted(sdk.glob("build-tools/*/apksigner"))
    if not signers:
        raise RuntimeError("Android APK signature verification tool is unavailable")
    subprocess.run([str(signers[-1]), "verify", str(apk)], check=True)
    aapt = signers[-1].with_name("aapt")
    metadata = subprocess.check_output([str(aapt), "dump", "badging", str(apk)], text=True)
    package = metadata.splitlines()[0]
    for expected in (
        "name='ro.gametrack.betamovies'",
        f"versionCode='{manifest['versionCode']}'",
        f"versionName='{manifest['versionName']}'",
    ):
        if expected not in package:
            raise ValueError("Signed APK metadata does not match its update manifest")

    tag = "android-latest"
    title = f"Beta Movies Android {manifest['versionName']}"
    # Listing releases distinguishes an absent release from authentication or network failures.
    releases = json.loads(gh("api", f"repos/{repository}/releases?per_page=100"))
    existing = next((release for release in releases if release["tag_name"] == tag), None)
    if existing:
        if existing.get("immutable"):
            raise RuntimeError("The Android update channel must allow replacing latest.json")
        previous = gh("api", existing["assets_url"])
        assets = json.loads(previous)
        if any(asset["name"] == "latest.json" for asset in assets):
            published = json.loads(gh("release", "download", tag, "--pattern", "latest.json", "--output", "-", "--repo", repository))
            if published["versionCode"] > manifest["versionCode"]:
                raise ValueError("Refusing to publish an older Android update")
        current = next((asset for asset in assets if asset["name"] == apk.name), None)
        if current:
            digest = current.get("digest")
            if digest != f"sha256:{manifest['sha256']}":
                raise ValueError("This Android version already exists with different APK content")
        else:
            gh("release", "upload", tag, str(apk), "--repo", repository)
        # Make the APK available before changing the manifest used by installed apps.
        gh("release", "upload", tag, str(directory / "latest.json"), "--clobber", "--repo", repository)
        gh("release", "edit", tag, "--title", title, "--draft=false", "--repo", repository)
    else:
        gh("release", "create", tag, str(apk), str(directory / "latest.json"),
           "--repo", repository, "--target", os.environ["GITHUB_SHA"],
           "--title", title, "--notes", "Android app updates. The app validates the APK checksum and signing certificate before installation.")
    print(f"Published Android {manifest['versionName']}: {manifest['apkUrl']}")


if __name__ == "__main__":
    main()
