#!/usr/bin/env python3
"""Adapt the frozen Void build tree to FFmpeg 6.1.7 for x86_64 QA."""
import hashlib
from pathlib import Path
import shutil
import sys


def replace(text, old, new):
    if text.count(old) != 1:
        sys.exit(f"Unexpected recipe context {old!r}")
    return text.replace(old, new)


out = Path(sys.argv[1])
tree = out / "void-build-tree"
base = tree / "srcpkgs/ffmpeg6"
template = base / "template"
registry = tree / "common/shlibs"
if (hashlib.sha256(template.read_bytes()).hexdigest() !=
        "10e2303de18a9473f6c353cab9bc4b24f6cbbfad98b5397749efc57c96e54a63" or
        hashlib.sha256(registry.read_bytes()).hexdigest() !=
        "b0553f710da12274aaafbe572538faff68d794ba896097570cee7d60e7ed089a"):
    sys.exit("Unexpected Void build context")

text = replace(template.read_text(), "version=6.1.3\nrevision=4", "version=6.1.7\nrevision=1")
text = replace(text, "bc5f1e4a4d283a6492354684ee1124129c52293bcfc6a9169193539fbece3487",
               "bda602e66efa78163a8c6d3280b984f75e680d6fe4d521761fa8d72c816e2e08")
text = replace(text, "libsvt-av1-devel ", "libsvt-av1-devel libjxl-devel ")
text = replace(text, "--enable-libfontconfig ", "--enable-libfontconfig --enable-libjxl ")
text = replace(text, "install install-man\n", """install install-man
\tvlicense COPYING.GPLv3
\tvlicense LICENSE.md
\tvlicense CREDITS
\tvlicense "$FILESDIR/Juniper-changes"
""")
template.write_text(text)
(base / "files").mkdir()
shutil.copyfile(Path(__file__).with_name("Juniper-changes"), base / "files/Juniper-changes")

# These changes are already present in the signed FFmpeg release.
superseded = out / "superseded-patches"
superseded.mkdir()
for name in ("intel-media-driver-32bit.patch", "svt-av1-3.0.patch", "vulkan-gcc14.patch"):
    (base / "patches" / name).rename(superseded / name)

# Preserve the Void VA-API change. Update only its surrounding context.
patch = base / "patches/00002-lavc-vaapi_av1-Avoid-sending-the-same-slice-buffer-multiple-times.patch"
text = replace(patch.read_text(), "         av_frame_free(&ctx->ref_tab[i].frame);\n     }\n",
               "     for (int i = 0; i < FF_ARRAY_ELEMS(ctx->ref_tab); i++)\n"
               "         av_frame_free(&ctx->ref_tab[i].frame);\n")
text = replace(text, "const AVHWAccel ff_av1_vaapi_hwaccel", "const FFHWAccel ff_av1_vaapi_hwaccel")
patch.write_text(text)

# These are additional providers in the locked toolchain. Keep old mappings intact.
with registry.open("a") as stream:
    stream.write("""libSvtAv1Enc.so.4 libsvt-av1-4.0.1_1
libbluray.so.4 libbluray-1.5.0_1
libjxl.so.0.13 libjxl-0.13.0_1
libjxl_threads.so.0.13 libjxl-0.13.0_1
libtheoradec.so.2 libtheora-1.2.0_1
libtheoraenc.so.2 libtheora-1.2.0_1
libvpx.so.12 libvpx-1.16.0_1
libx264.so.165 x264-20250402.165_1
libx265.so.216 x265-4.2_1
""")
