// SPDX-License-Identifier: BSD-2-Clause-Patent
// Host only, not in the INF. Build the actual probe and Mu QR encoder against RAM-backed boot services.
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>
#undef NULL  // MdePkg/Base.h defines its own.
#include <Uefi.h>

// Normally declared by EDK II AutoGen.h. The test supplies the values from the pinned QcomPkg.dec.
EFI_GUID gEfiUfsLU0Guid, gEfiUfsLU1Guid, gEfiUfsLU2Guid, gEfiUfsLU3Guid;
EFI_GUID gEfiUfsLU4Guid, gEfiUfsLU5Guid, gEfiUfsLU6Guid, gEfiUfsLU7Guid;
EFI_GUID gEfiBdsArchProtocolGuid, gEfiBlockIoProtocolGuid, gEfiDevicePathProtocolGuid, gEfiGraphicsOutputProtocolGuid;
EFI_GUID gEfiDiskIoProtocolGuid, gEfiPartitionInfoProtocolGuid;
#include "BootViews.c"
#include "Probe.c"

VOID *EFIAPI AllocatePool (UINTN N) { return malloc (N); }
VOID *EFIAPI AllocateZeroPool (UINTN N) { return calloc (1, N); }
VOID *EFIAPI AllocateCopyPool (UINTN N, CONST VOID *Src) { return memcpy (malloc (N), Src, N); }
VOID EFIAPI FreePool (VOID *P) { free (P); }
VOID *EFIAPI AllocateAlignedPages (UINTN Pages, UINTN Alignment) {
  void *P = NULL;
  return posix_memalign (&P, Alignment, Pages * EFI_PAGE_SIZE) == 0 ? P : NULL;
}
VOID EFIAPI FreeAlignedPages (VOID *P, UINTN Pages) { free (P); }
VOID *EFIAPI CopyMem (VOID *D, CONST VOID *S, UINTN N) { return memmove (D, S, N); }
VOID *EFIAPI ZeroMem (VOID *P, UINTN N) { return memset (P, 0, N); }
VOID *EFIAPI SetMem32 (VOID *P, UINTN N, UINT32 V) {
  assert (N % 4 == 0);
  for (UINTN I = 0; I < N / 4; ++I) ((UINT32 *)P)[I] = V;
  return P;
}
INTN EFIAPI CompareMem (CONST VOID *A, CONST VOID *B, UINTN N) { return memcmp (A, B, N); }
BOOLEAN EFIAPI CompareGuid (CONST GUID *A, CONST GUID *B) { return memcmp (A, B, 16) == 0; }
UINT16 EFIAPI ReadUnaligned16 (CONST VOID *P) { UINT16 X; memcpy (&X, P, sizeof X); return X; }
UINT32 EFIAPI CalculateCrc32 (VOID *P, UINTN N) { return (UINT32)crc32 (0, P, (uInt)N); }
VOID EFIAPI CpuDeadLoop (VOID) { abort (); }

typedef struct {
  EFI_BLOCK_IO_PROTOCOL Io;
  EFI_BLOCK_IO_MEDIA Media;
  VENDOR_DEVICE_PATH Path;
  EFI_DEVICE_PATH_PROTOCOL End;
  UINT8 Primary[MAX_GPT_READ], Backup[MAX_GPT_READ];
  UINT32 Front, Back, Reads;
} MOCK_LU;

static MOCK_LU Luns[LU_COUNT];
static const char *Fault;
static UINT32 FirstFrame;
static UINTN Frames, Complete, Published, ParentViewReads;
static UINT64 ExpectedStart, ExpectedEnd;
static BOOLEAN ReadingChild;

