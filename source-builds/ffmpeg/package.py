name = "ffmpeg"
version = "7.1.6"
description = "FFmpeg built from pinned official source under LGPL-2.1-or-later"
tools = ["ffmpeg", "ffprobe"]
variants = [
    ["platform-windows", "arch-x86_64"],
]


def commands():
    env.PATH.prepend("{root}/payload/bin")
