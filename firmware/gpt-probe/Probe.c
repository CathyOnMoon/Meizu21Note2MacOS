// SPDX-License-Identifier: BSD-2-Clause-Patent
// Diagnostic BDS, not an ESP application: the normal PartitionDxe may repair a GPT before an app starts.
#include <Uefi.h>
#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/DebugLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/QrEncoderLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiRuntimeServicesTableLib.h>
#include <Protocol/Bds.h>
#include <Protocol/BlockIo.h>
#include <Protocol/DevicePath.h>
#include <Protocol/GraphicsOutput.h>
#include "Capture.h"
#include "BootViews.h"

// m2468.dsc / SimpleFbDxe: use only the mode left on the panel; never set a mode or touch MMIO.
#define PANEL_W 1264U
#define PANEL_H 2780U
#define QR_SIDE 1120U
#define ALL_LUS ((1U << LU_COUNT) - 1)

// QcomPkg.dec and Applications/MassStorage/MassStorage.h: a single HW_VENDOR_DP node plus end.
STATIC EFI_GUID *CONST mLuGuid[] = {
  &gEfiUfsLU0Guid, &gEfiUfsLU1Guid, &gEfiUfsLU2Guid, &gEfiUfsLU3Guid,
  &gEfiUfsLU4Guid, &gEfiUfsLU5Guid, &gEfiUfsLU6Guid, &gEfiUfsLU7Guid
};

typedef struct {
  EFI_BLOCK_IO_PROTOCOL *Io;
  VENDOR_DEVICE_PATH    Path;
  UINT32                Id;
  UINT32                Sector;
  UINT64                Last;
  UINT8                 *Scratch;
} READER;

STATIC int
ReadGpt (void *Context, UINT64 Lba, UINTN Bytes, UINT8 *Buffer)
{
  READER *R = Context;
  EFI_BLOCK_IO_MEDIA *M = R->Io->Media;
  UINTN Count;
  if (M == NULL || !M->MediaPresent || M->LogicalPartition || M->RemovableMedia ||
      M->MediaId != R->Id || M->LastBlock != R->Last || M->BlockSize != R->Sector ||
      Bytes == 0 || Bytes > MAX_GPT_READ || Bytes % R->Sector != 0) {
    return 0;
  }
  Count = Bytes / R->Sector;
  if (Lba > R->Last || Count - 1 > R->Last - Lba ||
      !(Lba == 0 || (Lba == 1 && Count == 1) || Count - 1 == R->Last - Lba)) {
    return 0;
  }
  ZeroMem (R->Scratch, Bytes);
  if (R->Io->ReadBlocks (R->Io, R->Id, Lba, Bytes, R->Scratch) != EFI_SUCCESS ||
      R->Io->Media != M || M->MediaId != R->Id || !M->MediaPresent) {
    return 0;
  }
  CopyMem (Buffer, R->Scratch, Bytes);
  return 1;
}

