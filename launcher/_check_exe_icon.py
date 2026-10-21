import struct, sys

d = open(sys.argv[1], "rb").read()
lfa = struct.unpack("<I", d[0x3C:0x40])[0]
coff = lfa + 4
nsec = struct.unpack("<H", d[coff + 2:coff + 4])[0]
opt = struct.unpack("<H", d[coff + 16:coff + 18])[0]
ss = coff + 20
secs = []
for i in range(nsec):
    o = ss + i * 40
    name = d[o:o + 8]
    va = struct.unpack("<I", d[o + 12:o + 16])[0]
    raw = struct.unpack("<I", d[o + 20:o + 24])[0]
    secs.append((name, va, raw))
rsrc = [s for s in secs if s[0].strip(b"\x00") == b".rsrc"]
if not rsrc:
    print("no .rsrc section"); sys.exit(1)
rsrc_va, rsrc_raw = rsrc[0][1], rsrc[0][2]
def r2o(rva):
    return rsrc_raw + (rva - rsrc_va)
def parse_dir(rva):
    off = r2o(rva)
    named = struct.unpack("<H", d[off + 12:off + 14])[0]
    ids = struct.unpack("<H", d[off + 14:off + 16])[0]
    ents = []
    base = off + 16
    for i in range(named + ids):
        eo = base + i * 8
        if i < named:
            ofs = struct.unpack("<I", d[eo + 4:eo + 8])[0]
        else:
            eid = struct.unpack("<H", d[eo:eo + 2])[0]
            ofs = struct.unpack("<I", d[eo + 4:eo + 8])[0]
            ents.append((eid, ofs))
    return ents
root = parse_dir(rsrc_va)
gid = None
for eid, ofs in root:
    if eid == 14:  # RT_GROUP_ICON
        gid = ofs & 0x7FFFFFFF
        break
if gid is None:
    print("no RT_GROUP_ICON"); sys.exit(1)
typ = parse_dir(gid)
icon_id, icon_ofs = typ[0]
icon_ofs &= 0x7FFFFFFF
lang = parse_dir(icon_ofs)
_, data_ofs = lang[0]
data_ofs &= 0x7FFFFFFF
doff = r2o(data_ofs)
size = struct.unpack("<I", d[doff + 4:doff + 8])[0]
rva_data = struct.unpack("<I", d[doff:doff + 4])[0]
raw_data = r2o(rva_data)
gd = d[raw_data:raw_data + size]
cnt = struct.unpack("<H", gd[4:6])[0]
frames = []
for i in range(cnt):
    eo = 6 + i * 14
    w = gd[eo]
    h = gd[eo + 1]
    frames.append((w if w != 0 else 256, h if h != 0 else 256))
print("EXE embedded icon frames:", frames)
