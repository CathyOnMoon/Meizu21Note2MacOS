// SPDX-License-Identifier: BSD-2-Clause-Patent
#ifndef M2468_GPT_CAPTURE_H
#define M2468_GPT_CAPTURE_H

#include <Base.h>

// Six hardware LUs (E6), conventional 128-byte GPT entries, at most 256 per LU.
#define LU_COUNT        6U
#define MAX_GPT_ROWS    256U
#define MAX_GPT_READ    (2U * 4096U + MAX_GPT_ROWS * 128U)
#define RAW_LIMIT       (512U * 1024U)
#define PART_BYTES      384U
#define MAX_FRAMES      160U
#define PACKED_LIMIT    (PART_BYTES * MAX_FRAMES)
#define FRAME_CAPACITY  (41U + PART_BYTES / 3U * 4U + 1U)

// The collector is given no block write, flush, reset or arbitrary device command interface.
typedef int (*READ_GPT)(void *Context, UINT64 Lba, UINTN Size, UINT8 *Buffer);

typedef struct {
  UINT8     LuGuid[16];
  UINT32    Sector;
  UINT64    Blocks;
  READ_GPT  Read;
  void      *Context;
} GPT_DISK;

typedef enum {
  CaptureOk, CaptureGeometry, CaptureRead, CaptureHeader, CaptureMismatch, CaptureTable,
  CaptureRange, CaptureOverflow
} CAPTURE_STATUS;

#define RECORD_BYTES  40U
CAPTURE_STATUS CaptureOne (GPT_DISK *Disk, UINT32 Lu, UINT8 *Out, UINTN Room, UINTN *Used);
CAPTURE_STATUS CaptureAll (GPT_DISK *Disks, UINT8 *Raw, UINTN *RawBytes, UINTN *FailedLu);
UINTN PackZeros (const UINT8 *Raw, UINTN RawBytes, UINT8 *Packed);
UINTN MakeFrame (UINT8 *Packed, UINTN PackedBytes, UINT32 RawCrc, UINTN RawBytes, UINTN Index, CHAR8 *Text);

#endif
