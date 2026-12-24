CFLAGS=-ffreestanding -fno-pic -fno-stack-protector -fno-asynchronous-unwind-tables -mno-red-zone -mgeneral-regs-only -O2 -Wall

trinity.img: mbr.S boot.S kernel.c linker.ld
	gcc $(CFLAGS) -nostdlib -static -no-pie -Wl,--build-id=none -T linker.ld boot.S kernel.c -o kernel.elf
	objcopy -O binary kernel.elf kernel.bin
	gcc -c -DSECTORS=$$(( ($$(stat -c%s kernel.bin) + 511) / 512 )) mbr.S -o mbr.o
	ld -Ttext=0x7C00 -e mbr --oformat binary mbr.o -o mbr.bin
	cat mbr.bin kernel.bin > $@
	truncate -s 1M $@
	rm -f kernel.elf kernel.bin mbr.o mbr.bin

run: trinity.img
	qemu-system-x86_64 -drive format=raw,file=trinity.img
