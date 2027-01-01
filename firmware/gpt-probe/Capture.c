// SPDX-License-Identifier: BSD-2-Clause-Patent
// SM8550 and the Mac test host are little endian. Do not cast unaligned GPT or wire fields.
#include "Capture.h"

#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>

#define HEADER_BYTES  92U
#define ENTRY_BYTES   128U

static UINT32
U32 (const UINT8 *P)
{
  UINT32 Value;
  CopyMem (&Value, P, sizeof Value);
  return Value;
}

static UINT64
U64 (const UINT8 *P)
{
  UINT64 Value;
  CopyMem (&Value, P, sizeof Value);
  return Value;
}

static void
Put32 (UINT8 *P, UINT32 Value)
{
  CopyMem (P, &Value, sizeof Value);
}

static int
HeaderValid (const UINT8 *Data, UINT64 Here, UINT64 Other)
{
  UINT8 Scratch[HEADER_BYTES];
  const UINT8 EmptyGuid[16] = {0};
  CopyMem (Scratch, Data, sizeof Scratch);
  Put32 (Scratch + 16, 0);
  return CompareMem (Data, "EFI PART", 8) == 0 && U32 (Data + 8) == 0x10000 &&
         U32 (Data + 12) == HEADER_BYTES && U32 (Data + 20) == 0 &&
         U32 (Data + 16) == CalculateCrc32 (Scratch, HEADER_BYTES) &&
         U64 (Data + 24) == Here && U64 (Data + 32) == Other &&
         CompareMem (Data + 56, EmptyGuid, 16) != 0 && U32 (Data + 84) == ENTRY_BYTES &&
         U32 (Data + 80) > 0 && U32 (Data + 80) <= MAX_GPT_ROWS;
}

static int
EntriesValid (const UINT8 *Entries, UINT32 Count, UINT64 First, UINT64 Last)
{
  const UINT8 Empty[ENTRY_BYTES] = {0};
  UINT32 I, J;
  for (I = 0; I < Count; ++I) {
    const UINT8 *E = Entries + I * ENTRY_BYTES;
    if (CompareMem (E, Empty, 16) == 0) {
      if (CompareMem (E, Empty, ENTRY_BYTES) != 0) {
        return 0;
      }
      continue;
    }
    if (CompareMem (E + 16, Empty, 16) == 0 || U64 (E + 32) < First ||
        U64 (E + 32) > U64 (E + 40) || U64 (E + 40) > Last) {
      return 0;
    }
    for (J = 0; J < I; ++J) {
      const UINT8 *Prev = Entries + J * ENTRY_BYTES;
      if (CompareMem (Prev, Empty, 16) != 0 &&
          (CompareMem (E + 16, Prev + 16, 16) == 0 ||
           (U64 (E + 32) <= U64 (Prev + 40) && U64 (Prev + 32) <= U64 (E + 40)))) {
        return 0;
      }
    }
  }
  return 1;
}

CAPTURE_STATUS
CaptureOne (GPT_DISK *Disk, UINT32 Lu, UINT8 *Out, UINTN Room, UINTN *Used)
{
  UINT8 Head[HEADER_BYTES], Tail[HEADER_BYTES];
  UINT8 *Primary, *Backup, *Entries;
  UINT32 Sector = Disk->Sector;
  UINT64 Last, FirstUsable, LastUsable;
  UINT32 Count, TableBytes, Blocks, Front, Back, I, Protective = 0;

  if ((Sector != 512 && Sector != 4096) || Disk->Blocks < 6 || Disk->Read == NULL ||
      Disk->Blocks > (~(UINT64)0) / Sector || Room < RECORD_BYTES + Sector) {
    return CaptureGeometry;
  }
  // Read both fixed header LBAs before trusting either copy. Never follow a table pointer from disk.
  Last = Disk->Blocks - 1;
  Primary = Out + RECORD_BYTES;
  if (!Disk->Read (Disk->Context, 1, Sector, Primary)) {
    return CaptureRead;
  }
  CopyMem (Head, Primary, HEADER_BYTES);
  if (!Disk->Read (Disk->Context, Last, Sector, Primary)) {
    return CaptureRead;
  }
  CopyMem (Tail, Primary, HEADER_BYTES);
  if (!HeaderValid (Head, 1, Last) || !HeaderValid (Tail, Last, 1)) {
    return CaptureHeader;
  }
  if (CompareMem (Head + 40, Tail + 40, 32) != 0 || CompareMem (Head + 80, Tail + 80, 12) != 0) {
    return CaptureMismatch;
  }
  Count = U32 (Head + 80);
  TableBytes = Count * ENTRY_BYTES;
  // Keep all reserved sectors even with a short entry array (UniXNU scripts/dual_sys/gpt.py).
  Blocks = ((TableBytes < 16384 ? 16384 : TableBytes) + Sector - 1) / Sector;
  FirstUsable = U64 (Head + 40);
  LastUsable = U64 (Head + 48);
  if (Last <= 2 + 2 * Blocks || U64 (Head + 72) != 2 || U64 (Tail + 72) != Last - Blocks ||
      FirstUsable < 2 + Blocks || LastUsable < FirstUsable || LastUsable >= Last - Blocks) {
    return CaptureGeometry;
  }
  Front = (2 + Blocks) * Sector;
  Back = (1 + Blocks) * Sector;
  if (Room < RECORD_BYTES + Front + Back) {
    return CaptureOverflow;
  }
  Backup = Primary + Front;
  if (!Disk->Read (Disk->Context, 0, Front, Primary) ||
      !Disk->Read (Disk->Context, Last - Blocks, Back, Backup)) {
    return CaptureRead;
  }
  if (CompareMem (Head, Primary + Sector, HEADER_BYTES) != 0 ||
      CompareMem (Tail, Backup + Blocks * Sector, HEADER_BYTES) != 0) {
    return CaptureMismatch;
  }
  for (I = 0; I < 4; ++I) {
    UINT8 Type = Primary[450 + I * 16];
    if (Type == 0xEE && U32 (Primary + 454 + I * 16) == 1) {
      ++Protective;
    } else if (Type != 0) {
      return CaptureTable;
    }
  }
  Entries = Primary + 2 * Sector;
  if (Primary[510] != 0x55 || Primary[511] != 0xAA || Protective != 1 ||
      CompareMem (Entries, Backup, TableBytes) != 0 || CalculateCrc32 (Entries, TableBytes) != U32 (Head + 88)) {
    return CaptureTable;
  }
  if (!EntriesValid (Entries, Count, FirstUsable, LastUsable)) {
    return CaptureRange;
  }
  Put32 (Out, Lu);
  Put32 (Out + 4, Sector);
  CopyMem (Out + 8, &Disk->Blocks, 8);
  Put32 (Out + 16, Front);
  Put32 (Out + 20, Back);
  CopyMem (Out + 24, Disk->LuGuid, 16);
  *Used = RECORD_BYTES + Front + Back;
  return CaptureOk;
}

