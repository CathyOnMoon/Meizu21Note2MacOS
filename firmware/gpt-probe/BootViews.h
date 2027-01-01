// SPDX-License-Identifier: BSD-2-Clause-Patent
#ifndef M2468_BOOT_VIEWS_H
#define M2468_BOOT_VIEWS_H

#include <Uefi.h>
#include <Protocol/BlockIo.h>
#include <Protocol/DevicePath.h>
#include "Capture.h"

#define DMA_ALIGN 65536U
#define BOOT_LU   4U  // E6 candidate; require the Qualcomm LU4 path and matching GPT, never a disk ordinal.

EFI_STATUS PublishBootViews (GPT_DISK *Disk, EFI_BLOCK_IO_PROTOCOL *Parent, UINT32 MediaId,
                             CONST VENDOR_DEVICE_PATH *Path, UINTN *Reason);

#endif
