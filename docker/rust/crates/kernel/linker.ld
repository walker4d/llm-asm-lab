/* Same layout as 02-baremetal-os/linker.ld (llm.asm @ 31ec3af):
 * linked at 1 MiB, Multiboot 1 header kept in the first 8 KiB of the ELF.
 * After rust-lld links an ELF64, objcopy -O elf32-i386 produces the
 * Multiboot-loadable image (QEMU -kernel / grub-mkrescue).
 */
ENTRY(_start)

PHDRS
{
    text PT_LOAD FLAGS(5);
    data PT_LOAD FLAGS(6);
}

SECTIONS
{
    . = 0x00100000;
    _kernel_start = .;

    .text ALIGN(4096) : AT(ADDR(.text))
    {
        KEEP(*(.multiboot))
        KEEP(*(.text.boot))
        *(.text .text.*)
    } :text

    .rodata ALIGN(64) : AT(ADDR(.rodata))
    {
        *(.rodata .rodata.*)
    } :text

    .data ALIGN(4096) : AT(ADDR(.data))
    {
        *(.data .data.*)
    } :data

    .bss ALIGN(4096) : AT(ADDR(.bss))
    {
        _bss_start = .;
        *(.bss .bss.*)
        *(COMMON)
        . = ALIGN(4096);
        _bss_end = .;
    } :data

    . = ALIGN(4096);
    _kernel_end = .;

    /DISCARD/ :
    {
        *(.comment)
        *(.eh_frame)
        *(.eh_frame_hdr)
        *(.note .note.*)
    }
}
