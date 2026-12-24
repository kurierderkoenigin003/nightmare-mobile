#!/usr/bin/env python3
"""Stage a verified engine artifact in a separate Nightmare Krea test APK.

Run only in the disposable 1.6.440 CI checkout, after stock prebuilt assets
have been fetched and verified by tools/fetch_prebuilt_assets.sh.
"""
from pathlib import Path
import hashlib
import re
import shutil
import struct
import sys
import zipfile

root = Path(__file__).resolve().parent.parent
artifact = Path(sys.argv[1]).resolve()
archive = artifact / "dit-engine-abi111.zip"
engine = artifact / "libdit_engine.so"
sha = lambda b: hashlib.sha256(b).hexdigest()
raw = engine.read_bytes()
if raw[:4] != b"\x7fELF" or len(raw) < 64 or struct.unpack_from("<H", raw, 18)[0] != 183:
    sys.exit("Engine is not an ARM64 ELF")
with zipfile.ZipFile(archive) as z:
    if z.namelist() != ["libdit_engine.so"] or z.read("libdit_engine.so") != raw:
        sys.exit("Engine ZIP and standalone library disagree")
zip_bytes = archive.read_bytes()
kt = root / "app/src/main/java/com/abrah/nightmare/DitEngine.kt"
gradle = root / "app/build.gradle.kts"
s = kt.read_text(encoding="utf-8")
g = gradle.read_text(encoding="utf-8")
def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected v1.6.440 source: {old[:80]}")
    return text.replace(old, new, 1)

s = once(s, '"https://github.com/AbrahamPaulJ/nightmare-mobile/releases/download/dit-engine-abi111-snapref190/dit-engine-abi111-snapref190.zip"', '"asset://krea-weight-test/dit-engine-abi111-krea191.zip"')
s = once(s, "private const val NPU_BYTES = 23_470_050L", f"private const val NPU_BYTES = {len(zip_bytes)}L")
s = once(s, 'private const val NPU_SHA256 = "84b020b6e0cb51df52eb362fe634ed2752b52877861532150b259eb905d35d7a"', f'private const val NPU_SHA256 = "{sha(zip_bytes)}"')
s = once(s, "private const val NPU_FILE_BYTES = 56_521_592L", f"private const val NPU_FILE_BYTES = {len(raw)}L")

# The original verified install path remains for the stock GPU variants; the
# test NPU archive comes only from this signed APK, then uses the same checks
# and atomic unpack. Never attempt to download a fake URL.
start = "        val failures = mutableListOf<String>()\n        for (src in sources(Prefs.downloadBase, v)) {"
end = '        if (failures.isNotEmpty()) throw IOException("$LABEL: no source answered. ${failures.joinToString("; ")}")'
a = s.index(start)
b = s.index(end, a) + len(end)
stock = "\n".join("    " + line if line else "" for line in s[a:b].splitlines())
s = s[:a] + '''        if (v.url == NPU_URL) {
            if (isCancelled()) throw ModelInstaller.Cancelled()
            try {
                context.assets.open("krea-test/dit-engine-abi111-krea191.zip").use { input ->
                    zip.outputStream().use { output -> input.copyTo(output, 1 shl 16) }
                }
                if (isCancelled()) throw ModelInstaller.Cancelled()
                onProgress(ModelInstaller.Progress("verifying", 0, 0))
                if (zip.length() != v.bytes || sha256(zip) != v.sha256) {
                    throw IOException("$LABEL: bundled Krea test engine failed integrity verification")
                }
            } catch (e: Exception) {
                zip.delete()
                throw e
            }
        } else {
''' + stock + "\n        }" + s[b:]

# Patch 191 does not touch ggml. Require the two skels needed by the default
# native build and this S26 trial. If the rebuilt files differ, retain their
# matching bytes and update their pins while keeping other stock architectures.
skel_dir = root / "app/src/main/assets/ditlibs"
skels = []
for arch in ("v79", "v81"):
    name = f"libggml-htp-{arch}.so"
    new = artifact / name
    data = new.read_bytes()
    if data[:4] != b"\x7fELF" or len(data) < 64:
        sys.exit(f"Invalid DSP ELF: {name}")
    old = skel_dir / name
    match = re.search(rf'"{re.escape(name)}" to "([0-9a-f]{{64}})"', s)
    if not match or sha(old.read_bytes()) != match[1]:
        sys.exit(f"Missing/unverified original DSP skel: {name}")
    new_hash = sha(data)
    s = once(s, match[0], f'"{name}" to "{new_hash}"')
    skels.append((new, old))
    print(f"{name}: {match[1]} -> {new_hash}")

g = once(g, 'applicationId = "com.abrah.nightmare"', 'applicationId = "com.abrah.nightmare.kreatest.mega"')
g = once(g, 'versionName = "1.6.440"', 'versionName = "1.6.440-krea191-mega1"')
strings = []
for f in (root / "app/src/main/res").glob("values*/strings.xml"):
    t = f.read_text(encoding="utf-8")
    if '<string name="app_name">Nightmare</string>' in t:
        strings.append((f, t.replace('<string name="app_name">Nightmare</string>', '<string name="app_name">Nightmare Zimi MegaLoader</string>')))
if not strings:
    sys.exit("No launcher label found")
# All checks above must succeed before modifying anything.
for new, old in skels:
    shutil.copyfile(new, old)
asset = root / "app/src/main/assets/krea-test/dit-engine-abi111-krea191.zip"
asset.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(archive, asset)
kt.write_text(s, encoding="utf-8")
gradle.write_text(g, encoding="utf-8")
for f, t in strings:
    f.write_text(t, encoding="utf-8")
print("Engine ZIP sha256:", sha(zip_bytes))
print("Engine raw sha256:", sha(raw))
print("Prepared com.abrah.nightmare.kreatest.mega (1.6.440-krea191-mega1); NPU only.")