STATIC EFI_STATUS
Discover (GPT_DISK *Disks, READER *Readers, UINT8 *Scratch, UINTN *Mask)
{
  EFI_STATUS Status;
  EFI_HANDLE *Handles = NULL;
  UINTN Count = 0, I, Lu;
  *Mask = 0;
  Status = gBS->LocateHandleBuffer (ByProtocol, &gEfiBlockIoProtocolGuid, NULL, &Count, &Handles);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  for (I = 0; I < Count; ++I) {
    EFI_DEVICE_PATH_PROTOCOL *Path, *End;
    EFI_BLOCK_IO_PROTOCOL *Io;
    EFI_BLOCK_IO_MEDIA *M;
    EFI_GUID Guid;
    if (EFI_ERROR (gBS->HandleProtocol (Handles[I], &gEfiDevicePathProtocolGuid, (VOID **)&Path)) ||
        Path == NULL || Path->Type != HARDWARE_DEVICE_PATH || Path->SubType != HW_VENDOR_DP ||
        ReadUnaligned16 ((UINT16 *)Path->Length) != sizeof (VENDOR_DEVICE_PATH)) {
      continue;
    }
    End = (EFI_DEVICE_PATH_PROTOCOL *)((UINT8 *)Path + sizeof (VENDOR_DEVICE_PATH));
    if (End->Type != END_DEVICE_PATH_TYPE || End->SubType != END_ENTIRE_DEVICE_PATH_SUBTYPE ||
        ReadUnaligned16 ((UINT16 *)End->Length) != sizeof (*End)) {
      continue;
    }
    CopyMem (&Guid, (UINT8 *)Path + sizeof (*Path), sizeof Guid);
    for (Lu = 0; Lu < ARRAY_SIZE (mLuGuid); ++Lu) {
      if (CompareGuid (&Guid, mLuGuid[Lu])) {
        break;
      }
    }
    if (Lu == ARRAY_SIZE (mLuGuid)) {
      continue;
    }
    if (Lu >= LU_COUNT || (*Mask & (1U << Lu)) != 0 ||
        EFI_ERROR (gBS->HandleProtocol (Handles[I], &gEfiBlockIoProtocolGuid, (VOID **)&Io)) ||
        Io == NULL || Io->Media == NULL || Io->ReadBlocks == NULL) {
      Status = EFI_COMPROMISED_DATA;
      break;
    }
    M = Io->Media;
    if (!M->MediaPresent || M->LogicalPartition || M->RemovableMedia || M->LastBlock == MAX_UINT64 ||
        (M->BlockSize != 4096 && M->BlockSize != 512) || M->IoAlign > DMA_ALIGN ||
        (M->IoAlign > 1 && (M->IoAlign & (M->IoAlign - 1)) != 0)) {
      Status = EFI_UNSUPPORTED;
      break;
    }
    CopyMem (&Readers[Lu].Path, Path, sizeof (VENDOR_DEVICE_PATH));
    Readers[Lu].Io      = Io;
    Readers[Lu].Id      = M->MediaId;
    Readers[Lu].Sector  = M->BlockSize;
    Readers[Lu].Last    = M->LastBlock;
    Readers[Lu].Scratch = Scratch;
    CopyMem (Disks[Lu].LuGuid, &Guid, sizeof Guid);
    Disks[Lu].Blocks  = M->LastBlock + 1;
    Disks[Lu].Sector  = M->BlockSize;
    Disks[Lu].Context = &Readers[Lu];
    Disks[Lu].Read    = ReadGpt;
    *Mask |= 1U << Lu;
  }
  FreePool (Handles);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  return (*Mask == ALL_LUS) ? EFI_SUCCESS : EFI_NOT_FOUND;
}

