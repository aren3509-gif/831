"""图片四边留白检查（数学二教训 D1：手机把宽图左右边裁掉）。标准库解 PNG，查四边带内是否有与底色明显不同的像素。"""
import zlib, struct, sys
from pathlib import Path


class PNGError(ValueError):
    pass


def decode(data):
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise PNGError('PNG 签名无效')
    pos, idat, palette, transparency = 8, [], None, None
    closed_idat = ended = False
    while pos < len(data):
        if pos + 12 > len(data):
            raise PNGError('PNG 数据块截断')
        n, kind = struct.unpack_from('>I4s', data, pos)
        end = pos + 8 + n
        if n > 0x7fffffff or end + 4 > len(data):
            raise PNGError('PNG 数据块长度无效')
        if not kind.isalpha():
            raise PNGError('PNG 数据块名称无效')
        body = data[pos + 8:end]
        if zlib.crc32(kind + body) != struct.unpack_from('>I', data, end)[0]:
            raise PNGError('PNG 数据块 CRC 校验失败：' + repr(kind))
        if pos == 8:
            if kind != b'IHDR' or n != 13:
                raise PNGError('PNG 必须以合法的 IHDR 开始')
            w, h, depth, color, compression, filtering, interlace = struct.unpack('>IIBBBBB', body)
            if not (0 < w <= 0x7fffffff and 0 < h <= 0x7fffffff):
                raise PNGError('PNG 尺寸无效')
            channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
            if depth != 8 or color not in channels or compression or filtering or interlace:
                raise PNGError('仅支持非隔行的 8 位静态 PNG')
            ch = channels[color]
        elif kind == b'IDAT':
            if closed_idat or (color == 3 and palette is None):
                raise PNGError('PNG 图像数据或调色板顺序无效')
            idat.append(body)
        elif kind == b'PLTE':
            if palette is not None or transparency is not None or idat or color in (0, 4) or not (0 < n <= 768 and n % 3 == 0):
                raise PNGError('PNG 调色板无效')
            palette = [tuple(body[i:i + 3]) for i in range(0, n, 3)]
        elif kind == b'tRNS':
            if transparency is not None or idat:
                raise PNGError('PNG tRNS 重复或顺序无效')
            if color == 3 and palette is not None and 0 < n <= len(palette):
                transparency = body
            elif (color == 0 and n == 2) or (color == 2 and n == 6):
                transparency = struct.unpack('>' + 'H' * ch, body)
                if any(sample > 255 for sample in transparency):
                    raise PNGError('PNG tRNS 样本超出 8 位范围')
            else:
                raise PNGError('PNG tRNS 与颜色类型、调色板或长度不符')
        elif kind == b'IEND':
            if n or not idat or end + 4 != len(data):
                raise PNGError('PNG 图像数据或 IEND 无效')
            ended = True
            break
        elif kind in (b'acTL', b'fcTL', b'fdAT') or not (kind[0] & 32):
            raise PNGError('不支持的 PNG 数据块：' + repr(kind))
        if idat and kind != b'IDAT':
            closed_idat = True
        pos = end + 4
    if not ended:
        raise PNGError('PNG 缺少 IEND')
    stride = w * ch
    size = h * (stride + 1)
    stream = zlib.decompressobj()
    try:
        raw = stream.decompress(b''.join(idat), size + 1)
    except (OverflowError, zlib.error) as exc:
        raise PNGError('PNG 压缩流无效') from exc
    if len(raw) != size or not stream.eof or stream.unused_data:
        raise PNGError('PNG 压缩流未与图像尺寸精确匹配')
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(h):
        f = raw[i]
        line = raw[i + 1:i + 1 + stride]
        i += 1 + stride
        if f > 4:
            raise PNGError('PNG 行过滤器无效')
        if f:
            line = bytearray(line)
            for x in range(stride):
                a = line[x-ch] if x >= ch else 0
                b = prev[x]
                if f == 1:
                    predictor = a
                elif f == 2:
                    predictor = b
                elif f == 3:
                    predictor = (a + b) // 2
                else:
                    c = prev[x-ch] if x >= ch else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    predictor = a if pa <= pb and pa <= pc else b if pb <= pc else c
                line[x] = (line[x] + predictor) & 255
        if color == 3 and max(line) >= len(palette):
            raise PNGError('PNG 像素指向不存在的调色板项')
        rows.append(bytes(line))
        prev = line
    if color == 3:
        alpha = transparency or b''
        palette = [entry + (alpha[i] if i < len(alpha) else 255,) for i, entry in enumerate(palette)]

    def px(x, y):
        r = tuple(rows[y][x*ch:(x+1)*ch])
        if color == 3:
            return palette[r[0]]
        if color == 0:
            return r * 3 + (0 if r == transparency else 255,)
        if color == 4:
            return (r[0],) * 3 + (r[1],)
        if color == 2:
            return r + (0 if r == transparency else 255,)
        return r
    return w, h, px


