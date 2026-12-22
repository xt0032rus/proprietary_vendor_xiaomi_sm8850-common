#!/usr/bin/env python3
"""Remove the launcher intent filter from a ViPER APK before Soong signs it.

Usage: remove_launcher.py original.apk output.apk
"""
import struct
import sys
import zipfile


def patch_manifest(data):
    u16 = lambda pos: struct.unpack_from("<H", data, pos)[0]
    u32 = lambda pos: struct.unpack_from("<I", data, pos)[0]
    if u16(0) != 3 or u32(4) != len(data):
        raise ValueError("Invalid binary XML")
    pool = 8
    if u16(pool) != 1:
        raise ValueError("Missing string pool")
    count, _, flags, start = struct.unpack_from("<IIII", data, pool + 8)
    offsets = pool + u16(pool + 2)
    strings = []
    for i in range(count):
        pos = pool + start + u32(offsets + 4 * i)
        if flags & 0x100:
            def length8(p):
                return (2, ((data[p] & 0x7f) << 8) | data[p + 1]) if data[p] & 0x80 else (1, data[p])
            n, _ = length8(pos)
            m, size = length8(pos + n)
            strings.append(data[pos + n + m:pos + n + m + size].decode("utf-8"))
        else:
            size = u16(pos)
            pos += 2
            if size & 0x8000:
                size = ((size & 0x7fff) << 16) | u16(pos)
                pos += 2
            strings.append(data[pos:pos + size * 2].decode("utf-16le"))
    pos = 8
    stack = []
    filters = []
    active = None
    while pos < len(data):
        kind, header, size = struct.unpack_from("<HHI", data, pos)
        if size < header or not size:
            raise ValueError("Invalid XML chunk")
        if kind == 0x102:
            name = strings[u32(pos + 20)]
            if name == "intent-filter" and stack and stack[-1] == "activity":
                active = {"start": pos, "launcher": False}
            elif active and name == "category":
                attr_start = u16(pos + 24)
                attr_size = u16(pos + 26)
                attr_count = u16(pos + 28)
                for i in range(attr_count):
                    attr = pos + 16 + attr_start + i * attr_size
                    key, raw = u32(attr + 4), u32(attr + 8)
                    if strings[key] == "name" and raw < len(strings) and strings[raw] == "android.intent.category.LAUNCHER":
                        active["launcher"] = True
            stack.append(name)
        elif kind == 0x103:
            name = strings[u32(pos + 20)]
            if not stack or stack.pop() != name:
                raise ValueError("Unbalanced XML")
            if name == "intent-filter" and active:
                if active["launcher"]:
                    filters.append((active["start"], pos + size))
                active = None
        pos += size
    if len(filters) != 1:
        raise ValueError(f"Expected one launcher filter, found {len(filters)}")
    begin, end = filters[0]
    result = bytearray(data[:begin] + data[end:])
    struct.pack_into("<I", result, 4, len(result))
    return result


def main():
    source, output = sys.argv[1:]
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(output, "w") as dst:
        for info in src.infolist():
            if info.filename.upper().startswith("META-INF/") and info.filename.upper().endswith((".RSA", ".DSA", ".EC", ".SF", "MANIFEST.MF")):
                continue
            data = src.read(info.filename)
            if info.filename == "AndroidManifest.xml":
                data = patch_manifest(data)
            dst.writestr(info, data)


if __name__ == "__main__":
    main()