STATIC EFI_STATUS
PrepareBootViews (UINTN *Reason, UINTN *Mask)
{
  GPT_DISK Disks[LU_COUNT];
  READER Readers[LU_COUNT];
  UINT8 *Scratch;
  EFI_STATUS Status;
  UINTN Attempt;

  *Reason = 20;
  *Mask = 0;
  Scratch = AllocateAlignedPages (EFI_SIZE_TO_PAGES (MAX_GPT_READ), DMA_ALIGN);
  if (Scratch == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  for (Attempt = 0; Attempt < 4; ++Attempt) {
    Status = Discover (Disks, Readers, Scratch, Mask);
    if (Status != EFI_NOT_FOUND || (*Mask & (1U << BOOT_LU)) != 0) {
      break;
    }
    gBS->Stall (250000);
  }
  // Other LUs may not be present yet. They are all required at BDS, before exporting anything.
  if ((Status == EFI_SUCCESS || Status == EFI_NOT_FOUND) && (*Mask & (1U << BOOT_LU)) != 0) {
    READER *R = &Readers[BOOT_LU];
    Status = PublishBootViews (&Disks[BOOT_LU], R->Io, R->Id, &R->Path, Reason);
  }
  ZeroMem (Scratch, MAX_GPT_READ);
  FreeAlignedPages (Scratch, EFI_SIZE_TO_PAGES (MAX_GPT_READ));
  return Status;
}

STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL mBlack = {0, 0, 0, 0};
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL mLight = {225, 225, 225, 0};
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL mRed   = {40, 40, 240, 0};

STATIC VOID
Fill (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN X, UINTN Y, UINTN W, UINTN H, EFI_GRAPHICS_OUTPUT_BLT_PIXEL *Color)
{
  Gop->Blt (Gop, Color, EfiBltVideoFill, 0, 0, X, Y, W, H, 0);
}

// Do not connect a console. Render just a page number or E<error>-<LU or mask> through GOP.
STATIC VOID
DisplayStatus (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN A, UINTN B, BOOLEAN Error)
{
  STATIC CONST UINT16 Glyph[] = {
    0x7B6F, 0x2492, 0x73E7, 0x73CF, 0x5BC9, 0x79CF, 0x79EF, 0x7249, 0x7BEF, 0x7BCF, 0x01C0, 0x79E7
  };
  UINTN I, Bit, Y = (PANEL_H + QR_SIDE) / 2 + 65;
  UINTN Digits[] = {Error ? 11 : A / 100, A / 10 % 10, A % 10, 10, B / 100, B / 10 % 10, B % 10};
  Fill (Gop, 0, Y, PANEL_W, 80, &mBlack);
  for (I = 0; I < ARRAY_SIZE (Digits); ++I) {
    for (Bit = 0; Bit < 15; ++Bit) {
      if (Glyph[Digits[I]] & (1U << (14 - Bit))) {
        Fill (Gop, PANEL_W / 2 - 216 + 64 * I + (Bit % 3) * 16, Y + (Bit / 3) * 16,
              16, 16, Error ? &mRed : &mLight);
      }
    }
  }
}

STATIC UINTN
RunProbe (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, EFI_EVENT Deadline, EFI_EVENT Tick, UINTN *Detail)
{
  GPT_DISK Disks[LU_COUNT];
  READER Readers[LU_COUNT];
  UINT8 *Raw = AllocatePool (RAW_LIMIT);
  UINT8 *Second = AllocatePool (RAW_LIMIT);
  UINT8 *Packed = AllocatePool (PACKED_LIMIT);
  UINT8 *Scratch = AllocateAlignedPages (EFI_SIZE_TO_PAGES (MAX_GPT_READ), DMA_ALIGN);
  UINTN Bytes, OtherBytes, Size, Index, Count, N, FailedLu = 0, Error = 1;
  UINT32 Crc;
  CAPTURE_STATUS Code;
  EFI_STATUS Status;
  EFI_EVENT Events[2] = {Deadline, Tick};

  if (Raw == NULL || Second == NULL || Packed == NULL || Scratch == NULL) {
    goto Done;
  }
  // Only consume the handles published by the board's UFSDxe. No recursive controller connection or disk scan.
  for (N = 0; N < 4; ++N) {
    Status = Discover (Disks, Readers, Scratch, Detail);
    if (Status != EFI_NOT_FOUND) {
      break;
    }
    gBS->Stall (250000);
  }
  if (Status != EFI_SUCCESS) {
    Error = (Status == EFI_NOT_FOUND) ? 2 : 3;
    goto Done;
  }
  *Detail = 0;
  DisplayStatus (Gop, 0, 2, FALSE);  // 000-002: all six physical LUs are present
  gBS->Stall (800000);
  Code = CaptureAll (Disks, Raw, &Bytes, &FailedLu);
  if (Code == CaptureOk) {
    Code = CaptureAll (Disks, Second, &OtherBytes, &FailedLu);
  }
  if (Code != CaptureOk) {
    Error = 10 + Code;
    *Detail = FailedLu;
    goto Done;
  }
  if (Bytes != OtherBytes || CompareMem (Raw, Second, Bytes) != 0) {
    Error = 4;
    goto Done;
  }
  Crc = CalculateCrc32 (Raw, Bytes);
  Size = PackZeros (Raw, Bytes, Packed);
  if (Size == 0) {
    Error = 5;
    goto Done;
  }
  Count = (Size + PART_BYTES - 1) / PART_BYTES;
  DisplayStatus (Gop, 0, 3, FALSE);  // 000-003: both reads matched and frames are ready
  gBS->Stall (800000);
  for (Index = 0; ; Index = (Index + 1) % Count) {
    CHAR8 Text[FRAME_CAPACITY];
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL *Bitmap = NULL;
    UINTN Len = MakeFrame (Packed, Size, Crc, Bytes, Index, Text);
    if (Len == 0 || EFI_ERROR (QrEncodeData (QrAutoVersion, QrECLevel_M, QrByteMode, 0,
                                           (UINT8 *)Text, (UINT16)Len, QR_SIDE, &Bitmap)) || Bitmap == NULL) {
      Error = 6;
      break;
    }
    Status = Gop->Blt (Gop, Bitmap, EfiBltBufferToVideo, 0, 0, (PANEL_W - QR_SIDE) / 2,
                       (PANEL_H - QR_SIDE) / 2, QR_SIDE, QR_SIDE, 0);
    FreePool (Bitmap);
    if (EFI_ERROR (Status)) {
      Error = 7;
      break;
    }
    DisplayStatus (Gop, Index + 1, Count, FALSE);
    if (EFI_ERROR (gBS->SetTimer (Tick, TimerRelative, 4500000)) ||
        EFI_ERROR (gBS->WaitForEvent (2, Events, &N))) {
      Error = 8;
      break;
    }
    if (N == 0) {
      Error = 0;
      break;
    }
  }
Done:
  if (Scratch != NULL) {
    ZeroMem (Scratch, MAX_GPT_READ);
    FreeAlignedPages (Scratch, EFI_SIZE_TO_PAGES (MAX_GPT_READ));
  }
  if (Raw != NULL) { ZeroMem (Raw, RAW_LIMIT); FreePool (Raw); }
  if (Second != NULL) { ZeroMem (Second, RAW_LIMIT); FreePool (Second); }
  if (Packed != NULL) { ZeroMem (Packed, PACKED_LIMIT); FreePool (Packed); }
  return Error;
}

STATIC VOID EFIAPI
ProbeEntry (EFI_BDS_ARCH_PROTOCOL *This)
{
  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop = NULL;
  EFI_EVENT Deadline = NULL, Tick = NULL;
  UINTN Error = 9, Detail = 0, Signaled;

  // PI BDS entry runs after DXE dispatch, not in an event callback. Never run the normal boot manager.
  if (gBS->LocateProtocol (&gEfiGraphicsOutputProtocolGuid, NULL, (VOID **)&Gop) == EFI_SUCCESS &&
      Gop != NULL && Gop->Mode != NULL && Gop->Mode->Info != NULL && Gop->Blt != NULL &&
      Gop->Mode->Info->HorizontalResolution == PANEL_W && Gop->Mode->Info->VerticalResolution == PANEL_H) {
    DEBUG ((DEBUG_ERROR, "MZGPT BDS: display ready\n"));
    gBS->Stall (1200000);
    Fill (Gop, 0, 0, PANEL_W, PANEL_H, &mBlack);
    DisplayStatus (Gop, 0, 1, FALSE);  // 000-001: BDS is running on the original framebuffer
    gBS->Stall (800000);
    if (!EFI_ERROR (gBS->CreateEvent (EVT_TIMER, 0, NULL, NULL, &Deadline)) &&
        !EFI_ERROR (gBS->CreateEvent (EVT_TIMER, 0, NULL, NULL, &Tick)) &&
        !EFI_ERROR (gBS->SetTimer (Deadline, TimerRelative, 100ULL * 10000000))) {
      Error = RunProbe (Gop, Deadline, Tick, &Detail);
    }
    Fill (Gop, 0, 0, PANEL_W, PANEL_H, &mBlack);
    if (Error != 0) {
      DisplayStatus (Gop, Error, Detail, TRUE);
      if (Tick != NULL && !EFI_ERROR (gBS->SetTimer (Tick, TimerRelative, 20ULL * 10000000))) {
        gBS->WaitForEvent (1, &Tick, &Signaled);
      }
    }
  } else {
    DEBUG ((DEBUG_ERROR, "M2468 GPT: no matching GOP; no disk reads\n"));
    gBS->Stall (3000000);
  }
  // Same shutdown service as the board's PlatformBootManagerUnableToBoot. A hang still needs the owner.
  gRT->ResetSystem (EfiResetShutdown, EFI_SUCCESS, 0, NULL);
  CpuDeadLoop ();
}

STATIC EFI_BDS_ARCH_PROTOCOL mBds = {ProbeEntry};

EFI_STATUS EFIAPI
InstallProbe (EFI_HANDLE ImageHandle, EFI_SYSTEM_TABLE *SystemTable)
{
  EFI_HANDLE Handle = NULL;
  UINTN Reason, Mask;
  EFI_STATUS Status;

  // Driver initialization precedes FeatureEnablerDxe and PILDxe. The BDS entry still runs last.
  DEBUG ((DEBUG_ERROR, "MZGPT V10: looking for LU4\n"));
  Status = PrepareBootViews (&Reason, &Mask);
  if (Status == EFI_SUCCESS) {
    DEBUG ((DEBUG_ERROR, "MZGPT V11: four read-only firmware views ready\n"));
    Reason = 27;
    Status = gBS->InstallMultipleProtocolInterfaces (&Handle, &gEfiBdsArchProtocolGuid, &mBds, NULL);
  }
  if (Status != EFI_SUCCESS) {
    // Do not dispatch more drivers with a failed or half-installed view set.
    DEBUG ((DEBUG_ERROR, "MZGPT V%u STOP, LU mask %u\n", (UINT32)Reason, (UINT32)Mask));
    gBS->Stall (10000000);
    gRT->ResetSystem (EfiResetShutdown, EFI_SUCCESS, 0, NULL);
    CpuDeadLoop ();
    return EFI_ABORTED;
  }
  gBS->Stall (1000000);
  return EFI_SUCCESS;
}
