/* nrf52840_bl.ld -- freestanding linker script for the sniffer,
 * relinked for the Seeed/大熊智能 XIAO nRF52840 UF2 bootloader layout.
 *
 * Flash map (empirically confirmed from the board's CURRENT.UF2):
 *   0x00000000 .. 0x00000B00  MBR
 *   0x00001000 .. 0x00026498  SoftDevice S140 7.3.0
 *   0x00027000 .. 0x000F4000  application  <-- linked here (0xCD000 = 820 KB)
 *   0x000F4000 .. 0x000FC164  UF2 bootloader
 *
 * The bootloader validates the app vector table at 0x00027000 and jumps
 * there; startup.c sets VTOR from g_vectors, so no other change is needed.
 */
ENTRY(Reset_Handler)

MEMORY
{
    FLASH (rx)  : ORIGIN = 0x00027000, LENGTH = 0xCD000
    RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 256K
}

_estack = ORIGIN(RAM) + LENGTH(RAM);
__app_start = ORIGIN(FLASH);

SECTIONS
{
    .isr_vector : ALIGN(4)
    {
        KEEP(*(.isr_vector))
    } > FLASH

    .text :
    {
        . = ALIGN(4);
        *(.text)
        *(.text*)
        *(.rodata)
        *(.rodata*)
        . = ALIGN(4);
    } > FLASH

    .ARM.extab :
    {
        *(.ARM.extab*)
    } > FLASH

    .ARM.exidx :
    {
        __exidx_start = .;
        *(.ARM.exidx*)
        __exidx_end = .;
    } > FLASH

    _sidata = LOADADDR(.data);

    .data :
    {
        . = ALIGN(4);
        _sdata = .;
        *(.data*)
        . = ALIGN(4);
        _edata = .;
    } > RAM AT > FLASH

    .bss (NOLOAD) :
    {
        . = ALIGN(4);
        _sbss = .;
        *(.bss*)
        *(COMMON)
        . = ALIGN(4);
        _ebss = .;
    } > RAM

    . = ALIGN(4);
    end = .;
    _end = .;

    /DISCARD/ :
    {
        *(.ARM.attributes)
        *(.comment)
    }
}
