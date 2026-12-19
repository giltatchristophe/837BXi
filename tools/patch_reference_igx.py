"""Patch the reference IGX file to add correct Status Byte 3, legacy PRH, and month.

Usage: python tools/patch_reference_igx.py
Input:  exemple IGX/20250811-174022-0001.IGX
Output: exemple IGX/20250811-174022-0001_PATCHED.IGX
"""

import struct
import os
import sys

HEADER_SIZE = 2048
DEVICE_LIST_SIZE = 1024

def read_total_bytes(buf, offset):
    return struct.unpack_from('<I', buf, offset + 4)[0]

def patch_ping(buf, offset):
    heading_float = struct.unpack_from('<f', buf, offset + 418)[0]
    pitch_float = struct.unpack_from('<f', buf, offset + 422)[0]
    roll_float = struct.unpack_from('<f', buf, offset + 426)[0]
    lat = struct.unpack_from('<d', buf, offset + 394)[0]
    lon = struct.unpack_from('<d', buf, offset + 402)[0]

    sb3 = 0x00
    if lat != 0.0 or lon != 0.0:
        sb3 |= 0x01
    if heading_float != 0.0 or pitch_float != 0.0 or roll_float != 0.0:
        sb3 |= 0x02
        sb3 |= 0x08
    buf[offset + 65] = sb3

    if sb3 & 0x02:
        buf[offset + 446] = 4  # TSS1
        for field_val, field_offset in [(pitch_float, 447), (roll_float, 449), (heading_float, 451)]:
            if field_val < 0.0:
                raw = int(field_val * 65536 / 360.0 + 65536)
            else:
                raw = int(field_val * 65536 / 360.0)
            struct.pack_into('<H', buf, offset + field_offset, raw & 0xFFFF)
        buf[offset + 453] = 0
        buf[offset + 454] = 0

    month_map = {
        b'Jan': b'01', b'Feb': b'02', b'Mar': b'03', b'Apr': b'04',
        b'May': b'05', b'Jun': b'06', b'Jul': b'07', b'Aug': b'08',
        b'Sep': b'09', b'Oct': b'10', b'Nov': b'11', b'Dec': b'12',
        b'JAN': b'01', b'FEB': b'02', b'MAR': b'03', b'APR': b'04',
        b'MAY': b'05', b'JUN': b'06', b'JUL': b'07', b'AUG': b'08',
        b'SEP': b'09', b'OCT': b'10', b'NOV': b'11', b'DEC': b'12',
    }
    disk_date_month = bytes(buf[offset + 12: offset + 15])
    if disk_date_month in month_map:
        pass
    else:
        day_str = bytes(buf[offset + 10: offset + 12])
        month_abbr = bytes(buf[offset + 12: offset + 15])
        corrected = month_map.get(month_abbr, None)
        if corrected:
            buf[offset + 12] = corrected[0]
            buf[offset + 13] = corrected[1]


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(script_dir)
    input_path = os.path.join(repo_root, "exemple IGX", "20250811-174022-0001.IGX")
    output_path = os.path.join(repo_root, "exemple IGX", "20250811-174022-0001_PATCHED.IGX")

    if not os.path.exists(input_path):
        print(f"Input file not found: {input_path}")
        sys.exit(1)

    with open(input_path, 'rb') as f:
        data = bytearray(f.read())

    file_size = len(data)
    offset = 0
    ping_count = 0

    while offset < file_size:
        if offset + 8 > file_size:
            break
        sig = data[offset:offset + 3]
        if sig != b'IGX':
            print(f"Bad signature at offset {offset}: {sig}")
            break
        total_bytes = struct.unpack_from('<I', data, offset + 4)[0]
        if total_bytes == 0 or offset + total_bytes > file_size:
            print(f"Invalid total_bytes {total_bytes} at offset {offset}")
            break
        patch_ping(data, offset)
        ping_count += 1
        offset += total_bytes

    with open(output_path, 'wb') as f:
        f.write(data)

    print(f"Patched {ping_count} pings")
    print(f"Output: {output_path}")
    print(f"File size: {os.path.getsize(output_path)} bytes (original: {file_size})")


if __name__ == '__main__':
    main()
