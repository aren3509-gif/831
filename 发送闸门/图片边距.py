"""图片四边留白检查（数学二教训 D1：手机把宽图左右边裁掉）。标准库解 PNG，查四边带内是否有与底色明显不同的像素。"""
import zlib, struct, sys
from pathlib import Path

def decode(data):
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    pos, idat, ihdr, plte = 8, b'', None, None
    while pos < len(data):
        n, = struct.unpack('>I', data[pos:pos+4]); kind = data[pos+4:pos+8]; body = data[pos+8:pos+8+n]; pos += 12+n
        if kind == b'IHDR': ihdr = struct.unpack('>IIBBBBB', body)
        elif kind == b'IDAT': idat += body
        elif kind == b'PLTE': plte = body
        elif kind == b'IEND': break
    w, h, depth, color, _, _, interlace = ihdr
    if depth != 8 or interlace: return None
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    raw = zlib.decompress(idat); stride = w*ch; rows = []; prev = bytearray(stride); i = 0
    for _ in range(h):
        f = raw[i]; line = bytearray(raw[i+1:i+1+stride]); i += 1+stride
        for x in range(stride):
            a = line[x-ch] if x >= ch else 0; b = prev[x]; c = prev[x-ch] if x >= ch else 0
            if f == 1: line[x] = (line[x]+a) & 255
            elif f == 2: line[x] = (line[x]+b) & 255
            elif f == 3: line[x] = (line[x]+(a+b)//2) & 255
            elif f == 4:
                p = a+b-c; pa, pb, pc = abs(p-a), abs(p-b), abs(p-c)
                line[x] = (line[x]+(a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(bytes(line)); prev = line
    def px(x, y):
        r = rows[y][x*ch:(x+1)*ch]
        if color == 3: j = r[0]*3; return tuple(plte[j:j+3]) + (255,)
        if ch == 1: return (r[0],)*3 + (255,)
        if ch == 2: return (r[0],)*3 + (r[1],)
        if ch == 3: return tuple(r) + (255,)
        return tuple(r)
    return w, h, px

def edge_ink(data, band=None):
    d = decode(data)
    if d is None: return None
    w, h, px = d
    bg = px(0, 0)
    band = band or max(4, min(w, h)//50)
    def ink(p):
        if p[3] < 16 and bg[3] < 16: return False
        return max(abs(p[k]-bg[k]) for k in range(3)) > 40
    out = {}
    for side, coords in (('左', ((x, y) for x in range(band) for y in range(h))), ('右', ((x, y) for x in range(w-band, w) for y in range(h))),
                         ('上', ((x, y) for y in range(band) for x in range(w))), ('下', ((x, y) for y in range(h-band, h) for x in range(w)))):
        out[side] = sum(1 for x, y in coords if ink(px(x, y)))
    return w, h, band, out

def problems(data, name=''):
    r = edge_ink(data)
    if r is None:
        return []
    w, h, band, ink = r
    sides = [s for s, n in ink.items() if n]
    return ['%s 四边留白不足（%s边 %d 像素带内有图形），手机上可能被裁' % (name, '、'.join(sides), band)] if sides else []


def encode_rgba(w, h, rows):
    """无损写 8 位 RGBA PNG（过滤 0、zlib 9 级），同输入总得同字节。"""
    raw = b''.join(b'\x00' + bytes(r) for r in rows)
    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def side_ink(data):
    r = edge_ink(data)
    if r is None:
        return None
    return [s for s in ('左', '右') if r[3][s]]


def padded(data):
    """左右边带有图形时，四周加底色留白（左右各 max(24, 宽的4%)，上下各 max(12, 高的2%)）；原像素逐点保留。"""
    d = decode(data)
    if d is None:
        return None
    w, h, px = d
    if not side_ink(data):
        return None
    bg = px(0, 0)
    sx, sy = max(24, w * 4 // 100), max(12, h * 2 // 100)
    W, H = w + 2 * sx, h + 2 * sy
    blank = bytes(bg) * W
    rows = [bytearray(blank) for _ in range(H)]
    for y in range(h):
        line = rows[y + sy]
        for x in range(w):
            line[(x + sx) * 4:(x + sx + 1) * 4] = bytes(px(x, y))
    return encode_rgba(W, H, rows), (sx, sy)


def preserved(original, copy, offset):
    a, b = decode(original), decode(copy)
    if a is None or b is None:
        return False
    w, h, pa = a
    W, H, pb = b
    sx, sy = offset
    if (W, H) != (w + 2 * sx, h + 2 * sy):
        return False
    return all(pa(x, y) == pb(x + sx, y + sy) for y in range(h) for x in range(w))


if __name__ == '__main__':
    for f in sys.argv[1:]:
        print(f, edge_ink(Path(f).read_bytes()))