static EFI_STATUS EFIAPI
MockRead (EFI_BLOCK_IO_PROTOCOL *Io, UINT32 Id, EFI_LBA Lba, UINTN Size, VOID *Buf)
{
  MOCK_LU *Lu = (MOCK_LU *)Io;
  UINTN Sector = Lu->Media.BlockSize;
  assert (Id == Lu->Media.MediaId && (UINTN)Buf % DMA_ALIGN == 0);
  if (ReadingChild) {
    assert (Lu == &Luns[BOOT_LU] && Lba >= ExpectedStart && Size % Sector == 0);
    assert (Lba + Size / Sector - 1 <= ExpectedEnd);
    ++ParentViewReads;
    for (UINTN I = 0; I < Size; ++I) ((UINT8 *)Buf)[I] = (UINT8)(I + Lba);
    return EFI_SUCCESS;
  }
  UINTN Step = Lu->Reads++ % 4;
  assert (Lu->Reads <= (Lu == &Luns[BOOT_LU] ? 16 : 8));
  if (Step == 0) {
    assert (Lba == 1 && Size == Sector);
    memcpy (Buf, Lu->Primary + Sector, Size);
  } else if (Step == 1) {
    assert (Lba == Lu->Media.LastBlock && Size == Sector);
    memcpy (Buf, Lu->Backup + Lu->Back - Sector, Size);
  } else if (Step == 2) {
    assert (Lba == 0 && Size == Lu->Front);
    memcpy (Buf, Lu->Primary, Size);
    if ((!strcmp (Fault, "changed") || !strcmp (Fault, "view-changed")) && Lu->Reads > 4) ((UINT8 *)Buf)[0] ^= 1;
  } else {
    assert (Size == Lu->Back && Lba == Lu->Media.LastBlock + 1 - Size / Sector);
    if (Lu == &Luns[5] && !strcmp (Fault, "io")) return EFI_DEVICE_ERROR;
    memcpy (Buf, Lu->Backup, Size);
    if (!strcmp (Fault, "media")) ++Lu->Media.MediaId;
  }
  return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI
MockLocate (EFI_LOCATE_SEARCH_TYPE Type, EFI_GUID *Guid, VOID *Key, UINTN *N, EFI_HANDLE **Handles)
{
  assert (Type == ByProtocol && Guid == &gEfiBlockIoProtocolGuid);
  UINTN Parents = !strcmp (Fault, "missing") ? 5 : LU_COUNT;
  *N = Parents + Published;
  *Handles = malloc (*N * sizeof (EFI_HANDLE));
  for (UINTN I = 0; I < Parents; ++I) (*Handles)[I] = &Luns[LU_COUNT - I - 1];
  for (UINTN I = 0; I < Published; ++I) (*Handles)[Parents + I] = &mViews[I];
  return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI
MockProtocol (EFI_HANDLE Handle, EFI_GUID *Guid, VOID **Out)
{
  for (UINTN I = 0; I < Published; ++I) {
    if (Handle == &mViews[I]) {
      assert (Guid == &gEfiDevicePathProtocolGuid);  // Child must never be collected as another whole disk.
      *Out = &mViews[I].Path;
      return EFI_SUCCESS;
    }
  }
  MOCK_LU *Lu = Handle;
  if (Guid == &gEfiDevicePathProtocolGuid) *Out = &Lu->Path;
  else if (Guid == &gEfiBlockIoProtocolGuid) *Out = &Lu->Io;
  else abort ();
  return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI
MockBlt (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, EFI_GRAPHICS_OUTPUT_BLT_PIXEL *Buffer,
         EFI_GRAPHICS_OUTPUT_BLT_OPERATION Op, UINTN SX, UINTN SY, UINTN X, UINTN Y, UINTN W, UINTN H, UINTN Delta)
{
  assert (X + W <= PANEL_W && Y + H <= PANEL_H);
  if (Op == EfiBltVideoFill) return EFI_SUCCESS;
  assert (Op == EfiBltBufferToVideo && W == QR_SIDE && H == QR_SIDE && !SX && !SY && !Delta);
  UINT32 Crc = CalculateCrc32 (Buffer, W * H * sizeof (*Buffer));
  if (Frames == 0) FirstFrame = Crc;
  else if (Crc == FirstFrame) { Complete = 1; return EFI_SUCCESS; }
  assert (++Frames <= MAX_FRAMES);
  if (!strcmp (Fault, "video")) {
    UINT8 Line[QR_SIDE];
    for (UINTN Row = 0; Row < H; ++Row) {
      for (UINTN I = 0; I < W; ++I) Line[I] = Buffer[Row * W + I].Green;
      assert (fwrite (Line, 1, W, stdout) == W);
    }
  }
  return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI MockStall (UINTN Us) { return EFI_SUCCESS; }
static EFI_STATUS EFIAPI MockTimer (EFI_EVENT Event, EFI_TIMER_DELAY Delay, UINT64 Time) { return EFI_SUCCESS; }
static EFI_STATUS EFIAPI MockWait (UINTN N, EFI_EVENT *Events, UINTN *Which) {
  assert (N == 2);
  *Which = Complete ? 0 : 1;
  return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI
MockInstall (EFI_HANDLE *Handle, ...)
{
  va_list Args;
  va_start (Args, Handle);
  EFI_GUID *First = va_arg (Args, EFI_GUID *);
  if (First == &gEfiBdsArchProtocolGuid) {
    assert (Published == 4 && mReady && va_arg (Args, EFI_BDS_ARCH_PROTOCOL *) == &mBds);
  } else {
    assert (!mReady && Published < 4 && First == &gEfiDevicePathProtocolGuid);
    BOOT_VIEW *V = &mViews[Published];
    assert (va_arg (Args, VIEW_PATH *) == &V->Path);
    assert (va_arg (Args, EFI_GUID *) == &gEfiBlockIoProtocolGuid);
    assert (va_arg (Args, EFI_BLOCK_IO_PROTOCOL *) == &V->Block);
    assert (va_arg (Args, EFI_GUID *) == &gEfiDiskIoProtocolGuid);
    assert (va_arg (Args, EFI_DISK_IO_PROTOCOL *) == &V->Disk);
    assert (va_arg (Args, EFI_GUID *) == &gEfiPartitionInfoProtocolGuid);
    assert (va_arg (Args, EFI_PARTITION_INFO_PROTOCOL *) == &V->Info);
    assert (va_arg (Args, EFI_GUID *) == &V->Type && va_arg (Args, VOID *) == NULL);
    if (!strcmp (Fault, "view-partial") && Published == 2) {
      va_end (Args);
      return EFI_DEVICE_ERROR;
    }
    *Handle = V;
    ++Published;
  }
  assert (va_arg (Args, VOID *) == NULL);
  va_end (Args);
  return EFI_SUCCESS;
}

static void
TestViews (void)
{
  MOCK_LU *Lu = &Luns[BOOT_LU];
  UINTN S = Lu->Media.BlockSize;
  UINT8 Buffer[8192];
  assert (Published == 4 && mReady && Lu->Reads == 8 && !ParentViewReads);
  ReadingChild = TRUE;
  for (UINTN I = 0; I < Published; ++I) {
    BOOT_VIEW *V = &mViews[I];
    EFI_BLOCK_IO_PROTOCOL *B = &V->Block;
    EFI_DISK_IO_PROTOCOL *D = &V->Disk;
    UINT32 Id = B->Media->MediaId;
    UINTN Limit = mAllowed[I].Bytes;
    UINT32 Index = V->Path.Hd.PartitionNumber;
    assert (Index && Index <= 128 && V->Info.Type == PARTITION_TYPE_GPT);
    EFI_PARTITION_ENTRY *E = (EFI_PARTITION_ENTRY *)(Lu->Primary + 2 * S + 128 * (Index - 1));
    assert (!memcmp (&V->Info.Info.Gpt, E, sizeof (*E)) && !memcmp (&V->Type, &E->PartitionTypeGUID, 16));
    assert (!memcmp (&V->Path.Parent, &Lu->Path, sizeof (Lu->Path)));
    assert (!memcmp (V->Path.Hd.Signature, &E->UniquePartitionGUID, 16));
    assert (!memcmp (E->PartitionName, mAllowed[I].Label, sizeof (E->PartitionName)));
    assert (B->Media->LogicalPartition && B->Media->ReadOnly && (B->Media->LastBlock + 1) * S == Limit);
    ExpectedStart = E->StartingLBA;
    ExpectedEnd = E->EndingLBA;
    assert (V->Path.Hd.PartitionStart == ExpectedStart && V->Path.Hd.PartitionSize == Limit / S);
    assert (B->ReadBlocks (B, Id, 0, S, Buffer) == EFI_SUCCESS && Buffer[0] == (UINT8)ExpectedStart);
    assert (B->ReadBlocks (B, Id, Limit / S - 1, S, Buffer) == EFI_SUCCESS && Buffer[0] == (UINT8)ExpectedEnd);
    assert (D->ReadDisk (D, Id, S - 1, 2, Buffer) == EFI_SUCCESS && Buffer[0] == (UINT8)(ExpectedStart + S - 1));
    assert (D->ReadDisk (D, Id, Limit - 1, 1, Buffer) == EFI_SUCCESS && Buffer[0] == (UINT8)(ExpectedEnd + S - 1));
    assert (B->ReadBlocks (B, Id, MAX_UINT64, S, Buffer) == EFI_INVALID_PARAMETER);
    assert (B->ReadBlocks (B, Id, Limit / S - 1, 2 * S, Buffer) == EFI_INVALID_PARAMETER);
    assert (B->ReadBlocks (B, Id, 0, S - 1, Buffer) == EFI_BAD_BUFFER_SIZE);
    assert (D->ReadDisk (D, Id, MAX_UINT64, 1, Buffer) == EFI_INVALID_PARAMETER);
    assert (D->ReadDisk (D, Id, Limit - 1, 2, Buffer) == EFI_INVALID_PARAMETER);
    assert (D->ReadDisk (D, Id + 1, 0, 1, Buffer) == EFI_MEDIA_CHANGED);
    assert (B->WriteBlocks (B, Id, 0, S, Buffer) == EFI_WRITE_PROTECTED);
    assert (D->WriteDisk (D, Id, 0, 1, Buffer) == EFI_WRITE_PROTECTED);
    assert (B->Reset (B, FALSE) == EFI_UNSUPPORTED && B->FlushBlocks (B) == EFI_UNSUPPORTED);
    assert (ParentViewReads == 4 * (I + 1));
  }
  ReadingChild = FALSE;
}

// The mock parent has no write, reset or flush methods. A forwarded operation would abort the test.
static EFI_BOOT_SERVICES Bs = {.LocateHandleBuffer = MockLocate, .HandleProtocol = MockProtocol, .Stall = MockStall,
                               .InstallMultipleProtocolInterfaces = MockInstall, .SetTimer = MockTimer, .WaitForEvent = MockWait};
EFI_BOOT_SERVICES *gBS = &Bs;
EFI_RUNTIME_SERVICES *gRT;

int main (int argc, char **argv)
{
  assert (argc == 2);
  Fault = argv[1];
  for (UINTN I = 0; I < ARRAY_SIZE (mLuGuid); ++I) assert (fread (mLuGuid[I], 16, 1, stdin) == 1);
  for (UINTN I = 0; I < LU_COUNT; ++I) {
    MOCK_LU *Lu = &Luns[I];
    Lu->Path.Header = (EFI_DEVICE_PATH_PROTOCOL){HARDWARE_DEVICE_PATH, HW_VENDOR_DP, {sizeof (Lu->Path), 0}};
    Lu->End = (EFI_DEVICE_PATH_PROTOCOL){END_DEVICE_PATH_TYPE, END_ENTIRE_DEVICE_PATH_SUBTYPE, {sizeof (Lu->End), 0}};
    UINT64 Blocks;
    assert (fread (&Lu->Media.BlockSize, 4, 1, stdin) == 1 && fread (&Blocks, 8, 1, stdin) == 1);
    assert (fread (&Lu->Front, 4, 1, stdin) == 1 && fread (&Lu->Back, 4, 1, stdin) == 1);
    assert (fread (&Lu->Path.Guid, 16, 1, stdin) == 1);
    assert (Lu->Front <= MAX_GPT_READ && Lu->Back <= MAX_GPT_READ);
    assert (fread (Lu->Primary, 1, Lu->Front, stdin) == Lu->Front);
    assert (fread (Lu->Backup, 1, Lu->Back, stdin) == Lu->Back);
    Lu->Media.MediaId = (UINT32)I + 1;
    Lu->Media.MediaPresent = TRUE;
    Lu->Media.LastBlock = Blocks - 1;
    Lu->Media.IoAlign = 4096;
    Lu->Io.Media = &Lu->Media;
    Lu->Io.ReadBlocks = MockRead;
  }
  assert (getchar () == EOF);
  if (!strcmp (Fault, "duplicate")) Luns[0].Path.Guid = *mLuGuid[1];
  if (!strcmp (Fault, "unknown")) Luns[3].Path.Guid.Data1 ^= 1;
  if (!strcmp (Fault, "extra")) Luns[3].Path.Guid = *mLuGuid[6];
  if (!strcmp (Fault, "virtual")) Luns[2].Media.LogicalPartition = TRUE;
  if (!strcmp (Fault, "misaligned")) Luns[2].Media.IoAlign = 63;
  if (!strcmp (Fault, "header")) Luns[2].Primary[Luns[2].Media.BlockSize + 16] ^= 1;
  if (!strcmp (Fault, "backup")) Luns[4].Backup[0] ^= 1;
  if (!strcmp (Fault, "mbr")) Luns[1].Primary[510] = 0;
  EFI_GRAPHICS_OUTPUT_PROTOCOL Gop = {.Blt = MockBlt};
  UINTN Detail = 0;
  if (!strncmp (Fault, "view-", 5)) {
    UINTN Reason, Mask;
    if (!strcmp (Fault, "view-lu")) Luns[BOOT_LU].Path.Guid.Data1 ^= 1;
    if (!strcmp (Fault, "view-header")) Luns[BOOT_LU].Backup[0] ^= 1;
    assert (EFI_ERROR (PrepareBootViews (&Reason, &Mask)) && !mReady && !Frames);
    if (Reason == 26) {
      assert (Published == 2);
      assert (mViews[0].Disk.ReadDisk (&mViews[0].Disk, mViews[0].Id, 0, 1, &Detail) == EFI_NOT_READY);
    } else {
      assert (Published == 0);
    }
    fprintf (stderr, "view stop=%lu frames=0\n", (unsigned long)Reason);
    return (int)Reason;
  }
  if (!strcmp (Fault, "video")) {
    assert (InstallProbe (NULL, NULL) == EFI_SUCCESS);
    TestViews ();
  }
  UINTN Result = RunProbe (&Gop, (EFI_EVENT)1, (EFI_EVENT)2, &Detail);
  for (UINTN I = 0; I < LU_COUNT; ++I) {
    if (Result == 0) assert (Luns[I].Reads == ((I == BOOT_LU && mReady) ? 16 : 8));
    if (Result == 2 || Result == 3) assert (Luns[I].Reads == 0);
  }
  assert (Result == 0 ? Complete && Frames : Frames == 0);
  fprintf (stderr, "result=%lu detail=%lu frames=%lu\n", (unsigned long)Result, (unsigned long)Detail, (unsigned long)Frames);
  return (int)Result;
}