CAPTURE_STATUS
CaptureAll (GPT_DISK *Disks, UINT8 *Raw, UINTN *RawBytes, UINTN *FailedLu)
{
  UINTN Offset = 16, Bytes;
  UINT32 Lu;
  CAPTURE_STATUS Status;

  *RawBytes = 0;
  for (Lu = 0; Lu < LU_COUNT; ++Lu) {
    Status = CaptureOne (&Disks[Lu], Lu, Raw + Offset, RAW_LIMIT - Offset, &Bytes);
    if (Status != CaptureOk) {
      *FailedLu = Lu;
      return Status;
    }
    Offset += Bytes;
  }
  CopyMem (Raw, "MZGPT01", 8);
  Put32 (Raw + 8, LU_COUNT);
  Put32 (Raw + 12, 0);
  *RawBytes = Offset;
  return CaptureOk;
}

// High bit: a run of zeroes. Low seven bits: length minus one. No dictionary, no skipped bytes.
UINTN
PackZeros (const UINT8 *Raw, UINTN RawBytes, UINT8 *Packed)
{
  UINTN I = 0, N = 0, Run;
  while (I < RawBytes) {
    int Zeros = Raw[I] == 0;
    for (Run = 1; Run < 128 && Run < RawBytes - I && (Raw[I + Run] == 0) == Zeros; ++Run) {
    }
    if (N + 1 + (Zeros ? 0 : Run) > PACKED_LIMIT) {
      return 0;
    }
    Packed[N++] = (UINT8)((Zeros ? 0x80 : 0) | (Run - 1));
    if (!Zeros) {
      CopyMem (Packed + N, Raw + I, Run);
      N += Run;
    }
    I += Run;
  }
  return N;
}

static CHAR8 *
HexField (CHAR8 *P, UINT32 Value, UINTN Digits)
{
  while (Digits != 0) {
    --Digits;
    *P++ = "0123456789ABCDEF"[(Value >> (Digits * 4)) & 15];
  }
  *P++ = ':';
  return P;
}

UINTN
MakeFrame (UINT8 *Packed, UINTN PackedBytes, UINT32 RawCrc, UINTN RawBytes, UINTN Index, CHAR8 *Text)
{
  static const CHAR8 Alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  UINTN Count, I, Size;
  UINT8 *Chunk;
  CHAR8 *P;
  if (PackedBytes == 0 || PackedBytes > PACKED_LIMIT || RawBytes == 0 || RawBytes > RAW_LIMIT) {
    return 0;
  }
  Count = (PackedBytes + PART_BYTES - 1) / PART_BYTES;
  if (Index >= Count) {
    return 0;
  }
  Chunk = Packed + Index * PART_BYTES;
  Size = PackedBytes - Index * PART_BYTES;
  if (Size > PART_BYTES) {
    Size = PART_BYTES;
  }
  CopyMem (Text, "MZ1:", 4);
  P = HexField (Text + 4, RawCrc, 8);
  P = HexField (P, (UINT32)RawBytes, 8);
  P = HexField (P, (UINT32)Index, 4);
  P = HexField (P, (UINT32)Count, 4);
  P = HexField (P, CalculateCrc32 (Chunk, Size), 8);
  for (I = 0; I < Size; I += 3) {
    UINT32 V = (UINT32)Chunk[I] << 16;
    if (I + 1 < Size) V |= (UINT32)Chunk[I + 1] << 8;
    if (I + 2 < Size) V |= Chunk[I + 2];
    *P++ = Alphabet[V >> 18];
    *P++ = Alphabet[(V >> 12) & 63];
    *P++ = I + 1 < Size ? Alphabet[(V >> 6) & 63] : '=';
    *P++ = I + 2 < Size ? Alphabet[V & 63] : '=';
  }
  *P = '\0';
  return (UINTN)(P - Text);
}
