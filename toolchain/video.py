"""Turn a video of WinUAE (.avi) into an .mp4 that a browser can play, without other programs.

Picture and sound are not made again, only packed in another way, so nothing is lost. The picture must
be H.264 (the codec x264). The sound becomes FLAC, without making it smaller.
"""
import struct
from pathlib import Path


class NotPossible(Exception):
    pass


# --- Reading the .avi --------------------------------------------------------------------

def read_avi(data):
    """Return the streams: [kind, scale, rate, format, [pieces]]."""
    streams = []

    def walk(at, end):
        while at + 8 <= end:
            name, size = data[at:at + 4], struct.unpack_from('<I', data, at + 4)[0]
            if name in (b'RIFF', b'LIST'):
                walk(at + 12, min(end, at + 8 + size))
            elif name == b'strh':
                streams.append([data[at + 8:at + 12], *struct.unpack_from('<II', data, at + 28), b'', []])
            elif name == b'strf':
                streams[-1][3] = data[at + 8:at + 8 + size]
            elif name[:2].isdigit() and name[2:] in (b'db', b'dc', b'wb') and int(name[:2]) < len(streams):
                streams[int(name[:2])][4].append(data[at + 8:at + 8 + size])
            at += 8 + size + (size & 1)

    walk(0, len(data))
    return streams


def units(piece):
    """Split a piece of H.264 at its start codes (00 00 01)."""
    return [unit.rstrip(b'\0') for unit in piece.split(b'\0\0\1')[1:]]


def is_out_of_order(unit):
    """Look if this part of a picture needs a later picture (a B picture): then the times would be wrong."""
    bits, at = int.from_bytes(unit[1:9].ljust(8, b'\0'), 'big'), 63
    for _ in range(2):                             # two numbers; the second is the kind of picture
        zeros = 0
        while at >= 0 and not bits >> at & 1:
            zeros, at = zeros + 1, at - 1
        value = (bits >> max(0, at - zeros) & ((2 << zeros) - 1)) - 1
        at -= zeros + 1
    return value % 5 == 1


# --- Sound: FLAC -------------------------------------------------------------------------

def table(polynomial, bits):
    result, top = [], 1 << bits - 1
    for value in range(256):
        value <<= bits - 8
        for _ in range(8):
            value = (value << 1 ^ (polynomial if value & top else 0)) & (1 << bits) - 1
        result.append(value)
    return result


CRC8, CRC16 = table(0x07, 8), table(0x8005, 16)
BLOCK = 4096