def edge_ink(data, band=None):
    return _edge_ink(decode(data), band)


def _edge_ink(decoded, band=None):
    w, h, px = decoded
    bg = px(0, 0)
    band = min(w, h, band or max(4, min(w, h)//50))
    def ink(p):
        if p[3] < 16 and bg[3] < 16: return False
        return max(abs(a - b) for a, b in zip(p, bg)) > 40
    out = {}
    for side, coords in (('左', ((x, y) for x in range(band) for y in range(h))), ('右', ((x, y) for x in range(w-band, w) for y in range(h))),
                         ('上', ((x, y) for y in range(band) for x in range(w))), ('下', ((x, y) for y in range(h-band, h) for x in range(w)))):
        out[side] = sum(1 for x, y in coords if ink(px(x, y)))
    return w, h, band, out

def problems(data, name=''):
    w, h, band, ink = edge_ink(data)
    sides = [s for s, n in ink.items() if n]
    return ['%s 四边留白不足（%s边 %d 像素带内有图形），手机上可能被裁' % (name, '、'.join(sides), band)] if sides else []


def encode_rgba(w, h, rows):
    """无损写 8 位 RGBA PNG（过滤 0、zlib 9 级）。不同压缩器可生成不同的 IDAT 字节。"""
    raw = b''.join(b'\x00' + bytes(r) for r in rows)
    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def same_padded_png(stored, generated):
    """只容许单个 IDAT 的压缩编码不同，逐行字节、尺寸和其余 PNG 结构须完全相同。"""
    if stored == generated:
        return True
    # 本生成器使用 8 字节签名、25 字节 IHDR、一个 IDAT 和 12 字节 IEND。
    size = len(stored) - 57
    if (size < 0 or stored[:33] != generated[:33] or stored[-12:] != generated[-12:]
            or stored[33:41] != struct.pack('>I', size) + b'IDAT'
            or stored[-16:-12] != struct.pack('>I', zlib.crc32(stored[37:-16]) & 0xffffffff)):
        return False
    expected = zlib.decompress(generated[41:-16])
    stream = zlib.decompressobj()
    try:
        return (stream.decompress(stored[41:-16], len(expected) + 1) == expected
                and stream.eof and not stream.unused_data)
    except zlib.error:
        return False


def side_ink(data):
    _, _, _, ink = edge_ink(data)
    return [s for s in ('左', '右') if ink[s]]


def padded(data):
    """左右边带有图形时，四周加底色留白（左右各 max(24, 宽的4%)，上下各 max(12, 高的2%)）；原像素逐点保留。"""
    decoded = decode(data)
    w, h, px = decoded
    _, _, _, ink = _edge_ink(decoded)
    if not (ink['左'] or ink['右']):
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
    w, h, pa = decode(original)
    W, H, pb = decode(copy)
    sx, sy = offset
    if (W, H) != (w + 2 * sx, h + 2 * sy):
        return False
    return all(pa(x, y) == pb(x + sx, y + sy) for y in range(h) for x in range(w))


if __name__ == '__main__':
    for f in sys.argv[1:]:
        print(f, edge_ink(Path(f).read_bytes()))
