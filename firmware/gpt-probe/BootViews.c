// SPDX-License-Identifier: BSD-2-Clause-Patent
// E10: the unmodified vendor loaders need partition handles before BDS. Publish real GPT entries,
// not files or aliases. No driver binding, general disk access, GPT repair or firmware data export.
#include "BootViews.h"
#include <Library/BaseMemoryLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Protocol/DiskIo.h>
#include <Protocol/PartitionInfo.h>

// Names and byte sizes from E1/E6. The ABL type is the [ABL] PartiGuid in mars/RawFiles/uefipil.cfg.
// It is a check, never a replacement for a GUID found on the device.
STATIC CONST struct {
  CHAR16 Label[36];
  UINTN  Bytes;
} mAllowed[] = {
  {L"abl_a", 0x100000}, {L"abl_b", 0x100000},
  {L"featenabler_a", 0x20000}, {L"featenabler_b", 0x20000}
};
STATIC CONST EFI_GUID mAblType = {
  0xBD6928A1, 0x4CE0, 0xA038, {0x4F, 0x3A, 0x14, 0x95, 0xE3, 0xED, 0xDF, 0xFB}
};

#pragma pack(push, 1)
typedef struct {
  VENDOR_DEVICE_PATH       Parent;
  HARDDRIVE_DEVICE_PATH    Hd;
  EFI_DEVICE_PATH_PROTOCOL End;
} VIEW_PATH;
#pragma pack(pop)

typedef struct {
  EFI_HANDLE                  Handle;
  VIEW_PATH                   Path;
  EFI_PARTITION_INFO_PROTOCOL Info;
  EFI_BLOCK_IO_MEDIA          Media;
  EFI_BLOCK_IO_PROTOCOL       Block;
  EFI_DISK_IO_PROTOCOL        Disk;
  EFI_GUID                    Type;
  // Keep bounds separate from the published, caller-visible structures.
  EFI_BLOCK_IO_PROTOCOL       *Parent;
  EFI_LBA                     Start;
  EFI_LBA                     Last;
  UINT32                      Sector;
  UINT32                      Id;
} BOOT_VIEW;

STATIC BOOT_VIEW mViews[ARRAY_SIZE (mAllowed)];
STATIC BOOLEAN mReady;