def flac(sound, channels, rate):
    """Return (description of the stream, [(frame, number of samples)]) for 16 bit sound."""
    frames, width = [], 2 * channels
    for number, start in enumerate(range(0, len(sound) // width * width, BLOCK * width)):
        block = sound[start:start + BLOCK * width]
        block = block[:len(block) // width * width]
        count = len(block) // width
        head = bytes([0xFF, 0xF8, 0x70, channels - 1 << 4 | 8]) + chr(number).encode('utf-8', 'surrogatepass')
        head += struct.pack('>H', count - 1)
        check = 0
        for c in head:
            check = CRC8[check ^ c]
        frame = bytearray(head + bytes([check]))
        for channel in range(channels):
            part = bytearray(2 * count)
            part[0::2], part[1::2] = block[2 * channel + 1::width], block[2 * channel::width]
            frame += b'\x02' + part
        check = 0
        for c in frame:
            check = (check << 8 & 0xFFFF) ^ CRC16[check >> 8 ^ c]
        frames.append((bytes(frame) + struct.pack('>H', check), count))
    total = sum(count for _, count in frames)
    packed = rate << 44 | channels - 1 << 41 | 15 << 36 | total
    return struct.pack('>HH', BLOCK, BLOCK) + bytes(6) + packed.to_bytes(8, 'big') + bytes(16), frames


# --- Writing the .mp4 --------------------------------------------------------------------

def box(name, *parts):
    body = b''.join(parts)
    return struct.pack('>I', len(body) + 8) + name + body


def full(name, *parts, flags=0):
    return box(name, struct.pack('>I', flags), *parts)


MATRIX = struct.pack('>9I', 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


def track(number, kind, scale, entry, samples, places, width=0, height=0):
    """samples: [(data, time it lasts, can start here)]. places: where each of them is in the file."""
    total = sum(s[1] for s in samples)
    times = []
    for _, time, _ in samples:
        if times and times[-1][1] == time:
            times[-1][0] += 1
        else:
            times.append([1, time])
    starts = [i for i, s in enumerate(samples, 1) if s[2]]
    lists = [full(b'stsd', struct.pack('>I', 1), entry),
             full(b'stts', struct.pack('>I', len(times)), *(struct.pack('>II', *t) for t in times)),
             full(b'stsc', struct.pack('>IIII', 1, 1, 1, 1)),
             full(b'stsz', struct.pack('>II', 0, len(samples)), *(struct.pack('>I', len(s[0])) for s in samples)),
             full(b'stco', struct.pack('>I', len(places)), *(struct.pack('>I', p) for p in places))]
    if len(starts) < len(samples):
        lists.append(full(b'stss', struct.pack('>I', len(starts)), *(struct.pack('>I', s) for s in starts)))
    video = kind == b'vide'
    return box(b'trak',
               full(b'tkhd', struct.pack('>IIIII', 0, 0, number, 0, total * 1000 // scale), bytes(12),
                    struct.pack('>HH', 0 if video else 0x100, 0), MATRIX,
                    struct.pack('>II', width << 16, height << 16), flags=3),
               box(b'mdia', full(b'mdhd', struct.pack('>IIIIHH', 0, 0, scale, total, 0x55C4, 0)),
                   full(b'hdlr', bytes(4), kind, bytes(13)),
                   box(b'minf', full(b'vmhd', bytes(8), flags=1) if video else full(b'smhd', bytes(4)),
                       box(b'dinf', full(b'dref', struct.pack('>I', 1), full(b'url ', flags=1))),
                       box(b'stbl', *lists))))


def to_mp4(path):
    """Make an .mp4 next to the .avi. Return its path. Raises NotPossible for another kind of video."""
    path = Path(path)
    if path.stat().st_size > 1 << 30:
        raise NotPossible('the video is larger than 1 GB')
    try:
        streams = read_avi(path.read_bytes())
        return pack(path, streams)
    except (struct.error, IndexError, ZeroDivisionError) as e:
        raise NotPossible(f'the .avi is damaged or of another kind ({e})')


def pack(path, streams):
    pictures = next((s for s in streams if s[0] == b'vids' and s[4]), None)
    if not pictures:
        raise NotPossible('there is no picture in the .avi')
    _, step, scale, form, pieces = pictures
    width, height = struct.unpack_from('<ii', form, 4)
    samples, first = [], {}
    for piece in pieces:
        parts = units(piece)
        for unit in parts:
            if unit and unit[0] & 31 in (7, 8):    # the description of the pictures
                if first.setdefault(unit[0] & 31, unit) != unit:
                    raise NotPossible('the picture changes its size')
        parts = [unit for unit in parts if unit and unit[0] & 31 not in (7, 8, 9)]
        if not parts:                              # nothing changed: the last picture stays longer
            if samples:
                samples[-1][1] += step
            continue
        if any(unit[0] & 31 in (1, 5) and is_out_of_order(unit) for unit in parts):
            raise NotPossible('the codec uses B pictures')
        samples.append([b''.join(struct.pack('>I', len(u)) + u for u in parts), step, any(u[0] & 31 == 5 for u in parts)])
    if 7 not in first or 8 not in first or not samples:
        raise NotPossible('the picture is not H.264')
    sps, pps = first[7], first[8]
    settings = b'\1' + sps[1:4] + b'\xFF\xE1' + struct.pack('>H', len(sps)) + sps + b'\1' + struct.pack('>H', len(pps)) + pps
    entry = box(b'avc1', bytes(6), struct.pack('>H', 1), bytes(16), struct.pack('>HHIIIH', width, abs(height), 0x480000,
                0x480000, 0, 1), bytes(32), struct.pack('>Hh', 24, -1), box(b'avcC', settings))
    tracks = [(b'vide', scale, entry, samples, width, abs(height))]
    sound = next((s for s in streams if s[0] == b'auds' and s[4]), None)
    if sound:
        kind, channels, rate, _, _, bits = struct.unpack_from('<HHIIHH', sound[3])
        if (kind, bits) != (1, 16) or channels not in (1, 2) or rate > 65535:
            raise NotPossible('the sound is of another kind')
        about, frames = flac(b''.join(sound[4]), channels, rate)
        entry = box(b'fLaC', bytes(6), struct.pack('>H', 1), bytes(8), struct.pack('>HHII', channels, 16, 0, rate << 16),
                    full(b'dfLa', b'\x80\0\0\x22', about))
        tracks.append((b'soun', rate, entry, [(data, count, True) for data, count in frames], 0, 0))
    # Put picture and sound of the same moment next to each other.
    order = []
    for number, (_, scale, _, samples, _, _) in enumerate(tracks):
        time = 0
        for i, sample in enumerate(samples):
            order.append((time / scale, number, i))
            time += sample[1]
    order.sort()
    kinds = box(b'ftyp', b'isom', struct.pack('>I', 512), b'isomiso2avc1mp41')
    length = max(sum(s[1] for s in t[3]) * 1000 // t[1] for t in tracks)

    def index(start):
        places, at = [[] for _ in tracks], start
        for _, number, i in order:
            places[number].append(at)
            at += len(tracks[number][3][i][0])
        head = full(b'mvhd', struct.pack('>IIIIIH', 0, 0, 1000, length, 0x10000, 0x100), bytes(10), MATRIX, bytes(24),
                    struct.pack('>I', len(tracks) + 1))
        return box(b'moov', head, *(track(n + 1, kind, scale, entry, samples, places[n], w, h)
                                    for n, (kind, scale, entry, samples, w, h) in enumerate(tracks)))

    moov = index(len(kinds) + len(index(0)) + 8)   # the size of the index does not depend on the places
    result = path.with_suffix('.mp4')
    result.write_bytes(kinds + moov + box(b'mdat', *(tracks[number][3][i][0] for _, number, i in order)))
    return result
