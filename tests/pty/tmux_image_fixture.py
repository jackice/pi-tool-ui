"""Small synthetic PNG with four contrasting quadrants."""

import struct
import zlib


def png_fixture(reverse=False, padding=0, width=16, height=16):
    def chunk(kind, content):
        return (struct.pack('>I', len(content)) + kind + content
                + struct.pack('>I', zlib.crc32(kind + content)))

    colors = ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0))
    if reverse:
        colors = colors[::-1]
    pixels = bytearray()
    for row in range(height):
        pixels.append(0)
        for col in range(width):
            pixels.extend(colors[(row * 2 // height) * 2 + col * 2 // width])
    ancillary = chunk(b'tEXt', b'Comment\0' + b'x' * padding) if padding else b''
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(pixels)) + ancillary
            + chunk(b'IEND', b''))