STATIC EFI_STATUS
ReadView (UINTN Index, UINT32 Id, UINT64 Offset, UINTN Size, VOID *Buffer)
{
  BOOT_VIEW *V = &mViews[Index];
  EFI_BLOCK_IO_MEDIA *M = V->Parent->Media;
  UINTN Length = mAllowed[Index].Bytes;
  UINTN Skip, Span, Pages;
  UINT8 *Bounce;
  EFI_STATUS Status;

  if (!mReady) {
    return EFI_NOT_READY;
  }
  if (M == NULL || !M->MediaPresent || M->LogicalPartition || M->RemovableMedia ||
      M->MediaId != Id || Id != V->Id || M->BlockSize != V->Sector || M->LastBlock != V->Last ||
      M->IoAlign > DMA_ALIGN || (M->IoAlign > 1 && (M->IoAlign & (M->IoAlign - 1)) != 0)) {
    return EFI_MEDIA_CHANGED;
  }
  if (Offset > Length || Size > Length - Offset || (Size != 0 && Buffer == NULL)) {
    return EFI_INVALID_PARAMETER;
  }
  if (Size == 0) {
    return EFI_SUCCESS;
  }
  // Length is a checked multiple of Sector and at most 1 MiB. Even the rounded read stays in this view.
  Skip = (UINTN)(Offset % V->Sector);
  Span = ((Skip + Size + V->Sector - 1) / V->Sector) * V->Sector;
  Pages = EFI_SIZE_TO_PAGES (Span);
  Bounce = AllocateAlignedPages (Pages, DMA_ALIGN);
  if (Bounce == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  ZeroMem (Bounce, Span);
  Status = V->Parent->ReadBlocks (V->Parent, Id, V->Start + Offset / V->Sector, Span, Bounce);
  if (Status == EFI_SUCCESS) {
    if (V->Parent->Media != M || !M->MediaPresent || M->MediaId != Id) {
      Status = EFI_MEDIA_CHANGED;
    } else {
      CopyMem (Buffer, Bounce + Skip, Size);
    }
  } else if (!EFI_ERROR (Status)) {
    Status = EFI_DEVICE_ERROR;
  }
  ZeroMem (Bounce, Span);
  FreeAlignedPages (Bounce, Pages);
  return Status;
}

STATIC EFI_STATUS EFIAPI
ViewReadBlocks (EFI_BLOCK_IO_PROTOCOL *This, UINT32 Id, EFI_LBA Lba, UINTN Size, VOID *Buffer)
{
  UINTN I;
  for (I = 0; I < ARRAY_SIZE (mViews); ++I) {
    if (This == &mViews[I].Block) {
      if (Size % mViews[I].Sector != 0) {
        return EFI_BAD_BUFFER_SIZE;
      }
      if (Lba >= mAllowed[I].Bytes / mViews[I].Sector) {
        return EFI_INVALID_PARAMETER;
      }
      return ReadView (I, Id, Lba * mViews[I].Sector, Size, Buffer);
    }
  }
  return EFI_INVALID_PARAMETER;
}

STATIC EFI_STATUS EFIAPI
ViewReadDisk (EFI_DISK_IO_PROTOCOL *This, UINT32 Id, UINT64 Offset, UINTN Size, VOID *Buffer)
{
  UINTN I;
  for (I = 0; I < ARRAY_SIZE (mViews); ++I) {
    if (This == &mViews[I].Disk) {
      return ReadView (I, Id, Offset, Size, Buffer);
    }
  }
  return EFI_INVALID_PARAMETER;
}

STATIC EFI_STATUS EFIAPI
RejectBlocks (EFI_BLOCK_IO_PROTOCOL *This, UINT32 Id, EFI_LBA Lba, UINTN Size, VOID *Buffer)
{
  return EFI_WRITE_PROTECTED;
}

STATIC EFI_STATUS EFIAPI
RejectDisk (EFI_DISK_IO_PROTOCOL *This, UINT32 Id, UINT64 Offset, UINTN Size, VOID *Buffer)
{
  return EFI_WRITE_PROTECTED;
}

STATIC EFI_STATUS EFIAPI
RejectReset (EFI_BLOCK_IO_PROTOCOL *This, BOOLEAN Extended)
{
  return EFI_UNSUPPORTED;
}

STATIC EFI_STATUS EFIAPI
RejectFlush (EFI_BLOCK_IO_PROTOCOL *This)
{
  return EFI_UNSUPPORTED;
}

// Match the standard path, PartitionInfo and native type marker of Mu PartitionDxe/Gpt.c:248-289.
STATIC VOID
Describe (BOOT_VIEW *V, CONST EFI_PARTITION_ENTRY *Entry, UINT32 Number, EFI_BLOCK_IO_PROTOCOL *Parent,
          UINT32 Id, CONST VENDOR_DEVICE_PATH *Path)
{
  HARDDRIVE_DEVICE_PATH *Hd = &V->Path.Hd;
  V->Parent = Parent;
  V->Start = Entry->StartingLBA;
  V->Last = Parent->Media->LastBlock;
  V->Sector = Parent->Media->BlockSize;
  V->Id = Id;
  CopyMem (&V->Path.Parent, Path, sizeof (*Path));
  Hd->Header.Type = MEDIA_DEVICE_PATH;
  Hd->Header.SubType = MEDIA_HARDDRIVE_DP;
  Hd->Header.Length[0] = sizeof (*Hd);
  Hd->PartitionNumber = Number;
  Hd->PartitionStart = V->Start;
  Hd->PartitionSize = Entry->EndingLBA - V->Start + 1;
  Hd->MBRType = MBR_TYPE_EFI_PARTITION_TABLE_HEADER;
  Hd->SignatureType = SIGNATURE_TYPE_GUID;
  CopyMem (Hd->Signature, &Entry->UniquePartitionGUID, sizeof (EFI_GUID));
  V->Path.End.Type = END_DEVICE_PATH_TYPE;
  V->Path.End.SubType = END_ENTIRE_DEVICE_PATH_SUBTYPE;
  V->Path.End.Length[0] = sizeof (V->Path.End);
  V->Info.Revision = EFI_PARTITION_INFO_PROTOCOL_REVISION;
  V->Info.Type = PARTITION_TYPE_GPT;
  CopyMem (&V->Info.Info.Gpt, Entry, sizeof (*Entry));
  CopyMem (&V->Type, &Entry->PartitionTypeGUID, sizeof (EFI_GUID));
  V->Media.MediaId = Id;
  V->Media.MediaPresent = TRUE;
  V->Media.LogicalPartition = TRUE;
  V->Media.ReadOnly = TRUE;
  V->Media.BlockSize = V->Sector;
  V->Media.LastBlock = Hd->PartitionSize - 1;
  V->Block.Revision = EFI_BLOCK_IO_PROTOCOL_REVISION;
  V->Block.Media = &V->Media;
  V->Block.Reset = RejectReset;
  V->Block.ReadBlocks = ViewReadBlocks;
  V->Block.WriteBlocks = RejectBlocks;
  V->Block.FlushBlocks = RejectFlush;
  V->Disk.Revision = EFI_DISK_IO_PROTOCOL_REVISION;
  V->Disk.ReadDisk = ViewReadDisk;
  V->Disk.WriteDisk = RejectDisk;
}

STATIC EFI_STATUS
SelectViews (GPT_DISK *Disk, EFI_BLOCK_IO_PROTOCOL *Parent, UINT32 Id, CONST VENDOR_DEVICE_PATH *Path,
             UINT8 *Primary, UINTN *Reason)
{
  EFI_PARTITION_TABLE_HEADER *Header = (EFI_PARTITION_TABLE_HEADER *)(Primary + Disk->Sector);
  EFI_PARTITION_ENTRY *Entries = (EFI_PARTITION_ENTRY *)(Primary + 2 * Disk->Sector);
  UINTN I, J, Matched = 0;
  BOOLEAN AblFound = FALSE;

  *Reason = 24;
  for (I = 0; I < Header->NumberOfPartitionEntries; ++I) {
    EFI_PARTITION_ENTRY *Entry = &Entries[I];
    for (J = 0; J < ARRAY_SIZE (mAllowed); ++J) {
      if (CompareMem (Entry->PartitionName, mAllowed[J].Label, sizeof (Entry->PartitionName)) != 0) {
        continue;
      }
      if ((Matched & (1U << J)) != 0 || (Entry->Attributes & BIT1) != 0 ||
          Entry->EndingLBA - Entry->StartingLBA + 1 != mAllowed[J].Bytes / Disk->Sector) {
        return EFI_COMPROMISED_DATA;
      }
      Describe (&mViews[J], Entry, (UINT32)I + 1, Parent, Id, Path);
      if (CompareGuid (&mViews[J].Type, &mAblType)) {
        if (J >= 2) return EFI_COMPROMISED_DATA;
        AblFound = TRUE;
      }
      Matched |= 1U << J;
    }
  }
  *Reason = 25;
  if (Matched != (1U << ARRAY_SIZE (mAllowed)) - 1 || !AblFound) {
    return EFI_NOT_FOUND;
  }
  // No handle is usable during partial installation. The objects have firmware lifetime.
  *Reason = 26;
  for (I = 0; I < ARRAY_SIZE (mViews); ++I) {
    BOOT_VIEW *V = &mViews[I];
    EFI_STATUS Status = gBS->InstallMultipleProtocolInterfaces (
      &V->Handle, &gEfiDevicePathProtocolGuid, &V->Path, &gEfiBlockIoProtocolGuid, &V->Block,
      &gEfiDiskIoProtocolGuid, &V->Disk, &gEfiPartitionInfoProtocolGuid, &V->Info, &V->Type, NULL, NULL);
    if (Status != EFI_SUCCESS) {
      return EFI_DEVICE_ERROR;
    }
  }
  mReady = TRUE;
  *Reason = 0;
  return EFI_SUCCESS;
}

EFI_STATUS
PublishBootViews (GPT_DISK *Disk, EFI_BLOCK_IO_PROTOCOL *Parent, UINT32 MediaId,
                  CONST VENDOR_DEVICE_PATH *Path, UINTN *Reason)
{
  UINTN Space = RECORD_BYTES + 2 * MAX_GPT_READ, Length, Other;
  UINT8 *Raw;
  CAPTURE_STATUS Code;
  EFI_STATUS Status = EFI_COMPROMISED_DATA;
  *Reason = 21;
  if (mReady || mViews[0].Handle != NULL || Parent == NULL || Parent->Media == NULL || Parent->Media->MediaId != MediaId ||
      !Parent->Media->MediaPresent || Parent->Media->LogicalPartition || Parent->Media->RemovableMedia ||
      Parent->ReadBlocks == NULL || Disk->Blocks < 6 ||
      Disk->Sector != Parent->Media->BlockSize || Disk->Blocks - 1 != Parent->Media->LastBlock ||
      Path == NULL || CompareMem (Disk->LuGuid, &gEfiUfsLU4Guid, sizeof (EFI_GUID)) != 0 ||
      CompareMem (Disk->LuGuid, &Path->Guid, sizeof (EFI_GUID)) != 0) {
    return Status;
  }
  Raw = AllocatePool (2 * Space);
  if (Raw == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  *Reason = 22;
  Code = CaptureOne (Disk, BOOT_LU, Raw, Space, &Length);
  if (Code == CaptureOk) {
    Code = CaptureOne (Disk, BOOT_LU, Raw + Space, Space, &Other);
  }
  if (Code == CaptureOk) {
    *Reason = 23;
    if (Length == Other && CompareMem (Raw, Raw + Space, Length) == 0) {
      Status = SelectViews (Disk, Parent, MediaId, Path, Raw + RECORD_BYTES, Reason);
    }
  }
  ZeroMem (Raw, 2 * Space);
  FreePool (Raw);
  return Status;
}
